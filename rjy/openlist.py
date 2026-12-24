"""OpenList 多网盘适配层：流式上传、500/延迟容错双重校验、302 直链/签名获取、旧文件清理与全链路自检。"""

import http.client
import json
import os
import secrets
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, db


def _api_json(ol_url, token, api_path, payload, timeout=60):
    ol = config.validate_http_url(ol_url).rstrip("/")
    req = urllib.request.Request(
        ol + api_path,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": (token or "").strip(),
            "Content-Type": "application/json",
            "User-Agent": config.USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore") or "{}")


def _api_get_json(ol_url, token, api_path, timeout=30):
    ol = config.validate_http_url(ol_url).rstrip("/")
    req = urllib.request.Request(
        ol + api_path,
        method="GET",
        headers={
            "Authorization": (token or "").strip(),
            "User-Agent": config.USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore") or "{}")


def admin_list_storages(ol_url, token, timeout=20):
    return _api_get_json(ol_url, token, "/api/admin/storage/list", timeout=timeout)


def admin_get_storage(ol_url, token, storage_id, timeout=20):
    return _api_get_json(ol_url, token, "/api/admin/storage/get?id=" + urllib.parse.quote(str(storage_id)), timeout=timeout)


def admin_update_storage(ol_url, token, storage_obj, timeout=25):
    return _api_json(ol_url, token, "/api/admin/storage/update", storage_obj, timeout=timeout)


def fs_list(ol_url, token, dir_path, refresh=True, timeout=60):
    return _api_json(ol_url, token, "/api/fs/list", {"path": dir_path or "/", "refresh": bool(refresh)}, timeout=timeout)


def fs_get(ol_url, token, remote_path, timeout=60):
    return _api_json(ol_url, token, "/api/fs/get", {"path": remote_path}, timeout=timeout)


def fs_mkdir(ol_url, token, dir_path, timeout=30):
    norm = config.normalize_openlist_path(dir_path)
    if not norm:
        return {"code": 200}
    try:
        return _api_json(ol_url, token, "/api/fs/mkdir", {"path": norm}, timeout=timeout)
    except Exception as e:
        return {"code": 0, "message": repr(e)[:160]}


def fs_remove(ol_url, token, dir_path, names, timeout=60):
    clean_names = [n for n in names if n]
    if not clean_names:
        return {"code": 200}
    return _api_json(ol_url, token, "/api/fs/remove", {"dir": dir_path or "/", "names": clean_names}, timeout=timeout)


def upload_streaming(ol_url, token, remote_path, local_path, as_task=False, timeout=900):
    """流式 PUT 上传到 OpenList，避免大 IPA 占满内存。"""
    ol = config.validate_http_url(ol_url).rstrip("/")
    parsed = urllib.parse.urlparse(ol)
    host = parsed.hostname
    if not host:
        raise ValueError("OpenList 服务地址无效")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    endpoint = parsed.path.rstrip("/") + "/api/fs/put"
    file_size = os.path.getsize(local_path)
    headers = {
        "Authorization": (token or "").strip(),
        "File-Path": urllib.parse.quote(remote_path, safe="/"),
        "Content-Type": "application/octet-stream",
        "Content-Length": str(file_size),
        "As-Task": "true" if as_task else "false",
    }

    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(host, port, timeout=timeout)
    status = 0
    raw_resp = ""
    try:
        conn.putrequest("PUT", endpoint)
        for k, v in headers.items():
            conn.putheader(k, v)
        conn.endheaders()
        with open(local_path, "rb") as f:
            while True:
                chunk = f.read(config.HTTP_CHUNK_SIZE)
                if not chunk:
                    break
                conn.send(chunk)
        resp = conn.getresponse()
        status = resp.status
        raw_resp = resp.read().decode("utf-8", "ignore")
    except (OSError, http.client.HTTPException) as e:
        raw_resp = repr(e)
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return status, raw_resp[:300]


def verify_upload(ol_url, token, remote_path, expected_size, retries=3, delay=2):
    """
    双重校验（/api/fs/list + /api/fs/get），兼容 189 上传后报 500 时间解析错误
    以及部分网盘（115/夸克/阿里等）上传后的短暂索引延迟。
    返回 (ok, get_info_dict, detail_msg)。
    """
    dir_path = os.path.dirname(remote_path.replace("\\", "/")) or "/"
    fname = os.path.basename(remote_path)
    retries = max(1, int(retries or 1))
    delay = max(0, int(delay or 0))
    last_detail = ""

    for attempt in range(retries):
        try:
            lst = fs_list(ol_url, token, dir_path, refresh=True, timeout=60)
            content = (lst.get("data") or {}).get("content") or []
            matched = next(
                (o for o in content if o.get("name") == fname and config.parse_size_bytes(o.get("size")) == expected_size),
                None,
            )
            if matched is not None:
                info = {}
                try:
                    g = fs_get(ol_url, token, remote_path, timeout=45)
                    if g.get("code") == 200 and isinstance(g.get("data"), dict):
                        info = g["data"]
                except Exception:
                    pass
                return True, info, "list校验通过"
            last_detail = "LIST code={} msg={} count={}".format(lst.get("code"), lst.get("message", ""), len(content))
        except Exception as e:
            last_detail = "LIST异常 {}".format(repr(e)[:120])

        # 兜底直接查 /api/fs/get（某些网盘单文件刷新比目录快）
        try:
            g = fs_get(ol_url, token, remote_path, timeout=45)
            data = g.get("data") or {}
            if g.get("code") == 200 and config.parse_size_bytes(data.get("size")) == expected_size:
                return True, data, "get校验通过"
        except Exception:
            pass

        if attempt + 1 < retries and delay > 0:
            time.sleep(delay)

    return False, {}, last_detail


def build_remote_path(base_dir, source_target_dir, template, app, fname):
    """按目标目录和路径模板生成远端完整路径（确保以 / 开头且无 ..）。"""
    effective_dir = config.normalize_openlist_path(source_target_dir) or config.normalize_openlist_path(base_dir)
    tpl = (template or "{dir}/{fname}").strip()
    if "{bundle_id}" in tpl:
        raw_bid = (app.get("bundleIdentifier") or app.get("name") or "app").strip()
        import re
        safe_bid = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_bid).strip("._-") or "app"
        rel = tpl.replace("{dir}", effective_dir).replace("{bundle_id}", safe_bid[:48]).replace("{fname}", fname)
    else:
        rel = tpl.replace("{dir}", effective_dir).replace("{fname}", fname)
    return config.join_remote_path(rel)


def resolve_direct_url(remote_path, settings=None, prefer_raw=True):
    """
    为 /dl/<token> 302 动态代理或直接写入源 JSON 获取最新下载直链。
    优先使用 OpenList /api/fs/get 返回的 raw_url（即网盘真实 302 目标）；
    若未返回 raw_url，则返回带 sign 的 OpenList /d/ 直链（由 OpenList 执行 302）。
    """
    s = settings if settings is not None else db.get_all_settings()
    ol_url = config.validate_http_url(s.get("openlist_url") or "").rstrip("/")
    pub_url = (s.get("openlist_public_url") or "").strip() or ol_url
    token = (s.get("openlist_token") or "").strip()
    info = {}
    try:
        res = fs_get(ol_url, token, remote_path, timeout=30)
        if res.get("code") == 200 and isinstance(res.get("data"), dict):
            info = res["data"]
    except Exception as e:
        db.log("OpenList 获取直链失败 {} {}".format(remote_path, repr(e)[:140]), "warn")

    raw_url = (info.get("raw_url") or "").strip()
    sign = (info.get("sign") or "").strip()
    if prefer_raw and raw_url.startswith(("http://", "https://")):
        return raw_url, info
    return config.build_openlist_d_url(pub_url, remote_path, sign=sign), info


def probe_redirect(url, timeout=15):
    """探测某个 URL 是否返回 302/301 重定向（不跟随跳转）。"""
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname
    if not host:
        return 0, ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(host, port, timeout=timeout)
    try:
        conn.request("HEAD", path, headers={"User-Agent": config.USER_AGENT})
        resp = conn.getresponse()
        loc = resp.getheader("Location") or ""
        return resp.status, loc[:180]
    except Exception as e:
        return 0, repr(e)[:120]
    finally:
        try:
            conn.close()
        except Exception:
            pass


def self_test(ol_url, pub_url, token, dir_path, full_write_test=False):
    """OpenList 连接与可选的上传→校验→302直链→清理全链路自检。"""
    norm_dir = config.normalize_openlist_path(dir_path)
    pub = (pub_url or "").strip() or ol_url
    res = fs_list(ol_url, token, norm_dir or "/", refresh=True, timeout=30)
    if res.get("code") != 200:
        return False, "OpenList 返回：{} {}".format(res.get("code"), res.get("message", ""))
    items = (res.get("data") or {}).get("content") or []
    summary = "成功：目录 {} 可读（当前 {} 项）".format(norm_dir or "/", len(items))
    if not full_write_test:
        return True, summary

    # 全链路写入 + 302 探测
    tmp_name = "_rjy_probe_{}.bin".format(secrets.token_hex(4))
    remote_path = config.join_remote_path(norm_dir, tmp_name)
    fd, tmp_file = tempfile.mkstemp(prefix="rjy_probe_")
    try:
        payload = b"RJY_OPENLIST_302_PROBE_" + secrets.token_hex(8).encode("ascii")
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
        fs_mkdir(ol_url, token, norm_dir)
        put_status, put_resp = upload_streaming(ol_url, token, remote_path, tmp_file, timeout=60)
        ok, info, detail = verify_upload(ol_url, token, remote_path, len(payload), retries=3, delay=1)
        if not ok:
            return False, "写入校验失败（PUT={} {}，{}）".format(put_status, put_resp[:80], detail)
        sign = (info.get("sign") or "").strip()
        raw_url = (info.get("raw_url") or "").strip()
        provider = info.get("provider") or "未知"
        d_url = config.build_openlist_d_url(pub, remote_path, sign=sign)
        probe_code, probe_loc = probe_redirect(d_url)
        parts = [
            summary,
            "上传校验通过（PUT={}，存储类型={}）".format(put_status, provider),
            "raw_url={}".format("已获取" if raw_url else "无"),
            "sign={}".format("有" if sign else "无"),
            "/d/探测=HTTP {}".format(probe_code) + (" → 302跳转正常" if probe_code in (301, 302, 307, 308) else (" ({})".format(probe_loc[:60]) if probe_loc else "")),
        ]
        return True, "；".join(parts)
    finally:
        try:
            os.remove(tmp_file)
        except OSError:
            pass
        try:
            fs_remove(ol_url, token, norm_dir or "/", [tmp_name], timeout=30)
        except Exception:
            pass
