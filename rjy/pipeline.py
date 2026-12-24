"""自动化流水线 Worker、SQLite 持久化队列、自动重试、调度器与插件扫描服务。"""

import json
import os
import secrets
import shutil
import threading
import time
import urllib.request
from datetime import datetime

from . import config, db, ipa_cleaner, openlist, openlist_local, source_sync

_wake_event = threading.Event()
_started = False
_start_lock = threading.Lock()


def send_webhook(title, text):
    url = (db.get_setting("webhook_url") or "").strip()
    if not url:
        return
    try:
        config.validate_http_url(url)
        payload = json.dumps({"title": title, "text": text, "msg": "{} - {}".format(title, text), "ts": config.now_iso()}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": config.USER_AGENT},
        )
        with urllib.request.urlopen(req, timeout=15):
            pass
    except Exception as e:
        db.log("Webhook 发送失败：{}".format(repr(e)[:140]), "warn")


def _update_task(task_id, **fields):
    if not fields:
        return
    cols = ", ".join("{}=?".format(k) for k in fields.keys())
    vals = list(fields.values()) + [int(task_id)]
    with db.conn() as c:
        c.execute("UPDATE tasks SET {} WHERE id=?".format(cols), vals)


def enqueue(app, source=None, process_mode=None, force=False):
    name = (app.get("name") or "").strip()
    ver = str(app.get("version") or "")
    bid = (app.get("bundleIdentifier") or "").strip()
    source_id = int(source["id"]) if source else int(app.get("_source_id") or 0)
    if not name:
        return None, False
    mode = process_mode or (source.get("process_mode") if source else None) or db.get_setting("default_process_mode") or "deep"
    if mode not in ("deep", "passthrough"):
        mode = "deep"

    with db.conn() as c:
        if not force:
            if bid:
                dup = c.execute(
                    "SELECT id FROM tasks WHERE bundle_id=? AND version=? AND status IN ('queued','running') LIMIT 1",
                    (bid, ver),
                ).fetchone()
            else:
                dup = c.execute(
                    "SELECT id FROM tasks WHERE name=? AND version=? AND status IN ('queued','running') LIMIT 1",
                    (name, ver),
                ).fetchone()
            if dup:
                return dup["id"], False
        max_retries = config.parse_int(db.get_setting("max_retries"), 1, 0, 5)
        cur = c.execute(
            """INSERT INTO tasks(
                name, version, status, stage, msg, created, finished, bundle_id, app_json,
                source_id, process_mode, retry_count, max_retries, next_retry_at
            ) VALUES(?, ?, 'queued', 'queued', '等待处理', ?, '', ?, ?, ?, ?, 0, ?, 0)""",
            (name, ver, config.now_ts(), bid, json.dumps(app, ensure_ascii=False), source_id, mode, max_retries),
        )
        tid = cur.lastrowid
    _wake_event.set()
    return tid, True


def sync_source(source, force_latest_day=False):
    """同步单个上游源，返回 (latest_date, added_cnt, skipped_existing, skipped_dup)。"""
    try:
        _, apps = source_sync.fetch_source_apps(source, use_cache=False)
        eff_source = dict(source)
        if force_latest_day:
            eff_source["sync_scope"] = "latest_day"
        elif eff_source.get("sync_scope") == "manual":
            eff_source["sync_scope"] = "new_versions"
        latest_date, candidates, skipped_existing = source_sync.select_sync_candidates(eff_source, apps)
        added = 0
        skipped_dup = 0
        for a in candidates:
            _, created = enqueue(a, source=source)
            if created:
                added += 1
            else:
                skipped_dup += 1
        msg = "新增 {} 个任务（跳过已收录 {} / 重复 {}）".format(added, skipped_existing, skipped_dup)
        db.update_source_sync_status(source["id"], "ok", msg)
        db.log("[{}] {}".format(source["name"], msg), "ok" if added else "info")
        return latest_date, added, skipped_existing, skipped_dup
    except Exception as e:
        err = repr(e)[:200]
        db.update_source_sync_status(source["id"], "err", err)
        db.log("[{}] 同步失败：{}".format(source["name"], err), "err")
        raise


def sync_all_enabled(auto_only=False):
    sources = db.list_sources(enabled_only=True)
    if auto_only:
        sources = [s for s in sources if s.get("auto_sync") == 1 and s.get("sync_scope") != "manual"]
    total_added = 0
    total_errs = 0
    for src in sources:
        try:
            _, added, _, _ = sync_source(src)
            total_added += added
        except Exception:
            total_errs += 1
    if auto_only and (total_added > 0 or total_errs > 0):
        send_webhook("IPA 软件源自动同步", "新增 {} 个任务，失败 {} 个上游源".format(total_added, total_errs))
    return len(sources), total_added, total_errs


