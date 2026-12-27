"""数据库引擎、自动迁移、事务、备份/恢复、完整性检查。

- SQLite WAL + foreign_keys=ON + busy_timeout，真实落盘。
- 启动自动迁移：Alembic upgrade head（迁移前若已有库先自动备份）。
- 备份用 sqlite3 在线备份 API；恢复前校验完整性并先备份当前库，
  校验失败拒绝恢复，绝不静默清空。
"""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .models import ALL_TABLES, BackupRecord, Base

BACKEND_DIR = Path(__file__).resolve().parent.parent


def make_engine(settings: Settings):
    settings.ensure_dirs()
    engine = create_engine(
        settings.database_url,
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.engine = make_engine(settings)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    # ---------------------------------------------------------- 初始化/迁移
    def init_and_migrate(self) -> str:
        """自动迁移到 head，返回当前 revision。已有库迁移前先备份。"""
        from alembic import command
        from alembic.config import Config

        self.settings.ensure_dirs()
        existed = self.settings.db_path.exists() and self.settings.db_path.stat().st_size > 0
        if existed:
            # 迁移前备份（失败则中止迁移，保护原数据）
            self.backup(kind="pre-migration", record=False)
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        cfg.set_main_option("sqlalchemy.url", self.settings.database_url)
        command.upgrade(cfg, "head")
        return self.current_revision()

    def current_revision(self) -> str:
        with self.engine.connect() as conn:
            try:
                row = conn.execute(text("SELECT version_num FROM alembic_version")).first()
                return row[0] if row else ""
            except Exception:
                return ""

    def table_names(self) -> list[str]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            ).scalars().all()
        return list(rows)

    # ---------------------------------------------------------- 事务
    @contextmanager
    def transaction(self) -> Iterator[Session]:
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def session(self) -> Session:
        return self.session_factory()

    # ---------------------------------------------------------- 完整性
    def integrity_check(self, path: Path | None = None) -> dict:
        target = Path(path) if path else self.settings.db_path
        if not target.exists():
            return {"ok": False, "integrity": "missing", "foreign_key_violations": [], "tables": []}
        conn = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        finally:
            conn.close()
        missing = [t for t in ALL_TABLES if t not in tables]
        return {
            "ok": integrity == "ok" and not fk and not missing,
            "integrity": integrity,
            "foreign_key_violations": [list(r) for r in fk],
            "tables": tables,
            "missing_tables": missing,
        }

    # ---------------------------------------------------------- 备份/恢复
    def backup(self, kind: str = "manual", record: bool = True) -> dict:
        self.settings.ensure_dirs()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        filename = f"musebridge-{kind}-{stamp}.db"
        dest = self.settings.backup_dir / filename
        src = sqlite3.connect(str(self.settings.db_path))
        try:
            dst = sqlite3.connect(str(dest))
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        check = self.integrity_check(dest)
        sha = hashlib.sha256(dest.read_bytes()).hexdigest()
        info = {
            "filename": filename,
            "path": str(dest),
            "size_bytes": dest.stat().st_size,
            "sha256": sha,
            "kind": kind,
            "integrity_ok": bool(check["ok"]),
        }
        if record:
            with self.transaction() as s:
                s.add(BackupRecord(**info))
        return info

    def restore(self, backup_path: str | Path) -> dict:
        """恢复备份：先校验备份完整性，再备份当前库，最后原子替换并复检。"""
        src_path = Path(backup_path)
        if not src_path.exists():
            raise FileNotFoundError(f"backup not found: {src_path}")
        check = self.integrity_check(src_path)
        if not check["ok"]:
            raise ValueError(f"backup integrity check failed: {check['integrity']}")
        pre = self.backup(kind="pre-restore", record=False) if self.settings.db_path.exists() else None
        self.engine.dispose()
        tmp = self.settings.db_path.with_suffix(".db.restore-tmp")
        shutil.copyfile(src_path, tmp)
        tmp.replace(self.settings.db_path)
        # 清掉旧 WAL/SHM，避免与恢复后的主库不一致
        for suffix in ("-wal", "-shm"):
            side = Path(str(self.settings.db_path) + suffix)
            if side.exists():
                side.unlink()
        self.engine = make_engine(self.settings)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)
        after = self.integrity_check()
        if not after["ok"]:
            raise RuntimeError(f"post-restore integrity check failed: {after}")
        return {"restored_from": str(src_path), "pre_restore_backup": pre, "integrity": after}

    def close(self) -> None:
        self.engine.dispose()
