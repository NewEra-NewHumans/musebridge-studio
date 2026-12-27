"""阶段 7 安全验收：未授权/路径穿越/上传检查/日志脱敏/密钥不泄露。"""
from fastapi.testclient import TestClient

from app.main import create_app
from app.security import redact


def setup_client(settings):
    client = TestClient(create_app(settings))
    admin_key = (settings.data_dir / "INITIAL_ADMIN_KEY.txt").read_text(
        encoding="utf-8").strip().splitlines()[-1].strip()
    admin = {"Authorization": f"Bearer {admin_key}"}
    user_key = client.post("/admin/api-keys", headers=admin,
                           json={"name": "u", "scopes": ["api", "media"]}).json()["api_key"]
    return client, admin, {"Authorization": f"Bearer {user_key}"}, admin_key


def test_unauthorized_and_scope_isolation(settings):
    client, admin, user, _ = setup_client(settings)
    for path in ("/v1/models", "/admin/status", "/admin/accounts", "/admin/api-keys"):
        assert client.get(path).status_code == 401, path
    assert client.get("/v1/models", headers={
        "Authorization": "Bearer mbk_wrong"}).status_code == 401
    # 普通 key 不能进管理接口
    assert client.get("/admin/status", headers=user).status_code == 403
    assert client.post("/admin/backup", headers=user).status_code == 403


def test_path_traversal_blocked(settings):
    client, admin, user, _ = setup_client(settings)
    for name in ("..%2F..%2Fmusebridge.db", "..%5C..%5Csecret", "....//....//etc/passwd"):
        assert client.get(f"/v1/media/{name}", headers=user).status_code == 404
        assert client.get(f"/admin/media/file/{name}", headers=admin).status_code == 404
    # 恢复接口只允许备份目录内 basename
    resp = client.post("/admin/restore", headers=admin,
                       json={"filename": "../../musebridge.db"})
    assert resp.status_code in (400, 404)


def test_upload_limits_and_ref_validation(settings):
    client, admin, user, _ = setup_client(settings)
    big = b"x" * (41 * 1024 * 1024)
    resp = client.post("/v1/images/edits", headers=user,
                       data={"prompt": "x", "async": "true"},
                       files={"image": ("big.png", big, "image/png")})
    assert resp.status_code == 400
    resp = client.post("/v1/videos", headers=user, json={
        "prompt": "x", "videos": ["a"] * 11})
    assert resp.status_code == 400


def test_no_secret_leakage_in_responses_and_logs(settings):
    client, admin, user, admin_key = setup_client(settings)
    client.post("/admin/accounts", headers=admin, json={
        "label": "a", "cookies": {"hatch_sess": "TOPSECRETCOOKIE"}})
    accounts = client.get("/admin/accounts", headers=admin).text
    assert "TOPSECRETCOOKIE" not in accounts
    keys = client.get("/admin/api-keys", headers=admin).text
    assert admin_key not in keys
    logs = client.get("/admin/logs?limit=200", headers=admin).text
    assert "TOPSECRETCOOKIE" not in logs and admin_key not in logs
    # 数据库文件不含明文 Cookie
    raw = (settings.data_dir / "musebridge.db").read_bytes()
    assert b"TOPSECRETCOOKIE" not in raw


def test_log_redaction_unit():
    text = redact("Authorization: Bearer mbk_abcdef0123456789 hatch_sess=xyz password=hunter2")
    assert "mbk_abcdef" not in text
    assert "xyz" not in text.split("hatch_sess=")[-1][:4] or "***" in text
    assert "hunter2" not in text
