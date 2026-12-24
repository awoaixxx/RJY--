"""本机 OpenList 一键安装、托管启停、推荐参数自动配置与挂载存储自动扫描/302 优化。"""

import json
import os
import platform
import re
import secrets
import shutil
import signal
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.parse
import urllib.request

from . import config, db, openlist

RELEASE_BASE_URL = "https://github.com/OpenListTeam/OpenList/releases/latest/download"
DEFAULT_PORT = 5244

_lock = threading.Lock()
_install_state = {
    "installing": False,
    "stage": "idle",   # idle | detecting | downloading | extracting | starting | configuring | done | error
    "msg": "",
    "error": "",
    "progress_pct": 0,
    "downloaded_mb": 0.0,
    "total_mb": 0.0,
}


def _paths():
    base = os.path.join(config.DATA_DIR, "openlist")
    return {
        "dir": base,
        "bin": os.path.join(base, "openlist"),
        "data": os.path.join(base, "data"),
        "log": os.path.join(base, "openlist.log"),
        "pid": os.path.join(base, "openlist.pid"),
        "cfg": os.path.join(base, "data", "config.json"),
    }


def detect_arch():
    m = (platform.machine() or "").lower()
    if m in ("x86_64", "amd64"):
        return "amd64"
    if m in ("aarch64", "arm64"):
        return "arm64"
    return ""


def _set_install_state(**kw):
    with _lock:
        _install_state.update(kw)


def get_install_state():
    with _lock:
        return dict(_install_state)


def _read_pid():
    pid_file = _paths()["pid"]
    if not os.path.isfile(pid_file):
        return 0
    try:
        pid = int(open(pid_file, "r", encoding="utf-8").read().strip())
        return pid if pid > 0 else 0
    except Exception:
        return 0


