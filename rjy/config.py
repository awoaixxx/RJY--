"""路径、常量、默认配置与通用工具函数（零第三方依赖，Python 3.8+）。"""

import fnmatch
import hashlib
import html
import os
import re
import urllib.parse
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
FILES_DIR = os.path.join(DATA_DIR, "files")
WORK_DIR = os.path.join(DATA_DIR, "work")
DB_PATH = os.path.join(DATA_DIR, "app.db")

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8899"))
DEFAULT_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_LOGS = 2000
SESSION_TTL_SECONDS = 7 * 24 * 3600
UPSTREAM_CACHE_TTL = 300          # 5 分钟内视为新鲜命中
UPSTREAM_STALE_TTL = 1800         # 5~30 分钟内 SWR 秒回并后台静默刷新
HTTP_CHUNK_SIZE = 1024 * 1024     # 1 MB
USER_AGENT = "CFNetwork/1492.0.1 Darwin/23.3.0"

# 全能签 / 轻松签 / app.iosxin.top/appstore 分类映射
TYPE_MAP = {
    "0": "公告",
    "1": "应用",
    "2": "游戏",
    "3": "影视",
    "4": "工具",
    "5": "插件",
}

DEFAULT_SOURCE_URL = "https://example.com/appstore"

# 常见注入框架 / 插件预设，仅作为 UI 一键加入与体检标记参考，用户可自由增删
PLUGIN_PRESETS = [
    {"name": "libsubstrate.dylib", "label": "CydiaSubstrate 动态库", "cat": "注入框架"},
    {"name": "CydiaSubstrate.framework", "label": "CydiaSubstrate Framework", "cat": "注入框架"},
    {"name": "libsubstitute.dylib", "label": "Substitute 动态库", "cat": "注入框架"},
    {"name": "libellekit.dylib", "label": "ElleKit 动态库", "cat": "注入框架"},
    {"name": "FridaGadget.dylib", "label": "FridaGadget", "cat": "调试注入"},
    {"name": "xiaoxin.dylib", "label": "xiaoxin 插件", "cat": "常见插件"},
    {"name": "libhooker.dylib", "label": "libhooker", "cat": "注入框架"},
    {"name": "Alder.dylib", "label": "Alder 注入库", "cat": "常见插件"},
]

KNOWN_INJECT_KEYWORDS = (
    "substrate", "substitute", "ellekit", "libhooker", "fridagadget",
    "tweak", "inject", "crack", "unlock", "xiaoxin", "flex",
    "dylibloader", "trollfools", "insert_dylib", "azule", "sileo",
)

DEFAULT_SETTINGS = {
    # 兼容旧版单一源字段（迁移时会导入 sources 表）
    "source_url": DEFAULT_SOURCE_URL,
    "upstream_udid": os.environ.get("DEFAULT_UPSTREAM_UDID", ""),
    "exclude_apps": "",
    # 上游源（ESign / iosxin）过滤与脱敏设置（融合自 CF source-extract）
    "skip_type_zero": "1",           # 自动过滤 type=0 公告/推广跳转项
    "skip_locked": "1",              # 自动过滤 lock=1 或无有效 http 下载地址的条目
    "strip_desc_keywords": "",       # 一行一个推广域名/联系方式，从简介中自动移除
    # 插件深度移除设置
    "default_process_mode": "deep",  # deep | passthrough
    "force_passthrough_apps": "",    # 一行一个应用名或 Bundle ID，自动同步时强制原样搬运
    "plugins": "libsubstrate.dylib\nxiaoxin.dylib",
    "deep_remove_plist": "1",        # 删除与被移除 dylib/framework 同名的 .plist
    "deep_remove_empty_dirs": "1",   # 清理移除后变空的注入目录（Dylibs/Tweaks 等）
    "deep_remove_codesign": "1",     # 实际发生修改时清理已失效的 _CodeSignature
    "deep_remove_rpath": "1",        # 清理指向被移除注入目录的失效 LC_RPATH
    "deep_strip_dangling": "1",      # 移除指向本次已删除文件的悬空 LC_LOAD_DYLIB
    # 同步、下载与自动化调度
    "scope": "new_versions",         # new_versions | latest_day | manual
    "limit": "20",
    "download_threads": "4",         # 分片并发下载线程数（1=单线程断点续传）
    "max_ipa_size_mb": "0",          # 单包体积上限 MB（0=不限制）
    "schedule_enabled": "0",
    "schedule_mode": "daily",        # daily | interval
    "schedule_time": "03:00",
    "schedule_interval_hours": "6",
    "max_retries": "1",
    "webhook_url": "",
    # 存储与 OpenList 多网盘 302
    "storage": "openlist",           # openlist | local
    "openlist_url": "http://127.0.0.1:5244",
    "openlist_public_url": "",       # 对外下载域名，留空则同 openlist_url
    "openlist_token": "",
    "openlist_path": "/ipa-pipeline",
    "openlist_path_template": "{dir}/{fname}",  # {dir}/{fname} 或 {dir}/{bundle_id}/{fname}
    "openlist_link_mode": "proxy_302",          # proxy_302 | openlist_d | raw_url
    "openlist_verify_retries": "3",             # 上传后列表校验重试次数（应对部分网盘延迟）
    "openlist_verify_delay": "2",               # 重试间隔秒数
    "openlist_delete_old": "1",                 # 新版上传成功后自动删除网盘旧版本
    "openlist_as_task": "0",                    # OpenList As-Task 头
    # 提取页与短链（融合自 CF source-extract）
    "extract_public": "0",           # 0=仅登录后可访问 /extract；1=公开访问
    "extract_notice": "破解软件在签名时移除以下插件，一定要移除：\nlibsubstrate.dylib\nxiaoxin.dylib",
    # 软件源发布与访问控制
    "public_base": "",
    "deploy_source_url": "",
    "source_name": "IPA App Store",
    "source_icon": "",
    "source_identifier": "ipa-source-manager",
    "announcement": "自动同步并深度处理后的软件源",
    "unlock_enabled": "0",
    "unlock_udids": "",
}

