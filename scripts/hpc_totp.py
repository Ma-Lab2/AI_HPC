#!/usr/bin/env python3
"""TOTP helpers for AI_HPC (stdlib only).

Supports raw base32 secrets and otpauth:// URLs. When fewer than
``min_remaining`` seconds remain in the current 30s window, waits for the
next window before emitting a code (D5).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import os
import struct
import sys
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


def generate_totp_with_boundary_wait(
    secret: str,
    *,
    min_remaining: float = MIN_REMAINING_DEFAULT,
    period: int = PERIOD,
    digits: int = DIGITS,
) -> tuple[str, float]:
    """Return (code, waited_seconds). Waits for next window if remaining < min_remaining."""
    waited = 0.0
    rem = remaining_seconds(period=period)
    if rem < min_remaining:
        # Sleep slightly past the boundary to avoid clock skew at the edge.
        sleep_for = rem + 0.05
        time.sleep(sleep_for)
        waited = sleep_for
    code = generate_totp(secret, period=period, digits=digits)
    return code, waited


def write_seed_file(secret: str, path: Path | None = None) -> Path:
    seed_path = path or default_seed_path()
    normalized = parse_secret(secret)
    # Validate by decoding once.
    decode_base32(normalized)
    seed_path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    seed_path.write_text(normalized + "\n", encoding="utf-8")
    os.chmod(seed_path, 0o600)
    return seed_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    gen = sub.add_parser("generate", help="Print a current TOTP code")
    gen.add_argument("--seed-file", type=Path, default=None)
    gen.add_argument("--secret", default="")
    gen.add_argument(
        "--min-remaining",
        type=float,
        default=MIN_REMAINING_DEFAULT,
        help="Wait for next window when remaining seconds are below this",
    )
    gen.add_argument("--no-wait", action="store_true")

    store = sub.add_parser("store", help="Write seed file (mode 600)")
    store.add_argument("secret", help="base32 secret or otpauth:// URL")
    store.add_argument("--seed-file", type=Path, default=None)

    check = sub.add_parser("check", help="Exit 0 if seed file exists and decodes")
    check.add_argument("--seed-file", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.cmd == "store":
        import hpc_credentials_lib

        module = hpc_credentials_lib.load_credentials_module(seed_file=args.seed_file)
        path = module.store_totp_seed(args.secret, seed_file=args.seed_file)
        print(path)
        return 0
    if args.cmd == "check":
        import hpc_credentials_lib

        module = hpc_credentials_lib.load_credentials_module(seed_file=args.seed_file)
        status = module.totp_seed_status()
        if status == hpc_credentials_lib.TotpSeedStatus.VALID:
            print("ok")
            return 0
        if status == hpc_credentials_lib.TotpSeedStatus.INVALID:
            print("invalid", file=sys.stderr)
            return 1
        print("missing", file=sys.stderr)
        return 1

    secret = args.secret.strip() if args.secret else ""
    if not secret:
        loaded = read_seed_file(args.seed_file)
        if not loaded:
            print("TOTP seed not found", file=sys.stderr)
            return 1
        secret = loaded
    if args.no_wait:
        print(generate_totp(secret))
    else:
        code, _waited = generate_totp_with_boundary_wait(
            secret, min_remaining=args.min_remaining
        )
        print(code)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
