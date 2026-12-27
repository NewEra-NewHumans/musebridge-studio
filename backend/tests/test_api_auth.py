"""阶段 2 API 测试：管理/普通权限分离、默认回环、真实 HTTP 读写。"""
from fastapi.testclient import TestClient

from app.main import create_app


def make_client(settings):
    app = create_app(settings)
    client = TestClient(app)
    key_file = settings.data_dir / "INITIAL_ADMIN_KEY.txt"
    admin_key = key_file.read_text(encoding="utf-8").strip().splitlines()[-1].strip()
    return client, admin_key


def test_admin_and_api_scope_separation(settings):
    client, admin_key = make_client(settings)
    admin = {"Authorization": f"Bearer {admin_key}"}

    assert client.get("/healthz").status_code == 200
    assert client.get("/admin/status").status_code == 401  # 无 key
    assert client.get("/admin/status", headers=admin).status_code == 200

    # 创建普通 API Key
    resp = client.post("/admin/api-keys", headers=admin,
                       json={"name": "普通", "scopes": ["api", "tasks"]})
    assert resp.status_code == 200
    api_key = resp.json()["api_key"]
    user = {"Authorization": f"Bearer {api_key}"}

    # 普通 Key 不能访问管理接口
    assert client.get("/admin/status", headers=user).status_code == 403
    assert client.get("/admin/accounts", headers=user).status_code == 403
    assert client.post("/admin/backup", headers=user).status_code == 403
    # 普通 Key 可用普通 API
    assert client.get("/v1/models", headers=user).status_code == 200
    created = client.post("/v1/tasks", headers=user,
                          json={"kind": "image", "prompt": "猫", "model_id": "muse-image"})
    assert created.status_code == 200
    task_id = created.json()["id"]
    assert client.get(f"/v1/tasks/{task_id}", headers=user).json()["status"] == "queued"

    # 账号加密存储经 API 全链路
    resp = client.post("/admin/accounts", headers=admin, json={
        "label": "账号1", "cookies": {"hatch_sess": "SECRET123"},
        "proxy_server": "socks5://127.0.0.1:1080", "proxy_username": "u",
        "proxy_password": "p@ss"})
    assert resp.status_code == 200
    accounts = client.get("/admin/accounts", headers=admin).json()["accounts"]
    assert accounts[0]["essential_ok"] is True
    assert "SECRET123" not in str(accounts) and "p@ss" not in str(accounts)

    # 备份/完整性/日志接口
    backup = client.post("/admin/backup", headers=admin)
    assert backup.status_code == 200 and backup.json()["integrity_ok"] is True
    assert client.get("/admin/integrity", headers=admin).json()["ok"] is True
    assert client.get("/admin/logs", headers=admin).status_code == 200
    # 恢复只允许备份目录内文件
    assert client.post("/admin/restore", headers=admin,
                       json={"filename": "../../etc/passwd"}).status_code in (400, 404)


def test_default_host_is_loopback(settings):
    assert settings.host == "127.0.0.1"
    client, admin_key = make_client(settings)
    status = client.get("/admin/status",
                        headers={"Authorization": f"Bearer {admin_key}"}).json()
    assert status["host"] == "127.0.0.1"
    assert status["integrity"]["ok"] is True
    assert status["stats"]["api_keys"] >= 1
