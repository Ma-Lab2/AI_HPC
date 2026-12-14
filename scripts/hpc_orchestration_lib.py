#!/usr/bin/env python3
"""日常连接编排模块 — path-up 等待、无提权修路与载荷重试。

行为
调用方经 `load_daily_orchestration` 取得 `DailyOrchestration`；
确保会话用 `ensure_session`；载荷用 `ssh`、`put`、`get`。
生产 adapter：`WindowsRepairAdapter`、`OpenSshPayloadAdapter`、`SystemClock`；
elevation 判定用 `repair_needs_elevation_from_output`。
类型：`PayloadResult`、`RepairOutcome`、`PathUnreachable`、`SessionEnsureFailed`、`Role`。
常量：`WAIT_INTERVAL_SEC`、`WAIT_MAX_SEC`、`REPAIR_NEEDS_ELEVATION_SENTINEL`。

不变量
本模块独占首次 path-up 的 `--wait`、无提权修路、以及 ssh/put/get 同一套「失败则再修一次、不再 wait」retry。
不自动 UAC；不把 doctor / `probe-network` / 人发起的 `repair-routes-elevated` 收进来。
会话就绪见会话模块；OpenSSH 控制面见 SSH 控制核；banner 与失败三态见网络路径模块。

何时必须下钻
能停：只确保会话或跑 ssh/put/get，或跳到上文公开名字看签名即可。
读本文件后半：`_` helpers、CLI（`main` / argparse）。
打开碎片：`scripts/hpc_wsl.ps1`（Windows 修路 adapter）；
`scripts/hpc_route_lib.ps1`（路由修法）；
`scripts/hpc_repair_routes_elevated.ps1`（提权修路，人发起，不归本模块）。
`hpc.sh` 只做 CLI adapter。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Protocol, Sequence

import hpc_network_path_lib  # noqa: E402
import hpc_session_lib  # noqa: E402
import hpc_ssh_kernel  # noqa: E402
import hpc_config_lib  # noqa: E402

Role = Literal["Data", "Login"]
SessionEnsureScope = Literal["both"] | Role
LogFn = Callable[[str], None]
NetworkFailureReason = hpc_network_path_lib.NetworkFailureReason

WAIT_INTERVAL_SEC = 15
WAIT_MAX_SEC = 300
REPAIR_NEEDS_ELEVATION_SENTINEL = "HPC_REPAIR_NEEDS_ELEVATION=1"


@dataclass(frozen=True)
class PayloadResult:
    returncode: int
    stdout: bytes
    stderr: bytes


@dataclass(frozen=True)
class RepairOutcome:
    ok: bool
    needs_elevation: bool


class PathUnreachable(Exception):
    def __init__(
        self, reason: NetworkFailureReason, elapsed_sec: float
    ) -> None:
        self.reason = reason
        self.elapsed_sec = elapsed_sec
        super().__init__(hpc_network_path_lib.failure_message(reason))


class SessionEnsureFailed(Exception):
    def __init__(self, scope: SessionEnsureScope) -> None:
        self.scope = scope
        super().__init__("session ensure failed: {0}".format(scope))


class RepairAdapter(Protocol):
    def repair(self) -> RepairOutcome: ...


class PayloadAdapter(Protocol):
    def ssh(self, role: Role, argv: Sequence[str]) -> PayloadResult: ...

    def put(
        self,
        role: Role,
        local_path: str,
        remote_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult: ...

    def get(
        self,
        role: Role,
        remote_path: str,
        local_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult: ...


class Clock(Protocol):
    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def repair_needs_elevation_from_output(output: str) -> bool:
    return REPAIR_NEEDS_ELEVATION_SENTINEL in (output or "")


class WindowsRepairAdapter:
    """Unprivileged Windows route repair; never launches UAC."""

    def __init__(
        self,
        *,
        cluster: str,
        repo_root: Path,
        powershell_exe: str | None = None,
        log: LogFn | None = None,
    ) -> None:
        self._cluster = cluster
        self._repo_root = Path(repo_root)
        self._powershell_exe = powershell_exe or os.environ.get(
            "HPC_POWERSHELL_EXE",
            "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
        )
        self._log = log or (lambda _msg: None)

    def repair(self) -> RepairOutcome:
        ps1 = _windows_ps1_path(self._repo_root)
        if not ps1:
            return RepairOutcome(ok=False, needs_elevation=False)
        self._log(
            "+ powershell -ExecutionPolicy Bypass -File {0} -Cluster {1} -Action repair-routes".format(
                ps1, self._cluster
            )
        )
        env = os.environ.copy()
        env["HPC_REPAIR_MACHINE_READABLE"] = "1"
        try:
            proc = subprocess.run(
                [
                    self._powershell_exe,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    ps1,
                    "-Cluster",
                    self._cluster,
                    "-Action",
                    "repair-routes",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                env=env,
            )
        except OSError:
            return RepairOutcome(ok=False, needs_elevation=False)
        output = "{0}\n{1}".format(proc.stdout or "", proc.stderr or "")
        ok = proc.returncode == 0
        needs_elevation = (not ok) and repair_needs_elevation_from_output(output)
        return RepairOutcome(ok=ok, needs_elevation=needs_elevation)


class OpenSshPayloadAdapter:
    """Runs payload ssh/scp with the control-kernel option vector; kernel does not run payload."""

    def __init__(self, session_config: hpc_session_lib.SessionConfig) -> None:
        kernel_cfg = hpc_ssh_kernel.KernelConfig(
            user=session_config.user,
            control_persist=session_config.control_persist,
            control_path=session_config.control_path,
            control_dir=session_config.control_dir,
            tcp_port=session_config.tcp_port,
        )
        kernel = hpc_ssh_kernel.SshControlKernel(kernel_cfg)
        self._opts = kernel.option_vector
        self._scp_opts = kernel.scp_option_vector
        self._config = session_config

    def ssh(self, role: Role, argv: Sequence[str]) -> PayloadResult:
        spec = self._config.spec_for(role)
        return _run_inherited(["ssh", *self._opts, spec, *list(argv)])

    def put(
        self,
        role: Role,
        local_path: str,
        remote_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult:
        spec = self._config.spec_for(role)
        cmd = ["scp", *self._scp_opts]
        if recursive:
            cmd.append("-r")
        cmd.extend([local_path, "{0}:{1}".format(spec, remote_path)])
        return _run_inherited(cmd)

    def get(
        self,
        role: Role,
        remote_path: str,
        local_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult:
        spec = self._config.spec_for(role)
        cmd = ["scp", *self._scp_opts]
        if recursive:
            cmd.append("-r")
        cmd.extend(["{0}:{1}".format(spec, remote_path), local_path])
        return _run_inherited(cmd)


def _run_inherited(argv: Sequence[str]) -> PayloadResult:
    proc = subprocess.run(list(argv), capture_output=True, check=False)
    return PayloadResult(
        proc.returncode, proc.stdout or b"", proc.stderr or b""
    )


def _windows_ps1_path(repo_root: Path) -> str:
    target = str(Path(repo_root) / "scripts" / "hpc_wsl.ps1")
    proc = subprocess.run(
        ["wslpath", "-w", target],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _stderr_log(msg: str) -> None:
    print(msg, file=sys.stderr)


class DailyOrchestration:
    def __init__(
        self,
        *,
        wait: bool,
        network: hpc_network_path_lib.NetworkPathModule,
        session: hpc_session_lib.SessionModule,
        repair: RepairAdapter,
        payload: PayloadAdapter,
        clock: Clock,
        log: LogFn | None = None,
    ) -> None:
        self._wait = wait
        self._network = network
        self._session = session
        self._repair = repair
        self._payload = payload
        self._clock = clock
        self._log = log or _stderr_log

    def ensure_session(self) -> None:
        self._path_up(allow_wait=self._wait)
        try:
            self._session.ensure_both(log=self._log)
        except RuntimeError as exc:
            raise SessionEnsureFailed("both") from exc

    def ssh(self, role: Role, argv: Sequence[str]) -> PayloadResult:
        return self._with_payload_retry(
            role, lambda: self._payload.ssh(role, argv)
        )

    def put(
        self,
        role: Role,
        local_path: str,
        remote_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult:
        return self._with_payload_retry(
            role,
            lambda: self._payload.put(
                role, local_path, remote_path, recursive=recursive
            ),
        )

    def get(
        self,
        role: Role,
        remote_path: str,
        local_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult:
        return self._with_payload_retry(
            role,
            lambda: self._payload.get(
                role, remote_path, local_path, recursive=recursive
            ),
        )

    def _with_payload_retry(
        self, role: Role, op: Callable[[], PayloadResult]
    ) -> PayloadResult:
        self._path_up(allow_wait=self._wait)
        self._ensure_role(role)
        result = op()
        if result.returncode == 0:
            return result
        self._log(
            "payload failed (rc={0}); forcing network repair + session rebuild...".format(
                result.returncode
            )
        )
        self._path_up(allow_wait=False)
        self._ensure_role(role)
        return op()

    def _ensure_role(self, role: Role) -> None:
        try:
            self._session.ensure_role(role, log=self._log)
        except RuntimeError as exc:
            raise SessionEnsureFailed(role) from exc

    def _path_up(self, *, allow_wait: bool) -> None:
        started = self._clock.monotonic()
        while True:
            if self._network.probe().path_up:
                return
            self._log("Network probe failed; requesting Windows route repair...")
            outcome = self._repair.repair()
            if self._network.probe().path_up:
                return
            reason = self._network.classify(
                repair_needs_elevation=outcome.needs_elevation
            )
            elapsed = self._clock.monotonic() - started
            if not allow_wait:
                raise PathUnreachable(reason, elapsed)
            if elapsed >= WAIT_MAX_SEC:
                self._log("Gave up after {0}s (--wait).".format(WAIT_MAX_SEC))
                raise PathUnreachable(reason, elapsed)
            self._log(
                "Retrying network probe in {0}s (elapsed {1:.0f}s / {2}s)...".format(
                    WAIT_INTERVAL_SEC, elapsed, WAIT_MAX_SEC
                )
            )
            self._clock.sleep(WAIT_INTERVAL_SEC)


def load_daily_orchestration(
    config_path: str | Path,
    *,
    wait: bool,
    cluster: str,
    repo_root: Path,
    powershell_exe: str | None = None,
    log: LogFn | None = None,
) -> DailyOrchestration:
    emit = log or _stderr_log
    resolved = Path(config_path).resolve()
    cfg = hpc_config_lib.load_config(resolved)
    network = hpc_network_path_lib.NetworkPathModule(
        hpc_network_path_lib.network_path_config_from_mapping(cfg)
    )
    session_cfg = hpc_session_lib.session_config_from_mapping(
        cfg, config_path=resolved
    )
    Path(session_cfg.control_dir).mkdir(parents=True, exist_ok=True)
    Path(session_cfg.state_dir).mkdir(parents=True, exist_ok=True)
    os.chmod(session_cfg.state_dir, 0o700)
    session = hpc_session_lib.SessionModule(
        session_cfg, hpc_session_lib.RealSshBackend(session_cfg)
    )
    repair = WindowsRepairAdapter(
        cluster=cluster,
        repo_root=Path(repo_root),
        powershell_exe=powershell_exe,
        log=emit,
    )
    payload = OpenSshPayloadAdapter(session.config)
    return DailyOrchestration(
        wait=wait,
        network=network,
        session=session,
        repair=repair,
        payload=payload,
        clock=SystemClock(),
        log=emit,
    )


def _print_path_unreachable(exc: PathUnreachable) -> None:
    print(exc.reason.value, file=sys.stderr)
    print(hpc_network_path_lib.failure_message(exc.reason), file=sys.stderr)


def _emit_payload(result: PayloadResult) -> int:
    if result.stdout:
        sys.stdout.buffer.write(result.stdout)
    if result.stderr:
        sys.stderr.buffer.write(result.stderr)
    return int(result.returncode)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--cluster", required=True)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--wait", action="store_true", default=False)
    parser.add_argument("--powershell-exe", default=None)


def _load_from_args(args: argparse.Namespace) -> DailyOrchestration:
    return load_daily_orchestration(
        args.config,
        wait=bool(args.wait),
        cluster=args.cluster,
        repo_root=args.repo_root,
        powershell_exe=args.powershell_exe,
    )


def _cmd_ensure_session(args: argparse.Namespace) -> int:
    orch = _load_from_args(args)
    try:
        orch.ensure_session()
    except PathUnreachable as exc:
        _print_path_unreachable(exc)
        print("ERROR: HPC network path unreachable", file=sys.stderr)
        return 1
    except SessionEnsureFailed as exc:
        print("ERROR: ensure-session failed ({0})".format(exc.scope), file=sys.stderr)
        return 1
    return 0


def _cmd_ssh(args: argparse.Namespace) -> int:
    orch = _load_from_args(args)
    argv = list(args.remote_argv)
    if argv and argv[0] == "--":
        argv = argv[1:]
    try:
        return _emit_payload(orch.ssh(args.role, argv))
    except PathUnreachable as exc:
        _print_path_unreachable(exc)
        print("ERROR: HPC network path unreachable", file=sys.stderr)
        return 1
    except SessionEnsureFailed as exc:
        print(
            "ERROR: ensure-role {0} failed".format(exc.scope),
            file=sys.stderr,
        )
        return 1


def _cmd_put(args: argparse.Namespace) -> int:
    orch = _load_from_args(args)
    try:
        return _emit_payload(
            orch.put(
                args.role,
                args.local,
                args.remote,
                recursive=bool(args.recursive),
            )
        )
    except PathUnreachable as exc:
        _print_path_unreachable(exc)
        print("ERROR: HPC network path unreachable", file=sys.stderr)
        return 1
    except SessionEnsureFailed as exc:
        print(
            "ERROR: ensure-role {0} failed".format(exc.scope),
            file=sys.stderr,
        )
        return 1


def _cmd_get(args: argparse.Namespace) -> int:
    orch = _load_from_args(args)
    try:
        return _emit_payload(
            orch.get(
                args.role,
                args.remote,
                args.local,
                recursive=bool(args.recursive),
            )
        )
    except PathUnreachable as exc:
        _print_path_unreachable(exc)
        print("ERROR: HPC network path unreachable", file=sys.stderr)
        return 1
    except SessionEnsureFailed as exc:
        print(
            "ERROR: ensure-role {0} failed".format(exc.scope),
            file=sys.stderr,
        )
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI_HPC daily connection orchestration.")
    sub = parser.add_subparsers(dest="command", required=True)

    ensure_p = sub.add_parser("ensure-session")
    _add_common(ensure_p)
    ensure_p.set_defaults(func=_cmd_ensure_session)

    ssh_p = sub.add_parser("ssh")
    _add_common(ssh_p)
    ssh_p.add_argument("--role", choices=["Data", "Login"], required=True)
    ssh_p.add_argument("remote_argv", nargs=argparse.REMAINDER)
    ssh_p.set_defaults(func=_cmd_ssh)

    put_p = sub.add_parser("put")
    _add_common(put_p)
    put_p.add_argument("--role", choices=["Data", "Login"], required=True)
    put_p.add_argument("--local", required=True)
    put_p.add_argument("--remote", required=True)
    put_p.add_argument("--recursive", action="store_true", default=False)
    put_p.set_defaults(func=_cmd_put)

    get_p = sub.add_parser("get")
    _add_common(get_p)
    get_p.add_argument("--role", choices=["Data", "Login"], required=True)
    get_p.add_argument("--local", required=True)
    get_p.add_argument("--remote", required=True)
    get_p.add_argument("--recursive", action="store_true", default=False)
    get_p.set_defaults(func=_cmd_get)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
