#!/usr/bin/env python3
"""凭据模块 — 门户密码取出、TOTP 生码与配置状态。

行为
调用方经 `load_credentials_module` 取得 `CredentialsModule`；
查配置用 `password_is_configured`、`totp_seed_status`、`totp_auto_fill_available`、`format_doctor_lines`；
取出密码用 `retrieve_portal_password`；生 TOTP 用 `generate_totp_code`；
TTY 录入用 `store_credentials`。构造用 `credentials_config_from_env`；
生产密码 store 用 `DpapiPasswordStore`。类型：`CredentialsConfig`、`TotpSeedStatus`、`PasswordStore`；
异常：`PasswordMissingError`、`PasswordEmptyError`、`TotpSeedMissingError`、`TotpSeedInvalidError`、`NonInteractiveError`。
常量：`STORE_CREDENTIALS_HINT`。

不变量
本模块是门户密码取出与 TOTP 生码的唯一权威；不碰会话就绪、SSH 控制面或校园网路径。
密码经 Windows DPAPI adapter 存取；TOTP crypto 与生码等待不对外第二套 CLI。
doctor 只问配置是否有效，种子明文不对调用方暴露。

何时必须下钻
能停：只查配置、取出密码或生 TOTP，或跳到上文公开名字看签名即可。
读本文件后半：`DpapiPasswordStore`、`_` helpers、CLI（`main` / argparse）。
打开碎片：`scripts/hpc_password_store.ps1`（DPAPI 存取）；
`scripts/hpc_totp.py`（TOTP crypto，非公开面）；
`scripts/hpc_ssh_interactive.py`（建连助手取凭据填答）。
会话就绪见会话模块公开面。
"""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Protocol, Sequence

SCRIPTS_DIR = Path(__file__).resolve().parent

import hpc_totp  # noqa: E402

STORE_CREDENTIALS_HINT = (
    "run ./scripts/hpc.sh --action store-credentials in a WSL terminal"
)
PORTAL_PASSWORD_PROMPT = "Portal password: "
TOTP_SEED_PROMPT = (
    "TOTP seed (FreeOTP+ 金钥, base32 or otpauth://; not the 6-digit code): "
)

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


class NonInteractiveError(RuntimeError):
    """store-credentials requires an interactive terminal."""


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

    def store(self, password: str) -> None: ...


_PASSWORD_STORE_PS1 = SCRIPTS_DIR / "hpc_password_store.ps1"
_STAGED_PASSWORD_STORE_NAME = "hpc_password_store.ps1"

_DPAPI_STORE_PS_BODY = """
$plain = [Console]::In.ReadToEnd()
if ([string]::IsNullOrEmpty($plain)) { Write-Error "empty password"; exit 1 }
Set-HpcPortalPasswordPlain -PlainText $plain
""".strip()

_IS_CONFIGURED_PS = (
    "$p = Join-Path (Join-Path $env:LOCALAPPDATA 'AI_HPC') 'hpc_password.dpapi'; "
    "if (Test-Path -LiteralPath $p -PathType Leaf) { 'true' } else { 'false' }"
)


