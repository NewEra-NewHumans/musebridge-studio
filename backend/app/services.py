"""业务服务层：账号/任务/媒体/日志/设置/API Key 的真实数据库读写。"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import secrets
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Database
from .models import (
    Account,
    AccountProxy,
    AccountQuota,
    AccountSession,
    ApiKey,
    ApiKeyScope,
    AppSetting,
    MediaAsset,
    Model,
    SystemLog,
    Task,
    TaskEvent,
    UsageRecord,
    utcnow,
)
from .security import SecretBox, generate_api_key, hash_api_key, key_prefix, redact, verify_api_key

ESSENTIAL_COOKIES = ("hatch_sess",)
DEFAULT_MODELS = [
    ("muse-spark", "Muse Spark", "chat", "muse,muse-chat"),
    ("muse-image", "Muse Image", "image", "muse-image-2.0"),
    ("muse-video", "Muse Video", "video", "muse-video-2.0"),
]


class Services:
    def __init__(self, db: Database, secret_box: SecretBox):
        self.db = db
        self.box = secret_box

    # -------------------------------------------------------------- 初始化种子
    def seed_defaults(self) -> None:
        with self.db.transaction() as s:
            for mid, name, cap, aliases in DEFAULT_MODELS:
                if s.get(Model, mid) is None:
                    s.add(Model(id=mid, display_name=name, capability=cap, aliases=aliases))
            defaults = {
                "language": ("zh-CN", "string"),
                "host": ("127.0.0.1", "string"),
                "max_concurrency": ("4", "int"),
                "queue_timeout_s": ("3600", "int"),
            }
            for k, (v, t) in defaults.items():
                if s.get(AppSetting, k) is None:
                    s.add(AppSetting(key=k, value=v, value_type=t))

    # -------------------------------------------------------------- 设置
    def get_setting(self, key: str, default: str = "") -> str:
        with self.db.session() as s:
            row = s.get(AppSetting, key)
            return row.value if row else default

    def set_setting(self, key: str, value: str, value_type: str = "string") -> None:
        with self.db.transaction() as s:
            row = s.get(AppSetting, key)
            if row is None:
                s.add(AppSetting(key=key, value=value, value_type=value_type))
            else:
                row.value = value
                row.value_type = value_type

    def list_settings(self) -> dict[str, str]:
        with self.db.session() as s:
            return {r.key: r.value for r in s.scalars(select(AppSetting)).all()}

    # -------------------------------------------------------------- 日志（脱敏）
    def log(self, level: str, message: str, logger: str = "musebridge", context: dict | None = None) -> int:
        with self.db.transaction() as s:
            row = SystemLog(
                level=level.upper(),
                logger=logger,
                message=redact(message),
                context_json=redact(json.dumps(context, ensure_ascii=False)) if context else "",
            )
            s.add(row)
            s.flush()
            return row.id

    def list_logs(self, limit: int = 100, level: str | None = None) -> list[dict]:
        with self.db.session() as s:
            q = select(SystemLog).order_by(SystemLog.id.desc()).limit(min(max(limit, 1), 1000))
            if level:
                q = q.where(SystemLog.level == level.upper())
            return [
                {"id": r.id, "level": r.level, "logger": r.logger, "message": r.message,
                 "created_at": r.created_at.isoformat() if r.created_at else None}
                for r in s.scalars(q).all()
            ]

    # -------------------------------------------------------------- API Key 与权限
    def create_api_key(self, name: str, scopes: list[str]) -> tuple[ApiKey, str]:
        """返回 (记录, 明文)。明文只返回这一次，库里只有哈希。"""
        plaintext = generate_api_key()
        key_id = "key_" + secrets.token_hex(8)
        with self.db.transaction() as s:
            row = ApiKey(id=key_id, name=name, key_prefix=key_prefix(plaintext),
                         key_hash=hash_api_key(plaintext))
            s.add(row)
            for scope in sorted(set(scopes)):
                s.add(ApiKeyScope(api_key_id=key_id, scope=scope))
            s.flush()
            s.expunge(row)
        self.log("INFO", f"api key created name={name} scopes={','.join(scopes)}")
        return row, plaintext

    def authenticate(self, plaintext: str | None) -> tuple[ApiKey, set[str]] | None:
        if not plaintext:
            return None
        with self.db.transaction() as s:
            row = s.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(plaintext)))
            if row is None or not row.enabled:
                return None
            if row.expires_at and row.expires_at < datetime.now(timezone.utc):
                return None
            if not verify_api_key(plaintext, row.key_hash):
                return None
            scopes = set(s.scalars(
                select(ApiKeyScope.scope).where(ApiKeyScope.api_key_id == row.id)).all())
            row.last_used_at = utcnow()
            s.flush()
            s.expunge(row)
            return row, scopes

    def list_api_keys(self) -> list[dict]:
        with self.db.session() as s:
            out = []
            for r in s.scalars(select(ApiKey).order_by(ApiKey.created_at)).all():
                scopes = s.scalars(
                    select(ApiKeyScope.scope).where(ApiKeyScope.api_key_id == r.id)).all()
                out.append({"id": r.id, "name": r.name, "key_prefix": r.key_prefix,
                            "scopes": list(scopes), "enabled": r.enabled,
                            "last_used_at": r.last_used_at.isoformat() if r.last_used_at else None})
            return out

    def revoke_api_key(self, key_id: str) -> bool:
        with self.db.transaction() as s:
            row = s.get(ApiKey, key_id)
            if row is None:
                return False
            row.enabled = False
            return True

    def ensure_admin_key(self) -> str | None:
        """首次启动生成管理 Key；已存在 admin scope 的 key 时返回 None。
        明文只返回一次，由调用方安全交付给用户，库里只有哈希。"""
        with self.db.session() as s:
            existing = s.scalar(
                select(ApiKeyScope).where(ApiKeyScope.scope == "admin"))
            if existing is not None:
                return None
        _row, plaintext = self.create_api_key("初始管理密钥", ["admin"])
        return plaintext

    # -------------------------------------------------------------- 账号（加密 Cookie/代理密码）
    def add_account(self, label: str, cookies: dict[str, str],
                    proxy: dict | None = None, expires_at: datetime | None = None) -> str:
        account_id = secrets.token_hex(6)
        essential_ok = all(cookies.get(k) for k in ESSENTIAL_COOKIES)
        with self.db.transaction() as s:
            s.add(Account(id=account_id, label=label or account_id, expires_at=expires_at))
            s.add(AccountSession(
                account_id=account_id,
                cookies_encrypted=self.box.encrypt(json.dumps(cookies), f"cookies:{account_id}"),
                cookie_names=",".join(sorted(cookies.keys())),
                essential_ok=essential_ok,
                expires_at=expires_at,
                synced_at=utcnow(),
            ))
            if proxy and proxy.get("server"):
                s.add(AccountProxy(
                    account_id=account_id,
                    server=proxy["server"],
                    username=proxy.get("username", ""),
                    password_encrypted=(
                        self.box.encrypt(proxy["password"], f"proxy-password:{account_id}")
                        if proxy.get("password") else None
                    ),
                ))
        self.log("INFO", f"account added id={account_id} label={label} essential_ok={essential_ok}")
        return account_id

    def get_account_cookies(self, account_id: str) -> dict[str, str] | None:
        """仅供后端内部使用（engine 注入），绝不经 API 返回。"""
        with self.db.session() as s:
            row = s.scalar(
                select(AccountSession)
                .where(AccountSession.account_id == account_id)
                .order_by(AccountSession.id.desc()))
            if row is None:
                return None
            return json.loads(self.box.decrypt(row.cookies_encrypted, f"cookies:{account_id}"))

    def get_proxy_password(self, account_id: str) -> str | None:
        with self.db.session() as s:
            row = s.get(AccountProxy, account_id)
            if row is None or not row.password_encrypted:
                return None
            return self.box.decrypt(row.password_encrypted, f"proxy-password:{account_id}")

    def update_account_cookies(self, account_id: str, cookies: dict[str, str]) -> bool:
        with self.db.transaction() as s:
            acc = s.get(Account, account_id)
            if acc is None:
                return False
            s.add(AccountSession(
                account_id=account_id,
                cookies_encrypted=self.box.encrypt(json.dumps(cookies), f"cookies:{account_id}"),
                cookie_names=",".join(sorted(cookies.keys())),
                essential_ok=all(cookies.get(k) for k in ESSENTIAL_COOKIES),
                synced_at=utcnow(),
            ))
            acc.ok = None
            return True

    def list_accounts(self) -> list[dict]:
        with self.db.session() as s:
            out = []
            for acc in s.scalars(select(Account).order_by(Account.created_at)).all():
                sess = s.scalar(select(AccountSession)
                                .where(AccountSession.account_id == acc.id)
                                .order_by(AccountSession.id.desc()))
                proxy = s.get(AccountProxy, acc.id)
                quota = s.scalar(select(AccountQuota)
                                 .where(AccountQuota.account_id == acc.id)
                                 .order_by(AccountQuota.id.desc()))
                out.append({
                    "id": acc.id, "label": acc.label, "enabled": acc.enabled, "ok": acc.ok,
                    "note": acc.note, "use_count": acc.use_count,
                    "essential_ok": bool(sess.essential_ok) if sess else False,
                    "cookie_names": sess.cookie_names.split(",") if sess and sess.cookie_names else [],
                    "proxy": ({"server": proxy.server, "username": proxy.username,
                               "has_password": bool(proxy.password_encrypted),
                               "status": proxy.status, "exit_ip": proxy.exit_ip} if proxy else None),
                    "quota": ({"plan": quota.plan, "weekly_used_pct": quota.weekly_used_pct,
                               "extra_tokens_left": quota.extra_tokens_left} if quota else None),
                })
            return out

    def delete_account(self, account_id: str) -> bool:
        with self.db.transaction() as s:
            acc = s.get(Account, account_id)
            if acc is None:
                return False
            s.delete(acc)
            return True

    def record_quota(self, account_id: str, plan: str = "", weekly_used_pct: float | None = None,
                     weekly_reset_at: datetime | None = None,
                     extra_tokens_left: int | None = None) -> None:
        with self.db.transaction() as s:
            s.add(AccountQuota(account_id=account_id, plan=plan,
                               weekly_used_pct=weekly_used_pct,
                               weekly_reset_at=weekly_reset_at,
                               extra_tokens_left=extra_tokens_left))

    # -------------------------------------------------------------- 任务状态持久化
    def create_task(self, kind: str, prompt: str, model_id: str | None = None,
                    account_id: str | None = None, api_key_id: str | None = None,
                    idempotency_key: str | None = None) -> tuple[Task, bool]:
        """返回 (任务, 是否新建)。同幂等键返回原任务。"""
        idem_hash = hashlib.sha256(idempotency_key.encode()).hexdigest() if idempotency_key else None
        with self.db.transaction() as s:
            if idem_hash:
                existing = s.scalar(select(Task).where(Task.idempotency_key_hash == idem_hash))
                if existing is not None:
                    s.expunge(existing)
                    return existing, False
            task = Task(id="task_" + secrets.token_hex(10), kind=kind, prompt=prompt,
                        model_id=model_id, account_id=account_id, api_key_id=api_key_id,
                        idempotency_key_hash=idem_hash, status="queued", progress=0)
            s.add(task)
            s.flush()
            s.add(TaskEvent(task_id=task.id, event_type="created",
                            message=redact(f"kind={kind} model={model_id or ''}")))
            s.expunge(task)
            return task, True

    def update_task_status(self, task_id: str, status: str, progress: int | None = None,
                           error: str = "", result: dict | None = None) -> bool:
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is None:
                return False
            task.status = status
            if progress is not None:
                task.progress = max(0, min(100, progress))
            if status == "running" and task.started_at is None:
                task.started_at = utcnow()
                task.attempt += 1
            if status in ("succeeded", "failed", "cancelled"):
                task.finished_at = utcnow()
                if status == "succeeded":
                    task.progress = 100
            if error:
                task.error = redact(error)[:2000]
            if result is not None:
                task.result_json = json.dumps(result, ensure_ascii=False)
            s.add(TaskEvent(task_id=task_id, event_type="status",
                            message=redact(f"status={status} progress={task.progress} {error}")[:500]))
            return True

    def get_task(self, task_id: str) -> dict | None:
        with self.db.session() as s:
            task = s.get(Task, task_id)
            if task is None:
                return None
            events = s.scalars(select(TaskEvent).where(TaskEvent.task_id == task_id)
                               .order_by(TaskEvent.id)).all()
            return {
                "id": task.id, "kind": task.kind, "status": task.status,
                "prompt": task.prompt, "model_id": task.model_id,
                "account_id": task.account_id, "progress": task.progress,
                "attempt": task.attempt, "error": task.error,
                "result": json.loads(task.result_json) if task.result_json else None,
                "created_at": task.created_at.isoformat() if task.created_at else None,
                "events": [{"type": e.event_type, "message": e.message,
                            "created_at": e.created_at.isoformat() if e.created_at else None}
                           for e in events],
            }

    def list_tasks(self, limit: int = 50, status: str | None = None) -> list[dict]:
        with self.db.session() as s:
            q = select(Task).order_by(Task.created_at.desc()).limit(min(max(limit, 1), 500))
            if status:
                q = q.where(Task.status == status)
            return [{"id": t.id, "kind": t.kind, "status": t.status, "progress": t.progress,
                     "model_id": t.model_id, "account_id": t.account_id,
                     "created_at": t.created_at.isoformat() if t.created_at else None}
                    for t in s.scalars(q).all()]

    def recover_interrupted_tasks(self) -> int:
        """重启恢复：queued/running 任务标记 failed（不自动重跑，避免重复扣额度）。"""
        count = 0
        with self.db.transaction() as s:
            rows = s.scalars(select(Task).where(Task.status.in_(["queued", "running"]))).all()
            for task in rows:
                task.status = "failed"
                task.error = "服务重启，任务中断（未自动重跑）"
                task.finished_at = utcnow()
                s.add(TaskEvent(task_id=task.id, event_type="recovered",
                                message="marked failed on restart"))
                count += 1
        return count

    # -------------------------------------------------------------- 媒体索引
    def register_media(self, file_path: Path, kind: str | None = None,
                       task_id: str | None = None, account_id: str | None = None) -> dict:
        file_path = Path(file_path)
        data = file_path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        mime = mimetypes.guess_type(file_path.name)[0] or ""
        if kind is None:
            kind = ("video" if mime.startswith("video/") else
                    "audio" if mime.startswith("audio/") else
                    "image" if mime.startswith("image/") else "file")
        with self.db.transaction() as s:
            existing = s.scalar(select(MediaAsset).where(MediaAsset.filename == file_path.name))
            if existing is not None:
                existing.size_bytes = len(data)
                existing.sha256 = sha
                existing.mime = mime
                existing.kind = kind
                asset_id = existing.id
            else:
                asset_id = "media_" + secrets.token_hex(10)
                s.add(MediaAsset(id=asset_id, filename=file_path.name, kind=kind, mime=mime,
                                 size_bytes=len(data), sha256=sha,
                                 task_id=task_id, account_id=account_id))
        return {"id": asset_id, "filename": file_path.name, "kind": kind, "mime": mime,
                "size_bytes": len(data), "sha256": sha}

    def scan_media_dir(self, media_dir: Path) -> int:
        """把媒体目录已有文件补进索引，返回新登记数。"""
        media_dir = Path(media_dir)
        if not media_dir.exists():
            return 0
        with self.db.session() as s:
            known = set(s.scalars(select(MediaAsset.filename)).all())
        count = 0
        for f in sorted(media_dir.iterdir()):
            if f.is_file() and f.name not in known and not f.name.startswith("."):
                self.register_media(f)
                count += 1
        return count

    def list_media(self, kind: str | None = None, limit: int = 200) -> list[dict]:
        with self.db.session() as s:
            q = select(MediaAsset).order_by(MediaAsset.created_at.desc()).limit(min(max(limit, 1), 1000))
            if kind:
                q = q.where(MediaAsset.kind == kind)
            return [{"id": m.id, "filename": m.filename, "kind": m.kind, "mime": m.mime,
                     "size_bytes": m.size_bytes, "sha256": m.sha256, "task_id": m.task_id}
                    for m in s.scalars(q).all()]

    # -------------------------------------------------------------- 用量/统计
    def record_usage(self, kind: str, model_id: str = "", input_tokens: int = 0,
                     output_tokens: int = 0, api_key_id: str | None = None,
                     account_id: str | None = None, task_id: str | None = None,
                     estimated: bool = True) -> None:
        with self.db.transaction() as s:
            s.add(UsageRecord(kind=kind, model_id=model_id, input_tokens=input_tokens,
                              output_tokens=output_tokens, api_key_id=api_key_id,
                              account_id=account_id, task_id=task_id, estimated=estimated))

    def stats(self) -> dict:
        with self.db.session() as s:
            return {
                "accounts": s.scalar(select(func.count()).select_from(Account)) or 0,
                "accounts_enabled": s.scalar(select(func.count()).select_from(Account)
                                             .where(Account.enabled.is_(True))) or 0,
                "tasks": s.scalar(select(func.count()).select_from(Task)) or 0,
                "media": s.scalar(select(func.count()).select_from(MediaAsset)) or 0,
                "api_keys": s.scalar(select(func.count()).select_from(ApiKey)) or 0,
                "logs": s.scalar(select(func.count()).select_from(SystemLog)) or 0,
            }

    # -------------------------------------------------------------- 阶段3：工作台/账号/任务/媒体/浏览器
    def dashboard(self) -> dict:
        from datetime import datetime, time, timedelta, timezone as tz
        today_start = datetime.combine(datetime.now(tz.utc).date(), time.min, tzinfo=tz.utc)
        with self.db.session() as s:
            def count(model, *conds):
                q = select(func.count()).select_from(model)
                for c in conds:
                    q = q.where(c)
                return s.scalar(q) or 0
            return {
                "accounts_total": count(Account),
                "accounts_ok": count(Account, Account.ok.is_(True)),
                "accounts_error": count(Account, Account.ok.is_(False)),
                "accounts_available": count(Account, Account.enabled.is_(True),
                                            Account.ok.is_not(False)),
                "tasks_today": count(Task, Task.created_at >= today_start),
                "tasks_running": count(Task, Task.status == "running"),
                "tasks_queued": count(Task, Task.status == "queued"),
                "image_tasks": count(Task, Task.kind == "image"),
                "image_succeeded": count(Task, Task.kind == "image", Task.status == "succeeded"),
                "video_tasks": count(Task, Task.kind == "video"),
                "video_succeeded": count(Task, Task.kind == "video", Task.status == "succeeded"),
                "chat_tasks": count(Task, Task.kind == "chat"),
                "media_total": count(MediaAsset),
                "recent_tasks": self.list_tasks(limit=8),
                "recent_logs": self.list_logs(limit=8),
            }

    def update_account(self, account_id: str, label: str | None = None,
                       enabled: bool | None = None, note: str | None = None) -> bool:
        with self.db.transaction() as s:
            acc = s.get(Account, account_id)
            if acc is None:
                return False
            if label is not None:
                acc.label = label
            if enabled is not None:
                acc.enabled = enabled
            if note is not None:
                acc.note = note[:500]
            return True

    def set_account_proxy(self, account_id: str, server: str, username: str = "",
                          password: str | None = None) -> bool:
        with self.db.transaction() as s:
            if s.get(Account, account_id) is None:
                return False
            row = s.get(AccountProxy, account_id)
            if not server:
                if row is not None:
                    s.delete(row)
                return True
            if row is None:
                row = AccountProxy(account_id=account_id, server=server)
                s.add(row)
            row.server = server
            row.username = username
            if password:  # 空密码保留旧密码
                row.password_encrypted = self.box.encrypt(password, f"proxy-password:{account_id}")
            row.status = "unknown"
            return True

    def test_account_local(self, account_id: str) -> dict | None:
        """本地会话检查：核心 Cookie 是否存在/过期。真实 muse.ai 验证待 engine 接入，
        结果如实标注 engine_pending，不冒充已验证。"""
        cookies = self.get_account_cookies(account_id)
        if cookies is None:
            return None
        essential_ok = all(cookies.get(k) for k in ESSENTIAL_COOKIES)
        with self.db.transaction() as s:
            acc = s.get(Account, account_id)
            acc.ok = True if essential_ok else False
            acc.note = "本地会话检查通过，待 engine 接入后真实验证" if essential_ok else "缺少核心 Cookie hatch_sess"
            acc.last_keepalive_at = utcnow()
        self.log("INFO", f"account local test id={account_id} essential_ok={essential_ok}")
        return {"account_id": account_id, "essential_ok": essential_ok,
                "cookie_names": sorted(cookies.keys()), "engine_pending": True,
                "message": "本地会话检查完成；真实 muse.ai 验证待生成引擎接入"}

    def test_proxy_tcp(self, account_id: str) -> dict | None:
        import socket
        from urllib.parse import urlparse
        with self.db.session() as s:
            row = s.get(AccountProxy, account_id)
            if row is None:
                return None
            server = row.server
        parsed = urlparse(server if "://" in server else f"http://{server}")
        host, port = parsed.hostname, parsed.port or 80
        ok, detail = False, ""
        try:
            with socket.create_connection((host, port), timeout=5):
                ok = True
                detail = f"TCP 连接 {host}:{port} 成功"
        except OSError as exc:
            detail = f"TCP 连接失败：{exc}"
        with self.db.transaction() as s:
            row = s.get(AccountProxy, account_id)
            if row is not None:
                row.status = "ok" if ok else "error"
                row.last_checked_at = utcnow()
        return {"account_id": account_id, "server": server, "ok": ok, "detail": detail}

    def batch_accounts(self, account_ids: list[str], action: str) -> dict:
        done, failed = 0, []
        for aid in account_ids:
            try:
                if action == "enable":
                    ok = self.update_account(aid, enabled=True)
                elif action == "disable":
                    ok = self.update_account(aid, enabled=False)
                elif action == "delete":
                    ok = self.delete_account(aid)
                elif action == "test":
                    ok = self.test_account_local(aid) is not None
                else:
                    raise ValueError(f"unknown action {action}")
            except Exception:
                ok = False
            if ok:
                done += 1
            else:
                failed.append(aid)
        self.log("INFO", f"batch accounts action={action} done={done} failed={len(failed)}")
        return {"action": action, "done": done, "failed": failed}

    def import_accounts_batch(self, text: str) -> dict:
        """每行：标签 | cookie名=值; cookie名2=值2"""
        added, errors = [], []
        for i, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            label, _, cookie_str = line.partition("|")
            if not cookie_str:
                label, cookie_str = f"账号{i}", label
            cookies = {}
            for part in cookie_str.split(";"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    cookies[k.strip()] = v.strip()
            if not cookies:
                errors.append({"line": i, "error": "未解析到 Cookie"})
                continue
            added.append(self.add_account(label.strip(), cookies))
        return {"added": added, "errors": errors}

    def retry_task(self, task_id: str) -> dict | None:
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is None:
                return None
            if task.status == "running":
                raise ValueError("运行中的任务不能重试")
            task.status = "queued"
            task.progress = 0
            task.error = ""
            task.finished_at = None
            task.attempt += 1
            s.add(TaskEvent(task_id=task_id, event_type="retry",
                            message=f"requeued attempt={task.attempt}"))
            return {"id": task.id, "status": task.status, "attempt": task.attempt}

    def cancel_task(self, task_id: str) -> bool:
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is None or task.status in ("succeeded", "failed", "cancelled"):
                return False
            task.status = "cancelled"
            task.finished_at = utcnow()
            s.add(TaskEvent(task_id=task_id, event_type="cancelled", message="cancelled by user"))
            return True

    def delete_task(self, task_id: str) -> bool:
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is None:
                return False
            s.delete(task)
            return True

    def list_tasks_detailed(self, limit: int = 100, status: str | None = None,
                            kind: str | None = None) -> list[dict]:
        with self.db.session() as s:
            q = select(Task).order_by(Task.created_at.desc()).limit(min(max(limit, 1), 500))
            if status:
                q = q.where(Task.status == status)
            if kind:
                q = q.where(Task.kind == kind)
            out = []
            for t in s.scalars(q).all():
                acc = s.get(Account, t.account_id) if t.account_id else None
                out.append({
                    "id": t.id, "kind": t.kind, "status": t.status, "progress": t.progress,
                    "prompt": t.prompt, "model_id": t.model_id,
                    "account_id": t.account_id, "account_label": acc.label if acc else "",
                    "attempt": t.attempt, "error": t.error,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                    "started_at": t.started_at.isoformat() if t.started_at else None,
                    "finished_at": t.finished_at.isoformat() if t.finished_at else None,
                })
            return out

    def list_media_filtered(self, kind: str | None = None, date: str | None = None,
                            task_id: str | None = None, limit: int = 200) -> list[dict]:
        from datetime import datetime, time, timedelta, timezone as tz
        with self.db.session() as s:
            q = select(MediaAsset).order_by(MediaAsset.created_at.desc()).limit(min(max(limit, 1), 1000))
            if kind:
                q = q.where(MediaAsset.kind == kind)
            if task_id:
                q = q.where(MediaAsset.task_id == task_id)
            if date:
                day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=tz.utc)
                q = q.where(MediaAsset.created_at >= day,
                            MediaAsset.created_at < day + timedelta(days=1))
            return [{"id": m.id, "filename": m.filename, "kind": m.kind, "mime": m.mime,
                     "size_bytes": m.size_bytes, "sha256": m.sha256, "task_id": m.task_id,
                     "created_at": m.created_at.isoformat() if m.created_at else None}
                    for m in s.scalars(q).all()]

    def delete_media(self, media_id: str, media_dir: Path) -> bool:
        with self.db.transaction() as s:
            row = s.get(MediaAsset, media_id)
            if row is None:
                return False
            filename = row.filename
            s.delete(row)
        target = Path(media_dir) / Path(filename).name
        if target.exists():
            target.unlink()
        return True

    def scheduler_status(self) -> dict:
        settings = self.list_settings()
        with self.db.session() as s:
            queued = s.scalar(select(func.count()).select_from(Task)
                              .where(Task.status == "queued")) or 0
            running = s.scalar(select(func.count()).select_from(Task)
                               .where(Task.status == "running")) or 0
        return {
            "max_concurrency": int(settings.get("max_concurrency", "4")),
            "queue_timeout_s": int(settings.get("queue_timeout_s", "3600")),
            "paused": settings.get("scheduler_paused", "0") == "1",
            "queued": queued, "running": running,
            "engine_pending": False,
            "message": "生成 Worker 已接入：排队任务由账号池轮询真实执行",
        }

    # 浏览器管理
    def list_browser_profiles(self) -> list[dict]:
        from .models import BrowserProfile
        with self.db.session() as s:
            return [{"id": p.id, "name": p.name, "path": p.path, "account_id": p.account_id,
                     "chromium_path": p.chromium_path, "cdp_port": p.cdp_port}
                    for p in s.scalars(select(BrowserProfile)).all()]

    def create_browser_profile(self, name: str, profile_root: Path,
                               account_id: str | None = None) -> dict:
        from .models import BrowserProfile
        pid = "profile_" + secrets.token_hex(6)
        path = Path(profile_root) / pid
        path.mkdir(parents=True, exist_ok=True)
        with self.db.transaction() as s:
            s.add(BrowserProfile(id=pid, name=name or pid, path=str(path),
                                 account_id=account_id))
        return {"id": pid, "name": name or pid, "path": str(path)}

    def delete_browser_profile(self, profile_id: str) -> bool:
        from .models import BrowserProfile
        with self.db.transaction() as s:
            row = s.get(BrowserProfile, profile_id)
            if row is None:
                return False
            s.delete(row)  # 只删记录，不删磁盘 profile，避免误删登录态
            return True

    # -------------------------------------------------------------- 阶段5：API管理/媒体/缩略图
    def patch_api_key(self, key_id: str, enabled: bool | None = None,
                      name: str | None = None, scopes: list[str] | None = None) -> bool:
        with self.db.transaction() as s:
            row = s.get(ApiKey, key_id)
            if row is None:
                return False
            if enabled is not None:
                row.enabled = enabled
            if name is not None:
                row.name = name
            if scopes is not None:
                for old in s.scalars(select(ApiKeyScope)
                                     .where(ApiKeyScope.api_key_id == key_id)).all():
                    s.delete(old)
                s.flush()
                for scope in sorted(set(scopes)):
                    s.add(ApiKeyScope(api_key_id=key_id, scope=scope))
            return True

    def delete_api_key(self, key_id: str) -> bool:
        with self.db.transaction() as s:
            row = s.get(ApiKey, key_id)
            if row is None:
                return False
            s.delete(row)
            return True

    def list_usage(self, limit: int = 100) -> list[dict]:
        with self.db.session() as s:
            rows = s.scalars(select(UsageRecord).order_by(UsageRecord.id.desc())
                             .limit(min(max(limit, 1), 1000))).all()
            return [{"id": r.id, "kind": r.kind, "model_id": r.model_id,
                     "api_key_id": r.api_key_id, "account_id": r.account_id,
                     "task_id": r.task_id, "input_tokens": r.input_tokens,
                     "output_tokens": r.output_tokens, "estimated": r.estimated,
                     "created_at": r.created_at.isoformat() if r.created_at else None}
                    for r in rows]

    def list_models(self) -> list[dict]:
        with self.db.session() as s:
            return [{"id": m.id, "display_name": m.display_name, "capability": m.capability,
                     "enabled": m.enabled,
                     "aliases": [a for a in m.aliases.split(",") if a]}
                    for m in s.scalars(select(Model)).all()]

    def patch_model(self, model_id: str, enabled: bool | None = None,
                    display_name: str | None = None) -> bool:
        with self.db.transaction() as s:
            row = s.get(Model, model_id)
            if row is None:
                return False
            if enabled is not None:
                row.enabled = enabled
            if display_name is not None:
                row.display_name = display_name
            return True

    def resolve_model(self, model_id: str | None, capability: str) -> str:
        """别名解析到真实模型 id；未知模型回退该能力默认模型。"""
        defaults = {"chat": "muse-spark", "image": "muse-image", "video": "muse-video"}
        if not model_id:
            return defaults[capability]
        with self.db.session() as s:
            for m in s.scalars(select(Model)).all():
                if model_id == m.id or model_id in [a for a in m.aliases.split(",") if a]:
                    return m.id
        return defaults[capability]

    def complete_task_with_media(self, task_id: str, media_path: Path,
                                 kind: str | None = None) -> dict:
        """生成完成自动保存媒体：登记索引+缩略图+任务成功+用量记录。引擎接入后调用。"""
        task = self.get_task(task_id)
        if task is None:
            raise ValueError("task not found")
        media = self.register_media(Path(media_path), kind=kind, task_id=task_id,
                                    account_id=task.get("account_id"))
        self.update_task_status(task_id, "succeeded",
                                result={"media": media, "url": f"/v1/media/{media['filename']}"})
        self.record_usage(task["kind"], model_id=task.get("model_id") or "",
                          account_id=task.get("account_id"), task_id=task_id)
        return media

    def media_metadata(self, filename: str) -> dict | None:
        with self.db.session() as s:
            row = s.scalar(select(MediaAsset).where(MediaAsset.filename == Path(filename).name))
            if row is None:
                return None
            return {"id": row.id, "filename": row.filename, "kind": row.kind,
                    "mime": row.mime, "size_bytes": row.size_bytes, "sha256": row.sha256,
                    "width": row.width, "height": row.height, "duration_s": row.duration_s,
                    "task_id": row.task_id, "account_id": row.account_id,
                    "thumbnail_filename": row.thumbnail_filename,
                    "created_at": row.created_at.isoformat() if row.created_at else None}

    def ensure_thumbnail(self, filename: str, media_dir: Path) -> Path:
        """图片/视频缩略图：ffmpeg 真实生成 JPEG 并缓存；失败抛错不冒充。"""
        import shutil
        import subprocess
        src = Path(media_dir) / Path(filename).name
        if not src.exists():
            raise FileNotFoundError(filename)
        meta = self.media_metadata(src.name)
        kind = meta["kind"] if meta else "image"
        if kind not in ("image", "video"):
            raise ValueError(f"thumbnail not supported for {kind}")
        thumb_dir = Path(media_dir).parent / "thumbnails"
        thumb_dir.mkdir(parents=True, exist_ok=True)
        version = f"{src.stat().st_mtime_ns:x}-{src.stat().st_size:x}"
        thumb = thumb_dir / f"{hashlib.sha256(src.name.encode()).hexdigest()[:16]}-{version}.jpg"
        if not thumb.exists():
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RuntimeError("ffmpeg not found; thumbnail unavailable")
            args = [ffmpeg, "-v", "error", "-protocol_whitelist", "file",
                    "-i", str(src), "-frames:v", "1",
                    "-vf", "scale='min(480,iw)':-2", "-q:v", "5", "-y", str(thumb)]
            proc = subprocess.run(args, capture_output=True, timeout=20)
            if proc.returncode != 0 or not thumb.exists():
                raise RuntimeError("thumbnail generation failed")
        with self.db.transaction() as s:
            row = s.scalar(select(MediaAsset).where(MediaAsset.filename == src.name))
            if row is not None:
                row.thumbnail_filename = thumb.name
        return thumb

    # -------------------------------------------------------------- 阶段4：引擎调度支持
    def schedulable_accounts(self) -> list[dict]:
        """可调度账号：启用且有核心 Cookie，按最后保活升序轮询。"""
        with self.db.session() as s:
            rows = s.scalars(select(Account).where(Account.enabled.is_(True))
                             .order_by(Account.last_keepalive_at.asc().nulls_first())).all()
            out = []
            for row in rows:
                session = s.scalar(select(AccountSession)
                                   .where(AccountSession.account_id == row.id))
                if session is None or not session.essential_ok:
                    continue
                out.append({"id": row.id, "label": row.label, "ok": row.ok})
            return out

    def account_cookies(self, account_id: str) -> dict:
        with self.db.session() as s:
            session = s.scalar(select(AccountSession)
                               .where(AccountSession.account_id == account_id))
            if session is None:
                return {}
            plain = self.box.decrypt(session.cookies_encrypted,
                                     f"cookies:{account_id}")
            return json.loads(plain)

    def account_proxy(self, account_id: str) -> dict | None:
        with self.db.session() as s:
            proxy = s.scalar(select(AccountProxy)
                             .where(AccountProxy.account_id == account_id))
            if proxy is None:
                return None
            password = ""
            if proxy.password_encrypted:
                password = self.box.decrypt(proxy.password_encrypted,
                                            f"proxy-password:{account_id}")
            return {"server": proxy.server, "username": proxy.username,
                    "password": password}

    def update_account_cookies(self, account_id: str, cookies: dict):
        """引擎轮换 Cookie 回写（加密保存）。"""
        if not cookies:
            return
        with self.db.transaction() as s:
            session = s.scalar(select(AccountSession)
                               .where(AccountSession.account_id == account_id))
            if session is None:
                return
            session.cookies_encrypted = self.box.encrypt(
                json.dumps(cookies), f"cookies:{account_id}")
            session.cookie_names = ",".join(sorted(cookies))
            session.essential_ok = bool(cookies.get("hatch_sess"))
            account = s.get(Account, account_id)
            if account is not None:
                account.last_keepalive_at = utcnow()

    def mark_account_result(self, account_id: str, ok: bool, note: str = ""):
        with self.db.transaction() as s:
            account = s.get(Account, account_id)
            if account is not None:
                account.ok = ok
                account.note = note[:500]
                account.last_keepalive_at = utcnow()

    def claim_next_task(self) -> dict | None:
        """原子认领最早排队任务（queued -> running）。"""
        with self.db.transaction() as s:
            task = s.scalar(select(Task).where(Task.status == "queued")
                            .order_by(Task.created_at.asc()).limit(1))
            if task is None:
                return None
            task.status = "running"
            task.started_at = utcnow()
            task.progress = 5
            s.add(TaskEvent(task_id=task.id, event_type="running", message="worker claimed"))
            return {"id": task.id, "kind": task.kind, "prompt": task.prompt,
                    "model_id": task.model_id, "attempt": task.attempt}

    def set_task_account(self, task_id: str, account_id: str):
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is not None:
                task.account_id = account_id

    def set_task_progress(self, task_id: str, progress: int, partial_text: str | None = None):
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is None or task.status != "running":
                return
            task.progress = max(0, min(99, progress))
            if partial_text is not None:
                task.result_json = json.dumps({"partial_text": partial_text},
                                              ensure_ascii=False)

    def fail_task(self, task_id: str, error: str):
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is None:
                return
            task.status = "failed"
            task.error = error[:1000]
            task.finished_at = utcnow()
            s.add(TaskEvent(task_id=task_id, event_type="failed", message=error[:500]))

    def succeed_chat_task(self, task_id: str, text: str, account_id: str | None):
        with self.db.transaction() as s:
            task = s.get(Task, task_id)
            if task is None:
                return
            task.status = "succeeded"
            task.progress = 100
            task.finished_at = utcnow()
            task.result_json = json.dumps({"text": text}, ensure_ascii=False)
            s.add(TaskEvent(task_id=task_id, event_type="succeeded", message="chat"))
        self.record_usage("chat", model_id="muse-spark",
                          account_id=account_id, task_id=task_id)

    @staticmethod
    def detect_chromium() -> dict:
        import shutil
        candidates = ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
                      "chrome", "msedge"]
        found = []
        for name in candidates:
            path = shutil.which(name)
            if path:
                found.append({"name": name, "path": path})
        win_paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
        for p in win_paths:
            if Path(p).exists():
                found.append({"name": Path(p).stem, "path": p})
        return {"found": found, "engine_pending": False}
