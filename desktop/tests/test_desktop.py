"""桌面层逻辑测试（Linux 可跑部分）：端口/单实例/浏览器管理/升级校验。"""
import hashlib
import socket
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from browser_manager import BrowserManager
from supervisor import SingleInstanceLock, find_free_port, pid_alive, port_in_use
from updater import download_and_verify, is_newer, parse_version


def _spawn_sleep(extra_args=()):
    """假浏览器进程：与 BrowserManager.launch 一样隔离进程组，
    否则 Windows 上 taskkill 杀进程树的控制台事件会中断 pytest 本身。"""
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP
                                   | getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(30)", *extra_args], **kwargs)


def test_port_conflict_detection(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        taken = sock.getsockname()[1]
        assert port_in_use("127.0.0.1", taken)
        free = find_free_port("127.0.0.1", taken)
        assert free != taken and not port_in_use("127.0.0.1", free)


def test_single_instance_lock(tmp_path):
    lock = SingleInstanceLock(tmp_path / "instance.lock")
    assert lock.acquire()
    # 同进程再次 acquire 允许（同 PID），模拟另一实例用存活 PID
    import json, os
    (tmp_path / "instance.lock").write_text(json.dumps({"pid": os.getpid()}))
    lock2 = SingleInstanceLock(tmp_path / "instance.lock")
    assert lock2.acquire()  # 同 PID 视为自己
    lock2.release()
    assert not (tmp_path / "instance.lock").exists()


def test_pid_alive():
    import os
    assert pid_alive(os.getpid())
    proc = _spawn_sleep()
    assert pid_alive(proc.pid)
    proc.terminate()
    proc.wait(timeout=5)
    assert not pid_alive(proc.pid)
    assert not pid_alive(0)
    assert not pid_alive(-1)


def test_browser_manager_unique_ports_profiles_and_safe_stop(tmp_path):
    manager = BrowserManager(tmp_path)
    a = manager.allocate("account-a")
    b = manager.allocate("account-b")
    assert a["cdp_port"] != b["cdp_port"]
    assert a["profile"] != b["profile"]
    assert manager.allocate("account-a")["cdp_port"] == a["cdp_port"]

    # 启动一个带 Profile 参数的假浏览器进程，stop 应能停它
    proc = _spawn_sleep([f"--user-data-dir={a['profile']}"])
    manager.instances["account-a"]["pid"] = proc.pid
    manager._save()
    assert manager.stop("account-a") is True
    proc.wait(timeout=5)

    # 用户自己的进程（命令行不含 Profile）绝不误杀
    user_proc = _spawn_sleep()
    manager.instances["account-b"]["pid"] = user_proc.pid
    manager._save()
    assert manager.stop("account-b") is False
    assert user_proc.poll() is None
    user_proc.terminate()
    user_proc.wait(timeout=5)


def test_updater_version_and_sha(tmp_path):
    assert parse_version("v0.6.0") == (0, 6, 0)
    assert is_newer("0.7.0", "0.6.0")
    assert not is_newer("0.6.0", "0.6.0")
    payload = tmp_path / "setup.exe"
    payload.write_bytes(b"fake-installer")
    digest = hashlib.sha256(b"fake-installer").hexdigest()
    dest = download_and_verify(payload.as_uri(), digest, tmp_path / "dl" / "setup.exe")
    assert dest.read_bytes() == b"fake-installer"
    try:
        download_and_verify(payload.as_uri(), "0" * 64, tmp_path / "dl" / "bad.exe")
        raise AssertionError("sha mismatch must raise")
    except ValueError:
        assert not (tmp_path / "dl" / "bad.exe").exists()
