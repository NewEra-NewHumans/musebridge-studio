# MuseBridge Studio 后端（阶段 2：数据库与后端系统）

基于 czg86389-hub/muse2api（MIT，见 `../upstream/LICENSE`）二次开发。
本阶段交付真实数据库后端，不用 JSON 文件冒充数据库。

## 技术栈
Python 3.10+（开发验证 3.12）、FastAPI、SQLAlchemy 2.0、Alembic、SQLite（WAL）。

## 数据库（16 张表）
`app_settings / accounts / account_sessions / account_proxies / account_quotas /
api_keys / api_key_scopes / models / tasks / task_events / media_assets /
usage_records / system_logs / browser_profiles / update_records / backup_records`

- 初始化与自动迁移：启动时 Alembic `upgrade head`，已有库迁移前自动备份。
- 事务：`Database.transaction()` 上下文，异常自动回滚。
- 备份/恢复：sqlite3 在线备份 API；恢复前校验完整性并备份当前库，损坏备份拒绝恢复。
- 完整性检查：`PRAGMA integrity_check` + `foreign_key_check` + 16 表齐全校验。
- 重启恢复：queued/running 任务标记 failed（不自动重跑，避免重复扣额度），媒体目录补索引。

## 安全
- Windows：主密钥经 DPAPI（CryptProtectData，当前用户）加密落盘；
  Cookie/Session/代理密码 AES-256-GCM 字段加密（AAD 绑定用途）。
  非 Windows 开发环境主密钥文件 0600，状态接口明示 `secret_protection`，不冒充 DPAPI。
- API Key 只存 SHA-256 哈希+前缀，明文只在创建时返回一次；
  初始管理密钥写入数据目录 `INITIAL_ADMIN_KEY.txt`（0600），保存后请删除。
- 管理 API（`/admin/*`）需 `admin` scope 且来源回环；普通 API（`/v1/*`）
  需 `api/tasks` scope，普通 Key 访问管理接口返回 403。
- 默认监听 `127.0.0.1:18610`；日志写入前自动脱敏（Cookie/Authorization/Key/密码/代理凭据）。

## 运行
```powershell
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m app.main
```
数据目录默认 `%LOCALAPPDATA%\MuseBridgeStudio`，可用 `MUSEBRIDGE_DATA_DIR` 覆盖；
端口 `MUSEBRIDGE_PORT`，主机 `MUSEBRIDGE_HOST`（默认 127.0.0.1，不建议改）。

## 测试
```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests/ -q
```
覆盖：迁移建 16 表/幂等/降级再升级、Cookie 与代理密码密文落盘、API Key 只存哈希、
任务幂等与状态持久化、重启恢复、备份恢复、损坏备份拒绝、事务回滚、
媒体索引扫描、日志脱敏、管理/普通权限分离、默认回环监听。全部真实 SQLite 落盘。

## 待真机验证（Windows）
- DPAPI 主密钥加解密与换用户/换机不可读行为。
- 数据目录 ACL、INITIAL_ADMIN_KEY.txt 权限。
- 与阶段 3+ 的 engine/CDP 集成后，账号 Cookie 注入全链路。
