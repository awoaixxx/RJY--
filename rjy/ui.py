"""模块化管理后台 HTML / CSS / JS 视图层（零外部依赖、移动端友好）。"""

import json

from . import config
from .config import esc

BRAND_SVG = (
    '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>'
    '<polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/>'
    '</svg>'
)

FAVICON_LINK = (
    '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,'
    '%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 32 32%27%3E'
    '%3Crect width=%2732%27 height=%2732%27 rx=%278%27 fill=%27%230a66e8%27/%3E'
    '%3Cpath d=%27M22 19v-6l-6-3.5L10 13v6l6 3.5L22 19z%27 fill=%27none%27 stroke=%27white%27 stroke-width=%272%27 stroke-linejoin=%27round%27/%3E'
    '%3C/svg%3E">'
)

CSS = """
:root{
  --bg:#f4f6f9;
  --surface:#ffffff;
  --surface-muted:#f8fafc;
  --text:#0f172a;
  --text-2:#475569;
  --text-3:#64748b;
  --border:#e2e8f0;
  --border-strong:#cbd5e1;
  --primary:#0a66e8;
  --primary-hover:#0852bd;
  --primary-soft:#eef5ff;
  --ok:#15803d;
  --ok-soft:#ecfdf5;
  --warn:#b45309;
  --warn-soft:#fffbeb;
  --fail:#b91c1c;
  --fail-soft:#fef2f2;
  --radius:14px;
  --radius-sm:9px;
  --shadow:0 1px 2px rgba(15,23,42,.04),0 6px 20px rgba(15,23,42,.04);
  --font:-apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang SC","Hiragino Sans GB","Microsoft YaHei",system-ui,sans-serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,"Liberation Mono",monospace;
}
*,*::before,*::after{box-sizing:border-box}
html{-webkit-font-smoothing:antialiased;scrollbar-gutter:stable}
body{margin:0;background:var(--bg);color:var(--text);font-family:var(--font);font-size:14px;line-height:1.5;min-height:100vh}
a{color:var(--primary);text-decoration:none}
a:hover{text-decoration:underline}

.topbar{
  position:sticky;top:0;z-index:40;
  background:rgba(255,255,255,.88);
  backdrop-filter:saturate(180%) blur(14px);
  -webkit-backdrop-filter:saturate(180%) blur(14px);
  border-bottom:1px solid var(--border);
}
.topbar-inner{max-width:1160px;margin:0 auto;padding:0 20px;height:58px;display:flex;align-items:center;gap:18px}
.brand{display:flex;align-items:center;gap:9px;color:var(--text);font-weight:700;font-size:15px;letter-spacing:-.01em;white-space:nowrap}
.brand:hover{text-decoration:none}
.brand-badge{
  width:32px;height:32px;border-radius:9px;display:inline-flex;align-items:center;justify-content:center;
  background:linear-gradient(135deg,#0a66e8,#2563eb);color:#fff;box-shadow:0 2px 8px rgba(10,102,232,.25);
}
.nav{display:flex;align-items:center;gap:4px;flex:1;overflow-x:auto;scrollbar-width:none}
.nav::-webkit-scrollbar{display:none}
.nav a{color:var(--text-2);font-weight:500;font-size:14px;padding:6px 12px;border-radius:8px;white-space:nowrap;transition:background .15s,color .15s}
.nav a:hover{background:#f1f5f9;color:var(--text);text-decoration:none}
.nav a.active{background:var(--primary-soft);color:var(--primary);font-weight:600}
.logout-btn{color:var(--text-3);font-size:13px;padding:6px 10px;border-radius:8px;border:0;background:transparent;cursor:pointer;font-family:inherit;white-space:nowrap}
.logout-btn:hover{color:var(--fail);background:var(--fail-soft)}

.container{max-width:1160px;margin:0 auto;padding:24px 20px 64px}
.page-head{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;margin-bottom:18px;flex-wrap:wrap}
.page-title{margin:0;font-size:22px;font-weight:700;letter-spacing:-.02em}
.page-sub{margin:3px 0 0;color:var(--text-3);font-size:13px}

.alert{padding:11px 15px;border-radius:10px;margin-bottom:16px;font-size:13.5px;display:flex;align-items:center;justify-content:space-between;gap:12px;border:1px solid transparent}
.alert-ok{background:var(--ok-soft);color:var(--ok);border-color:#bbf7d0}
.alert-warn{background:var(--warn-soft);color:var(--warn);border-color:#fde68a}
.alert-err{background:var(--fail-soft);color:var(--fail);border-color:#fecaca}
.alert a{color:inherit;font-weight:600;text-decoration:underline}

.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow);padding:20px;margin-bottom:16px}
.card-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px;flex-wrap:wrap}
.card-title{margin:0;font-size:15px;font-weight:650;letter-spacing:-.01em}
.card-desc{margin:2px 0 0;color:var(--text-3);font-size:12.5px}

.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:16px}
.stat{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:16px 18px;box-shadow:var(--shadow)}
.stat-label{font-size:12.5px;color:var(--text-3);font-weight:500}
.stat-value{font-size:24px;font-weight:700;letter-spacing:-.02em;margin-top:4px;font-variant-numeric:tabular-nums}
.stat-note{font-size:12px;color:var(--text-3);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

.grid-2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 18px}
.field{display:flex;flex-direction:column;gap:5px}
.field.full{grid-column:1 / -1}
label{font-size:13px;font-weight:550;color:var(--text-2)}
.hint{font-size:12px;color:var(--text-3);line-height:1.45}

input[type=text],input[type=password],input[type=url],input[type=number],input:not([type]),textarea,select{
  width:100%;padding:9px 12px;font-size:14px;font-family:inherit;color:var(--text);
  background:#fff;border:1px solid var(--border-strong);border-radius:var(--radius-sm);
  transition:border-color .15s,box-shadow .15s;
}
textarea{resize:vertical;min-height:76px;font-family:var(--mono);font-size:13px;line-height:1.5}
input:focus,textarea:focus,select:focus{outline:none;border-color:var(--primary);box-shadow:0 0 0 3px rgba(10,102,232,.14)}
.pw-wrap{position:relative;display:flex;align-items:center}
.pw-wrap input{padding-right:58px}
.pw-toggle{position:absolute;right:6px;background:transparent;border:0;color:var(--text-3);font-size:12px;padding:4px 8px;cursor:pointer;border-radius:6px;font-family:inherit}
.pw-toggle:hover{background:#f1f5f9;color:var(--text)}

.check-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 16px}
.check-item{display:flex;align-items:flex-start;gap:9px;padding:10px 12px;border:1px solid var(--border);border-radius:10px;background:var(--surface-muted);cursor:pointer}
.check-item input{width:16px;height:16px;margin-top:2px;flex-shrink:0;accent-color:var(--primary)}
.check-item b{display:block;font-size:13px;color:var(--text)}
.check-item span{display:block;font-size:12px;color:var(--text-3);margin-top:1px}

.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}
.chip{
  border:1px solid var(--border-strong);background:#fff;color:var(--text-2);
  border-radius:999px;padding:4px 10px;font-size:12px;cursor:pointer;font-family:var(--mono);
  transition:border-color .15s,background .15s,color .15s;
}
.chip:hover{border-color:var(--primary);color:var(--primary);background:var(--primary-soft)}

.btn{
  display:inline-flex;align-items:center;justify-content:center;gap:6px;
  font-family:inherit;font-size:13.5px;font-weight:550;line-height:1;
  padding:9px 15px;border-radius:var(--radius-sm);border:1px solid transparent;
  cursor:pointer;white-space:nowrap;transition:background .15s,border-color .15s,opacity .15s;
  text-decoration:none;
}
.btn:hover{text-decoration:none}
.btn:disabled{opacity:.6;cursor:not-allowed}
.btn-primary{background:var(--primary);color:#fff}
.btn-primary:hover{background:var(--primary-hover)}
.btn-secondary{background:#fff;color:var(--text);border-color:var(--border-strong)}
.btn-secondary:hover{background:var(--surface-muted)}
.btn-danger{background:#fff;color:var(--fail);border-color:#fecaca}
.btn-danger:hover{background:var(--fail-soft)}
.btn-sm{padding:6px 11px;font-size:12.5px;border-radius:7px}
.btn-group{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end}

.url-box{display:flex;align-items:center;gap:8px;flex-wrap:wrap;background:var(--surface-muted);border:1px solid var(--border);border-radius:10px;padding:9px 12px}
.url-box code{flex:1;min-width:200px;background:transparent;padding:0;font-size:13px;word-break:break-all}
code{font-family:var(--mono);background:#f1f5f9;color:#0f172a;padding:2px 6px;border-radius:5px;font-size:12.5px}

.table-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:0 -20px;padding:0 20px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th{font-weight:600;color:var(--text-3);font-size:12px;text-align:left;padding:9px 10px;border-bottom:1px solid var(--border);white-space:nowrap}
td{padding:11px 10px;border-bottom:1px solid #f1f5f9;vertical-align:middle}
tr:last-child td{border-bottom:0}
tbody tr:hover{background:#fafbfd}
.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.empty{color:var(--text-3);text-align:center;padding:30px 12px;font-size:13.5px}

.app-cell{display:flex;align-items:center;gap:10px;min-width:190px}
.app-icon{width:38px;height:38px;border-radius:9px;object-fit:cover;flex-shrink:0;border:1px solid rgba(15,23,42,.08);background:#f1f5f9}
.app-icon-fallback{width:38px;height:38px;border-radius:9px;flex-shrink:0;display:inline-flex;align-items:center;justify-content:center;background:linear-gradient(135deg,#e2e8f0,#cbd5e1);color:#334155;font-weight:700;font-size:14px}
.app-name{font-weight:600;color:var(--text);line-height:1.25}
.app-meta{font-size:11.5px;color:var(--text-3);font-family:var(--mono);margin-top:2px;word-break:break-all}

.badge{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:550;white-space:nowrap}
.badge-ok{background:var(--ok-soft);color:var(--ok)}
.badge-fail{background:var(--fail-soft);color:var(--fail)}
.badge-run{background:var(--primary-soft);color:var(--primary)}
.badge-queued{background:var(--warn-soft);color:var(--warn)}
.badge-neutral{background:#f1f5f9;color:var(--text-2)}
.dot{width:6px;height:6px;border-radius:50%;background:currentColor}
.dot-pulse{animation:pulse 1.3s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}

.subtabs{display:inline-flex;background:#e9eef5;padding:3px;border-radius:10px;gap:2px}
.subtabs a{padding:6px 14px;border-radius:8px;font-size:13.5px;font-weight:550;color:var(--text-2)}
.subtabs a:hover{text-decoration:none;color:var(--text)}
.subtabs a.active{background:#fff;color:var(--text);box-shadow:0 1px 2px rgba(15,23,42,.08)}

.log-box{font-family:var(--mono);font-size:12.5px;line-height:1.65;background:#0f172a;color:#e2e8f0;border-radius:10px;padding:12px 14px;max-height:330px;overflow:auto}
.log-line{display:flex;gap:10px;padding:1px 0}
.log-ts{color:#64748b;flex-shrink:0;font-variant-numeric:tabular-nums}
.log-msg{white-space:pre-wrap;word-break:break-word;min-width:0}
.log-ok{color:#86efac}
.log-warn{color:#fde68a}
.log-err{color:#fca5a5}

.toolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.toolbar input,.toolbar select{flex:1;min-width:170px}
.toolbar select.compact{flex:0 0 auto;min-width:150px}
.filter-tabs{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.tab-btn{background:var(--surface-muted);color:var(--text-2);border:1px solid var(--border);border-radius:999px;padding:5px 12px;font-size:12.5px;font-weight:550;cursor:pointer;font-family:inherit}
.tab-btn.active{background:var(--primary);color:#fff;border-color:var(--primary)}

.test-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:4px}
.test-result{font-size:13px;color:var(--text-2)}
.test-result.ok{color:var(--ok)}
.test-result.err{color:var(--fail)}

.save-bar{
  position:sticky;bottom:14px;z-index:30;
  display:flex;align-items:center;justify-content:space-between;gap:12px;
  background:rgba(255,255,255,.94);backdrop-filter:blur(12px);
  border:1px solid var(--border);border-radius:12px;padding:12px 18px;
  box-shadow:0 8px 28px rgba(15,23,42,.10);
}
.hidden{display:none !important}

.modal-mask{
  position:fixed;inset:0;z-index:100;background:rgba(15,23,42,.45);
  display:flex;align-items:center;justify-content:center;padding:20px;
  backdrop-filter:blur(2px);
}
.modal{
  width:100%;max-width:680px;max-height:86vh;overflow:auto;
  background:#fff;border-radius:16px;padding:22px;box-shadow:0 20px 50px rgba(15,23,42,.22);
}
.modal-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}
.modal-title{margin:0;font-size:16px;font-weight:700}
.report-pre{background:var(--surface-muted);border:1px solid var(--border);border-radius:9px;padding:10px 12px;font-family:var(--mono);font-size:12px;line-height:1.6;max-height:240px;overflow:auto;white-space:pre-wrap;word-break:break-all;margin:6px 0 12px}

.login-shell{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px}
.login-card{width:100%;max-width:380px;background:#fff;border:1px solid var(--border);border-radius:16px;padding:30px 26px;box-shadow:var(--shadow)}
.login-brand{display:flex;align-items:center;gap:10px;margin-bottom:6px;font-size:18px;font-weight:700}

@media (max-width:860px){
  .stats{grid-template-columns:repeat(2,minmax(0,1fr))}
  .grid-2,.form-grid,.check-grid{grid-template-columns:1fr}
  .topbar-inner{padding:0 12px;gap:10px}
  .brand span.brand-text{display:none}
  .container{padding:16px 12px 56px}
  .card{padding:16px}
  .table-wrap{margin:0 -16px;padding:0 16px}
}
"""

