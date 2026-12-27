# MuseBridge Studio 阶段 0：API 兼容性审计

> 基线：czg86389-hub/muse2api main @ 05343edb9cc556b00d2018c1ad539d434cac4ec6，version.json 1.6.20。静态审计，未运行。
> 鉴权通用：`auth()` 依赖，接受 `x-api-key` 头或 `Authorization: Bearer <key>`；管理与 /v1 共用同一把 key（无分级）。启动时未配置 key 会自动生成持久化；空 key 放行窗口待确认。

## 路由总表

### 基础
| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | /healthz | 无 | {status:ok,time} |
| GET | /readyz | 无 | 启用账号数/浏览器状态；无账号仍 200 status=no_account |
| GET | /v1/models | auth | muse-spark/image/video 及 2.0 别名；别名映射三条能力 |

### 图片
| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| POST | /v1/images/generations | auth | 同步默认，async=true 转 202；prompt 必填，size/aspect_ratio/response_format=url\|b64_json/timeout 1–600；n 实际单图（待确认） |
| POST | /v1/images/edits | auth | JSON 或 multipart（重复 image/image[]/video/audio/file）；无 prompt 用默认；支持 async |
| POST | /v1/images/tasks | auth | 异步；Idempotency-Key≤256（同键同输入 202 原任务、不同输入 409）；未结束≥8 返回 429 |
| GET | /v1/images/tasks/{task_id} | auth | 轮询；完成合并 data[]；返回整个任务 dict（含内部字段） |

参考素材：images/videos/audios/files/reference_image，合计≤10、单≤40MiB、总≤100MiB，旧单图字段与 images 不可混用；提示词拼比例与 [图N]/@ImageN 对照。

### 视频
| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| POST | /v1/videos、/v1/videos/generations | auth | 恒异步 HTTP 200 {id,status:queued,progress:10}；duration 钳制 4–30 默认 6；画幅归一 21:9/16:9/4:3/1:1/3:4/9:16；video_mode=edit\|extend；全池冷却预检 503 |
| GET | /v1/videos/{task_id}、/v1/videos/generations/{task_id} | auth | 状态归一 completed；补 url/video.url |
| GET/HEAD | /v1/videos/{task_id}/content | auth | FileResponse video/mp4，Cache-Control private,no-store；Range 待确认 |

默认超时分档：≤12s 至少 420s、13–20s 至少 600s、21–30s 至少 840s（与配置取较大）。

### 对话三协议
| 方法 | 路径 | 鉴权 | 兼容程度 |
|---|---|---|---|
| POST | /v1/chat/completions | auth | OpenAI 子集：messages/stream/tools（tool_protocol 开时）/response_format/stream_options；图片输入真实上传；temperature 等不下发；usage 默认 0 或粗估（X-Muse2api-Usage: estimated） |
| POST | /v1/responses | auth | Responses 子集：input str/list、input_image、instructions、stream；无结构化 tool_calls；store/tools 不生效 |
| POST | /v1/messages | auth | Anthropic 纯文本子集：system/messages/max_tokens/stream；工具历史扁平化；不支持图片块；固定 end_turn |

共同：无状态拼历史 prompt；选号 rotate；失败未产出最多换号重试 1 次，已产出不重试。

### SSE 事件格式
- Chat：role 首包→content delta→finish stop/tool_calls→可选 usage 分片→`data: [DONE]`；错误发 `data: {"error":{message,type,code}}` 且不发 [DONE]。
- Responses：response.created→output_item.added→content_part.added→output_text.delta*→output_text.done→output_item.done→response.completed；异常 response.failed。
- Anthropic：message_start→content_block_start→content_block_delta(text_delta)*→content_block_stop→message_delta→message_stop；异常 event: error。
- 头：Cache-Control no-cache,no-transform、X-Accel-Buffering no、Connection keep-alive；无心跳，长等待靠反代超时（nginx 示例 600s，同步长视频仍可能不够，推荐异步）。

### 媒体
| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | /v1/media/{name} | 无 | 知文件名即可取；校验 /、\、.. |
| GET | /v1/media/{name}/thumbnail | 无 | ffmpeg 按需 JPEG，public 缓存 86400；不可用 503 |