def _powershell_quote_path(path: Path | str) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _dpapi_adapter_command(lib_ps: str, body: str) -> str:
    return ". {0}; {1}".format(lib_ps, body)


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
        self._staged_lib_ps: str | None = None

    def _powershell_kwargs(self, *, capture: bool) -> dict[str, object]:
        return {
            "check": True,
            "capture_output": capture,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }

    def _powershell(self, command: str, *, capture: bool) -> subprocess.CompletedProcess[str]:
        if not Path(self._powershell_exe).exists():
            raise RuntimeError(
                "powershell.exe not found: {0}".format(self._powershell_exe)
            )
        return self._run(
            [self._powershell_exe, "-NoProfile", "-Command", command],
            **self._powershell_kwargs(capture=capture),
        )

    def _stage_password_store_ps1(self) -> str:
        win_source = subprocess.run(
            ["wslpath", "-w", str(_PASSWORD_STORE_PS1)],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).stdout.strip()
        cmd = (
            "$destDir = Join-Path $env:LOCALAPPDATA 'AI_HPC'; "
            "New-Item -ItemType Directory -Path $destDir -Force | Out-Null; "
            "$dest = Join-Path $destDir '{name}'; "
            "Copy-Item -LiteralPath {src} -Destination $dest -Force; "
            "$dest"
        ).format(
            name=_STAGED_PASSWORD_STORE_NAME,
            src=_powershell_quote_path(win_source),
        )
        proc = self._powershell(cmd, capture=True)
        staged = (proc.stdout or "").replace("\r", "").strip()
        if not staged:
            raise RuntimeError("failed to stage hpc_password_store.ps1")
        return staged

    def _staged_adapter_lib_ps(self) -> str:
        if self._staged_lib_ps is None:
            self._staged_lib_ps = _powershell_quote_path(
                self._stage_password_store_ps1()
            )
        return self._staged_lib_ps

    def _dpapi_command(self, body: str) -> str:
        return _dpapi_adapter_command(self._staged_adapter_lib_ps(), body)

    def is_configured(self) -> bool:
        try:
            proc = self._powershell(_IS_CONFIGURED_PS, capture=True)
        except (RuntimeError, subprocess.CalledProcessError):
            return False
        return (proc.stdout or "").strip().lower() == "true"

    def retrieve(self) -> str:
        if not self.is_configured():
            raise PasswordMissingError(
                "portal password not configured; {0}".format(STORE_CREDENTIALS_HINT)
            )
        try:
            proc = self._powershell(
                self._dpapi_command("Get-HpcPortalPasswordPlain"),
                capture=True,
            )
        except subprocess.CalledProcessError as exc:
            raise PasswordMissingError(
                "failed to retrieve portal password via DPAPI"
            ) from exc
        password = (proc.stdout or "").replace("\r", "").strip()
        if not password:
            raise PasswordEmptyError("portal password is empty")
        return password

    def store(self, password: str) -> None:
        if not password:
            raise PasswordEmptyError("portal password is empty")
        if not Path(self._powershell_exe).exists():
            raise RuntimeError(
                "powershell.exe not found: {0}".format(self._powershell_exe)
            )
        try:
            self._run(
                [
                    self._powershell_exe,
                    "-NoProfile",
                    "-Command",
                    self._dpapi_command(_DPAPI_STORE_PS_BODY),
                ],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                input=password,
            )
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                "failed to store portal password via DPAPI"
            ) from exc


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
            raise TotpSeedMissingError(
                "TOTP seed not configured; {0}".format(STORE_CREDENTIALS_HINT)
            )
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

    def store_portal_password(self, password: str) -> None:
        self._password_store.store(password)

    def format_doctor_lines(self) -> list[str]:
        lines: list[str] = []
        if self.password_is_configured():
            lines.append("DPAPI password: configured")
        else:
            lines.append(
                "DPAPI password: MISSING — {0}".format(STORE_CREDENTIALS_HINT)
            )
        status = self.totp_seed_status()
        seed_path = self._config.seed_file
        if status == TotpSeedStatus.VALID:
            lines.append("TOTP seed: ok ({0})".format(seed_path))
        elif status == TotpSeedStatus.INVALID:
            lines.append("TOTP seed: INVALID ({0})".format(seed_path))
        else:
            lines.append(
                "TOTP seed: missing ({0}) — {1}".format(seed_path, STORE_CREDENTIALS_HINT)
            )
        return lines


PromptFn = Callable[[str], str]
InteractiveFn = Callable[[], bool]


def store_credentials(
    module: CredentialsModule,
    *,
    is_interactive: InteractiveFn | None = None,
    read_password: PromptFn | None = None,
    read_secret: PromptFn | None = None,
) -> None:
    """Prompt for portal password and TOTP seed; store both (TTY only)."""
    tty_check = is_interactive or (lambda: sys.stdin.isatty() and sys.stdout.isatty())
    if not tty_check():
        raise NonInteractiveError(
            "store-credentials must be run in an interactive WSL terminal "
            "(not from a script, agent, or pipeline). "
            "Run: ./scripts/hpc.sh --action store-credentials"
        )

    get_portal = read_password or getpass.getpass
    get_totp = read_secret or getpass.getpass
    portal_password = get_portal(PORTAL_PASSWORD_PROMPT)
    if not portal_password:
        raise PasswordEmptyError("portal password cannot be empty")

    totp_secret = get_totp(TOTP_SEED_PROMPT)
    if not totp_secret.strip():
        raise TotpSeedMissingError(
            "TOTP seed cannot be empty; {0}".format(STORE_CREDENTIALS_HINT)
        )

    module.store_portal_password(portal_password)
    module.store_totp_seed(totp_secret)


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


def _cmd_store_credentials(_args: argparse.Namespace) -> int:
    module = load_credentials_module()
    try:
        store_credentials(module)
    except NonInteractiveError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (PasswordEmptyError, TotpSeedMissingError, TotpSeedInvalidError) as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1

    print("Credentials stored.")
    for line in module.format_doctor_lines():
        print(line)
    return 0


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

    store_p = sub.add_parser("store-credentials")
    store_p.set_defaults(func=_cmd_store_credentials)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