JS_COMMON = """
function escHtml(s){
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function copyText(text, btn){
  const done = () => {
    const old = btn.textContent;
    btn.textContent = '已复制';
    setTimeout(() => { btn.textContent = old; }, 1600);
  };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
  } else fallbackCopy(text, done);
}
function fallbackCopy(text, done){
  const ta = document.createElement('textarea');
  ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select();
  try { document.execCommand('copy'); done(); } catch(e) {}
  document.body.removeChild(ta);
}
function togglePw(id, btn){
  const el = document.getElementById(id); if (!el) return;
  if (el.type === 'password') { el.type = 'text'; btn.textContent = '隐藏'; }
  else { el.type = 'password'; btn.textContent = '显示'; }
}
function openModal(id){ const m = document.getElementById(id); if (m) m.classList.remove('hidden'); }
function closeModal(id){ const m = document.getElementById(id); if (m) m.classList.add('hidden'); }
document.addEventListener('submit', function(e){
  const form = e.target;
  if (form.dataset.loading) {
    const btn = form.querySelector('button[type="submit"], button:not([type])');
    if (btn) { btn.disabled = true; btn.textContent = form.dataset.loading; }
  }
});
document.addEventListener('keydown', function(e){
  if (e.key === 'Escape') document.querySelectorAll('.modal-mask').forEach(m => m.classList.add('hidden'));
});
"""


def status_badge(status, stage=""):
    mapping = {
        "done": ("badge-ok", "已完成", False),
        "failed": ("badge-fail", "失败", False),
        "running": ("badge-run", "处理中", True),
        "queued": ("badge-queued", "排队中", False),
    }
    stage_labels = {
        "downloading": "下载中",
        "cleaning": "清理中",
        "uploading": "上传中",
        "verifying": "校验中",
        "saving": "写入源",
        "retry_wait": "待重试",
    }
    cls, label, pulse = mapping.get(status, ("badge-neutral", status or "未知", False))
    if status == "running" and stage in stage_labels:
        label = stage_labels[stage]
    elif status == "queued" and stage == "retry_wait":
        label = "等待重试"
    dot_cls = "dot dot-pulse" if pulse else "dot"
    return '<span class="badge {}"><span class="{}"></span>{}</span>'.format(cls, dot_cls, esc(label))


def mode_badge(mode):
    if mode == "passthrough":
        return '<span class="badge badge-neutral">原样搬运</span>'
    return '<span class="badge badge-run">深度移除</span>'


def app_icon_html(name, icon_url):
    initial = esc((name or "A")[:1].upper())
    fallback = '<span class="app-icon-fallback">{}</span>'.format(initial)
    if not icon_url or not icon_url.startswith(("http://", "https://")):
        return fallback
    return (
        '<img class="app-icon" src="{}" alt="" loading="lazy" '
        'onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'inline-flex\'">'
        '<span class="app-icon-fallback" style="display:none">{}</span>'
    ).format(esc(icon_url), initial)


def render_page(title, active_nav, body, flash=None):
    nav_items = [
        ("/", "dashboard", "仪表盘"),
        ("/sources", "sources", "上游源"),
        ("/apps", "apps", "应用库"),
        ("/extract", "extract", "提取页"),
        ("/tasks", "tasks", "任务"),
        ("/settings", "settings", "设置"),
    ]
    nav_html = "".join(
        '<a href="{}" class="{}">{}</a>'.format(href, "active" if key == active_nav else "", label)
        for href, key, label in nav_items
    )
    flash_html = ""
    if flash and flash[0]:
        kind = flash[1] if flash[1] in ("ok", "warn", "err") else "ok"
        flash_html = '<div class="alert alert-{}"><span>{}</span></div>'.format(kind, esc(flash[0]))

    return (
        '<!doctype html><html lang="zh-CN"><head>'
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '{favicon}<title>{title} · IPA 软件源管理器</title><style>{css}</style></head><body>'
        '<header class="topbar"><div class="topbar-inner">'
        '<a href="/" class="brand"><span class="brand-badge">{icon}</span><span class="brand-text">IPA 软件源管理器</span></a>'
        '<nav class="nav" aria-label="主导航">{nav}</nav>'
        '<form method="post" action="/logout" style="margin:0"><button class="logout-btn" type="submit">退出</button></form>'
        '</div></header>'
        '<main class="container">{flash}{body}</main>'
        '<script>{js}</script></body></html>'
    ).format(favicon=FAVICON_LINK, title=esc(title), css=CSS, icon=BRAND_SVG, nav=nav_html, flash=flash_html, body=body, js=JS_COMMON)


def render_login_page(error_msg=""):
    err_html = '<div class="alert alert-err"><span>{}</span></div>'.format(esc(error_msg)) if error_msg else ""
    return (
        '<!doctype html><html lang="zh-CN"><head>'
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '{favicon}<title>登录 · IPA 软件源管理器</title><style>{css}</style></head><body>'
        '<div class="login-shell"><div class="login-card">'
        '<div class="login-brand"><span class="brand-badge">{icon}</span><span>IPA 软件源管理器</span></div>'
        '<p class="page-sub" style="margin-bottom:20px">请输入管理员密码进入自动化同步后台</p>'
        '{err}<form method="post" action="/login">'
        '<div class="field"><label for="pw">管理密码</label>'
        '<div class="pw-wrap"><input id="pw" type="password" name="password" autofocus required autocomplete="current-password">'
        '<button type="button" class="pw-toggle" onclick="togglePw(\'pw\',this)">显示</button></div></div>'
        '<button type="submit" class="btn btn-primary" style="width:100%;margin-top:14px">登录后台</button>'
        '</form></div></div><script>{js}</script></body></html>'
    ).format(favicon=FAVICON_LINK, css=CSS, icon=BRAND_SVG, err=err_html, js=JS_COMMON)


def render_extract_page(notice="", authed=False):
    """融合自 CF Worker source-extract 的轻量快速软件源提取页。"""
    notice_block = ""
    if notice:
        notice_block = (
            '<div class="card" style="border:1px solid #fecaca;background:#fef2f2">'
            '<div style="font-weight:700;color:#b91c1c;margin-bottom:4px">公告</div>'
            '<div style="white-space:pre-wrap;font-size:13.5px;line-height:1.6;color:#7f1d1d">{}</div></div>'
        ).format(esc(notice))
    back_link = '<a href="/" class="btn btn-secondary btn-sm">返回后台</a>' if authed else ''
    type_json = json.dumps(config.TYPE_MAP, ensure_ascii=False)
    html_tpl = """<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
__FAVICON__<title>软件源提取 · IPA 软件源管理器</title><style>
__CSS__
.ext-item{display:flex;gap:12px;padding:12px 0;border-top:1px solid #f1f5f9;align-items:flex-start}
.ext-item:first-child{border-top:0}
.ext-item img{width:46px;height:46px;border-radius:10px;object-fit:cover;background:#f1f5f9;flex:none;border:1px solid rgba(15,23,42,.08)}
.ext-desc{font-size:12.5px;color:var(--text-2);margin:4px 0;white-space:pre-wrap;word-break:break-word;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.ext-meta{font-size:12px;color:var(--text-3)}
</style></head><body>
<header class="topbar"><div class="topbar-inner">
  <a href="/extract" class="brand"><span class="brand-badge">__BRAND__</span><span>软件源提取</span></a>
  <div style="flex:1"></div>
  __BACK_LINK__
</div></header>
<main class="container" style="max-width:920px">
  __NOTICE__
  <div class="card">
    <div class="toolbar">
      <button id="btn-go" class="btn btn-primary btn-sm" onclick="go(false)">刷新数据</button>
      <button id="btn-force" class="btn btn-secondary btn-sm" onclick="go(true)">强制回源</button>
      <button class="btn btn-secondary btn-sm" onclick="share()">复制本页链接</button>
      <button class="btn btn-secondary btn-sm" onclick="copySource()">复制软件源地址</button>
      <button class="btn btn-secondary btn-sm" onclick="copyLinks()">复制全部下载链接</button>
    </div>
    <div id="status" class="hint" style="margin-top:8px"></div>
  </div>
  <div class="card">
    <div class="toolbar" style="margin-bottom:10px">
      <select id="type" class="compact" onchange="render()"><option value="">全部分类</option></select>
      <select id="sort" class="compact" onchange="render()"><option value="desc">时间降序</option><option value="asc">时间升序</option></select>
      <input id="kw" placeholder="搜索名称 / Bundle ID / 简介关键词" oninput="debouncedRender()">
    </div>
    <div id="count" class="hint" style="margin-bottom:6px"></div>
    <div id="list"></div>
  </div>
</main>
<script>
const LS_KEY = "rjy_extract_cache_v1";
const TYPE = __TYPE_MAP__;
const IS_AUTHED = __IS_AUTHED__;
let all = [], cur = [], shown = 100, timer = null;
const $ = id => document.getElementById(id);
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function fmtSize(s){s=+s||0;if(!s)return"";if(s>=1073741824)return(s/1073741824).toFixed(2)+" GB";if(s>=1048576)return(s/1048576).toFixed(1)+" MB";if(s>=1024)return(s/1024).toFixed(0)+" KB";return s+" B"}
function prep(apps){
  return apps.map(a=>({...a,_ts:Date.parse(a.versionDate||"")||0,_q:((a.name||"")+" "+(a.bundleIdentifier||"")+" "+(a.versionDescription||"")).toLowerCase()}));
}
function fillTypes(){
  const prev = $("type").value;
  const types = [...new Set(all.map(a=>String(a.type??"1")))].sort();
  $("type").innerHTML = '<option value="">全部分类</option>' + types.map(t=>'<option value="'+esc(t)+'">'+esc(TYPE[t]||("分类"+t))+'</option>').join("");
  if (prev && types.includes(prev)) $("type").value = prev;
}
function hydrate(){
  try{
    const raw = localStorage.getItem(LS_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (!Array.isArray(saved.apps) || !saved.apps.length) return;
    all = prep(saved.apps);
    fillTypes(); render();
    const age = Math.max(0, Math.round((Date.now()-(saved.ts||0))/1000));
    $("status").textContent = "已秒开本地缓存 " + all.length + " 个（" + age + "s 前），正在检查更新…";
  }catch(e){}
}
async function go(force){
  const hasLocal = all.length > 0;
  if (!hasLocal || force) $("status").textContent = force ? "正在强制回源…" : "正在拉取…";
  $("btn-go").disabled = true; $("btn-force").disabled = true;
  const t0 = performance.now();
  try{
    const r = await fetch("/extract?api=1" + (force ? "&refresh=1" : ""), {cache: force ? "no-store" : "default"});
    const j = await r.json();
    if (!r.ok || j.code !== 1){ $("status").textContent = "失败：" + (j.msg || r.status); return; }
    const apps = (j.data && Array.isArray(j.data.apps)) ? j.data.apps : [];
    all = prep(apps); fillTypes(); render();
    const ms = Math.round(performance.now()-t0);
    const xc = r.headers.get("X-Cache") || "";
    const age = r.headers.get("X-Source-Age");
    const label = xc.includes("STALE") ? "缓存秒开(后台更新中)" : xc.includes("HIT") ? "缓存命中" : xc==="REFRESH" ? "已强制回源" : "最新拉取";
    $("status").textContent = "已拉取 " + all.length + " 个 · " + ms + "ms · " + label + (age ? " · 源龄 " + age + "s" : "");
    try{ localStorage.setItem(LS_KEY, JSON.stringify({ts: Date.now(), apps})); }catch(e){}
  }catch(e){
    $("status").textContent = hasLocal ? "更新失败（继续显示本地缓存）：" + e : "失败：" + e;
  }finally{
    $("btn-go").disabled = false; $("btn-force").disabled = false;
  }
}
function debouncedRender(){ clearTimeout(timer); timer = setTimeout(render, 120); }
function render(){
  const t = $("type").value, kw = $("kw").value.trim().toLowerCase(), asc = $("sort").value === "asc";
  let f = all.filter(a => (!t || String(a.type)===t) && (!kw || a._q.includes(kw)));
  f = asc ? f.slice().reverse() : f;
  $("count").textContent = "共 " + f.length + " 个（全部 " + all.length + " 个）";
  cur = f; shown = 100; renderList();
}
function renderList(){
  $("list").innerHTML = cur.slice(0, shown).map(a=>{
    const dl = a.downloadURL ? ('<a class="btn btn-primary btn-sm" href="'+esc(a.shortCode ? ("/s/"+a.shortCode) : a.downloadURL)+'" target="_blank" rel="noopener">下载</a>') : '<span class="badge badge-neutral">未解锁</span>';
    const syncBtn = (IS_AUTHED && a.downloadURL && a.source_id)
      ? '<form method="post" action="/run-one" style="margin:0"><input type="hidden" name="source_id" value="'+esc(a.source_id)+'"><input type="hidden" name="name" value="'+esc(a.name)+'"><input type="hidden" name="bundle_id" value="'+esc(a.bundleIdentifier||"")+'"><input type="hidden" name="version" value="'+esc(a.version)+'"><input type="hidden" name="mode" value="deep"><button class="btn btn-secondary btn-sm" type="submit">同步</button></form>'
      : '';
    return '<div class="ext-item">'
      + (a.iconURL ? '<img loading="lazy" decoding="async" src="'+esc(a.iconURL)+'" onerror="this.remove()">' : '')
      + '<div style="flex:1;min-width:0"><div style="font-weight:600;font-size:15px">'+esc(a.name)+' <span class="badge badge-neutral">v'+esc(a.version||"-")+'</span></div>'
      + (a.versionDescription ? '<div class="ext-desc">'+esc(a.versionDescription)+'</div>' : '')
      + '<div class="ext-meta">'+esc(a.versionDate||"")+' · '+esc(TYPE[String(a.type)]||"")+(fmtSize(a.size)?' · '+fmtSize(a.size):'')+'</div></div>'
      + '<div class="btn-group">'+syncBtn+dl+'</div></div>';
  }).join("") + (cur.length > shown ? '<button class="btn btn-secondary" style="width:100%;margin-top:8px" onclick="shown+=100;renderList()">再显示 100 个（已显示 '+shown+' / 共 '+cur.length+'）</button>' : '<div class="empty">'+(cur.length?'':'没有匹配的应用')+'</div>');
}
function copyStr(s, ok){
  if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(s).then(()=>$("status").textContent=ok).catch(()=>prompt("复制内容",s)); }
  else { prompt("复制内容", s); }
}
function share(){ copyStr(location.origin + "/extract", "提取页链接已复制"); }
function copySource(){ copyStr(location.origin + "/appstore", "软件源地址已复制"); }
function copyLinks(){ const s = all.map(a=>a.downloadURL).filter(Boolean).join("\\n"); copyStr(s, "已复制 " + s.split("\\n").filter(Boolean).length + " 条下载链接"); }
hydrate(); go(false);
</script></body></html>"""
    return (
        html_tpl
        .replace("__FAVICON__", FAVICON_LINK)
        .replace("__CSS__", CSS)
        .replace("__BRAND__", BRAND_SVG)
        .replace("__BACK_LINK__", back_link)
        .replace("__NOTICE__", notice_block)
        .replace("__TYPE_MAP__", type_json)
        .replace("__IS_AUTHED__", "true" if authed else "false")
    )


