#!/usr/bin/env python3
# IPA Source Manager - 软件源插件移除流水线
import json, os, re, hashlib, sqlite3, struct, threading, time, urllib.request, urllib.parse, zipfile, shutil, secrets, html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE_DIR, "data"); FILES = os.path.join(DATA, "files"); WORK = os.path.join(DATA, "work")
os.makedirs(FILES, exist_ok=True); os.makedirs(WORK, exist_ok=True)
DB = os.path.join(DATA, "app.db")
PORT = int(os.environ.get("PORT", "8899"))

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def init_db():
    c = db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS entries(name TEXT, version TEXT, data TEXT, file TEXT, size INTEGER, updated TEXT, PRIMARY KEY(name,version));
    CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, version TEXT, status TEXT, msg TEXT, created TEXT, finished TEXT);
    CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, msg TEXT);
    """)
    defaults = {
        "source_url": "https://example.com/appstore",
        "plugins": "libsubetrate.dylib\nxiaoxin.dylib",
        "scope": "latest_day", "limit": "20",
        "schedule_enabled": "0", "schedule_time": "03:00",
        "storage": "local", "openlist_url": "http://127.0.0.1:5244", "openlist_token": "", "openlist_path": "/ipa-pipeline",
        "public_base": "", "unlock_udids": "", "deploy_source_url": "", "source_icon": "", "announcement": "已移除设定插件", "unlock_enabled": "0", "upstream_udid": "", "exclude_apps": "", "source_name": "IPA App Store (插件移除版)",
        "admin_password_hash": hashlib.sha256(os.environ.get("ADMIN_PASSWORD","admin123").encode()).hexdigest(),
    }
    for k,v in defaults.items(): c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)",(k,v))
    c.commit(); c.close()

def get_setting(k):
    c=db(); r=c.execute("SELECT v FROM settings WHERE k=?",(k,)).fetchone(); c.close()
    return r["v"] if r else ""
def set_setting(k,v):
    c=db(); c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(k,v)); c.commit(); c.close()
def log(msg):
    c=db(); c.execute("INSERT INTO logs(ts,msg) VALUES(?,?)",(datetime.now().strftime("%m-%d %H:%M:%S"),msg)); c.commit(); c.close()
    print(msg, flush=True)

# ---------- Mach-O 处理 ----------
def strip_load_commands(data, remove):
    def process_slice(buf, off):
        if struct.unpack_from("<I",buf,off)[0]!=0xfeedfacf: return buf,0
        ncmds,sizeofcmds=struct.unpack_from("<II",buf,off+16)
        pos=off+32; cmds=[]; removed=0
        for i in range(ncmds):
            cmd,cmdsize=struct.unpack_from("<II",buf,pos); keep=True
            if cmd in (0x0c,0x18,0x80000018,0x1f,0x8000001f,0x80000022,0x22):
                nameoff=struct.unpack_from("<I",buf,pos+8)[0]
                raw=buf[pos+nameoff:pos+cmdsize].split(b"\x00")[0].decode("utf-8","ignore")
                if os.path.basename(raw) in remove: keep=False; removed+=1
            if keep: cmds.append(buf[pos:pos+cmdsize])
            pos+=cmdsize
        if removed:
            new=b"".join(cmds); buf=bytearray(buf)
            buf[off+32:off+32+len(new)]=new
            buf[off+32+len(new):off+32+sizeofcmds]=b"\x00"*(sizeofcmds-len(new))
            struct.pack_into("<II",buf,off+16,ncmds-removed,len(new)); buf=bytes(buf)
        return buf,removed
    magic=struct.unpack_from(">I",data,0)[0]; total=0
    if magic in (0xcafebabe,0xcafebabf):
        nfat=struct.unpack_from(">I",data,4)[0]
        for i in range(nfat):
            off=struct.unpack_from(">I",data,8+i*20+8)[0] if magic==0xcafebabe else struct.unpack_from(">Q",data,8+i*32+8)[0]
            data,r=process_slice(data,off); total+=r
    else: data,total=process_slice(data,0)
    return data,total

def fetch_source():
    url=get_setting("source_url"); udid=get_setting("upstream_udid").strip()
    if udid: url+=("&" if "?" in url else "?")+"udid="+urllib.parse.quote(udid)
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
    with urllib.request.urlopen(req,timeout=120) as r: return json.loads(r.read())

def public_base(handler=None):
    b=get_setting("deploy_source_url").strip()
    if b.endswith("/appstore.json"): b=b[:-len("/appstore.json")]
    if b: return b.rstrip("/")
    b=get_setting("public_base").strip()
    if b: return b.rstrip("/")
    if handler: return "http://"+handler.headers.get("Host","localhost")
    return ""

def generate_source(base):
    c=db(); rows=c.execute("SELECT data FROM entries ORDER BY updated DESC").fetchall(); c.close()
    apps=[]
    for r in rows:
        e=json.loads(r["data"])
        if e.get("_file"): e["downloadURL"]=base+"/files/"+urllib.parse.quote(e.pop("_file"))
        apps.append(e)
    return {"name":get_setting("source_name"),"message":get_setting("announcement"),"iconURL":get_setting("source_icon"),"identifier":"ipa-source-manager",
            "sourceURL":base+"/appstore.json","apps":apps}

def process_app(app, task_id):
    name=app["name"]; ver=str(app.get("version",""))
    remove={p.strip() for p in get_setting("plugins").splitlines() if p.strip()}
    fname=re.sub(r'[\\/:*?"<>|]',"_",f"{name}_{ver}.ipa")
    ipa=os.path.join(WORK,f"in_{task_id}.ipa"); out=os.path.join(WORK,f"out_{task_id}.ipa")
    try:
        log(f"下载 {name} {ver}")
        req=urllib.request.Request(app["downloadURL"],headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req,timeout=900) as r, open(ipa,"wb") as f: shutil.copyfileobj(r,f,1024*1024)
        zin=zipfile.ZipFile(ipa); removed=[]
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if os.path.basename(item.filename) in remove: removed.append(item.filename); continue
                data=zin.read(item.filename)
                if item.filename.count("/")==2 and item.filename.startswith("Payload/") and "." not in os.path.basename(item.filename):
                    data,r=strip_load_commands(data,remove)
                zout.writestr(item,data)
        zin.close(); newsize=os.path.getsize(out)
        storage=get_setting("storage")
        entry=dict(app); entry["size"]=newsize
        if storage=="openlist":
            token=get_setting("openlist_token"); ol=get_setting("openlist_url").rstrip("/"); path=get_setting("openlist_path").rstrip("/")
            with open(out,"rb") as f: data=f.read()
            req=urllib.request.Request(ol+"/api/fs/put",data=data,method="PUT",
                headers={"Authorization":token,"File-Path":urllib.parse.quote(path+"/"+fname),"Content-Length":str(len(data))})
            with urllib.request.urlopen(req,timeout=900) as r: res=json.loads(r.read() or b"{}")
            # 189 上传成功后可能返回500时间解析错误,以列表校验为准
            req=urllib.request.Request(ol+"/api/fs/list",data=json.dumps({"path":path,"refresh":True}).encode(),method="POST",
                headers={"Authorization":token,"Content-Type":"application/json"})
            with urllib.request.urlopen(req,timeout=120) as r: lst=json.loads(r.read())
            ok=any(o["name"]==fname and o["size"]==newsize for o in (lst.get("data") or {}).get("content") or [])
            if not ok: raise RuntimeError(f"OpenList上传校验失败 {res}")
            entry["downloadURL"]=ol+"/d"+path+"/"+fname
        else:
            shutil.move(out, os.path.join(FILES,fname)); entry["_file"]=fname
        c=db()
        old=c.execute("SELECT file FROM entries WHERE name=? AND version!=?",(name,ver)).fetchall()
        for o in old:
            if o["file"]:
                p=os.path.join(FILES,o["file"])
                if os.path.exists(p): os.remove(p)
        c.execute("DELETE FROM entries WHERE name=? AND version!=?",(name,ver))
        c.execute("INSERT OR REPLACE INTO entries VALUES(?,?,?,?,?,?)",
                  (name,ver,json.dumps(entry,ensure_ascii=False),fname if storage=="local" else "",newsize,datetime.now().isoformat()))
        c.execute("UPDATE tasks SET status='done',msg=?,finished=? WHERE id=?",
                  (f"移除{len(removed)}个插件,{newsize//1024//1024}MB",datetime.now().strftime("%H:%M:%S"),task_id))
        c.commit(); c.close()
        log(f"完成 {name} 移除{len(removed)}个插件")
    except Exception as e:
        c=db(); c.execute("UPDATE tasks SET status='failed',msg=?,finished=? WHERE id=?",
                           (repr(e)[:300],datetime.now().strftime("%H:%M:%S"),task_id)); c.commit(); c.close()
        log(f"失败 {name} {e!r:.200}")
    finally:
        for p in (ipa,out):
            if os.path.exists(p): os.remove(p)

queue=[]; qlock=threading.Lock()
def worker():
    while True:
        item=None
        with qlock:
            if queue: item=queue.pop(0)
        if item:
            app,tid=item
            c=db(); c.execute("UPDATE tasks SET status='running' WHERE id=?",(tid,)); c.commit(); c.close()
            process_app(app,tid)
        else: time.sleep(2)

def enqueue(app):
    c=db(); cur=c.execute("INSERT INTO tasks(name,version,status,msg,created) VALUES(?,?, 'queued','',?)",
                           (app["name"],str(app.get("version","")),datetime.now().strftime("%m-%d %H:%M:%S")))
    tid=cur.lastrowid; c.commit(); c.close()
    with qlock: queue.append((app,tid))
    return tid

def scheduler():
    last=""
    while True:
        time.sleep(30)
        if get_setting("schedule_enabled")!="1": continue
        now=datetime.now().strftime("%H:%M"); today=datetime.now().strftime("%Y-%m-%d")
        if now==get_setting("schedule_time") and last!=today:
            last=today; log("定时同步触发")
            try: enqueue_latest()
            except Exception as e: log(f"定时同步失败 {e!r:.200}")

def enqueue_latest():
    src=fetch_source()
    latest=max((a.get("versionDate") or "")[:10] for a in src["apps"])
    excl={x.strip() for x in get_setting("exclude_apps").splitlines() if x.strip()}
    apps=[a for a in src["apps"] if (a.get("versionDate") or "")[:10]==latest and a["name"] not in excl]
    limit=int(get_setting("limit") or 20)
    for a in apps[:limit]: enqueue(a)
    return latest,len(apps[:limit])

# ---------- Web ----------
SESSIONS=set()
CSS="body{font-family:-apple-system,sans-serif;margin:0;background:#f5f5f7;color:#1d1d1f}header{background:#1d1d1f;color:#fff;padding:14px 20px;display:flex;gap:18px;align-items:center}header a{color:#fff;text-decoration:none;font-size:14px}main{max-width:960px;margin:20px auto;padding:0 16px}.card{background:#fff;border-radius:12px;padding:18px;margin-bottom:16px}table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:8px;border-bottom:1px solid #eee;text-align:left}button,.btn{background:#0071e3;color:#fff;border:0;padding:8px 16px;border-radius:8px;cursor:pointer;text-decoration:none;font-size:14px}input,textarea,select{width:100%;padding:9px;border:1px solid #ccc;border-radius:8px;margin:4px 0 12px;box-sizing:border-box}label{font-size:13px;color:#555}.ok{color:#248a3d}.fail{color:#d70015}.run{color:#b25000}code{background:#eee;padding:2px 6px;border-radius:4px;word-break:break-all}"
def page(title,body):
    return f"<!doctype html><html lang=zh><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{title}</title><style>{CSS}</style></head><body><header><b>IPA 软件源管理器</b><a href=/>仪表盘</a><a href=/apps>应用</a><a href=/tasks>任务</a><a href=/settings>设置</a><a href=/logout>退出</a></header><main>{body}</main></body></html>"

class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send_html(self,s,code=200):
        b=s.encode(); self.send_response(code); self.send_header("Content-Type","text/html;charset=utf-8")
        self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def redirect(self,url):
        self.send_response(302); self.send_header("Location",url); self.end_headers()
    def authed(self):
        cookie=self.headers.get("Cookie","")
        m=re.search(r"session=([a-f0-9]+)",cookie)
        return m and m.group(1) in SESSIONS
    def body(self):
        n=int(self.headers.get("Content-Length",0)); return urllib.parse.parse_qs(self.rfile.read(n).decode())
    def do_GET(self):
        u=urllib.parse.urlparse(self.path); path=u.path; q=urllib.parse.parse_qs(u.query)
        if path=="/appstore.json":
            udids=[u.strip() for u in get_setting("unlock_udids").splitlines() if u.strip()]
            if get_setting("unlock_enabled")=="1" and udids and (q.get("udid") or [""])[0] not in udids:
                locked={"name":get_setting("source_name"),"message":"未解锁:请在软件源地址后加 ?udid=你的UDID","identifier":"ipa-source-manager","apps":[]}
                data=json.dumps(locked,ensure_ascii=False).encode()
                self.send_response(200); self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data); return
            data=json.dumps(generate_source(public_base(self)),ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data); return
        if path.startswith("/files/"):
            fn=os.path.basename(urllib.parse.unquote(path[7:])); p=os.path.join(FILES,fn)
            if not os.path.exists(p): self.send_html("not found",404); return
            self.send_response(200); self.send_header("Content-Type","application/octet-stream")
            self.send_header("Content-Disposition",f"attachment;filename={fn}")
            self.send_header("Content-Length",str(os.path.getsize(p))); self.end_headers()
            with open(p,"rb") as f: shutil.copyfileobj(f,self.wfile,1024*1024)
            return
        if path=="/login":
            self.send_html(f"<!doctype html><meta charset=utf-8><style>{CSS}</style><main><div class=card style='max-width:360px;margin:80px auto'><h3>登录后台</h3>{'<p style=color:#d70015>密码错误</p>' if 'err=1' in self.path else ''}<form method=post><label>密码</label><input type=password name=password><button style='width:100%'>登录</button></form></div></main>"); return
        if not self.authed(): self.redirect("/login"); return
        if path=="/logout":
            m=re.search(r"session=([a-f0-9]+)",self.headers.get("Cookie",""))
            if m: SESSIONS.discard(m.group(1))
            self.redirect("/login"); return
        if path=="/":
            c=db()
            n=c.execute("SELECT COUNT(*) c FROM entries").fetchone()["c"]
            t=c.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 8").fetchall()
            logs=c.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 15").fetchall(); c.close()
            base=public_base(self)
            rows="".join(f"<tr><td>{html.escape(r['name'])}</td><td>{r['version']}</td><td class='{'ok' if r['status']=='done' else 'fail' if r['status']=='failed' else 'run'}'>{r['status']}</td><td>{html.escape(r['msg'] or '')}</td></tr>" for r in t)
            lg="<br>".join(f"{r['ts']} {html.escape(r['msg'])}" for r in logs)
            self.send_html(page("仪表盘",f"""<div class=card><h3>软件源地址</h3><code>{base}/appstore.json</code><p>已处理应用 {n} 个 · 存储 {get_setting('storage')} · 定时同步 {'开 '+get_setting('schedule_time') if get_setting('schedule_enabled')=='1' else '关'}</p>
            <form method=post action=/run-latest style='display:inline'><button>同步最新一天</button></form></div>
            <div class=card><h3>最近任务</h3><table>{rows or '<tr><td>暂无</td></tr>'}</table></div>
            <div class=card><h3>日志</h3><div style='font-size:13px;line-height:1.7'>{lg}</div></div>""")); return
        if path=="/apps":
            kw=(q.get("q") or [""])[0]
            try:
                src=fetch_source(); apps=src["apps"]
                latest=max((a.get("versionDate") or "")[:10] for a in apps)
                show=[a for a in apps if kw.lower() in a["name"].lower()][:50] if kw else [a for a in apps if (a.get("versionDate") or "")[:10]==latest]
                rows=""
                for a in show:
                    rows+=f"""<tr><td>{html.escape(a['name'])}</td><td>{a.get('version','')}</td><td>{round(float(a.get('size') or 0)/1e6,1)}MB</td><td>{(a.get('versionDate') or '')[:10]}</td>
                    <td><form method=post action=/run-one><input type=hidden name=name value="{html.escape(a['name'],quote=True)}"><button>处理</button></form></td></tr>"""
                body=f"""<div class=card><form><input name=q value="{html.escape(kw,quote=True)}" placeholder='搜索应用名,留空显示最新一天({latest})'><button>搜索</button></form>
                <form method=post action=/run-latest style='margin-top:10px'><button>同步最新一天(上限{get_setting('limit')}个)</button></form></div>
                <div class=card><table><tr><th>应用</th><th>版本</th><th>大小</th><th>日期</th><th></th></tr>{rows}</table></div>"""
            except Exception as e: body=f"<div class=card>拉取上游源失败: {html.escape(repr(e))}</div>"
            self.send_html(page("应用",body)); return
        if path=="/tasks":
            c=db(); t=c.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 100").fetchall(); c.close()
            rows="".join(f"<tr><td>{r['id']}</td><td>{html.escape(r['name'])}</td><td>{r['version']}</td><td>{r['status']}</td><td>{html.escape(r['msg'] or '')}</td><td>{r['created']}</td></tr>" for r in t)
            self.send_html(page("任务",f"<div class=card><table><tr><th>#</th><th>应用</th><th>版本</th><th>状态</th><th>说明</th><th>创建</th></tr>{rows}</table></div>")); return
        if path in ("/test-source","/test-openlist"):
            # 先保存表单再测试
            for k in ["source_url","upstream_udid","openlist_url","openlist_token","openlist_path"]:
                if k in form: set_setting(k,form[k][0].strip())
            if path=="/test-source":
                try:
                    src=fetch_source(); n=len(src.get("apps") or [])
                    msg=f"解锁成功:上游源返回 {n} 个应用" if n else f"未解锁或无应用:返回 message={src.get('message','')}"
                except Exception as e: msg=f"测试失败:{e!r:.200}"
            else:
                try:
                    ol=get_setting("openlist_url").rstrip("/"); token=get_setting("openlist_token")
                    req=urllib.request.Request(ol+"/api/fs/list",data=json.dumps({"path":get_setting("openlist_path") or "/","refresh":True}).encode(),method="POST",
                        headers={"Authorization":token,"Content-Type":"application/json"})
                    with urllib.request.urlopen(req,timeout=30) as r: res=json.loads(r.read())
                    msg=f"OpenList 连接成功:目录 {get_setting('openlist_path')} 有 {len((res.get('data') or {}).get('content') or [])} 个文件" if res.get("code")==200 else f"OpenList 返回:{res.get('code')} {res.get('message')}"
                except Exception as e: msg=f"OpenList 测试失败:{e!r:.200}"
            log(msg)
            b=msg.encode(); self.send_response(200); self.send_header("Content-Type","text/plain;charset=utf-8")
            self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b); return
        if path=="/settings":
            g=get_setting
            self.send_html(page("设置",f"""<div class=card><form method=post>
            <h3>软件来源</h3><label>软件来源(上游软件源地址)</label><input name=source_url value="{html.escape(g('source_url'),quote=True)}">
            <label>来源解锁 UDID(上游源需要解锁时填)</label><input name=upstream_udid value="{html.escape(g('upstream_udid'),quote=True)}">
            <button type=button onclick="testBtn('/test-source','src-result')">测试来源是否解锁成功</button> <span id=src-result style='font-size:14px'></span><p></p>
            <h3>同步设置</h3><label>排除软件(一行一个应用名,排除的不自动同步)</label><textarea name=exclude_apps rows=3>{html.escape(g('exclude_apps'))}</textarea>
            <label>移除插件名单(一行一个)</label><textarea name=plugins rows=4>{html.escape(g('plugins'))}</textarea>
            <label>同步范围</label><select name=scope><option value=latest_day {'selected' if g('scope')=='latest_day' else ''}>最新一天</option><option value=manual {'selected' if g('scope')=='manual' else ''}>仅手动</option></select>
            <label>单次同步上限(个)</label><input name=limit value="{g('limit')}">
            <label>定时同步</label><select name=schedule_enabled><option value=0 {'selected' if g('schedule_enabled')=='0' else ''}>关</option><option value=1 {'selected' if g('schedule_enabled')=='1' else ''}>开</option></select>
            <label>定时时间(HH:MM)</label><input name=schedule_time value="{g('schedule_time')}">
            <h3>存储设置</h3><label>存储方式</label><select name=storage><option value=local {'selected' if g('storage')=='local' else ''}>本机存储(演示)</option><option value=openlist {'selected' if g('storage')=='openlist' else ''}>OpenList 网盘(189,302直链)</option></select>
            <label>OpenList 地址</label><input name=openlist_url value="{html.escape(g('openlist_url'),quote=True)}">
            <label>OpenList Token</label><input name=openlist_token value="{html.escape(g('openlist_token'),quote=True)}">
            <div style='font-size:13px;color:#555;margin-bottom:12px'>获取方法:OpenList 后台 → 设置 → 其他 → 令牌(Token),复制粘贴到这里;或服务器执行 <code>openlist admin token --data 数据目录</code></div>
            <button type=button onclick="testBtn('/test-openlist','ol-result')">测试 OpenList 连接</button> <span id=ol-result style='font-size:14px'></span><p></p>
            <label>OpenList 目录</label><input name=openlist_path value="{html.escape(g('openlist_path'),quote=True)}">
            <h3>软件源展示</h3><label>想要部署的软件源地址(如 https://example.com/appstore.json,留空自动)</label><input name=deploy_source_url value="{html.escape(g('deploy_source_url'),quote=True)}">
            <div style='font-size:13px;color:#555;margin-bottom:12px'>解析后实际使用的源地址:<code>{html.escape(public_base(self))}/appstore.json</code>(保存后生效,源 JSON 的 sourceURL 与下载链接都按此生成)</div>
            <label>对外地址(留空自动)</label><input name=public_base value="{html.escape(g('public_base'),quote=True)}">
            <label>解锁 UDID 名单(一行一个,留空不限制;订阅地址加 ?udid=xxx)</label><textarea name=unlock_udids rows=3>{html.escape(g('unlock_udids'))}</textarea>
            <label>软件源图标地址</label><input name=source_icon value="{html.escape(g('source_icon'),quote=True)}" placeholder="https://.../icon.png">
            <label>公告</label><textarea name=announcement rows=2>{html.escape(g('announcement'))}</textarea>
            <label>是否需要解锁(UDID)</label><select name=unlock_enabled><option value=0 {'selected' if g('unlock_enabled')=='0' else ''}>不需要,所有人可订阅</option><option value=1 {'selected' if g('unlock_enabled')=='1' else ''}>需要,名单内 UDID 才解锁</option></select>
            <label>软件源名称</label><input name=source_name value="{html.escape(g('source_name'),quote=True)}">
            <h3>账号</h3><label>新后台密码(留空不改)</label><input type=password name=new_password>
            <button>保存</button></form>
            <script>
            async function testBtn(url,id){{
              const el=document.getElementById(id); el.textContent='测试中…';
              const fd=new FormData(document.querySelector('form'));
              try{{ const r=await fetch(url,{{method:'POST',body:new URLSearchParams(fd)}});
                el.textContent=await r.text();
              }}catch(e){{ el.textContent='测试失败:'+e; }}
            }}
            </script></div>""")); return
        self.send_html("not found",404)
    def do_POST(self):
        u=urllib.parse.urlparse(self.path); path=u.path; form=self.body()
        if path=="/login":
            pw=(form.get("password") or [""])[0]
            if hashlib.sha256(pw.encode()).hexdigest()==get_setting("admin_password_hash"):
                s=secrets.token_hex(16); SESSIONS.add(s)
                self.send_response(302); self.send_header("Location","/")
                self.send_header("Set-Cookie",f"session={s};Path=/;HttpOnly"); self.end_headers()
            else: self.redirect("/login?err=1")
            return
        if not self.authed(): self.redirect("/login"); return
        if path in ("/test-source","/test-openlist"):
            # 先保存表单再测试
            for k in ["source_url","upstream_udid","openlist_url","openlist_token","openlist_path"]:
                if k in form: set_setting(k,form[k][0].strip())
            if path=="/test-source":
                try:
                    src=fetch_source(); n=len(src.get("apps") or [])
                    msg=f"解锁成功:上游源返回 {n} 个应用" if n else f"未解锁或无应用:返回 message={src.get('message','')}"
                except Exception as e: msg=f"测试失败:{e!r:.200}"
            else:
                try:
                    ol=get_setting("openlist_url").rstrip("/"); token=get_setting("openlist_token")
                    req=urllib.request.Request(ol+"/api/fs/list",data=json.dumps({"path":get_setting("openlist_path") or "/","refresh":True}).encode(),method="POST",
                        headers={"Authorization":token,"Content-Type":"application/json"})
                    with urllib.request.urlopen(req,timeout=30) as r: res=json.loads(r.read())
                    msg=f"OpenList 连接成功:目录 {get_setting('openlist_path')} 有 {len((res.get('data') or {}).get('content') or [])} 个文件" if res.get("code")==200 else f"OpenList 返回:{res.get('code')} {res.get('message')}"
                except Exception as e: msg=f"OpenList 测试失败:{e!r:.200}"
            log(msg)
            b=msg.encode(); self.send_response(200); self.send_header("Content-Type","text/plain;charset=utf-8")
            self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b); return
        if path=="/settings":
            for k in ["source_url","plugins","scope","limit","schedule_enabled","schedule_time","storage","openlist_url","openlist_token","openlist_path","public_base","source_name","unlock_udids","deploy_source_url","source_icon","announcement","unlock_enabled","upstream_udid","exclude_apps"]:
                if k in form: set_setting(k,form[k][0].strip())
            if (form.get("new_password") or [""])[0]:
                set_setting("admin_password_hash",hashlib.sha256(form["new_password"][0].encode()).hexdigest())
            log("设置已更新"); self.redirect("/settings"); return
        if path=="/run-latest":
            try:
                latest,n=enqueue_latest(); log(f"已排队 {latest} 共{n}个")
            except Exception as e: log(f"排队失败 {e!r:.200}")
            self.redirect("/tasks"); return
        if path=="/run-one":
            name=(form.get("name") or [""])[0]
            src=fetch_source()
            for a in src["apps"]:
                if a["name"]==name: enqueue(a); break
            self.redirect("/tasks"); return
        self.send_html("not found",404)

if __name__=="__main__":
    init_db()
    threading.Thread(target=worker,daemon=True).start()
    threading.Thread(target=scheduler,daemon=True).start()
    log(f"启动 port={PORT}")
    ThreadingHTTPServer(("127.0.0.1",PORT),H).serve_forever()
