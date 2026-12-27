"""SQLAlchemy 模型：阶段 2 全部 16 张表。

敏感字段约定：
- accounts 不存 Cookie 明文；Cookie/Session 在 account_sessions.cookies_encrypted
  （AES-GCM 密文），代理密码在 account_proxies.password_encrypted。
- api_keys 只存 key_hash（SHA-256）与 key_prefix，明文不落盘。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class AppSetting(Base, TimestampMixin):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    value_type: Mapped[str] = mapped_column(String(16), default="string")  # string/int/bool/json


class Account(Base, TimestampMixin):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    label: Mapped[str] = mapped_column(String(128), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # None=未确认
    note: Mapped[str] = mapped_column(Text, default="")
    use_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_keepalive_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions: Mapped[list["AccountSession"]] = relationship(back_populates="account", cascade="all, delete-orphan")
    proxy: Mapped["AccountProxy | None"] = relationship(back_populates="account", cascade="all, delete-orphan", uselist=False)
    quotas: Mapped[list["AccountQuota"]] = relationship(back_populates="account", cascade="all, delete-orphan")


class AccountSession(Base, TimestampMixin):
    __tablename__ = "account_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True, nullable=False)
    cookies_encrypted: Mapped[str] = mapped_column(Text, nullable=False)  # AES-GCM 密文，JSON 明文不落盘
    cookie_names: Mapped[str] = mapped_column(Text, default="")  # 仅名字清单，逗号分隔，不含值
    essential_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account: Mapped[Account] = relationship(back_populates="sessions")


class AccountProxy(Base, TimestampMixin):
    __tablename__ = "account_proxies"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    server: Mapped[str] = mapped_column(String(256), nullable=False)  # http://host:port 或 socks5://host:port，无凭据
    username: Mapped[str] = mapped_column(String(128), default="")
    password_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)  # AES-GCM 密文
    status: Mapped[str] = mapped_column(String(32), default="unknown")  # unknown/ok/error
    exit_ip: Mapped[str] = mapped_column(String(64), default="")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account: Mapped[Account] = relationship(back_populates="proxy")


class AccountQuota(Base, TimestampMixin):
    __tablename__ = "account_quotas"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True, nullable=False)
    plan: Mapped[str] = mapped_column(String(64), default="")
    weekly_used_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    weekly_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extra_tokens_left: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    video_cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    video_cooldown_reason: Mapped[str] = mapped_column(String(256), default="")
    queried_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    account: Mapped[Account] = relationship(back_populates="quotas")


class ApiKey(Base, TimestampMixin):
    __tablename__ = "api_keys"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="")
    key_prefix: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)  # SHA-256 hex
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    scopes: Mapped[list["ApiKeyScope"]] = relationship(back_populates="api_key", cascade="all, delete-orphan")


class ApiKeyScope(Base):
    __tablename__ = "api_key_scopes"
    __table_args__ = (UniqueConstraint("api_key_id", "scope", name="uq_api_key_scope"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    api_key_id: Mapped[str] = mapped_column(ForeignKey("api_keys.id", ondelete="CASCADE"), index=True, nullable=False)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)  # admin/api/tasks/media/...

    api_key: Mapped[ApiKey] = relationship(back_populates="scopes")


class Model(Base, TimestampMixin):
    __tablename__ = "models"
    id: Mapped[str] = mapped_column(String(128), primary_key=True)  # muse-spark / muse-image / muse-video ...
    display_name: Mapped[str] = mapped_column(String(128), default="")
    capability: Mapped[str] = mapped_column(String(32), default="chat")  # chat/image/video
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    aliases: Mapped[str] = mapped_column(Text, default="")  # 逗号分隔


class Task(Base, TimestampMixin):
    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_status_created", "status", "created_at"),)
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True, nullable=False)  # chat/image/video
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    # queued/running/succeeded/failed/cancelled
    prompt: Mapped[str] = mapped_column(Text, default="")
    model_id: Mapped[str | None] = mapped_column(ForeignKey("models.id"), nullable=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    api_key_id: Mapped[str | None] = mapped_column(ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    idempotency_key_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    result_json: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    queue_elapsed_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    elapsed_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    events: Mapped[list["TaskEvent"]] = relationship(back_populates="task", cascade="all, delete-orphan")


class TaskEvent(Base):
    __tablename__ = "task_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)  # created/status/progress/error/...
    message: Mapped[str] = mapped_column(Text, default="")  # 写入前脱敏
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    task: Mapped[Task] = relationship(back_populates="events")


class MediaAsset(Base, TimestampMixin):
    __tablename__ = "media_assets"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    filename: Mapped[str] = mapped_column(String(256), unique=True, index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="image")  # image/video/audio/file
    mime: Mapped[str] = mapped_column(String(128), default="")
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), default="", index=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    thumbnail_filename: Mapped[str] = mapped_column(String(256), default="")


class UsageRecord(Base):
    __tablename__ = "usage_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    api_key_id: Mapped[str | None] = mapped_column(ForeignKey("api_keys.id", ondelete="SET NULL"), index=True, nullable=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    model_id: Mapped[str] = mapped_column(String(128), default="")
    kind: Mapped[str] = mapped_column(String(32), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SystemLog(Base):
    __tablename__ = "system_logs"
    __table_args__ = (Index("ix_system_logs_level_created", "level", "created_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(16), default="INFO", nullable=False)
    logger: Mapped[str] = mapped_column(String(128), default="musebridge")
    message: Mapped[str] = mapped_column(Text, default="")  # 写入前脱敏
    context_json: Mapped[str] = mapped_column(Text, default="")  # 写入前脱敏
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BrowserProfile(Base, TimestampMixin):
    __tablename__ = "browser_profiles"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="")
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    chromium_path: Mapped[str] = mapped_column(String(512), default="")
    cdp_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UpdateRecord(Base):
    __tablename__ = "update_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_version: Mapped[str] = mapped_column(String(64), default="")
    to_version: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(32), default="checked")  # checked/downloaded/installed/failed/rolled_back
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BackupRecord(Base):
    __tablename__ = "backup_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(256), nullable=False)
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    kind: Mapped[str] = mapped_column(String(32), default="manual")  # manual/auto/pre-restore/pre-migration
    integrity_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


ALL_TABLES = [
    "app_settings", "accounts", "account_sessions", "account_proxies", "account_quotas",
    "api_keys", "api_key_scopes", "models", "tasks", "task_events", "media_assets",
    "usage_records", "system_logs", "browser_profiles", "update_records", "backup_records",
]