def page_dashboard(ctx):
    s = ctx["settings"]
    source_url = ctx["source_url"]
    link_mode_label = {"proxy_302": "动态 /dl/ 302 代理", "openlist_d": "OpenList /d/ 302", "raw_url": "网盘 raw_url"}.get(s.get("openlist_link_mode"), "302")
    storage_label = "OpenList 多网盘 · " + link_mode_label if s.get("storage") == "openlist" else "本机存储直链"
    unlock_note = "已开启 UDID 校验（订阅地址需追加 ?udid=你的UDID）" if s.get("unlock_enabled") == "1" else "公开订阅，所有客户端可直接添加"
    sched_on = s.get("schedule_enabled") == "1"
    if sched_on:
        sched_text = "每 {} 小时".format(s.get("schedule_interval_hours") or 6) if s.get("schedule_mode") == "interval" else "每日 " + (s.get("schedule_time") or "03:00")
    else:
        sched_text = "已关闭"

    warnings = ""
    if ctx["default_pw"]:
        warnings += '<div class="alert alert-warn"><span>当前仍在使用默认密码 <code>admin123</code>，建议立即修改。</span><a href="/settings#account">去修改</a></div>'
    if ctx["n_sources"] == 0:
        warnings += '<div class="alert alert-warn"><span>尚未添加任何上游软件源，请先添加来源以启用同步与自动搬运。</span><a href="/sources">去添加</a></div>'
    if s.get("storage") == "openlist" and not (s.get("openlist_token") or "").strip():
        warnings += '<div class="alert alert-warn"><span>当前存储为 OpenList，但尚未填写 OpenList Token。</span><a href="/settings#storage">去配置</a></div>'

    task_rows = "".join(
        '<tr><td><b>{}</b><div class="app-meta">v{}</div></td><td>{}</td><td style="font-size:12.5px;color:var(--text-2)">{}</td></tr>'.format(
            esc(t["name"]), esc(t["version"]), status_badge(t["status"], t.get("stage", "")), esc(t["msg"] or "—")
        )
        for t in ctx["recent_tasks"]
    ) or '<tr><td colspan="3" class="empty">暂无任务记录</td></tr>'

    log_html = ""
    for l in ctx["logs"]:
        lvl_cls = {"ok": "log-ok", "warn": "log-warn", "err": "log-err"}.get(l.get("level"), "")
        log_html += '<div class="log-line"><span class="log-ts">{}</span><span class="log-msg {}">{}</span></div>'.format(
            esc(l["ts"]), lvl_cls, esc(l["msg"])
        )
    if not log_html:
        log_html = '<span style="color:#64748b">暂无日志</span>'

    return """
    <div class="page-head">
      <div><h1 class="page-title">仪表盘</h1><p class="page-sub">多上游源抓取 → 深度去插件/原样搬运 → OpenList 302 直链 → 自动生成软件源</p></div>
      <div class="toolbar">
        <a href="/sources" class="btn btn-secondary">管理上游源</a>
        <form method="post" action="/sync-all" data-loading="检查更新中…" style="margin:0">
          <button type="submit" class="btn btn-primary">立即同步全部源</button>
        </form>
      </div>
    </div>
    {warnings}
    <div class="card">
      <div class="card-head">
        <div><h2 class="card-title">我的订阅软件源地址</h2><p class="card-desc">{unlock}</p></div>
        <span class="badge badge-neutral">{storage}</span>
      </div>
      <div class="url-box">
        <code>{src}</code>
        <button type="button" class="btn btn-secondary btn-sm" onclick="copyText({src_js}, this)">复制地址</button>
        <a href="/appstore.json" target="_blank" rel="noopener" class="btn btn-secondary btn-sm">查看 JSON</a>
      </div>
    </div>

    <div class="stats">
      <div class="stat"><div class="stat-label">已收录应用</div><div class="stat-value">{n_entries}</div><div class="stat-note"><a href="/apps?tab=library">管理名称 / 图标 / 简介</a></div></div>
      <div class="stat"><div class="stat-label">启用上游源</div><div class="stat-value">{n_sources}</div><div class="stat-note">自动同步源 {n_auto} 个</div></div>
      <div class="stat"><div class="stat-label">队列 / 处理中</div><div class="stat-value">{n_active}</div><div class="stat-note">持久化队列，重启不丢</div></div>
      <div class="stat"><div class="stat-label">定时自动化</div><div class="stat-value" style="font-size:18px;margin-top:9px">{sched}</div><div class="stat-note" style="color:{fail_color}">失败任务 {n_failed} 个</div></div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-head"><h2 class="card-title">最近任务</h2><a href="/tasks" style="font-size:13px">查看全部 →</a></div>
        <div class="table-wrap"><table><thead><tr><th>应用</th><th>状态</th><th>结果</th></tr></thead><tbody>{task_rows}</tbody></table></div>
      </div>
      <div class="card">
        <div class="card-head">
          <h2 class="card-title">运行日志</h2>
          <form method="post" action="/clear-logs" style="margin:0" onsubmit="return confirm('确定清空所有日志吗？')">
            <button type="submit" class="btn btn-secondary btn-sm">清空日志</button>
          </form>
        </div>
        <div class="log-box">{log_html}</div>
      </div>
    </div>
    """.format(
        warnings=warnings,
        unlock=esc(unlock_note),
        storage=esc(storage_label),
        src=esc(source_url),
        src_js=esc(json.dumps(source_url)),
        n_entries=ctx["n_entries"],
        n_sources=ctx["n_sources"],
        n_auto=ctx["n_auto"],
        n_active=ctx["n_active"],
        n_failed=ctx["n_failed"],
        fail_color="var(--fail)" if ctx["n_failed"] else "var(--text-3)",
        sched=esc(sched_text),
        task_rows=task_rows,
        log_html=log_html,
    )


def page_sources(sources):
    rows = ""
    for src in sources:
        scope_map = {"new_versions": "增量新版本", "latest_day": "最新一天", "manual": "仅手动"}
        st_badge = '<span class="badge badge-ok">启用</span>' if src["enabled"] else '<span class="badge badge-neutral">停用</span>'
        last_line = esc(src["last_msg"] or "尚未同步")
        if src["last_sync_at"]:
            last_line = '<span class="num" style="color:var(--text-3)">{}</span> · {}'.format(esc(src["last_sync_at"]), last_line)
        src_json = esc(json.dumps(src, ensure_ascii=False))
        since_note = (" · 自 {} 起".format(esc(src["sync_since"])) if src.get("sync_since") else "")
        rows += (
            '<tr>'
            '<td><b>{}</b><div class="app-meta">{}</div></td>'
            '<td>{}</td>'
            '<td>{}</td>'
            '<td>{}<div class="hint">上限 {} · {}{}</div></td>'
            '<td style="max-width:240px;font-size:12.5px">{}</td>'
            '<td style="text-align:right"><div class="btn-group">'
            '<form method="post" action="/sources/sync" data-loading="同步中…" style="margin:0"><input type="hidden" name="id" value="{}"><button class="btn btn-primary btn-sm" type="submit">同步</button></form>'
            '<button type="button" class="btn btn-secondary btn-sm" onclick=\'editSource({})\'>编辑</button>'
            '<form method="post" action="/sources/delete" onsubmit="return confirm(\'确定删除该上游源吗？已收录应用不会丢失。\')" style="margin:0"><input type="hidden" name="id" value="{}"><button class="btn btn-danger btn-sm" type="submit">删除</button></form>'
            '</div></td></tr>'
        ).format(
            esc(src["name"]), esc(src["url"]), st_badge, mode_badge(src["process_mode"]),
            esc(scope_map.get(src["sync_scope"], src["sync_scope"])), src["sync_limit"],
            "自动" if src["auto_sync"] else "手动", since_note, last_line,
            src["id"], src_json, src["id"],
        )

    return """
    <div class="page-head">
      <div><h1 class="page-title">上游软件源</h1><p class="page-sub">可配置多个来源，每个源可独立设置「深度移除 / 原样搬运」、目录、插件与排除规则</p></div>
      <div class="toolbar">
        <form method="post" action="/sync-all" data-loading="同步中…" style="margin:0"><button class="btn btn-secondary" type="submit">全部立即同步</button></form>
        <button type="button" class="btn btn-primary" onclick="newSource()">+ 新增上游源</button>
      </div>
    </div>

    <div class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>来源名称 / 地址</th><th>状态</th><th>处理模式</th><th>同步策略</th><th>最近同步</th><th></th></tr></thead>
          <tbody>__ROWS__</tbody>
        </table>
      </div>
    </div>

    <div id="source-modal" class="modal-mask hidden" onclick="if(event.target===this)closeModal('source-modal')">
      <div class="modal">
        <div class="modal-head">
          <h3 class="modal-title" id="source-modal-title">新增上游软件源</h3>
          <button type="button" class="btn btn-secondary btn-sm" onclick="closeModal('source-modal')">关闭</button>
        </div>
        <form id="source-form" method="post" action="/sources/save">
          <input type="hidden" id="src-id" name="id" value="">
          <div class="form-grid">
            <div class="field full">
              <label for="src-url">软件源地址（直接粘贴链接即可）</label>
              <input id="src-url" name="url" type="text" required placeholder="https://app.iosxin.top/appstore 或 名称 | 链接">
              <span class="hint">支持 <code>/appstore</code>、<code>/appstore.json</code> 或任意源链接；不带名称时自动使用域名，如需备注可填 <code>名称 | 链接</code></span>
            </div>
            <div class="field full"><label for="src-udid">上游解锁 UDID（可选）</label><input id="src-udid" name="udid" placeholder="上游源需要 ?udid= 解锁时填写"></div>
            <div class="field"><label for="src-enabled">启用状态</label><select id="src-enabled" name="enabled"><option value="1">启用</option><option value="0">停用</option></select></div>
            <div class="field"><label for="src-mode">默认处理模式</label><select id="src-mode" name="process_mode"><option value="deep">深度移除插件</option><option value="passthrough">不移除（原样搬运上传）</option></select></div>
            <div class="field"><label for="src-dir">OpenList 专属子目录（可选）</label><input id="src-dir" name="target_dir" placeholder="留空使用全局默认目录"></div>
            <div class="field"><label for="src-scope">同步范围</label><select id="src-scope" name="sync_scope"><option value="new_versions">增量同步所有未收录新版本</option><option value="latest_day">仅同步最新一天</option><option value="manual">仅手动触发</option></select></div>
            <div class="field"><label for="src-limit">单次同步上限</label><input id="src-limit" name="sync_limit" type="number" min="1" max="500" value="20"></div>
            <div class="field"><label for="src-auto">参与定时自动同步</label><select id="src-auto" name="auto_sync"><option value="1">是</option><option value="0">否</option></select></div>
            <div class="field full">
              <label for="src-since">仅同步指定日期之后更新的应用（可选，留空不限制）</label>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                <input id="src-since" name="sync_since" type="date" style="max-width:220px">
                <button type="button" class="btn btn-secondary btn-sm" onclick="setSinceToday()">设为今天</button>
                <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('src-since').value=''">清空（不限制）</button>
              </div>
              <span class="hint">按上游 <code>versionDate</code> 筛选，跳过该日期之前更新的历史应用（无日期的也会跳过）。</span>
            </div>
            <div class="field full"><label for="src-plugins">该源额外插件移除规则（可选，一行一个）</label><textarea id="src-plugins" name="plugins_extra" rows="3" placeholder="会与全局插件名单合并"></textarea></div>
            <div class="field full"><label for="src-excl">该源排除应用（可选，一行一个名称或 Bundle ID）</label><textarea id="src-excl" name="exclude_apps" rows="2"></textarea></div>
          </div>
          <div class="test-row" style="margin-top:14px;justify-content:space-between">
            <div class="test-row" style="margin:0">
              <button type="button" class="btn btn-secondary btn-sm" onclick="testUpstream()">测试解锁与拉取</button>
              <span id="src-test-res" class="test-result"></span>
            </div>
            <button type="submit" class="btn btn-primary">保存上游源</button>
          </div>
        </form>
      </div>
    </div>

    <script>
    function setSinceToday(){
      const d = new Date();
      const pad = n => String(n).padStart(2, '0');
      document.getElementById('src-since').value = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
    }
    function newSource(){
      document.getElementById('source-modal-title').textContent = '新增上游软件源';
      document.getElementById('src-id').value = '';
      document.getElementById('src-url').value = '';
      document.getElementById('src-udid').value = '';
      document.getElementById('src-enabled').value = '1';
      document.getElementById('src-mode').value = 'deep';
      document.getElementById('src-dir').value = '';
      document.getElementById('src-scope').value = 'new_versions';
      document.getElementById('src-limit').value = '20';
      document.getElementById('src-since').value = '';
      document.getElementById('src-auto').value = '1';
      document.getElementById('src-plugins').value = '';
      document.getElementById('src-excl').value = '';
      document.getElementById('src-test-res').textContent = '';
      openModal('source-modal');
    }
    function editSource(s){
      document.getElementById('source-modal-title').textContent = '编辑上游软件源';
      document.getElementById('src-id').value = s.id;
      let host = '';
      try { host = new URL(s.url).host; } catch(e) {}
      const val = (s.name && s.name !== host && s.name !== '未命名上游源') ? (s.name + ' | ' + (s.url || '')) : (s.url || '');
      document.getElementById('src-url').value = val;
      document.getElementById('src-udid').value = s.udid || '';
      document.getElementById('src-enabled').value = String(s.enabled ? 1 : 0);
      document.getElementById('src-mode').value = s.process_mode || 'deep';
      document.getElementById('src-dir').value = s.target_dir || '';
      document.getElementById('src-scope').value = s.sync_scope || 'new_versions';
      document.getElementById('src-limit').value = s.sync_limit || 20;
      document.getElementById('src-since').value = (s.sync_since || '').slice(0, 10);
      document.getElementById('src-auto').value = String(s.auto_sync ? 1 : 0);
      document.getElementById('src-plugins').value = s.plugins_extra || '';
      document.getElementById('src-excl').value = s.exclude_apps || '';
      document.getElementById('src-test-res').textContent = '';
      openModal('source-modal');
    }
    async function testUpstream(){
      const el = document.getElementById('src-test-res');
      const btn = document.querySelector('#source-form button[onclick="testUpstream()"]');
      el.className = 'test-result'; el.textContent = '测试中（最多等待 25 秒）…';
      if (btn) btn.disabled = true;
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 25000);
      const body = new URLSearchParams({url: document.getElementById('src-url').value, udid: document.getElementById('src-udid').value});
      try {
        const r = await fetch('/api/test-source', {method:'POST', body, signal: ctrl.signal});
        const txt = await r.text();
        let d;
        try { d = JSON.parse(txt); } catch(e) { throw new Error('HTTP ' + r.status + ' ' + txt.slice(0, 80)); }
        el.textContent = d.msg; el.className = 'test-result ' + (d.ok ? 'ok' : 'err');
      } catch(e) {
        el.textContent = (e && e.name === 'AbortError') ? '请求超时（25s），请检查服务器网络或查看运行日志' : ('请求失败：' + e);
        el.className = 'test-result err';
      } finally {
        clearTimeout(timer);
        if (btn) btn.disabled = false;
      }
    }
    </script>
    """.replace("__ROWS__", rows or '<tr><td colspan="6" class="empty">还没有配置上游软件源，点击右上角「+ 新增上游源」开始。</td></tr>')


