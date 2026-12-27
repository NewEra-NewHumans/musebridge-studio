# MuseBridge Studio 阶段 0：原项目完整功能清单

> 审计对象：https://github.com/czg86389-hub/muse2api
> 基线：`main` 分支，Commit `05343edb9cc556b00d2018c1ad539d434cac4ec6`（2026-12-25），`version.json` 版本 1.6.20，MIT 许可证。
> 方法：静态纯文本阅读全部 112 个文件（app.py 约 3872 行、engine.py 约 3158 行、store.py、cdp.py、config.py、proxy.py、generation_timing.py、thumbnails.py、admin.html、web/、extension/、tests/ 54 个、deploy/、tools/、Docker 文件）。未运行任何上游代码，未修改 upstream，未伪造测试结果。
> 重要前提：核心不是调用 Muse 官方 API，而是注入账号 Cookie、用无头 Chromium（CDP）驱动 muse.ai 网页：填提示词/附素材→点发送→轮询 DOM 等附件→页面内 fetch blob 或下载兜底→落盘。全部能力强依赖上游前端 DOM 选择器与中英文文案正则，上游改版即可能失效。

## 28 项功能逐项确认

| # | 功能 | 状态 | 实现位置 | 接口/入口 | 限制与说明 |
|---|---|---|---|---|---|
| 1 | AI 对话 | 已实现 | app.py `chat_completions`；engine.py `chat_stream/chat`（约2660行） | `POST /v1/chat/completions` | 无状态：历史拼成一段 prompt；模型别名只映射能力不决定路由；temperature/max_tokens 基本不下发；usage 默认 0，可开字符粗估；支持图片输入（image_url 真实上传） |
| 2 | SSE 流式输出 | 已实现 | app.py `StreamingResponse`+`safe_chat_stream`；engine 60ms 轮询气泡文本 diff | 三协议 stream=true | 非 token 级；`_pace_text` 2字/12ms 切分模拟打字机；无心跳；流中错误以 error 事件返回且不发 `[DONE]`（Chat） |
| 3 | Responses API | 部分实现 | app.py `responses_api`（约2380行） | `POST /v1/responses` | 文本+input_image 子集；事件序 created→output_item.added→content_part.added→output_text.delta→done→completed；无结构化 tool_calls；store/tools 基本不生效 |
| 4 | Anthropic Messages API | 部分实现 | app.py `anthropic_messages`（约2515行） | `POST /v1/messages` | 纯文本子集；x-api-key 或 Bearer；tool_use/tool_result 扁平化；不支持图片块；固定 end_turn；错误仍 OpenAI 风格（待确认） |
| 5 | 文生图 | 已实现 | app.py `images_generations/create_image_task`；engine `generate(expect="image")` | `POST /v1/images/generations`、`/v1/images/tasks` | 同步/异步；url/b64_json；n 参数未见多图循环实际单图（待确认）；缩略图长边<1000 时试查看器原图，失败退回缩略图可能交付低清图 |
| 6 | 图生图 | 已实现 | app.py `images_edits`；engine 参考素材管线 | `POST /v1/images/edits`（JSON/multipart） | 无 prompt 用默认提示词；支持 async |
| 7 | 多参考图 | 已实现 | engine `_attach_images/_normalize_image/_fit_images_to_inline_budget`；app `_reference_list/_prepare_reference_images` | images/videos/audios/files 数组 | 合计最多 10 个、单个 ≤40MiB、总 ≤100MiB；参考视频 ≤120s；图片受 8MiB 内联预算约束预压缩到 7MiB（需 ffmpeg）；类型白名单图/视频/音频/pdf/doc/docx；顺序与 @ImageN 对照标记 |
| 8 | 文生视频 | 已实现 | app.py `create_video`；engine `generate(expect="video")` | `POST /v1/videos`、`/v1/videos/generations` | 恒异步；时长 4–30s（钳制）、6 种画幅；engine 无结构化时长/比例参数，靠 app 拼 prompt；严格模态校验封面不冒充视频；内置通道选项自动点击≤3次 |
| 9 | 图生视频 | 已实现 | 同上+参考素材 | 同上 | 首帧语义靠 prompt 对照标记 |
| 10 | 视频编辑 | 提示词层实现 | app.py `video_mode=edit`、`build_video_prompt`；engine 无独立入口 | `POST /v1/videos` 带 video_mode=edit | 参考视频排首位+编辑指令；不是独立模型接口，效果取决于上游理解，不可宣称结构化编辑 |
| 11 | 视频续拍 | 提示词层实现 | app.py `video_mode=extend`；engine 无尾帧提取/续拍状态 | `POST /v1/videos` 带 video_mode=extend | 同上；长视频>20s 有分段拼接规范文案 |
| 12 | 多账号池 | 已实现 | store.py `Store`（JSON）；app.py `/admin/accounts` CRUD | 管理后台账号池页签 | 单条/批量导入（标签\|cookie串）、启用/禁用、改名、更新 Cookie、删除；核心 Cookie 仅 hatch_sess；Cookie/代理密码明文 JSON 落盘（见 SECURITY_AUDIT） |
| 13 | 账号轮询 | 已实现 | store `pick_account`；app `AccountPoolManager` | 内部调度 | 健康优先、LRU、24h 视频数、use_count 排序；视频跳过 ok=False 与冷却账号；粘性/指定/排除/避代理策略 |
| 14 | 并发管理 | 已实现 | app `ConcurrencyLock`（信号量，代码默认 8）+同账号互斥+排队预算 | `MUSE2API_CONCURRENCY`、`/admin/generation-queue` | 排队与生成分开计时，queue_timeout 默认 3600s；图片未结束任务≥8 返回 429；视频过载双账号竞速 hedge；每线程独立 BrowserContext+下载目录+代理 relay |
| 15 | 账号健康检查 | 已实现 | app `/admin/accounts/{aid}/test`、保活守护 `_keepalive_loop`；engine `refresh/renew_session_http` | 测试/保活/readyz | 真开 muse.ai 校验；One-Tap 免密续签+/api/session 保活+VM wake；每 15 分钟巡检临期账号；401 判失效、403 不判 |
| 16 | 额度管理 | 已实现 | engine `quota()` 读 Settings Usage 面板；store 冷却账本；app `/quota`、`/clear-cooldown` | 查额度/解除冷却 | 解析 plan/周已用%/周重置/额外 tokens（英/简/繁）；视频冷却四类（周额度至重置、普通递增1/2/4/6h、地区12h、超时20min起）；全池冷却预检 503 |
| 17 | 代理管理 | 已实现 | proxy.py `HTTPProxyRelay/normalize_server`；app 代理 PATCH/测试 | 每账号代理 | 仅 http/socks5/socks5h；凭据分离存储、对外不回密码；本地 relay 注入认证、失败绝不回退直连；测试取出口 IP+验会话；忙时改代理 409；不支持 https 代理/socks4/PAC/系统代理 |
| 18 | 浏览器自动化 | 已实现 | engine.py+cdp.py（约90行极简 CDP 客户端） | 内部 | headless Chromium、CDP WebSocket、Runtime.evaluate 注入 JS、Input 真实输入、DOM.setFileInputFiles 上传；无指纹伪装/反检测；`--no-sandbox --remote-allow-origins=*`（安全风险） |
| 19 | 会话管理 | 部分实现 | store Cookie 清洗/续签窗口；engine `reset_thread` 网页线程复用 | 导入/更新 Cookie、续签 | API 层无状态、无对话历史持久化、无 thread id 列表；网页线程气泡<24 且健康才复用；瞬时握手 Cookie 导入时剔除 |
| 20 | 媒体保存 | 已实现 | engine 落盘 `data/media/<uuid>.<ext>`；app `/v1/media/{name}`、`/admin/media` | 媒体直链/媒体库 | 页面 fetch blob 主路+下载目录认领兜底+哈希排除参考素材；public_base 绝对 URL；保留天数清理、临时下载 TTL；媒体直链无鉴权 |
| 21 | 媒体缩略图 | 已实现 | thumbnails.py；app `/v1/media/{name}/thumbnail` | 缩略图接口 | ffmpeg 按需生成 JPEG ≤480×300、缓存按源版本失效、并发信号量 2；无 ffmpeg 时 503 不冒充；图片无缩略图直接原图 |
| 22 | 异步任务 | 已实现 | app 图片 tasks/视频任务；store tasks JSON；generation_timing.py | 任务创建/轮询/列表/删除 | 图片幂等键（同键同输入返回原任务、不同输入 409）；任务持久化；重启把 queued/processing 标记 failed 不自动重跑；UI 只看最近 200 条 |
| 23 | 任务重试 | 已实现 | app `_run_generation_locked`+engine 异常分类 | 内部 | 普通失败最多 2 次；额度/地区换号至 QUOTA_RETRIES=4；送达未确认换号避同代理；过载 BUSY_RETRIES=3 暂停重试；拒答/附件拒绝不重试；已产出流式不重试 |
| 24 | 管理后台 | 已实现 | web/ 源文件→tools/build_admin.py 内联→admin.html 单文件；app `/`、`/admin`、`/admin/*` | 7 页签：账号池/获取Cookie/任务/媒体/接口测试/接入文档/系统设置 | 页面本身无鉴权靠填 key；中英切换（中文源语言+词典/DOM 观察者）；8 秒自动刷新；Playground 只有文生图/文生视频无对话/参考图测试；设置项很少 |
| 25 | 浏览器扩展 | 已实现 | extension/ MV3 v1.0.3 popup.js；app `/admin/extension` 打包下载 | 扩展导入 Cookie | 按窗口选 Cookie 存储区、只读会话 URL、校验 hatch_sess、POST /admin/accounts；host 权限全网通配；无自动更新需手动升级；另有油猴脚本 v1.1.2 与 get_muse_cookie.py 两种导入方式 |
| 26 | Windows 部署 | 部分实现 | deploy/windows/muse2api.bat+ps1；config Windows Chrome/Edge 路径探测 | 菜单启停/状态/日志 | 需自备 Python 3.10+/venv/Chrome 或 Edge、git clone；无安装包、无服务化/开机自启；pythonw 无黑窗、进程归属判定防误杀；server.log 无轮转；打开管理页 URL 带 ?key= |
| 27 | 更新管理 | 已实现（服务器模式） | app `/admin/update/check`（无鉴权）、`/admin/update/upgrade`、`/admin/repo/push`；web/js/updater.js | 检查/一键升级 | 钉远端完整 SHA、git checkout -f 或 tarball 覆盖、保留 .env 与 data/、任务活跃拒绝、托管部署拒绝；无签名校验、无回滚；重启靠 os._exit+外部守护；桌面版须换签名安装包更新 |
| 28 | 日志系统 | 部分实现 | app logging（stdout INFO）+uvicorn 访问日志；Windows server.log；chromium.log | 无日志查询 API | 无轮转、无结构化/脱敏框架（靠手工截断）；debug-*.json 诊断落盘可能含会话 URL 片段；状态经 status/tasks/keepalive 接口暴露 |

