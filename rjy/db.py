"""SQLite WAL 数据库层、平滑迁移（兼容 v1）与核心 CRUD。"""

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime

from . import config


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _table_columns(c, table):
    rows = c.execute("PRAGMA table_info({})".format(table)).fetchall()
    return {r["name"] for r in rows}


def _ensure_column(c, table, column, col_def):
    if column not in _table_columns(c, table):
        c.execute("ALTER TABLE {} ADD COLUMN {} {}".format(table, column, col_def))


def _table_exists(c, table):
    row = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    return row is not None


def _hash_default_pw():
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", config.DEFAULT_PASSWORD.encode("utf-8"), salt.encode("utf-8"), 120000)
    return "pbkdf2_sha256$120000${}${}".format(salt, dk.hex())


def _migrate_entries_if_needed(c):
    if not _table_exists(c, "entries"):
        return
    cols = _table_columns(c, "entries")
    if "dl_token" in cols and "app_key" in cols and "id" in cols:
        return
    # 从旧版 entries(name, version, data, file, size, updated) 平滑迁移
    old_rows = c.execute("SELECT * FROM entries").fetchall()
    c.execute("ALTER TABLE entries RENAME TO entries_v1_bak")
    c.execute("""
    CREATE TABLE entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        app_key TEXT NOT NULL,
        bundle_id TEXT DEFAULT '',
        name TEXT NOT NULL,
        version TEXT NOT NULL,
        data TEXT NOT NULL,
        storage TEXT DEFAULT 'local',
        file TEXT DEFAULT '',
        remote_path TEXT DEFAULT '',
        size INTEGER DEFAULT 0,
        updated TEXT DEFAULT '',
        source_id INTEGER DEFAULT 0,
        process_mode TEXT DEFAULT 'deep',
        hidden INTEGER DEFAULT 0,
        custom_name TEXT DEFAULT '',
        custom_icon TEXT DEFAULT '',
        custom_desc TEXT DEFAULT '',
        dl_token TEXT UNIQUE,
        UNIQUE(app_key, version)
    )
    """)
    for r in old_rows:
        rd = dict(r)
        raw_data = rd.get("data") or "{}"
        try:
            meta = json.loads(raw_data)
        except Exception:
            meta = {}
        bid = (rd.get("bundle_id") or meta.get("bundleIdentifier") or "").strip()
        name = (rd.get("name") or meta.get("name") or "").strip()
        app_key = bid or name
        ver = str(rd.get("version") or meta.get("version") or "")
        fn = rd.get("file") or ""
        storage = "local" if fn else "openlist"
        tok = secrets.token_urlsafe(12)
        c.execute(
            """INSERT OR IGNORE INTO entries(
                app_key, bundle_id, name, version, data, storage, file, remote_path,
                size, updated, source_id, process_mode, dl_token
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (app_key, bid, name, ver, raw_data, storage, fn, "", rd.get("size") or 0, rd.get("updated") or "", 0, "deep", tok),
        )
    c.execute("DROP TABLE entries_v1_bak")


def init_db():
    config.ensure_dirs()
    with conn() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        c.execute("""
        CREATE TABLE IF NOT EXISTS sources(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            udid TEXT DEFAULT '',
            enabled INTEGER DEFAULT 1,
            process_mode TEXT DEFAULT 'deep',
            sync_scope TEXT DEFAULT 'new_versions',
            sync_limit INTEGER DEFAULT 20,
            sync_since TEXT DEFAULT '',
            target_dir TEXT DEFAULT '',
            plugins_extra TEXT DEFAULT '',
            exclude_apps TEXT DEFAULT '',
            auto_sync INTEGER DEFAULT 1,
            last_sync_at TEXT DEFAULT '',
            last_status TEXT DEFAULT '',
            last_msg TEXT DEFAULT '',
            created_at TEXT DEFAULT ''
        )
        """)
        _migrate_entries_if_needed(c)
        c.execute("""
        CREATE TABLE IF NOT EXISTS entries(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app_key TEXT NOT NULL,
            bundle_id TEXT DEFAULT '',
            name TEXT NOT NULL,
            version TEXT NOT NULL,
            data TEXT NOT NULL,
            storage TEXT DEFAULT 'openlist',
            file TEXT DEFAULT '',
            remote_path TEXT DEFAULT '',
            size INTEGER DEFAULT 0,
            updated TEXT DEFAULT '',
            source_id INTEGER DEFAULT 0,
            process_mode TEXT DEFAULT 'deep',
            hidden INTEGER DEFAULT 0,
            custom_name TEXT DEFAULT '',
            custom_icon TEXT DEFAULT '',
            custom_desc TEXT DEFAULT '',
            dl_token TEXT UNIQUE,
            UNIQUE(app_key, version)
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            version TEXT,
            status TEXT,
            msg TEXT,
            created TEXT,
            finished TEXT,
            bundle_id TEXT DEFAULT '',
            app_json TEXT DEFAULT '',
            source_id INTEGER DEFAULT 0,
            stage TEXT DEFAULT '',
            process_mode TEXT DEFAULT 'deep',
            report_json TEXT DEFAULT '',
            retry_count INTEGER DEFAULT 0,
            max_retries INTEGER DEFAULT 1,
            next_retry_at INTEGER DEFAULT 0,
            started TEXT DEFAULT ''
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            msg TEXT,
            level TEXT DEFAULT 'info'
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS sessions(
            token TEXT PRIMARY KEY,
            expires_at INTEGER
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS app_id_map(
            app_name TEXT NOT NULL,
            version TEXT NOT NULL,
            bundle_id TEXT NOT NULL,
            updated_at TEXT DEFAULT '',
            PRIMARY KEY(app_name, version)
        )
        """)

        # 兼容老表补齐字段
        for col, cdef in (
            ("bundle_id", "TEXT DEFAULT ''"),
            ("app_json", "TEXT DEFAULT ''"),
            ("source_id", "INTEGER DEFAULT 0"),
            ("stage", "TEXT DEFAULT ''"),
            ("process_mode", "TEXT DEFAULT 'deep'"),
            ("report_json", "TEXT DEFAULT ''"),
            ("retry_count", "INTEGER DEFAULT 0"),
            ("max_retries", "INTEGER DEFAULT 1"),
            ("next_retry_at", "INTEGER DEFAULT 0"),
            ("started", "TEXT DEFAULT ''"),
        ):
            _ensure_column(c, "tasks", col, cdef)
        _ensure_column(c, "sources", "sync_since", "TEXT DEFAULT ''")
        _ensure_column(c, "logs", "level", "TEXT DEFAULT 'info'")

        for k, v in config.DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(k, v) VALUES(?, ?)", (k, v))
        c.execute("INSERT OR IGNORE INTO settings(k, v) VALUES(?, ?)", ("admin_password_hash", _hash_default_pw()))

        # 把旧版 settings.source_url 自动迁移成第一条上游源
        src_cnt = c.execute("SELECT COUNT(*) c FROM sources").fetchone()["c"]
        if src_cnt == 0:
            row_url = c.execute("SELECT v FROM settings WHERE k='source_url'").fetchone()
            old_url = (row_url["v"] if row_url else "").strip()
            if old_url and old_url != config.DEFAULT_SOURCE_URL:
                row_udid = c.execute("SELECT v FROM settings WHERE k='upstream_udid'").fetchone()
                row_excl = c.execute("SELECT v FROM settings WHERE k='exclude_apps'").fetchone()
                row_lim = c.execute("SELECT v FROM settings WHERE k='limit'").fetchone()
                c.execute(
                    """INSERT INTO sources(name, url, udid, enabled, process_mode, sync_scope, sync_limit, exclude_apps, auto_sync, created_at)
                       VALUES(?, ?, ?, 1, 'deep', 'new_versions', ?, ?, 1, ?)""",
                    (
                        "默认上游源",
                        old_url,
                        (row_udid["v"] if row_udid else "").strip(),
                        config.parse_int(row_lim["v"] if row_lim else 20, 20, 1, 500),
                        (row_excl["v"] if row_excl else "").strip(),
                        config.now_ts(),
                    ),
                )

        # 重启恢复：running 回退为 queued 以便重启后自动续跑；无 app_json 的标为 failed
        c.execute(
            "UPDATE tasks SET status='queued', stage='queued', msg='服务重启后重新排队' WHERE status='running' AND app_json!=''"
        )
        c.execute(
            "UPDATE tasks SET status='failed', stage='failed', msg='服务重启中断且缺少原始数据', finished=? WHERE status IN ('queued','running') AND (app_json='' OR app_json IS NULL)",
            (config.now_hms(),),
        )
        c.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))

    # 清理上次崩溃残留的临时文件
    for fn in os.listdir(config.WORK_DIR):
        fp = os.path.join(config.WORK_DIR, fn)
        try:
            if os.path.isfile(fp) or os.path.islink(fp):
                os.remove(fp)
            elif os.path.isdir(fp):
                shutil.rmtree(fp)
        except OSError:
            pass


def get_setting(k):
    with conn() as c:
        row = c.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    if row is not None:
        return row["v"]
    return config.DEFAULT_SETTINGS.get(k, "")


def get_all_settings():
    with conn() as c:
        rows = c.execute("SELECT k, v FROM settings").fetchall()
    data = dict(config.DEFAULT_SETTINGS)
    for r in rows:
        data[r["k"]] = r["v"]
    return data


def set_setting(k, v):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(k, v) VALUES(?, ?)", (k, str(v)))


def set_settings_bulk(updates):
    with conn() as c:
        for k, v in updates.items():
            c.execute("INSERT OR REPLACE INTO settings(k, v) VALUES(?, ?)", (k, str(v)))


def log(msg, level="info"):
    ts = config.now_ts()
    text = str(msg)
    lvl = level if level in ("info", "ok", "warn", "err") else "info"
    try:
        with conn() as c:
            c.execute("INSERT INTO logs(ts, msg, level) VALUES(?, ?, ?)", (ts, text, lvl))
            c.execute(
                "DELETE FROM logs WHERE id <= (SELECT id FROM logs ORDER BY id DESC LIMIT 1 OFFSET ?)",
                (config.MAX_LOGS,),
            )
    except Exception:
        pass
    print("[{}][{}] {}".format(ts, lvl.upper(), text), flush=True)


# ---------- 上游源 CRUD ----------

def list_sources(enabled_only=False):
    with conn() as c:
        if enabled_only:
            rows = c.execute("SELECT * FROM sources WHERE enabled=1 ORDER BY id ASC").fetchall()
        else:
            rows = c.execute("SELECT * FROM sources ORDER BY id ASC").fetchall()
    return [dict(r) for r in rows]


def get_source(source_id):
    with conn() as c:
        row = c.execute("SELECT * FROM sources WHERE id=?", (int(source_id),)).fetchone()
    return dict(row) if row else None


def save_source(data, source_id=None):
    raw_url = (data.get("url") or "").strip()
    raw_name = (data.get("name") or "").strip()
    name, url = config.parse_source_input(raw_url, fallback_name=raw_name)
    udid = (data.get("udid") or "").strip()
    enabled = 1 if str(data.get("enabled", "1")) == "1" else 0
    mode = data.get("process_mode") or "deep"
    if mode not in ("deep", "passthrough"):
        mode = "deep"
    scope = data.get("sync_scope") or "new_versions"
    if scope not in ("new_versions", "latest_day", "manual"):
        scope = "new_versions"
    limit = config.parse_int(data.get("sync_limit"), 20, 1, 500)
    sync_since = (data.get("sync_since") or "").strip()[:10]
    if sync_since:
        try:
            sync_since = datetime.strptime(sync_since, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            raise ValueError("起始日期格式不正确，请使用 YYYY-MM-DD")
    target_dir = config.normalize_openlist_path(data.get("target_dir") or "")
    plugins_extra = (data.get("plugins_extra") or "").strip()
    exclude_apps = (data.get("exclude_apps") or "").strip()
    auto_sync = 1 if str(data.get("auto_sync", "1")) == "1" else 0

    with conn() as c:
        if source_id:
            c.execute(
                """UPDATE sources SET name=?, url=?, udid=?, enabled=?, process_mode=?,
                   sync_scope=?, sync_limit=?, sync_since=?, target_dir=?, plugins_extra=?, exclude_apps=?, auto_sync=?
                   WHERE id=?""",
                (name, url, udid, enabled, mode, scope, limit, sync_since, target_dir, plugins_extra, exclude_apps, auto_sync, int(source_id)),
            )
            return int(source_id)
        cur = c.execute(
            """INSERT INTO sources(name, url, udid, enabled, process_mode, sync_scope, sync_limit, sync_since,
               target_dir, plugins_extra, exclude_apps, auto_sync, created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (name, url, udid, enabled, mode, scope, limit, sync_since, target_dir, plugins_extra, exclude_apps, auto_sync, config.now_ts()),
        )
        return cur.lastrowid


def update_source_sync_status(source_id, status, msg):
    if not source_id:
        return
    with conn() as c:
        c.execute(
            "UPDATE sources SET last_sync_at=?, last_status=?, last_msg=? WHERE id=?",
            (config.now_ts(), status, str(msg)[:240], int(source_id)),
        )


def delete_source(source_id):
    with conn() as c:
        c.execute("DELETE FROM sources WHERE id=?", (int(source_id),))


# ---------- 收录应用 CRUD ----------

def list_entries(include_hidden=True):
    with conn() as c:
        sql = "SELECT * FROM entries ORDER BY updated DESC, id DESC" if include_hidden else "SELECT * FROM entries WHERE hidden=0 ORDER BY updated DESC, id DESC"
        rows = c.execute(sql).fetchall()
    return [dict(r) for r in rows]


def get_entry(entry_id):
    with conn() as c:
        row = c.execute("SELECT * FROM entries WHERE id=?", (int(entry_id),)).fetchone()
    return dict(row) if row else None


def get_entry_by_token(dl_token):
    with conn() as c:
        row = c.execute("SELECT * FROM entries WHERE dl_token=?", (dl_token,)).fetchone()
    return dict(row) if row else None


def update_entry_meta(entry_id, custom_name, custom_icon, custom_desc, hidden):
    if custom_icon:
        config.validate_http_url(custom_icon)
    with conn() as c:
        c.execute(
            "UPDATE entries SET custom_name=?, custom_icon=?, custom_desc=?, hidden=? WHERE id=?",
            (custom_name.strip(), custom_icon.strip(), custom_desc.strip(), 1 if hidden else 0, int(entry_id)),
        )


def remember_bundle_id(app_name, version, bundle_id):
    name = (app_name or "").strip()
    ver = str(version or "").strip()
    bid = (bundle_id or "").strip()
    if not name or not bid:
        return
    with conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO app_id_map(app_name, version, bundle_id, updated_at) VALUES(?, ?, ?, ?)",
            (name, ver, bid, config.now_ts()),
        )


def load_bundle_id_map():
    with conn() as c:
        rows = c.execute("SELECT app_name, version, bundle_id FROM app_id_map").fetchall()
    return {(r["app_name"], r["version"]): r["bundle_id"] for r in rows}

