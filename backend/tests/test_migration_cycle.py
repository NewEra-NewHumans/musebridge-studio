"""Alembic 降级/再升级真实执行测试。"""
from alembic import command
from alembic.config import Config

from app.db import BACKEND_DIR, Database
from app.models import ALL_TABLES


def test_downgrade_then_upgrade(settings):
    db = Database(settings)
    assert db.init_and_migrate() == "0001_initial"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.downgrade(cfg, "base")
    remaining = [t for t in db.table_names() if t in ALL_TABLES]
    assert remaining == []
    command.upgrade(cfg, "head")
    assert db.current_revision() == "0001_initial"
    assert all(t in db.table_names() for t in ALL_TABLES)
    db.close()
