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

from rjy import config, db, ipa_cleaner, openlist, pipeline, security, source_sync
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


if __name__ == "__main__":
    test_deep_cleaner_and_scanner()
    test_v1_migration()
    test_e2e_openlist_302_and_ui()
    print("ALL V2 TESTS PASSED")