ALLOWED_SETTINGS_KEYS = tuple(DEFAULT_SETTINGS.keys())


def ensure_dirs():
    os.makedirs(FILES_DIR, exist_ok=True)
    os.makedirs(WORK_DIR, exist_ok=True)


def esc(val):
    return html.escape("" if val is None else str(val), quote=True)


def now_ts():
    return datetime.now().strftime("%m-%d %H:%M:%S")


def now_hms():
    return datetime.now().strftime("%H:%M:%S")


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def validate_http_url(url):
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL 必须以 http:// 或 https:// 开头")
    return raw


def parse_source_input(raw_text, fallback_name=""):
    """解析合并后的单个软件源输入框：支持 URL、无协议域名，或 '名称 | URL'。"""
    text = (raw_text or "").strip()
    name = (fallback_name or "").strip()
    if not text:
        raise ValueError("请填写软件源地址")
    for sep in ("|", "｜"):
        if sep in text:
            left, right = text.split(sep, 1)
            if right.strip():
                name = left.strip() or name
                text = right.strip()
                break
    if "://" not in text:
        if re.match(r"^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(:\d+)?(/.*)?$", text):
            text = "https://" + text
    url = validate_http_url(text)
    if not url:
        raise ValueError("请填写软件源地址")
    if not name:
        name = urllib.parse.urlparse(url).netloc or "未命名上游源"
    return name, url


def normalize_openlist_path(path):
    raw = (path or "").strip().replace("\\", "/")
    if not raw or raw == "/":
        return ""
    parts = [p for p in raw.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError("OpenList 目录不能包含 ..")
    return "/" + "/".join(parts)


def join_remote_path(*parts):
    segs = []
    for p in parts:
        if not p:
            continue
        for s in str(p).replace("\\", "/").split("/"):
            if s and s != ".":
                if s == "..":
                    raise ValueError("非法远端路径")
                segs.append(s)
    return "/" + "/".join(segs) if segs else "/"


def build_openlist_d_url(public_ol_url, remote_path, sign=""):
    ol = validate_http_url(public_ol_url).rstrip("/")
    rel = remote_path.lstrip("/")
    quoted = "/".join(urllib.parse.quote(seg, safe="") for seg in rel.split("/"))
    url = ol + "/d/" + quoted
    if sign:
        url += "?sign=" + urllib.parse.quote(sign, safe="")
    return url


def parse_int(val, default=0, min_val=None, max_val=None):
    try:
        n = int(str(val).strip())
    except (ValueError, TypeError):
        n = default
    if min_val is not None:
        n = max(min_val, n)
    if max_val is not None:
        n = min(max_val, n)
    return n


def parse_size_bytes(val):
    if val is None or val == "":
        return 0
    try:
        return max(0, int(float(val)))
    except (ValueError, TypeError):
        return 0


def format_size(val):
    b = parse_size_bytes(val)
    if b <= 0:
        return "—"
    if b >= 1024 ** 3:
        return "{:.2f} GB".format(b / (1024 ** 3))
    if b >= 1024 ** 2:
        return "{:.1f} MB".format(b / (1024 ** 2))
    if b >= 1024:
        return "{:.0f} KB".format(b / 1024)
    return "{} B".format(b)


def normalize_time_hhmm(val):
    raw = (val or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{1,2})$", raw)
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return "{:02d}:{:02d}".format(hh, mm)
    return None


def app_key_of(app):
    bid = (app.get("bundleIdentifier") or app.get("bundle_id") or "").strip()
    return bid or (app.get("name") or "").strip()


def make_ascii_filename(app, ver):
    """生成 100% ASCII 且稳定的文件名，兼容 189/115/夸克/阿里/OneDrive 等网盘。"""
    ident = app_key_of(app)
    digest = hashlib.sha1(ident.encode("utf-8", "ignore")).hexdigest()[:8]
    raw_base = (app.get("bundleIdentifier") or app.get("name") or "app").strip()
    ascii_base = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_base).strip("._-") or "app"
    ascii_base = ascii_base[:48]
    ascii_ver = re.sub(r"[^A-Za-z0-9._-]+", "_", str(ver or "0")).strip("._-") or "0"
    ascii_ver = ascii_ver[:24]
    return "{}_{}_{}.ipa".format(ascii_base, digest, ascii_ver)


