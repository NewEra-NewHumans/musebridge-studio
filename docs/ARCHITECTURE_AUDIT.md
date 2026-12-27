# MuseBridge Studio 阶段 0：架构审计与改造计划

> 基线：czg86389-hub/muse2api main @ 05343edb，version.json 1.6.20，112 个文件。静态审计，未运行、未修改 upstream。
> 本阶段只输出审计与计划，等待下一阶段指令，不重构、不改核心业务代码。

## 现有架构

```
客户端（OpenAI/Anthropic 兼容 SDK、浏览器管理页、扩展）
        │ HTTP/SSE（默认 18610）
┌───────▼────────────────────────────────────────────┐
│ app.py（约3872行）FastAPI                          │
│  路由三协议+图片/视频/媒体/管理/更新                │
│  ConcurrencyLock 信号量 + AccountPoolManager 租约   │
│  _run_generation 分类重试/换号/hedge 竞速           │
│  _keepalive_loop 守护（15min 保活/查更新/清理）     │
├──────────────┬──────────────┬──────────────────────┤
│ engine.py    │ store.py     │ proxy.py             │
│ 约3158行巨类 │ JSON 账号/任务│ HTTP/SOCKS5 relay   │
│ 网页自动化   │ 轮询/冷却账本 │ 每账号本地 relay     │
│ 保活/额度    │ 全局 RLock   │ fail-closed 不回退   │
├──────────────┴──────────────┴──────────────────────┤
│ cdp.py 极简 CDP 客户端 │ thumbnails.py ffmpeg 缩略图│
│ generation_timing.py 队列设置/任务计时              │
│ config.py 环境变量配置单例                          │
└───────┬────────────────────────────────────────────┘
        │ CDP WebSocket（默认 19210，无鉴权）
无头 Chromium ── 每线程 BrowserContext+下载目录+代理 ── muse.ai
```

- 数据：data/accounts.json（Cookie/代理密码明文）、data/tasks.json、data/media/、data/downloads/、data/thumbnails/、generation-queue.json；无 SQLite、无 schema 版本、无跨进程锁。
- 前端：web/ 原生 JS/CSS → build_admin.py 内联 admin.html 单文件，7 页签，中英词典+DOM 观察者 i18n。
- 扩展：MV3 v1.0.3 popup 导入 Cookie；另有油猴脚本与 get_muse_cookie.py。
- 部署：Docker Compose / systemd+nginx / Windows bat+ps1 裸机脚本；更新为拉 GitHub 代码重启。

## 架构优点（保留）

1. 账号隔离扎实：每线程独立 BrowserContext+下载目录+代理 relay，失败绝不回退共享/直连；代理快照租约期不变。
2. 异常分类细（Auth/Generation/Proxy/Delivery/Refusal/AttachmentRejected/Busy/Quota），重试/换号策略有据，拒答不重试避免浪费额度。
3. 参考素材 SSRF 防护较完整：逐跳复检、DNS 钉 IP、仅公网、禁代理环境变量。
4. Cookie 最小化：核心仅 hatch_sess，瞬时握手 Cookie 导入即剔除；One-Tap+/api/session 双层保活。
5. 离线测试覆盖广：54 个文件、无真实账号依赖，适合回归基线（见 REGRESSION_BASELINE）。
6. 后台零框架单文件，嵌入桌面壳成本低；中文为源语言。

## 架构风险

1. **上游 DOM 强依赖**：选择器+中英文文案正则判定拒答/额度/繁忙/完成，muse.ai 改版即失效；误判风险真实存在。第一大回归风险。
2. **engine 巨类**：约 3158 行单类承担浏览器生命周期/会话/保活/额度/发送/等待/取字节/素材管线，改动面大；按规则不随意重写，只做外围适配与必要的最小改动并以测试护栏。
3. **无结构化生成参数**：尺寸/比例/时长靠 prompt 文案，视频编辑/续拍为提示词层实现。
4. **存储脆弱**：JSON 整文件重写、损坏静默当空库后覆盖、无备份/fsync/文件锁、任务无归档上限、选号即全量写。
5. **安全面**：单 key 全权、CORS 全开、CDP 无鉴权+allow-origins=*+no-sandbox、凭据明文、在线升级无签名、repo push 维护者通道（详见 SECURITY_AUDIT）。
6. **资源占用**：每账号一个 BrowserContext、1440×2400 窗口、取字节 base64 全内存、CDP 消息上限 256MiB，低配 Windows 并发压力大。
7. **版本/默认值不一致**：并发 8 vs 2、host 0.0.0.0 vs 127.0.0.1、FastAPI version 1.6.12 vs 1.6.20、CORS 配置未生效。

## Windows 桌面化改造计划（下一阶段起，分步可验证）

### 阶段 1：桌面壳与本机服务（不改 engine 业务）
- 选型建议：WebView2 壳（体积小、Windows 10/11 自带或可引导安装）承载现有 admin.html；Python 嵌入式运行时 3.11/3.12 打包后端，单实例锁、托盘、开机自启可选、数据目录 %LOCALAPPDATA%\MuseBridgeStudio。
- 默认绑 127.0.0.1、端口冲突自动换空闲端口并在界面显示；CDP 改随机空闲端口、仅 loopback、评估去掉 --remote-allow-origins=* 与 --no-sandbox（真机验证后定）。
- Chromium 来源二选一由用户拍板：内置 Chromium（可控、体积大）或发现本机 Chrome/Edge（轻、版本漂移）。ffmpeg 内置并绝对路径调用。
- 进程管理：CREATE_NO_WINDOW、Job Object 防残留、退出清理 Chromium 子进程树、profile 文件锁与长路径/中文路径测试。

### 阶段 2：凭据与数据安全
- Cookie/代理密码/API Key 改 Windows DPAPI 加密存储；迁移前自动备份 accounts.json、失败回滚；损坏文件隔离备份不再静默清空。
- 管理 key 与 API key 分级；Key 不再进 URL/localStorage/命令行；扩展权限收窄到本机+muse.ai。
- 日志脱敏与轮转、debug dump 清理；媒体直链鉴权评估（保留兼容开关）。

### 阶段 3：更新与分发
- 签名安装包（NSIS/MSI）+ 软件内检查更新（查自有发布源、校验哈希、确认后升级、失败回滚）；移除面向用户的 git 拉代码升级与 repo push。
- 代码签名降低 SmartScreen/杀软拦截；行为说明（本地监听、无头浏览器）写进教程。

### 阶段 4：体验补齐（不删原功能）
- 默认简体中文、英文可切换并记忆；新增文案 key 化+离线漏译校验；桌面设置补齐（并发、数据目录、日志、自动更新、开机自启）。
- 软件内「登录并导入」向导替代 get_muse_cookie.py 命令行；扩展/油猴二选一；mailtm_otp 默认不内置（待产品决策）；开发工具不进正式包。
- 选择器自检+版本提示，应对 muse.ai 改版快速热修复。

### 每阶段护栏
- 先跑离线回归基线再改；改 UI 必须改 web/ 后重建 admin.html 并校验同步。
- 真实生成/额度/续签必须真机+真实账号验收，离线测试不冒充。
- 数据库/账号迁移先备份；未接入功能界面明示待接入，不假装完成。

## 待用户决策（下一阶段前）

1. Chromium 内置还是用本机 Chrome/Edge？
2. mailtm_otp（临时邮箱 OTP）保留、隐藏还是移除？
3. 扩展与油猴脚本保留哪个（或都保留）？
4. 是否需要局域网访问（决定默认监听与双 key 策略）？
5. 发布渠道与更新源（自有 GitHub 仓库名）？
