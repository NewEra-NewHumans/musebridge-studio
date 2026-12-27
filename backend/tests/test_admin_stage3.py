"""阶段 3 管理后台接口测试：逐页按钮对应的真实 API。"""
from fastapi.testclient import TestClient

from app.main import create_app


def client_and_admin(settings):
    client = TestClient(create_app(settings))
    key = (settings.data_dir / "INITIAL_ADMIN_KEY.txt").read_text(
        encoding="utf-8").strip().splitlines()[-1].strip()
    return client, {"Authorization": f"Bearer {key}"}


def test_dashboard_accounts_tasks_media_scheduler_browser(settings):
    client, admin = client_and_admin(settings)

    # 工作台
    dash = client.get("/admin/dashboard", headers=admin)
    assert dash.status_code == 200
    assert dash.json()["accounts_total"] == 0

    # 账号中心：导入/批量导入/编辑/测试/代理/批量操作
    r = client.post("/admin/accounts", headers=admin, json={
        "label": "账号A", "cookies": {"hatch_sess": "s1"}})
    aid = r.json()["id"]
    r = client.post("/admin/accounts/import", headers=admin, json={
        "text": "账号B | hatch_sess=s2\n坏行没有cookie"})
    assert len(r.json()["added"]) == 1
    assert client.patch(f"/admin/accounts/{aid}", headers=admin,
                        json={"label": "账号A改名"}).status_code == 200
    test = client.post(f"/admin/accounts/{aid}/test", headers=admin).json()
    assert test["essential_ok"] is True and test["engine_pending"] is True
    assert client.put(f"/admin/accounts/{aid}/proxy", headers=admin, json={
        "server": "socks5://127.0.0.1:9", "username": "u", "password": "p"}).status_code == 200
    proxy_test = client.post(f"/admin/accounts/{aid}/proxy/test", headers=admin).json()
    assert proxy_test["ok"] is False  # 9 端口无代理，真实 TCP 失败
    batch = client.post("/admin/accounts/batch", headers=admin, json={
        "account_ids": [aid], "action": "disable"}).json()
    assert batch["done"] == 1
    dash = client.get("/admin/dashboard", headers=admin).json()
    assert dash["accounts_total"] == 2 and dash["accounts_ok"] == 1

    # 任务中心：创建/详细/重试/取消/删除
    task = client.post("/v1/tasks", headers=admin, json={
        "kind": "image", "prompt": "猫", "model_id": "muse-image"}).json()
    detailed = client.get("/admin/tasks/detailed", headers=admin).json()["tasks"]
    assert detailed[0]["id"] == task["id"] and detailed[0]["progress"] == 0
    retry = client.post(f"/admin/tasks/{task['id']}/retry", headers=admin).json()
    assert retry["status"] == "queued" and retry["attempt"] == 1
    assert client.post(f"/admin/tasks/{task['id']}/cancel", headers=admin).status_code == 200
    detail = client.get(f"/admin/tasks/{task['id']}", headers=admin).json()
    assert detail["status"] == "cancelled" and len(detail["events"]) >= 3
    assert client.delete(f"/admin/tasks/{task['id']}", headers=admin).status_code == 200

    # 媒体中心：真实文件登记后筛选/下载/删除
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    (settings.media_dir / "pic.png").write_bytes(b"png-bytes")
    (settings.media_dir / "clip.mp4").write_bytes(b"mp4-bytes")
    # 重启扫描补索引：直接调服务层等价路径用新 app
    client2, _ = client_and_admin(settings)
    media = client2.get("/admin/media/filtered?kind=image", headers=admin).json()["media"]
    assert [m["filename"] for m in media] == ["pic.png"]
    download = client2.get("/admin/media/file/pic.png?download=true", headers=admin)
    assert download.status_code == 200 and download.content == b"png-bytes"
    assert client2.delete(f"/admin/media/{media[0]['id']}", headers=admin).status_code == 200
    assert not (settings.media_dir / "pic.png").exists()

    # 智能调度
    sched = client.get("/admin/scheduler", headers=admin).json()
    assert sched["engine_pending"] is False
    updated = client.put("/admin/scheduler", headers=admin, json={
        "max_concurrency": 8, "paused": True}).json()
    assert updated["max_concurrency"] == 8 and updated["paused"] is True
    assert client.put("/admin/scheduler", headers=admin,
                      json={"max_concurrency": 99}).status_code == 400

    # 浏览器管理
    detect = client.get("/admin/browser/detect", headers=admin).json()
    assert "found" in detect
    profile = client.post("/admin/browser/profiles", headers=admin,
                          json={"name": "默认"}).json()
    assert client.get("/admin/browser/profiles", headers=admin).json()["profiles"]
    assert client.delete(f"/admin/browser/profiles/{profile['id']}",
                         headers=admin).status_code == 200

    # 日志中心
    logs = client.get("/admin/logs?level=INFO", headers=admin).json()["logs"]
    assert logs
    cleared = client.post("/admin/logs/clear?keep=5", headers=admin).json()
    assert cleared["kept"] == 5
