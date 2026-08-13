#!/usr/bin/env python3
"""SSH session readiness module — single authority for Data/Login ControlMaster sessions."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Literal, Mapping, Protocol, Sequence

SCRIPTS_DIR = Path(__file__).resolve().parent

import hpc_config_lib  # noqa: E402

Role = Literal["Data", "Login"]
PROBE_MARKER = "__hpc_probe_ok__"
LogFn = Callable[[str], None]


class SessionState(str, Enum):
    HEALTHY = "healthy"
    STALE = "stale"
    MISSING = "missing"


@dataclass(frozen=True)
class RoleStatus:
    role: Role
    control_ok: bool
    probe_ok: bool
    state: SessionState


@dataclass(frozen=True)
class SessionConfig:
    user: str
    login_host: str
    data_host: str
    login_probe_token: str
    data_probe_token: str
    control_persist: str
    control_path: str
    control_dir: str
    state_dir: str
    totp_seed_file: str
    otp_timing_path: str
    scripts_dir: Path
    powershell_exe: str

    @property
    def login_spec(self) -> str:
        return "{0}@{1}".format(self.user, self.login_host)

    @property
    def data_spec(self) -> str:
        return "{0}@{1}".format(self.user, self.data_host)

    def spec_for(self, role: Role) -> str:
        return self.data_spec if role == "Data" else self.login_spec

    def host_for(self, role: Role) -> str:
        return self.data_host if role == "Data" else self.login_host

    def token_for(self, role: Role) -> str:
        return self.data_probe_token if role == "Data" else self.login_probe_token

    def label_for(self, role: Role) -> str:
        if role == "Data":
            return "{0} (upload/download)".format(self.data_host)
        return "{0} (Slurm control)".format(self.login_host)


class SshBackend(Protocol):
    def control_check(self, spec: str) -> bool: ...

    def remote_probe(self, spec: str, token: str) -> bool: ...

    def exit_master(self, spec: str) -> None: ...

    def remove_stale_socket(self, hostname: str, spec: str) -> None: ...

    def open_session(self, role: Role, spec: str, hostname: str, token: str, label: str) -> None: ...


def _default_probe_token(host: str, explicit: str) -> str:
    if explicit.strip():
        return explicit.strip()
    if "." in host:
        return host.split(".", 1)[0]
    return host


def session_config_from_mapping(
    cfg: Mapping[str, object],
    *,
    control_dir: str | None = None,
    state_dir: str | None = None,
    totp_seed_file: str | None = None,
    otp_timing_path: str | None = None,
    scripts_dir: Path | None = None,
    powershell_exe: str | None = None,
) -> SessionConfig:
    user = str(cfg["user"])
    login_host = str(cfg["login_host"])
    data_host = str(cfg["data_host"])
    resolved_state = state_dir or os.environ.get(
        "XDG_DATA_HOME", str(Path.home() / ".local" / "share")
    )
    resolved_state = str(Path(resolved_state) / "AI_HPC")
    resolved_control = control_dir or str(Path.home() / ".ssh" / "pku_hpc_cm")
    return SessionConfig(
        user=user,
        login_host=login_host,
        data_host=data_host,
        login_probe_token=_default_probe_token(
            login_host, str(cfg.get("login_probe_token") or "")
        ),
        data_probe_token=_default_probe_token(
            data_host, str(cfg.get("data_probe_token") or "")
        ),
        control_persist=str(cfg.get("control_persist") or "24h"),
        control_path=str(Path(resolved_control) / "%r@%h:%p"),
        control_dir=resolved_control,
        state_dir=resolved_state,
        totp_seed_file=totp_seed_file
        or os.environ.get("HPC_TOTP_SEED_FILE", str(Path(resolved_state) / "totp_seed")),
        otp_timing_path=otp_timing_path
        or os.environ.get(
            "HPC_OTP_TIMING_PATH", str(Path(resolved_state) / "otp_timing.json")
        ),
        scripts_dir=scripts_dir or SCRIPTS_DIR,
        powershell_exe=powershell_exe
        or os.environ.get(
            "HPC_POWERSHELL_EXE",
            "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
        ),
    )


def classify_status(control_ok: bool, probe_ok: bool) -> SessionState:
    if control_ok and probe_ok:
        return SessionState.HEALTHY
    if control_ok:
        return SessionState.STALE
    return SessionState.MISSING


class SessionModule:
    """Public session API: status, ensure, close."""

    def __init__(self, config: SessionConfig, backend: SshBackend) -> None:
        self._config = config
        self._backend = backend

    @property
    def config(self) -> SessionConfig:
        return self._config

    def role_status(self, role: Role) -> RoleStatus:
        spec = self._config.spec_for(role)
        token = self._config.token_for(role)
        control_ok = self._backend.control_check(spec)
        probe_ok = control_ok and self._backend.remote_probe(spec, token)
        return RoleStatus(
            role=role,
            control_ok=control_ok,
            probe_ok=probe_ok,
            state=classify_status(control_ok, probe_ok),
        )

    def is_role_healthy(self, role: Role) -> bool:
        spec = self._config.spec_for(role)
        token = self._config.token_for(role)
        if not self._backend.control_check(spec):
            return False
        if self._backend.remote_probe(spec, token):
            return True
        time.sleep(0.2)
        return self._backend.remote_probe(spec, token)

    def format_status_lines(self) -> list[str]:
        lines: list[str] = []
        for role in ("Data", "Login"):
            status = self.role_status(role)
            label = "data" if role == "Data" else "login"
            control = "ok" if status.control_ok else "no"
            probe = "ok" if status.probe_ok else "no"
            lines.append(
                "{0}=control:{1} probe:{2} {3}".format(
                    label, control, probe, status.state.value
                )
            )
        return lines

    def ensure_role(self, role: Role, log: LogFn | None = None) -> None:
        emit = log or (lambda _msg: None)
        if self.is_role_healthy(role):
            return
        spec = self._config.spec_for(role)
        host = self._config.host_for(role)
        token = self._config.token_for(role)
        label = self._config.label_for(role)
        emit("SSH session missing/stale for {0}; rebuilding...".format(spec))
        self._backend.remove_stale_socket(host, spec)
        self._backend.open_session(role, spec, host, token, label)
        if not self.is_role_healthy(role):
            raise RuntimeError("session not ready after rebuild for {0}".format(label))

    def ensure_both(self, log: LogFn | None = None) -> None:
        emit = log or (lambda _msg: None)
        data_ok = self.is_role_healthy("Data")
        login_ok = self.is_role_healthy("Login")
        if data_ok and login_ok:
            emit(
                "SSH sessions already ready for {0} and {1} (ControlMaster + remote probe).".format(
                    self._config.data_spec, self._config.login_spec
                )
            )
            return
        emit("SSH sessions missing/stale; rebuilding (TOTP auto if seed present)...")
        if not data_ok:
            self.ensure_role("Data", log=emit)
        if not login_ok:
            self.ensure_role("Login", log=emit)
        if not (self.is_role_healthy("Data") and self.is_role_healthy("Login")):
            raise RuntimeError("sessions still not ready after rebuild")
        emit(
            "SSH sessions confirmed for {0} and {1}.".format(
                self._config.data_spec, self._config.login_spec
            )
        )

    def close(self) -> None:
        self._backend.exit_master(self._config.data_spec)
        self._backend.exit_master(self._config.login_spec)


class RealSshBackend:
    """Production SSH backend using OpenSSH and hpc_ssh_interactive.py."""

    def __init__(self, config: SessionConfig) -> None:
        self._config = config
        self._ssh_opts = [
            "-o",
            "PreferredAuthentications=keyboard-interactive,password",
            "-o",
            "PubkeyAuthentication=no",
            "-o",
            "ControlMaster=auto",
            "-o",
            "ControlPersist={0}".format(config.control_persist),
            "-o",
            "ControlPath={0}".format(config.control_path),
            "-o",
            "ServerAliveInterval=60",
            "-o",
            "ServerAliveCountMax=3",
            "-o",
            "TCPKeepAlive=yes",
        ]

    def _run(
        self, args: Sequence[str], *, check: bool = True, capture: bool = False
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            list(args),
            check=check,
            capture_output=capture,
            text=True,
        )

    def control_check(self, spec: str) -> bool:
        proc = self._run(
            ["ssh", *self._ssh_opts, "-O", "check", spec],
            check=False,
            capture=True,
        )
        return proc.returncode == 0

    def remote_probe(self, spec: str, token: str) -> bool:
        proc = self._run(
            [
                "timeout",
                "5",
                "ssh",
                *self._ssh_opts,
                spec,
                "echo {0}; hostname".format(PROBE_MARKER),
            ],
            check=False,
            capture=True,
        )
        if proc.returncode != 0:
            return False
        out = proc.stdout or ""
        return PROBE_MARKER in out and token in out

    def exit_master(self, spec: str) -> None:
        self._run(["ssh", *self._ssh_opts, "-O", "exit", spec], check=False)

    def remove_stale_socket(self, hostname: str, spec: str) -> None:
        sock = Path(self._config.control_dir) / "{0}@{1}:22".format(
            self._config.user, hostname
        )
        if sock.is_socket() and not self.control_check(spec):
            sock.unlink(missing_ok=True)

    def _get_dpapi_password(self) -> str:
        ps = self._config.powershell_exe
        if not Path(ps).exists():
            raise RuntimeError("powershell.exe not found: {0}".format(ps))
        proc = self._run(
            [
                ps,
                "-NoProfile",
                "-Command",
                """