### 管理（全部 auth，除注明）
- 队列：GET/PUT /admin/generation-queue
- 状态：GET /admin/status、GET /admin/accounts
- 账号：POST /admin/accounts（单条/批量/proxy）、PATCH/DELETE /admin/accounts/{aid}、POST .../proxy/test、.../test、.../relogin、.../cookies、.../quota、.../clear-cooldown、POST /admin/relogin、POST /admin/quota
- 密钥：GET /admin/apikey（回明文）、POST /admin/apikey/rotate（响应含旧 key）
- 扩展/脚本：GET /admin/extension、/admin/extension/files、/admin/cookie-helper（均无鉴权）
- 任务：GET /admin/tasks?limit=、DELETE /admin/tasks/{tid}、POST /admin/tasks/clear
- 媒体：GET /admin/media、POST /admin/media/delete、DELETE /admin/media/{name}
- 页面：GET /、/admin（无鉴权返回 admin.html）
- 保活：POST /admin/accounts/keepalive、POST /admin/accounts/{aid}/keepalive、GET /admin/keepalive/status
- 更新：GET /admin/update/check、/admin/repo/status（无鉴权）；POST /admin/update/upgrade、/admin/repo/pull、/admin/repo/push（auth）

## 错误格式与状态码

- /v1/*：OpenAI 风格 `{"error":{message,type,param:null,code}}`；404 not_found、429 rate_limit、≥500 server_error、其余 invalid_request。422 校验同格式且剔除 input/ctx 防凭据回显。
- 管理接口：`{"detail": ...}`。
- 常用：400 参数/无账号/素材不合规、401 key 或上游 Auth、404、409 幂等/忙/托管升级、422、429 图片队列满、502 上游失败、503 全池冷却/缩略图不可用、500。
- 不一致：无账号对话 400 vs 同步图片可能 401 vs 异步任务 failed；账号 test 失败 200 ok=false；readyz 无账号 200；Anthropic 错误非 Anthropic 格式（待确认）。

## 桌面版兼容要求（计划）

1. 保持全部 /v1 路径、请求字段、SSE 事件序与错误格式不变，现有客户端（OpenAI/Anthropic SDK、Cherry Studio 等兼容表见后台文档页）零改动接入。
2. 本机服务默认 127.0.0.1，端口可配置；媒体直链免鉴权在桌面场景重新评估（可加签名 URL，但须保留旧直链兼容开关）。
3. 管理 key 与 API key 分级（只读 API key 不能删账号/升级/push），旧单 key 模式保留兼容开关。
4. 任务查询过滤内部字段（api_prompt、幂等哈希）时保留前端依赖字段，先加契约测试再收紧。
5. 视频编辑/续拍在 UI 与文档中如实标注「参考视频+提示词」实现方式，不宣称结构化参数。

## 阶段 5 实现状态（2026-12-27）

新后端已实现全部兼容接口：GET /v1/models、POST /v1/chat/completions、
POST /v1/responses、POST /v1/messages、POST /v1/images/generations、
POST /v1/images/edits（JSON+multipart，参考素材真实保存登记）、
POST/GET /v1/images/tasks、POST /v1/videos(+generations 别名)、
GET /v1/videos/{id}、GET/HEAD /v1/videos/{id}/content、
GET /v1/media/{filename}、/thumbnail、/metadata。
鉴权：Bearer 或 x-api-key，scope 分级（api/chat/image/video/media，admin 全通）；
媒体接口与原项目不同需鉴权（安全修复，原为免鉴权直链）。
生成引擎未接入前：同步生成接口返回真实 503 错误（OpenAI/Anthropic 格式，
SSE 返回 error 事件），异步接口真实建任务排队，不返回模拟结果。
API 管理：Key 创建/禁用/启用/权限配置/删除、调用记录 usage_records、
请求日志（http 中间件）、模型配置启停。媒体：自动保存登记、ffmpeg 图片/视频
缩略图缓存、预览/下载/删除、按任务/时间/类型筛选、元数据接口。
