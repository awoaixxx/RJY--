"""多上游软件源拉取、ESign/iosxin 与 AltStore 格式标准化、SWR+Singleflight 缓存、短链与源 JSON 生成。"""

import json
import re
import threading
import time
import urllib.parse
import urllib.request

from . import config, db

_cache = {}
_cache_lock = threading.Lock()
_inflight = {}
_inflight_lock = threading.Lock()

# 短链映射表（O(1) 查表，覆盖上游提取直链 + 已收录条目）
_short_map = {}
_short_map_lock = threading.Lock()


def invalidate_cache(source_id=None):
    with _cache_lock:
        if source_id is None:
            _cache.clear()
        else:
            _cache.pop(str(source_id), None)


def register_short_urls(urls):
    if not urls:
        return
    with _short_map_lock:
        for u in urls:
            if config.is_valid_download_url(u):
                _short_map[config.short_code(u)] = u


def resolve_short_code(code):
    with _short_map_lock:
        dest = _short_map.get(code)
    if dest:
        return dest
    # 兜底：从已收录条目动态计算并匹配
    for row in db.list_entries(include_hidden=False):
        try:
            meta = json.loads(row["data"] or "{}")
            u = (meta.get("downloadURL") or "").strip()
            if u and config.short_code(u) == code:
                register_short_urls([u])
                return u
        except Exception:
            pass
    return ""


def _append_udid(url, udid):
    u = config.validate_http_url(url)
    if not u:
        raise ValueError("上游软件源地址不能为空")
    udid = (udid or "").strip()
    if not udid:
        return u
    parsed = urllib.parse.urlparse(u)
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    if "udid" in qs:
        return u
    return u + ("&" if "?" in u else "?") + "udid=" + urllib.parse.quote(udid, safe="")


def _parse_json_tolerant(text):
    text = (text or "").lstrip("\ufeff").strip()
    try:
        data = json.loads(text)
    except ValueError:
        m = re.search(r"\{[\s\S]*\}", text)
        if not m:
            raise ValueError("上游响应不是合法 JSON")
        data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("上游软件源返回的不是 JSON 对象")
    if not isinstance(data.get("apps"), list):
        if data.get("name") and data.get("version"):
            data = dict(data)
            data["apps"] = [dict(data)]
        else:
            raise ValueError("上游 JSON 中找不到 apps 列表")
    return data


def normalize_upstream_app(raw, source_id=0, source_name="", strip_desc_keywords=""):
    """兼容 ESign/全能签/iosxin（含 type/lock/isLanZouCloud/nsk-sign://）与 AltStore/Feather versions[] 格式。"""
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
    app["type"] = str(app.get("type") if app.get("type") is not None else "1")
    app["lock"] = str(app.get("lock") if app.get("lock") is not None else "0")
    app["isLanZouCloud"] = str(app.get("isLanZouCloud") if app.get("isLanZouCloud") is not None else "0")
    app["size"] = config.parse_size_bytes(app.get("size"))

    dl = (app.get("downloadURL") or "").strip()
    app["downloadURL"] = dl

    bid = (app.get("bundleIdentifier") or "").strip()
    if not bid and config.is_valid_download_url(dl):
        bid = config.extract_bundle_id_from_url(dl)
    app["bundleIdentifier"] = bid

    if strip_desc_keywords:
        if app.get("versionDescription"):
            app["versionDescription"] = config.clean_description(app["versionDescription"], strip_desc_keywords)
        if app.get("localizedDescription"):
            app["localizedDescription"] = config.clean_description(app["localizedDescription"], strip_desc_keywords)

    app["_source_id"] = source_id
    app["_source_name"] = source_name
    app["_unlocked"] = (app["lock"] != "1") and config.is_valid_download_url(dl)
    return app


