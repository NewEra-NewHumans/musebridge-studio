"""阶段 5 统一 AI API 测试：兼容接口/媒体/缩略图/API管理，全部真实接口。"""
import subprocess

from fastapi.testclient import TestClient

from app.main import create_app


def setup_client(settings):
    client = TestClient(create_app(settings))
    admin_key = (settings.data_dir / "INITIAL_ADMIN_KEY.txt").read_text(
        encoding="utf-8").strip().splitlines()[-1].strip()
    admin = {"Authorization": f"Bearer {admin_key}"}
    resp = client.post("/admin/api-keys", headers=admin,
                       json={"name": "普通", "scopes": ["api", "media"]})
    api_key = resp.json()["api_key"]
    return client, admin, {"Authorization": f"Bearer {api_key}"}, api_key


def test_compat_interfaces_real_responses(settings):
    client, admin, user, api_key = setup_client(settings)

    models = client.get("/v1/models", headers=user)
    assert models.status_code == 200
    assert {m["id"] for m in models.json()["data"]} >= {"muse-spark", "muse-image", "muse-video"}

    # 对话：无可用账号返回真实 503 错误，不模拟回复
    chat = client.post("/v1/chat/completions", headers=user, json={
        "model": "muse-spark", "messages": [{"role": "user", "content": "你好"}]})
    assert chat.status_code == 503
    assert "模拟" in chat.json()["error"]["message"]
    assert client.post("/v1/chat/completions", headers=user,
                       json={"messages": []}).status_code == 400

    # SSE 流式错误事件
    stream = client.post("/v1/chat/completions", headers=user, json={
        "model": "muse-spark", "stream": True,
        "messages": [{"role": "user", "content": "你好"}]})
    assert stream.status_code == 503  # 无账号时流式也如实报错

    resp = client.post("/v1/responses", headers=user, json={"input": "你好", "stream": True})
    assert resp.status_code == 503
    msg = client.post("/v1/messages", headers={"x-api-key": api_key}, json={
        "model": "muse-spark", "max_tokens": 100,
        "messages": [{"role": "user", "content": "你好"}]})
    assert msg.status_code == 503 and msg.json()["type"] == "error"

    # 图片：异步真实建任务，同步真实 503，参考素材超限 400
    img = client.post("/v1/images/generations", headers=user,
                      json={"prompt": "猫", "async": True})
    assert img.status_code == 202 and img.json()["status"] == "queued"
    got = client.get(f"/v1/images/tasks/{img.json()['id']}", headers=user)
    assert got.json()["kind"] == "image"
    assert client.post("/v1/images/generations", headers=user,
                       json={"prompt": "猫"}).status_code == 503
    assert client.post("/v1/images/generations", headers=user, json={
        "prompt": "猫", "images": ["x"] * 11}).status_code == 400

    # 图片编辑 multipart 真实上传保存参考素材
    edit = client.post("/v1/images/edits", headers=user,
                       data={"prompt": "改成水彩", "async": "true"},
                       files={"image": ("ref.png", b"fake-png", "image/png")})
    assert edit.status_code == 202
    assert list(settings.media_dir.glob("ref-*.png"))

    # 视频：创建/查询/content 未就绪 409
    video = client.post("/v1/videos", headers=user,
                        json={"prompt": "海边", "duration": 99}).json()
    assert video["duration"] == 30  # 钳制 4-30
    assert client.get(f"/v1/videos/{video['id']}", headers=user).json()["status"] == "queued"
    assert client.get(f"/v1/videos/{video['id']}/content",
                      headers=user).status_code == 409
    assert client.get("/v1/videos/task_missing", headers=user).status_code == 404

    # 无 key / 普通 key 权限
    assert client.get("/v1/models").status_code == 401
    assert client.get("/admin/usage", headers=user).status_code == 403


def test_media_thumbnail_metadata_and_auto_save(settings):
    client, admin, user, _key = setup_client(settings)
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    # 用 ffmpeg 真实生成一张图片和一段视频
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi",
                    "-i", "color=c=red:s=320x240", "-frames:v", "1", "-y",
                    str(settings.media_dir / "red.png")], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi",
                    "-i", "color=c=blue:s=320x240:r=10:d=1", "-y",
                    str(settings.media_dir / "blue.mp4")], check=True)
    client2 = TestClient(create_app(settings))  # 重启扫描补索引

    meta = client2.get("/v1/media/red.png/metadata", headers=user)
    assert meta.status_code == 200 and meta.json()["kind"] == "image"
    thumb = client2.get("/v1/media/red.png/thumbnail", headers=user)
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert len(thumb.content) > 100
    vthumb = client2.get("/v1/media/blue.mp4/thumbnail", headers=user)
    assert vthumb.status_code == 200 and len(vthumb.content) > 100
    media = client2.get("/v1/media/blue.mp4", headers=user)
    assert media.status_code == 200 and len(media.content) > 1000
    assert client2.get("/v1/media/nope.png", headers=user).status_code == 404

    # 自动保存：任务完成登记媒体后 content 可取
    video = client2.post("/v1/videos", headers=user, json={"prompt": "蓝"}).json()
    from app.config import Settings as _S
    from app.db import Database
    from app.security import SecretBox
    from app.services import Services
    db = Database(settings)
    svc = Services(db, SecretBox(settings.data_dir))
    svc.complete_task_with_media(video["id"], settings.media_dir / "blue.mp4", kind="video")
    content = client2.get(f"/v1/videos/{video['id']}/content", headers=user)
    assert content.status_code == 200
    assert content.headers["content-type"].startswith("video/mp4")
    db.close()


def test_api_management_usage_models_request_logs(settings):
    client, admin, user, api_key = setup_client(settings)
    client.get("/v1/models", headers=user)
    client.post("/v1/videos", headers=user, json={"prompt": "x"})

    usage = client.get("/admin/usage", headers=admin).json()["usage"]
    assert any(u["kind"] == "video" for u in usage)
    logs = client.get("/admin/request-logs", headers=admin).json()["logs"]
    assert any("/v1/models" in l["message"] for l in logs)

    models = client.get("/admin/models", headers=admin).json()["models"]
    assert len(models) == 3
    assert client.patch("/admin/models/muse-video", headers=admin,
                        json={"enabled": False}).status_code == 200
    ids = {m["id"] for m in client.get("/v1/models", headers=user).json()["data"]}
    assert "muse-video" not in ids

    keys = client.get("/admin/api-keys", headers=admin).json()["api_keys"]
    normal = [k for k in keys if k["name"] == "普通"][0]
    # 权限配置 + 禁用 + 删除分离
    assert client.patch(f"/admin/api-keys/{normal['id']}", headers=admin,
                        json={"scopes": ["api"]}).status_code == 200
    assert client.patch(f"/admin/api-keys/{normal['id']}", headers=admin,
                        json={"enabled": False}).status_code == 200
    assert client.get("/v1/models", headers=user).status_code == 401
    assert client.delete(f"/admin/api-keys/{normal['id']}/permanent",
                         headers=admin).status_code == 200
    keys = client.get("/admin/api-keys", headers=admin).json()["api_keys"]
    assert all(k["id"] != normal["id"] for k in keys)
