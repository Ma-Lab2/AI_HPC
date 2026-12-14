#!/usr/bin/env python3
"""SSH 控制核 — OpenSSH 控制面选项、探活与 socket 身份的权威。

行为
构造用 `kernel_config_from_mapping`、`load_kernel`；选项向量用 `ssh_option_vector`、`scp_option_vector`；
socket 路径用 `socket_path_for`；探活判定用 `probe_passed`。
运行时用 `SshControlKernel`：`control_check`、`remote_probe`、`exit_master`、
`remove_stale_socket`；读选项用 `option_vector`、`scp_option_vector`。类型：`KernelConfig`。
常量：`PROBE_MARKER`、`PROBE_TIMEOUT_SEC`。

不变量
本模块独占 OpenSSH 控制面；返回 control / probe 事实，不分类 `healthy` / `stale` / `missing`。
核不跑载荷 ssh / scp；会话就绪见会话模块；载荷 retry 见日常连接编排。

何时必须下钻
能停：只取选项向量或做 control / probe / exit，或跳到上文公开名字看签名即可。
读本文件后半：`SshControlKernel` 内部、`_default_runner`、CLI（`main` / argparse）。
会话就绪见会话模块公开面；载荷执行见日常连接编排公开面。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

SCRIPTS_DIR = Path(__file__).resolve().parent

import hpc_config_lib  # noqa: E402

PROBE_MARKER = "__hpc_probe_ok__"
PROBE_TIMEOUT_SEC = 15

RunResult = subprocess.CompletedProcess[str]
Runner = Callable[[Sequence[str]], RunResult]


@dataclass(frozen=True)
class KernelConfig:
    user: str
    control_persist: str
    control_path: str
    control_dir: str
    tcp_port: int


def kernel_config_from_mapping(
    cfg: Mapping[str, object],
    *,
    control_dir: str | None = None,
) -> KernelConfig:
    user = str(cfg["user"])
    resolved_control = control_dir or str(Path.home() / ".ssh" / "pku_hpc_cm")
    tcp_port = int(cfg.get("hpc_tcp_port") or 22)
    return KernelConfig(
        user=user,
        control_persist=str(cfg.get("control_persist") or "24h"),
        control_path=str(Path(resolved_control) / "%r@%h:%p"),
        control_dir=resolved_control,
        tcp_port=tcp_port,
    )


def _common_option_vector(config: KernelConfig) -> list[str]:
    return [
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


def ssh_option_vector(config: KernelConfig) -> list[str]:
    return [*_common_option_vector(config), "-p", str(config.tcp_port)]


def scp_option_vector(config: KernelConfig) -> list[str]:
    # scp uses -P for the TCP port; -p means preserve file attributes.
    return [*_common_option_vector(config), "-P", str(config.tcp_port)]


def socket_path_for(config: KernelConfig, hostname: str) -> Path:
    return Path(config.control_dir) / "{0}@{1}:{2}".format(
        config.user, hostname, config.tcp_port
    )


def probe_passed(
    returncode: int, stdout: str, stderr: str, marker: str, token: str
) -> bool:
    del stderr
    if returncode != 0:
        return False
    out = stdout or ""
    return marker in out and token in out


def _default_runner(argv: Sequence[str]) -> RunResult:
    return subprocess.run(
        list(argv),
        check=False,
        capture_output=True,
        text=True,
    )


class SshControlKernel:
    """OpenSSH control-plane operations; returns facts, not readiness states."""

    def __init__(
        self, config: KernelConfig, runner: Runner | None = None
    ) -> None:
        self._config = config
        self._runner = runner or _default_runner
        self._opts = ssh_option_vector(config)
        self._scp_opts = scp_option_vector(config)

    @property
    def config(self) -> KernelConfig:
        return self._config

    @property
    def option_vector(self) -> list[str]:
        return list(self._opts)

    @property
    def scp_option_vector(self) -> list[str]:
        return list(self._scp_opts)

    def control_check(self, spec: str) -> bool:
        proc = self._runner(["ssh", *self._opts, "-O", "check", spec])
        return proc.returncode == 0

    def remote_probe(self, spec: str, token: str) -> bool:
        proc = self._runner(
            [
                "timeout",
                str(PROBE_TIMEOUT_SEC),
                "ssh",
                *self._opts,
                spec,
                "echo {0}; hostname".format(PROBE_MARKER),
            ]
        )
        return probe_passed(
            proc.returncode,
            proc.stdout or "",
            proc.stderr or "",
            PROBE_MARKER,
            token,
        )

    def exit_master(self, spec: str) -> None:
        self._runner(["ssh", *self._opts, "-O", "exit", spec])

    def remove_stale_socket(self, hostname: str, spec: str) -> None:
        sock = socket_path_for(self._config, hostname)
        if sock.is_socket() and not self.control_check(spec):
            sock.unlink(missing_ok=True)


def load_kernel(
    config_path: str | Path, *, control_dir: str | None = None
) -> SshControlKernel:
    cfg = hpc_config_lib.load_config(config_path)
    kernel_cfg = kernel_config_from_mapping(
        cfg, control_dir=control_dir or os.environ.get("HPC_CONTROL_DIR")
    )
    Path(kernel_cfg.control_dir).mkdir(parents=True, exist_ok=True)
    return SshControlKernel(kernel_cfg)


def _cmd_options(args: argparse.Namespace) -> int:
    kernel = load_kernel(args.config, control_dir=args.control_dir)
    opts = kernel.scp_option_vector if args.target == "scp" else kernel.option_vector
    for opt in opts:
        print(opt)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI_HPC SSH control kernel.")
    sub = parser.add_subparsers(dest="command", required=True)

    options_p = sub.add_parser("options", help="Print SSH/SCP option vector (one per line)")
    options_p.add_argument("--config", type=Path, required=True)
    options_p.add_argument("--control-dir", default=None)
    options_p.add_argument(
        "--for",
        dest="target",
        choices=("ssh", "scp"),
        default="ssh",
        help="Target OpenSSH tool (default: ssh).",
    )
    options_p.set_defaults(func=_cmd_options)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