def page_apps_upstream(ctx):
    sources = ctx["sources"]
    sel_id = ctx["selected_source_id"]
    sel_type = ctx.get("selected_type") or ""
    types_present = ctx.get("types_present") or []
    unlocked_only = bool(ctx.get("unlocked_only"))
    sort_dir = ctx.get("sort_dir") or "desc"
    kw = ctx["kw"]
    apps = ctx["apps"]
    err = ctx["error"]
    synced = ctx["synced"]
    active = ctx["active"]

    options = '<option value="0">全部启用上游源</option>' + "".join(
        '<option value="{}" {}>{}</option>'.format(s["id"], "selected" if str(s["id"]) == str(sel_id) else "", esc(s["name"]))
        for s in sources
    )
    type_options = '<option value="">全部分类</option>' + "".join(
        '<option value="{}" {}>{}</option>'.format(
            esc(t), "selected" if t == sel_type else "", esc(config.TYPE_MAP.get(t, "分类" + t))
        )
        for t in types_present
    )

    rows = ""
    for a in apps:
        name = a["name"]
        ver = a["version"]
        bid = a["bundleIdentifier"]
        sid = a.get("_source_id") or 0
        app_type = str(a.get("type") or "1")
        type_label = config.TYPE_MAP.get(app_type, "")
        unlocked = bool(a.get("_unlocked", True))
        key = (bid or name, ver)
        if key in active:
            st_html = status_badge(active[key])
        elif key in synced:
            st_html = '<span class="badge badge-ok">已收录</span>'
        elif not unlocked:
            st_html = '<span class="badge badge-queued">未解锁</span>'
        else:
            st_html = '<span class="badge badge-neutral">未收录</span>'

        app_payload = esc(json.dumps({"url": a.get("downloadURL", ""), "name": name, "version": ver}, ensure_ascii=False))
        action_html = ""
        if unlocked:
            action_html = (
                '<button type="button" class="btn btn-secondary btn-sm" onclick=\'scanApp({})\'>扫描插件</button>'
                '<form method="post" action="/run-one" data-loading="提交中…" style="margin:0">'
                '<input type="hidden" name="source_id" value="{}"><input type="hidden" name="name" value="{}">'
                '<input type="hidden" name="bundle_id" value="{}"><input type="hidden" name="version" value="{}">'
                '<input type="hidden" name="mode" value="deep"><button class="btn btn-primary btn-sm" type="submit">深度移除</button></form>'
                '<form method="post" action="/run-one" data-loading="提交中…" style="margin:0">'
                '<input type="hidden" name="source_id" value="{}"><input type="hidden" name="name" value="{}">'
                '<input type="hidden" name="bundle_id" value="{}"><input type="hidden" name="version" value="{}">'
                '<input type="hidden" name="mode" value="passthrough"><button class="btn btn-secondary btn-sm" type="submit">原样搬运</button></form>'
            ).format(
                app_payload,
                sid, esc(name), esc(bid), esc(ver),
                sid, esc(name), esc(bid), esc(ver),
            )
        else:
            action_html = '<span class="hint">需配置 UDID 解锁</span>'
        rows += (
            '<tr>'
            '<td><div class="app-cell">{}<div><div class="app-name">{} {}</div><div class="app-meta">{} · {}</div></div></div></td>'
            '<td class="num"><span class="badge badge-neutral">{}</span></td>'
            '<td class="num">{}</td>'
            '<td class="num" style="color:var(--text-3)">{}</td>'
            '<td>{}</td>'
            '<td style="text-align:right"><div class="btn-group">{}</div></td></tr>'
        ).format(
            app_icon_html(name, a.get("iconURL", "")),
            esc(name),
            '<span class="badge badge-neutral" style="font-size:11px;padding:1px 6px">{}</span>'.format(esc(type_label)) if type_label else "",
            esc(bid or "下载时从 Info.plist 提取"), esc(a.get("_source_name") or ""),
            esc(ver), esc(config.format_size(a.get("size"))), esc((a.get("versionDate") or "")[:10] or "—"),
            st_html, action_html,
        )

    err_html = '<div class="alert alert-err"><span>{}</span><a href="/sources">管理上游源</a></div>'.format(esc(err)) if err else ""
    warming_names = ctx.get("warming_names") or []
    warming_html = ""
    if warming_names:
        warming_html = (
            '<div class="alert alert-warn"><span>正在后台首次拉取上游源（{}），已启用 gzip 压缩与磁盘缓存；页面每 3 秒自动刷新…</span>'
            '<a href="/apps">立即刷新</a></div>'
            '<script>setTimeout(()=>location.reload(),3000);</script>'
        ).format(esc("、".join(warming_names)))
    return """
    <div class="page-head">
      <div><h1 class="page-title">应用库</h1><p class="page-sub">{subtitle}</p></div>
      <div class="subtabs">
        <a href="/apps" class="active">上游浏览</a>
        <a href="/apps?tab=library">已收录 ({n_lib})</a>
      </div>
    </div>
    {warming}
    {err}
    <div class="card">
      <form method="get" action="/apps" class="toolbar">
        <select name="source_id" class="compact" onchange="this.form.submit()">{options}</select>
        <select name="type" class="compact" onchange="this.form.submit()">{type_options}</select>
        <select name="sort" class="compact" onchange="this.form.submit()"><option value="desc" {sort_desc}>时间降序</option><option value="asc" {sort_asc}>时间升序</option></select>
        <input name="q" value="{kw}" placeholder="搜索应用名 / Bundle ID / 简介">
        <label style="display:inline-flex;align-items:center;gap:5px;white-space:nowrap;font-weight:500"><input type="checkbox" name="unlocked" value="1" {chk_unlocked} onchange="this.form.submit()" style="width:auto">仅已解锁</label>
        <button class="btn btn-primary" type="submit">筛选</button>
        <a href="/apps?source_id={sel_id}&refresh=1{q_suffix}" class="btn btn-secondary">刷新缓存</a>
      </form>
    </div>
    <div class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>应用</th><th>版本</th><th>大小</th><th>更新日期</th><th>状态</th><th></th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </div>

    <div id="scan-modal" class="modal-mask hidden" onclick="if(event.target===this)closeModal('scan-modal')">
      <div class="modal">
        <div class="modal-head">
          <h3 class="modal-title" id="scan-title">插件扫描</h3>
          <button type="button" class="btn btn-secondary btn-sm" onclick="closeModal('scan-modal')">关闭</button>
        </div>
        <div id="scan-body" class="hint">正在下载并分析 IPA 内部 dylib / framework / Mach-O 加载命令，请稍候…</div>
      </div>
    </div>

    <script>
    async function scanApp(info){{
      document.getElementById('scan-title').textContent = '插件体检：' + info.name + ' v' + info.version;
      const body = document.getElementById('scan-body');
      body.innerHTML = '<div style="padding:18px 0">正在下载并扫描 <b>'+escHtml(info.name)+'</b>，大包可能需要几十秒…</div>';
      openModal('scan-modal');
      try {{
        const r = await fetch('/api/scan-plugin', {{method:'POST', body: new URLSearchParams({{url: info.url}})}});
        const d = await r.json();
        if (!d.ok) {{ body.innerHTML = '<div class="alert alert-err"><span>扫描失败：'+escHtml(d.msg)+'</span></div>'; return; }}
        const rep = d.report;
        let html = '<p class="hint">主程序：<code>'+escHtml(rep.main_exec || '未识别')+'</code> · 原签名：'+(rep.has_codesign ? '有' : '无')+'</p>';
        html += '<h4>包内 dylib 文件 ('+rep.dylibs.length+')</h4>';
        if (rep.dylibs.length) {{
          html += '<div>'+rep.dylibs.map(x => {{
            const tag = x.suspicious ? '<span class="badge badge-fail">可疑注入</span>' : '<span class="badge badge-neutral">动态库</span>';
            return '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid #f1f5f9">'
              +'<div><code>'+escHtml(x.name)+'</code> '+tag+'<div class="app-meta">'+escHtml(x.path)+'</div></div>'
              +'<button type="button" class="btn btn-secondary btn-sm" onclick="addPluginRule('+escHtml(JSON.stringify(x.name))+', this)">加入移除名单</button></div>';
          }}).join('')+'</div>';
        }} else html += '<p class="hint">未发现独立 .dylib 文件</p>';

        html += '<h4 style="margin-top:16px">非系统 Framework ('+rep.frameworks.length+')</h4><div class="chips">';
        html += rep.frameworks.map(f => '<button type="button" class="chip" onclick="addPluginRule('+escHtml(JSON.stringify(f.name))+', this)">'+(f.suspicious ? '⚠ ' : '+ ')+escHtml(f.name)+'</button>').join('') || '<span class="hint">无</span>';
        html += '</div>';

        html += '<h4 style="margin-top:16px">主程序非系统 Load Commands ('+rep.main_loads.length+')</h4>';
        if (rep.main_loads.length) {{
          html += '<div class="report-pre">'+rep.main_loads.map(l => (l.suspicious ? '[可疑] ' : '') + l.path).join('\\n')+'</div>';
        }} else html += '<p class="hint">无非系统依赖</p>';
        if (rep.main_rpaths && rep.main_rpaths.length) {{
          html += '<h4>LC_RPATH</h4><div class="report-pre">'+rep.main_rpaths.map(escHtml).join('\\n')+'</div>';
        }}
        body.innerHTML = html;
      }} catch(e) {{
        body.innerHTML = '<div class="alert alert-err"><span>请求异常：'+escHtml(e)+'</span></div>';
      }}
    }}
    async function addPluginRule(name, btn){{
      try {{
        const r = await fetch('/api/add-plugin', {{method:'POST', body: new URLSearchParams({{plugin: name}})}});
        const d = await r.json();
        btn.textContent = d.added ? '已加入' : '已在名单';
        btn.disabled = true;
      }} catch(e) {{ alert('操作失败: ' + e); }}
    }}
    </script>
    """.format(
        subtitle=esc(ctx["subtitle"]), n_lib=ctx["n_lib"], warming=warming_html, err=err_html,
        options=options, type_options=type_options,
        sort_desc="selected" if sort_dir != "asc" else "",
        sort_asc="selected" if sort_dir == "asc" else "",
        chk_unlocked="checked" if unlocked_only else "",
        kw=esc(kw), sel_id=esc(sel_id),
        q_suffix=("&q=" + esc(kw)) if kw else "",
        rows=rows or '<tr><td colspan="6" class="empty">没有匹配的应用（或尚未配置启用上游源）。</td></tr>',
    )