## 额外确认的功能与工具

- 模型列表 `GET /v1/models`：muse-spark/muse-image/muse-video 及 2.0 别名，大量别名映射三条能力。
- 工具调用：`MUSE2API_TOOL_PROTOCOL=1` 时提示词注入+JSON 解析为 tool_calls，默认关。
- tools/：build_admin.py（构建后台）、get_muse_cookie.py（本机登录提取 Cookie）、mailtm_otp.py（临时邮箱收 OTP，合规风险最高）、muse2api_cookie_importer.user.js（油猴导入）、verify_engine_selectors.py（开发诊断）、build_contributors_svg.py（与软件无关）。
- 部署：Docker Compose（推荐）、Ubuntu systemd+nginx、Windows 裸机脚本。无 macOS 部署脚本。

## 文档与代码不一致（审计发现）

- 并发默认：代码 8 vs .env.example/README 表格 2。
- host 默认：config/.env.example/Docker/systemd 0.0.0.0 vs README 表格/Windows 脚本 127.0.0.1。
- FastAPI version 写死 1.6.12 vs version.json 1.6.20。
- `MUSE2API_CORS_ORIGINS` 配置未生效，实际 CORS 全开 `*`。
- README 警告勿用 `?key=`，Windows 脚本仍自动拼 `?key=` 打开管理页。
- Playground 页签标注 `/v1/images/generations` 实际调用 `/v1/images/tasks`。
- data/accounts.example.json schema 与现行账号模型漂移。

## 阶段 0 结论

原项目功能完整度高，28 项中 20 项已实现、6 项部分/提示词层实现（Responses、Anthropic、视频编辑、视频续拍、会话管理、Windows 部署、日志系统按口径计）、无整项缺失。二次开发原则：不删功能、不随意重写 engine.py、不破坏 CDP 通信、不删扩展、不以模拟数据替代真实功能、改数据库前备份、Cookie/Token/密码不进日志、保留 MIT 许可证与版权声明。改造计划见 ARCHITECTURE_AUDIT.md。