def _do_fetch_upstream(full_url):
    req = urllib.request.Request(
        full_url,
        headers={
            "User-Agent": config.USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        text = r.read().decode("utf-8", "ignore")
    return _parse_json_tolerant(text)


def _refresh_singleflight(key, full_url):
    """Singleflight 并发合并：同源同时回源时仅发起 1 次上游 HTTP 请求。"""
    with _inflight_lock:
        entry = _inflight.get(key)
        if entry is None:
            evt = threading.Event()
            entry = {"event": evt, "data": None, "error": None}
            _inflight[key] = entry
            owner = True
        else:
            owner = False

    if not owner:
        entry["event"].wait(timeout=130)
        if entry["error"] is not None:
            raise entry["error"]
        return entry["data"]

    try:
        data = _do_fetch_upstream(full_url)
        now = time.monotonic()
        with _cache_lock:
            _cache[key] = {"url": full_url, "ts": now, "data": data}
        # 顺便预热上游直链短码表，保证 /s/<12hex> O(1) 查表
        register_short_urls([
            (a.get("downloadURL") or "").strip()
            for a in (data.get("apps") or [])
            if isinstance(a, dict)
        ])
        entry["data"] = data
        return data
    except Exception as e:
        entry["error"] = e
        raise
    finally:
        with _inflight_lock:
            _inflight.pop(key, None)
        entry["event"].set()


def fetch_raw_source_with_meta(url, udid="", cache_key=None, use_cache=True):
    """带 SWR 缓存与 Singleflight 的上游拉取，返回 (data, cache_state, age_sec)。"""
    full_url = _append_udid(url, udid)
    key = str(cache_key) if cache_key is not None else full_url
    now = time.monotonic()

    if not use_cache:
        return _refresh_singleflight(key, full_url), "REFRESH", 0

    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit["url"] == full_url:
            age = now - hit["ts"]
            if age < config.UPSTREAM_CACHE_TTL:
                return hit["data"], "MEM-HIT", int(age)
            if age < config.UPSTREAM_STALE_TTL:
                # 后台静默刷新 SWR
                threading.Thread(target=_bg_refresh, args=(key, full_url), daemon=True).start()
                return hit["data"], "MEM-STALE", int(age)

    return _refresh_singleflight(key, full_url), "MISS", 0


def _bg_refresh(key, full_url):
    try:
        _refresh_singleflight(key, full_url)
    except Exception:
        pass


def fetch_raw_source(url, udid="", cache_key=None, use_cache=True):
    data, _, _ = fetch_raw_source_with_meta(url, udid=udid, cache_key=cache_key, use_cache=use_cache)
    return data


def fetch_source_apps(source, use_cache=True, include_meta=False):
    raw, state, age = fetch_raw_source_with_meta(
        source["url"],
        source.get("udid", ""),
        cache_key=source.get("id"),
        use_cache=use_cache,
    )
    strip_kw = db.get_setting("strip_desc_keywords")
    skip_type_zero = db.get_setting("skip_type_zero") == "1"
    apps = []
    for item in raw.get("apps") or []:
        norm = normalize_upstream_app(
            item,
            source_id=source.get("id") or 0,
            source_name=source.get("name") or "",
            strip_desc_keywords=strip_kw,
        )
        if not norm:
            continue
        if skip_type_zero and norm["type"] == "0":
            continue
        if norm["downloadURL"].startswith("nsk-sign://"):
            continue
        apps.append(norm)
    if include_meta:
        return raw, apps, state, age
    return raw, apps


def select_sync_candidates(source, apps):
    """根据上游源同步策略筛选待处理应用（兼容 iosxin 锁状态/公告项过滤与关键词排除）。"""
    scope = source.get("sync_scope") or "new_versions"
    if scope == "manual":
        return "", [], 0

    global_excl = [x.strip() for x in db.get_setting("exclude_apps").splitlines() if x.strip()]
    src_excl = [x.strip() for x in (source.get("exclude_apps") or "").splitlines() if x.strip()]
    excl = global_excl + src_excl
    skip_locked = db.get_setting("skip_locked") == "1"

    with db.conn() as c:
        synced_keys = {(r["app_key"], r["version"]) for r in c.execute("SELECT app_key, version FROM entries").fetchall()}

    dates = [(a.get("versionDate") or "")[:10] for a in apps if (a.get("versionDate") or "").strip()]
    latest_date = max(dates) if dates else ""

    filtered = []
    skipped_existing = 0
    for a in apps:
        if config.matches_exclude(a, excl):
            continue
        if skip_locked and not a.get("_unlocked", False):
            continue
        if not config.is_valid_download_url(a.get("downloadURL") or ""):
            continue
        if scope == "latest_day":
            if not latest_date or (a.get("versionDate") or "")[:10] != latest_date:
                continue
        if (config.app_key_of(a), str(a.get("version") or "")) in synced_keys:
            skipped_existing += 1
            continue
        filtered.append(a)

    filtered.sort(key=lambda a: (a.get("versionDate") or ""), reverse=True)
    limit = config.parse_int(source.get("sync_limit"), 20, 1, 500)
    return latest_date, filtered[:limit], skipped_existing


def build_extract_bundle(source_id=None, use_cache=True):
    """融合 CF source-extract 的轻量提取接口数据（支持 ?api=1 与 ?format=json）。"""
    sources = db.list_sources(enabled_only=True)
    if source_id:
        sources = [s for s in sources if str(s["id"]) == str(source_id)]
    global_excl = [x.strip() for x in db.get_setting("exclude_apps").splitlines() if x.strip()]
    notice = db.get_setting("extract_notice") or ""
    strip_kw = db.get_setting("strip_desc_keywords")
    apps_web = []
    cache_state = "EMPTY"
    max_age = 0

    for src in sources:
        src_excl = global_excl + [x.strip() for x in (src.get("exclude_apps") or "").splitlines() if x.strip()]
        try:
            _, apps, st, age = fetch_source_apps(src, use_cache=use_cache, include_meta=True)
            cache_state = st
            max_age = max(max_age, age)
        except Exception:
            continue
        for a in apps:
            if config.matches_exclude(a, src_excl):
                continue
            dl = a.get("downloadURL") or ""
            apps_web.append({
                "name": a["name"],
                "bundleIdentifier": a.get("bundleIdentifier") or "",
                "version": a["version"],
                "versionDate": a.get("versionDate") or "",
                "versionDescription": config.clean_description(a.get("versionDescription") or "", strip_kw),
                "type": a.get("type") or "1",
                "lock": a.get("lock") or "0",
                "size": a.get("size") or 0,
                "iconURL": a.get("iconURL") or "",
                "downloadURL": dl,
                "shortCode": config.short_code(dl) if config.is_valid_download_url(dl) else "",
                "source_id": a.get("_source_id") or 0,
                "source_name": a.get("_source_name") or "",
            })
    apps_web.sort(key=lambda x: (x.get("versionDate") or ""), reverse=True)
    return {
        "code": 1,
        "msg": "获取成功",
        "data": {"message": notice, "apps": apps_web},
    }, cache_state, max_age


def public_base(handler=None):
    b = db.get_setting("deploy_source_url").strip()
    for suffix in ("/appstore.json", "/appstore"):
        if b.endswith(suffix):
            b = b[:-len(suffix)]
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


def generate_source_json(base, route_path="/appstore.json"):
    """同时兼容全能签/轻松签（/appstore, sourceicon, type, lock）与 AltStore/Feather（/appstore.json）。"""
    s = db.get_all_settings()
    link_mode = s.get("openlist_link_mode") or "proxy_302"
    strip_kw = s.get("strip_desc_keywords") or ""
    entries = db.list_entries(include_hidden=False)
    apps = []
    short_urls = []
    for row in entries:
        try:
            e = json.loads(row["data"])
        except Exception:
            continue
        for pk in list(e.keys()):
            if pk.startswith("_"):
                e.pop(pk, None)

        if row.get("custom_name"):
            e["name"] = row["custom_name"]
        if row.get("custom_icon"):
            e["iconURL"] = row["custom_icon"]
        if row.get("custom_desc"):
            e["localizedDescription"] = row["custom_desc"]
            e["versionDescription"] = row["custom_desc"]
        elif strip_kw:
            if e.get("versionDescription"):
                e["versionDescription"] = config.clean_description(e["versionDescription"], strip_kw)
            if e.get("localizedDescription"):
                e["localizedDescription"] = config.clean_description(e["localizedDescription"], strip_kw)

        if row.get("bundle_id") and not e.get("bundleIdentifier"):
            e["bundleIdentifier"] = row["bundle_id"]

        if row.get("storage") == "local" and row.get("file"):
            dl_url = base + "/files/" + urllib.parse.quote(row["file"], safe="")
        elif row.get("storage") == "openlist" and row.get("dl_token") and link_mode == "proxy_302":
            dl_url = base + "/dl/" + urllib.parse.quote(row["dl_token"], safe="")
        else:
            dl_url = e.get("downloadURL") or ""
        e["downloadURL"] = dl_url
        e["size"] = config.parse_size_bytes(row.get("size") or e.get("size"))
        e["lock"] = "0"
        e.setdefault("type", "1")
        e.setdefault("isLanZouCloud", "0")
        e.setdefault("tintColor", "")
        short_urls.append(dl_url)

        if isinstance(e.get("versions"), list) and e["versions"] and isinstance(e["versions"][0], dict):
            v0 = dict(e["versions"][0])
            v0["downloadURL"] = dl_url
            v0["size"] = e["size"]
            e["versions"] = [v0] + e["versions"][1:]

        apps.append(e)

    register_short_urls(short_urls)
    icon_url = s.get("source_icon") or ""
    notice = s.get("announcement") or ""
    return {
        "name": s.get("source_name") or "IPA App Store",
        "subtitle": notice,
        "message": notice,
        "iconURL": icon_url,
        "sourceicon": icon_url,
        "identifier": s.get("source_identifier") or "ipa-source-manager",
        "sourceURL": base + route_path,
        "payURL": "",
        "unlockURL": "",
        "apps": apps,
    }