def _probe_download(clean_url):
    """HEAD 探测文件大小、是否支持 Range 以及重定向后的最终 URL。"""
    try:
        req = urllib.request.Request(clean_url, method="HEAD", headers={"User-Agent": config.USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            cl = config.parse_size_bytes(r.headers.get("Content-Length"))
            ar = "bytes" in (r.headers.get("Accept-Ranges") or "").lower()
            return r.geturl(), cl, ar
    except Exception:
        return clean_url, 0, False


def _download_single_resumable(clean_url, dest_path, expected_size=0, retries=3):
    part_path = dest_path + ".part"
    for attempt in range(retries):
        existing = os.path.getsize(part_path) if os.path.isfile(part_path) else 0
        if expected_size and existing == expected_size:
            os.replace(part_path, dest_path)
            return
        headers = {"User-Agent": config.USER_AGENT}
        if existing > 0:
            headers["Range"] = "bytes={}-".format(existing)
        try:
            req = urllib.request.Request(clean_url, headers=headers)
            with urllib.request.urlopen(req, timeout=600) as r:
                status = getattr(r, "status", 200)
                mode = "ab" if (existing > 0 and status == 206) else "wb"
                if mode == "wb":
                    existing = 0
                with open(part_path, mode) as f:
                    shutil.copyfileobj(r, f, config.HTTP_CHUNK_SIZE)
            got = os.path.getsize(part_path)
            if not expected_size or got >= expected_size:
                os.replace(part_path, dest_path)
                return
        except Exception:
            if attempt + 1 >= retries:
                raise
            time.sleep(2 * (attempt + 1))
    got = os.path.getsize(part_path) if os.path.isfile(part_path) else 0
    if expected_size and got < expected_size:
        raise IOError("下载不完整：已获取 {} / {}".format(got, expected_size))
    if os.path.isfile(part_path):
        os.replace(part_path, dest_path)


def _download_ranged_parallel(final_url, dest_path, total_size, threads=4):
    """多线程 HTTP Range 分片并发下载，单分片支持独立重试。"""
    threads = max(2, min(8, int(threads or 4)))
    chunk_size = (total_size + threads - 1) // threads
    ranges = []
    for i in range(threads):
        start = i * chunk_size
        end = min(total_size - 1, start + chunk_size - 1)
        if start <= end:
            ranges.append((i, start, end))

    part_files = [dest_path + ".seg{}".format(i) for i, _, _ in ranges]
    errors = []

    def fetch_seg(idx, start, end):
        seg_path = part_files[idx]
        expected_len = end - start + 1
        for attempt in range(3):
            got = os.path.getsize(seg_path) if os.path.isfile(seg_path) else 0
            cur_start = start + got
            if cur_start > end:
                return
            try:
                req = urllib.request.Request(
                    final_url,
                    headers={"User-Agent": config.USER_AGENT, "Range": "bytes={}-{}".format(cur_start, end)},
                )
                with urllib.request.urlopen(req, timeout=300) as r:
                    status = getattr(r, "status", 200)
                    if status != 206:
                        raise RuntimeError("服务器未返回 206 分片响应（HTTP {}）".format(status))
                    mode = "ab" if got > 0 else "wb"
                    with open(seg_path, mode) as f:
                        shutil.copyfileobj(r, f, 256 * 1024)
                if os.path.getsize(seg_path) >= expected_len:
                    return
                if attempt == 2:
                    errors.append(IOError("分片 {} 不完整：{}/{}".format(idx, os.path.getsize(seg_path), expected_len)))
                    return
            except Exception as e:
                if attempt == 2:
                    errors.append(e)
                    return
                time.sleep(2 * (attempt + 1))

    try:
        ts = [threading.Thread(target=fetch_seg, args=rng, daemon=True) for rng in ranges]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        if errors:
            raise errors[0]
        with open(dest_path, "wb") as out:
            for sp in part_files:
                with open(sp, "rb") as inp:
                    shutil.copyfileobj(inp, out, config.HTTP_CHUNK_SIZE)
        if os.path.getsize(dest_path) != total_size:
            raise IOError("合并文件大小不一致：{} != {}".format(os.path.getsize(dest_path), total_size))
    finally:
        for sp in part_files:
            if os.path.exists(sp):
                try:
                    os.remove(sp)
                except OSError:
                    pass


def _download_ipa(url, dest_path, threads=None, max_size_mb=None):
    clean_url = config.validate_http_url(url)
    if not clean_url:
        raise ValueError("应用缺少有效的 downloadURL")
    dl_threads = config.parse_int(threads if threads is not None else db.get_setting("download_threads"), 4, 1, 8)
    limit_mb = config.parse_int(max_size_mb if max_size_mb is not None else db.get_setting("max_ipa_size_mb"), 0, 0, 10240)

    final_url, total_size, accept_ranges = _probe_download(clean_url)
    if limit_mb > 0 and total_size > limit_mb * 1024 * 1024:
        raise ValueError("安装包体积 {} 超过上限 {} MB".format(config.format_size(total_size), limit_mb))
    if total_size > 0:
        target_dir = os.path.dirname(os.path.abspath(dest_path)) or config.WORK_DIR
        os.makedirs(target_dir, exist_ok=True)
        free_bytes = shutil.disk_usage(target_dir).free
        if free_bytes < total_size * 2.3 + 50 * 1024 * 1024:
            raise RuntimeError("工作目录可用空间不足（需至少 {}）".format(config.format_size(int(total_size * 2.3))))

    if dl_threads > 1 and accept_ranges and total_size >= 5 * 1024 * 1024:
        try:
            _download_ranged_parallel(final_url, dest_path, total_size, threads=dl_threads)
            return
        except Exception as e:
            db.log("分片下载失败，回退单线程断点续传：{}".format(repr(e)[:120]), "warn")

    _download_single_resumable(final_url, dest_path, expected_size=total_size, retries=3)


def _should_force_passthrough(app, settings):
    raw = settings.get("force_passthrough_apps") or ""
    pats = [x.strip() for x in raw.splitlines() if x.strip()]
    return config.matches_exclude(app, pats)


def process_task_row(task_row):
    tid = task_row["id"]
    try:
        app = json.loads(task_row["app_json"] or "{}")
    except Exception:
        _update_task(tid, status="failed", stage="failed", msg="任务原始数据损坏", finished=config.now_hms())
        return

    name = (app.get("name") or task_row["name"] or "Unknown").strip()
    ver = str(app.get("version") or task_row["version"] or "")
    bid = (app.get("bundleIdentifier") or task_row["bundle_id"] or "").strip()
    app_key = bid or name
    source_id = int(task_row["source_id"] or app.get("_source_id") or 0)
    source = db.get_source(source_id) if source_id else None
    settings = db.get_all_settings()
    mode = task_row["process_mode"] or (source.get("process_mode") if source else None) or settings.get("default_process_mode") or "deep"
    if _should_force_passthrough(app, settings):
        mode = "passthrough"

    fname = config.make_ascii_filename(app, ver)
    in_path = os.path.join(config.WORK_DIR, "in_{}.ipa".format(tid))
    out_path = os.path.join(config.WORK_DIR, "out_{}.ipa".format(tid))

    try:
        _update_task(tid, status="running", stage="downloading", msg="正在下载 IPA…", started=config.now_hms())
        db.log("下载 {} {} ({}) [模式={}]".format(name, ver, bid or "no-id", "深度去插件" if mode == "deep" else "原样搬运"))
        _download_ipa(app.get("downloadURL") or "", in_path, threads=settings.get("download_threads"), max_size_mb=settings.get("max_ipa_size_mb"))

        # 上游（如 app.iosxin.top/appstore）通常缺少 bundleIdentifier，下载后自动从 Info.plist 补齐并记住映射
        if not bid:
            plist_meta = ipa_cleaner.read_ipa_info_plist(in_path)
            if plist_meta.get("bundle_id"):
                bid = plist_meta["bundle_id"]
                app["bundleIdentifier"] = bid
                app_key = bid
                fname = config.make_ascii_filename(app, ver)
                _update_task(tid, bundle_id=bid)
                db.remember_bundle_id(name, ver, bid)
                source_sync.invalidate_norm_cache()
                db.log("从 Info.plist 提取并记住 Bundle ID：{}".format(bid))
        else:
            db.remember_bundle_id(name, ver, bid)

        # 清理 / 原样搬运
        _update_task(tid, stage="cleaning", msg="正在深度清理插件…" if mode == "deep" else "正在原样打包…")
        rules = config.parse_plugin_rules(settings.get("plugins"), source.get("plugins_extra") if source else "")
        clean_opts = {
            "remove_plist": settings.get("deep_remove_plist") == "1",
            "remove_empty_dirs": settings.get("deep_remove_empty_dirs") == "1",
            "remove_codesign": settings.get("deep_remove_codesign") == "1",
            "remove_rpath": settings.get("deep_remove_rpath") == "1",
            "strip_dangling": settings.get("deep_strip_dangling") == "1",
        }
        report = ipa_cleaner.clean_ipa(in_path, out_path, mode=mode, rules=rules, options=clean_opts)
        newsize = report["new_size"]

        # 存储上传
        storage = settings.get("storage") or "openlist"
        entry_meta = dict(app)
        for pk in list(entry_meta.keys()):
            if pk.startswith("_"):
                entry_meta.pop(pk, None)
        entry_meta["size"] = newsize

        remote_path = ""
        stored_file = ""

        if storage == "openlist":
            _update_task(tid, stage="uploading", msg="正在流式上传到 OpenList…")
            ol_url = config.validate_http_url(settings.get("openlist_url") or "").rstrip("/")
            pub_url = (settings.get("openlist_public_url") or "").strip() or ol_url
            token = (settings.get("openlist_token") or "").strip()
            as_task = settings.get("openlist_as_task") == "1"
            remote_path = openlist.build_remote_path(
                settings.get("openlist_path") or "",
                source.get("target_dir") if source else "",
                settings.get("openlist_path_template") or "{dir}/{fname}",
                app,
                fname,
            )
            remote_dir = os.path.dirname(remote_path) or "/"
            openlist.fs_mkdir(ol_url, token, remote_dir)

            db.log("上传 OpenList: {} ({})".format(remote_path, config.format_size(newsize)))
            put_status, put_resp = openlist.upload_streaming(ol_url, token, remote_path, out_path, as_task=as_task, timeout=900)
            if put_status >= 400 or put_status == 0:
                db.log("OpenList PUT 返回 status={} ({})，继续执行双重校验".format(put_status, put_resp[:100]), "warn")

            _update_task(tid, stage="verifying", msg="正在校验网盘文件与 302 直链…")
            v_retries = config.parse_int(settings.get("openlist_verify_retries"), 3, 1, 10)
            v_delay = config.parse_int(settings.get("openlist_verify_delay"), 2, 0, 15)
            ok, info, detail = openlist.verify_upload(ol_url, token, remote_path, newsize, retries=v_retries, delay=v_delay)
            if not ok:
                raise RuntimeError("OpenList 上传校验失败（PUT={} {}；{}）".format(put_status, put_resp[:80], detail))

            link_mode = settings.get("openlist_link_mode") or "proxy_302"
            sign = (info.get("sign") or "").strip()
            raw_url = (info.get("raw_url") or "").strip()
            if link_mode == "raw_url" and raw_url:
                entry_meta["downloadURL"] = raw_url
            else:
                entry_meta["downloadURL"] = config.build_openlist_d_url(pub_url, remote_path, sign=sign)
        else:
            _update_task(tid, stage="saving", msg="正在写入本机存储…")
            dest = os.path.join(config.FILES_DIR, fname)
            shutil.move(out_path, dest)
            stored_file = fname

        # 写入 entries 并清理旧版本
        _update_task(tid, stage="saving", msg="正在更新软件源清单…")
        old_rows = []
        with db.conn() as c:
            old_rows = c.execute(
                "SELECT id, file, remote_path, storage FROM entries WHERE app_key=? AND version!=?",
                (app_key, ver),
            ).fetchall()
            c.execute("DELETE FROM entries WHERE app_key=? AND version!=?", (app_key, ver))
            existing = c.execute(
                "SELECT dl_token, custom_name, custom_icon, custom_desc, hidden FROM entries WHERE app_key=? AND version=?",
                (app_key, ver),
            ).fetchone()
            dl_token = (existing["dl_token"] if existing and existing["dl_token"] else secrets.token_urlsafe(12))
            c_name = existing["custom_name"] if existing else ""
            c_icon = existing["custom_icon"] if existing else ""
            c_desc = existing["custom_desc"] if existing else ""
            hidden = existing["hidden"] if existing else 0
            c.execute(
                """INSERT OR REPLACE INTO entries(
                    app_key, bundle_id, name, version, data, storage, file, remote_path,
                    size, updated, source_id, process_mode, hidden, custom_name, custom_icon, custom_desc, dl_token
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    app_key, bid, name, ver, json.dumps(entry_meta, ensure_ascii=False),
                    storage, stored_file, remote_path, newsize, config.now_iso(),
                    source_id, mode, hidden, c_name, c_icon, c_desc, dl_token,
                ),
            )

        # 清理旧版本文件（本机 + 可选 OpenList 远端）
        for o in old_rows:
            if o["file"] and o["file"] != stored_file:
                old_fp = os.path.join(config.FILES_DIR, os.path.basename(o["file"]))
                if os.path.isfile(old_fp):
                    try:
                        os.remove(old_fp)
                    except OSError:
                        pass
            if o["remote_path"] and o["remote_path"] != remote_path and settings.get("openlist_delete_old") == "1":
                try:
                    old_dir = os.path.dirname(o["remote_path"]) or "/"
                    old_name = os.path.basename(o["remote_path"])
                    openlist.fs_remove(settings.get("openlist_url"), settings.get("openlist_token"), old_dir, [old_name])
                    db.log("已清理网盘旧版本：{}".format(o["remote_path"]))
                except Exception as del_err:
                    db.log("清理网盘旧版本失败 {} {}".format(o["remote_path"], repr(del_err)[:100]), "warn")

        summary = ipa_cleaner.summarize_report(report)
        _update_task(
            tid,
            status="done",
            stage="done",
            msg=summary,
            report_json=json.dumps(report, ensure_ascii=False),
            finished=config.now_hms(),
        )
        db.log("完成 {} {}（{}）".format(name, ver, summary), "ok")
    except Exception as e:
        err = repr(e)[:320]
        retry_count = int(task_row["retry_count"] or 0)
        max_retries = int(task_row["max_retries"] or 0)
        if retry_count < max_retries:
            next_delay = 20 * (retry_count + 1)
            _update_task(
                tid,
                status="queued",
                stage="retry_wait",
                retry_count=retry_count + 1,
                next_retry_at=int(time.time()) + next_delay,
                msg="失败，{}秒后自动重试 ({}/{}): {}".format(next_delay, retry_count + 1, max_retries, err[:140]),
            )
            db.log("任务重试排队 {} {} ({}/{}): {}".format(name, ver, retry_count + 1, max_retries, err[:160]), "warn")
        else:
            _update_task(tid, status="failed", stage="failed", msg=err, finished=config.now_hms())
            db.log("失败 {} {}：{}".format(name, ver, err[:180]), "err")
    finally:
        for fp in (in_path, out_path):
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except OSError:
                    pass


def _next_queued_task():
    now_epoch = int(time.time())
    with db.conn() as c:
        row = c.execute(
            "SELECT * FROM tasks WHERE status='queued' AND (next_retry_at IS NULL OR next_retry_at<=?) ORDER BY id ASC LIMIT 1",
            (now_epoch,),
        ).fetchone()
    return dict(row) if row else None


def worker_loop():
    while True:
        task = _next_queued_task()
        if task:
            process_task_row(task)
        else:
            _wake_event.wait(timeout=2.0)
            _wake_event.clear()


def scheduler_loop():
    last_daily_date = ""
    last_interval_ts = time.time()
    while True:
        time.sleep(25)
        try:
            if db.get_setting("schedule_enabled") != "1":
                continue
            mode = db.get_setting("schedule_mode") or "daily"
            if mode == "interval":
                hours = config.parse_int(db.get_setting("schedule_interval_hours"), 6, 1, 168)
                if (time.time() - last_interval_ts) >= hours * 3600:
                    last_interval_ts = time.time()
                    db.log("定时任务触发（间隔 {} 小时）".format(hours))
                    sync_all_enabled(auto_only=True)
            else:
                target = config.normalize_time_hhmm(db.get_setting("schedule_time"))
                if not target:
                    continue
                now_hm = datetime.now().strftime("%H:%M")
                today = datetime.now().strftime("%Y-%m-%d")
                if now_hm == target and last_daily_date != today:
                    last_daily_date = today
                    db.log("定时任务触发（每日 {}）".format(target))
                    sync_all_enabled(auto_only=True)
        except Exception as e:
            db.log("调度器异常：{}".format(repr(e)[:180]), "err")


def start_background_threads():
    global _started
    with _start_lock:
        if _started:
            return
        _started = True
        threading.Thread(target=worker_loop, daemon=True, name="rjy-worker").start()
        threading.Thread(target=scheduler_loop, daemon=True, name="rjy-scheduler").start()
        threading.Thread(target=openlist_local.ensure_autostart, daemon=True, name="rjy-ol-autostart").start()


def wake_worker():
    _wake_event.set()


def scan_remote_app(download_url):
    """临时下载 IPA 执行非破坏性插件扫描，返回扫描报告字典（立即清理临时文件）。"""
    tmp_path = os.path.join(config.WORK_DIR, "scan_{}.ipa".format(secrets.token_hex(6)))
    try:
        _download_ipa(download_url, tmp_path)
        return ipa_cleaner.scan_ipa(tmp_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