def page_apps_library(entries, source_url_map, link_mode):
    rows = ""
    for e in entries:
        meta = {}
        try:
            meta = json.loads(e["data"] or "{}")
        except Exception:
            pass
        disp_name = e.get("custom_name") or e["name"]
        disp_icon = e.get("custom_icon") or meta.get("iconURL") or ""
        disp_desc = e.get("custom_desc") or meta.get("localizedDescription") or ""
        hidden_badge = '<span class="badge badge-queued">已隐藏</span>' if e.get("hidden") else '<span class="badge badge-ok">已发布</span>'
        if e.get("storage") == "local":
            dl_link = "/files/" + e["file"]
            st_label = "本机"
        elif link_mode == "proxy_302" and e.get("dl_token"):
            dl_link = "/dl/" + e["dl_token"]
            st_label = "302 代理"
        else:
            dl_link = meta.get("downloadURL") or "#"
            st_label = "OpenList 直链"

        edit_payload = esc(json.dumps({
            "id": e["id"], "name": e["name"],
            "custom_name": e.get("custom_name") or "",
            "custom_icon": e.get("custom_icon") or "",
            "custom_desc": e.get("custom_desc") or "",
            "hidden": 1 if e.get("hidden") else 0,
            "orig_icon": meta.get("iconURL") or "",
            "orig_desc": meta.get("localizedDescription") or "",
        }, ensure_ascii=False))
        rows += (
            '<tr>'
            '<td><div class="app-cell">{}<div><div class="app-name">{}</div><div class="app-meta">{}</div></div></div></td>'
            '<td class="num"><span class="badge badge-neutral">{}</span></td>'
            '<td>{}</td>'
            '<td class="num">{}<div class="hint">{}</div></td>'
            '<td>{}</td>'
            '<td style="text-align:right"><div class="btn-group">'
            '<a class="btn btn-secondary btn-sm" href="{}" target="_blank" rel="noopener">测试直链</a>'
            '<button type="button" class="btn btn-secondary btn-sm" onclick=\'editEntry({})\'>编辑信息</button>'
            '<form method="post" action="/entries/delete" onsubmit="return confirm(\'确定移除此应用吗？勾选远端删除会同时清理网盘文件。\')" style="margin:0">'
            '<input type="hidden" name="id" value="{}"><input type="hidden" name="delete_remote" value="1">'
            '<button class="btn btn-danger btn-sm" type="submit">移除</button></form>'
            '</div></td></tr>'
        ).format(
            app_icon_html(disp_name, disp_icon), esc(disp_name), esc(e.get("bundle_id") or "—"),
            esc(e["version"]), mode_badge(e.get("process_mode") or "deep"),
            esc(config.format_size(e["size"])), esc(st_label), hidden_badge,
            esc(dl_link), edit_payload, e["id"],
        )

    return """
    <div class="page-head">
      <div><h1 class="page-title">应用库</h1><p class="page-sub">已收录 {} 个应用；支持自定义显示名称、图标、简介与上下架</p></div>
      <div class="subtabs">
        <a href="/apps">上游浏览</a>
        <a href="/apps?tab=library" class="active">已收录 ({})</a>
      </div>
    </div>
    <div class="card">
      <div class="table-wrap">
        <table>
          <thead><tr><th>应用</th><th>版本</th><th>处理方式</th><th>大小 / 通道</th><th>状态</th><th></th></tr></thead>
          <tbody>{}</tbody>
        </table>
      </div>
    </div>

    <div id="entry-modal" class="modal-mask hidden" onclick="if(event.target===this)closeModal('entry-modal')">
      <div class="modal">
        <div class="modal-head">
          <h3 class="modal-title" id="entry-modal-title">编辑应用元数据</h3>
          <button type="button" class="btn btn-secondary btn-sm" onclick="closeModal('entry-modal')">关闭</button>
        </div>
        <form method="post" action="/entries/update">
          <input type="hidden" id="en-id" name="id" value="">
          <div class="form-grid">
            <div class="field full"><label for="en-name">自定义名称（留空沿用上游）</label><input id="en-name" name="custom_name"></div>
            <div class="field full"><label for="en-icon">自定义图标 URL（留空沿用上游）</label><input id="en-icon" name="custom_icon" type="url" placeholder="https://..."></div>
            <div class="field full"><label for="en-desc">自定义简介（留空沿用上游）</label><textarea id="en-desc" name="custom_desc" rows="4"></textarea></div>
            <div class="field"><label for="en-hidden">在 appstore.json 中显示</label><select id="en-hidden" name="hidden"><option value="0">显示（已发布）</option><option value="1">隐藏（暂不下发）</option></select></div>
          </div>
          <div class="test-row" style="margin-top:16px;justify-content:flex-end">
            <button type="submit" class="btn btn-primary">保存元数据</button>
          </div>
        </form>
      </div>
    </div>

    <script>
    function editEntry(e){{
      document.getElementById('entry-modal-title').textContent = '编辑：' + e.name;
      document.getElementById('en-id').value = e.id;
      document.getElementById('en-name').value = e.custom_name || '';
      document.getElementById('en-name').placeholder = e.name || '';
      document.getElementById('en-icon').value = e.custom_icon || '';
      document.getElementById('en-icon').placeholder = e.orig_icon || 'https://...';
      document.getElementById('en-desc').value = e.custom_desc || '';
      document.getElementById('en-desc').placeholder = e.orig_desc || '';
      document.getElementById('en-hidden').value = String(e.hidden ? 1 : 0);
      openModal('entry-modal');
    }}
    </script>
    """.format(len(entries), len(entries), rows or '<tr><td colspan="6" class="empty">还没有收录任何应用。</td></tr>')


def page_tasks(tasks):
    counts = {"queued": 0, "running": 0, "done": 0, "failed": 0}
    reports_map = {}
    rows = ""
    for t in tasks:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
        btns = []
        if t.get("report_json"):
            try:
                reports_map[str(t["id"])] = {
                    "name": t["name"],
                    "version": t["version"],
                    "report": json.loads(t["report_json"]),
                }
                btns.append('<button type="button" class="btn btn-secondary btn-sm" onclick="showReportById({})">报告</button>'.format(t["id"]))
            except Exception:
                pass
        if t["status"] == "failed" and t.get("app_json"):
            btns.append('<form method="post" action="/retry-task" style="margin:0"><input type="hidden" name="id" value="{}"><button class="btn btn-primary btn-sm" type="submit">重试</button></form>'.format(t["id"]))
        if t["status"] == "queued":
            btns.append('<form method="post" action="/cancel-task" style="margin:0"><input type="hidden" name="id" value="{}"><button class="btn btn-danger btn-sm" type="submit">取消</button></form>'.format(t["id"]))
        rows += (
            '<tr data-status="{}">'
            '<td class="num" style="color:var(--text-3)">#{}</td>'
            '<td><b>{}</b><div class="app-meta">v{}</div></td>'
            '<td>{}</td>'
            '<td>{}</td>'
            '<td style="color:var(--text-2);font-size:12.5px;max-width:320px;word-break:break-word">{}</td>'
            '<td class="num" style="color:var(--text-3);font-size:12.5px">{}</td>'
            '<td style="text-align:right"><div class="btn-group">{}</div></td>'
            '</tr>'
        ).format(
            esc(t["status"]), t["id"], esc(t["name"]), esc(t["version"]),
            mode_badge(t.get("process_mode") or "deep"), status_badge(t["status"], t.get("stage", "")),
            esc(t["msg"] or "—"), esc(t.get("finished") or t.get("created") or "—"), "".join(btns),
        )

    reports_json = json.dumps(reports_map, ensure_ascii=False).replace("</", "<\\/")
    has_active = (counts["queued"] + counts["running"]) > 0
    return """
    <div class="page-head">
      <div><h1 class="page-title">任务流水线</h1><p class="page-sub" id="tasks-sub">{sub}</p></div>
      <div class="toolbar">
        <a href="/tasks" class="btn btn-secondary">刷新</a>
        <form method="post" action="/clear-tasks" style="margin:0" onsubmit="return confirm('确定清理已完成和已失败的历史任务吗？')">
          <button class="btn btn-danger" type="submit">清理已结束</button>
        </form>
      </div>
    </div>
    <div class="card">
      <div class="card-head">
        <div class="filter-tabs" role="tablist">
          <button type="button" class="tab-btn active" onclick="filterTasks('all', this)">全部 (<span id="cnt-all">{total}</span>)</button>
          <button type="button" class="tab-btn" onclick="filterTasks('running', this)">处理中 (<span id="cnt-running">{n_run}</span>)</button>
          <button type="button" class="tab-btn" onclick="filterTasks('queued', this)">排队中 (<span id="cnt-queued">{n_q}</span>)</button>
          <button type="button" class="tab-btn" onclick="filterTasks('done', this)">已完成 (<span id="cnt-done">{n_done}</span>)</button>
          <button type="button" class="tab-btn" onclick="filterTasks('failed', this)">失败 (<span id="cnt-failed">{n_fail}</span>)</button>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>#</th><th>应用</th><th>模式</th><th>状态</th><th>说明</th><th>时间</th><th></th></tr></thead>
          <tbody id="tasks-tbody">{rows}</tbody>
        </table>
      </div>
    </div>

    <div id="report-modal" class="modal-mask hidden" onclick="if(event.target===this)closeModal('report-modal')">
      <div class="modal">
        <div class="modal-head">
          <h3 class="modal-title" id="report-title">处理报告</h3>
          <button type="button" class="btn btn-secondary btn-sm" onclick="closeModal('report-modal')">关闭</button>
        </div>
        <div id="report-body"></div>
      </div>
    </div>

    <script>
    window.__reports = {reports_json};
    let currentFilter = 'all';
    function filterTasks(status, btn){{
      currentFilter = status;
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      document.querySelectorAll('#tasks-tbody tr[data-status]').forEach(tr => {{
        tr.style.display = (status === 'all' || tr.dataset.status === status) ? '' : 'none';
      }});
    }}
    function showReportById(id){{
      const item = window.__reports[String(id)];
      if (!item) return;
      const r = item.report || {{}};
      document.getElementById('report-title').textContent = '清理报告：' + item.name + ' v' + item.version;
      let h = '<p class="hint">模式：'+(r.mode==='passthrough'?'原样搬运':'深度移除')
        +' · 体积变化：'+((r.orig_size||0)/1048576).toFixed(2)+' MB → '+((r.new_size||0)/1048576).toFixed(2)+' MB'
        +' · 去旧签名：'+(r.removed_codesign?'是':'否')+'</p>';
      if (r.removed_files && r.removed_files.length) h += '<h4>已删除文件 ('+r.removed_files.length+')</h4><div class="report-pre">'+r.removed_files.map(escHtml).join('\\n')+'</div>';
      if (r.removed_plists && r.removed_plists.length) h += '<h4>已删除关联 plist ('+r.removed_plists.length+')</h4><div class="report-pre">'+r.removed_plists.map(escHtml).join('\\n')+'</div>';
      if (r.removed_empty_dirs && r.removed_empty_dirs.length) h += '<h4>已清理空注入目录</h4><div class="report-pre">'+r.removed_empty_dirs.map(escHtml).join('\\n')+'</div>';
      if (r.macho_patches && r.macho_patches.length) {{
        h += '<h4>Mach-O 深度清理详情 ('+r.macho_patches.length+' 个二进制)</h4><div class="report-pre">'
          + r.macho_patches.map(p => escHtml(p.file) + '\\n' + (p.cmds||[]).map(c => '  - LOAD: '+escHtml(c)).join('\\n') + (p.rpaths||[]).map(c => '\\n  - RPATH: '+escHtml(c)).join('')).join('\\n\\n')
          + '</div>';
      }}
      if (!(r.removed_files && r.removed_files.length) && !(r.macho_patches && r.macho_patches.length)) h += '<p class="hint">未检测到需要移除的插件文件或加载命令。</p>';
      document.getElementById('report-body').innerHTML = h;
      openModal('report-modal');
    }}
    function badgeHtml(st, stage){{
      const m = {{done:['badge-ok','已完成',false],failed:['badge-fail','失败',false],running:['badge-run','处理中',true],queued:['badge-queued','排队中',false]}};
      const sm = {{downloading:'下载中',cleaning:'清理中',uploading:'上传中',verifying:'校验中',saving:'写入源',retry_wait:'等待重试'}};
      const [cls, baseLabel, pulse] = m[st] || ['badge-neutral', st, false];
      const label = (st==='running' && sm[stage]) ? sm[stage] : (st==='queued' && stage==='retry_wait' ? '等待重试' : baseLabel);
      return '<span class="badge '+cls+'"><span class="dot'+(pulse?' dot-pulse':'')+'"></span>'+escHtml(label)+'</span>';
    }}
    let polling = {polling};
    async function pollTasks(){{
      try {{
        const r = await fetch('/api/status', {{cache:'no-store'}});
        if (!r.ok) return;
        const d = await r.json();
        const active = (d.queued || 0) + (d.running || 0);
        const setText = (id, v) => {{ const e = document.getElementById(id); if (e) e.textContent = v; }};
        setText('cnt-all', (d.tasks || []).length);
        setText('cnt-running', d.running || 0);
        setText('cnt-queued', d.queued || 0);
        setText('cnt-done', d.done || 0);
        setText('cnt-failed', d.failed || 0);
        const sub = document.getElementById('tasks-sub');
        if (sub) sub.textContent = active > 0 ? ('有 '+active+' 个任务处理/排队中，每 3 秒自动刷新') : '当前没有进行中的任务（最多显示最近 100 条）';
        const tb = document.getElementById('tasks-tbody');
        if (tb) {{
          tb.innerHTML = (d.tasks || []).map(t => {{
            const show = (currentFilter === 'all' || t.status === currentFilter) ? '' : ' style="display:none"';
            const modeB = t.process_mode === 'passthrough' ? '<span class="badge badge-neutral">原样搬运</span>' : '<span class="badge badge-run">深度移除</span>';
            let btns = '';
            if (t.report) {{
              window.__reports[String(t.id)] = {{name: t.name, version: t.version, report: t.report}};
              btns += '<button type="button" class="btn btn-secondary btn-sm" onclick="showReportById('+t.id+')">报告</button>';
            }}
            if (t.status === 'failed' && t.can_retry) btns += '<form method="post" action="/retry-task" style="margin:0"><input type="hidden" name="id" value="'+t.id+'"><button class="btn btn-primary btn-sm" type="submit">重试</button></form>';
            if (t.status === 'queued') btns += '<form method="post" action="/cancel-task" style="margin:0"><input type="hidden" name="id" value="'+t.id+'"><button class="btn btn-danger btn-sm" type="submit">取消</button></form>';
            return '<tr data-status="'+escHtml(t.status)+'"'+show+'>'
              +'<td class="num" style="color:var(--text-3)">#'+t.id+'</td>'
              +'<td><b>'+escHtml(t.name)+'</b><div class="app-meta">v'+escHtml(t.version)+'</div></td>'
              +'<td>'+modeB+'</td><td>'+badgeHtml(t.status, t.stage)+'</td>'
              +'<td style="color:var(--text-2);font-size:12.5px;max-width:320px;word-break:break-word">'+escHtml(t.msg||'—')+'</td>'
              +'<td class="num" style="color:var(--text-3);font-size:12.5px">'+escHtml(t.finished||t.created||'—')+'</td>'
              +'<td style="text-align:right"><div class="btn-group">'+btns+'</div></td></tr>';
          }}).join('') || '<tr><td colspan="7" class="empty">暂无任务记录</td></tr>';
        }}
        if (active === 0) polling = false;
      }} catch(e) {{}}
      if (polling) setTimeout(pollTasks, 3000);
    }}
    if (polling) setTimeout(pollTasks, 3000);
    </script>
    """.format(
        sub=("有 {} 个任务处理/排队中，每 3 秒自动刷新".format(counts["queued"] + counts["running"]) if has_active else "当前没有进行中的任务（最多显示最近 100 条）"),
        total=len(tasks), n_run=counts["running"], n_q=counts["queued"], n_done=counts["done"], n_fail=counts["failed"],
        rows=rows or '<tr><td colspan="7" class="empty">暂无任务记录</td></tr>',
        reports_json=reports_json,
        polling="true" if has_active else "false",
    )


