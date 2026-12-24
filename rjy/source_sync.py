"""多上游软件源拉取、格式标准化、增量对比与输出 appstore.json 生成。"""

import json
import threading
import time
import urllib.parse
import urllib.request

from . import config, db

_cache = {}
_cache_lock = threading.Lock()


def invalidate_cache(source_id=None):
    with _cache_lock:
        if source_id is None:
            _cache.clear()
        else:
            _cache.pop(str(source_id), None)


def _append_udid(url, udid):
    u = config.validate_http_url(url)
    if not u:
        raise ValueError("上游软件源地址不能为空")
    udid = (udid or "").strip()
    if udid:
        u += ("&" if "?" in u else "?") + "udid=" + urllib.parse.quote(udid, safe="")
    return u


def normalize_upstream_app(raw, source_id=0, source_name=""):
    """兼容 AltStore / ESign / Feather 等顶层字段或 versions[] 嵌套结构，保留全部原始元信息。"""
    if not isinstance(raw, dict):
        return None
    app = dict(raw)
    versions = raw.get("versions")
    if isinstance(versions, list) and versions:
        latest = versions[0] if isinstance(versions[0], dict) else {}
        if not app.get("version"):
            app["version"] = str(latest.get("version") or "")
        if not app.get("versionDate"):
            app["versionDate"] = latest.get("date") or latest.get("versionDate") or ""
        if not app.get("versionDescription"):
            app["versionDescription"] = latest.get("localizedDescription") or latest.get("versionDescription") or ""
        if not app.get("downloadURL"):
            app["downloadURL"] = latest.get("downloadURL") or ""
        if not app.get("size") and latest.get("size"):
            app["size"] = latest.get("size")
    app["name"] = (app.get("name") or "").strip()
    if not app["name"]:
        return None
    app["version"] = str(app.get("version") or "")
    app["bundleIdentifier"] = (app.get("bundleIdentifier") or "").strip()
    app["_source_id"] = source_id
    app["_source_name"] = source_name
    return app


def fetch_raw_source(url, udid="", cache_key=None, use_cache=True):
    full_url = _append_udid(url, udid)
    now = time.monotonic()
    key = str(cache_key) if cache_key is not None else full_url
    if use_cache:
        with _cache_lock:
            hit = _cache.get(key)
            if hit and hit["url"] == full_url and (now - hit["ts"]) < config.UPSTREAM_CACHE_TTL:
                return hit["data"]
    req = urllib.request.Request(full_url, headers={"User-Agent": config.USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode("utf-8", "ignore"))
    if not isinstance(data, dict):
        raise ValueError("上游软件源返回的不是 JSON 对象")
    with _cache_lock:
        _cache[key] = {"url": full_url, "ts": now, "data": data}
    return data


def fetch_source_apps(source, use_cache=True):
    raw = fetch_raw_source(source["url"], source.get("udid", ""), cache_key=source.get("id"), use_cache=use_cache)
    apps = []
    for item in raw.get("apps") or []:
        norm = normalize_upstream_app(item, source_id=source.get("id") or 0, source_name=source.get("name") or "")
        if norm:
            apps.append(norm)
    return raw, apps


def select_sync_candidates(source, apps):
    """根据上游源同步策略筛选待处理应用（自动跳过已收录同版本和排除名单）。"""
    scope = source.get("sync_scope") or "new_versions"
    if scope == "manual":
        return "", [], 0

    global_excl = {x.strip().lower() for x in db.get_setting("exclude_apps").splitlines() if x.strip()}
    src_excl = {x.strip().lower() for x in (source.get("exclude_apps") or "").splitlines() if x.strip()}
    excl = global_excl | src_excl

    # 加载已收录 (app_key, version)
    with db.conn() as c:
        synced_keys = {(r["app_key"], r["version"]) for r in c.execute("SELECT app_key, version FROM entries").fetchall()}

    dates = [(a.get("versionDate") or "")[:10] for a in apps if (a.get("versionDate") or "").strip()]
    latest_date = max(dates) if dates else ""

    filtered = []
    skipped_existing = 0
    for a in apps:
        name_l = (a.get("name") or "").lower()
        bid_l = (a.get("bundleIdentifier") or "").lower()
        if name_l in excl or (bid_l and bid_l in excl):
            continue
        if scope == "latest_day":
            if not latest_date or (a.get("versionDate") or "")[:10] != latest_date:
                continue
        if (config.app_key_of(a), str(a.get("version") or "")) in synced_keys:
            skipped_existing += 1
            continue
        if not (a.get("downloadURL") or "").startswith(("http://", "https://")):
            continue
        filtered.append(a)

    # 按更新日期倒序优先同步最新应用
    filtered.sort(key=lambda a: (a.get("versionDate") or ""), reverse=True)
    limit = config.parse_int(source.get("sync_limit"), 20, 1, 500)
    return latest_date, filtered[:limit], skipped_existing


def public_base(handler=None):
    b = db.get_setting("deploy_source_url").strip()
    if b.endswith("/appstore.json"):
        b = b[:-len("/appstore.json")]
    if b:
        return b.rstrip("/")
    b = db.get_setting("public_base").strip()
    if b:
        return b.rstrip("/")
    if handler:
        proto = (handler.headers.get("X-Forwarded-Proto") or "http").split(",", 1)[0].strip().lower()
        if proto not in ("http", "https"):
            proto = "http"
        host = handler.headers.get("Host", "localhost")
        return "{}://{}".format(proto, host)
    return ""


def generate_source_json(base):
    """生成高保真 AltStore / ESign / Feather 兼容软件源 JSON。"""
    s = db.get_all_settings()
    link_mode = s.get("openlist_link_mode") or "proxy_302"
    entries = db.list_entries(include_hidden=False)
    apps = []
    for row in entries:
        try:
            e = json.loads(row["data"])
        except Exception:
            continue
        # 清理内部私有字段
        for pk in list(e.keys()):
            if pk.startswith("_"):
                e.pop(pk, None)

        # 应用人工覆盖的显示名称 / 图标 / 简介
        if row.get("custom_name"):
            e["name"] = row["custom_name"]
        if row.get("custom_icon"):
            e["iconURL"] = row["custom_icon"]
        if row.get("custom_desc"):
            e["localizedDescription"] = row["custom_desc"]

        # 生成下载地址
        if row.get("storage") == "local" and row.get("file"):
            dl_url = base + "/files/" + urllib.parse.quote(row["file"], safe="")
        elif row.get("storage") == "openlist" and row.get("dl_token") and link_mode == "proxy_302":
            dl_url = base + "/dl/" + urllib.parse.quote(row["dl_token"], safe="")
        else:
            dl_url = e.get("downloadURL") or ""
        e["downloadURL"] = dl_url
        e["size"] = config.parse_size_bytes(row.get("size") or e.get("size"))

        # 若上游使用 versions[] 数组，同步更新首项 downloadURL 与 size
        if isinstance(e.get("versions"), list) and e["versions"] and isinstance(e["versions"][0], dict):
            v0 = dict(e["versions"][0])
            v0["downloadURL"] = dl_url
            v0["size"] = e["size"]
            e["versions"] = [v0] + e["versions"][1:]

        apps.append(e)

    return {
        "name": s.get("source_name") or "IPA App Store",
        "subtitle": s.get("announcement") or "",
        "message": s.get("announcement") or "",
        "iconURL": s.get("source_icon") or "",
        "identifier": s.get("source_identifier") or "ipa-source-manager",
        "sourceURL": base + "/appstore.json",
        "apps": apps,
    }
