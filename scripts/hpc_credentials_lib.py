#!/usr/bin/env python3
"""Credentials module — portal password retrieve and TOTP code generation."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Protocol, Sequence

SCRIPTS_DIR = Path(__file__).resolve().parent

import hpc_totp  # noqa: E402

RunFn = Callable[..., subprocess.CompletedProcess[str]]
SeedReader = Callable[[], str | None]
NowFn = Callable[[], float]
SleepFn = Callable[[float], None]


class PasswordMissingError(RuntimeError):
    """Portal password is not configured."""


class PasswordEmptyError(RuntimeError):
    """Portal password store exists but is empty."""


class TotpSeedMissingError(RuntimeError):
    """TOTP seed is not configured."""


class TotpSeedInvalidError(RuntimeError):
    """TOTP seed exists but cannot be decoded."""


class TotpSeedStatus(str, Enum):
    MISSING = "missing"
    VALID = "valid"
    INVALID = "invalid"


@dataclass(frozen=True)
class CredentialsConfig:
    seed_file: Path
    powershell_exe: str


class PasswordStore(Protocol):
    def is_configured(self) -> bool: ...

    def retrieve(self) -> str: ...


_DPAPI_DECRYPT_PS = """
$ErrorActionPreference = "Stop"
$p = Join-Path $env:LOCALAPPDATA "AI_HPC\\hpc_password.dpapi"
if (-not (Test-Path -LiteralPath $p)) { Write-Error "DPAPI password missing."; exit 1 }
$enc = (Get-Content -LiteralPath $p -Raw -Encoding ASCII).Trim()
$sec = ConvertTo-SecureString $enc
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
try {
  $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  [Console]::Out.Write($plain)
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
}
""".strip()

_DPAPI_CONFIGURED_PS = (
    'Test-Path (Join-Path $env:LOCALAPPDATA "AI_HPC\\hpc_password.dpapi")'
)


class DpapiPasswordStore:
    """Retrieve portal password via Windows DPAPI from WSL."""

    def __init__(
        self,
        powershell_exe: str,
        *,
        run: RunFn | None = None,
    ) -> None:
        self._powershell_exe = powershell_exe
        self._run = run or subprocess.run

    def _powershell(self, command: str, *, capture: bool) -> subprocess.CompletedProcess[str]:
        if not Path(self._powershell_exe).exists():
            raise RuntimeError(
                "powershell.exe not found: {0}".format(self._powershell_exe)
            )
        return self._run(
            [self._powershell_exe, "-NoProfile", "-Command", command],
            check=True,
            capture_output=capture,
            text=True,
        )

    def is_configured(self) -> bool:
        try:
            proc = self._powershell(_DPAPI_CONFIGURED_PS, capture=True)
        except (RuntimeError, subprocess.CalledProcessError):
            return False
        return (proc.stdout or "").strip().lower() == "true"

    def retrieve(self) -> str:
        if not self.is_configured():
            raise PasswordMissingError(
                "portal password not configured; run hpc_wsl.ps1 -Action set-password on Windows"
            )
        try:
            proc = self._powershell(_DPAPI_DECRYPT_PS, capture=True)
        except subprocess.CalledProcessError as exc:
            raise PasswordMissingError(
                "failed to retrieve portal password via DPAPI"
            ) from exc
        password = (proc.stdout or "").replace("\r", "").strip()
        if not password:
            raise PasswordEmptyError("portal password is empty")
        return password


def credentials_config_from_env(
    *,
    seed_file: str | Path | None = None,
    powershell_exe: str | None = None,
) -> CredentialsConfig:
    state_dir = Path(
        os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))
    ) / "AI_HPC"
    resolved_seed = Path(
        seed_file
        or os.environ.get("HPC_TOTP_SEED_FILE", str(state_dir / "totp_seed"))
    )
    return CredentialsConfig(
        seed_file=resolved_seed,
        powershell_exe=powershell_exe
        or os.environ.get(
            "HPC_POWERSHELL_EXE",
            "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
        ),
    )


def _default_seed_reader(seed_file: Path) -> SeedReader:
    def read_seed() -> str | None:
        return hpc_totp.read_seed_file(seed_file)

    return read_seed


def _generate_totp_with_boundary_wait(
    secret: str,
    *,
    now_fn: NowFn,
    sleep_fn: SleepFn,
    min_remaining: float = hpc_totp.MIN_REMAINING_DEFAULT,
    period: int = hpc_totp.PERIOD,
    digits: int = hpc_totp.DIGITS,
) -> tuple[str, float]:
    waited = 0.0
    rem = hpc_totp.remaining_seconds(now=now_fn(), period=period)
    if rem < min_remaining:
        sleep_for = rem + 0.05
        sleep_fn(sleep_for)
        waited = sleep_for
    code = hpc_totp.generate_totp(
        secret, now=now_fn(), period=period, digits=digits
    )
    return code, waited


class CredentialsModule:
    """Public credentials API: status, retrieve, and TOTP generation."""

    def __init__(
        self,
        config: CredentialsConfig,
        password_store: PasswordStore,
        *,
        seed_reader: SeedReader | None = None,
        now_fn: NowFn | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> None:
        self._config = config
        self._password_store = password_store
        self._seed_reader = seed_reader or _default_seed_reader(config.seed_file)
        self._now_fn = now_fn or hpc_totp.time.time
        self._sleep_fn = sleep_fn or hpc_totp.time.sleep

    @property
    def config(self) -> CredentialsConfig:
        return self._config

    def password_is_configured(self) -> bool:
        return self._password_store.is_configured()

    def _read_seed(self) -> str | None:
        return self._seed_reader()

    def _validated_seed(self) -> str:
        try:
            raw = self._read_seed()
        except ValueError as exc:
            raise TotpSeedInvalidError("TOTP seed is invalid") from exc
        if raw is None:
            raise TotpSeedMissingError("TOTP seed not configured")
        try:
            hpc_totp.decode_base32(hpc_totp.parse_secret(raw))
        except ValueError as exc:
            raise TotpSeedInvalidError("TOTP seed is invalid") from exc
        return raw

    def totp_seed_status(self) -> TotpSeedStatus:
        try:
            raw = self._read_seed()
        except ValueError:
            return TotpSeedStatus.INVALID
        if raw is None:
            return TotpSeedStatus.MISSING
        try:
            hpc_totp.decode_base32(hpc_totp.parse_secret(raw))
        except ValueError:
            return TotpSeedStatus.INVALID
        return TotpSeedStatus.VALID

    def totp_auto_fill_available(self) -> bool:
        return self.totp_seed_status() == TotpSeedStatus.VALID

    def retrieve_portal_password(self) -> str:
        return self._password_store.retrieve()

    def generate_totp_code(self) -> tuple[str, float]:
        secret = self._validated_seed()
        return _generate_totp_with_boundary_wait(
            secret,
            now_fn=self._now_fn,
            sleep_fn=self._sleep_fn,
        )

    def store_totp_seed(self, secret: str, *, seed_file: Path | None = None) -> Path:
        return hpc_totp.write_seed_file(secret, seed_file or self._config.seed_file)

    def format_doctor_lines(self) -> list[str]:
        lines: list[str] = []
        if self.password_is_configured():
            lines.append("DPAPI password: configured")
        else:
            lines.append("DPAPI password: MISSING")
        status = self.totp_seed_status()
        seed_path = self._config.seed_file
        if status == TotpSeedStatus.VALID:
            lines.append("TOTP seed: ok ({0})".format(seed_path))
        elif status == TotpSeedStatus.INVALID:
            lines.append("TOTP seed: INVALID ({0})".format(seed_path))
        else:
            lines.append(
                "TOTP seed: missing ({0}) — OTP will be interactive".format(seed_path)
            )
        return lines


def load_credentials_module(
    config_path: str | Path | None = None,
    *,
    seed_file: str | Path | None = None,
    powershell_exe: str | None = None,
    password_store: PasswordStore | None = None,
) -> CredentialsModule:
    cred_cfg = credentials_config_from_env(
        seed_file=seed_file, powershell_exe=powershell_exe
    )
    store = password_store or DpapiPasswordStore(cred_cfg.powershell_exe)
    del config_path  # reserved for future cluster-scoped credential config
    return CredentialsModule(cred_cfg, store)


def _cmd_doctor(_args: argparse.Namespace) -> int:
    module = load_credentials_module()
    for line in module.format_doctor_lines():
        print(line)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI_HPC credentials module.")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor_p = sub.add_parser("doctor")
    doctor_p.set_defaults(func=_cmd_doctor)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