def page_settings(s, resolved_base):
    is_ol = (s.get("storage") or "openlist") == "openlist"
    is_interval = (s.get("schedule_mode") or "daily") == "interval"
    preset_chips = "".join(
        '<button type="button" class="chip" title="{}" onclick="appendPreset({})">+ {}</button>'.format(
            esc(p["label"]), esc(json.dumps(p["name"])), esc(p["name"])
        )
        for p in config.PLUGIN_PRESETS
    )

    def chk(key):
        return "checked" if s.get(key) == "1" else ""

    return """
    <div class="page-head">
      <div><h1 class="page-title">系统设置</h1><p class="page-sub">配置 OpenList 多网盘 302 直链策略、深度去插件引擎、自动化调度与发布参数</p></div>
    </div>

    <form id="settings-form" method="post" action="/settings">
      <div class="card" id="storage">
        <div class="card-head"><div><h2 class="card-title">OpenList 存储与 302 直链</h2><p class="card-desc">兼容 189 / 115 / 夸克 / 阿里 / OneDrive / R2 等任意 OpenList 挂载网盘</p></div></div>
        <div class="form-grid">
          <div class="field full">
            <label for="storage-sel">存储方式</label>
            <select id="storage-sel" name="storage" onchange="toggleStorage()">
              <option value="openlist" {st_ol}>OpenList 网盘（推荐，走 302 直链）</option>
              <option value="local" {st_local}>本机存储（data/files 直链）</option>
            </select>
          </div>
        </div>
        <div id="ol-fields" class="form-grid {ol_cls}" style="margin-top:14px">
          <div class="field full">
            <div id="ol-local-box" style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:12px 14px">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
                  <b style="font-size:13.5px;color:var(--text-1)">本机 OpenList 托管与自动扫描</b>
                  <span id="ol-local-badge" class="badge badge-neutral">检测中…</span>
                </div>
                <div class="btn-group" id="ol-local-actions"></div>
              </div>
              <div id="ol-install-opts" class="hidden" style="margin-top:10px">
                <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px">
                  <div class="field"><label for="ol-inst-port">监听端口</label><input id="ol-inst-port" type="number" min="1024" max="65535" value="5244"></div>
                  <div class="field"><label for="ol-inst-pw">管理员初始密码（留空随机生成）</label><input id="ol-inst-pw" type="password" autocomplete="new-password" placeholder="至少 6 位或留空自动生成"></div>
                  <div class="field"><label for="ol-inst-mirror">GitHub 加速前缀（可选）</label><input id="ol-inst-mirror" type="url" placeholder="例如 https://ghproxy.net/"></div>
                </div>
                <div class="test-row" style="margin-top:10px">
                  <button type="button" class="btn btn-primary btn-sm" id="ol-inst-btn" onclick="installLocalOl()">一键安装并启动 OpenList（自动开启 302 配置）</button>
                  <span class="hint">将下载官方二进制至 <code>data/openlist/</code>（支持 amd64 / arm64），无需 sudo，重启后自动拉起。</span>
                </div>
              </div>
              <div id="ol-install-prog" class="hidden" style="margin-top:10px">
                <div style="background:#e2e8f0;border-radius:999px;height:8px;overflow:hidden">
                  <div id="ol-prog-bar" style="background:var(--primary,#2563eb);height:100%;width:0%;transition:width .3s"></div>
                </div>
                <div id="ol-prog-msg" class="hint" style="margin-top:6px">准备安装…</div>
              </div>
              <div id="ol-local-info" class="hidden" style="margin-top:10px;font-size:12.5px;color:var(--text-2);line-height:1.7"></div>
              <div id="ol-scan-box" style="margin-top:10px;border-top:1px dashed #cbd5e1;padding-top:10px">
                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
                  <div class="test-row" style="margin:0">
                    <button type="button" class="btn btn-secondary btn-sm" onclick="scanOlStorages(false)">扫描已挂载存储</button>
                    <label style="display:inline-flex;align-items:center;gap:5px;font-size:12.5px;font-weight:500;cursor:pointer">
                      <input type="checkbox" id="ol-auto-scan" style="width:auto" onchange="toggleOlAutoScan()">自动轮询检测（每 5 秒）
                    </label>
                  </div>
                  <span id="ol-scan-msg" class="hint"></span>
                </div>
                <div id="ol-scan-list" style="margin-top:8px"></div>
              </div>
            </div>
          </div>
          <div class="field"><label for="openlist_url">OpenList 内网/API 地址</label><input id="openlist_url" name="openlist_url" type="url" value="{openlist_url}" placeholder="http://127.0.0.1:5244"></div>
          <div class="field"><label for="openlist_public_url">OpenList 对外下载域名（可选）</label><input id="openlist_public_url" name="openlist_public_url" type="url" value="{openlist_public_url}" placeholder="留空则同 API 地址"></div>
          <div class="field full">
            <label for="openlist_token">OpenList Token</label>
            <div class="pw-wrap"><input id="openlist_token" name="openlist_token" type="password" value="{openlist_token}" autocomplete="new-password"><button type="button" class="pw-toggle" onclick="togglePw('openlist_token',this)">显示</button></div>
            <span class="hint">获取：OpenList 后台 → 设置 → 其他 → 令牌；或执行 <code>openlist admin token --data 数据目录</code></span>
          </div>
          <div class="field">
            <label for="openlist_path">默认上传目录（含网盘挂载前缀）</label>
            <div class="pw-wrap"><input id="openlist_path" name="openlist_path" value="{openlist_path}" placeholder="/189/ipa-pipeline"><button type="button" class="pw-toggle" onclick="loadOlDirs('/')">读取挂载目录</button></div>
            <div id="ol-dirs" class="chips" style="margin-top:6px"></div>
            <span class="hint">若天翼云盘挂载在 <code>/189</code>，此处必须填 <code>/189/ipa-pipeline</code>，不能只填 <code>/ipa-pipeline</code></span>
          </div>
          <div class="field">
            <label for="openlist_path_template">路径模板</label>
            <select id="openlist_path_template" name="openlist_path_template">
              <option value="{{dir}}/{{fname}}" {tpl_flat}>平铺：/目录/文件名.ipa</option>
              <option value="{{dir}}/{{bundle_id}}/{{fname}}" {tpl_bid}>按应用分目录：/目录/BundleID/文件名.ipa</option>
            </select>
          </div>
          <div class="field full">
            <label for="openlist_link_mode">302 直链输出策略</label>
            <select id="openlist_link_mode" name="openlist_link_mode">
              <option value="proxy_302" {lm_proxy}>动态 /dl/ 302 代理（推荐！实时取最新 raw_url/sign，永不过期、不走本机流量）</option>
              <option value="openlist_d" {lm_d}>直接写入 OpenList /d/ 302 地址（由 OpenList 跳转网盘直链）</option>
              <option value="raw_url" {lm_raw}>直接写入网盘 raw_url（仅适合长期有效的 S3/R2 等对象存储）</option>
            </select>
          </div>
          <div class="field"><label for="openlist_verify_retries">上传后双重校验重试次数</label><input id="openlist_verify_retries" name="openlist_verify_retries" type="number" min="1" max="10" value="{openlist_verify_retries}"></div>
          <div class="field"><label for="openlist_verify_delay">校验重试间隔（秒）</label><input id="openlist_verify_delay" name="openlist_verify_delay" type="number" min="0" max="15" value="{openlist_verify_delay}"></div>
          <div class="field full check-grid">
            <label class="check-item"><input type="checkbox" name="openlist_delete_old" value="1" {chk_del_old}><div><b>新版上传后自动清理网盘旧版本</b><span>释放网盘空间，删除失败仅记录警告不影响发布</span></div></label>
            <label class="check-item"><input type="checkbox" name="openlist_as_task" value="1" {chk_as_task}><div><b>启用 OpenList As-Task 上传头</b><span>一般保持关闭以便同步校验；超大文件可按需开启</span></div></label>
          </div>
          <div class="field full">
            <div class="test-row">
              <button type="button" class="btn btn-secondary btn-sm" onclick="testOl(false)">快速测试列目录</button>
              <button type="button" class="btn btn-primary btn-sm" onclick="testOl(true)">全链路自检（上传→校验→302探测→清理）</button>
              <span id="ol-res" class="test-result">测试使用当前输入框内容，不会覆盖已保存配置</span>
            </div>
          </div>
          <div class="field full">
            <details style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:10px 14px;font-size:13px;line-height:1.65;color:var(--text-2)">
              <summary style="cursor:pointer;font-weight:600;color:var(--text-1)">OpenList 配置教程（189 / 115 / 夸克 / 阿里 / OneDrive / R2 通用）</summary>
              <ol style="margin:10px 0 6px;padding-left:20px">
                <li><b>挂载网盘时必须关闭代理、开启 302</b>：进入 OpenList 后台 → 存储 → 添加/编辑网盘 → 关闭「Web 代理」，「WebDAV 策略」选择 <b>302 重定向</b>。这样客户端下载流量直连网盘 CDN，不经过你的服务器。</li>
                <li><b>记录挂载路径前缀</b>：如天翼云盘挂载在 <code>/189</code>、夸克在 <code>/quark</code>、R2 在 <code>/r2</code>，则上方「默认上传目录」必须填 <code>/189/ipa-pipeline</code>。可直接点「读取挂载目录」一键选择。</li>
                <li><b>获取管理 Token</b>：OpenList 后台 → 设置 → 其他 → 令牌（或服务器执行 <code>openlist admin token --data 数据目录</code>）。本程序使用此 Token 执行流式上传、校验与获取直链。</li>
                <li><b>Guest 权限与签名差异</b>：
                  <ul style="margin:4px 0;padding-left:18px">
                    <li>使用推荐的 <b>动态 /dl/ 302 代理</b>：无需启用 OpenList <code>guest</code> 账号，也不用担心全局「签名」导致链接失效；每次客户端请求时后台实时向 OpenList 换取最新 <code>raw_url</code> / 带签名的 <code>/d/</code> 地址并直接 302 跳转。</li>
                    <li>使用 <b>OpenList /d/ 302</b>：需确保未开启强制登录，或开启 <code>guest</code> 账号（仅勾选查看/下载，禁止上传删除），且尽量填好「对外下载域名」。</li>
                  </ul>
                </li>
                <li><b>网盘特殊说明</b>：天翼云盘（189）上传后 OpenList 偶尔返回 HTTP 500（时间解析 Bug），本程序会自动通过 <code>/api/fs/list</code> + <code>/api/fs/get</code> 双重校验确认成功；文件名会自动转为纯 ASCII，避免各网盘编码差异。</li>
              </ol>
              <div class="hint" style="margin-top:4px">配置完后建议直接点上方「全链路自检」，看到上传 → 校验 → 302 探测 → 清理全部通过即可放心开启自动同步。</div>
            </details>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><div><h2 class="card-title">深度插件移除引擎</h2><p class="card-desc">默认对所有应用执行深度清理，也可在每个上游源或应用页单独选择「原样搬运」</p></div></div>
        <div class="form-grid">
          <div class="field">
            <label for="default_process_mode">全局默认处理模式</label>
            <select id="default_process_mode" name="default_process_mode">
              <option value="deep" {pm_deep}>深度移除插件</option>
              <option value="passthrough" {pm_pass}>不移除（原样搬运上传）</option>
            </select>
          </div>
          <div class="field full">
            <label for="plugins">插件移除规则名单（一行一个，支持通配符与路径）</label>
            <textarea id="plugins" name="plugins" rows="5" placeholder="xiaoxin.dylib&#10;libsubstrate.dylib&#10;*inject*.dylib&#10;Frameworks/CydiaSubstrate.framework">{plugins}</textarea>
            <div class="hint">点击常用注入库预设一键加入（支持精确名、<code>*.dylib</code> 通配符、<code>Frameworks/Foo.framework</code>）：</div>
            <div class="chips">{preset_chips}</div>
          </div>
          <div class="field full check-grid">
            <label class="check-item"><input type="checkbox" name="deep_remove_plist" value="1" {chk_plist}><div><b>同步清理同名 .plist 过滤配置</b><span>如移除 foo.dylib 时一并清理 foo.plist（保护 Info.plist）</span></div></label>
            <label class="check-item"><input type="checkbox" name="deep_strip_dangling" value="1" {chk_dangling}><div><b>级联清理悬空 LC_LOAD_DYLIB</b><span>全包所有 Mach-O 中指向已删除文件的加载命令一并清除</span></div></label>
            <label class="check-item"><input type="checkbox" name="deep_remove_empty_dirs" value="1" {chk_empty}><div><b>清理变空的注入残留目录</b><span>移除后若 Dylibs/ Tweaks/ DynamicLibraries/ 为空则删除</span></div></label>
            <label class="check-item"><input type="checkbox" name="deep_remove_rpath" value="1" {chk_rpath}><div><b>清理失效注入 LC_RPATH</b><span>仅清理指向上述被删除注入目录的 RPATH，不伤正常框架</span></div></label>
            <label class="check-item"><input type="checkbox" name="deep_remove_codesign" value="1" {chk_cs}><div><b>修改后清理失效 _CodeSignature</b><span>仅当确实删除文件或修改 Mach-O 时清理；原样搬运绝不动签名</span></div></label>
          </div>
          <div class="field full">
            <label for="force_passthrough_apps">强制原样搬运名单（一行一个应用名或 Bundle ID）</label>
            <textarea id="force_passthrough_apps" name="force_passthrough_apps" rows="2" placeholder="即使全局/上游源选了深度移除，命中的这些应用也会保留原包不移除插件">{force_passthrough_apps}</textarea>
          </div>
          <div class="field full">
            <label for="exclude_apps">全局排除应用名单（一行一个名称或 Bundle ID）</label>
            <textarea id="exclude_apps" name="exclude_apps" rows="3" placeholder="所有上游源自动同步均会跳过这些应用">{exclude_apps}</textarea>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><div><h2 class="card-title">下载策略、自动化调度与通知</h2><p class="card-desc">支持多线程 Range 分片与断点续传、磁盘空间保护，定时增量同步并自动重试失败任务</p></div></div>
        <div class="form-grid">
          <div class="field"><label for="download_threads">并发下载线程数（1=单线程断点续传）</label><input id="download_threads" name="download_threads" type="number" min="1" max="8" value="{download_threads}"></div>
          <div class="field"><label for="max_ipa_size_mb">单包体积上限 MB（0=不限制）</label><input id="max_ipa_size_mb" name="max_ipa_size_mb" type="number" min="0" max="10240" value="{max_ipa_size_mb}"></div>
          <div class="field"><label for="schedule_enabled">自动同步开关</label><select id="schedule_enabled" name="schedule_enabled"><option value="0" {sched_off}>关闭</option><option value="1" {sched_on}>开启</option></select></div>
          <div class="field"><label for="schedule_mode">触发模式</label><select id="schedule_mode" name="schedule_mode" onchange="toggleSched()"><option value="daily" {sm_daily}>每日定时执行</option><option value="interval" {sm_interval}>按固定小时间隔执行</option></select></div>
          <div class="field {daily_cls}" id="sched-daily-box"><label for="schedule_time">每日执行时间（24 小时制 HH:MM）</label><input id="schedule_time" name="schedule_time" value="{schedule_time}" placeholder="03:00"></div>
          <div class="field {int_cls}" id="sched-interval-box"><label for="schedule_interval_hours">执行间隔（小时）</label><input id="schedule_interval_hours" name="schedule_interval_hours" type="number" min="1" max="168" value="{schedule_interval_hours}"></div>
          <div class="field"><label for="max_retries">失败自动重试次数</label><input id="max_retries" name="max_retries" type="number" min="0" max="5" value="{max_retries}"></div>
          <div class="field full"><label for="webhook_url">完成/异常 Webhook 通知地址（可选）</label><input id="webhook_url" name="webhook_url" type="url" value="{webhook_url}" placeholder="兼容 POST JSON 的 Bark/飞书/自定义通知端点"></div>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><div><h2 class="card-title">上游源兼容与提取页（融合 CF source-extract）</h2><p class="card-desc">适配 <code>app.iosxin.top/appstore</code>（全能签 / 轻松签）格式，支持 <code>/appstore</code>、<code>/s/&lt;短码&gt;</code> 与 <code>/extract</code> 提取页</p></div></div>
        <div class="form-grid">
          <div class="field full check-grid">
            <label class="check-item"><input type="checkbox" name="skip_type_zero" value="1" {chk_skip_t0}><div><b>过滤公告/推广项（type=0）</b><span>跳过上游 <code>nsk-sign://</code> 跳转与证书推广条目</span></div></label>
            <label class="check-item"><input type="checkbox" name="skip_locked" value="1" {chk_skip_lock}><div><b>同步时跳过未解锁应用（lock=1）</b><span>未填 UDID 或无有效 http 下载地址时自动跳过</span></div></label>
            <label class="check-item"><input type="checkbox" name="extract_public" value="1" {chk_ext_pub}><div><b>公开访问 /extract 提取页与接口</b><span>关闭时需登录后台才能访问；开启后可替代 CF Worker 对外提供浏览与下载</span></div></label>
          </div>
          <div class="field full">
            <label for="strip_desc_keywords">简介推广词脱敏名单（一行一个）</label>
            <textarea id="strip_desc_keywords" name="strip_desc_keywords" rows="3" placeholder="填写需要自动从应用简介中移除的域名、QQ 或微信号">{strip_desc_keywords}</textarea>
          </div>
          <div class="field full">
            <label for="extract_notice">提取页公告提示</label>
            <textarea id="extract_notice" name="extract_notice" rows="3">{extract_notice}</textarea>
          </div>
          <div class="field full"><span class="hint">兼容路由：<code>{resolved}/appstore</code>、<code>{resolved}/appstore.json</code>（均支持 CORS 与 <code>?udid=</code>）、<code>{resolved}/s/&lt;12位hex&gt;</code>（短链 302）、<code>{resolved}/extract</code>（提取页，<code>?api=1</code> / <code>?format=json</code> / <code>?refresh=1</code>）</span></div>
        </div>
      </div>

      <div class="card">
        <div class="card-head"><div><h2 class="card-title">软件源发布与访问控制</h2><p class="card-desc">自定义对外下发的软件源元信息与 UDID 订阅限制</p></div></div>
        <div class="form-grid">
          <div class="field"><label for="source_name">软件源名称</label><input id="source_name" name="source_name" value="{source_name}"></div>
          <div class="field"><label for="source_identifier">源 Identifier</label><input id="source_identifier" name="source_identifier" value="{source_identifier}"></div>
          <div class="field full"><label for="source_icon">软件源图标 URL</label><input id="source_icon" name="source_icon" type="url" value="{source_icon}" placeholder="https://.../icon.png"></div>
          <div class="field full"><label for="announcement">公告 / 副标题</label><textarea id="announcement" name="announcement" rows="2">{announcement}</textarea></div>
          <div class="field"><label for="deploy_source_url">部署源地址（优先级最高，可选）</label><input id="deploy_source_url" name="deploy_source_url" value="{deploy_source_url}" placeholder="https://example.com/appstore.json"></div>
          <div class="field"><label for="public_base">对外基础地址（备用，留空自动识别）</label><input id="public_base" name="public_base" value="{public_base}" placeholder="https://example.com"></div>
          <div class="field full"><span class="hint">当前生效订阅地址：<code>{resolved}/appstore.json</code> 或 <code>{resolved}/appstore</code></span></div>
          <div class="field"><label for="unlock_enabled">UDID 订阅校验</label><select id="unlock_enabled" name="unlock_enabled"><option value="0" {ul_off}>关闭（公开订阅）</option><option value="1" {ul_on}>开启（仅名单内 UDID 可见并可下载 /dl/）</option></select></div>
          <div class="field full"><label for="unlock_udids">允许订阅的 UDID 名单（一行一个）</label><textarea id="unlock_udids" name="unlock_udids" rows="3" placeholder="留空不限制">{unlock_udids}</textarea></div>
        </div>
      </div>

      <div class="card" id="account">
        <div class="card-head"><div><h2 class="card-title">后台账号</h2><p class="card-desc">密码采用加盐 PBKDF2-SHA256 哈希存储，会话持久化于 SQLite</p></div></div>
        <div class="form-grid">
          <div class="field">
            <label for="new_password">修改管理密码（留空不改）</label>
            <div class="pw-wrap"><input id="new_password" name="new_password" type="password" autocomplete="new-password" placeholder="至少 6 位字符"><button type="button" class="pw-toggle" onclick="togglePw('new_password',this)">显示</button></div>
          </div>
        </div>
      </div>

      <div class="save-bar">
        <span class="hint" id="dirty-hint">修改后请点击右侧保存按钮生效</span>
        <button type="submit" class="btn btn-primary">保存全部设置</button>
      </div>
    </form>

    <script>
    function toggleStorage(){{
      const isOl = document.getElementById('storage-sel').value === 'openlist';
      document.getElementById('ol-fields').classList.toggle('hidden', !isOl);
    }}
    function toggleSched(){{
      const isInt = document.getElementById('schedule_mode').value === 'interval';
      document.getElementById('sched-daily-box').classList.toggle('hidden', isInt);
      document.getElementById('sched-interval-box').classList.toggle('hidden', !isInt);
    }}
    function appendPreset(name){{
      const ta = document.getElementById('plugins');
      const lines = ta.value.split(/\\r?\\n/).map(x => x.trim()).filter(Boolean);
      if (!lines.includes(name)) {{
        ta.value = lines.concat([name]).join('\\n');
        document.getElementById('dirty-hint').textContent = '有未保存的更改';
      }}
    }}
    function pickOlDir(dir){{
      const inp = document.getElementById('openlist_path');
      inp.value = dir === '/' ? '/ipa-pipeline' : (dir.replace(/\\/$/, '') + '/ipa-pipeline');
      const h = document.getElementById('dirty-hint');
      if (h) h.textContent = '有未保存的更改';
    }}
    async function loadOlDirs(baseDir){{
      const box = document.getElementById('ol-dirs');
      const olUrl = document.getElementById('openlist_url').value.trim();
      const olTok = document.getElementById('openlist_token').value.trim();
      if (!olUrl || !olTok) {{
        box.innerHTML = '<span class="hint" style="color:var(--fail)">请先填写 OpenList 地址和 Token</span>';
        return;
      }}
      box.innerHTML = '<span class="hint">正在读取挂载目录…</span>';
      try {{
        const body = new URLSearchParams({{openlist_url: olUrl, openlist_token: olTok, dir: baseDir || '/'}});
        const r = await fetch('/api/openlist-dirs', {{method:'POST', body}});
        const d = await r.json();
        if (!d.ok) {{
          box.innerHTML = '<span class="hint" style="color:var(--fail)">'+escHtml(d.msg || '读取失败')+'</span>';
          return;
        }}
        if (!d.dirs || !d.dirs.length) {{
          box.innerHTML = '<span class="hint">当前目录（'+escHtml(d.path)+'）下暂无子目录，可手动填写路径</span>';
          return;
        }}
        box.innerHTML = '<span class="hint" style="width:100%">点击选择挂载盘（会自动追加 <code>/ipa-pipeline</code>）：</span>'
          + d.dirs.map(p => '<button type="button" class="chip" data-dir="'+escHtml(p)+'" onclick="pickOlDir(this.dataset.dir)">'+escHtml(p)+'</button>').join('');
      }} catch(e) {{
        box.innerHTML = '<span class="hint" style="color:var(--fail)">请求失败：'+escHtml(e)+'</span>';
      }}
    }}
    async function testOl(full){{
      const el = document.getElementById('ol-res');
      el.className = 'test-result'; el.textContent = full ? '正在执行全链路自检…' : '正在测试连接…';
      const fd = new FormData(document.getElementById('settings-form'));
      fd.set('full', full ? '1' : '0');
      try {{
        const r = await fetch('/api/test-openlist', {{method:'POST', body: new URLSearchParams(fd)}});
        const d = await r.json();
        el.textContent = d.msg; el.className = 'test-result ' + (d.ok ? 'ok' : 'err');
      }} catch(e) {{ el.textContent = '请求失败：' + e; el.className = 'test-result err'; }}
    }}
    let __olInstTimer = null;
    let __olScanTimer = null;
    let __olPwCache = '';
    function _olWebUrl(st){{
      const pub = (document.getElementById('openlist_public_url').value || '').trim();
      if (pub) return pub.replace(/\\/$/, '');
      const port = st.port || 5244;
      const proto = location.protocol === 'https:' ? 'http:' : location.protocol;
      return proto + '//' + location.hostname + ':' + port;
    }}
    function _showOlPw(){{
      const sp = document.getElementById('ol-pw-val');
      if (!sp) return;
      if (sp.dataset.shown === '1') {{
        sp.textContent = '••••••••';
        sp.dataset.shown = '0';
      }} else {{
        sp.textContent = __olPwCache || '(无记录)';
        sp.dataset.shown = '1';
      }}
    }}
    function renderLocalOlStatus(st){{
      const badge = document.getElementById('ol-local-badge');
      const acts = document.getElementById('ol-local-actions');
      const opts = document.getElementById('ol-install-opts');
      const prog = document.getElementById('ol-install-prog');
      const info = document.getElementById('ol-local-info');
      const bar = document.getElementById('ol-prog-bar');
      const pmsg = document.getElementById('ol-prog-msg');
      if (!badge || !acts) return;

      const inst = st.install || {{}};
      if (inst.installing) {{
        badge.className = 'badge badge-run';
        badge.textContent = '正在安装 ' + (inst.progress_pct || 0) + '%';
        opts.classList.add('hidden');
        prog.classList.remove('hidden');
        bar.style.width = (inst.progress_pct || 5) + '%';
        pmsg.textContent = inst.msg || '正在安装…';
        acts.innerHTML = '';
        if (!__olInstTimer) __olInstTimer = setInterval(() => loadLocalOlStatus(false), 1500);
        return;
      }}
      if (__olInstTimer) {{
        clearInterval(__olInstTimer);
        __olInstTimer = null;
      }}

      if (inst.stage === 'error' && inst.error) {{
        prog.classList.remove('hidden');
        bar.style.width = '100%';
        bar.style.background = 'var(--fail,#dc2626)';
        pmsg.textContent = inst.msg || ('安装失败：' + inst.error);
      }} else if (inst.stage === 'done' && inst.msg) {{
        prog.classList.remove('hidden');
        bar.style.width = '100%';
        bar.style.background = 'var(--ok,#16a34a)';
        pmsg.textContent = inst.msg;
      }} else {{
        prog.classList.add('hidden');
      }}

      if (st.admin_password) __olPwCache = st.admin_password;

      if (st.reachable) {{
        badge.className = 'badge badge-ok';
        badge.textContent = (st.managed ? '本机托管运行中' : '外部 OpenList 在线') + (st.version ? (' · ' + st.version) : '');
        opts.classList.add('hidden');
        const webUrl = _olWebUrl(st);
        let infoHtml = 'OpenList 管理页：<a href="' + escHtml(webUrl) + '" target="_blank" rel="noopener"><code>' + escHtml(webUrl) + '</code></a>（若走了反代域名请在下方填对外下载域名）';
        if (st.managed) {{
          infoHtml += '<br>默认管理员：<code>admin</code> · 密码：<code id="ol-pw-val" data-shown="0">••••••••</code> '
            + '<button type="button" class="btn btn-secondary btn-sm" style="padding:1px 7px;font-size:11px" onclick="_showOlPw()">显示/隐藏</button> '
            + '<button type="button" class="btn btn-secondary btn-sm" style="padding:1px 7px;font-size:11px" onclick="copyText(__olPwCache, this)">复制密码</button>'
            + '<br><span class="hint">步骤：打开 OpenList → 管理 → 存储 → 添加网盘（建议关「Web 代理」、WebDAV 选「302 重定向」）→ 回到本页自动扫描即可。</span>';
          acts.innerHTML = '<button type="button" class="btn btn-secondary btn-sm" data-act="restart" onclick="controlLocalOl(this.dataset.act)">重启</button>'
            + '<button type="button" class="btn btn-danger btn-sm" data-act="stop" onclick="controlLocalOl(this.dataset.act)">停止</button>';
        }} else {{
          acts.innerHTML = '<button type="button" class="btn btn-secondary btn-sm" onclick="loadLocalOlStatus(false)">刷新状态</button>';
        }}
        info.innerHTML = infoHtml;
        info.classList.remove('hidden');
        if (st.saved_openlist_url) document.getElementById('openlist_url').value = st.saved_openlist_url;
        if (st.saved_openlist_token) document.getElementById('openlist_token').value = st.saved_openlist_token;
        if (st.saved_openlist_path) document.getElementById('openlist_path').value = st.saved_openlist_path;
      }} else if (st.installed && st.managed) {{
        badge.className = 'badge badge-queued';
        badge.textContent = '已安装（未运行）';
        opts.classList.add('hidden');
        info.innerHTML = '检测到本机托管 OpenList 已安装在 <code>' + escHtml(st.bin_path) + '</code>，点击右侧按钮启动。';
        info.classList.remove('hidden');
        acts.innerHTML = '<button type="button" class="btn btn-primary btn-sm" data-act="start" onclick="controlLocalOl(this.dataset.act)">启动 OpenList</button>';
      }} else {{
        badge.className = 'badge badge-neutral';
        badge.textContent = '未检测到可用 OpenList（' + escHtml(st.arch || 'linux') + '）';
        opts.classList.remove('hidden');
        info.classList.add('hidden');
        acts.innerHTML = '<button type="button" class="btn btn-secondary btn-sm" onclick="loadLocalOlStatus(false)">重新检测</button>';
      }}
    }}
    async function loadLocalOlStatus(includeSecrets){{
      try {{
        const qs = includeSecrets ? '?include_secrets=1' : '';
        const r = await fetch('/api/openlist-local/status' + qs, {{cache:'no-store'}});
        if (!r.ok) return;
        const st = await r.json();
        const wasInst = !!__olInstTimer;
        renderLocalOlStatus(st);
        if (wasInst && !(st.install && st.install.installing) && st.reachable) {{
          // 安装刚完成：拉取最新 Token/密码并开启自动扫描存储
          const r2 = await fetch('/api/openlist-local/status?include_secrets=1', {{cache:'no-store'}});
          if (r2.ok) {{
            const st2 = await r2.json();
            renderLocalOlStatus(st2);
            document.getElementById('storage-sel').value = 'openlist';
            document.getElementById('openlist_link_mode').value = 'proxy_302';
            const delOld = document.querySelector('input[name="openlist_delete_old"]');
            if (delOld) delOld.checked = true;
            const asTask = document.querySelector('input[name="openlist_as_task"]');
            if (asTask) asTask.checked = false;
          }}
          const autoChk = document.getElementById('ol-auto-scan');
          if (autoChk) {{ autoChk.checked = true; toggleOlAutoScan(); }}
          scanOlStorages(true);
        }}
      }} catch(e) {{}}
    }}
    async function installLocalOl(){{
      const btn = document.getElementById('ol-inst-btn');
      if (btn) btn.disabled = true;
      const body = new URLSearchParams({{
        port: document.getElementById('ol-inst-port').value || '5244',
        admin_password: document.getElementById('ol-inst-pw').value || '',
        mirror_prefix: document.getElementById('ol-inst-mirror').value || '',
      }});
      try {{
        const r = await fetch('/api/openlist-local/install', {{method:'POST', body}});
        const d = await r.json();
        if (!d.ok) {{
          alert(d.msg || '启动安装失败');
          if (btn) btn.disabled = false;
          return;
        }}
        document.getElementById('ol-install-opts').classList.add('hidden');
        document.getElementById('ol-install-prog').classList.remove('hidden');
        document.getElementById('ol-prog-bar').style.background = 'var(--primary,#2563eb)';
        if (!__olInstTimer) __olInstTimer = setInterval(() => loadLocalOlStatus(false), 1500);
        loadLocalOlStatus(false);
      }} catch(e) {{
        alert('请求失败：' + e);
        if (btn) btn.disabled = false;
      }}
    }}
    async function controlLocalOl(action){{
      try {{
        const r = await fetch('/api/openlist-local/control', {{method:'POST', body: new URLSearchParams({{action}})}});
        const d = await r.json();
        document.getElementById('ol-scan-msg').textContent = d.msg || '';
        loadLocalOlStatus(true);
      }} catch(e) {{
        document.getElementById('ol-scan-msg').textContent = '操作失败：' + e;
      }}
    }}
    async function optimizeOlStorage(id){{
      const olUrl = document.getElementById('openlist_url').value.trim();
      const olTok = document.getElementById('openlist_token').value.trim();
      try {{
        const r = await fetch('/api/openlist-local/optimize', {{
          method:'POST',
          body: new URLSearchParams({{storage_id: String(id), openlist_url: olUrl, openlist_token: olTok}}),
        }});
        const d = await r.json();
        document.getElementById('ol-scan-msg').textContent = d.msg || '';
        if (d.ok) scanOlStorages(true);
      }} catch(e) {{
        document.getElementById('ol-scan-msg').textContent = '优化失败：' + e;
      }}
    }}
    async function scanOlStorages(silent){{
      const msgEl = document.getElementById('ol-scan-msg');
      const listEl = document.getElementById('ol-scan-list');
      const olUrl = document.getElementById('openlist_url').value.trim();
      const olTok = document.getElementById('openlist_token').value.trim();
      if (!olUrl || !olTok) {{
        if (!silent) msgEl.textContent = '请先填写 OpenList 地址和 Token（或先一键安装）';
        return;
      }}
      if (!silent) msgEl.textContent = '正在扫描存储…';
      try {{
        const r = await fetch('/api/openlist-local/scan', {{
          method:'POST',
          body: new URLSearchParams({{openlist_url: olUrl, openlist_token: olTok, auto_apply: '1'}}),
        }});
        const d = await r.json();
        msgEl.textContent = d.msg || '';
        if (!d.ok) {{
          listEl.innerHTML = '';
          return;
        }}
        if (d.applied_path) {{
          document.getElementById('openlist_path').value = d.applied_path;
          const autoChk = document.getElementById('ol-auto-scan');
          if (autoChk) {{ autoChk.checked = false; toggleOlAutoScan(); }}
        }}
        const arr = d.storages || [];
        if (!arr.length) {{
          listEl.innerHTML = '<div class="hint">暂未发现挂载的网盘。添加到 OpenList 后，开启上方「自动轮询检测」即可自动识别。</div>';
          return;
        }}
        listEl.innerHTML = arr.map(s => {{
          const stTag = s.disabled
            ? '<span class="badge badge-queued">已禁用</span>'
            : (s.optimal === true
              ? '<span class="badge badge-ok">已优化 302</span>'
              : (s.optimal === false
                ? '<span class="badge badge-fail">需优化</span>'
                : '<span class="badge badge-neutral">可用</span>'));
          const optBtn = s.can_optimize
            ? '<button type="button" class="btn btn-primary btn-sm" onclick="optimizeOlStorage(' + Number(s.id) + ')">一键优化为 302</button>'
            : '';
          const pickBtn = (!s.disabled && s.mount_path !== '/')
            ? '<button type="button" class="btn btn-secondary btn-sm" data-dir="' + escHtml(s.mount_path) + '" onclick="pickOlDir(this.dataset.dir)">设为上传目录</button>'
            : '';
          const issueTxt = (s.issues && s.issues.length) ? ('<div class="hint" style="color:var(--fail)">⚠ ' + escHtml(s.issues.join('；')) + '</div>') : '';
          return '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid #e2e8f0;flex-wrap:wrap">'
            + '<div><code>' + escHtml(s.mount_path) + '</code> <span class="hint">' + escHtml(s.driver || '') + '</span> ' + stTag + issueTxt + '</div>'
            + '<div class="btn-group">' + optBtn + pickBtn + '</div></div>';
        }}).join('');
      }} catch(e) {{
        if (!silent) msgEl.textContent = '扫描失败：' + e;
      }}
    }}
    function toggleOlAutoScan(){{
      const on = document.getElementById('ol-auto-scan').checked;
      if (__olScanTimer) {{
        clearInterval(__olScanTimer);
        __olScanTimer = null;
      }}
      if (on) {{
        scanOlStorages(true);
        __olScanTimer = setInterval(() => scanOlStorages(true), 5000);
      }}
    }}
    document.getElementById('settings-form').addEventListener('input', () => {{
      const h = document.getElementById('dirty-hint');
      if (h) h.textContent = '有未保存的更改';
    }});
    loadLocalOlStatus(true);
    </script>
    """.format(
        st_ol="selected" if is_ol else "",
        st_local="selected" if not is_ol else "",
        ol_cls="" if is_ol else "hidden",
        openlist_url=esc(s.get("openlist_url")),
        openlist_public_url=esc(s.get("openlist_public_url")),
        openlist_token=esc(s.get("openlist_token")),
        openlist_path=esc(s.get("openlist_path")),
        tpl_flat="selected" if (s.get("openlist_path_template") or "{dir}/{fname}") == "{dir}/{fname}" else "",
        tpl_bid="selected" if s.get("openlist_path_template") == "{dir}/{bundle_id}/{fname}" else "",
        lm_proxy="selected" if (s.get("openlist_link_mode") or "proxy_302") == "proxy_302" else "",
        lm_d="selected" if s.get("openlist_link_mode") == "openlist_d" else "",
        lm_raw="selected" if s.get("openlist_link_mode") == "raw_url" else "",
        openlist_verify_retries=esc(s.get("openlist_verify_retries") or "3"),
        openlist_verify_delay=esc(s.get("openlist_verify_delay") or "2"),
        chk_del_old=chk("openlist_delete_old"),
        chk_as_task=chk("openlist_as_task"),
        pm_deep="selected" if (s.get("default_process_mode") or "deep") == "deep" else "",
        pm_pass="selected" if s.get("default_process_mode") == "passthrough" else "",
        plugins=esc(s.get("plugins")),
        preset_chips=preset_chips,
        chk_plist=chk("deep_remove_plist"),
        chk_dangling=chk("deep_strip_dangling"),
        chk_empty=chk("deep_remove_empty_dirs"),
        chk_rpath=chk("deep_remove_rpath"),
        chk_cs=chk("deep_remove_codesign"),
        force_passthrough_apps=esc(s.get("force_passthrough_apps")),
        exclude_apps=esc(s.get("exclude_apps")),
        download_threads=esc(s.get("download_threads") or "4"),
        max_ipa_size_mb=esc(s.get("max_ipa_size_mb") or "0"),
        sched_off="selected" if s.get("schedule_enabled") != "1" else "",
        sched_on="selected" if s.get("schedule_enabled") == "1" else "",
        sm_daily="selected" if not is_interval else "",
        sm_interval="selected" if is_interval else "",
        daily_cls="hidden" if is_interval else "",
        int_cls="" if is_interval else "hidden",
        schedule_time=esc(s.get("schedule_time") or "03:00"),
        schedule_interval_hours=esc(s.get("schedule_interval_hours") or "6"),
        max_retries=esc(s.get("max_retries") or "1"),
        webhook_url=esc(s.get("webhook_url")),
        chk_skip_t0=chk("skip_type_zero"),
        chk_skip_lock=chk("skip_locked"),
        chk_ext_pub=chk("extract_public"),
        strip_desc_keywords=esc(s.get("strip_desc_keywords")),
        extract_notice=esc(s.get("extract_notice")),
        source_name=esc(s.get("source_name")),
        source_identifier=esc(s.get("source_identifier") or "ipa-source-manager"),
        source_icon=esc(s.get("source_icon")),
        announcement=esc(s.get("announcement")),
        deploy_source_url=esc(s.get("deploy_source_url")),
        public_base=esc(s.get("public_base")),
        resolved=esc(resolved_base),
        ul_off="selected" if s.get("unlock_enabled") != "1" else "",
        ul_on="selected" if s.get("unlock_enabled") == "1" else "",
        unlock_udids=esc(s.get("unlock_udids")),
    )
