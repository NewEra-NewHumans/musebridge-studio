"""后端守护：端口冲突检测、健康检查、崩溃自动恢复、安全关闭、单实例锁。

后端以 uvicorn 线程跑在桌面进程内（PyInstaller 单 exe 方案）；
守护线程轮询 /healthz，连续失败则重启后端线程（服务自动恢复）。
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path


def port_in_use(host: str, port: int) -> bool:
    # 用 bind 探测：Windows 上 connect_ex 对仅 listen 未 accept 的端口不可靠
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return True
        return False


def find_free_port(host: str, preferred: int, tries: int = 50) -> int:
    """优先用 preferred；冲突则顺延找空闲端口（端口冲突检测）。"""
    for port in range(preferred, preferred + tries):
        if not port_in_use(host, port):
            return port
    raise RuntimeError(f"no free port in {preferred}-{preferred + tries - 1}")


def pid_alive(pid: int) -> bool:
    """进程是否存活。Windows 上不能用 os.kill(pid, 0) 做存活检查：
    它不是 Unix 的信号 0 探测，而是 TerminateProcess 终止目标进程
    （或抛 SystemError），会误杀已运行的实例、甚至自己。"""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        # PROCESS_QUERY_LIMITED_INFORMATION
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            # ERROR_ACCESS_DENIED 说明进程存在但无权打开
            return kernel32.GetLastError() == 5
        try:
            exit_code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class SingleInstanceLock:
    """单实例锁：锁文件记录 PID；已有存活实例则拒绝启动。"""

    def __init__(self, lock_path: Path):
        self.lock_path = Path(lock_path)
        self.acquired = False

    def acquire(self) -> bool:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        if self.lock_path.exists():
            try:
                pid = int(json.loads(self.lock_path.read_text())["pid"])
                if pid != os.getpid() and pid_alive(pid):
                    return False
            except Exception:
                pass  # 锁文件损坏或进程已死，可接管
        self.lock_path.write_text(json.dumps({"pid": os.getpid()}))
        self.acquired = True
        return True

    def release(self):
        if self.acquired:
            self.lock_path.unlink(missing_ok=True)
            self.acquired = False


class BackendSupervisor:
    def __init__(self, host: str, port: int, app_factory, log=lambda msg: None):
        self.host = host
        self.port = port
        self.app_factory = app_factory
        self.log = log
        self.server = None
        self.thread: threading.Thread | None = None
        self._watchdog: threading.Thread | None = None
        self._stopping = threading.Event()
        self.restart_count = 0

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/"

    def start(self):
        import uvicorn

        config = uvicorn.Config(self.app_factory(), host=self.host, port=self.port,
                                log_level="warning", log_config=None, access_log=False)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True,
                                       name="musebridge-backend")
        self.thread.start()

    def healthy(self, timeout: float = 2.0) -> bool:
        try:
            with urllib.request.urlopen(self.url + "healthz", timeout=timeout) as resp:
                return resp.status == 200
        except Exception:
            return False

    def wait_healthy(self, timeout: float = 30.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.healthy():
                return True
            time.sleep(0.3)
        return False

    def start_watchdog(self, interval: float = 5.0, failures_before_restart: int = 3):
        """后端崩溃检测 + 服务自动恢复。"""
        def watch():
            failures = 0
            while not self._stopping.wait(interval):
                if self.healthy():
                    failures = 0
                    continue
                failures += 1
                self.log(f"backend health check failed ({failures})")
                if failures >= failures_before_restart:
                    self.log("backend crashed; restarting")
                    self.restart()
                    failures = 0
        self._watchdog = threading.Thread(target=watch, daemon=True,
                                          name="musebridge-watchdog")
        self._watchdog.start()

    def restart(self):
        self.stop_server()
        # 等旧线程释放端口
        for _ in range(50):
            if not port_in_use(self.host, self.port):
                break
            time.sleep(0.1)
        self.start()
        self.restart_count += 1
        self.wait_healthy(timeout=20)

    def stop_server(self):
        if self.server is not None:
            self.server.should_exit = True
        if self.thread is not None:
            self.thread.join(timeout=10)

    def stop(self):
        """退出软件时安全关闭服务。"""
        self._stopping.set()
        self.stop_server()
