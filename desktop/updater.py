"""软件升级：查更新源 → 下载安装程序 → SHA256 校验 → 启动安装。

更新源未配置时如实返回未配置，不假装有更新。升级只替换程序文件，
用户数据在 %LOCALAPPDATA%\\MuseBridgeStudio，不被覆盖。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path


def parse_version(text: str) -> tuple[int, ...]:
    parts = []
    for chunk in text.strip().lstrip("v").split("."):
        digits = "".join(c for c in chunk if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer(remote: str, current: str) -> bool:
    return parse_version(remote) > parse_version(current)


def check_update(update_url: str, current_version: str) -> dict:
    """update_url 指向 JSON：{version, installer_url, sha256, notes}。"""
    if not update_url:
        return {"configured": False, "message": "未配置更新源"}
    with urllib.request.urlopen(update_url, timeout=15) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    return {"configured": True,
            "has_update": is_newer(info["version"], current_version),
            "version": info["version"],
            "installer_url": info.get("installer_url", ""),
            "sha256": info.get("sha256", ""),
            "notes": info.get("notes", "")}


def download_and_verify(url: str, expected_sha256: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as resp, open(dest, "wb") as fh:
        while chunk := resp.read(1024 * 256):
            fh.write(chunk)
    if expected_sha256:
        digest = hashlib.sha256(dest.read_bytes()).hexdigest()
        if digest.lower() != expected_sha256.lower():
            dest.unlink(missing_ok=True)
            raise ValueError("安装程序 SHA256 校验失败，已删除下载文件")
    return dest


def launch_installer(path: Path):
    if sys.platform == "win32":
        subprocess.Popen([str(path), "/SILENT"], close_fds=True)
    else:
        raise RuntimeError("installer launch only supported on Windows")


GITHUB_REPO = "NewEra-NewHumans/musebridge-studio"


def check_github_update(current_version: str, repo: str = GITHUB_REPO) -> dict:
    """查 GitHub 仓库最新 Release，按平台挑安装包，带 SHA256（digest）。"""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": "MuseBridgeStudio",
                                                "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    version = info.get("tag_name", "").lstrip("v")
    if sys.platform == "win32":
        suffix = "windows-x64-setup.exe"
    elif sys.platform == "darwin":
        suffix = "macos-arm64.dmg"
    else:
        suffix = ""
    asset = next((a for a in info.get("assets", [])
                  if suffix and a["name"].endswith(suffix)), None)
    digest = (asset or {}).get("digest", "") or ""
    return {"configured": True, "source": "github",
            "has_update": bool(version) and is_newer(version, current_version),
            "version": version,
            "installer_url": (asset or {}).get("browser_download_url", ""),
            "installer_name": (asset or {}).get("name", ""),
            "sha256": digest.removeprefix("sha256:"),
            "notes": (info.get("body") or "")[:2000],
            "release_url": info.get("html_url", "")}
