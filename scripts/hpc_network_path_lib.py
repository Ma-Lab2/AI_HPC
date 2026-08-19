#!/usr/bin/env python3
"""网络路径 — Data 与 Login 端点 SSH banner 可达性的权威。

行为
加载用 `load_network_path_module`；构造配置用 `network_path_config_from_mapping`。
探测用 `probe_path`、`probe_endpoint_banner`、`NetworkPathModule.probe`；
失败分类用 `classify_failure`、`NetworkPathModule.classify`、`failure_message`；
doctor 行用 `NetworkPathModule.format_doctor_lines`、`gather_adapter_facts`。
辅助：`banner_ident_ok`、`probe_targets`、`default_tcp_connect`。
类型：`NetworkPathConfig`、`PathProbeResult`、`NetworkFailureReason`、`AdapterFacts`。

不变量
本模块独占 banner 可达与三态失败原因；两端 banner 都通才算 path-up。
不分类会话就绪三态；wait 循环与无提权修路编排属日常连接编排；不自动 UAC。

何时必须下钻
能停：只探 banner、分类失败或格式化 doctor 行，或跳到上文公开名字看签名即可。
读本文件后半：`NetworkPathModule` 内部、`_` helpers、CLI（`main` / argparse）。
打开碎片：`scripts/hpc_route_lib.ps1`（Windows 修路，本模块不跑提权 repair）。
会话就绪见会话模块公开面；path-up wait 见日常连接编排公开面。
"""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Mapping, Sequence

import hpc_config_lib  # noqa: E402

TcpConnect = Callable[[str, int, float], bytes | None]


class NetworkFailureReason(str, Enum):
    NO_CAMPUS_PATH = "no_campus_path"
    VPN_EXPIRED = "vpn_expired"
    NEEDS_ELEVATION = "needs_elevation"


@dataclass(frozen=True)
class AdapterFacts:
    ivanti_up: bool


@dataclass(frozen=True)
class EndpointProbeResult:
    host: str
    ip: str
    ok: bool


@dataclass(frozen=True)
class PathProbeResult:
    login: EndpointProbeResult
    data: EndpointProbeResult

    @property
    def path_up(self) -> bool:
        return self.login.ok and self.data.ok


@dataclass(frozen=True)
class NetworkPathConfig:
    login_host: str
    data_host: str
    login_ip: str
    data_ip: str
    tcp_port: int
    banner_timeout_sec: float


def network_path_config_from_mapping(cfg: Mapping[str, object]) -> NetworkPathConfig:
    endpoints = cfg.get("hpc_endpoints") or {}
    if not isinstance(endpoints, dict):
        endpoints = {}
    return NetworkPathConfig(
        login_host=str(cfg["login_host"]),
        data_host=str(cfg["data_host"]),
        login_ip=str(endpoints.get("login_ip") or ""),
        data_ip=str(endpoints.get("data_ip") or ""),
        tcp_port=int(cfg.get("hpc_tcp_port") or 22),
        banner_timeout_sec=float(cfg.get("hpc_banner_timeout_sec") or 4),
    )


def banner_ident_ok(ident: bytes) -> bool:
    return bool(ident) and ident.startswith(b"SSH-")


def probe_targets(host: str, ip: str) -> list[str]:
    targets: list[str] = []
    if ip.strip():
        targets.append(ip.strip())
    if host.strip():
        targets.append(host.strip())
    return targets


def probe_endpoint_banner(
    host: str,
    ip: str,
    *,
    port: int,
    timeout_sec: float,
    connect: TcpConnect,
) -> bool:
    for target in probe_targets(host, ip):
        ident = connect(target, port, timeout_sec)
        if ident is not None and banner_ident_ok(ident):
            return True
    return False


def probe_path(
    *,
    login_host: str,
    login_ip: str,
    data_host: str,
    data_ip: str,
    port: int,
    timeout_sec: float,
    connect: TcpConnect,
) -> PathProbeResult:
    login_ok = probe_endpoint_banner(
        login_host, login_ip, port=port, timeout_sec=timeout_sec, connect=connect
    )
    data_ok = probe_endpoint_banner(
        data_host, data_ip, port=port, timeout_sec=timeout_sec, connect=connect
    )
    return PathProbeResult(
        login=EndpointProbeResult(host=login_host, ip=login_ip, ok=login_ok),
        data=EndpointProbeResult(host=data_host, ip=data_ip, ok=data_ok),
    )


def classify_failure(
    *,
    adapter_facts: AdapterFacts,
    repair_needs_elevation: bool,
) -> NetworkFailureReason:
    if repair_needs_elevation:
        return NetworkFailureReason.NEEDS_ELEVATION
    if adapter_facts.ivanti_up:
        return NetworkFailureReason.VPN_EXPIRED
    return NetworkFailureReason.NO_CAMPUS_PATH


