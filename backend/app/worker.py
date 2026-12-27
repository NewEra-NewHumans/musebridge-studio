"""生成任务 Worker：账号轮询调度 + 原项目引擎执行 + 媒体自动保存。

引擎为原项目 MuseEngine（engine_pkg，MIT）：Cookie 注入 + 无头 Chromium CDP
驱动 muse.ai。Worker 只编排：认领任务 → 选账号（轮询、失败换号一次）→
解密 Cookie/代理 → 引擎生成 → 成片登记媒体中心 / 对话文本落库 → 用量记录。
无可用账号或无 Chromium 时任务真实失败并写明原因，不模拟结果。
"""
from __future__ import annotations

import os
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class EngineConfig:
    """原项目 Config 的等价字段（engine 只读这些属性）。"""
    base_dir: str
    chromium: str
    cdp_port: int
    home_dir: str = field(default_factory=lambda: os.path.expanduser("~"))
    extra_path: str = ""
    site_url: str = "https://muse.ai/"
    login_wait: int = 60
    image_timeout: int = 240
    video_timeout: int = 600
    chat_timeout: int = 300
    ref_image_local_files: bool = False
    ref_image_private_fetch: bool = False

    @property
    def data_dir(self) -> str:
        return os.path.join(self.base_dir, "engine")

    @property
    def media_dir(self) -> str:
        return os.path.join(self.base_dir, "media")

    @property
    def download_dir(self) -> str:
        return os.path.join(self.data_dir, "downloads")

    @property
    def profile_dir(self) -> str:
        return os.path.join(self.data_dir, "browser-profile")

    def ensure_dirs(self):
        for d in (self.data_dir, self.media_dir, self.download_dir, self.profile_dir):
            os.makedirs(d, exist_ok=True)


def _free_port(preferred: int = 19210) -> int:
    for port in range(preferred, preferred + 100):
        with socket.socket() as sock:
            sock.settimeout(0.3)
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def default_engine_factory(settings, svc):
    from .engine_pkg.engine import MuseEngine

    detected = svc.detect_chromium()["found"]
    if not detected:
        raise RuntimeError("未检测到 Chromium/Chrome/Edge，无法启动生成引擎")
    cfg = EngineConfig(base_dir=str(settings.data_dir),
                       chromium=detected[0]["path"],
                       cdp_port=_free_port())
    cfg.ensure_dirs()
    engine = MuseEngine(cfg)
    engine.proxy_resolver = lambda account_id: svc.account_proxy(account_id)
    engine.cookie_sink = lambda account_id, cookies, expires=None: \
        svc.update_account_cookies(account_id, cookies)
    return engine


class GenerationWorker:
    def __init__(self, settings, svc, engine_factory=None, poll_interval: float = 1.0):
        self.settings = settings
        self.svc = svc
        self.engine_factory = engine_factory or default_engine_factory
        self.poll_interval = poll_interval
        self._engine = None
        self._engine_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._rr_index = 0

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="musebridge-worker")
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass

    def engine(self):
        with self._engine_lock:
            if self._engine is None:
                self._engine = self.engine_factory(self.settings, self.svc)
                start = getattr(self._engine, "start", None)
                if start:
                    start()
            return self._engine

    def _loop(self):
        while not self._stop.wait(self.poll_interval):
            try:
                self.run_once()
            except Exception as exc:  # worker 不能因单任务崩溃退出
                self.svc.log("ERROR", f"worker loop error: {type(exc).__name__}: {exc}")

    def run_once(self) -> bool:
        """执行一个排队任务；返回是否处理了任务。"""
        sched = self.svc.scheduler_status()
        if sched["paused"]:
            return False
        if sched["running"] >= max(1, sched["max_concurrency"]):
            return False
        task = self.svc.claim_next_task()
        if task is None:
            return False
        self.execute(task)
        return True

    def _pick_accounts(self) -> list[dict]:
        accounts = self.svc.schedulable_accounts()
        if not accounts:
            return []
        start = self._rr_index % len(accounts)
        self._rr_index += 1
        return accounts[start:] + accounts[:start]

    def execute(self, task: dict):
        from .engine_pkg.engine import MuseAuthError, MuseQuotaExhaustedError

        accounts = self._pick_accounts()
        if not accounts:
            self.svc.fail_task(task["id"], "无可用账号：请先在账号中心导入带 hatch_sess 的账号")
            return
        try:
            engine = self.engine()
        except Exception as exc:
            self.svc.fail_task(task["id"], f"生成引擎启动失败：{exc}")
            return

        last_error = ""
        for account in accounts[:2]:  # 失败换号重试一次
            account_id = account["id"]
            self.svc.set_task_account(task["id"], account_id)
            cookies = self.svc.account_cookies(account_id)
            try:
                if task["kind"] == "chat":
                    text_parts: list[str] = []
                    for delta in engine.chat_stream(cookies, task["prompt"],
                                                    account_id=account_id):
                        text_parts.append(delta)
                        self.svc.set_task_progress(
                            task["id"], 50, partial_text="".join(text_parts))
                    text = "".join(text_parts).strip()
                    if not text:
                        raise RuntimeError("对话无回复文本")
                    self.svc.succeed_chat_task(task["id"], text, account_id)
                else:
                    timeout = 600 if task["kind"] == "video" else 240
                    result = engine.generate(
                        cookies, task["prompt"], expect=task["kind"],
                        timeout=timeout, account_id=account_id,
                        on_progress=lambda p: self.svc.set_task_progress(task["id"], p))
                    media_path = Path(result["path"])
                    # 成片已在 media 目录则直接登记；否则移动进来再登记
                    target = self.settings.media_dir / media_path.name
                    if media_path.resolve() != target.resolve():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        media_path.replace(target)
                    self.svc.complete_task_with_media(task["id"], target,
                                                      kind=task["kind"])
                self.svc.mark_account_result(account_id, True, "")
                return
            except MuseAuthError as exc:
                last_error = f"账号登录失效：{exc}"
                self.svc.mark_account_result(account_id, False, last_error)
            except MuseQuotaExhaustedError as exc:
                last_error = f"账号额度耗尽：{exc}"
                self.svc.mark_account_result(account_id, False, last_error)
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                break  # 非账号类错误不换号，避免重复扣额度
        self.svc.fail_task(task["id"], last_error or "生成失败")
