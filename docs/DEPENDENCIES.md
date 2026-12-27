# MuseBridge Studio 阶段 0：依赖审计

> 基线：czg86389-hub/muse2api main @ 05343edb，version.json 1.6.20。静态审计，未运行、未安装。

## Python 版本

- README 称 Python 3.10+；Dockerfile 用 python:3.11-slim-bookworm。
- 代码语法（`from __future__ import annotations`、`X | None`、内置泛型）与 3.10+ 一致；无 pyproject/setup.py 声明 requires-python。
- 桌面版建议：锁定 3.11 或 3.12 嵌入式运行时打包并实测，不依赖用户自备 Python。

## pip 依赖（requirements.txt 全部，仅下限、无上限、无哈希锁定）

| 包 | 约束 | 用途 |
|---|---|---|
| fastapi | >=0.115 | HTTP API/路由/校验 |
| uvicorn[standard] | >=0.32 | ASGI 服务器 |
| pydantic | >=2.9 | 请求模型/队列设置 |
| requests | >=2.32 | 保活/续签/额度/代理测试 HTTP |
| websocket-client | >=1.8 | CDP WebSocket |
| python-multipart | >=0.0.9 | 图片 edits multipart 上传 |

风险：无上限与哈希锁定，构建不可复现、供应链漂移。桌面版应锁定确切版本+哈希，升级走安全审核流程（大版本升级先给方案由用户决定）。

## 系统依赖（非 pip）

| 依赖 | 用途 | 原项目来源 | 桌面版计划 |
|---|---|---|---|
| Chromium/Chrome/Edge | CDP 驱动 muse.ai | Docker apt chromium；Windows 用户自备 Chrome/Edge；config 自动探测（含 Windows 固定路径、macOS Chrome） | 决定内置 Chromium（体积/更新/许可）或发现本机 Chrome/Edge（注册表/Program Files）；处理版本漂移与 profile 冲突 |
| ffmpeg | 参考图预压缩、视频缩略图 | Docker apt；Windows 需 PATH 自备 | 内置 ffmpeg（注意 LGPL/GPL 构建许可）并绝对路径调用；缺失时功能静默降级须改为界面明示 |
| 中文字体 | Docker 页面渲染 | fonts-wqy-zenhei、fonts-freefont-ttf | Windows 系统字体即可，验证 YaHei 栈 |
| git | 更新检查/升级/repo push | Docker apt；裸机自备 | 桌面版更新改签名安装包后可移除 git 依赖；repo push 为维护者功能不进用户版 |
| curl/procps/tini/ca-certificates | Docker 运维 | Dockerfile | 桌面版不需要 |
| Node.js | 仅 2 个 .mjs 测试 | 测试环境 | 不进正式包 |

## 前端/扩展依赖

- 管理后台：原生 HTML/CSS/JS 零框架零 Node 构建，web/ 经 tools/build_admin.py 内联为 admin.html。适合嵌入 WebView2 壳复用。
- 扩展：Manifest V3，无第三方库；_locales zh_CN/en。
- 油猴脚本：依赖 Tampermonkey GM_cookie/GM 存储 API。

## 配置清单（config.py，环境变量）

机制：读 $MUSE2API_HOME/.env 或项目根 .env，不覆盖系统环境（MUSE2API_KEY 空值例外）；整数配置写非数字会在导入时崩溃（待确认）。

| 环境变量 | 默认 | 说明 |
|---|---|---|
| MUSE2API_HOME | config.py 目录 | 数据与 .env 根 |
| MUSE2API_HOST | 0.0.0.0 | 与 README/Windows 脚本 127.0.0.1 不一致，桌面版改默认 127.0.0.1 |
| MUSE2API_PORT | 18610 | HTTP 端口 |
| MUSE2API_CHROMIUM | 自动探测 | 浏览器路径 |
| MUSE2API_CDP_PORT | 19210 | CDP 端口，桌面版应随机空闲端口 |
| MUSE2API_HOME_DIR | ~ | 浏览器 HOME |
| MUSE2API_EXTRA_PATH | /snap/bin | PATH 补充（Linux 取向） |
| MUSE2API_SITE | https://muse.ai/ | 上游站点 |
| MUSE2API_LOGIN_WAIT | 60 | 登录等待秒 |
| MUSE2API_PROFILE_ROOT | ~/muse2api-profiles | 浏览器 profile 根，桌面版改 %LOCALAPPDATA% |
| MUSE2API_KEY | 空（启动自动生成） | 管理与 API 共用 key |
| MUSE2API_PUBLIC_BASE | 空 | 对外绝对 URL 前缀 |
| MUSE2API_CORS_ORIGINS | muse.ai 两域名 | 实际未生效（CORS 全开 *） |
| MUSE2API_IMAGE_TIMEOUT | 240 | 生图预算秒 |
| MUSE2API_VIDEO_TIMEOUT | 600 | 生视频基准秒 |
| MUSE2API_CHAT_TIMEOUT | 300 | 对话超时秒 |
| MUSE2API_CONCURRENCY | 8（代码） | 与 .env.example/README 的 2 不一致 |
| MUSE2API_REF_IMAGE_LOCAL_FILES | 0 | 允许参考素材读本地文件（开启=任意文件读取面） |
| MUSE2API_REF_IMAGE_PRIVATE_FETCH | 0 | 允许私网抓取（开启=SSRF 防护关闭） |
| MUSE2API_TOOL_PROTOCOL | 0 | 工具调用提示词适配 |
| MUSE2API_ESTIMATE_USAGE | 0 | usage 粗估 |
| MUSE2API_KEEPALIVE_DISABLED_ACCOUNTS | 0 | 禁用账号也保活 |
| MUSE2API_DOWNLOAD_TEMP_TTL | 7200 | 临时下载保留秒 |
| MUSE2API_MEDIA_RETENTION_DAYS | 0=永久 | 媒体清理天数 |

app.py 额外直读：MUSE2API_BUSY_RETRIES=3、QUOTA_RETRIES=4、DELIVERY_RETRIES=1、BUSY_RETRY_DELAY=20、BUSY_RETRY_MIN_REMAINING=180、VIDEO_HEDGE=1、VIDEO_HEDGE_WINDOW=1200、VIDEO_HEDGE_LEASE_TIMEOUT=5、REPOSITORY、REPO_REF、MANAGED_DEPLOYMENT、BUILD_SHA、DOCKER、GITHUB_TOKEN 及 GitHub 代理/加速前缀一组。

数据路径：data/accounts.json、data/tasks.json、data/media/、data/downloads/、data/thumbnails/、data/generation-queue.json、data/.installed_sha、Docker 时 data/muse2api.key、data/chromium.log、debug-*.json。

## 许可证

- 原项目 MIT，Copyright (c) 2026 MUSE2API Authors：可使用/复制/修改/分发/再许可/销售，须保留版权与许可声明，无担保。
- 二次开发必须保留 LICENSE 与版权声明；新增代码可另行授权但不得移除原声明。
- 待核：内置 Chromium（BSD 类）、ffmpeg（LGPL/GPL 构建选择）、字体许可，桌面分发前逐项确认。
