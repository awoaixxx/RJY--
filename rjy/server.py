"""HTTP 服务、路由分发、动态 /dl/ 302 重定向代理、本地 Range 下载与 JSON API。"""

import json
import mimetypes
import os
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config, db, openlist, openlist_local, pipeline, security, source_sync, ui

CHECKBOX_KEYS = (
    "openlist_delete_old",
    "openlist_as_task",
    "deep_remove_plist",
    "deep_remove_empty_dirs",
    "deep_remove_codesign",
    "deep_remove_rpath",
    "deep_strip_dangling",
    "skip_type_zero",
    "skip_locked",
    "extract_public",
)


def _read_flash(q):
    msg = (q.get("msg") or [""])[0].strip()
    kind = (q.get("kind") or ["ok"])[0].strip()
    return (msg, kind) if msg else None


def _flash_url(path, msg, kind="ok"):
    sep = "&" if "?" in path else "?"
    return "{}{}{}".format(path, sep, urllib.parse.urlencode({"msg": msg, "kind": kind}))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _sec_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")

    def send_html(self, s, code=200):
        b = s.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self._sec_headers()
        self.end_headers()
        self.wfile.write(b)

    def send_json(self, obj, code=200, head_only=False, cors=False, extra_headers=None, cache_control="no-store"):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", cache_control)
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "X-Cache, X-Source-Age")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, str(v))
        self._sec_headers()
        self.end_headers()
        if not head_only:
            self.wfile.write(b)

    def send_text(self, text, code=200):
        b = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self._sec_headers()
        self.end_headers()
        self.wfile.write(b)

    def redirect(self, url, extra_headers=None, no_cache=False):
        self.send_response(302)
        self.send_header("Location", url)
        if no_cache:
            self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self._sec_headers()
        self.end_headers()

    def _session_token(self):
        cookie = self.headers.get("Cookie", "")
        m = re.search(r"(?:^|;\s*)session=([a-f0-9]+)", cookie)
        return m.group(1) if m else ""

    def authed(self):
        return security.valid_session(self._session_token())

    def _is_https(self):
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
        return proto == "https"

    def _udid_allowed(self, q):
        if db.get_setting("unlock_enabled") != "1":
            return True
        udids = [u.strip() for u in db.get_setting("unlock_udids").splitlines() if u.strip()]
        if not udids:
            return True
        req_udid = (q.get("udid") or [""])[0].strip()
        return req_udid in udids

    def read_form(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ValueError("无效的 Content-Length")
        if n < 0 or n > config.MAX_BODY_BYTES:
            raise ValueError("请求体过大")
        if n == 0:
            return {}
        raw = self.rfile.read(n).decode("utf-8", "ignore")
        return urllib.parse.parse_qs(raw, keep_blank_values=True)

    def _serve_appstore(self, q, route_path="/appstore.json", head_only=False):
        base = source_sync.public_base(self)
        if not self._udid_allowed(q):
            locked = {
                "name": db.get_setting("source_name"),
                "message": "未解锁：请在软件源地址后加 ?udid=你的UDID",
                "iconURL": db.get_setting("source_icon"),
                "sourceicon": db.get_setting("source_icon"),
                "identifier": db.get_setting("source_identifier") or "ipa-source-manager",
                "sourceURL": base + route_path,
                "payURL": "",
                "unlockURL": "",
                "apps": [],
            }
            self.send_json(locked, head_only=head_only, cors=True)
            return
        self.send_json(
            source_sync.generate_source_json(base, route_path=route_path),
            head_only=head_only,
            cors=True,
            cache_control="no-store",
        )

    def _serve_short_link(self, code):
        """兼容 CF source-extract 的 /s/<12位hex> 短链 302 跳转。"""
        dest = source_sync.resolve_short_code(code)
        if not dest:
            # 未命中时尝试刷新一次上游源短链映射
            for src in db.list_sources(enabled_only=True):
                try:
                    source_sync.fetch_raw_source(src["url"], src.get("udid", ""), cache_key=src.get("id"), use_cache=False)
                except Exception:
                    pass
            dest = source_sync.resolve_short_code(code)
        if dest:
            self.redirect(dest, extra_headers=[("Cache-Control", "private, max-age=300")])
            return
        self.send_text("短链不存在或已失效", 404)

    def _serve_extract(self, q):
        """融合 CF source-extract 的提取页与 ?api=1 / ?format=json 接口。"""
        is_authed = self.authed()
        if db.get_setting("extract_public") != "1" and not is_authed:
            if (q.get("api") or [""])[0] == "1" or (q.get("format") or [""])[0] == "json":
                self.send_json({"code": 0, "msg": "提取页未公开，请先登录后台或在设置中开启", "data": None}, 401, cors=True)
            else:
                self.redirect("/login")
            return

        force_refresh = (q.get("refresh") or [""])[0] == "1"
        source_id = (q.get("source_id") or [""])[0].strip() or None
        is_api = (q.get("api") or [""])[0] == "1"
        is_raw = (q.get("format") or [""])[0] == "json"

        if is_api or is_raw:
            try:
                bundle, state, age = source_sync.build_extract_bundle(source_id=source_id, use_cache=not force_refresh)
                cc = "no-store" if force_refresh else "public, max-age=120, stale-while-revalidate=600"
                hdrs = {"X-Cache": state, "X-Source-Age": str(age)}
                if is_raw:
                    self.send_json({"message": bundle["data"]["message"], "apps": bundle["data"]["apps"]}, cors=True, extra_headers=hdrs, cache_control=cc)
                else:
                    self.send_json(bundle, cors=True, extra_headers=hdrs, cache_control=cc)
            except Exception as e:
                self.send_json({"code": 0, "msg": "请求失败：" + repr(e)[:180], "data": None}, 502, cors=True)
            return

        notice = db.get_setting("extract_notice") or ""
        self.send_html(ui.render_extract_page(notice, authed=is_authed))

    def _serve_dl_proxy(self, token, q, head_only=False):
        """动态 302 代理：实时向 OpenList 获取最新 raw_url 或带签名的 /d/ 直链，零流量经本机。"""
        if not self._udid_allowed(q):
            self.send_text("forbidden: invalid udid", 403)
            return
        tok = urllib.parse.unquote(token).strip()
        entry = db.get_entry_by_token(tok)
        if not entry or entry.get("hidden"):
            self.send_text("not found", 404)
            return
        if entry.get("storage") == "local" and entry.get("file"):
            self._serve_file(entry["file"], head_only=head_only)
            return
        remote_path = entry.get("remote_path") or ""
        if not remote_path:
            # 兼容旧数据：回退到存储的 downloadURL
            try:
                fallback = json.loads(entry.get("data") or "{}").get("downloadURL") or ""
            except Exception:
                fallback = ""
            if fallback.startswith(("http://", "https://")):
                self.redirect(fallback, no_cache=True)
                return
            self.send_text("missing remote path", 404)
            return
        try:
            target_url, _ = openlist.resolve_direct_url(remote_path, prefer_raw=True)
            self.redirect(target_url, no_cache=True)
        except Exception as e:
            db.log("302 解析失败 {} {}".format(remote_path, repr(e)[:120]), "err")
            self.send_text("failed to resolve direct url", 502)

    def _serve_file(self, raw_name, head_only=False):
        fn = os.path.basename(urllib.parse.unquote(raw_name))
        if not fn or fn in (".", ".."):
            self.send_text("not found", 404)
            return
        real_root = os.path.realpath(config.FILES_DIR)
        target = os.path.realpath(os.path.join(config.FILES_DIR, fn))
        if os.path.commonpath([real_root, target]) != real_root or not os.path.isfile(target):
            self.send_text("not found", 404)
            return

        file_size = os.path.getsize(target)
        ascii_fn = re.sub(r"[^A-Za-z0-9._-]+", "_", fn) or "download.ipa"
        disposition = 'attachment; filename="{}"; filename*=UTF-8\'\'{}'.format(ascii_fn, urllib.parse.quote(fn, safe=""))
        ctype = mimetypes.guess_type(fn)[0] or "application/octet-stream"

        range_hdr = self.headers.get("Range", "")
        start, end = 0, file_size - 1
        code = 200
        if range_hdr and file_size > 0:
            m = re.match(r"^bytes=(\d*)-(\d*)$", range_hdr.strip())
            if m:
                s_str, e_str = m.group(1), m.group(2)
                if s_str:
                    start = int(s_str)
                    end = int(e_str) if e_str else file_size - 1
                elif e_str:
                    start = max(0, file_size - int(e_str))
                    end = file_size - 1
                if start > end or start >= file_size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */{}".format(file_size))
                    self.end_headers()
                    return
                end = min(end, file_size - 1)
                code = 206

        length = max(0, end - start + 1) if file_size > 0 else 0
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", disposition)
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", "bytes {}-{}/{}".format(start, end, file_size))
        self.send_header("Content-Length", str(length))
        self._sec_headers()
        self.end_headers()
        if head_only or length == 0:
            return
        remaining = length
        with open(target, "rb") as f:
            f.seek(start)
            while remaining > 0:
                chunk = f.read(min(config.HTTP_CHUNK_SIZE, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def do_HEAD(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        path = u.path.rstrip("/") or "/"
        if path in ("/appstore.json", "/appstore"):
            self._serve_appstore(q, route_path=path, head_only=True)
            return
        if path.startswith("/dl/"):
            self._serve_dl_proxy(path[4:], q, head_only=True)
            return
        if path.startswith("/files/"):
            self._serve_file(path[7:], head_only=True)
            return
        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path.rstrip("/") or "/"
        q = urllib.parse.parse_qs(u.query)

        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path in ("/appstore.json", "/appstore"):
            self._serve_appstore(q, route_path=path)
            return
        short_m = re.match(r"^/s/([0-9a-f]{12})$", path)
        if short_m:
            self._serve_short_link(short_m.group(1))
            return
        if path == "/extract":
            self._serve_extract(q)
            return
        if path.startswith("/dl/"):
            self._serve_dl_proxy(path[4:], q)
            return
        if path.startswith("/files/"):
            self._serve_file(path[7:])
            return
        if path == "/login":
            err = "密码错误，请重试" if (q.get("err") or [""])[0] == "1" else ""
            self.send_html(ui.render_login_page(err))
            return
        if not self.authed():
            if path.startswith("/api/"):
                self.send_json({"ok": False, "msg": "未登录"}, 401)
                return
            self.redirect("/login")
            return
        if path == "/logout":
            security.delete_session(self._session_token())
            self.redirect("/login", [("Set-Cookie", "session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")])
            return

        if path == "/api/status":
            with db.conn() as c:
                counts = {r["status"]: r["c"] for r in c.execute("SELECT status, COUNT(*) c FROM tasks GROUP BY status").fetchall()}
                rows = c.execute(
                    "SELECT id, name, version, status, stage, process_mode, msg, created, finished, report_json, app_json FROM tasks ORDER BY id DESC LIMIT 100"
                ).fetchall()
            tasks = []
            for r in rows:
                d = dict(r)
                d["can_retry"] = bool(d.pop("app_json", ""))
                rj = d.pop("report_json", "")
                if rj:
                    try:
                        d["report"] = json.loads(rj)
                    except Exception:
                        d["report"] = None
                else:
                    d["report"] = None
                tasks.append(d)
            self.send_json({
                "queued": counts.get("queued", 0),
                "running": counts.get("running", 0),
                "done": counts.get("done", 0),
                "failed": counts.get("failed", 0),
                "tasks": tasks,
            })
            return

        if path == "/api/openlist-local/status":
            st = openlist_local.get_status()
            st["saved_openlist_url"] = db.get_setting("openlist_url") or ""
            st["saved_openlist_path"] = db.get_setting("openlist_path") or ""
            st["has_saved_token"] = bool((db.get_setting("openlist_token") or "").strip())
            if (q.get("include_secrets") or [""])[0] == "1":
                st["saved_openlist_token"] = db.get_setting("openlist_token") or ""
            else:
                st.pop("admin_password", None)
            self.send_json(st)
            return

        flash = _read_flash(q)
        if path == "/":
            self._handle_dashboard(flash)
            return
        if path == "/sources":
            self.send_html(ui.render_page("上游源", "sources", ui.page_sources(db.list_sources()), flash))
            return
        if path == "/apps":
            self._handle_apps(q, flash)
            return
        if path == "/tasks":
            with db.conn() as c:
                tasks = [dict(r) for r in c.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 100").fetchall()]
            self.send_html(ui.render_page("任务", "tasks", ui.page_tasks(tasks), flash))
            return
        if path == "/settings":
            body = ui.page_settings(db.get_all_settings(), source_sync.public_base(self))
            self.send_html(ui.render_page("设置", "settings", body, flash))
            return

        self.send_html(ui.render_page("404", "", '<div class="card"><h2 class="card-title">页面不存在</h2><p class="page-sub">请返回 <a href="/">仪表盘</a>。</p></div>'), 404)

    def _handle_dashboard(self, flash):
        s = db.get_all_settings()
        sources = db.list_sources(enabled_only=True)
        with db.conn() as c:
            n_entries = c.execute("SELECT COUNT(*) c FROM entries WHERE hidden=0").fetchone()["c"]
            counts = {r["status"]: r["c"] for r in c.execute("SELECT status, COUNT(*) c FROM tasks GROUP BY status").fetchall()}
            recent_tasks = [dict(r) for r in c.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 8").fetchall()]
            logs = [dict(r) for r in c.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 35").fetchall()]
        ctx = {
            "settings": s,
            "source_url": source_sync.public_base(self) + "/appstore.json",
            "default_pw": security.is_default_password(),
            "n_entries": n_entries,
            "n_sources": len(sources),
            "n_auto": sum(1 for x in sources if x.get("auto_sync") == 1 and x.get("sync_scope") != "manual"),
            "n_active": counts.get("queued", 0) + counts.get("running", 0),
            "n_failed": counts.get("failed", 0),
            "recent_tasks": recent_tasks,
            "logs": logs,
        }
        self.send_html(ui.render_page("仪表盘", "dashboard", ui.page_dashboard(ctx), flash))

    def _handle_apps(self, q, flash):
        tab = (q.get("tab") or ["upstream"])[0]
        if tab == "library":
            entries = db.list_entries(include_hidden=True)
            body = ui.page_apps_library(entries, {}, db.get_setting("openlist_link_mode") or "proxy_302")
            self.send_html(ui.render_page("应用库", "apps", body, flash))
            return

        sources = db.list_sources(enabled_only=True)
        sel_id = (q.get("source_id") or ["0"])[0].strip()
        sel_type = (q.get("type") or [""])[0].strip()
        unlocked_only = (q.get("unlocked") or [""])[0] == "1"
        sort_dir = (q.get("sort") or ["desc"])[0].strip()
        kw = (q.get("q") or [""])[0].strip()
        refresh = (q.get("refresh") or [""])[0] == "1"

        with db.conn() as c:
            n_lib = c.execute("SELECT COUNT(*) c FROM entries").fetchone()["c"]
            synced = {(r["app_key"], r["version"]) for r in c.execute("SELECT app_key, version FROM entries").fetchall()}
            active = {
                ((r["bundle_id"] or r["name"]), r["version"]): r["status"]
                for r in c.execute("SELECT bundle_id, name, version, status FROM tasks WHERE status IN ('queued','running')").fetchall()
            }

        target_sources = [s for s in sources if str(s["id"]) == sel_id] if sel_id != "0" else sources
        all_apps = []
        errors = []
        warming_names = []
        cache_note = ""
        for src in target_sources:
            try:
                if refresh:
                    _, apps, st, age = source_sync.fetch_source_apps(src, use_cache=False, include_meta=True, timeout=25)
                else:
                    apps, st, age = source_sync.get_cached_apps_nonblocking(src)
                    if apps is None:
                        warming_names.append(src["name"])
                        continue
                all_apps.extend(apps)
                if not cache_note:
                    cache_note = "{} ({}s)".format(st, age)
            except Exception as e:
                errors.append("[{}] {}".format(src["name"], repr(e)[:120]))

        types_present = sorted({str(a.get("type") or "1") for a in all_apps})
        filtered = all_apps
        if sel_type:
            filtered = [a for a in filtered if str(a.get("type") or "") == sel_type]
        if unlocked_only:
            filtered = [a for a in filtered if a.get("_unlocked")]
        if kw:
            kw_l = kw.lower()
            filtered = [
                a for a in filtered
                if kw_l in a["name"].lower()
                or kw_l in a["bundleIdentifier"].lower()
                or kw_l in (a.get("versionDescription") or "").lower()
            ]
        filtered.sort(key=lambda a: (a.get("versionDate") or ""), reverse=(sort_dir != "asc"))
        show = filtered[:100]
        subtitle = "共 {} 个（总 {} 个），显示 {} 个{}".format(
            len(filtered), len(all_apps), len(show), (" · 缓存 " + cache_note) if cache_note else ""
        )

        body = ui.page_apps_upstream({
            "sources": sources,
            "selected_source_id": sel_id,
            "selected_type": sel_type,
            "types_present": types_present,
            "unlocked_only": unlocked_only,
            "sort_dir": sort_dir,
            "kw": kw,
            "apps": show,
            "error": "；".join(errors),
            "warming_names": warming_names,
            "synced": synced,
            "active": active,
            "n_lib": n_lib,
            "subtitle": subtitle,
        })
        self.send_html(ui.render_page("应用库", "apps", body, flash))

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        try:
            form = self.read_form()
        except ValueError as e:
            self.send_text(str(e), 400)
            return

        if path == "/login":
            client_ip = (self.headers.get("X-Forwarded-For") or self.client_address[0] or "").split(",", 1)[0].strip()
            allowed, wait_sec = security.check_login_allowed(client_ip)
            if not allowed:
                self.send_html(ui.render_login_page("尝试次数过多，请 {} 秒后重试".format(wait_sec)), 429)
                return
            pw = (form.get("password") or [""])[0]
            ok, needs_upgrade = security.verify_password(pw, db.get_setting("admin_password_hash"))
            if ok:
                security.clear_login_failures(client_ip)
                if needs_upgrade:
                    db.set_setting("admin_password_hash", security.hash_password(pw))
                tok = security.create_session()
                cookie = "session={}; Path=/; Max-Age={}; HttpOnly; SameSite=Lax".format(tok, config.SESSION_TTL_SECONDS)
                if self._is_https():
                    cookie += "; Secure"
                self.redirect("/", [("Set-Cookie", cookie)])
            else:
                security.record_login_failure(client_ip)
                self.redirect("/login?err=1")
            return

        if not self.authed():
            if path.startswith("/api/"):
                self.send_json({"ok": False, "msg": "未登录"}, 401)
            else:
                self.redirect("/login")
            return

        if path == "/logout":
            security.delete_session(self._session_token())
            self.redirect("/login", [("Set-Cookie", "session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")])
            return

        # --- JSON API ---
        if path == "/api/test-source":
            import time as _t
            raw_input = (form.get("url") or [""])[0].strip()
            udid = (form.get("udid") or [""])[0].strip()
            t0 = _t.monotonic()
            try:
                _, url = config.parse_source_input(raw_input)
                raw = source_sync.fetch_raw_source(url, udid, use_cache=False, timeout=20)
                n = len(raw.get("apps") or [])
                elapsed = _t.monotonic() - t0
                src_title = (raw.get("name") or "").strip()
                if n > 0:
                    suffix = "（{}，{:.1f}s）".format(src_title, elapsed) if src_title else "（{:.1f}s）".format(elapsed)
                    self.send_json({"ok": True, "msg": "成功：返回 {} 个应用{}".format(n, suffix)})
                else:
                    self.send_json({"ok": False, "msg": "未解锁或无应用：{:.1f}s，message={}".format(elapsed, raw.get("message", ""))})
            except Exception as e:
                elapsed = _t.monotonic() - t0
                msg = "测试失败（{:.1f}s）：{}".format(elapsed, repr(e)[:180])
                db.log("上游测试失败：{}".format(msg), "err")
                self.send_json({"ok": False, "msg": msg})
            return

        if path == "/api/test-openlist":
            ol_url = (form.get("openlist_url") or [db.get_setting("openlist_url")])[0].strip()
            pub_url = (form.get("openlist_public_url") or [db.get_setting("openlist_public_url")])[0].strip()
            token = (form.get("openlist_token") or [db.get_setting("openlist_token")])[0].strip()
            ol_path = (form.get("openlist_path") or [db.get_setting("openlist_path")])[0].strip()
            full = (form.get("full") or ["0"])[0] == "1"
            try:
                ok, msg = openlist.self_test(ol_url, pub_url, token, ol_path, full_write_test=full)
                db.log("OpenList 自检：" + msg, "ok" if ok else "warn")
                self.send_json({"ok": ok, "msg": msg})
            except Exception as e:
                msg = "测试失败：{}".format(repr(e)[:200])
                db.log("OpenList 自检：" + msg, "err")
                self.send_json({"ok": False, "msg": msg})
            return

        if path == "/api/openlist-dirs":
            ol_url = (form.get("openlist_url") or [db.get_setting("openlist_url")])[0].strip()
            token = (form.get("openlist_token") or [db.get_setting("openlist_token")])[0].strip()
            base_dir = (form.get("dir") or ["/"])[0].strip() or "/"
            try:
                norm = config.normalize_openlist_path(base_dir) or "/"
                res = openlist.fs_list(ol_url, token, norm, refresh=True, timeout=20)
                if res.get("code") != 200:
                    self.send_json({"ok": False, "msg": "OpenList 返回：{} {}".format(res.get("code"), res.get("message", ""))})
                    return
                content = (res.get("data") or {}).get("content") or []
                dirs = [
                    config.join_remote_path(norm, o["name"])
                    for o in content
                    if o.get("is_dir") and o.get("name")
                ]
                self.send_json({"ok": True, "path": norm, "dirs": sorted(dirs)})
            except Exception as e:
                self.send_json({"ok": False, "msg": "读取目录失败：{}".format(repr(e)[:160])})
            return

        if path == "/api/openlist-local/install":
            port = config.parse_int((form.get("port") or ["5244"])[0], 5244, 1024, 65535)
            mirror = (form.get("mirror_prefix") or [""])[0].strip()
            admin_pw = (form.get("admin_password") or [""])[0].strip()
            if mirror:
                try:
                    config.validate_http_url(mirror)
                except ValueError as e:
                    self.send_json({"ok": False, "msg": str(e)})
                    return
            if admin_pw and len(admin_pw) < 6:
                self.send_json({"ok": False, "msg": "OpenList 管理员密码至少需要 6 位"})
                return
            ok, msg = openlist_local.start_install_async(port=port, mirror_prefix=mirror, admin_password=admin_pw)
            self.send_json({"ok": ok, "msg": msg, "state": openlist_local.get_install_state()})
            return

        if path == "/api/openlist-local/control":
            action = (form.get("action") or [""])[0].strip()
            if action == "start":
                ok, msg = openlist_local.start_managed()
            elif action == "stop":
                ok, msg = openlist_local.stop_managed()
            elif action == "restart":
                ok, msg = openlist_local.restart_managed()
            else:
                self.send_json({"ok": False, "msg": "不支持的操作"})
                return
            self.send_json({"ok": ok, "msg": msg})
            return

        if path == "/api/openlist-local/scan":
            ol_url = (form.get("openlist_url") or [db.get_setting("openlist_url")])[0].strip()
            token = (form.get("openlist_token") or [db.get_setting("openlist_token")])[0].strip()
            auto_apply = (form.get("auto_apply") or ["1"])[0] != "0"
            self.send_json(openlist_local.scan_storages(ol_url=ol_url, token=token, auto_apply=auto_apply))
            return

        if path == "/api/openlist-local/optimize":
            ol_url = (form.get("openlist_url") or [db.get_setting("openlist_url")])[0].strip()
            token = (form.get("openlist_token") or [db.get_setting("openlist_token")])[0].strip()
            storage_id = (form.get("storage_id") or [""])[0].strip()
            if not storage_id:
                self.send_json({"ok": False, "msg": "缺少存储 ID"})
                return
            ok, msg = openlist_local.optimize_storage_302(storage_id, ol_url=ol_url, token=token)
            self.send_json({"ok": ok, "msg": msg})
            return

        if path == "/api/scan-plugin":
            dl_url = (form.get("url") or [""])[0].strip()
            try:
                report = pipeline.scan_remote_app(dl_url)
                self.send_json({"ok": True, "report": report})
            except Exception as e:
                self.send_json({"ok": False, "msg": repr(e)[:200]})
            return

        if path == "/api/add-plugin":
            plugin = (form.get("plugin") or [""])[0].strip()
            if not plugin:
                self.send_json({"ok": False, "added": False})
                return
            current = config.parse_plugin_rules(db.get_setting("plugins"))
            if plugin in current:
                self.send_json({"ok": True, "added": False})
                return
            current.append(plugin)
            db.set_setting("plugins", "\n".join(current))
            db.log("已添加插件移除规则：{}".format(plugin), "ok")
            self.send_json({"ok": True, "added": True})
            return

        # --- 表单操作 ---
        if path == "/sources/save":
            raw_id = (form.get("id") or [""])[0].strip()
            sid = int(raw_id) if raw_id.isdigit() else None
            try:
                payload = {k: (form.get(k) or [""])[0] for k in (
                    "name", "url", "udid", "enabled", "process_mode",
                    "sync_scope", "sync_limit", "sync_since", "target_dir", "plugins_extra", "exclude_apps", "auto_sync",
                )}
                saved_id = db.save_source(payload, source_id=sid)
                saved_src = db.get_source(saved_id)
                if saved_src and saved_src.get("enabled"):
                    source_sync.warm_source_async(saved_src)
                db.log("上游源已保存：{}（正在后台预热缓存）".format(saved_src["name"] if saved_src else saved_id), "ok")
                self.redirect(_flash_url("/sources", "上游源已保存，正在后台预热缓存", "ok"))
            except Exception as e:
                self.redirect(_flash_url("/sources", "保存失败：{}".format(e), "err"))
            return

        if path == "/sources/delete":
            raw_id = (form.get("id") or [""])[0].strip()
            if raw_id.isdigit():
                db.delete_source(int(raw_id))
                source_sync.invalidate_cache(int(raw_id))
                db.log("已删除上游源 #{}".format(raw_id))
            self.redirect(_flash_url("/sources", "上游源已删除", "ok"))
            return

        if path == "/sources/sync":
            raw_id = (form.get("id") or [""])[0].strip()
            src = db.get_source(int(raw_id)) if raw_id.isdigit() else None
            if not src:
                self.redirect(_flash_url("/sources", "未找到该上游源", "err"))
                return
            try:
                _, added, skipped_ex, skipped_dup = pipeline.sync_source(src)
                msg = "[{}] 已排队 {} 个新任务（跳过已收录 {} / 重复 {}）".format(src["name"], added, skipped_ex, skipped_dup)
                self.redirect(_flash_url("/tasks", msg, "ok"))
            except Exception as e:
                self.redirect(_flash_url("/sources", "同步失败：{}".format(repr(e)[:150]), "err"))
            return

        if path == "/sync-all":
            n_src, added, errs = pipeline.sync_all_enabled(auto_only=False)
            kind = "ok" if errs == 0 else ("warn" if added > 0 else "err")
            self.redirect(_flash_url("/tasks", "已检查 {} 个源：新增 {} 个任务，失败 {} 个源".format(n_src, added, errs), kind))
            return

        if path == "/run-one":
            sid = config.parse_int((form.get("source_id") or ["0"])[0], 0)
            name = (form.get("name") or [""])[0].strip()
            bid = (form.get("bundle_id") or [""])[0].strip()
            ver = (form.get("version") or [""])[0].strip()
            mode = (form.get("mode") or ["deep"])[0].strip()
            src = db.get_source(sid) if sid else None
            if not src:
                self.redirect(_flash_url("/apps", "上游源不存在", "err"))
                return
            try:
                _, apps = source_sync.fetch_source_apps(src, use_cache=True)
                matched = next(
                    (a for a in apps if ((bid and a["bundleIdentifier"] == bid) or (not bid and a["name"] == name)) and (not ver or a["version"] == ver)),
                    None,
                )
                if not matched:
                    self.redirect(_flash_url("/apps", "未在上游源找到该应用，请刷新缓存后重试", "warn"))
                    return
                _, created = pipeline.enqueue(matched, source=src, process_mode=mode, force=False)
                mode_label = "原样搬运" if mode == "passthrough" else "深度移除"
                msg = "已排队 {} v{}（{}）".format(matched["name"], matched["version"], mode_label) if created else "该版本已在队列中"
                self.redirect(_flash_url("/tasks", msg, "ok" if created else "warn"))
            except Exception as e:
                self.redirect(_flash_url("/apps", "排队失败：{}".format(repr(e)[:150]), "err"))
            return

        if path == "/entries/update":
            eid = config.parse_int((form.get("id") or ["0"])[0], 0)
            try:
                db.update_entry_meta(
                    eid,
                    (form.get("custom_name") or [""])[0],
                    (form.get("custom_icon") or [""])[0],
                    (form.get("custom_desc") or [""])[0],
                    (form.get("hidden") or ["0"])[0] == "1",
                )
                self.redirect(_flash_url("/apps?tab=library", "应用元数据已更新", "ok"))
            except Exception as e:
                self.redirect(_flash_url("/apps?tab=library", "更新失败：{}".format(e), "err"))
            return

        if path == "/entries/delete":
            eid = config.parse_int((form.get("id") or ["0"])[0], 0)
            del_remote = (form.get("delete_remote") or ["0"])[0] == "1"
            entry = db.get_entry(eid)
            if entry:
                with db.conn() as c:
                    c.execute("DELETE FROM entries WHERE id=?", (eid,))
                if entry.get("file"):
                    fp = os.path.join(config.FILES_DIR, os.path.basename(entry["file"]))
                    if os.path.isfile(fp):
                        try:
                            os.remove(fp)
                        except OSError:
                            pass
                if del_remote and entry.get("remote_path"):
                    try:
                        r_dir = os.path.dirname(entry["remote_path"]) or "/"
                        r_name = os.path.basename(entry["remote_path"])
                        openlist.fs_remove(db.get_setting("openlist_url"), db.get_setting("openlist_token"), r_dir, [r_name])
                    except Exception as e:
                        db.log("移除网盘文件失败 {} {}".format(entry["remote_path"], repr(e)[:100]), "warn")
                db.log("已移除收录 {} v{}".format(entry["name"], entry["version"]))
            self.redirect(_flash_url("/apps?tab=library", "已移除应用", "ok"))
            return

        if path == "/retry-task":
            tid = config.parse_int((form.get("id") or ["0"])[0], 0)
            with db.conn() as c:
                row = c.execute("SELECT app_json, source_id, process_mode, name FROM tasks WHERE id=?", (tid,)).fetchone()
            if not row or not row["app_json"]:
                self.redirect(_flash_url("/tasks", "该任务缺少原始数据，无法重试", "warn"))
                return
            app = json.loads(row["app_json"])
            src = db.get_source(row["source_id"]) if row["source_id"] else None
            _, created = pipeline.enqueue(app, source=src, process_mode=row["process_mode"], force=True)
            self.redirect(_flash_url("/tasks", "已重新排队 {}".format(row["name"]) if created else "排队失败", "ok"))
            return

        if path == "/cancel-task":
            tid = config.parse_int((form.get("id") or ["0"])[0], 0)
            with db.conn() as c:
                c.execute("UPDATE tasks SET status='failed', stage='failed', msg='已手动取消', finished=? WHERE id=? AND status='queued'", (config.now_hms(), tid))
            self.redirect(_flash_url("/tasks", "已取消排队任务", "ok"))
            return

        if path == "/clear-tasks":
            with db.conn() as c:
                n = c.execute("DELETE FROM tasks WHERE status IN ('done','failed')").rowcount
            db.log("已清理 {} 条历史任务".format(n))
            self.redirect(_flash_url("/tasks", "已清理 {} 条历史任务".format(n), "ok"))
            return

        if path == "/clear-logs":
            with db.conn() as c:
                c.execute("DELETE FROM logs")
            self.redirect(_flash_url("/", "日志已清空", "ok"))
            return

        if path == "/settings":
            try:
                updates = {}
                for k in config.ALLOWED_SETTINGS_KEYS:
                    if k in CHECKBOX_KEYS:
                        updates[k] = "1" if k in form and (form[k][0] in ("1", "on", "true")) else "0"
                    elif k in form:
                        updates[k] = form[k][0].strip()

                for uk in ("openlist_url", "openlist_public_url", "source_icon", "deploy_source_url", "public_base", "webhook_url"):
                    if updates.get(uk):
                        updates[uk] = config.validate_http_url(updates[uk])
                if "openlist_path" in updates:
                    updates["openlist_path"] = config.normalize_openlist_path(updates["openlist_path"])
                if "openlist_verify_retries" in updates:
                    updates["openlist_verify_retries"] = str(config.parse_int(updates["openlist_verify_retries"], 3, 1, 10))
                if "openlist_verify_delay" in updates:
                    updates["openlist_verify_delay"] = str(config.parse_int(updates["openlist_verify_delay"], 2, 0, 15))
                if "max_retries" in updates:
                    updates["max_retries"] = str(config.parse_int(updates["max_retries"], 1, 0, 5))
                if "download_threads" in updates:
                    updates["download_threads"] = str(config.parse_int(updates["download_threads"], 4, 1, 8))
                if "max_ipa_size_mb" in updates:
                    updates["max_ipa_size_mb"] = str(config.parse_int(updates["max_ipa_size_mb"], 0, 0, 10240))
                if "schedule_interval_hours" in updates:
                    updates["schedule_interval_hours"] = str(config.parse_int(updates["schedule_interval_hours"], 6, 1, 168))
                if updates.get("schedule_time"):
                    norm_t = config.normalize_time_hhmm(updates["schedule_time"])
                    if not norm_t:
                        raise ValueError("定时时间格式不正确，请使用 HH:MM（例如 03:00）")
                    updates["schedule_time"] = norm_t
                if updates.get("storage") and updates["storage"] not in ("openlist", "local"):
                    updates["storage"] = "openlist"
                if updates.get("openlist_link_mode") and updates["openlist_link_mode"] not in ("proxy_302", "openlist_d", "raw_url"):
                    updates["openlist_link_mode"] = "proxy_302"
                if updates.get("default_process_mode") and updates["default_process_mode"] not in ("deep", "passthrough"):
                    updates["default_process_mode"] = "deep"

                new_pw = (form.get("new_password") or [""])[0]
                if new_pw:
                    if len(new_pw) < 6:
                        raise ValueError("新密码长度至少为 6 位")
                    updates["admin_password_hash"] = security.hash_password(new_pw)

                db.set_settings_bulk(updates)
                source_sync.invalidate_norm_cache()
                db.log("系统设置已更新", "ok")
                self.redirect(_flash_url("/settings", "设置已保存", "ok"))
            except Exception as e:
                self.redirect(_flash_url("/settings", str(e), "err"))
            return

        self.send_html("not found", 404)


def run_server(host=None, port=None):
    db.init_db()
    pipeline.start_background_threads()
    bind_host = host or config.HOST
    bind_port = int(port or config.PORT)
    db.log("启动 v2 服务 host={} port={}".format(bind_host, bind_port), "ok")
    server = ThreadingHTTPServer((bind_host, bind_port), Handler)
    server.daemon_threads = True
    server.serve_forever()
