#!/usr/bin/env python3
"""配额 — 集群 quota 工具输出的解析与 quota-json 权威。

行为
解析 GPFS / Lustre 文本用 `parse_gpfs_quota_output`、`parse_lustre_quota_output`；
统一转换用 `convert_to_quota_json`；远端退出码包装用 `from_remote`。
人类可读尺寸用 `human_size_to_bytes`、`bytes_to_human`；
构造 payload 用 `new_quota_payload`。

不变量
本模块是 quota-json 的唯一解析权威；不在本机用 du 代替集群 quota 工具。
stdout 仅 JSON，供外仓 preflight；查询命令在 login 节点经 WSL 入口发起。
`quota_tool` 路径来自集群配置。

何时必须下钻
能停：只解析 quota 文本或生成 JSON，或跳到上文公开名字看签名即可。
读本文件后半：`_` regex / helpers、CLI（`main`）。
集群配置中的 `quota_tool` 见配置模块公开面；远端执行见日常连接编排公开面。
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any, Optional


_SIZE_RE = re.compile(
    r"^([0-9]*\.?[0-9]+)\s*([KMGTkmgt]?)(?:i?B|bytes?)?$"
)
_MULTIPLIERS = {
    "": 1,
    "K": 1024,
    "M": 1024**2,
    "G": 1024**3,
    "T": 1024**4,
    "P": 1024**5,
    "E": 1024**6,
}


def human_size_to_bytes(token: str) -> int:
    value = token.strip()
    if not value or value == "-":
        return 0
    match = _SIZE_RE.match(value)
    if match:
        number = float(match.group(1))
        suffix = match.group(2).upper()
        return int(round(number * _MULTIPLIERS.get(suffix, 1)))
    return int(float(value))


def bytes_to_human(num_bytes: int) -> str:
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(num_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{value:.2f} TB"


def new_quota_payload(
    *,
    filesystem: str,
    used_human: str,
    limit_human: str,
    query_command: str,
    cluster: str = "",
    fmt: str = "",
) -> dict[str, Any]:
    used_bytes = human_size_to_bytes(used_human)
    limit_bytes = human_size_to_bytes(limit_human)
    free_bytes: Optional[int]
    used_percent: Optional[float]
    if limit_bytes > 0:
        free_bytes = max(limit_bytes - used_bytes, 0)
        used_percent = round(100.0 * used_bytes / limit_bytes, 2)
    else:
        free_bytes = None
        used_percent = None
    return {
        "status": "ok",
        "cluster": cluster,
        "query_command": query_command,
        "format": fmt,
        "filesystem": filesystem,
        "used_bytes": used_bytes,
        "limit_bytes": limit_bytes,
        "free_bytes": free_bytes,
        "used_human": used_human,
        "limit_human": limit_human,
        "free_human": bytes_to_human(free_bytes) if free_bytes is not None else None,
        "used_percent": used_percent,
    }


def parse_lustre_quota_output(
    text: str, query_command: str, cluster: str = ""
) -> Optional[dict[str, Any]]:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("/lustre"):
            continue
        parts = stripped.split()
        if len(parts) < 4:
            continue
        return new_quota_payload(
            filesystem=parts[0],
            used_human=parts[1],
            limit_human=parts[3],
            query_command=query_command,
            cluster=cluster,
            fmt="lustre",
        )
    return None


def parse_gpfs_quota_output(
    text: str, query_command: str, cluster: str = ""
) -> Optional[dict[str, Any]]:
    for line in text.splitlines():
        stripped = line.strip()
        if (
            not stripped
            or stripped.startswith("Filesystem")
            or stripped.startswith("Block Limits")
        ):
            continue
        parts = stripped.split()
        if len(parts) < 6:
            continue
        if parts[2] != "USR":
            continue
        return new_quota_payload(
            filesystem=parts[0],
            used_human=parts[3],
            limit_human=parts[4],
            query_command=query_command,
            cluster=cluster,
            fmt="gpfs",
        )
    return None


def convert_to_quota_json(
    text: str, query_command: str, cluster: str = ""
) -> dict[str, Any]:
    lustre = parse_lustre_quota_output(text, query_command, cluster)
    if lustre is not None:
        return lustre
    gpfs = parse_gpfs_quota_output(text, query_command, cluster)
    if gpfs is not None:
        return gpfs
    return {
        "status": "parse_failed",
        "cluster": cluster,
        "query_command": query_command,
        "raw_output": text.strip(),
    }


def from_remote(
    rc: int,
    stdout: str,
    query_command: str,
    cluster: str = "",
) -> dict[str, Any]:
    if rc != 0:
        return {
            "status": "failed",
            "cluster": cluster,
            "query_command": query_command,
            "error": f"remote quota command failed (exit {rc})",
        }
    return convert_to_quota_json(stdout, query_command, cluster)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cluster = ""
    query_command = ""
    remote_rc: int | None = None
    # Usage: hpc_quota_lib.py [--cluster NAME] [--query-command CMD] [--remote-rc N] [raw_file|-]
    while args and args[0].startswith("--"):
        flag = args.pop(0)
        if flag == "--cluster" and args:
            cluster = args.pop(0)
        elif flag == "--query-command" and args:
            query_command = args.pop(0)
        elif flag == "--remote-rc" and args:
            remote_rc = int(args.pop(0))
        else:
            print(f"unknown flag: {flag}", file=sys.stderr)
            return 2
    source = args[0] if args else "-"
    if source == "-":
        text = sys.stdin.read()
    else:
        with open(source, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    if remote_rc is not None:
        payload = from_remote(remote_rc, text, query_command, cluster)
    else:
        payload = convert_to_quota_json(text, query_command, cluster)
    json.dump(payload, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0 if payload.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
