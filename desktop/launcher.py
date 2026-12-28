"""MuseBridge Studio 启动器（Windows 桌面软件入口）。

双击 exe → 单实例锁 → 端口冲突检测 → 后端自动启动 → PyWebView(WebView2) 窗口
→ 系统托盘（最小化到托盘）→ 退出时安全关闭服务与本程序创建的浏览器实例。
用户数据在 %LOCALAPPDATA%\\MuseBridgeStudio，绝不放在安装目录。
安装程序不硬编码任何 API Key；初始管理密钥首次启动在本机数据目录生成。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
# 开发模式：backend 在 ../backend；打包模式：PyInstaller 把 backend/app 打进 exe
_BACKEND = Path(__file__).parent.parent / "backend"
if _BACKEND.exists():
    sys.path.insert(0, str(_BACKEND))

from browser_manager import BrowserManager
from supervisor import BackendSupervisor, SingleInstanceLock, find_free_port
from updater import check_github_update, check_update, download_and_verify, launch_installer
from version import APP_NAME, APP_VERSION, DEFAULT_HOST, DEFAULT_PORT


def data_dir() -> Path:
    override = os.environ.get("MUSEBRIDGE_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MuseBridgeStudio"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "MuseBridgeStudio"
    return Path.home() / ".local" / "share" / "musebridge-studio"


def log_file(dd: Path) -> Path:
    dd.mkdir(parents=True, exist_ok=True)
    return dd / "launcher.log"


def make_logger(dd: Path):
    def log(message: str):
        line = f"{message}\n"
        try:
            with open(log_file(dd), "a", encoding="utf-8") as fh:
                fh.write(line)
        except Exception:
            pass
        print(line, end="")
    return log


def admin_key(dd: Path) -> str:
    key_file = dd / "INITIAL_ADMIN_KEY.txt"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip().splitlines()[-1].strip()
    return ""


def api_call(port: int, dd: Path, method: str, path: str) -> dict:
    req = urllib.request.Request(
        f"http://{DEFAULT_HOST}:{port}{path}", method=method,
        headers={"Authorization": f"Bearer {admin_key(dd)}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def open_path(path: Path):
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606
    elif sys.platform == "darwin":
        os.system(f"open '{path}'")
    else:
        os.system(f"xdg-open '{path}'")


class DesktopApp:
    def __init__(self, headless: bool = False):
        self.dd = data_dir()
        self.log = make_logger(self.dd)
        self.headless = headless
        self.lock = SingleInstanceLock(self.dd / "instance.lock")
        self.browsers = BrowserManager(self.dd)
        self.port = find_free_port(DEFAULT_HOST, DEFAULT_PORT)
        if self.port != DEFAULT_PORT:
            self.log(f"port {DEFAULT_PORT} in use, using {self.port}")
        os.environ.setdefault("MUSEBRIDGE_DATA_DIR", str(self.dd))
        os.environ["MUSEBRIDGE_PORT"] = str(self.port)
        self.supervisor = BackendSupervisor(
            DEFAULT_HOST, self.port, app_factory=self._make_backend_app, log=self.log)
        self.window = None
        self.tray = None
        self._quitting = False

    @staticmethod
    def _make_backend_app():
        from app.config import Settings
        from app.main import create_app
        return create_app(Settings.from_env())

    # ---------------------------------------------------------- 托盘动作
    def action_backup(self):
        result = api_call(self.port, self.dd, "POST", "/admin/backup")
        self.log(f"backup created: {result.get('filename')}")
        return result

    def action_restore_latest(self):
        backups = api_call(self.port, self.dd, "GET", "/admin/backups")["backups"]
        if not backups:
            self.log("no backup to restore")
            return None
        filename = backups[0]["filename"]
        req = urllib.request.Request(
            f"http://{DEFAULT_HOST}:{self.port}/admin/restore", method="POST",
            data=json.dumps({"filename": filename}).encode(),
            headers={"Authorization": f"Bearer {admin_key(self.dd)}",
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        self.log(f"restored from {filename}")
        return result

    def action_check_update(self):
        settings = api_call(self.port, self.dd, "GET", "/admin/settings")["settings"]
        update_url = settings.get("update_url", "")
        info = (check_update(update_url, APP_VERSION) if update_url
                else check_github_update(APP_VERSION))
        self.log(f"update check: {info}")
        if info.get("has_update") and info.get("installer_url"):
            dest = self.dd / "updates" / (info.get("installer_name") or f"MuseBridgeStudio-Setup-{info['version']}.exe")
            download_and_verify(info["installer_url"], info.get("sha256", ""), dest)
            self.quit()
            launch_installer(dest)
        return info

    def show_window(self):
        if self.window is not None:
            self.window.show()
            self.window.restore()

    def quit(self):
        if self._quitting:
            return
        self._quitting = True
        self.log("quitting: stopping browsers and backend")
        self.browsers.stop_all()       # 只停本程序创建的浏览器实例
        self.supervisor.stop()         # 安全关闭服务
        self.lock.release()
        if self.tray is not None:
            self.tray.stop()
        if self.window is not None:
            self.window.destroy()

    # ---------------------------------------------------------- 启动
    def run(self) -> int:
        if not self.lock.acquire():
            self.log("another instance is already running")
            return 2
        self.log(f"{APP_NAME} {APP_VERSION} starting, data dir {self.dd}")
        self.supervisor.start()
        if not self.supervisor.wait_healthy(timeout=30):
            self.log("backend failed to start")
            self.quit()
            return 1
        self.supervisor.start_watchdog()
        self.log(f"backend ready at {self.supervisor.url}")
        if self.headless:
            return 0
        self._run_gui()
        return 0

    def _run_gui(self):
        import webview  # PyWebView，Windows 上走 WebView2

        self.window = webview.create_window(
            f"{APP_NAME} {APP_VERSION}", self.supervisor.url,
            width=1440, height=900, min_size=(1024, 640))

        def on_closing():
            if not self._quitting:
                self.window.hide()  # 最小化到托盘
                return False
            return True

        self.window.events.closing += on_closing
        self._start_tray()
        webview.start(gui="edgechromium" if sys.platform == "win32" else None)
        self.quit()

    def _start_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            self.log("pystray/Pillow not installed; tray disabled")
            return
        image = Image.new("RGB", (64, 64), (11, 15, 23))
        draw = ImageDraw.Draw(image)
        draw.ellipse((10, 10, 54, 54), fill=(34, 197, 94))
        menu = pystray.Menu(
            pystray.MenuItem("打开 MuseBridge Studio", lambda: self.show_window(), default=True),
            pystray.MenuItem("一键备份", lambda: self.action_backup()),
            pystray.MenuItem("恢复最近备份", lambda: self.action_restore_latest()),
            pystray.MenuItem("查看日志", lambda: open_path(log_file(self.dd))),
            pystray.MenuItem("打开数据目录", lambda: open_path(self.dd)),
            pystray.MenuItem("检查更新", lambda: self.action_check_update()),
            pystray.MenuItem(f"版本 {APP_VERSION}", None, enabled=False),
            pystray.MenuItem("退出", lambda: self.quit()),
        )
        self.tray = pystray.Icon("MuseBridgeStudio", image, APP_NAME, menu)
        self.tray.run_detached()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--headless", action="store_true",
                        help="只启动后端不打开窗口（测试/服务模式）")
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args()
    if args.version:
        print(f"{APP_NAME} {APP_VERSION}")
        raise SystemExit(0)
    app = DesktopApp(headless=args.headless)
    if sys.stdout is None or sys.stderr is None:
        # PyInstaller windowed：stdout/stderr 为 None，logging/uvicorn
        # 调用 isatty() 会崩，重定向到数据目录日志文件
        _log = open(app.dd / "launcher.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or _log
        sys.stderr = sys.stderr or _log
    code = app.run()
    if args.headless and code == 0:
        # 无头模式保持运行直到 Ctrl+C
        import time
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            app.quit()
    raise SystemExit(code)
