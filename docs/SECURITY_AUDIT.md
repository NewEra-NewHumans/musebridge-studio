# MuseBridge Studio 阶段 0：安全审计

> 基线：czg86389-hub/muse2api main @ 05343edb，version.json 1.6.20。静态审计，未运行、未修改；不确定结论标「待确认」；未发现硬编码真实密钥（示例均为占位，.env.example 占位 key 照抄不改即弱口令）。
> 修复原则（沿用用户既定规则）：能安全修复的直接修；取舍项（大版本升级、改业务逻辑、删功能、轮换密钥、无修复版本）先给方案由用户决定。

## 高风险

| # | 问题 | 位置 | 影响/建议 |
|---|---|---|---|
| H1 | 管理与 API 共用同一把 key、无分级、无限速 | config.api_key、app auth() | 下游拿到 API key 即有删账号/轮换密钥/在线升级/repo push 管理权。桌面版分级：管理 key 与只读 API key 分离，旧单 key 兼容开关 |
| H2 | `POST /admin/repo/push` 维护者通道：持 key 可把本地代码 push 到 GitHub main，可写 GITHUB_TOKEN 到 .env，token 明文拼进 .git/config remote URL | app admin_repo_push/_ensure_git_repo | 用户版移除或默认禁用；token 改系统凭据库 |
| H3 | 在线升级执行远端代码无签名校验：git checkout -f/tarball 覆盖，仅钉 GitHub API 返回 SHA；加速前缀经第三方镜像取代码 | app _upgrade_from_github_sync | 桌面版改签名安装包+哈希校验+回滚 |
| H4 | CDP 无鉴权暴露：--remote-debugging-port + --remote-allow-origins=* + --no-sandbox | engine start() | 本机任意进程/网页可接管浏览器读全部账号 Cookie（含 httpOnly）。随机端口、仅 loopback、评估去 allow-origins/no-sandbox，真机验证 |
| H5 | 凭据明文落盘：Cookie 与代理密码明文 JSON，无加密无权限收紧 | store.py accounts.json | DPAPI 加密+目录 ACL+迁移备份 |
| H6 | store 损坏静默当空库，后续写入覆盖原数据，无备份隔离 | store.py _read | 损坏隔离备份+启动校验，绝不静默清空账号池 |
| H7 | API Key 暴露面：后台存 localStorage、可经 URL ?key= 传入、明文复制框与生成命令、Windows 脚本自动拼 ?key= 打开 | web/js/core.js、deploy/windows ps1 | Key 不进 URL/命令行/localStorage，桌面壳凭据库+一次性配对 |
| H8 | get_muse_cookie.py：--key 命令行可见、上传失败打印完整 Cookie 串、CDP 端口固定无鉴权、--no-sandbox、固定临时 profile 名递归删除 | tools/get_muse_cookie.py | 软件内登录导入向导替代；失败不打印 Cookie |
| H9 | mailtm_otp.py 临时邮箱收 OTP：第三方可见验证码、打印密码/正文/验证码、random 生成凭据 | tools/mailtm_otp.py | 合规风险最高，默认不内置，保留与否待产品决策 |
| H10 | 参考素材两开关开启即高危：LOCAL_FILES=任意可读文件外带、PRIVATE_FETCH=SSRF 防护整体关闭（默认关已确认） | config、engine _normalize_image | 桌面版默认关且界面明示风险，开启需二次确认 |

## 中风险

