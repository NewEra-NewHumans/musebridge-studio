from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def default_data_dir() -> Path:
    env = os.environ.get("MUSEBRIDGE_DATA_DIR")
    if env:
        return Path(env).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "MuseBridgeStudio"
    return Path.home() / ".local" / "share" / "musebridge-studio"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    host: str = "127.0.0.1"  # 默认只监听本机，防止未经授权访问管理接口
    port: int = 18610
    allow_testclient: bool = False
    worker_enabled: bool = False  # 生成 Worker；生产入口 from_env 默认开启

    @property
    def db_path(self) -> Path:
        return self.data_dir / "musebridge.db"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def profile_root(self) -> Path:
        return self.data_dir / "browser-profiles"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.media_dir, self.backup_dir, self.profile_root):
            d.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=default_data_dir(),
            host=os.environ.get("MUSEBRIDGE_HOST", "127.0.0.1"),
            port=int(os.environ.get("MUSEBRIDGE_PORT", "18610")),
            allow_testclient=os.environ.get("MUSEBRIDGE_ALLOW_TESTCLIENT") == "1",
            worker_enabled=os.environ.get("MUSEBRIDGE_WORKER", "1") != "0",
        )
