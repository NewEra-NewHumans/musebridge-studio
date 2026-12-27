# MuseBridge Studio 数据库说明（0.6.0）

SQLite（WAL、外键开启）+ SQLAlchemy 2.0 + Alembic 自动迁移（迁移前自动备份）。
数据目录 Windows 为 %LOCALAPPDATA%\MuseBridgeStudio，库文件 musebridge.db。

16 张表：app_settings、accounts、account_sessions、account_proxies、
account_quotas、api_keys、api_key_scopes、models、tasks、task_events、
media_assets、usage_records、system_logs、browser_profiles、update_records、
backup_records。

安全：Cookie/Session 与代理密码 AES-256-GCM 加密（主密钥 Windows DPAPI 保护，
开发环境 0600 文件并明示）；API Key 只存 SHA-256 哈希与前缀；
日志自动脱敏。备份用 SQLite 在线备份 API 并记录 SHA256；
恢复前校验完整性并自动预备份当前库；损坏备份拒绝恢复。
重启时 queued/running 任务标 failed（不自动重跑防重复扣额度）。
