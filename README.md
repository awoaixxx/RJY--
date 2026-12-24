# IPA 软件源管理器 v2

全自动 IPA 软件源同步与分发工具（**零第三方依赖，Python 3.8+**）：

> 多上游软件源抓取 → 下载到本地（多线程 Range 分片 / 断点续传）→ **深度移除插件（或原样搬运）** → 流式上传 **OpenList 多网盘**（302 直链 / 动态 `/dl/` 代理）→ 自动同步应用名称、图标、简介、版本到你自己的 `/appstore` / `/appstore.json`

---

## 一键部署（开箱即用）

### 方式 A：Docker Compose（推荐，可选顺带启动 OpenList）

```bash
git clone https://github.com/awoaixxx/RJY--.git
cd RJY--
cp .env.example .env   # 按需修改 PORT / ADMIN_PASSWORD / TZ
docker compose up -d --build
```

如果还没部署 OpenList，一条命令同时起 RJY + OpenList：

```bash
docker compose --profile openlist up -d --build
```

此时在 RJY 后台的 OpenList 内网 API 地址填 `http://openlist:5244` 即可。

### 方式 B：Ubuntu / Debian 一键安装（systemd）

```bash
git clone https://github.com/awoaixxx/RJY--.git /opt/ipa-source-manager
cd /opt/ipa-source-manager
PORT=8899 HOST=127.0.0.1 ADMIN_PASSWORD='你的强密码' bash install.sh
```

- 默认监听 `127.0.0.1:8899`，配合 [Caddyfile.example](deploy/Caddyfile.example) 即可自动 HTTPS 并启用 `zstd`/`gzip` 压缩。
- 日常更新（自动备份最近 7 份 `data/app.db` → `git pull` → 重启服务）：

```bash
bash /opt/ipa-source-manager/scripts/update.sh
```

### 环境变量

参考 [.env.example](.env.example)：

- `HOST`：监听地址（Docker 默认 `0.0.0.0`，systemd 默认 `127.0.0.1`）
- `PORT`：监听端口（默认 `8899`）
- `ADMIN_PASSWORD`：首次创建数据库时的管理员密码（默认 `admin123`，登录后请立即修改）
- `DEFAULT_UPSTREAM_UDID`：可选，默认上游解锁 UDID（不在代码中硬编码任何个人 UDID）
- `TZ`：时区（默认 `Asia/Shanghai`，影响每日定时同步时间）

---

## OpenList 配置教程（189 / 115 / 夸克 / 阿里 / OneDrive / R2 通用）

> **懒人一键方案**：登录 RJY 后台 → **设置 → OpenList** → 若未检测到本机 OpenList，直接点 **「一键安装并启动 OpenList（自动开启 302 配置）」**。后台会自动下载官方 Linux 二进制（`amd64`/`arm64`）到 `data/openlist/`（无需 `sudo`），自动生成密码、提取 Token、开启「动态 `/dl/` 302 代理」并设好重启自启；你只需点开 OpenList 添加网盘，回到后台即可**自动轮询扫描挂载目录**，若某个存储未关「Web 代理」或不是「302 重定向」，还支持**一键优化为 302**。

1. **挂载网盘：关闭代理 + 开启 302 重定向**
   - 进入 OpenList 后台 → **存储** → 添加或编辑你的网盘。
   - **Web 代理**：关闭（`off`）。
   - **WebDAV 策略**：选择 **302 重定向**。
   - 这样客户端下载 IPA 时会直接 302 跳转到网盘 CDN，**不消耗你的服务器流量**。
2. **记下挂载路径前缀**
   - 比如天翼云盘挂载在 `/189`、115 在 `/115`、夸克在 `/quark`、R2 在 `/r2`。
   - RJY 后台里的「默认上传目录」**必须包含挂载前缀**（例如 `/189/ipa-pipeline`，不能只填 `/ipa-pipeline`）。
   - 填好地址和 Token 后，可直接点输入框旁的 **「读取挂载目录」** 一键选择。
3. **获取 OpenList 管理 Token**
   - 方式一：OpenList 后台 → **设置 → 其他 → 令牌**。
   - 方式二：服务器执行 `openlist admin token --data 数据目录`。