$ErrorActionPreference = "Stop"
$p = Join-Path $env:LOCALAPPDATA "AI_HPC\\hpc_password.dpapi"
if (-not (Test-Path -LiteralPath $p)) { Write-Error "DPAPI password missing. Run hpc_wsl.ps1 -Action set-password on Windows."; exit 1 }
$enc = (Get-Content -LiteralPath $p -Raw -Encoding ASCII).Trim()
$sec = ConvertTo-SecureString $enc
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
try {
  $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  [Console]::Out.Write($plain)
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
}
""".strip(),
            ],
            capture=True,
        )
        password = (proc.stdout or "").replace("\r", "").strip()
        if not password:
            raise RuntimeError("empty DPAPI password")
        return password

    def open_session(
        self, role: Role, spec: str, hostname: str, token: str, label: str
    ) -> None:
        del role  # role-specific fields already passed as spec/hostname/token/label
        password = self._get_dpapi_password()
        env = os.environ.copy()
        env["HPC_SSH_PASSWORD"] = password
        env["HPC_TOTP_SEED_FILE"] = self._config.totp_seed_file
        env["HPC_OTP_TIMING_PATH"] = self._config.otp_timing_path
        helper = self._config.scripts_dir / "hpc_ssh_interactive.py"
        proc = subprocess.run(
            [
                sys.executable,
                str(helper),
                "--spec",
                spec,
                "--control-path",
                self._config.control_path,
                "--persist",
                self._config.control_persist,
                "--host-label",
                hostname,
                "--probe-marker",
                PROBE_MARKER,
                "--probe-host-token",
                token,
            ],
            env=env,
            check=False,
        )
        password = ""
        if proc.returncode != 0:
            raise RuntimeError(
                "interactive SSH setup failed for {0} (exit {1})".format(
                    label, proc.returncode
                )
            )


def load_session_module(config_path: str | Path) -> SessionModule:
    cfg = hpc_config_lib.load_config(config_path)
    session_cfg = session_config_from_mapping(cfg)
    Path(session_cfg.control_dir).mkdir(parents=True, exist_ok=True)
    Path(session_cfg.state_dir).mkdir(parents=True, exist_ok=True)
    os.chmod(session_cfg.state_dir, 0o700)
    return SessionModule(session_cfg, RealSshBackend(session_cfg))


def _cmd_status(args: argparse.Namespace) -> int:
    module = load_session_module(args.config)
    for line in module.format_status_lines():
        print(line)
    return 0


def _cmd_ensure_both(args: argparse.Namespace) -> int:
    module = load_session_module(args.config)

    def log(msg: str) -> None:
        print(msg, file=sys.stderr)

    try:
        module.ensure_both(log=log)
    except RuntimeError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1
    return 0


def _cmd_ensure_role(args: argparse.Namespace) -> int:
    module = load_session_module(args.config)
    role: Role = args.role

    def log(msg: str) -> None:
        print(msg, file=sys.stderr)

    try:
        module.ensure_role(role, log=log)
    except RuntimeError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1
    return 0


def _cmd_close(args: argparse.Namespace) -> int:
    module = load_session_module(args.config)
    module.close()
    cfg = module.config
    print(
        "Closed ControlMaster sessions for {0} and {1}.".format(
            cfg.data_spec, cfg.login_spec
        ),
        file=sys.stderr,
    )
    return 0


def _cmd_is_healthy(args: argparse.Namespace) -> int:
    module = load_session_module(args.config)
    ok = module.is_role_healthy(args.role)
    return 0 if ok else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI_HPC SSH session module.")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, handler in (
        ("status", _cmd_status),
        ("ensure-both", _cmd_ensure_both),
        ("close", _cmd_close),
    ):
        cmd = sub.add_parser(name)
        cmd.add_argument("--config", type=Path, required=True)
        cmd.set_defaults(func=handler)

    ensure_role_p = sub.add_parser("ensure-role")
    ensure_role_p.add_argument("--config", type=Path, required=True)
    ensure_role_p.add_argument("--role", choices=["Data", "Login"], required=True)
    ensure_role_p.set_defaults(func=_cmd_ensure_role)

    healthy_p = sub.add_parser("is-healthy")
    healthy_p.add_argument("--config", type=Path, required=True)
    healthy_p.add_argument("--role", choices=["Data", "Login"], required=True)
    healthy_p.set_defaults(func=_cmd_is_healthy)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