def _pid_alive(pid):
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def find_existing_binary():
    p = _paths()["bin"]
    if os.path.isfile(p) and os.access(p, os.X_OK):
        return p, True
    sys_bin = shutil.which("openlist")
    if sys_bin:
        return sys_bin, False
    for cand in ("/opt/openlist/openlist", "/usr/local/bin/openlist"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand, False
    return "", False


def probe_http(ol_url, timeout=2.0):
    try:
        base = config.validate_http_url(ol_url).rstrip("/")
    except Exception:
        return False, ""
    try:
        req = urllib.request.Request(base + "/api/public/settings", headers={"User-Agent": config.USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode("utf-8", "ignore") or "{}")
            ver = ((body.get("data") or {}).get("version") or "").strip() if isinstance(body.get("data"), dict) else ""
            return body.get("code") == 200 or r.status == 200, ver
    except Exception:
        return False, ""


def _wait_ready(ol_url, timeout_sec=25):
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        ok, ver = probe_http(ol_url, timeout=1.5)
        if ok:
            return True, ver
        time.sleep(0.5)
    return False, ""


def _get_managed_port():
    return config.parse_int(db.get_setting("openlist_local_port"), DEFAULT_PORT, 1024, 65535)


def _normalize_mirror_prefix(mirror_prefix):
    mp = (mirror_prefix or "").strip()
    if not mp:
        return ""
    mp = config.validate_http_url(mp)
    return mp if mp.endswith("/") else (mp + "/")


def _extract_openlist_binary(tar_path, dest_bin):
    """安全解压：只提取名为 openlist 的普通文件，防止路径穿越。"""
    tmp_bin = dest_bin + ".new"
    found = False
    with tarfile.open(tar_path, "r:gz") as tf:
        for member in tf.getmembers():
            base = os.path.basename(member.name.replace("\\", "/"))
            if member.isfile() and base == "openlist":
                src = tf.extractfile(member)
                if src is None:
                    continue
                with src, open(tmp_bin, "wb") as out:
                    shutil.copyfileobj(src, out, config.HTTP_CHUNK_SIZE)
                os.chmod(tmp_bin, 0o755)
                os.replace(tmp_bin, dest_bin)
                found = True
                break
    if not found:
        if os.path.exists(tmp_bin):
            os.remove(tmp_bin)
        raise RuntimeError("压缩包中未找到 openlist 可执行文件")


def _update_config_port(cfg_path, port):
    if not os.path.isfile(cfg_path):
        return False
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        scheme = cfg.get("scheme") if isinstance(cfg.get("scheme"), dict) else {}
        if int(scheme.get("http_port") or DEFAULT_PORT) == int(port):
            return False
        scheme["http_port"] = int(port)
        cfg["scheme"] = scheme
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        return True
    except Exception:
        return False


def _run_cli(bin_path, data_dir, args, cwd, timeout=25):
    cmd = [bin_path] + list(args) + ["--data", data_dir]
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    return res.returncode, out


def _parse_admin_token(cli_output):
    m = re.search(r"Admin token:\s*(\S+)", cli_output or "", re.I)
    if m:
        return m.group(1).strip()
    m2 = re.search(r"(openlist-[A-Za-z0-9_\-]{12,}|alist-[A-Za-z0-9_\-]{12,})", cli_output or "")
    if m2:
        return m2.group(1).strip()
    return ""


def start_managed(port=None):
    p = _paths()
    if not (os.path.isfile(p["bin"]) and os.access(p["bin"], os.X_OK)):
        return False, "本机托管 OpenList 尚未安装"
    port = config.parse_int(port if port is not None else _get_managed_port(), DEFAULT_PORT, 1024, 65535)
    ol_url = "http://127.0.0.1:{}".format(port)
    if probe_http(ol_url, timeout=1.2)[0]:
        return True, "OpenList 已在 {} 运行".format(ol_url)
    os.makedirs(p["data"], exist_ok=True)
    had_cfg = os.path.isfile(p["cfg"])
    if had_cfg:
        _update_config_port(p["cfg"], port)

    def _spawn():
        log_f = open(p["log"], "ab")
        try:
            proc = subprocess.Popen(
                [p["bin"], "server", "--data", p["data"]],
                cwd=p["dir"],
                stdout=log_f,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        finally:
            log_f.close()
        with open(p["pid"], "w", encoding="utf-8") as f:
            f.write(str(proc.pid))

    _spawn()
    if not had_cfg and port != DEFAULT_PORT:
        deadline = time.time() + 10
        while time.time() < deadline and not os.path.isfile(p["cfg"]):
            time.sleep(0.3)
        if os.path.isfile(p["cfg"]):
            stop_managed()
            _update_config_port(p["cfg"], port)
            _spawn()
    ok, ver = _wait_ready(ol_url, timeout_sec=25)
    if not ok:
        return False, "启动超时，请检查日志：{}".format(p["log"])
    return True, "OpenList 已启动（{}，版本 {}）".format(ol_url, ver or "未知")


def stop_managed():
    pid = _read_pid()
    p = _paths()
    if pid and _pid_alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        deadline = time.time() + 8
        while time.time() < deadline and _pid_alive(pid):
            time.sleep(0.3)
        if _pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    if os.path.exists(p["pid"]):
        try:
            os.remove(p["pid"])
        except OSError:
            pass
    return True, "已停止托管 OpenList"


def restart_managed(port=None):
    stop_managed()
    time.sleep(0.4)
    return start_managed(port=port)


def apply_recommended_rjy_settings(ol_url, token):
    """自动写入 RJY 推荐的 OpenList 302 直链相关设置。"""
    updates = {
        "storage": "openlist",
        "openlist_url": ol_url,
        "openlist_link_mode": "proxy_302",
        "openlist_delete_old": "1",
        "openlist_as_task": "0",
        "openlist_verify_retries": "3",
        "openlist_verify_delay": "2",
    }
    if token:
        updates["openlist_token"] = token
    db.set_settings_bulk(updates)
    return updates


def _install_worker(port, mirror_prefix, admin_password):
    tmp_tar = ""
    try:
        _set_install_state(installing=True, stage="detecting", msg="检测系统架构与现有 OpenList…", error="", progress_pct=5, downloaded_mb=0.0, total_mb=0.0)
        arch = detect_arch()
        if not arch:
            raise RuntimeError("暂不支持当前 CPU 架构（{}），请使用 Docker 或手动安装 OpenList".format(platform.machine()))

        ol_url = "http://127.0.0.1:{}".format(port)
        already_up, exist_ver = probe_http(ol_url, timeout=1.5)
        if already_up:
            apply_recommended_rjy_settings(ol_url, db.get_setting("openlist_token"))
            _set_install_state(
                installing=False, stage="done", progress_pct=100,
                msg="检测到 {} 已运行 OpenList（{}），已自动切换为 OpenList + 动态 /dl/ 302 模式。如未填 Token 请在下方填写。".format(ol_url, exist_ver or "在线"),
            )
            return

        p = _paths()
        os.makedirs(p["data"], exist_ok=True)
        asset_name = "openlist-linux-{}.tar.gz".format(arch)
        dl_url = "{}/{}".format(RELEASE_BASE_URL, asset_name)
        if mirror_prefix:
            dl_url = _normalize_mirror_prefix(mirror_prefix) + dl_url

        if not (os.path.isfile(p["bin"]) and os.access(p["bin"], os.X_OK)):
            _set_install_state(stage="downloading", msg="正在下载 {}…".format(asset_name), progress_pct=10)
            fd, tmp_tar = tempfile.mkstemp(prefix="rjy_ol_", suffix=".tar.gz")
            os.close(fd)
            req = urllib.request.Request(dl_url, headers={"User-Agent": config.USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp_tar, "wb") as out:
                total = config.parse_int(r.headers.get("Content-Length"), 0, 0, 2 * 1024 ** 3)
                got = 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    got += len(chunk)
                    if total > 0:
                        pct = 10 + int(got * 55 / total)
                        _set_install_state(
                            progress_pct=min(65, pct),
                            downloaded_mb=round(got / 1048576, 1),
                            total_mb=round(total / 1048576, 1),
                            msg="正在下载 OpenList ({:.1f} / {:.1f} MB)…".format(got / 1048576, total / 1048576),
                        )
                    else:
                        _set_install_state(
                            downloaded_mb=round(got / 1048576, 1),
                            msg="正在下载 OpenList ({:.1f} MB)…".format(got / 1048576),
                        )

            _set_install_state(stage="extracting", msg="正在解压 OpenList 二进制…", progress_pct=70)
            _extract_openlist_binary(tmp_tar, p["bin"])

        _set_install_state(stage="starting", msg="正在首次启动 OpenList 并初始化数据库…", progress_pct=78)
        ok, msg = start_managed(port=port)
        if not ok:
            # 首次生成 config.json 后若端口不是 5244，自动改端口重启一次
            if port != DEFAULT_PORT and _update_config_port(p["cfg"], port):
                ok, msg = restart_managed(port=port)
        if not ok:
            raise RuntimeError(msg)

        _set_install_state(stage="configuring", msg="正在设置管理员密码、获取 Token 并开启推荐设置…", progress_pct=90)
        pw = (admin_password or "").strip() or (db.get_setting("openlist_local_password") or "").strip() or secrets.token_urlsafe(10)
        rc_pw, out_pw = _run_cli(p["bin"], p["data"], ["admin", "set", pw], cwd=p["dir"])
        if rc_pw != 0:
            raise RuntimeError("设置 OpenList 管理员密码失败：{}".format(out_pw[:200]))

        rc_tok, out_tok = _run_cli(p["bin"], p["data"], ["admin", "token"], cwd=p["dir"])
        token = _parse_admin_token(out_tok)
        if rc_tok != 0 or not token:
            raise RuntimeError("读取 OpenList Token 失败：{}".format(out_tok[:200]))

        db.set_settings_bulk({
            "openlist_local_managed": "1",
            "openlist_local_autostart": "1",
            "openlist_local_port": str(port),
            "openlist_local_password": pw,
        })
        apply_recommended_rjy_settings(ol_url, token)

        db.log("已一键安装并启动本机 OpenList（{}），已自动配置 Token 与动态 /dl/ 302 模式".format(ol_url), "ok")
        _set_install_state(
            installing=False, stage="done", progress_pct=100, error="",
            msg="安装完成！OpenList 已启动并自动填好地址、Token 与 302 直链策略。请登录 OpenList 添加网盘存储，添加后本页面会自动扫描识别。",
        )
    except Exception as e:
        err = str(e)[:260]
        db.log("一键安装 OpenList 失败：{}".format(err), "err")
        _set_install_state(installing=False, stage="error", error=err, msg="安装失败：" + err)
    finally:
        if tmp_tar and os.path.exists(tmp_tar):
            try:
                os.remove(tmp_tar)
            except OSError:
                pass


def start_install_async(port=None, mirror_prefix="", admin_password=""):
    with _lock:
        if _install_state["installing"]:
            return False, "正在安装中，请稍候"
        _install_state.update({
            "installing": True, "stage": "detecting", "msg": "准备安装…", "error": "",
            "progress_pct": 2, "downloaded_mb": 0.0, "total_mb": 0.0,
        })
    p_num = config.parse_int(port if port is not None else _get_managed_port(), DEFAULT_PORT, 1024, 65535)
    t = threading.Thread(
        target=_install_worker,
        args=(p_num, mirror_prefix, admin_password),
        daemon=True,
        name="rjy-openlist-install",
    )
    t.start()
    return True, "已开始后台安装 OpenList"


def get_status(configured_url=None):
    ol_url = (configured_url or db.get_setting("openlist_url") or "").strip() or "http://127.0.0.1:{}".format(_get_managed_port())
    bin_path, is_managed_bin = find_existing_binary()
    pid = _read_pid()
    pid_running = _pid_alive(pid)
    reachable, version = probe_http(ol_url, timeout=1.5)
    p = _paths()
    port = _get_managed_port()
    saved_pw = db.get_setting("openlist_local_password") or ""
    return {
        "installed": bool(bin_path) or reachable,
        "managed": is_managed_bin and db.get_setting("openlist_local_managed") == "1",
        "bin_path": bin_path,
        "data_dir": p["data"],
        "running": pid_running or reachable,
        "reachable": reachable,
        "pid": pid if pid_running else 0,
        "url": ol_url,
        "port": port,
        "version": version,
        "arch": detect_arch() or platform.machine(),
        "auto_start": db.get_setting("openlist_local_autostart") != "0",
        "admin_user": "admin",
        "has_admin_password": bool(saved_pw),
        "admin_password": saved_pw,
        "install": get_install_state(),
    }


def scan_storages(ol_url=None, token=None, auto_apply=True):
    """扫描 OpenList 已挂载存储，检查 302 设置并在只有一个启用存储时自动填充默认上传目录。"""
    url = (ol_url or db.get_setting("openlist_url") or "").strip()
    tok = (token or db.get_setting("openlist_token") or "").strip()
    if not url or not tok:
        return {"ok": False, "msg": "请先配置 OpenList 地址和 Token", "storages": [], "applied_path": ""}

    storages = []
    source = "admin"
    try:
        res = openlist.admin_list_storages(url, tok, timeout=15)
        if res.get("code") == 200:
            raw_list = (res.get("data") or {}).get("content") or []
            for st in raw_list:
                mp = config.normalize_openlist_path(st.get("mount_path") or "/") or "/"
                disabled = bool(st.get("disabled"))
                web_proxy = bool(st.get("web_proxy"))
                policy = str(st.get("webdav_policy") or "")
                issues = []
                if disabled:
                    issues.append("已禁用")
                if web_proxy:
                    issues.append("Web 代理未关闭（下载会走服务器流量）")
                if policy and policy != "302_redirect":
                    issues.append("WebDAV 策略为 {}（建议改为 302_redirect）".format(policy))
                storages.append({
                    "id": st.get("id"),
                    "mount_path": mp,
                    "driver": str(st.get("driver") or ""),
                    "status": str(st.get("status") or ""),
                    "disabled": disabled,
                    "web_proxy": web_proxy,
                    "webdav_policy": policy,
                    "optimal": (not disabled and not web_proxy and policy == "302_redirect"),
                    "issues": issues,
                    "can_optimize": (st.get("id") is not None and not disabled and (web_proxy or policy != "302_redirect")),
                })
        else:
            source = "fs"
    except Exception:
        source = "fs"

    if source == "fs":
        try:
            fs_res = openlist.fs_list(url, tok, "/", refresh=True, timeout=15)
            if fs_res.get("code") != 200:
                return {"ok": False, "msg": "OpenList 返回：{} {}".format(fs_res.get("code"), fs_res.get("message", "")), "storages": [], "applied_path": ""}
            content = (fs_res.get("data") or {}).get("content") or []
            for o in content:
                if o.get("is_dir") and o.get("name"):
                    mp = config.join_remote_path("/", o["name"])
                    storages.append({
                        "id": None,
                        "mount_path": mp,
                        "driver": "目录（非管理员接口）",
                        "status": "work",
                        "disabled": False,
                        "web_proxy": None,
                        "webdav_policy": "",
                        "optimal": None,
                        "issues": [],
                        "can_optimize": False,
                    })
        except Exception as e:
            return {"ok": False, "msg": "扫描存储失败：{}".format(repr(e)[:160]), "storages": [], "applied_path": ""}

    storages.sort(key=lambda x: x["mount_path"])
    applied_path = ""
    enabled = [s for s in storages if not s.get("disabled") and s["mount_path"] != "/"]
    cur_path = config.normalize_openlist_path(db.get_setting("openlist_path") or "")
    if auto_apply and len(enabled) == 1 and cur_path in ("", "/ipa-pipeline"):
        suggested = config.join_remote_path(enabled[0]["mount_path"], "ipa-pipeline")
        db.set_setting("openlist_path", suggested)
        applied_path = suggested
        db.log("已自动扫描到 OpenList 存储 {}，默认上传目录已设为 {}".format(enabled[0]["mount_path"], suggested), "ok")

    if not storages:
        msg = "OpenList 已连接，但暂未检测到任何存储挂载。请先登录 OpenList → 管理 → 存储 → 添加网盘。"
    elif applied_path:
        msg = "已识别到 {} 个存储，并自动将默认上传目录设为 {}".format(len(storages), applied_path)
    else:
        msg = "已扫描到 {} 个存储挂载".format(len(storages))
    return {"ok": True, "source": source, "storages": storages, "applied_path": applied_path, "msg": msg}


def optimize_storage_302(storage_id, ol_url=None, token=None):
    """将指定 OpenList 存储一键优化为关闭 Web 代理 + 302 重定向。"""
    url = (ol_url or db.get_setting("openlist_url") or "").strip()
    tok = (token or db.get_setting("openlist_token") or "").strip()
    if not url or not tok:
        return False, "缺少 OpenList 地址或 Token"
    try:
        res = openlist.admin_get_storage(url, tok, storage_id, timeout=20)
        if res.get("code") != 200 or not isinstance(res.get("data"), dict):
            return False, "读取存储配置失败：{} {}".format(res.get("code"), res.get("message", ""))
        obj = dict(res["data"])
        obj["web_proxy"] = False
        obj["webdav_policy"] = "302_redirect"
        upd = openlist.admin_update_storage(url, tok, obj, timeout=25)
        if upd.get("code") != 200:
            return False, "更新失败：{} {}".format(upd.get("code"), upd.get("message", ""))
        db.log("已将 OpenList 存储 {} 一键优化为关闭 Web 代理 + 302 重定向".format(obj.get("mount_path", storage_id)), "ok")
        return True, "已优化 {}：关闭 Web 代理 + WebDAV 策略改为 302 重定向".format(obj.get("mount_path", storage_id))
    except Exception as e:
        return False, "优化失败：{}".format(repr(e)[:160])


def ensure_autostart():
    """RJY 启动时按需自动拉起本机托管的 OpenList。"""
    try:
        if db.get_setting("openlist_local_managed") == "1" and db.get_setting("openlist_local_autostart") != "0":
            ok, msg = start_managed()
            db.log("[托管 OpenList] " + msg, "ok" if ok else "warn")
    except Exception as e:
        db.log("[托管 OpenList] 自动启动异常：{}".format(repr(e)[:160]), "warn")