def failure_message(reason: NetworkFailureReason) -> str:
    if reason == NetworkFailureReason.NEEDS_ELEVATION:
        return (
            "HPC SSH banner unreachable; route repair needs administrator approval. "
            "Run: ./scripts/hpc.sh --cluster <cluster> --action repair-routes-elevated"
        )
    if reason == NetworkFailureReason.VPN_EXPIRED:
        return (
            "HPC SSH banner unreachable. Ivanti appears connected but campus path failed — "
            "VPN session may be expired; reconnect Ivanti."
        )
    return (
        "HPC SSH banner unreachable and no campus VPN candidate found. "
        "Please open Ivanti (campus VPN) and retry."
    )


def default_tcp_connect(host: str, port: int, timeout_sec: float) -> bytes | None:
    try:
        with socket.create_connection((host, port), timeout=timeout_sec) as sock:
            sock.settimeout(timeout_sec)
            return sock.recv(64)
    except OSError:
        return None


def gather_adapter_facts(
    *,
    powershell_exe: str | None = None,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess[str]] | None = None,
) -> AdapterFacts:
    exe = powershell_exe or "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    run = runner or (
        lambda argv: subprocess.run(
            argv, capture_output=True, text=True, check=False
        )
    )
    script = (
        '$ErrorActionPreference = "SilentlyContinue"; '
        '$up = Get-NetAdapter | Where-Object { $_.Status -eq "Up" }; '
        '$ivanti = @($up | Where-Object { '
        '$_.InterfaceDescription -match "Ivanti|Pulse Secure|Corporate" '
        '-or $_.Name -match "Ivanti|Pulse|Corporate" }).Count; '
        'Write-Output $ivanti'
    )
    proc = run([exe, "-NoProfile", "-Command", script])
    ivanti_up = False
    if proc.returncode == 0:
        text = (proc.stdout or "").strip().splitlines()
        if text:
            try:
                ivanti_up = int(text[-1].strip()) > 0
            except ValueError:
                ivanti_up = False
    return AdapterFacts(ivanti_up=ivanti_up)


class NetworkPathModule:
    def __init__(
        self,
        config: NetworkPathConfig,
        *,
        connect: TcpConnect | None = None,
        adapter_facts_provider: Callable[[], AdapterFacts] | None = None,
    ) -> None:
        self._config = config
        self._connect = connect or default_tcp_connect
        self._adapter_facts_provider = adapter_facts_provider or gather_adapter_facts

    def probe(self) -> PathProbeResult:
        cfg = self._config
        return probe_path(
            login_host=cfg.login_host,
            login_ip=cfg.login_ip,
            data_host=cfg.data_host,
            data_ip=cfg.data_ip,
            port=cfg.tcp_port,
            timeout_sec=cfg.banner_timeout_sec,
            connect=self._connect,
        )

    def classify(self, *, repair_needs_elevation: bool = False) -> NetworkFailureReason:
        return classify_failure(
            adapter_facts=self._adapter_facts_provider(),
            repair_needs_elevation=repair_needs_elevation,
        )

    def format_doctor_lines(self, result: PathProbeResult | None = None) -> list[str]:
        probe = result if result is not None else self.probe()
        lines = ["Network banner probe:"]
        lines.append(
            "  login: {0}".format("ok" if probe.login.ok else "FAIL")
        )
        lines.append(
            "  data:  {0}".format("ok" if probe.data.ok else "FAIL")
        )
        return lines


def load_network_path_module(config_path: str | Path) -> NetworkPathModule:
    cfg = hpc_config_lib.load_config(config_path)
    return NetworkPathModule(network_path_config_from_mapping(cfg))


def _cmd_probe(args: argparse.Namespace) -> int:
    module = load_network_path_module(args.config)
    return 0 if module.probe().path_up else 1


def _cmd_doctor(args: argparse.Namespace) -> int:
    module = load_network_path_module(args.config)
    result = module.probe()
    for line in module.format_doctor_lines(result):
        print(line)
    return 0 if result.path_up else 1


def _cmd_classify(args: argparse.Namespace) -> int:
    module = load_network_path_module(args.config)
    reason = module.classify(repair_needs_elevation=bool(args.repair_needs_elevation))
    print(reason.value)
    print(failure_message(reason), file=sys.stderr)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI_HPC network path module.")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, handler in (
        ("probe", _cmd_probe),
        ("doctor", _cmd_doctor),
    ):
        cmd = sub.add_parser(name)
        cmd.add_argument("--config", type=Path, required=True)
        cmd.set_defaults(func=handler)

    classify_p = sub.add_parser("classify")
    classify_p.add_argument("--config", type=Path, required=True)
    classify_p.add_argument(
        "--repair-needs-elevation",
        action="store_true",
        default=False,
    )
    classify_p.set_defaults(func=_cmd_classify)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
