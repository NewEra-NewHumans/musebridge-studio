"""本地密钥保护：Windows DPAPI + AES-256-GCM 字段加密 + API Key 哈希 + 日志脱敏。

设计：
- 随机生成 32 字节主密钥。Windows 上主密钥经 DPAPI（CryptProtectData，
  当前用户作用域）加密后落盘 master.key.dpapi；非 Windows 开发环境落盘
  master.key 并收紧权限 0600（界面/日志须明示这不是 DPAPI）。
- Cookie/Session/代理密码用主密钥 AES-256-GCM 加密，密文格式
  ``v1:<base64(nonce+ciphertext)>``，AAD 绑定字段用途，防止密文挪用。
- API Key 明文只在创建时返回一次，数据库只存 SHA-256 哈希与前缀。
- 日志脱敏：Cookie、Authorization、api key、密码、token 等一律打码。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# ---------------------------------------------------------------- DPAPI (Windows)


def _dpapi_protect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), buf)
    blob_out = DATA_BLOB()
    if not crypt32.CryptProtectData(
        ctypes.byref(blob_in), "MuseBridgeStudio", None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("DPAPI CryptProtectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), buf)
    blob_out = DATA_BLOB()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("DPAPI CryptUnprotectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_available() -> bool:
    return sys.platform == "win32"


# ---------------------------------------------------------------- 主密钥与字段加密


class SecretBox:
    """AES-256-GCM 字段加密。主密钥来源见模块说明。"""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.protection = "dpapi" if dpapi_available() else "file-0600-dev"
        self._key = self._load_or_create_master_key()
        self._aes = AESGCM(self._key)

    def _load_or_create_master_key(self) -> bytes:
        env_key = os.environ.get("MUSEBRIDGE_MASTER_KEY")
        if env_key:  # 测试/托管注入：base64 的 32 字节
            key = base64.b64decode(env_key)
            if len(key) != 32:
                raise ValueError("MUSEBRIDGE_MASTER_KEY must be base64 of 32 bytes")
            self.protection = "env"
            return key
        if dpapi_available():
            path = self.data_dir / "master.key.dpapi"
            if path.exists():
                return _dpapi_unprotect(path.read_bytes())
            key = secrets.token_bytes(32)
            path.write_bytes(_dpapi_protect(key))
            return key
        path = self.data_dir / "master.key"
        if path.exists():
            return base64.b64decode(path.read_text().strip())
        key = secrets.token_bytes(32)
        path.write_text(base64.b64encode(key).decode())
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return key

    def encrypt(self, plaintext: str, purpose: str) -> str:
        nonce = secrets.token_bytes(12)
        ct = self._aes.encrypt(nonce, plaintext.encode("utf-8"), purpose.encode("utf-8"))
        return "v1:" + base64.b64encode(nonce + ct).decode()

    def decrypt(self, ciphertext: str, purpose: str) -> str:
        if not ciphertext.startswith("v1:"):
            raise ValueError("unsupported ciphertext format")
        raw = base64.b64decode(ciphertext[3:])
        nonce, ct = raw[:12], raw[12:]
        return self._aes.decrypt(nonce, ct, purpose.encode("utf-8")).decode("utf-8")


# ---------------------------------------------------------------- API Key


def generate_api_key(prefix: str = "mbk") -> str:
    return f"{prefix}_{secrets.token_hex(24)}"


def hash_api_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def verify_api_key(plaintext: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_api_key(plaintext), stored_hash)


def key_prefix(plaintext: str) -> str:
    return plaintext[:12]


# ---------------------------------------------------------------- 日志脱敏

_SENSITIVE_PATTERNS = [
    (re.compile(r"(?i)(cookie|set-cookie)\s*[:=]\s*[^\s;,]+(?:;[^\n]*)?"), r"\1=[REDACTED]"),
    (re.compile(r"(?i)(authorization)\s*[:=]\s*(bearer\s+)?[^\s,;]+"), r"\1=[REDACTED]"),
    (re.compile(r"(?i)(x-api-key|api[_-]?key|password|passwd|secret|token|hatch_sess|hatch_vml)\s*[:=]\s*[^\s,;&\"']+"), r"\1=[REDACTED]"),
    (re.compile(r"\b(mbk|m2a)_[A-Za-z0-9_\-]{8,}\b"), "[REDACTED-KEY]"),
    (re.compile(r"(?i)(https?|socks5h?)://([^:/@\s]+):([^@\s]+)@"), r"\1://\2:[REDACTED]@"),
]


def redact(text: str | None) -> str:
    if not text:
        return ""
    out = str(text)
    for pattern, repl in _SENSITIVE_PATTERNS:
        out = pattern.sub(repl, out)
    return out
