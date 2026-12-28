"""浏览器进程管理：只管理本程序创建的实例，绝不误杀用户自己的 Chrome/Edge。

- 每个实例独立 CDP 端口（自动分配空闲端口，禁止共用）与独立 Profile 目录。
- 注册表记录 PID/Profile/CDP 端口；停止时先核对进程命令行包含该 Profile 路径，
  核对不上绝不杀（防 PID 复用误杀）。
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from supervisor import find_free_port


class BrowserManager:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.registry_path = self.data_dir / "browser-instances.json"
        self.instances: dict[str, dict] = {}
        if self.registry_path.exists():
            try:
                self.instances = json.loads(self.registry_path.read_text())
            except Exception:
                self.instances = {}

    def _save(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.registry_path.write_text(json.dumps(self.instances, ensure_ascii=False))

    def allocate(self, instance_id: str) -> dict:
        """为实例分配唯一 CDP 端口与 Profile；已分配则返回原分配（不共用）。"""
        used_ports = {v["cdp_port"] for k, v in self.instances.items() if k != instance_id}
        if instance_id in self.instances:
            return self.instances[instance_id]
        port = find_free_port("127.0.0.1", 19222)
        while port in used_ports:
            port = find_free_port("127.0.0.1", port + 1)
        profile = self.data_dir / "browser-profiles" / instance_id
        profile.mkdir(parents=True, exist_ok=True)
        entry = {"cdp_port": port, "profile": str(profile), "pid": None}
        self.instances[instance_id] = entry
        self._save()
        return entry

    def launch(self, instance_id: str, executable: str, extra_args: list[str] | None = None) -> dict:
        entry = self.allocate(instance_id)
        args = [executable,
                f"--remote-debugging-port={entry['cdp_port']}",
                "--remote-debugging-address=127.0.0.1",
                f"--user-data-dir={entry['profile']}",
                "--no-first-run"] + (extra_args or [])
        # 隔离进程组：Windows 上与父进程同控制台进程组时，taskkill 杀进程树
        # 的控制台事件会波及父进程（表现为 KeyboardInterrupt 中断主程序）。
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP
                                       | getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, **kwargs)
        entry["pid"] = proc.pid
        self._save()
        return entry

    @staticmethod
    def _cmdline(pid: int) -> str:
        if sys.platform == "win32":
            try:
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                    capture_output=True, text=True, timeout=10)
                return out.stdout or ""
            except Exception:
                return ""
        # Linux 有 /proc；macOS 没有，用 ps 读命令行
        try:
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(
                b"\0", b" ").decode("utf-8", "ignore")
            if cmdline:
                return cmdline
        except Exception:
            pass
        try:
            # -ww 不限宽，避免 macOS ps 截断长命令行把 Profile 路径切掉
            out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)],
                                 capture_output=True, text=True, timeout=10)
            return out.stdout or ""
        except Exception:
            return ""

    def stop(self, instance_id: str) -> bool:
        """只停本程序创建且命令行核对通过的实例。

        Windows 上整个核对+停止过程屏蔽 SIGINT：杀浏览器进程树时可能有
        控制台 Ctrl-C 事件波及本进程，不屏蔽会把主程序/测试打断成
        KeyboardInterrupt（CI 实测）。
        """
        if sys.platform != "win32":
            return self._stop_inner(instance_id)
        old_handler = None
        try:
            old_handler = signal.signal(signal.SIGINT, signal.SIG_IGN)
        except (ValueError, OSError):
            pass  # 非主线程无法改信号处理
        try:
            return self._stop_inner(instance_id)
        finally:
            # 屏蔽只限 stop 期间：现在用 ctypes TerminateProcess 逐个终止，
            # 不再产生控制台事件；永久忽略 SIGINT 会让主程序/测试的退出
            # 行为异常（CI 实测全部测试通过后进程仍以 exit code 1 结束）。
            if old_handler is not None:
                try:
                    signal.signal(signal.SIGINT, old_handler)
                except (ValueError, OSError):
                    pass

    def _stop_inner(self, instance_id: str) -> bool:
        entry = self.instances.get(instance_id)
        if not entry or not entry.get("pid"):
            return False
        pid = int(entry["pid"])
        # 刚启动的进程命令行可能还没可见，短暂重试再判定，避免误拒自己启动的实例。
        # Windows 路径大小写不敏感，比较时统一小写。
        profile = entry["profile"]
        deadline = time.monotonic() + 2.0
        while True:
            cmdline = self._cmdline(pid)
            if sys.platform == "win32":
                matched = profile.lower() in cmdline.lower()
            else:
                matched = profile in cmdline
            if matched:
                break
            if time.monotonic() >= deadline:
                return False  # 核对不上，可能是用户自己的浏览器或 PID 已复用，绝不杀
            time.sleep(0.2)
        try:
            if sys.platform == "win32":
                # 用 ctypes TerminateProcess 逐个终止子孙进程：taskkill /
                # Stop-Process 在 CI 上会产生控制台事件波及父进程
                # （KeyboardInterrupt 打断主程序/测试，实测多轮）。
                import ctypes
                ids = [pid]
                try:
                    out = subprocess.run(
                        ["powershell", "-NoProfile", "-Command",
                         "Get-CimInstance Win32_Process | "
                         "ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId)\" }"],
                        capture_output=True, text=True, timeout=30)
                    kids = {}
                    for line in out.stdout.splitlines():
                        parts = line.split()
                        if len(parts) == 2 and parts[0].isdigit():
                            kids.setdefault(int(parts[1]), []).append(int(parts[0]))
                    queue = [pid]
                    while queue:
                        cur = queue.pop()
                        for child in kids.get(cur, []):
                            ids.append(child)
                            queue.append(child)
                except Exception:
                    pass
                kernel32 = ctypes.windll.kernel32
                for target in reversed(ids):
                    handle = kernel32.OpenProcess(0x0001, False, target)
                    if handle:
                        kernel32.TerminateProcess(handle, 0)
                        kernel32.CloseHandle(handle)
            else:
                os.kill(pid, signal.SIGTERM)
        except Exception:
            return False
        entry["pid"] = None
        self._save()
        return True

    def stop_all(self):
        for instance_id in list(self.instances):
            self.stop(instance_id)
