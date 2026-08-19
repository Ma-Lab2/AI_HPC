#!/usr/bin/env python3
"""集群配置 — 每集群 hpc_ai_config.v1 的加载与校验权威。

行为
加载用 `load_config`；路径解析用 `resolve_config_path`、`default_config_path`、
`example_config_path`；校验用 `validate_config`；读键用 `config_get`；
WSL 入口标量导出用 `dump_shell_vars`。常量：`VALID_CLUSTERS`、`SCHEMA_PATH`。

不变量
本模块是集群连接配置的唯一加载权威；同一进程应只 `load_config` 一次再传 mapping。
仓库只提交 `*.example.json`；成员本地 `hpc_ai_config.<cluster>.json` 不入库。
`hpc.sh` 是 CLI adapter，不是公开面；Windows 修路读本机同份 JSON，不经 WSL Python 提权。

何时必须下钻
能停：只加载、校验或解析配置路径，或跳到上文公开名字看签名即可。
读本文件后半：`_` helpers、CLI（`main` / argparse）。
打开碎片：无。
权威 schema 见 `schemas/hpc_ai_config.v1.json`；字段说明见 `docs/config.md`。
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Mapping, MutableMapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "schemas" / "hpc_ai_config.v1.json"
CONFIGS_DIR = REPO_ROOT / "configs"
VALID_CLUSTERS = frozenset({"wm1", "wmsk1", "wm2"})
CONTROL_PERSIST_RE = re.compile(r"^[1-9][0-9]*[smhdw]$")


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_config(data: Mapping[str, Any]) -> list[str]:
    """Return human-readable validation errors (empty list means OK)."""
    errors: list[str] = []

    if not isinstance(data, Mapping):
        return ["config must be a JSON object"]

    allowed = {
        "cluster",
        "cluster_label",
        "quota_tool",
        "connection_mode",
        "control_persist",
        "user",
        "login_host",
        "data_host",
        "data_probe_token",
        "login_probe_token",
        "hpc_endpoints",
        "hpc_tcp_port",
        "hpc_tcp_timeout_sec",
        "hpc_banner_timeout_sec",
    }
    unknown = sorted(set(data.keys()) - allowed)
    if unknown:
        errors.append("unknown keys: {0}".format(", ".join(unknown)))

    for key in ("cluster", "user", "login_host", "data_host", "quota_tool"):
        if key not in data:
            errors.append("missing required key '{0}'".format(key))
        elif not _is_nonempty_str(data.get(key)):
            errors.append("'{0}' must be a non-empty string".format(key))

    cluster = data.get("cluster")
    if _is_nonempty_str(cluster) and cluster not in VALID_CLUSTERS:
        errors.append("cluster must be one of: {0}".format(", ".join(sorted(VALID_CLUSTERS))))

    for key in ("cluster_label", "connection_mode", "data_probe_token", "login_probe_token"):
        if key in data and data[key] is not None and not _is_nonempty_str(data.get(key)):
            errors.append("'{0}' must be a non-empty string when present".format(key))

    if "control_persist" in data:
        value = data.get("control_persist")
        if not _is_nonempty_str(value) or not CONTROL_PERSIST_RE.match(str(value)):
            errors.append("control_persist must match OpenSSH duration (e.g. 24h)")

    endpoints = data.get("hpc_endpoints")
    if endpoints is not None:
        if not isinstance(endpoints, Mapping):
            errors.append("hpc_endpoints must be an object")
        else:
            ep_allowed = {"login_ip", "data_ip"}
            ep_unknown = sorted(set(endpoints.keys()) - ep_allowed)
            if ep_unknown:
                errors.append("hpc_endpoints unknown keys: {0}".format(", ".join(ep_unknown)))
            for key in ep_allowed:
                if key in endpoints and endpoints[key] is not None and not isinstance(
                    endpoints[key], str
                ):
                    errors.append("hpc_endpoints.{0} must be a string".format(key))

    for key in ("hpc_tcp_port", "hpc_tcp_timeout_sec", "hpc_banner_timeout_sec"):
        if key in data:
            value = data.get(key)
            if not isinstance(value, int) or isinstance(value, bool):
                errors.append("'{0}' must be an integer".format(key))
            elif key == "hpc_tcp_port" and not (1 <= int(value) <= 65535):
                errors.append("hpc_tcp_port must be between 1 and 65535")

    return errors


def load_config(path: str | Path) -> dict[str, Any]:
    """Load JSON config from *path* and validate against hpc_ai_config.v1."""
    config_path = Path(path).resolve()
    if not config_path.is_file():
        raise FileNotFoundError("config not found: {0}".format(config_path))
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("invalid JSON in {0}: {1}".format(config_path, exc)) from exc
    errors = validate_config(data)
    if errors:
        detail = "; ".join(errors)
        raise ValueError("invalid config {0}: {1}".format(config_path, detail))
    return dict(data)


def default_config_path(repo_root: str | Path, cluster: str) -> Path:
    if cluster not in VALID_CLUSTERS:
        raise ValueError("invalid cluster: {0}".format(cluster))
    return Path(repo_root).resolve() / "configs" / "hpc_ai_config.{0}.json".format(cluster)


def example_config_path(repo_root: str | Path, cluster: str) -> Path:
    if cluster not in VALID_CLUSTERS:
        raise ValueError("invalid cluster: {0}".format(cluster))
    return Path(repo_root).resolve() / "configs" / "hpc_ai_config.{0}.example.json".format(cluster)


def resolve_config_path(
    repo_root: str | Path,
    cluster: str,
    explicit_path: str | Path | None = None,
) -> Path:
    """Resolve the on-disk config path (local override, not the example)."""
    if explicit_path:
        path = Path(explicit_path).resolve()
        if not path.is_file():
            raise FileNotFoundError("config not found: {0}".format(path))
        return path

    path = default_config_path(repo_root, cluster)
    if path.is_file():
        return path

    example = example_config_path(repo_root, cluster)
    raise FileNotFoundError(
        "config not found: {0} (copy and edit {1})".format(path, example)
    )


def config_get(cfg: Mapping[str, Any], key: str, default: str = "") -> str:
    value = cfg.get(key, default)
    if value is None:
        return default
    return str(value)


def dump_shell_vars(cfg: Mapping[str, Any], *, cluster_fallback: str = "") -> str:
    """Return shell-safe VAR=value lines for hpc.sh scalars."""
    endpoints = cfg.get("hpc_endpoints") or {}
    if not isinstance(endpoints, Mapping):
        endpoints = {}
    cluster_label = config_get(cfg, "cluster_label", cluster_fallback)
    if not cluster_label:
        cluster_label = cluster_fallback
    assignments = {
        "USER_NAME": config_get(cfg, "user"),
        "LOGIN_HOST": config_get(cfg, "login_host"),
        "DATA_HOST": config_get(cfg, "data_host"),
        "QUOTA_TOOL": config_get(cfg, "quota_tool"),
        "CLUSTER_LABEL": cluster_label,
        "LOGIN_IP": str(endpoints.get("login_ip") or ""),
        "DATA_IP": str(endpoints.get("data_ip") or ""),
    }
    return "\n".join(
        "{0}={1}".format(name, shlex.quote(value))
        for name, value in assignments.items()
    )


def _cmd_resolve(args: argparse.Namespace) -> int:
    try:
        path = resolve_config_path(args.repo_root, args.cluster, args.path)
    except (FileNotFoundError, ValueError) as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 2
    print(path)
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    config_path = Path(args.config).resolve()
    if not config_path.is_file():
        print("ERROR: config not found: {0}".format(config_path), file=sys.stderr)
        return 2
    schema_path = args.schema.resolve()
    if not schema_path.is_file():
        print("ERROR: schema file not found: {0}".format(schema_path), file=sys.stderr)
        return 2
    json.loads(schema_path.read_text(encoding="utf-8"))

    try:
        data = load_config(config_path)
    except ValueError as exc:
        print("INVALID: {0}".format(config_path), file=sys.stderr)
        print("  - {0}".format(exc), file=sys.stderr)
        return 1

    print("OK: {0}".format(config_path))
    print("  cluster={0}".format(data.get("cluster")))
    print("  login_host={0}".format(data.get("login_host")))
    print("  data_host={0}".format(data.get("data_host")))
    return 0


def _cmd_get(args: argparse.Namespace) -> int:
    try:
        cfg = load_config(args.config)
    except (FileNotFoundError, ValueError) as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 2
    print(config_get(cfg, args.key, args.default))
    return 0


def _cmd_dump_shell(args: argparse.Namespace) -> int:
    try:
        cfg = load_config(args.config)
    except (FileNotFoundError, ValueError) as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 2
    fallback = args.cluster or config_get(cfg, "cluster")
    print(dump_shell_vars(cfg, cluster_fallback=fallback))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI_HPC cluster config loader (hpc_ai_config.v1).")
    sub = parser.add_subparsers(dest="command", required=True)

    resolve_p = sub.add_parser("resolve", help="Print resolved local config path")
    resolve_p.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    resolve_p.add_argument("--cluster", required=True)
    resolve_p.add_argument("--path", type=Path, default=None)
    resolve_p.set_defaults(func=_cmd_resolve)

    validate_p = sub.add_parser("validate", help="Validate a config file")
    validate_p.add_argument("config", type=Path)
    validate_p.add_argument("--schema", type=Path, default=SCHEMA_PATH)
    validate_p.set_defaults(func=_cmd_validate)

    get_p = sub.add_parser("get", help="Print one config key (validated load)")
    get_p.add_argument("config", type=Path)
    get_p.add_argument("key")
    get_p.add_argument("default", nargs="?", default="")
    get_p.set_defaults(func=_cmd_get)

    dump_p = sub.add_parser("dump-shell", help="Print shell-safe scalar assignments")
    dump_p.add_argument("--config", type=Path, required=True)
    dump_p.add_argument("--cluster", default="")
    dump_p.set_defaults(func=_cmd_dump_shell)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