| # | 问题 | 位置 | 说明 |
|---|---|---|---|
| M1 | CORS 全开 *，配置 cors_origins 未生效 | app 中间件 | 任意网站可携带用户粘贴的 key 调用/探测本地服务；按配置生效并默认收窄 |
| M2 | 无鉴权路由：/v1/media/* 与缩略图（知文件名取媒体）、/admin/update/check（暴露版本/SHA/dirty）、/admin/extension(+files)、/admin/cookie-helper、/、/admin、/healthz、/readyz | app 路由 | 媒体文件名熵待确认；桌面版评估签名 URL 与更新检查鉴权 |
| M3 | 默认监听 0.0.0.0（config/.env.example/Docker/systemd），照抄 .env.example 到 Windows 绑所有网卡 | config.host | 桌面默认 127.0.0.1 |
| M4 | GET /admin/apikey 回明文 key、rotate 响应含旧 key | app | 收紧响应，旧 key 不回显 |
| M5 | 扩展 host 权限全网通配、允许 http 明文上传 Cookie/Key、Key 明文存 storage.local、日志 innerHTML 拼服务端文本 | extension/ | 服务固定本机后收窄权限、禁 http、改 textContent |
| M6 | 油猴脚本 @connect *、完整 Cookie 自动进剪贴板、配置明文、innerHTML 未转义、自动更新源未签名 raw | tools/*.user.js | 与扩展二选一；更新签名 |
| M7 | Docker root 运行、无只读 FS/能力裁剪；compose 端口绑所有网卡；依赖无锁定 | Dockerfile/compose/requirements | 桌面版不适用 Docker 项；依赖锁定版本+哈希 |
| M8 | 本机代理 relay 无鉴权，本机进程可借用账号代理出口；http 代理 Basic 明文（协议固有） | proxy.py | 随机端口已缓解；评估 relay 鉴权 |
| M9 | 取字节 base64 全内存、CDP 消息上限 256MiB、无大小上限，异常大文件 OOM | engine extract_bytes/cdp | 大文件流式落盘单独设计，不破坏 CDP |
| M10 | 下载兜底认领最新文件不校验类型/大小，扩展名子串匹配可能内容与扩展不一致 | engine _download_fallback/_pick_ext | 落盘前类型/大小校验 |
| M11 | debug-*.json 写页面 HTML/附件 src 片段，chromium.log/server.log 无轮转 | engine _debug_dump | 脱敏、轮转、自动清理，用户发日志不泄密 |
| M12 | 内联 onclick 拼标签/文件名，含引号存在 JS 注入面（待浏览器实测） | web/js/pool.js、media.js | 改事件绑定+textContent，实测确认 |
| M13 | store 公开输出非白名单、update_account 任意字段合并、返回内部可变引用；多进程无文件锁 | store.py | 白名单输出、字段过滤、单实例锁 |
| M14 | 请求体无全局上限，JSON base64 先全量进内存再校验 | app 图片接口 | 全局上限+流式校验 |
| M15 | 任务查询返回整个任务 dict（含 api_prompt/账号/幂等哈希） | app 任务接口 | 过滤内部字段（先契约测试） |
| M16 | 更新检查无鉴权且 force 可刷 GitHub API 配额 | app update/check | 鉴权+缓存 |
| M17 | 硬编码 Linux UA 与实际指纹不一致；One-Tap 非官方协议风控/封号运营风险 | engine 保活 | 真机评估，界面如实说明账号风险 |

## 低风险/待确认

- auth 非常量时间比较、空 key 放行窗口可达性待确认。
- media 路径校验未做 realpath/符号链接复检；tarball 解压符号链接成员处理待确认。
- thumbnails 源路径 resolve 后未复检目录包含（靠名字校验），Windows ADS/保留名待复核。
- build_admin.py 路径前缀检查无分隔符、内联无 </script> 转义（构建环境可信时低）。
- i18n 词典重复键、漏译保留中文；accounts.example.json schema 漂移。
- 个别测试头部直接 import app 未隔离临时目录，运行前须隔离 HOME 以免触碰真实数据。

## 做得好的（保留）

- 参考图公网抓取 SSRF 防护：逐跳复检、DNS 钉 IP 防 rebinding、仅 is_global、禁代理环境变量。
- 代理 fail-closed 绝不回退直连；代理测试固定域名、无 cookie、trust_env=False；对外不回密码。
- Cookie 最小化与瞬时握手 Cookie 剔除；扩展按窗口选存储区找不到就停不回退；校验错误剔除 input 防凭据回显；git 错误 token 脱敏；app 内未见打印 key/cookie/代理密码。
- 缩略图 ffmpeg 参数列表化+协议白名单，绝不以视频字节冒充缩略图。

## 桌面版修复顺序建议

1. 先修不改变业务的：默认 127.0.0.1、CORS 按配置生效、Key 不进 URL、日志脱敏轮转、损坏隔离备份。
2. 再做需真机验证的：CDP 随机端口/去 allow-origins/恢复沙箱、DPAPI 迁移、key 分级。
3. 取舍项等用户决定：移除 repo push 与 git 升级、mailtm_otp 去留、扩展/油猴二选一、媒体直链鉴权、依赖大版本升级。
