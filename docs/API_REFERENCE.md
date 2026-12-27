# MuseBridge Studio API 接口说明（0.6.0）

鉴权：`Authorization: Bearer <key>` 或 `x-api-key: <key>`；scope 分级
api/chat/image/video/media，admin 全通且管理接口仅回环访问。

## 兼容接口（原项目）
- GET /v1/models — 模型列表（别名解析、启停实时生效）
- POST /v1/chat/completions — OpenAI 格式，支持 stream SSE
- POST /v1/responses — Responses 格式，支持 stream
- POST /v1/messages — Anthropic 格式，支持 stream
- POST /v1/images/generations — prompt，async=true 返回 202 任务
- POST /v1/images/edits — JSON 或 multipart（image 文件，≤10 个、单文件 ≤40MiB）
- POST /v1/images/tasks、GET /v1/images/tasks/{id}
- POST /v1/videos（别名 /generations）— duration 钳制 4–30，video_mode edit/extend
- GET /v1/videos/{id}、GET/HEAD /v1/videos/{id}/content（未就绪 409）
- GET /v1/media/{filename}、/{filename}/thumbnail、/{filename}/metadata
- POST /v1/tasks、GET /v1/tasks/{id} — 通用任务

引擎未接入前同步生成返回 503（OpenAI/Anthropic 错误格式，SSE 为 error 事件），
异步接口真实建任务排队。

## 管理接口（admin scope + 回环）
/admin/status、/admin/dashboard、/admin/accounts（CRUD/导入/批量/测试/代理）、
/admin/tasks/detailed、/admin/tasks/{id}/retry|cancel、/admin/media/filtered、
/admin/api-keys（创建/禁用/权限/删除）、/admin/models、/admin/usage、
/admin/request-logs、/admin/scheduler、/admin/browser/*、/admin/logs、
/admin/settings、/admin/backup、/admin/backups、/admin/restore、/admin/integrity。
