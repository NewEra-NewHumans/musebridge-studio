"""MuseBridge Studio 后端入口（阶段 2：数据库与后端系统）。

- 默认监听 127.0.0.1；管理接口额外校验来源为本机回环。
- 管理 API（/admin/*）需 admin scope；普通 API（/v1/*）需 api/tasks 等 scope，
  普通 Key 无法访问管理接口（权限分离，修复原项目单 key 全权问题）。
- 启动：自动迁移 → 种子数据 → 中断任务恢复 → 媒体目录补索引 → 完整性检查。
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings
from .db import Database
from .security import SecretBox, redact
from .services import Services

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


class AccountIn(BaseModel):
    label: str = ""
    cookies: dict[str, str]
    proxy_server: str = ""
    proxy_username: str = ""
    proxy_password: str = ""


class ApiKeyIn(BaseModel):
    name: str = ""
    scopes: list[str] = Field(default_factory=lambda: ["api"])


class TaskIn(BaseModel):
    kind: str
    prompt: str = ""
    model_id: str | None = None


class SettingIn(BaseModel):
    value: str
    value_type: str = "string"


class RestoreIn(BaseModel):
    filename: str


class AccountPatchIn(BaseModel):
    label: str | None = None
    enabled: bool | None = None
    note: str | None = None


class ProxyIn(BaseModel):
    server: str = ""
    username: str = ""
    password: str | None = None


class BatchIn(BaseModel):
    account_ids: list[str]
    action: str


class ImportIn(BaseModel):
    text: str


class CookiesIn(BaseModel):
    cookies: dict[str, str]


class SchedulerIn(BaseModel):
    max_concurrency: int | None = None
    queue_timeout_s: int | None = None
    paused: bool | None = None


class ProfileIn(BaseModel):
    name: str = ""
    account_id: str | None = None


class ApiKeyPatchIn(BaseModel):
    enabled: bool | None = None
    name: str | None = None
    scopes: list[str] | None = None


class ModelPatchIn(BaseModel):
    enabled: bool | None = None
    display_name: str | None = None


def create_app(settings: Settings | None = None, engine_factory=None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.ensure_dirs()
    db = Database(settings)
    revision = db.init_and_migrate()
    box = SecretBox(settings.data_dir)
    svc = Services(db, box)
    svc.seed_defaults()
    recovered = svc.recover_interrupted_tasks()
    scanned = svc.scan_media_dir(settings.media_dir)
    integrity = db.integrity_check()
    initial_admin_key = svc.ensure_admin_key()
    svc.log("INFO", f"backend started version={__version__} revision={revision} "
                    f"recovered_tasks={recovered} media_indexed={scanned} "
                    f"integrity_ok={integrity['ok']} secret_protection={box.protection}")
    from .worker import GenerationWorker
    worker = GenerationWorker(settings, svc, engine_factory=engine_factory)
    if settings.worker_enabled:
        worker.start()
    if initial_admin_key:
        # 明文只交付一次：写入仅当前用户可读文件，日志不记录明文
        key_file = settings.data_dir / "INITIAL_ADMIN_KEY.txt"
        key_file.write_text(
            "MuseBridge Studio 初始管理密钥（只显示这一次，请妥善保存后删除本文件）\n"
            f"{initial_admin_key}\n", encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
        svc.log("WARN", "initial admin key generated; see INITIAL_ADMIN_KEY.txt in data dir")

    app = FastAPI(title="MuseBridge Studio", version=__version__)
    app.state.settings = settings
    app.state.db = db
    app.state.services = svc
    app.state.secret_box = box

    # ---------------------------------------------------------- 鉴权
    def _extract_key(authorization: str | None, x_api_key: str | None) -> str | None:
        if x_api_key:
            return x_api_key
        if authorization and authorization.lower().startswith("bearer "):
            return authorization[7:].strip()
        return None

    def require_scope(*allowed: str):
        def dep(request: Request,
                authorization: str | None = Header(default=None),
                x_api_key: str | None = Header(default=None)):
            auth = svc.authenticate(_extract_key(authorization, x_api_key))
            if auth is None:
                raise HTTPException(401, "invalid or missing api key")
            key_row, scopes = auth
            if "admin" in scopes or scopes.intersection(allowed):
                return key_row, scopes
            raise HTTPException(403, f"requires scope: {'/'.join(allowed)}")
        return dep

    def require_admin(request: Request,
                      authorization: str | None = Header(default=None),
                      x_api_key: str | None = Header(default=None)):
        client_host = request.client.host if request.client else ""
        if client_host not in LOOPBACK and not (
                settings.allow_testclient and client_host == "testclient"):
            raise HTTPException(403, "admin API is loopback-only")
        auth = svc.authenticate(_extract_key(authorization, x_api_key))
        if auth is None:
            raise HTTPException(401, "invalid or missing api key")
        key_row, scopes = auth
        if "admin" not in scopes:
            raise HTTPException(403, "requires admin scope")
        return key_row, scopes

    # ---------------------------------------------------------- 基础
    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "version": __version__}

    @app.get("/v1/models", dependencies=[Depends(require_scope("api"))])
    def models():
        from sqlalchemy import select
        from .models import Model
        with db.session() as s:
            rows = s.scalars(select(Model).where(Model.enabled.is_(True))).all()
            return {"object": "list", "data": [
                {"id": m.id, "object": "model", "capability": m.capability} for m in rows]}

    @app.post("/v1/tasks")
    def create_task(body: TaskIn, auth=Depends(require_scope("api", "tasks")),
                    idempotency_key: str | None = Header(default=None)):
        key_row, _scopes = auth
        if body.kind not in ("chat", "image", "video"):
            raise HTTPException(400, "kind must be chat/image/video")
        task, created = svc.create_task(body.kind, body.prompt, model_id=body.model_id,
                                        api_key_id=key_row.id,
                                        idempotency_key=idempotency_key)
        return {"id": task.id, "status": task.status, "created": created}

    @app.get("/v1/tasks/{task_id}", dependencies=[Depends(require_scope("api", "tasks"))])
    def get_task(task_id: str):
        task = svc.get_task(task_id)
        if task is None:
            raise HTTPException(404, "task not found")
        return task

    # ---------------------------------------------------------- 管理
    @app.get("/admin/status", dependencies=[Depends(require_admin)])
    def admin_status():
        return {"version": __version__, "revision": db.current_revision(),
                "host": settings.host, "port": settings.port,
                "secret_protection": box.protection,
                "integrity": db.integrity_check(), "stats": svc.stats()}

    @app.get("/admin/accounts", dependencies=[Depends(require_admin)])
    def admin_accounts():
        return {"accounts": svc.list_accounts()}

    @app.post("/admin/accounts", dependencies=[Depends(require_admin)])
    def admin_add_account(body: AccountIn):
        if not body.cookies:
            raise HTTPException(400, "cookies required")
        proxy = None
        if body.proxy_server:
            proxy = {"server": body.proxy_server, "username": body.proxy_username,
                     "password": body.proxy_password}
        account_id = svc.add_account(body.label, body.cookies, proxy=proxy)
        return {"id": account_id}

    @app.delete("/admin/accounts/{account_id}", dependencies=[Depends(require_admin)])
    def admin_delete_account(account_id: str):
        if not svc.delete_account(account_id):
            raise HTTPException(404, "account not found")
        return {"deleted": account_id}

    @app.get("/admin/api-keys", dependencies=[Depends(require_admin)])
    def admin_list_keys():
        return {"api_keys": svc.list_api_keys()}

    @app.post("/admin/api-keys", dependencies=[Depends(require_admin)])
    def admin_create_key(body: ApiKeyIn):
        row, plaintext = svc.create_api_key(body.name, body.scopes)
        return {"id": row.id, "name": body.name, "scopes": body.scopes,
                "api_key": plaintext, "note": "明文只显示这一次，数据库只存哈希"}

    @app.delete("/admin/api-keys/{key_id}", dependencies=[Depends(require_admin)])
    def admin_revoke_key(key_id: str):
        if not svc.revoke_api_key(key_id):
            raise HTTPException(404, "api key not found")
        return {"revoked": key_id}

    @app.get("/admin/update/check", dependencies=[Depends(require_admin)])
    def admin_update_check():
        """查 GitHub 最新 Release（软件内推送更新的检查端）。"""
        import json as _json
        import platform as _platform
        import urllib.request as _rq
        from . import __version__ as _ver
        url = "https://api.github.com/repos/NewEra-NewHumans/musebridge-studio/releases/latest"
        req = _rq.Request(url, headers={"User-Agent": "MuseBridgeStudio",
                                        "Accept": "application/vnd.github+json"})
        try:
            with _rq.urlopen(req, timeout=15) as resp:
                info = _json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return {"configured": True, "error": f"检查更新失败：{exc}",
                    "current_version": _ver}
        version = (info.get("tag_name") or "").lstrip("v")
        def _vt(v):
            return tuple(int("".join(c for c in p if c.isdigit()) or 0)
                         for p in v.split("."))
        system = _platform.system()
        suffix = ("windows-x64-setup.exe" if system == "Windows"
                  else "macos-arm64.dmg" if system == "Darwin" else "")
        asset = next((a for a in info.get("assets", [])
                      if suffix and a["name"].endswith(suffix)), None)
        return {"configured": True, "current_version": _ver, "version": version,
                "has_update": bool(version) and _vt(version) > _vt(_ver),
                "installer_url": (asset or {}).get("browser_download_url", ""),
                "installer_name": (asset or {}).get("name", ""),
                "release_url": info.get("html_url", ""),
                "notes": (info.get("body") or "")[:2000]}

    @app.post("/admin/update/apply", dependencies=[Depends(require_admin)])
    def admin_update_apply():
        """下载最新安装包并启动安装（Windows 静默安装 / macOS 打开 dmg）。"""
        import hashlib as _hl
        import platform as _platform
        import subprocess as _sp
        import sys as _sys
        import urllib.request as _rq
        info = admin_update_check()
        if info.get("error"):
            return info
        if not info.get("has_update") or not info.get("installer_url"):
            return {"applied": False, "message": "已是最新版本", **info}
        dest_dir = settings.data_dir / "updates"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / (info["installer_name"] or "update-installer")
        with _rq.urlopen(info["installer_url"], timeout=300) as resp, open(dest, "wb") as fh:
            while chunk := resp.read(1024 * 256):
                fh.write(chunk)
        system = _platform.system()
        if system == "Windows":
            _sp.Popen([str(dest), "/SILENT"], close_fds=True)
        elif system == "Darwin":
            _sp.Popen(["open", str(dest)], close_fds=True)
        else:
            return {"applied": False, "message": f"已下载到 {dest}，请手动安装", **info}
        return {"applied": True, "message": "安装程序已启动，完成后重新打开软件", **info}

    @app.get("/admin/settings", dependencies=[Depends(require_admin)])
    def admin_settings():
        return {"settings": svc.list_settings()}

    @app.put("/admin/settings/{key}", dependencies=[Depends(require_admin)])
    def admin_put_setting(key: str, body: SettingIn):
        svc.set_setting(key, body.value, body.value_type)
        return {"key": key, "value": body.value}

    @app.get("/admin/tasks", dependencies=[Depends(require_admin)])
    def admin_tasks(limit: int = 50, status: str | None = None):
        return {"tasks": svc.list_tasks(limit=limit, status=status)}

    @app.get("/admin/media", dependencies=[Depends(require_admin)])
    def admin_media(kind: str | None = None, limit: int = 200):
        return {"media": svc.list_media(kind=kind, limit=limit)}

    @app.get("/admin/logs", dependencies=[Depends(require_admin)])
    def admin_logs(limit: int = 100, level: str | None = None):
        return {"logs": svc.list_logs(limit=limit, level=level)}

    @app.get("/admin/integrity", dependencies=[Depends(require_admin)])
    def admin_integrity():
        return db.integrity_check()

    @app.post("/admin/backup", dependencies=[Depends(require_admin)])
    def admin_backup():
        info = db.backup(kind="manual")
        svc.log("INFO", f"backup created file={info['filename']} size={info['size_bytes']}")
        return info

    @app.get("/admin/backups", dependencies=[Depends(require_admin)])
    def admin_backups():
        from sqlalchemy import select
        from .models import BackupRecord
        with db.session() as s:
            rows = s.scalars(select(BackupRecord).order_by(BackupRecord.id.desc())).all()
            return {"backups": [{"id": r.id, "filename": r.filename, "kind": r.kind,
                                 "size_bytes": r.size_bytes, "sha256": r.sha256,
                                 "integrity_ok": r.integrity_ok} for r in rows]}

    @app.post("/admin/restore", dependencies=[Depends(require_admin)])
    def admin_restore(body: RestoreIn):
        # 只允许恢复备份目录内的文件，防路径穿越
        candidate = (settings.backup_dir / Path(body.filename).name).resolve()
        if settings.backup_dir.resolve() not in candidate.parents:
            raise HTTPException(400, "invalid backup filename")
        try:
            result = db.restore(candidate)
        except FileNotFoundError:
            raise HTTPException(404, "backup not found")
        except ValueError as exc:
            raise HTTPException(400, redact(str(exc)))
        svc.log("WARN", f"database restored from {candidate.name}")
        return {"restored": candidate.name, "integrity_ok": result["integrity"]["ok"]}

    # ---------------------------------------------------------- 阶段3 管理后台接口
    @app.get("/admin/dashboard", dependencies=[Depends(require_admin)])
    def admin_dashboard():
        return svc.dashboard()

    @app.patch("/admin/accounts/{account_id}", dependencies=[Depends(require_admin)])
    def admin_patch_account(account_id: str, body: AccountPatchIn):
        if not svc.update_account(account_id, label=body.label, enabled=body.enabled, note=body.note):
            raise HTTPException(404, "account not found")
        return {"updated": account_id}

    @app.post("/admin/accounts/{account_id}/cookies", dependencies=[Depends(require_admin)])
    def admin_update_cookies(account_id: str, body: CookiesIn):
        if not svc.update_account_cookies(account_id, body.cookies):
            raise HTTPException(404, "account not found")
        return {"updated": account_id}

    @app.post("/admin/accounts/{account_id}/test", dependencies=[Depends(require_admin)])
    def admin_test_account(account_id: str):
        result = svc.test_account_local(account_id)
        if result is None:
            raise HTTPException(404, "account not found")
        return result

    @app.put("/admin/accounts/{account_id}/proxy", dependencies=[Depends(require_admin)])
    def admin_set_proxy(account_id: str, body: ProxyIn):
        if not svc.set_account_proxy(account_id, body.server, body.username, body.password):
            raise HTTPException(404, "account not found")
        return {"updated": account_id}

    @app.post("/admin/accounts/{account_id}/proxy/test", dependencies=[Depends(require_admin)])
    def admin_test_proxy(account_id: str):
        result = svc.test_proxy_tcp(account_id)
        if result is None:
            raise HTTPException(404, "proxy not configured")
        return result

    @app.post("/admin/accounts/batch", dependencies=[Depends(require_admin)])
    def admin_batch_accounts(body: BatchIn):
        if body.action not in ("enable", "disable", "delete", "test"):
            raise HTTPException(400, "action must be enable/disable/delete/test")
        return svc.batch_accounts(body.account_ids, body.action)

    @app.post("/admin/accounts/import", dependencies=[Depends(require_admin)])
    def admin_import_accounts(body: ImportIn):
        return svc.import_accounts_batch(body.text)

    @app.get("/admin/tasks/detailed", dependencies=[Depends(require_admin)])
    def admin_tasks_detailed(limit: int = 100, status: str | None = None, kind: str | None = None):
        return {"tasks": svc.list_tasks_detailed(limit=limit, status=status, kind=kind)}

    @app.get("/admin/tasks/{task_id}", dependencies=[Depends(require_admin)])
    def admin_task_detail(task_id: str):
        task = svc.get_task(task_id)
        if task is None:
            raise HTTPException(404, "task not found")
        return task

    @app.post("/admin/tasks/{task_id}/retry", dependencies=[Depends(require_admin)])
    def admin_retry_task(task_id: str):
        try:
            result = svc.retry_task(task_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        if result is None:
            raise HTTPException(404, "task not found")
        return result

    @app.post("/admin/tasks/{task_id}/cancel", dependencies=[Depends(require_admin)])
    def admin_cancel_task(task_id: str):
        if not svc.cancel_task(task_id):
            raise HTTPException(409, "task cannot be cancelled")
        return {"cancelled": task_id}

    @app.delete("/admin/tasks/{task_id}", dependencies=[Depends(require_admin)])
    def admin_delete_task(task_id: str):
        if not svc.delete_task(task_id):
            raise HTTPException(404, "task not found")
        return {"deleted": task_id}

    @app.get("/admin/media/filtered", dependencies=[Depends(require_admin)])
    def admin_media_filtered(kind: str | None = None, date: str | None = None,
                             task_id: str | None = None, limit: int = 200):
        return {"media": svc.list_media_filtered(kind=kind, date=date, task_id=task_id, limit=limit)}

    @app.get("/admin/media/file/{filename}", dependencies=[Depends(require_admin)])
    def admin_media_file(filename: str, download: bool = False):
        from fastapi.responses import FileResponse
        target = (settings.media_dir / Path(filename).name).resolve()
        if settings.media_dir.resolve() not in target.parents or not target.exists():
            raise HTTPException(404, "media not found")
        return FileResponse(target, filename=target.name if download else None)

    @app.delete("/admin/media/{media_id}", dependencies=[Depends(require_admin)])
    def admin_delete_media(media_id: str):
        if not svc.delete_media(media_id, settings.media_dir):
            raise HTTPException(404, "media not found")
        return {"deleted": media_id}

    @app.get("/admin/scheduler", dependencies=[Depends(require_admin)])
    def admin_scheduler():
        return svc.scheduler_status()

    @app.put("/admin/scheduler", dependencies=[Depends(require_admin)])
    def admin_put_scheduler(body: SchedulerIn):
        if body.max_concurrency is not None:
            if not 1 <= body.max_concurrency <= 32:
                raise HTTPException(400, "max_concurrency 1-32")
            svc.set_setting("max_concurrency", str(body.max_concurrency), "int")
        if body.queue_timeout_s is not None:
            if not 0 <= body.queue_timeout_s <= 86400:
                raise HTTPException(400, "queue_timeout_s 0-86400")
            svc.set_setting("queue_timeout_s", str(body.queue_timeout_s), "int")
        if body.paused is not None:
            svc.set_setting("scheduler_paused", "1" if body.paused else "0", "bool")
        return svc.scheduler_status()

    @app.get("/admin/browser/detect", dependencies=[Depends(require_admin)])
    def admin_browser_detect():
        return svc.detect_chromium()

    @app.get("/admin/browser/profiles", dependencies=[Depends(require_admin)])
    def admin_browser_profiles():
        return {"profiles": svc.list_browser_profiles()}

    @app.post("/admin/browser/profiles", dependencies=[Depends(require_admin)])
    def admin_create_profile(body: ProfileIn):
        return svc.create_browser_profile(body.name, settings.profile_root, body.account_id)

    @app.delete("/admin/browser/profiles/{profile_id}", dependencies=[Depends(require_admin)])
    def admin_delete_profile(profile_id: str):
        if not svc.delete_browser_profile(profile_id):
            raise HTTPException(404, "profile not found")
        return {"deleted": profile_id, "note": "只删记录，磁盘 profile 保留"}

    @app.post("/admin/logs/clear", dependencies=[Depends(require_admin)])
    def admin_clear_logs(keep: int = 200):
        from sqlalchemy import delete as sa_delete, select as sa_select
        from .models import SystemLog
        with db.transaction() as s:
            ids = s.scalars(sa_select(SystemLog.id).order_by(SystemLog.id.desc())
                            .offset(max(keep, 0))).all()
            if ids:
                s.execute(sa_delete(SystemLog).where(SystemLog.id.in_(ids)))
            return {"deleted": len(ids), "kept": keep}

    # ---------------------------------------------------------- 阶段5：统一 AI API（原项目兼容）
    import json as _json
    import time as _time
    from fastapi.responses import JSONResponse, StreamingResponse

    ENGINE_PENDING = "无可用账号或生成 Worker 未启用，无法执行生成（不返回模拟结果）"

    def wait_task(task_id: str, timeout_s: float = 660.0) -> dict:
        """同步接口等待 Worker 执行完成，返回最终任务状态。"""
        import time as _t
        deadline = _t.time() + timeout_s
        while _t.time() < deadline:
            task = svc.get_task(task_id)
            if task and task["status"] in ("succeeded", "failed", "cancelled"):
                return task
            _t.sleep(0.5)
        return svc.get_task(task_id) or {"status": "running"}

    def engine_ready() -> bool:
        return settings.worker_enabled and bool(svc.schedulable_accounts())

    def openai_error(status: int, message: str, err_type: str = "server_error"):
        return JSONResponse(status_code=status, content={
            "error": {"message": message, "type": err_type, "param": None, "code": status}})

    @app.middleware("http")
    async def request_log_middleware(request: Request, call_next):
        started = _time.time()
        response = await call_next(request)
        if request.url.path.startswith(("/v1/", "/admin/")):
            try:
                svc.log("INFO",
                        f"{request.method} {request.url.path} -> {response.status_code} "
                        f"{int((_time.time() - started) * 1000)}ms",
                        logger="http")
            except Exception:
                pass
        return response

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request, auth=Depends(require_scope("api", "chat"))):
        body = await request.json()
        messages = body.get("messages") or []
        if not messages:
            return openai_error(400, "messages required", "invalid_request_error")
        model = svc.resolve_model(body.get("model"), "chat")
        prompt = "\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}"
                            for m in messages if isinstance(m, dict))
        if not engine_ready():
            return openai_error(503, ENGINE_PENDING)
        task, _ = svc.create_task("chat", prompt, model_id=model, api_key_id=auth[0].id)
        svc.record_usage("chat", model_id=model, api_key_id=auth[0].id, task_id=task.id)
        if body.get("stream"):
            def gen():
                sent = ""
                import time as _t
                deadline = _t.time() + 660
                while _t.time() < deadline:
                    current = svc.get_task(task.id) or {}
                    result = current.get("result") or {}
                    text = result.get("partial_text") or result.get("text") or ""
                    if len(text) > len(sent):
                        delta = text[len(sent):]
                        sent = text
                        yield "data: " + _json.dumps({"id": task.id, "object": "chat.completion.chunk",
                            "model": model, "choices": [{"index": 0, "delta": {"content": delta},
                            "finish_reason": None}]}, ensure_ascii=False) + "\n\n"
                    if current.get("status") in ("succeeded", "failed", "cancelled"):
                        if current["status"] != "succeeded":
                            yield "data: " + _json.dumps({"error": {
                                "message": current.get("error") or "生成失败",
                                "type": "server_error", "code": 503}}, ensure_ascii=False) + "\n\n"
                        break
                    _t.sleep(0.3)
                yield "data: [DONE]\n\n"
            return StreamingResponse(gen(), media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache",
                                              "X-Accel-Buffering": "no"})
        done = wait_task(task.id)
        if done["status"] != "succeeded":
            return openai_error(503, done.get("error") or "生成失败")
        text = (done.get("result") or {}).get("text", "")
        return {"id": task.id, "object": "chat.completion", "model": model,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}

    @app.post("/v1/responses")
    async def responses_api(request: Request, auth=Depends(require_scope("api", "chat"))):
        body = await request.json()
        if body.get("input") in (None, "", []):
            return openai_error(400, "input required", "invalid_request_error")
        model = svc.resolve_model(body.get("model"), "chat")
        if not engine_ready():
            return openai_error(503, ENGINE_PENDING)
        prompt = body["input"] if isinstance(body["input"], str) else _json.dumps(body["input"], ensure_ascii=False)
        task, _ = svc.create_task("chat", prompt, model_id=model, api_key_id=auth[0].id)
        svc.record_usage("responses", model_id=model, api_key_id=auth[0].id, task_id=task.id)
        if body.get("stream"):
            def gen():
                done = wait_task(task.id)
                if done["status"] != "succeeded":
                    yield "event: response.failed\ndata: " + _json.dumps({
                        "type": "response.failed",
                        "response": {"status": "failed", "model": model,
                                     "error": {"message": done.get("error") or "生成失败"}}},
                        ensure_ascii=False) + "\n\n"
                    return
                text = (done.get("result") or {}).get("text", "")
                yield "event: response.output_text.delta\ndata: " + _json.dumps({
                    "type": "response.output_text.delta", "delta": text},
                    ensure_ascii=False) + "\n\n"
                yield "event: response.completed\ndata: " + _json.dumps({
                    "type": "response.completed",
                    "response": {"id": task.id, "status": "completed", "model": model,
                                 "output_text": text}}, ensure_ascii=False) + "\n\n"
            return StreamingResponse(gen(), media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache",
                                              "X-Accel-Buffering": "no"})
        done = wait_task(task.id)
        if done["status"] != "succeeded":
            return openai_error(503, done.get("error") or "生成失败")
        text = (done.get("result") or {}).get("text", "")
        return {"id": task.id, "object": "response", "status": "completed", "model": model,
                "output": [{"type": "message", "role": "assistant",
                            "content": [{"type": "output_text", "text": text}]}],
                "output_text": text}

    @app.post("/v1/messages")
    async def anthropic_messages(request: Request, auth=Depends(require_scope("api", "chat"))):
        body = await request.json()
        if not body.get("messages"):
            return JSONResponse(status_code=400, content={
                "type": "error",
                "error": {"type": "invalid_request_error", "message": "messages required"}})
        model = svc.resolve_model(body.get("model"), "chat")
        if not engine_ready():
            return JSONResponse(status_code=503, content={
                "type": "error", "error": {"type": "api_error", "message": ENGINE_PENDING}})
        prompt = "\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}"
                            for m in body["messages"] if isinstance(m, dict))
        task, _ = svc.create_task("chat", prompt, model_id=model, api_key_id=auth[0].id)
        svc.record_usage("messages", model_id=model, api_key_id=auth[0].id, task_id=task.id)
        if body.get("stream"):
            def gen():
                done = wait_task(task.id)
                if done["status"] != "succeeded":
                    yield "event: error\ndata: " + _json.dumps({
                        "type": "error",
                        "error": {"type": "api_error",
                                  "message": done.get("error") or "生成失败"}},
                        ensure_ascii=False) + "\n\n"
                    return
                text = (done.get("result") or {}).get("text", "")
                yield "event: message_start\ndata: " + _json.dumps({
                    "type": "message_start",
                    "message": {"id": task.id, "type": "message", "role": "assistant",
                                "model": model}}, ensure_ascii=False) + "\n\n"
                yield "event: content_block_delta\ndata: " + _json.dumps({
                    "type": "content_block_delta", "index": 0,
                    "delta": {"type": "text_delta", "text": text}},
                    ensure_ascii=False) + "\n\n"
                yield "event: message_stop\ndata: " + _json.dumps(
                    {"type": "message_stop"}, ensure_ascii=False) + "\n\n"
            return StreamingResponse(gen(), media_type="text/event-stream; charset=utf-8",
                                     headers={"Cache-Control": "no-cache",
                                              "X-Accel-Buffering": "no"})
        done = wait_task(task.id)
        if done["status"] != "succeeded":
            return JSONResponse(status_code=503, content={
                "type": "error",
                "error": {"type": "api_error", "message": done.get("error") or "生成失败"}})
        text = (done.get("result") or {}).get("text", "")
        return {"id": task.id, "type": "message", "role": "assistant", "model": model,
                "content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 0, "output_tokens": 0}}

    def _validate_refs(body: dict):
        refs = []
        for field in ("images", "videos", "audios", "files"):
            value = body.get(field) or []
            if isinstance(value, list):
                refs.extend(value)
        if body.get("image") or body.get("reference_image"):
            refs.append(body.get("image") or body.get("reference_image"))
        if len(refs) > 10:
            return "参考素材最多 10 个"
        return None

    @app.post("/v1/images/generations")
    async def images_generations(request: Request, auth=Depends(require_scope("api", "image"))):
        body = await request.json()
        if not body.get("prompt"):
            return openai_error(400, "prompt required", "invalid_request_error")
        err = _validate_refs(body)
        if err:
            return openai_error(400, err, "invalid_request_error")
        model = svc.resolve_model(body.get("model"), "image")
        task, _created = svc.create_task("image", body["prompt"], model_id=model,
                                         api_key_id=auth[0].id,
                                         idempotency_key=request.headers.get("idempotency-key"))
        svc.record_usage("image", model_id=model, api_key_id=auth[0].id, task_id=task.id)
        if body.get("async"):
            return JSONResponse(status_code=202, content={
                "id": task.id, "task_id": task.id, "object": "image.task",
                "status": task.status, "progress": 0})
        if not engine_ready():
            return openai_error(503, ENGINE_PENDING + f"；任务已排队 {task.id}")
        done = wait_task(task.id)
        if done["status"] != "succeeded":
            return openai_error(503, done.get("error") or "生成失败")
        url = (done.get("result") or {}).get("url", "")
        return {"created": int(_time.time()), "data": [{"url": url}], "task_id": task.id}

    @app.post("/v1/images/tasks", status_code=202)
    async def create_image_task(request: Request, auth=Depends(require_scope("api", "image"))):
        body = await request.json()
        if not body.get("prompt"):
            return openai_error(400, "prompt required", "invalid_request_error")
        err = _validate_refs(body)
        if err:
            return openai_error(400, err, "invalid_request_error")
        model = svc.resolve_model(body.get("model"), "image")
        task, created = svc.create_task("image", body["prompt"], model_id=model,
                                        api_key_id=auth[0].id,
                                        idempotency_key=request.headers.get("idempotency-key"))
        return {"id": task.id, "task_id": task.id, "object": "image.task",
                "status": task.status, "progress": task.progress, "created": created}

    @app.get("/v1/images/tasks/{task_id}", dependencies=[Depends(require_scope("api", "image"))])
    def get_image_task(task_id: str):
        task = svc.get_task(task_id)
        if task is None or task["kind"] != "image":
            return openai_error(404, "task not found", "not_found_error")
        return task

    @app.post("/v1/images/edits")
    async def images_edits(request: Request, auth=Depends(require_scope("api", "image"))):
        content_type = request.headers.get("content-type", "")
        prompt = "编辑这张图片"
        ref_count = 0
        if "multipart/form-data" in content_type:
            form = await request.form()
            prompt = str(form.get("prompt") or prompt)
            uploads = []
            for field in ("image", "image[]", "video", "audio", "file"):
                uploads.extend(form.getlist(field))
            ref_count = len(uploads)
            if ref_count > 10:
                return openai_error(400, "参考素材最多 10 个", "invalid_request_error")
            for up in uploads:
                data = await up.read()
                if len(data) > 40 * 1024 * 1024:
                    return openai_error(400, "单个参考素材超过 40MiB", "invalid_request_error")
                # 参考素材真实保存到媒体目录并登记索引
                safe_name = f"ref-{task_ref_name(up.filename)}"
                target = settings.media_dir / safe_name
                target.write_bytes(data)
                svc.register_media(target, kind="file")
            is_async = str(form.get("async") or "").lower() in ("1", "true")
        else:
            body = await request.json()
            prompt = body.get("prompt") or prompt
            err = _validate_refs(body)
            if err:
                return openai_error(400, err, "invalid_request_error")
            is_async = bool(body.get("async"))
        task, _created = svc.create_task("image", prompt, model_id="muse-image",
                                         api_key_id=auth[0].id)
        if is_async:
            return JSONResponse(status_code=202, content={
                "id": task.id, "task_id": task.id, "object": "image.task",
                "status": task.status, "progress": 0})
        if not engine_ready():
            return openai_error(503, ENGINE_PENDING + f"；任务已排队 {task.id}")
        done = wait_task(task.id)
        if done["status"] != "succeeded":
            return openai_error(503, done.get("error") or "生成失败")
        url = (done.get("result") or {}).get("url", "")
        return {"created": int(_time.time()), "data": [{"url": url}], "task_id": task.id}

    def task_ref_name(filename: str | None) -> str:
        import secrets as _secrets
        name = Path(filename or "upload.bin").name
        return f"{_secrets.token_hex(6)}-{name}"

    @app.post("/v1/videos")
    @app.post("/v1/videos/generations")
    async def create_video(request: Request, auth=Depends(require_scope("api", "video"))):
        body = await request.json()
        if not body.get("prompt"):
            return openai_error(400, "prompt required", "invalid_request_error")
        err = _validate_refs(body)
        if err:
            return openai_error(400, err, "invalid_request_error")
        duration = body.get("duration") or body.get("seconds") or 6
        try:
            duration = max(4, min(30, int(duration)))
        except (TypeError, ValueError):
            return openai_error(400, "duration must be a number", "invalid_request_error")
        model = svc.resolve_model(body.get("model"), "video")
        prompt = body["prompt"]
        if body.get("video_mode") in ("edit", "extend"):
            prompt = f"[{body['video_mode']}] {prompt}"
        task, _created = svc.create_task("video", prompt, model_id=model,
                                         api_key_id=auth[0].id,
                                         idempotency_key=request.headers.get("idempotency-key"))
        svc.record_usage("video", model_id=model, api_key_id=auth[0].id, task_id=task.id)
        return {"id": task.id, "task_id": task.id, "object": "video.task",
                "status": task.status, "progress": 0, "duration": duration}

    @app.get("/v1/videos/{task_id}")
    @app.get("/v1/videos/generations/{task_id}")
    def get_video(task_id: str, auth=Depends(require_scope("api", "video"))):
        task = svc.get_task(task_id)
        if task is None or task["kind"] != "video":
            return openai_error(404, "task not found", "not_found_error")
        result = task.get("result") or {}
        url = result.get("url") if isinstance(result, dict) else None
        return {**task, "object": "video.task", "url": url,
                "video": {"url": url} if url else None}

    @app.get("/v1/videos/{task_id}/content")
    @app.head("/v1/videos/{task_id}/content")
    def get_video_content(task_id: str, auth=Depends(require_scope("api", "video"))):
        from fastapi.responses import FileResponse
        task = svc.get_task(task_id)
        if task is None or task["kind"] != "video":
            return openai_error(404, "task not found", "not_found_error")
        result = task.get("result") or {}
        media = result.get("media") if isinstance(result, dict) else None
        if task["status"] != "succeeded" or not media:
            return openai_error(409, f"video not ready: status={task['status']}",
                                "invalid_request_error")
        target = settings.media_dir / Path(media["filename"]).name
        if not target.exists():
            return openai_error(404, "video file not found", "not_found_error")
        return FileResponse(target, media_type="video/mp4",
                            headers={"Cache-Control": "private, no-store"})

    @app.get("/v1/media/{filename}")
    def get_media(filename: str, auth=Depends(require_scope("api", "media"))):
        from fastapi.responses import FileResponse
        target = (settings.media_dir / Path(filename).name).resolve()
        if settings.media_dir.resolve() not in target.parents or not target.exists():
            return openai_error(404, "media not found", "not_found_error")
        return FileResponse(target)

    @app.get("/v1/media/{filename}/thumbnail")
    def get_media_thumbnail(filename: str, auth=Depends(require_scope("api", "media"))):
        from fastapi.responses import FileResponse
        try:
            thumb = svc.ensure_thumbnail(filename, settings.media_dir)
        except FileNotFoundError:
            return openai_error(404, "media not found", "not_found_error")
        except (ValueError, RuntimeError) as exc:
            return openai_error(503, str(exc))
        return FileResponse(thumb, media_type="image/jpeg",
                            headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/v1/media/{filename}/metadata")
    def get_media_metadata(filename: str, auth=Depends(require_scope("api", "media"))):
        meta = svc.media_metadata(filename)
        if meta is None:
            return openai_error(404, "media not found", "not_found_error")
        return meta

    # API 管理扩展：Key 禁用/删除分离、权限配置、调用记录、模型配置、请求日志
    @app.patch("/admin/api-keys/{key_id}", dependencies=[Depends(require_admin)])
    def admin_patch_key(key_id: str, body: ApiKeyPatchIn):
        if not svc.patch_api_key(key_id, enabled=body.enabled, name=body.name,
                                 scopes=body.scopes):
            raise HTTPException(404, "api key not found")
        return {"updated": key_id}

    @app.delete("/admin/api-keys/{key_id}/permanent", dependencies=[Depends(require_admin)])
    def admin_delete_key(key_id: str):
        if not svc.delete_api_key(key_id):
            raise HTTPException(404, "api key not found")
        return {"deleted": key_id}

    @app.get("/admin/usage", dependencies=[Depends(require_admin)])
    def admin_usage(limit: int = 100):
        return {"usage": svc.list_usage(limit=limit)}

    @app.get("/admin/request-logs", dependencies=[Depends(require_admin)])
    def admin_request_logs(limit: int = 100):
        logs = [l for l in svc.list_logs(limit=1000) if True]
        # system_logs 按 logger 过滤在服务层未暴露，这里直接查
        from sqlalchemy import select as _select
        from .models import SystemLog as _SystemLog
        with db.session() as s:
            rows = s.scalars(_select(_SystemLog).where(_SystemLog.logger == "http")
                             .order_by(_SystemLog.id.desc())
                             .limit(min(max(limit, 1), 1000))).all()
            return {"logs": [{"id": r.id, "level": r.level, "message": r.message,
                              "created_at": r.created_at.isoformat() if r.created_at else None}
                             for r in rows]}

    @app.get("/admin/models", dependencies=[Depends(require_admin)])
    def admin_models():
        return {"models": svc.list_models()}

    @app.patch("/admin/models/{model_id}", dependencies=[Depends(require_admin)])
    def admin_patch_model(model_id: str, body: ModelPatchIn):
        if not svc.patch_model(model_id, enabled=body.enabled,
                               display_name=body.display_name):
            raise HTTPException(404, "model not found")
        return {"updated": model_id}

    # 前端静态文件（构建后由后端同源托管，桌面壳直接打开 /）
    import sys as _sys
    if getattr(_sys, "frozen", False):  # PyInstaller 打包模式
        dist = Path(getattr(_sys, "_MEIPASS", ".")) / "frontend" / "dist"
    else:
        dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.exists():
        from fastapi.responses import FileResponse
        from fastapi.staticfiles import StaticFiles
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/")
        def index():
            return FileResponse(dist / "index.html")

    return app


app = None  # 延迟创建：桌面壳/uvicorn 通过 factory 启动，避免 import 副作用


def run() -> None:
    import uvicorn
    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()
