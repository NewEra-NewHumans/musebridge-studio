"""阶段 4 生成引擎接入测试：Worker 调度/换号/媒体保存/同步接口等待。

用注入的假引擎验证编排链路；真实 muse.ai 生成需真实账号+Chromium，真机验收。
"""
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.engine_pkg.engine import MuseAuthError
from app.main import create_app


class FakeEngine:
    """模拟原项目 MuseEngine 接口：chat_stream / generate。"""

    def __init__(self, settings, fail_accounts=()):
        self.settings = settings
        self.fail_accounts = set(fail_accounts)
        self.calls = []

    def start(self):
        pass

    def stop(self):
        pass

    def chat_stream(self, cookies, prompt, account_id=None, **kw):
        self.calls.append(("chat", account_id))
        if account_id in self.fail_accounts:
            raise MuseAuthError("登录失效")
        yield "你好"
        yield "，世界"

    def generate(self, cookies, prompt, expect="image", account_id=None,
                 on_progress=None, **kw):
        self.calls.append((expect, account_id))
        if account_id in self.fail_accounts:
            raise MuseAuthError("登录失效")
        if on_progress:
            on_progress(40)
        ext = "mp4" if expect == "video" else "png"
        path = self.settings.media_dir / f"fake-{expect}.{ext}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fake-media-bytes")
        return {"path": str(path), "filename": path.name, "kind": expect}


def setup(settings, fake):
    object.__setattr__(settings, "worker_enabled", True)
    client = TestClient(create_app(
        settings, engine_factory=lambda s, svc: fake))
    admin_key = (settings.data_dir / "INITIAL_ADMIN_KEY.txt").read_text(
        encoding="utf-8").strip().splitlines()[-1].strip()
    admin = {"Authorization": f"Bearer {admin_key}"}
    return client, admin


def add_account(client, admin, label):
    return client.post("/admin/accounts", headers=admin, json={
        "label": label, "cookies": {"hatch_sess": f"s-{label}"}}).json()["id"]


def wait_status(client, admin, task_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = client.get(f"/admin/tasks/{task_id}", headers=admin).json()
        if task["status"] in ("succeeded", "failed", "cancelled"):
            return task
        time.sleep(0.2)
    raise AssertionError(f"task {task_id} not finished: {task}")


def test_worker_executes_chat_image_video(settings):
    fake = FakeEngine(settings)
    client, admin = setup(settings, fake)
    add_account(client, admin, "A")

    chat = client.post("/v1/chat/completions", headers=admin, json={
        "model": "muse-spark",
        "messages": [{"role": "user", "content": "你好"}]})
    assert chat.status_code == 200
    assert chat.json()["choices"][0]["message"]["content"] == "你好，世界"

    stream = client.post("/v1/chat/completions", headers=admin, json={
        "model": "muse-spark", "stream": True,
        "messages": [{"role": "user", "content": "你好"}]})
    assert stream.status_code == 200
    assert "你好" in stream.text and "[DONE]" in stream.text

    image = client.post("/v1/images/generations", headers=admin,
                        json={"prompt": "猫"})
    assert image.status_code == 200
    assert image.json()["data"][0]["url"] == "/v1/media/fake-image.png"

    video = client.post("/v1/videos", headers=admin,
                        json={"prompt": "海", "duration": 6}).json()
    done = wait_status(client, admin, video["id"])
    assert done["status"] == "succeeded"
    content = client.get(f"/v1/videos/{video['id']}/content", headers=admin)
    assert content.status_code == 200 and content.content == b"fake-media-bytes"

    media = client.get("/admin/media/filtered", headers=admin).json()["media"]
    assert {m["filename"] for m in media} >= {"fake-image.png", "fake-video.mp4"}


def test_worker_rotates_account_on_auth_failure(settings):
    fake = FakeEngine(settings)
    client, admin = setup(settings, fake)
    first = add_account(client, admin, "坏账号")
    second = add_account(client, admin, "好账号")
    fake.fail_accounts = {first}

    task = client.post("/v1/tasks", headers=admin, json={
        "kind": "image", "prompt": "猫", "model_id": "muse-image"}).json()
    done = wait_status(client, admin, task["id"])
    assert done["status"] == "succeeded"
    assert done["account_id"] == second
    accounts = client.get("/admin/accounts", headers=admin).json()["accounts"]
    bad = [a for a in accounts if a["id"] == first][0]
    assert bad["ok"] is False


def test_no_account_task_fails_honestly(settings):
    fake = FakeEngine(settings)
    client, admin = setup(settings, fake)
    task = client.post("/v1/tasks", headers=admin, json={
        "kind": "image", "prompt": "猫", "model_id": "muse-image"}).json()
    done = wait_status(client, admin, task["id"])
    assert done["status"] == "failed"
    assert "无可用账号" in done["error"]
    assert fake.calls == []
