# IPA 软件源管理器 v2

全自动 IPA 软件源同步与分发工具（**零第三方依赖，Python 3.8+**）：

> 多上游软件源抓取 → 下载到本地 → **深度移除插件（或原样搬运）** → 流式上传 **OpenList 多网盘**（302 直链 / 动态 `/dl/` 代理）→ 自动同步应用名称、图标、简介、版本到你自己的 `appstore.json`

## 项目结构

```text
RJY--/
├── app.py                  # 启动入口（python3 app.py）
├── rjy/
│   ├── config.py           # 路径、默认配置、插件预设与通用工具
│   ├── db.py               # SQLite WAL 数据库与 v1 → v2 平滑迁移
│   ├── security.py         # 加盐 PBKDF2-SHA256 密码与持久化会话
│   ├── ipa_cleaner.py      # 深度插件移除引擎与在线插件扫描体检
│   ├── openlist.py         # OpenList 多网盘流式上传、双重容错校验、302 直链解析与全链路自检
│   ├── source_sync.py      # 多上游源抓取、AltStore/ESign/Feather 格式标准化、增量对比与源 JSON 生成
│   ├── pipeline.py         # SQLite 持久化队列、自动重试、旧版本清理、Webhook 与定时调度
│   ├── ui.py               # 现代化响应式管理后台（仪表盘 / 上游源 / 应用库 / 任务 / 设置）
│   └── server.py           # HTTP 服务、/appstore.json、动态 /dl/<token> 302 代理、Range 下载与 API
└── tests/
    └── test_pipeline.py    # 自动化测试套件
```

## 快速运行

```bash
python3 app.py
```

环境变量（均可选）：

- `HOST`：监听地址（默认 `127.0.0.1`）
- `PORT`：监听端口（默认 `8899`）
- `ADMIN_PASSWORD`：首次初始化管理员密码（默认 `admin123`，登录后请及时修改）

## 核心能力

### 1. 多上游源与增量自动化
- 支持配置多个上游软件源，每个源可独立设置解锁 UDID、处理模式（深度移除 / 原样搬运）、同步范围（增量新版本 / 最新一天 / 仅手动）、单次上限、OpenList 专属子目录、额外插件规则与排除名单。
- 自动兼容扁平字段与 `versions[]` 嵌套格式，完整保留名称、简介、图标、版本说明、配色、截图等元信息；已收录同版本自动跳过。
- 支持**每日定时**或**固定小时间隔**自动同步，支持任务失败自动重试与可选 Webhook 通知。
- 从 v1 升级时自动平滑迁移原有 `settings`、`entries`、`tasks` 与历史 SHA-256 密码。

### 2. 深度插件移除引擎（可选原样搬运）
- 支持精确名、通配符（如 `*inject*.dylib`）与路径规则，内置常见注入框架预设一键加入。
- **深度清理流程**：
  1. 删除命中的 `*.dylib` / `*.so` / 整个 `.framework` / `.bundle` 目录；
  2. 可选同步清理同名 `.plist` 过滤配置（保护 `Info.plist`）；
  3. 可选删除移除后变空的注入目录（如 `Dylibs/`、`Tweaks/`、`DynamicLibraries/`）；
  4. 全包所有 Mach-O（64-bit / 32-bit / FAT，含主程序、dylib、framework、appex）深度清理 `LC_LOAD_DYLIB` / `LC_LOAD_WEAK_DYLIB` / `LC_REEXPORT_DYLIB` / `LC_LAZY_LOAD_DYLIB` / `LC_LOAD_UPWARD_DYLIB`、悬空引用及失效注入 `LC_RPATH`（绝不误碰 `LC_DYLD_INFO_ONLY`）；
  5. 仅在实际发生修改时清理失效 `_CodeSignature/`；**原样搬运模式**绝不修改任何文件或签名。
- 提供**在线插件体检扫描**与任务级**详细清理报告**。

### 3. OpenList 多网盘 302 直链适配
- 流式 PUT 上传（1MB 分块，低内存占用），自动创建目标子目录，文件名统一转为纯 ASCII 兼容 189 / 115 / 夸克 / 阿里 / OneDrive / R2 等各种网盘。
- 上传后一律执行 `/api/fs/list` + `/api/fs/get` **双重容错重试校验**（兼容 189 上传成功后 OpenList 返回 HTTP 500 时间解析错误与部分网盘的索引延迟）。
- 提供 3 种直链策略：
  - **动态 `/dl/<token>` 302 代理（推荐）**：客户端请求时实时调用 OpenList 获取最新 `raw_url` 或带签名的 `/d/` 地址并直接返回 HTTP 302，**流量不经过本机**，彻底解决多网盘直链过期与签名校验问题，且支持 UDID 防盗链。
  - **OpenList `/d/` 302 直链**：支持独立设置对外下载域名与内网 API 地址分离。
  - **网盘 `raw_url`**：适合长期有效的 S3 / R2 等对象存储。
- 内置**全链路自检**（列目录 → 测试小文件上传 → 校验 → 检查 `raw_url`/`sign` → 探测 `/d/` 302 → 自动删除测试文件）。
- 新版上传成功后可自动调用 `/api/fs/remove` 清理网盘旧版本。

### 4. 融合 CF `source-extract`（兼容 `app.iosxin.top/appstore` 格式）
- **请求与容错**：采用 `CFNetwork/1492.0.1 Darwin/23.3.0` UA；容错解析带前导/尾随文本或单对象的 JSON；自动过滤 `type=0` 公告与 `nsk-sign://` 非安装包条目。
- **自动补齐缺失 Bundle ID**：先从下载 URL 文件名提取（如 `app_5.2.8_com.demo.app.ipa`），下载后再读取 `Payload/*.app/Info.plist`（支持二进制与 XML plist）获取真实 `CFBundleIdentifier`。
- **SWR + Singleflight 缓存**：5 分钟新鲜命中、5~30 分钟先秒回再后台静默刷新，并发回源自动合并，支持 `?refresh=1` 强制穿透。
- **新增兼容路由**：
  - `/appstore` 与 `/appstore.json`：同时输出兼容全能签/轻松签（`sourceicon` / `type` / `lock` / `payURL` / `unlockURL`）与 AltStore/Feather 的软件源 JSON（支持 CORS 与 `?udid=`）。
  - `/s/<12位hex>`：与 CF Worker 一致的 SHA-256 前 12 位短链 302 跳转。
  - `/extract`：轻量移动端提取页（支持 `localStorage` 秒开、分类/升降序/关键词检索、分页与一键加入同步队列），默认需登录，可在设置中开启公开；配套 `/extract?api=1` 与 `/extract?format=json`。
- **环境变量**：支持 `DEFAULT_UPSTREAM_UDID` 提供默认上游解锁 UDID（不在代码中硬编码任何个人 UDID）。

## 运行测试

```bash
python3 tests/test_pipeline.py
```