def parse_plugin_rules(*raw_texts):
    """解析多段插件规则文本（忽略空行和 # 注释），支持精确名、通配符、路径后缀。"""
    rules = []
    seen = set()
    for raw in raw_texts:
        for line in (raw or "").splitlines():
            item = line.strip()
            if not item or item.startswith("#"):
                continue
            norm = item.replace("\\", "/").rstrip("/")
            if norm and norm not in seen:
                seen.add(norm)
                rules.append(norm)
    return rules


def matches_plugin_rule(path_or_name, rules):
    """判断文件名或 IPA 内相对路径是否命中任意插件规则（大小写敏感 + 通配符支持）。"""
    if not rules:
        return None
    norm = (path_or_name or "").replace("\\", "/").rstrip("/")
    if not norm:
        return None
    base = os.path.basename(norm)
    base_no_ext = os.path.splitext(base)[0]
    norm_lower = norm.lower()
    base_lower = base.lower()

    for rule in rules:
        has_wild = any(ch in rule for ch in ("*", "?", "["))
        r_lower = rule.lower()
        if "/" in rule:
            r_trim = rule.lstrip("/")
            if has_wild:
                if fnmatch.fnmatch(norm, "*" + r_trim) or fnmatch.fnmatch(norm_lower, "*" + r_lower.lstrip("/")):
                    return rule
            elif norm.endswith(r_trim) or ("/" + r_trim + "/") in ("/" + norm + "/"):
                return rule
        else:
            if has_wild:
                if fnmatch.fnmatch(base, rule) or fnmatch.fnmatch(base_lower, r_lower):
                    return rule
            elif base == rule or base_lower == r_lower:
                return rule
            # 允许写 foo.dylib 同时匹配 foo.framework/foo 目录或无后缀主体名
            elif r_lower.endswith(".dylib") and base_lower == (r_lower[:-6] + ".framework"):
                return rule
            elif r_lower.endswith(".framework") and (base_lower == r_lower or base_no_ext.lower() == r_lower[:-10]):
                return rule
    return None


def looks_suspicious_plugin(name):
    low = (name or "").lower()
    return any(kw in low for kw in KNOWN_INJECT_KEYWORDS)


def short_code(url):
    """与 CF Worker source-extract 完全一致的 12 位 SHA-256 短链码。"""
    return hashlib.sha256((url or "").encode("utf-8")).hexdigest()[:12]


def is_valid_download_url(url):
    u = (url or "").strip()
    return u.startswith(("http://", "https://"))


def extract_bundle_id_from_url(url):
    """从类似 心动直播_5.2.8_com.cx.7711.ipa 的 URL 文件名里尝试提取 Bundle ID。"""
    raw = urllib.parse.unquote(url or "")
    fname = os.path.basename(urllib.parse.urlparse(raw).path)
    if not fname.lower().endswith(".ipa"):
        return ""
    stem = fname[:-4]
    m = re.search(r"([A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+){2,})$", stem)
    if m:
        return m.group(1)
    m2 = re.search(r"_([A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+){1,})(?:_|$)", stem)
    return m2.group(1) if m2 else ""


def clean_description(desc, strip_keywords_raw):
    text = "" if desc is None else str(desc)
    if not text or not strip_keywords_raw:
        return text
    for line in strip_keywords_raw.splitlines():
        kw = line.strip()
        if kw:
            text = text.replace(kw, "")
    return text


def matches_exclude(app, patterns):
    """支持精确 Bundle ID、精确应用名以及关键词子串匹配（如 微信 / wechat）。"""
    if not patterns:
        return False
    name_l = (app.get("name") or "").lower()
    bid_l = (app.get("bundleIdentifier") or "").lower()
    for p in patterns:
        pl = p.strip().lower()
        if not pl:
            continue
        if pl == bid_l or pl == name_l or pl in name_l:
            return True
    return False