4. **选择直链模式（影响 `guest` 与签名设置）**
   - **动态 `/dl/<token>` 302 代理（强烈推荐）**：每次下载由后台实时向 OpenList 获取最新 `raw_url` / 带签名 `/d/` 并直接返回 HTTP 302。**无需启用 OpenList `guest` 账号**，也不怕全局签名/直链过期，且支持 UDID 校验。
   - **OpenList `/d/` 302 直链**：需在 OpenList 关闭强制登录或启用 `guest`（仅勾选查看/下载），并建议填好「对外下载域名」。
   - **网盘 `raw_url`**：仅适合长期有效的 S3 / R2 等对象存储。
5. **网盘兼容性说明**
   - 天翼云盘（189）上传后 OpenList 偶尔返回 HTTP 500（时间解析 Bug），RJY 会自动执行 `/api/fs/list` + `/api/fs/get` 双重校验重试确认上传结果。
   - 上传文件名会自动转为纯 ASCII，避免各网盘编码问题。

---

## 首次部署 3 步使用清单

1. **修改密码**：登录后台 → **设置 → 后台账号**（密码支持连续失败 5 次锁定 IP 60 秒防爆破）。
2. **配置并自检 OpenList**：**设置 → OpenList** → 填入地址与 Token → 点 **「读取挂载目录」** 选盘 → 点 **「全链路自检」**（上传 → 校验 → 302 探测 → 自动清理）。
3. **添加上游源并同步**：**上游源 → 新增上游源** → 直接粘贴链接（或 `名称 | 链接`）→ 点 **「测试解锁与拉取」** → 保存后点击同步，或在设置中开启定时自动同步。

---

## 项目结构

```text
RJY--/
├── app.py                     # 启动入口（python3 app.py）
├── Dockerfile                 # 轻量零依赖镜像（python:3.12-slim + tzdata）
├── docker-compose.yml         # 一键编排（含可选 --profile openlist）
├── install.sh                 # Ubuntu / Debian 一键 systemd 部署脚本
├── .env.example               # 环境变量模板
├── deploy/Caddyfile.example   # Caddy 自动 HTTPS + zstd/gzip 反代示例
├── scripts/update.sh          # 自动备份 SQLite + 拉取更新 + 重启
├── rjy/
│   ├── config.py              # 路径、默认配置、插件预设与通用工具
│   ├── db.py                  # SQLite WAL、v1→v2 迁移与 app_id_map 缓存表
│   ├── security.py            # 加盐 PBKDF2-SHA256、持久化会话与登录防爆破
│   ├── ipa_cleaner.py         # 深度插件移除引擎与在线插件扫描体检
│   ├── openlist.py            # OpenList 多网盘流式上传、双重容错校验与 302 直链
│   ├── source_sync.py         # 多上游源抓取、gzip/磁盘 SWR 缓存与规范化缓存
│   ├── pipeline.py            # 多线程 Range/断点续传下载、体积/磁盘保护、队列与调度
│   ├── ui.py                  # 管理后台 UI（含 OpenList 挂载目录读取与内置教程）
│   └── server.py              # HTTP 服务、/appstore、/dl/<token> 302、/s/ 与 API
└── tests/
    └── test_pipeline.py       # 自动化测试套件
```

## 核心能力

- **多上游源与增量自动化**：独立配置解锁 UDID、深度移除 / 原样搬运、同步范围、单次上限、专属目录、额外插件规则与排除/强制原样搬运名单；支持每日或固定间隔定时同步与 Webhook 通知。
- **深度插件移除引擎**：支持精确名、通配符与路径规则；清理 `.dylib`/`.so`/`.framework`/`.bundle`、同名 `.plist`（保护 `Info.plist`）、空注入目录、全包 Mach-O 加载命令与失效 `LC_RPATH`（不误碰 `LC_DYLD_INFO_ONLY`）；按需清理 `_CodeSignature/`；**强制原样搬运**优先级高于深度移除。
- **高速稳定下载**：支持 `HEAD` 探测、多线程 HTTP Range 分片并发下载（失败自动回退单线程断点续传 `.part`）、单包体积上限与 `shutil.disk_usage` 磁盘剩余空间保护。
- **融合 CF `source-extract`**：兼容 `app.iosxin.top/appstore` 格式，内置 gzip/deflate、SWR + Singleflight + 磁盘缓存、规范化列表内存缓存、`app_id_map` 持久化 Bundle ID 映射；提供 `/appstore`、`/appstore.json`（CORS）、`/s/<12位hex>` 短链 302、`/extract` 提取页与 `?api=1` / `?format=json` / `?refresh=1`。

## 运行测试

```bash
python3 tests/test_pipeline.py
```
