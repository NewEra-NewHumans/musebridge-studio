"""阶段 2 数据库测试：迁移/读写/加密/重启恢复/备份恢复/事务/完整性。全部真实落盘。"""
import sqlite3

import pytest
from sqlalchemy import select, text

from app.db import Database
from app.models import ALL_TABLES, Account
from app.security import SecretBox, redact
from app.services import Services


def test_migration_creates_all_16_tables(db):
    tables = db.table_names()
    for name in ALL_TABLES:
        assert name in tables, f"missing table {name}"
    assert db.current_revision() == "0001_initial"
    check = db.integrity_check()
    assert check["ok"], check


def test_migration_idempotent(settings):
    db = Database(settings)
    assert db.init_and_migrate() == "0001_initial"
    assert db.init_and_migrate() == "0001_initial"  # 重复启动不报错、不丢数据
    db.close()


def test_account_cookie_and_proxy_password_encrypted_at_rest(svc, settings):
    account_id = svc.add_account(
        "测试账号",
        {"hatch_sess": "SECRET-COOKIE-VALUE-123", "other": "abc"},
        proxy={"server": "socks5://127.0.0.1:1080", "username": "u1",
               "password": "PROXY-PASSWORD-456"},
    )
    raw = settings.db_path.read_bytes()
    # WAL 里也可能有数据，一并检查
    wal = settings.db_path.with_name(settings.db_path.name + "-wal")
    if wal.exists():
        raw += wal.read_bytes()
    assert b"SECRET-COOKIE-VALUE-123" not in raw
    assert b"PROXY-PASSWORD-456" not in raw
    # 后端内部可解密读回
    assert svc.get_account_cookies(account_id)["hatch_sess"] == "SECRET-COOKIE-VALUE-123"
    assert svc.get_proxy_password(account_id) == "PROXY-PASSWORD-456"
    # 对外列表不含 Cookie 值/密码
    listed = svc.list_accounts()[0]
    assert listed["essential_ok"] is True
    assert "hatch_sess" in listed["cookie_names"]
    assert listed["proxy"]["has_password"] is True
    assert "PROXY-PASSWORD-456" not in str(listed)


def test_api_key_only_hash_stored(svc, settings):
    _row, plaintext = svc.create_api_key("普通Key", ["api"])
    raw = settings.db_path.read_bytes()
    wal = settings.db_path.with_name(settings.db_path.name + "-wal")
    if wal.exists():
        raw += wal.read_bytes()
    assert plaintext.encode() not in raw
    auth = svc.authenticate(plaintext)
    assert auth is not None and auth[1] == {"api"}
    assert svc.authenticate("mbk_wrong") is None
    svc.revoke_api_key(_row.id)
    assert svc.authenticate(plaintext) is None


def test_task_persistence_and_idempotency(svc):
    task, created = svc.create_task("image", "一只猫", model_id="muse-image",
                                    idempotency_key="idem-1")
    assert created
    again, created2 = svc.create_task("image", "一只猫", model_id="muse-image",
                                      idempotency_key="idem-1")
    assert not created2 and again.id == task.id
    assert svc.update_task_status(task.id, "running", progress=40)
    assert svc.update_task_status(task.id, "succeeded", result={"url": "/v1/media/x.png"})
    got = svc.get_task(task.id)
    assert got["status"] == "succeeded" and got["progress"] == 100
    assert got["result"]["url"] == "/v1/media/x.png"
    assert len(got["events"]) >= 3


def test_restart_recovery(settings, svc):
    account_id = svc.add_account("重启账号", {"hatch_sess": "v1"})
    task, _ = svc.create_task("video", "海边日落", model_id="muse-video")
    svc.update_task_status(task.id, "running", progress=10)
    svc.set_setting("language", "en")
    svc.db.close()

    # 模拟重启：新 Database + 新 Services
    db2 = Database(settings)
    db2.init_and_migrate()
    svc2 = Services(db2, SecretBox(settings.data_dir))
    assert svc2.get_account_cookies(account_id)["hatch_sess"] == "v1"
    assert svc2.get_setting("language") == "en"
    recovered = svc2.recover_interrupted_tasks()
    assert recovered == 1
    assert svc2.get_task(task.id)["status"] == "failed"
    db2.close()


def test_backup_and_restore(settings, svc):
    svc.add_account("备份前账号", {"hatch_sess": "keep-me"})
    info = svc.db.backup(kind="manual")
    assert info["integrity_ok"] and info["size_bytes"] > 0
    # 备份后新增账号，恢复后应消失；备份前账号保留
    svc.add_account("备份后账号", {"hatch_sess": "gone"})
    assert len(svc.list_accounts()) == 2
    result = svc.db.restore(info["path"])
    assert result["integrity"]["ok"]
    labels = [a["label"] for a in svc.list_accounts()]
    assert labels == ["备份前账号"]
    # 恢复前自动备份存在
    assert result["pre_restore_backup"] is not None


def test_restore_rejects_corrupt_backup(settings, svc, tmp_path):
    svc.add_account("账号", {"hatch_sess": "x"})
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a sqlite database")
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        svc.db.restore(bad)
    assert len(svc.list_accounts()) == 1  # 原数据完好


def test_transaction_rollback(db, svc):
    svc.add_account("正常账号", {"hatch_sess": "x"})
    with pytest.raises(RuntimeError):
        with db.transaction() as s:
            s.add(Account(id="rollback1", label="应回滚"))
            s.flush()
            raise RuntimeError("boom")
    with db.session() as s:
        assert s.get(Account, "rollback1") is None
        assert s.scalar(select(Account).where(Account.label == "正常账号")) is not None


def test_media_index_and_scan(svc, settings):
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    f = settings.media_dir / "cat.png"
    f.write_bytes(b"\x89PNG fake image bytes")
    v = settings.media_dir / "clip.mp4"
    v.write_bytes(b"fake mp4 bytes")
    assert svc.scan_media_dir(settings.media_dir) == 2
    assert svc.scan_media_dir(settings.media_dir) == 0  # 重复扫描不重复登记
    media = svc.list_media()
    assert {m["filename"] for m in media} == {"cat.png", "clip.mp4"}
    assert {m["kind"] for m in media} == {"image", "video"}
    assert all(len(m["sha256"]) == 64 for m in media)


def test_log_redaction(svc):
    svc.log("INFO", "cookie: hatch_sess=TOPSECRET; authorization: Bearer mbk_abcdef123456 "
                    "password=hunter2 proxy http://user:p4ss@127.0.0.1:8080")
    logs = svc.list_logs(limit=5)
    text_all = " ".join(l["message"] for l in logs)
    for secret in ("TOPSECRET", "mbk_abcdef123456", "hunter2", "p4ss"):
        assert secret not in text_all
    assert "[REDACTED]" in text_all
    assert "TOPSECRET" not in redact("hatch_sess=TOPSECRET")


def test_settings_and_stats_and_usage(svc):
    svc.set_setting("max_concurrency", "8", "int")
    assert svc.get_setting("max_concurrency") == "8"
    svc.record_usage("chat", model_id="muse-spark", input_tokens=10, output_tokens=20)
    stats = svc.stats()
    assert stats["accounts"] == 0 and stats["api_keys"] == 0
    with svc.db.session() as s:
        assert s.execute(text("SELECT COUNT(*) FROM usage_records")).scalar() == 1
        assert s.execute(text("SELECT COUNT(*) FROM models")).scalar() == 3
