#!/usr/bin/env python3
"""RJY v2 端到端自动化测试套件。"""

import hashlib
import io
import json
import os
import shutil
import sqlite3
import struct
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from rjy import config, db, ipa_cleaner, openlist, openlist_local, pipeline, security, source_sync
from rjy.server import Handler


def _dylib_cmd(cmd_id, path_str):
    name_bytes = path_str.encode("utf-8") + b"\x00"
    hdr = 24
    total = (hdr + len(name_bytes) + 7) & ~7
    return struct.pack("<IIIIII", cmd_id, total, hdr, 0, 0, 0) + name_bytes + b"\x00" * (total - hdr - len(name_bytes))


def _rpath_cmd(path_str):
    name_bytes = path_str.encode("utf-8") + b"\x00"
    hdr = 12
    total = (hdr + len(name_bytes) + 7) & ~7
    return struct.pack("<III", 0x8000001C, total, hdr) + name_bytes + b"\x00" * (total - hdr - len(name_bytes))


def _dyld_info_only_cmd():
    return struct.pack("<IIIIIIIIIIII", 0x80000022, 48, 0x100, 0x20, 0, 0, 0, 0, 0, 0, 0, 0)


def _macho_64(cmds):
    blob = b"".join(cmds)
    hdr = struct.pack("<IIIIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, len(cmds), len(blob), 0, 0)
    return hdr + blob + b"\x55" * 48


def _build_complex_ipa():
    buf = io.BytesIO()
    main_macho = _macho_64([
        _dylib_cmd(0x0C, "/System/Library/Frameworks/UIKit.framework/UIKit"),
        _dylib_cmd(0x0C, "@rpath/xiaoxin.dylib"),
        _dylib_cmd(0x80000018, "@rpath/BadInject.framework/BadInject"),
        _dylib_cmd(0x0C, "@executable_path/Dylibs/extra_inject_v2.dylib"),
        _rpath_cmd("@executable_path/Frameworks"),
        _rpath_cmd("@executable_path/Dylibs"),
        _dyld_info_only_cmd(),
    ])
    helper_dylib = _macho_64([
        _dylib_cmd(0x0C, "/usr/lib/libSystem.B.dylib"),
        _dylib_cmd(0x0C, "@rpath/xiaoxin.dylib"),
    ])
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Payload/Demo.app/Demo", main_macho)
        z.writestr("Payload/Demo.app/Info.plist", b"<plist/>")
        z.writestr("Payload/Demo.app/xiaoxin.dylib", b"DYLIB1")
        z.writestr("Payload/Demo.app/xiaoxin.plist", b"FILTER_PLIST")
        z.writestr("Payload/Demo.app/Frameworks/Keep.dylib", helper_dylib)
        z.writestr("Payload/Demo.app/Frameworks/BadInject.framework/BadInject", b"FWBIN")
        z.writestr("Payload/Demo.app/Frameworks/BadInject.framework/Info.plist", b"<plist/>")
        z.writestr("Payload/Demo.app/Dylibs/", b"")
        z.writestr("Payload/Demo.app/Dylibs/extra_inject_v2.dylib", b"DYLIB2")
        z.writestr("Payload/Demo.app/_CodeSignature/CodeResources", b"<sig/>")
        sym = zipfile.ZipInfo("Payload/Demo.app/SymLink")
        sym.external_attr = (0o120777 << 16)
        z.writestr(sym, "Demo")
    return buf.getvalue()


def _use_temp_dirs():
    tmp = tempfile.mkdtemp(prefix="rjy_v2_test_")
    config.DATA_DIR = os.path.join(tmp, "data")
    config.FILES_DIR = os.path.join(config.DATA_DIR, "files")
    config.WORK_DIR = os.path.join(config.DATA_DIR, "work")
    config.DB_PATH = os.path.join(config.DATA_DIR, "app.db")
    config.ensure_dirs()
    return tmp


def test_deep_cleaner_and_scanner():
    tmp = _use_temp_dirs()
    try:
        ipa_in = os.path.join(tmp, "in.ipa")
        ipa_clean = os.path.join(tmp, "clean.ipa")
        ipa_pass = os.path.join(tmp, "pass.ipa")
        ipa_keep_cs = os.path.join(tmp, "keepcs.ipa")
        with open(ipa_in, "wb") as f:
            f.write(_build_complex_ipa())

        # Scan before cleaning
        scan = ipa_cleaner.scan_ipa(ipa_in)
        assert scan["has_codesign"] is True
        assert any(d["name"] == "xiaoxin.dylib" and d["suspicious"] for d in scan["dylibs"])
        assert any(fw["name"] == "BadInject.framework" and fw["suspicious"] for fw in scan["frameworks"])

        # Deep clean with wildcard + exact + framework rules
        rules = config.parse_plugin_rules("xiaoxin.dylib\n*inject*.dylib\nBadInject.framework")
        rep = ipa_cleaner.clean_ipa(ipa_in, ipa_clean, mode="deep", rules=rules, options={
            "remove_plist": True, "remove_empty_dirs": True, "remove_codesign": True,
            "remove_rpath": True, "strip_dangling": True,
        })
        assert rep["removed_codesign"] is True
        assert rep["removed_cmd_count"] == 4, rep  # 3 in main + 1 dangling in Keep.dylib
        assert rep["removed_rpath_count"] == 1, rep  # @executable_path/Dylibs
        assert "Payload/Demo.app/xiaoxin.plist" in rep["removed_plists"], rep

        with zipfile.ZipFile(ipa_clean, "r") as z:
            names = set(z.namelist())
            assert "Payload/Demo.app/Info.plist" in names  # Info.plist preserved!
            assert "Payload/Demo.app/xiaoxin.dylib" not in names
            assert "Payload/Demo.app/xiaoxin.plist" not in names
            assert "Payload/Demo.app/Dylibs/extra_inject_v2.dylib" not in names
            assert "Payload/Demo.app/Dylibs/" not in names
            assert not any("BadInject.framework" in n for n in names)
            assert not any("_CodeSignature" in n for n in names)
            assert "Payload/Demo.app/SymLink" in names
            main = z.read("Payload/Demo.app/Demo")
            assert b"xiaoxin.dylib" not in main
            assert b"BadInject" not in main
            assert b"extra_inject_v2.dylib" not in main
            assert b"@executable_path/Frameworks" in main
            assert b"@executable_path/Dylibs" not in main
            assert struct.unpack_from("<I", main, 16)[0] == 3  # UIKit + Frameworks rpath + LC_DYLD_INFO_ONLY
            keep = z.read("Payload/Demo.app/Frameworks/Keep.dylib")
            assert b"xiaoxin.dylib" not in keep

        # opt_codesign=False must preserve _CodeSignature (regression check for operator precedence)
        rep_kcs = ipa_cleaner.clean_ipa(ipa_in, ipa_keep_cs, mode="deep", rules=rules, options={"remove_codesign": False})
        assert rep_kcs["removed_codesign"] is False
        with zipfile.ZipFile(ipa_keep_cs, "r") as z:
            assert "Payload/Demo.app/_CodeSignature/CodeResources" in z.namelist()

        # Passthrough mode must keep bytes untouched
        rep_p = ipa_cleaner.clean_ipa(ipa_in, ipa_pass, mode="passthrough")
        assert rep_p["mode"] == "passthrough"
        assert open(ipa_in, "rb").read() == open(ipa_pass, "rb").read()
        print("[PASS] Deep plugin cleaner, scanner, wildcard, rpath, and passthrough")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_v1_migration():
    tmp = _use_temp_dirs()
    try:
        # Simulate legacy v1 SQLite database
        legacy_pw = hashlib.sha256(b"oldpass99").hexdigest()
        c = sqlite3.connect(config.DB_PATH)
        c.executescript("""
        CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE entries(name TEXT, version TEXT, data TEXT, file TEXT, size INTEGER, updated TEXT, PRIMARY KEY(name,version));
        CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, version TEXT, status TEXT, msg TEXT, created TEXT, finished TEXT);
        CREATE TABLE logs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, msg TEXT);
        """)
        c.execute("INSERT INTO settings VALUES('source_url','https://legacy.example.com/src.json')")
        c.execute("INSERT INTO settings VALUES('admin_password_hash',?)", (legacy_pw,))
        c.execute("INSERT INTO entries VALUES('LegacyApp','1.0',?,?,1234,'2026-01-01')", (json.dumps({"name": "LegacyApp", "bundleIdentifier": "com.legacy.app", "version": "1.0"}), "legacy.ipa"))
        c.execute("INSERT INTO tasks(name,version,status,msg,created,finished) VALUES('LegacyApp','1.0','running','x','01-01 00:00:00','')")
        c.commit()
        c.close()

        db.init_db()
        sources = db.list_sources()
        assert len(sources) == 1 and sources[0]["url"] == "https://legacy.example.com/src.json"
        entries = db.list_entries()
        assert len(entries) == 1 and entries[0]["dl_token"] and entries[0]["app_key"] == "com.legacy.app"
        ok, needs_upgrade = security.verify_password("oldpass99", db.get_setting("admin_password_hash"))
        assert ok and needs_upgrade
        print("[PASS] v1 -> v2 SQLite migration & legacy password upgrade")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_e2e_openlist_302_and_ui():
    tmp = _use_temp_dirs()
    try:
        db.init_db()
        ipa_bytes = _build_complex_ipa()
        ol_store = {}
        ol_deleted = []
        upstream_ver = {"v": "1.0.0"}

        class MockServer(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_HEAD(self):
                if self.path.startswith("/d/"):
                    self.send_response(302)
                    self.send_header("Location", f"https://cdn.cloud.example.com{self.path}")
                    self.end_headers()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                if self.path.startswith("/source.json"):
                    v = upstream_ver["v"]
                    payload = {
                        "name": "Upstream",
                        "apps": [{
                            "name": "演示<script>xss()</script>",
                            "bundleIdentifier": "com.demo.v2",
                            "localizedDescription": "原始简介",
                            "iconURL": "https://cdn.example.com/icon.png",
                            "versions": [{
                                "version": v,
                                "date": "2026-12-24",
                                "size": len(ipa_bytes),
                                "downloadURL": f"http://127.0.0.1:{mport}/app.ipa",
                            }],
                        }],
                    }
                    b = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                if self.path == "/app.ipa":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(ipa_bytes)))
                    self.end_headers()
                    self.wfile.write(ipa_bytes)
                    return
                self.send_response(404)
                self.end_headers()

            def do_PUT(self):
                if self.path == "/api/fs/put":
                    n = int(self.headers.get("Content-Length", "0"))
                    data = self.rfile.read(n)
                    fp = urllib.parse.unquote(self.headers.get("File-Path", ""))
                    ol_store[fp] = len(data)
                    # Simulate OpenList 189 HTTP 500 timestamp parse error
                    b = b'{"code":500,"message":"parsing time failed"}'
                    self.send_response(500)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n).decode() or "{}")
                if self.path == "/api/fs/mkdir":
                    b = b'{"code":200,"message":"success"}'
                elif self.path == "/api/fs/list":
                    d = (body.get("path") or "/").rstrip("/") or "/"
                    items = []
                    for fp, sz in ol_store.items():
                        parent = os.path.dirname(fp) or "/"
                        if parent == d:
                            items.append({"name": os.path.basename(fp), "size": sz})
                    b = json.dumps({"code": 200, "data": {"content": items}}).encode()
                elif self.path == "/api/fs/get":
                    fp = body.get("path") or ""
                    if fp in ol_store:
                        b = json.dumps({"code": 200, "data": {
                            "name": os.path.basename(fp),
                            "size": ol_store[fp],
                            "sign": "SIG123",
                            "provider": "189CloudPC",
                            "raw_url": f"https://189-cdn.example.com/file/{os.path.basename(fp)}?t=fresh",
                        }}).encode()
                    else:
                        b = b'{"code":404,"message":"not found"}'
                elif self.path == "/api/fs/remove":
                    d = (body.get("dir") or "/").rstrip("/")
                    for nm in body.get("names") or []:
                        full = (d + "/" + nm) if d else ("/" + nm)
                        if full in ol_store:
                            del ol_store[full]
                            ol_deleted.append(full)
                    b = b'{"code":200,"message":"success"}'
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

        msrv = ThreadingHTTPServer(("127.0.0.1", 0), MockServer)
        mport = msrv.server_address[1]
        threading.Thread(target=msrv.serve_forever, daemon=True).start()

        rsrv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        rport = rsrv.server_address[1]
        threading.Thread(target=rsrv.serve_forever, daemon=True).start()
        pipeline.start_background_threads()

        base = f"http://127.0.0.1:{rport}"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        opener = urllib.request.build_opener(NoRedirect)

        # Login
        try:
            opener.open(urllib.request.Request(base + "/login", data=urllib.parse.urlencode({"password": "admin123"}).encode(), method="POST"))
            raise AssertionError("expected 302")
        except urllib.error.HTTPError as e:
            cookie = e.headers.get("Set-Cookie", "").split(";", 1)[0]

        def req(path, method="GET", data=None):
            b = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
            r = urllib.request.Request(base + path, data=b, method=method, headers={"Cookie": cookie})
            try:
                resp = opener.open(r)
                return resp.status, resp.headers, resp.read()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read()

        # Configure OpenList + dynamic /dl/ 302 proxy
        db.set_settings_bulk({
            "storage": "openlist",
            "openlist_url": f"http://127.0.0.1:{mport}",
            "openlist_token": "tok-abc",
            "openlist_path": "/ipa-v2",
            "openlist_link_mode": "proxy_302",
            "openlist_verify_retries": "2",
            "openlist_verify_delay": "0",
            "openlist_delete_old": "1",
            "plugins": "xiaoxin.dylib\n*inject*.dylib\nBadInject.framework",
        })

        # OpenList full self-test (upload -> verify -> 302 probe -> cleanup)
        st, _, jb = req("/api/test-openlist", "POST", {"full": "1"})
        td = json.loads(jb.decode())
        assert td["ok"] and "302跳转正常" in td["msg"] and "189CloudPC" in td["msg"], td

        # Create source & sync v1.0.0
        sid = db.save_source({"name": "测试源", "url": f"http://127.0.0.1:{mport}/source.json", "process_mode": "deep", "sync_scope": "new_versions"})
        _, added, _, _ = pipeline.sync_source(db.get_source(sid))
        assert added == 1

        def wait_done(expected_ver):
            dl = time.time() + 10
            while time.time() < dl:
                with db.conn() as c:
                    t = c.execute("SELECT * FROM tasks WHERE version=? ORDER BY id DESC LIMIT 1", (expected_ver,)).fetchone()
                if t and t["status"] in ("done", "failed"):
                    return dict(t)
                time.sleep(0.1)
            raise AssertionError("task timeout")

        t1 = wait_done("1.0.0")
        assert t1["status"] == "done", t1
        assert json.loads(t1["report_json"])["removed_cmd_count"] == 4

        # Incremental sync again must skip v1.0.0
        _, added2, skipped_ex, _ = pipeline.sync_source(db.get_source(sid))
        assert added2 == 0 and skipped_ex == 1

        # Verify /appstore.json & dynamic /dl/<token> 302 redirect
        st, _, jb = req("/appstore.json")
        src_json = json.loads(jb.decode())
        app0 = src_json["apps"][0]
        assert app0["versions"][0]["downloadURL"] == app0["downloadURL"]
        assert "/dl/" in app0["downloadURL"], app0["downloadURL"]
        dl_path = urllib.parse.urlparse(app0["downloadURL"]).path
        st, hdr, _ = req(dl_path)
        assert st == 302 and "189-cdn.example.com" in hdr.get("Location", ""), (st, hdr.get("Location"))

        # Check all pages render 200 & escape XSS
        for p in ["/", "/sources", "/apps", "/apps?tab=library", "/tasks", "/settings"]:
            st, _, hb = req(p)
            assert st == 200, f"{p} -> {st}"
            assert "<script>xss()</script>" not in hb.decode("utf-8"), f"XSS on {p}"

        # Test metadata override & hidden
        eid = db.list_entries()[0]["id"]
        db.update_entry_meta(eid, "自定义名称", "https://my.cdn/icon.png", "自定义简介", False)
        app_custom = json.loads(req("/appstore.json")[2].decode())["apps"][0]
        assert app_custom["name"] == "自定义名称" and app_custom["localizedDescription"] == "自定义简介"

        # Upgrade upstream to v2.0.0 -> old remote v1.0.0 file must be deleted
        upstream_ver["v"] = "2.0.0"
        _, added3, _, _ = pipeline.sync_source(db.get_source(sid))
        assert added3 == 1
        t2 = wait_done("2.0.0")
        assert t2["status"] == "done", t2
        assert any("1.0.0.ipa" in d for d in ol_deleted), ol_deleted

        # Test plugin scan API + add-plugin API
        st, _, sb = req("/api/scan-plugin", "POST", {"url": f"http://127.0.0.1:{mport}/app.ipa"})
        srep = json.loads(sb.decode())
        assert srep["ok"] and any(d["name"] == "xiaoxin.dylib" for d in srep["report"]["dylibs"])
        st, _, ab = req("/api/add-plugin", "POST", {"plugin": "new_test.dylib"})
        assert json.loads(ab.decode())["added"] is True
        assert "new_test.dylib" in db.get_setting("plugins")

        # UDID lock blocks both /appstore.json and /dl/<token>
        db.set_setting("unlock_enabled", "1")
        db.set_setting("unlock_udids", "OK-UDID")
        assert json.loads(req("/appstore.json")[2].decode())["apps"] == []
        dl2 = urllib.parse.urlparse(json.loads(req("/appstore.json?udid=OK-UDID")[2].decode())["apps"][0]["downloadURL"]).path
        assert req(dl2)[0] == 403
        assert req(dl2 + "?udid=OK-UDID")[0] == 302

        msrv.shutdown()
        rsrv.shutdown()
        print("[PASS] End-to-end v2 multi-source, incremental sync, OpenList 302 proxy, self-test, metadata edit, old-file cleanup, scanner, and UI")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_cf_source_extract_fusion():
    import plistlib
    tmp = _use_temp_dirs()
    try:
        db.init_db()
        # 1. Test Info.plist extraction (binary plist)
        ipa_p = os.path.join(tmp, "plist_test.ipa")
        raw_plist = plistlib.dumps({
            "CFBundleIdentifier": "com.real.fromplist",
            "CFBundleShortVersionString": "3.4.5",
            "CFBundleDisplayName": "真实应用",
        }, fmt=plistlib.FMT_BINARY)
        with zipfile.ZipFile(ipa_p, "w") as z:
            z.writestr("Payload/Real.app/Info.plist", raw_plist)
        meta = ipa_cleaner.read_ipa_info_plist(ipa_p)
        assert meta["bundle_id"] == "com.real.fromplist" and meta["version"] == "3.4.5", meta

        # 2. Test iosxin URL bundleId extraction, strip_desc, exclude substring, short_code
        assert config.parse_source_input("https://app.iosxin.top/appstore") == ("app.iosxin.top", "https://app.iosxin.top/appstore")
        assert config.parse_source_input("app.iosxin.top/appstore") == ("app.iosxin.top", "https://app.iosxin.top/appstore")
        assert config.parse_source_input("主站 | https://example.com/appstore.json") == ("主站", "https://example.com/appstore.json")
        assert config.parse_source_input("备用｜example.com/appstore") == ("备用", "https://example.com/appstore")
        try:
            config.parse_source_input("file:///etc/passwd")
            raise AssertionError("should reject file://")
        except ValueError:
            pass
        assert config.extract_bundle_id_from_url("https://bq.iosxin.top/d/dir/%E5%BF%83%E5%8A%A8_5.2.8_com.cx.7711.ipa") == "com.cx.7711"
        assert config.clean_description("看广告 promo.example.com 联系123456", "promo.example.com\n123456") == "看广告  联系"
        assert config.matches_exclude({"name": "微信多开Pro"}, ["微信"]) is True
        assert config.matches_exclude({"name": "WeChat Helper"}, ["wechat"]) is True
        assert config.matches_exclude({"name": "Telegram"}, ["wechat"]) is False

        # 3. Test tolerant JSON parsing + iosxin normalization
        iosxin_sample = {
            "name": "测试上游",
            "sourceicon": "https://img.example.com/s.png",
            "apps": [
                {"name": "软件源公告", "type": 0, "version": "1.0", "lock": "0", "downloadURL": "nsk-sign://web?url=https://a.example.com", "size": "0"},
                {"name": "微信分身", "type": 1, "version": "8.0", "lock": "0", "versionDate": "2026-12-24", "downloadURL": "https://cdn.example.com/wx.ipa", "size": "100"},
                {"name": "锁定应用", "type": 2, "version": "1.0", "lock": "1", "versionDate": "2026-12-24", "downloadURL": "", "size": "200"},
                {"name": "心动直播", "type": 1, "version": "5.2.8", "versionDate": "2026-12-24T12:00:00+08:00",
                 "versionDescription": "好应用 promo.example.com", "lock": "0",
                 "downloadURL": "https://cdn.example.com/%E5%BF%83%E5%8A%A8_5.2.8_com.cx.7711.ipa", "size": "50132418.56"},
            ],
        }
        parsed = source_sync._parse_json_tolerant("BOM_PREFIX " + json.dumps(iosxin_sample))
        assert len(parsed["apps"]) == 4

        class MockIosxin(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                b = json.dumps(iosxin_sample).encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        ms = ThreadingHTTPServer(("127.0.0.1", 0), MockIosxin)
        mp = ms.server_address[1]
        threading.Thread(target=ms.serve_forever, daemon=True).start()

        rs = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        rp = rs.server_address[1]
        threading.Thread(target=rs.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{rp}"

        db.set_settings_bulk({
            "exclude_apps": "微信\nwechat",
            "strip_desc_keywords": "promo.example.com",
            "skip_type_zero": "1",
            "skip_locked": "1",
            "extract_public": "0",
        })
        sid = db.save_source({"name": "iosxin测试源", "url": f"http://127.0.0.1:{mp}/appstore", "sync_scope": "new_versions"})
        src = db.get_source(sid)
        _, apps, st_cache, _ = source_sync.fetch_source_apps(src, use_cache=False, include_meta=True)
        # type=0 filtered; 3 remain
        assert len(apps) == 3, apps
        _, cands, _ = source_sync.select_sync_candidates(src, apps)
        # 微信 excluded, 锁定应用 skipped -> only 心动直播 remains with extracted bundleId!
        assert len(cands) == 1 and cands[0]["name"] == "心动直播"
        assert cands[0]["bundleIdentifier"] == "com.cx.7711"
        assert cands[0]["size"] == 50132418
        assert "promo.example.com" not in cands[0]["versionDescription"]

        class NoRedir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl): return None
        op = urllib.request.build_opener(NoRedir)

        def get(path, method="GET"):
            try:
                r = op.open(urllib.request.Request(base + path, method=method))
                return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read()

        # /extract private by default
        assert get("/extract?api=1")[0] == 401
        assert get("/extract")[0] == 302

        # Enable public /extract
        db.set_setting("extract_public", "1")
        st, hdr, hb = get("/extract")
        assert st == 200 and "软件源提取" in hb.decode("utf-8")
        st, hdr, jb = get("/extract?api=1")
        assert st == 200 and hdr.get("Access-Control-Allow-Origin") == "*"
        api_d = json.loads(jb.decode("utf-8"))
        assert api_d["code"] == 1 and len(api_d["data"]["apps"]) == 2, api_d
        live_app = next(a for a in api_d["data"]["apps"] if a["name"] == "心动直播")
        locked_app = next(a for a in api_d["data"]["apps"] if a["name"] == "锁定应用")
        assert locked_app["downloadURL"] == "" and locked_app["shortCode"] == ""
        sc = live_app["shortCode"]
        assert len(sc) == 12

        # /s/<shortCode> 302 redirect
        st, hdr, _ = get(f"/s/{sc}")
        assert st == 302 and "com.cx.7711.ipa" in hdr.get("Location", ""), (st, hdr.get("Location"))

        # /appstore & /appstore.json dual routes + CORS OPTIONS
        st, hdr, _ = get("/appstore", method="OPTIONS")
        assert st == 204 and hdr.get("Access-Control-Allow-Origin") == "*"
        st, hdr, jb = get("/appstore")
        assert st == 200 and hdr.get("Access-Control-Allow-Origin") == "*"
        as_obj = json.loads(jb.decode("utf-8"))
        assert "sourceicon" in as_obj and as_obj["sourceURL"].endswith("/appstore")

        # /extract?format=json sanitized output
        st, _, jb = get("/extract?format=json")
        raw_d = json.loads(jb.decode("utf-8"))
        assert "apps" in raw_d and "sourceURL" not in raw_d

        ms.shutdown()
        rs.shutdown()
        print("[PASS] CF source-extract fusion (iosxin schema, Info.plist, SWR/short-link, /appstore, /extract)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_turnkey_optimizations():
    tmp = tempfile.mkdtemp(prefix="rjy_turnkey_")
    try:
        config.DATA_DIR = tmp
        config.DB_PATH = os.path.join(tmp, "app.db")
        config.FILES_DIR = os.path.join(tmp, "files")
        config.WORK_DIR = os.path.join(tmp, "work")
        config.ensure_dirs()
        db.init_db()
        source_sync._cache.clear()
        source_sync.invalidate_norm_cache()

        # 1. app_id_map + norm cache invalidation
        db.remember_bundle_id("无ID应用", "2.0", "com.test.noid")
        assert db.load_bundle_id_map()[("无ID应用", "2.0")] == "com.test.noid"
        raw_src = {"apps": [{"name": "无ID应用", "version": "2.0", "downloadURL": "https://cdn.example.com/a.ipa"}]}
        res1 = source_sync._filter_and_normalize_list(raw_src, {"id": 1, "name": "s1"}, "", True, cache_key_hint=("u1", 100))
        res2 = source_sync._filter_and_normalize_list(raw_src, {"id": 1, "name": "s1"}, "", True, cache_key_hint=("u1", 100))
        assert res1 is res2 and res1[0]["bundleIdentifier"] == "com.test.noid"
        db.remember_bundle_id("无ID应用", "2.0", "com.test.noid.v2")
        source_sync.invalidate_norm_cache()
        res3 = source_sync._filter_and_normalize_list(raw_src, {"id": 1, "name": "s1"}, "", True, cache_key_hint=("u1", 100))
        assert res3 is not res1 and res3[0]["bundleIdentifier"] == "com.test.noid.v2"

        # 2. force_passthrough_apps
        assert pipeline._should_force_passthrough({"name": "银行App", "bundleIdentifier": "com.bank.app"}, {"force_passthrough_apps": "com.bank.app"}) is True
        assert pipeline._should_force_passthrough({"name": "普通App", "bundleIdentifier": "com.demo.app"}, {"force_passthrough_apps": "com.bank.app"}) is False

        # 3. Login rate limiter (unit + HTTP 429)
        test_ip = "203.0.113.9"
        security.clear_login_failures(test_ip)
        for _ in range(4):
            security.record_login_failure(test_ip)
            assert security.check_login_allowed(test_ip)[0] is True
        security.record_login_failure(test_ip)
        ok_lock, wait_sec = security.check_login_allowed(test_ip)
        assert ok_lock is False and wait_sec > 0
        security.clear_login_failures(test_ip)
        assert security.check_login_allowed(test_ip)[0] is True

        # 4. Ranged parallel download + max_ipa_size_mb guard
        payload = (b"0123456789ABCDEF" * (384 * 1024))  # 6 MB
        range_hits = []

        class MockRangeAndOL(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_HEAD(self):
                if self.path == "/big.ipa":
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("Accept-Ranges", "bytes")
                    self.end_headers()
                    return
                self.send_response(404); self.end_headers()
            def do_GET(self):
                if self.path == "/big.ipa":
                    rng = self.headers.get("Range")
                    if rng and rng.startswith("bytes="):
                        range_hits.append(rng)
                        spec = rng[6:].split("-", 1)
                        s = int(spec[0])
                        e = int(spec[1]) if spec[1] else len(payload) - 1
                        chunk = payload[s:e + 1]
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {s}-{e}/{len(payload)}")
                        self.send_header("Content-Length", str(len(chunk)))
                        self.end_headers()
                        self.wfile.write(chunk)
                        return
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_response(404); self.end_headers()
            def do_POST(self):
                if self.path == "/api/fs/list":
                    ln = int(self.headers.get("Content-Length") or "0")
                    self.rfile.read(ln)
                    b = json.dumps({"code": 200, "data": {"content": [
                        {"name": "quark", "is_dir": True},
                        {"name": "189", "is_dir": True},
                        {"name": "readme.txt", "is_dir": False},
                    ]}}).encode("utf-8")
                    self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
                    return
                self.send_response(404); self.end_headers()

        ms = ThreadingHTTPServer(("127.0.0.1", 0), MockRangeAndOL)
        mp = ms.server_address[1]
        threading.Thread(target=ms.serve_forever, daemon=True).start()

        out_ipa = os.path.join(tmp, "out.ipa")
        pipeline._download_ipa(f"http://127.0.0.1:{mp}/big.ipa", out_ipa, threads=4, max_size_mb=0)
        assert len(range_hits) == 4, range_hits
        assert open(out_ipa, "rb").read() == payload

        # Exceeding max_ipa_size_mb rejected
        try:
            pipeline._download_ipa(f"http://127.0.0.1:{mp}/big.ipa", out_ipa + ".x", threads=4, max_size_mb=2)
            raise AssertionError("should reject oversized IPA")
        except ValueError:
            pass

        # 5. HTTP /login 429 + /api/openlist-dirs + /settings page fields
        rs = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        rp = rs.server_address[1]
        threading.Thread(target=rs.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{rp}"

        class NoRedir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl): return None
        op = urllib.request.build_opener(NoRedir)

        def post(path, data, headers=None):
            req = urllib.request.Request(base + path, data=urllib.parse.urlencode(data).encode("utf-8"), method="POST", headers=headers or {})
            try:
                r = op.open(req)
                return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read()

        # Trigger 429 after 5 wrong passwords on a distinct forwarded IP
        xff = {"X-Forwarded-For": "198.51.100.77"}
        for _ in range(5):
            st, _, _ = post("/login", {"password": "wrong"}, headers=xff)
            assert st == 302
        st, _, body429 = post("/login", {"password": "wrong"}, headers=xff)
        assert st == 429 and "尝试次数过多" in body429.decode("utf-8")

        # Valid login on fresh IP & test /api/openlist-dirs
        st, hdr, _ = post("/login", {"password": "admin123"}, headers={"X-Forwarded-For": "198.51.100.88"})
        assert st == 302
        cookie = hdr.get("Set-Cookie", "").split(";", 1)[0]
        st, _, jb = post("/api/openlist-dirs", {"openlist_url": f"http://127.0.0.1:{mp}", "openlist_token": "tok", "dir": "/"}, headers={"Cookie": cookie})
        assert st == 200
        d = json.loads(jb.decode("utf-8"))
        assert d["ok"] is True and d["dirs"] == ["/189", "/quark"], d

        # Render /settings HTML and verify new fields & tutorial
        html = op.open(urllib.request.Request(base + "/settings", headers={"Cookie": cookie})).read().decode("utf-8")
        for needle in ("读取挂载目录", "OpenList 配置教程", "force_passthrough_apps", "download_threads", "max_ipa_size_mb", "loadOlDirs"):
            assert needle in html, needle

        ms.shutdown()
        rs.shutdown()
        print("[PASS] Turnkey optimizations (app_id_map, norm cache, login 429, ranged download, size guard, force passthrough, openlist-dirs)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_openlist_local_manager():
    tmp = tempfile.mkdtemp(prefix="rjy_oll_")
    try:
        config.DATA_DIR = tmp
        config.DB_PATH = os.path.join(tmp, "app.db")
        config.FILES_DIR = os.path.join(tmp, "files")
        config.WORK_DIR = os.path.join(tmp, "work")
        config.ensure_dirs()
        db.init_db()

        # 1. Safe tar extraction (ignores traversal file, extracts openlist binary with +x)
        tar_path = os.path.join(tmp, "ol.tar.gz")
        with tarfile.open(tar_path, "w:gz") as tf:
            bad = b"evil"
            ti_bad = tarfile.TarInfo("../../evil")
            ti_bad.size = len(bad)
            tf.addfile(ti_bad, io.BytesIO(bad))
            good = b"#!/bin/sh\necho ok\n"
            ti_good = tarfile.TarInfo("openlist")
            ti_good.size = len(good)
            tf.addfile(ti_good, io.BytesIO(good))
        dest_bin = os.path.join(tmp, "openlist", "openlist")
        os.makedirs(os.path.dirname(dest_bin), exist_ok=True)
        openlist_local._extract_openlist_binary(tar_path, dest_bin)
        assert os.path.isfile(dest_bin) and os.access(dest_bin, os.X_OK)
        assert not os.path.exists(os.path.join(tmp, "evil"))

        # 2. Token parsing & port rewrite & recommended settings
        assert openlist_local._parse_admin_token("INFO\nAdmin token: openlist-abc123DEF456\n") == "openlist-abc123DEF456"
        cfg_file = os.path.join(tmp, "config.json")
        with open(cfg_file, "w", encoding="utf-8") as f:
            json.dump({"scheme": {"http_port": 5244}}, f)
        assert openlist_local._update_config_port(cfg_file, 5344) is True
        assert json.load(open(cfg_file))["scheme"]["http_port"] == 5344

        openlist_local.apply_recommended_rjy_settings("http://127.0.0.1:5244", "tok-xyz")
        assert db.get_setting("storage") == "openlist"
        assert db.get_setting("openlist_link_mode") == "proxy_302"
        assert db.get_setting("openlist_delete_old") == "1"
        assert db.get_setting("openlist_as_task") == "0"
        assert db.get_setting("openlist_token") == "tok-xyz"
        db.set_setting("openlist_local_password", "SecretPass123")

        # 3. Mock OpenList admin API for status, scan, auto-apply path, and optimize-302
        state = {
            "storages": [
                {"id": 7, "mount_path": "/189", "driver": "189CloudPC", "status": "work",
                 "disabled": False, "web_proxy": True, "webdav_policy": "native_proxy"}
            ],
            "admin_ok": True,
        }

        class MockOpenList(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                if self.path == "/api/public/settings":
                    b = json.dumps({"code": 200, "data": {"version": "v4.2.10"}}).encode("utf-8")
                elif self.path == "/api/admin/storage/list":
                    if not state["admin_ok"]:
                        b = json.dumps({"code": 403, "message": "forbidden"}).encode("utf-8")
                    else:
                        b = json.dumps({"code": 200, "data": {"content": state["storages"]}}).encode("utf-8")
                elif self.path.startswith("/api/admin/storage/get?id="):
                    b = json.dumps({"code": 200, "data": state["storages"][0]}).encode("utf-8")
                else:
                    self.send_response(404); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            def do_POST(self):
                ln = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(ln).decode("utf-8") if ln else "{}"
                if self.path == "/api/admin/storage/update":
                    obj = json.loads(raw)
                    state["storages"][0] = obj
                    b = json.dumps({"code": 200, "message": "success"}).encode("utf-8")
                elif self.path == "/api/fs/list":
                    b = json.dumps({"code": 200, "data": {"content": [{"name": "quark", "is_dir": True}]}}).encode("utf-8")
                else:
                    self.send_response(404); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        ms = ThreadingHTTPServer(("127.0.0.1", 0), MockOpenList)
        mp = ms.server_address[1]
        threading.Thread(target=ms.serve_forever, daemon=True).start()
        ol_url = f"http://127.0.0.1:{mp}"
        db.set_setting("openlist_url", ol_url)
        db.set_setting("openlist_path", "/ipa-pipeline")

        rs = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        rp = rs.server_address[1]
        threading.Thread(target=rs.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{rp}"

        class NoRedir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl): return None
        op = urllib.request.build_opener(NoRedir)

        def get(path, headers=None):
            try:
                r = op.open(urllib.request.Request(base + path, headers=headers or {}))
                return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read()

        def post(path, data, headers=None):
            req = urllib.request.Request(base + path, data=urllib.parse.urlencode(data).encode("utf-8"), method="POST", headers=headers or {})
            try:
                r = op.open(req)
                return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read()

        # Unauthenticated status rejected
        assert get("/api/openlist-local/status")[0] == 401

        st, hdr, _ = post("/login", {"password": "admin123"}, headers={"X-Forwarded-For": "198.51.100.99"})
        assert st == 302
        cookie = hdr.get("Set-Cookie", "").split(";", 1)[0]

        # Status hides password unless include_secrets=1
        st, _, sb = get("/api/openlist-local/status", headers={"Cookie": cookie})
        sd = json.loads(sb.decode("utf-8"))
        assert st == 200 and sd["reachable"] is True and sd["version"] == "v4.2.10"
        assert "admin_password" not in sd
        st, _, sb2 = get("/api/openlist-local/status?include_secrets=1", headers={"Cookie": cookie})
        sd2 = json.loads(sb2.decode("utf-8"))
        assert sd2["admin_password"] == "SecretPass123" and sd2["saved_openlist_token"] == "tok-xyz"

        # Scan detects non-optimal 302 storage and auto-applies /189/ipa-pipeline
        st, _, scb = post("/api/openlist-local/scan", {"openlist_url": ol_url, "openlist_token": "tok-xyz"}, headers={"Cookie": cookie})
        scd = json.loads(scb.decode("utf-8"))
        assert st == 200 and scd["ok"] is True and scd["applied_path"] == "/189/ipa-pipeline"
        assert scd["storages"][0]["optimal"] is False and scd["storages"][0]["can_optimize"] is True

        # Optimize 302 updates storage and re-scan shows optimal
        st, _, ob = post("/api/openlist-local/optimize", {"storage_id": "7", "openlist_url": ol_url, "openlist_token": "tok-xyz"}, headers={"Cookie": cookie})
        assert st == 200 and json.loads(ob.decode("utf-8"))["ok"] is True
        st, _, scb2 = post("/api/openlist-local/scan", {"openlist_url": ol_url, "openlist_token": "tok-xyz"}, headers={"Cookie": cookie})
        assert json.loads(scb2.decode("utf-8"))["storages"][0]["optimal"] is True

        # Fallback to /api/fs/list when admin API returns 403
        state["admin_ok"] = False
        st, _, scb3 = post("/api/openlist-local/scan", {"openlist_url": ol_url, "openlist_token": "tok-xyz", "auto_apply": "0"}, headers={"Cookie": cookie})
        scd3 = json.loads(scb3.decode("utf-8"))
        assert scd3["ok"] is True and scd3["source"] == "fs" and scd3["storages"][0]["mount_path"] == "/quark"

        # /settings HTML includes new panel
        html = get("/settings", headers={"Cookie": cookie})[2].decode("utf-8")
        for needle in ("ol-local-box", "一键安装并启动 OpenList", "扫描已挂载存储", "toggleOlAutoScan", "optimizeOlStorage"):
            assert needle in html, needle

        ms.shutdown()
        rs.shutdown()
        print("[PASS] Local OpenList installer helpers, status auth, storage scan, auto-apply path, and 302 optimizer")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_sync_since_and_dedup():
    tmp = tempfile.mkdtemp(prefix="rjy_since_")
    try:
        config.DATA_DIR = tmp
        config.DB_PATH = os.path.join(tmp, "app.db")
        config.FILES_DIR = os.path.join(tmp, "files")
        config.WORK_DIR = os.path.join(tmp, "work")
        config.ensure_dirs()
        db.init_db()

        # Invalid date rejected
        try:
            db.save_source({"url": "https://example.com/appstore", "sync_since": "2026-13-45"})
            raise AssertionError("should reject invalid date")
        except ValueError:
            pass

        sid = db.save_source({"url": "https://example.com/appstore", "sync_since": "2026-12-20", "sync_scope": "new_versions"})
        src = db.get_source(sid)
        assert src["sync_since"] == "2026-12-20"

        apps = [
            {"name": "新应用", "version": "1.0", "bundleIdentifier": "com.a.new", "versionDate": "2026-12-24T01:00:00Z", "downloadURL": "https://cdn.example.com/a.ipa", "_unlocked": True},
            {"name": "边界当天", "version": "1.0", "bundleIdentifier": "com.b.day", "versionDate": "2026-12-20", "downloadURL": "https://cdn.example.com/b.ipa", "_unlocked": True},
            {"name": "历史老应用", "version": "1.0", "bundleIdentifier": "com.c.old", "versionDate": "2026-12-19", "downloadURL": "https://cdn.example.com/c.ipa", "_unlocked": True},
            {"name": "无日期应用", "version": "1.0", "bundleIdentifier": "com.d.nodate", "versionDate": "", "downloadURL": "https://cdn.example.com/d.ipa", "_unlocked": True},
        ]
        _, cands, _ = source_sync.select_sync_candidates(src, apps)
        assert [a["name"] for a in cands] == ["新应用", "边界当天"], cands

        # UI includes date input, Set Today button, and table badge
        from rjy import ui
        html = ui.page_sources([src])
        for needle in ("src-since", "sync_since", "设为今天", "自 2026-12-20 起", "setSinceToday"):
            assert needle in html, needle

        # Queue dedup skips identical (bundle_id, version) and (name, version)
        t1, c1 = pipeline.enqueue(apps[0], source=src)
        t2, c2 = pipeline.enqueue(apps[0], source=src)
        assert c1 is True and c2 is False and t1 == t2

        print("[PASS] sync_since validation, filtering, UI, and queue dedup")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_deep_cleaner_and_scanner()
    test_v1_migration()
    test_e2e_openlist_302_and_ui()
    test_cf_source_extract_fusion()
    test_turnkey_optimizations()
    test_openlist_local_manager()
    test_sync_since_and_dedup()
    print("ALL V2 TESTS PASSED")
