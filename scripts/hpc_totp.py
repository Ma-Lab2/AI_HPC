#!/usr/bin/env python3
"""TOTP crypto implementation for the credentials module (stdlib only).

Not a public interface: callers obtain TOTP codes via hpc_credentials_lib.
Supports raw base32 secrets and otpauth:// URLs.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import struct
import time
import urllib.parse
from pathlib import Path


DEFAULT_SEED_PATH = Path.home() / ".local" / "share" / "AI_HPC" / "totp_seed"
PERIOD = 30
DIGITS = 6
MIN_REMAINING_DEFAULT = 3


def default_seed_path() -> Path:
    env = os.environ.get("HPC_TOTP_SEED_FILE", "").strip()
    if env:
        return Path(env)
    return DEFAULT_SEED_PATH


def parse_secret(raw: str) -> str:
    text = raw.strip()
    if not text:
        raise ValueError("empty TOTP secret")
    if text.lower().startswith("otpauth://"):
        parsed = urllib.parse.urlparse(text)
        query = urllib.parse.parse_qs(parsed.query)
        secrets = query.get("secret") or []
        if not secrets or not secrets[0].strip():
            raise ValueError("otpauth URL missing secret=")
        return secrets[0].strip().replace(" ", "").upper()
    # Allow spaces / lowercase from manual entry cards
    return "".join(text.split()).upper()


def read_seed_file(path: Path | None = None) -> str | None:
    seed_path = path or default_seed_path()
    if not seed_path.is_file():
        return None
    lines = seed_path.read_text(encoding="utf-8").splitlines()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        return parse_secret(stripped)
    return None


def _hotp(key: bytes, counter: int, digits: int = DIGITS) -> str:
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def decode_base32(secret: str) -> bytes:
    padded = secret + ("=" * ((8 - len(secret) % 8) % 8))
    try:
        return base64.b32decode(padded, casefold=True)
    except Exception as exc:  # noqa: BLE001 — surface as ValueError
        raise ValueError(f"invalid base32 TOTP secret: {exc}") from exc


def remaining_seconds(now: float | None = None, period: int = PERIOD) -> float:
    ts = time.time() if now is None else now
    return period - (ts % period)


def generate_totp(
    secret: str,
    *,
    now: float | None = None,
    period: int = PERIOD,
    digits: int = DIGITS,
) -> str:
    key = decode_base32(parse_secret(secret))
    ts = time.time() if now is None else now
    counter = int(ts) // period
    return _hotp(key, counter, digits=digits)


def write_seed_file(secret: str, path: Path | None = None) -> Path:
    seed_path = path or default_seed_path()
    normalized = parse_secret(secret)
    # Validate by decoding once.
    decode_base32(normalized)
    seed_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    seed_path.write_text(normalized + "\n", encoding="utf-8")
    os.chmod(seed_path, 0o600)
    return seed_path
