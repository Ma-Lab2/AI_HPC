#!/usr/bin/env python3
"""传输清单应用 — hpc_transfer.v1 清单的规划与执行权威。

行为
规划用 `load_manifest`、`plan_transfer`、`plan_upload_ops`、`plan_download_ops`、
`plan_from_manifest_path`；执行用 `apply_upload_op`、`apply_download_op`、
`apply_transfer_ops`、`apply_from_manifest_path`；角色用 `resolve_transfer_role`。
生产 transport 用 `OrchestrationTransport`（注入日常连接编排）。
类型：`TransferOp`、`TransferTransport`、`TransferPlanError`、`TransferApplyError`。

不变量
本模块是传输清单规划与 apply 的唯一权威；载荷经注入 transport，不旁路起 ssh。
单文件 `upload` / `download` 与 `transfer-apply` 共用同一 apply 规则。
清单校验委托 `validate_manifest`；网络 path-up 与会话 ensure 属日常连接编排。

何时必须下钻
能停：只规划或 apply 传输、或跳到上文公开名字看签名即可。
读本文件后半：`OrchestrationTransport`、`_` helpers、CLI（`main` / argparse）。
载荷与 path-up / ensure 见日常连接编排公开面；清单 schema 见 `schemas/hpc_transfer.v1.json`。
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Callable, List, Mapping, MutableMapping, Optional, Protocol, Sequence, TypedDict

import hpc_network_path_lib
import hpc_orchestration_lib as orch
from validate_manifest import _load_toml, validate_manifest

LogFn = Callable[[str], None]
Role = orch.Role
PayloadResult = orch.PayloadResult

_GLOB_CHARS = frozenset("*?[]")


class TransferOp(TypedDict):
    local: str
    remote: str


class TransferPlanError(ValueError):
    """Raised when manifest validation or planning fails."""


class TransferApplyError(RuntimeError):
    """Raised when apply preflight or orchestration setup fails."""


class TransferTransport(Protocol):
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


class OrchestrationTransport:
    """Production adapter: payloads via daily connection orchestration."""

    def __init__(self, orchestration: orch.DailyOrchestration) -> None:
        self._orchestration = orchestration

    def ssh(self, role: Role, argv: Sequence[str]) -> PayloadResult:
        return self._orchestration.ssh(role, argv)

    def put(
        self,
        role: Role,
        local_path: str,
        remote_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult:
        return self._orchestration.put(
            role, local_path, remote_path, recursive=recursive
        )

    def get(
        self,
        role: Role,
        remote_path: str,
        local_path: str,
        *,
        recursive: bool = False,
    ) -> PayloadResult:
        return self._orchestration.get(
            role, remote_path, local_path, recursive=recursive
        )


def _has_glob(path: str) -> bool:
    return any(ch in path for ch in _GLOB_CHARS)


def _posix_join(root: str, rel: str) -> str:
    root = root.rstrip("/")
    rel = rel.lstrip("/")
    if not root:
        return "/" + rel if rel else "/"
    if not rel:
        return root
    return str(PurePosixPath(root) / PurePosixPath(rel))


def _join_local(case_root: Path, local_rel: str) -> str:
    local_path = Path(local_rel)
    if local_path.is_absolute():
        return str(local_path)
    return str((case_root / local_rel).resolve())


def _resolve_item(
    item: Mapping[str, Any],
    *,
    case_root: Path,
    remote_root: str,
    context: str,
    reject_local_globs: bool,
    reject_remote_globs: bool,
) -> TransferOp:
    local_rel = item.get("local", "")
    remote_rel = item.get("remote", "")
    if not isinstance(local_rel, str) or not local_rel.strip():
        raise TransferPlanError("{0}: missing non-empty 'local'".format(context))
    if not isinstance(remote_rel, str) or not remote_rel.strip():
        raise TransferPlanError("{0}: missing non-empty 'remote'".format(context))
    if reject_local_globs and _has_glob(local_rel):
        raise TransferPlanError(
            "{0}: glob patterns are not supported in local paths "
            "(local={1!r}, remote={2!r})".format(context, local_rel, remote_rel)
        )
    if reject_remote_globs and _has_glob(remote_rel):
        raise TransferPlanError(
            "{0}: glob patterns are not supported in remote upload paths "
            "(local={1!r}, remote={2!r})".format(context, local_rel, remote_rel)
        )
    return {
        "local": _join_local(case_root, local_rel),
        "remote": _posix_join(remote_root, remote_rel),
    }


def _items_from_download_default(
    download_default: Any,
    stage: Optional[str],
) -> List[Mapping[str, Any]]:
    if isinstance(download_default, list):
        return list(download_default)
    if isinstance(download_default, Mapping):
        if not stage:
            stages = sorted(str(name) for name in download_default.keys())
            raise TransferPlanError(
                "download requires --stage when download_default is stage-keyed "
                "(available stages: {0})".format(", ".join(stages) or "(none)")
            )
        if stage not in download_default:
            stages = sorted(str(name) for name in download_default.keys())
            raise TransferPlanError(
                "unknown stage {0!r}; available stages: {1}".format(
                    stage, ", ".join(stages) or "(none)"
                )
            )
        items = download_default[stage]
        if not isinstance(items, list):
            raise TransferPlanError("download_default.{0} must be an array".format(stage))
        return list(items)
    raise TransferPlanError("download_default must be a stage map or a flat array")


def plan_upload_ops(
    manifest: Mapping[str, Any],
    case_root: Path,
    remote_root: str,
) -> List[TransferOp]:
    upload = manifest.get("upload")
    if not isinstance(upload, list):
        raise TransferPlanError("upload must be an array")
    ops: List[TransferOp] = []
    for index, item in enumerate(upload):
        ops.append(
            _resolve_item(
                item,
                case_root=case_root,
                remote_root=remote_root,
                context="upload[{0}]".format(index),
                reject_local_globs=False,
                reject_remote_globs=True,
            )
        )
    return ops


def plan_download_ops(
    manifest: Mapping[str, Any],
    case_root: Path,
    remote_root: str,
    stage: Optional[str],
) -> List[TransferOp]:
    items = _items_from_download_default(manifest.get("download_default"), stage)
    ops: List[TransferOp] = []
    for index, item in enumerate(items):
        ops.append(
            _resolve_item(
                item,
                case_root=case_root,
                remote_root=remote_root,
                context="download[{0}]".format(index),
                reject_local_globs=True,
                reject_remote_globs=False,
            )
        )
    return ops


def plan_transfer(
    manifest: Mapping[str, Any],
    case_root: Path,
    remote_root: str,
    phase: str,
    stage: Optional[str] = None,
) -> List[TransferOp]:
    if phase == "upload":
        return plan_upload_ops(manifest, case_root, remote_root)
    if phase == "download":
        return plan_download_ops(manifest, case_root, remote_root, stage)
    raise TransferPlanError("phase must be 'upload' or 'download' (got {0!r})".format(phase))


def load_manifest(path: Path) -> MutableMapping[str, Any]:
    manifest_path = path.resolve()
    if not manifest_path.is_file():
        raise TransferPlanError("manifest not found: {0}".format(manifest_path))
    try:
        data = _load_toml(manifest_path)
    except SystemExit as exc:
        raise TransferPlanError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — surface parse errors
        raise TransferPlanError("failed to parse TOML: {0}".format(exc)) from exc
    errors = validate_manifest(data)
    if errors:
        raise TransferPlanError("invalid manifest:\n  - " + "\n  - ".join(errors))
    return data


def plan_from_manifest_path(
    manifest_path: Path,
    case_root: Optional[Path],
    remote_root: str,
    phase: str,
    stage: Optional[str] = None,
) -> List[TransferOp]:
    manifest = load_manifest(manifest_path)
    resolved_case_root = (case_root or manifest_path.resolve().parent).resolve()
    if not remote_root.strip():
        raise TransferPlanError("remote_root must be a non-empty POSIX path")
    return plan_transfer(manifest, resolved_case_root, remote_root.strip(), phase, stage)


def _remote_parent(remote_path: str) -> str:
    parent = os.path.dirname(remote_path.rstrip("/"))
    return "/" if parent == "." else parent


def _local_target_is_file(local_path: str) -> bool:
    local = Path(local_path)
    if local.is_file():
        return True
    if local.is_dir():
        return False
    if local_path.endswith("/") or (os.sep != "/" and local_path.endswith(os.sep)):
        return False
    local_leaf = local.name
    if local_leaf in ("", ".", ".."):
        return False
    return "." in local_leaf


def _guess_download_as_file(local_path: str, remote_path: str) -> bool:
    local = Path(local_path)
    if local.is_file():
        return True
    if local.is_dir():
        return False
    if local_path.endswith("/") or (os.sep != "/" and local_path.endswith(os.sep)):
        return False
    if remote_path.endswith("/"):
        return False
    local_leaf = local.name
    if local_leaf in ("", ".", ".."):
        return False
    remote_leaf = os.path.basename(remote_path.rstrip("/"))
    return "." in local_leaf or "." in remote_leaf


def resolve_transfer_role(host_role: Optional[str], default: Role = "Data") -> Role:
    if not host_role:
        return default
    normalized = host_role.strip().lower()
    if normalized == "data":
        return "Data"
    if normalized == "login":
        return "Login"
    raise TransferApplyError("invalid --host-role: {0}".format(host_role))


def apply_upload_op(
    transport: TransferTransport,
    role: Role,
    local_path: str,
    remote_path: str,
) -> PayloadResult:
    local = Path(local_path)
    if not local.exists():
        raise TransferApplyError("local path not found: {0}".format(local_path))

    remote = remote_path.rstrip("/")
    remote_parent = _remote_parent(remote)

    if local.is_dir():
        local_leaf = local.name
        remote_leaf = os.path.basename(remote)
        if local_leaf != remote_leaf:
            raise TransferApplyError(
                "directory upload requires matching leaf names "
                "(local={0} remote={1})".format(local_leaf, remote_leaf)
            )
        mkdir_cmd = "mkdir -p {0} && rm -rf {1}".format(
            shlex.quote(remote_parent),
            shlex.quote(remote),
        )
        result = transport.ssh(role, (mkdir_cmd,))
        if result.returncode != 0:
            return result
        return transport.put(role, str(local), "{0}/".format(remote_parent), recursive=True)

    result = transport.ssh(
        role,
        ("mkdir -p {0}".format(shlex.quote(remote_parent)),),
    )
    if result.returncode != 0:
        return result
    return transport.put(role, str(local), remote, recursive=False)


def _remote_glob_expand_cmd(remote_pattern: str) -> str:
    script = (
        'import glob, os, sys; '
        'print("\\n".join('
        '(p.rstrip("/") + "/" if os.path.isdir(p) else p) '
        'for p in sorted(glob.glob(sys.argv[1]))))'
    )
    return "python3 -c {0} {1}".format(
        shlex.quote(script),
        shlex.quote(remote_pattern),
    )


def _apply_concrete_download_op(
    transport: TransferTransport,
    role: Role,
    local_path: str,
    remote_path: str,
) -> PayloadResult:
    remote = remote_path.rstrip("/")
    if _guess_download_as_file(local_path, remote_path):
        Path(local_path).parent.mkdir(parents=True, exist_ok=True)
        return transport.get(role, remote, local_path, recursive=False)

    local_clean = local_path.rstrip("/") or "/"
    Path(local_clean).mkdir(parents=True, exist_ok=True)
    return transport.get(role, remote, "{0}/".format(local_clean), recursive=True)


def _apply_glob_download_op(
    transport: TransferTransport,
    role: Role,
    local_path: str,
    remote_pattern: str,
) -> PayloadResult:
    expand = transport.ssh(role, (_remote_glob_expand_cmd(remote_pattern),))
    if expand.returncode != 0:
        return expand
    raw = expand.stdout.decode("utf-8", errors="replace")
    matches = list(dict.fromkeys(line.strip() for line in raw.splitlines() if line.strip()))
    if not matches:
        raise TransferApplyError(
            "remote glob matched no paths: {0}".format(remote_pattern)
        )

    local_is_file = _local_target_is_file(local_path)
    if len(matches) == 1 and local_is_file and not matches[0].endswith("/"):
        return _apply_concrete_download_op(transport, role, local_path, matches[0])

    dest_dir = Path(local_path).parent if local_is_file else Path(local_path.rstrip("/") or "/")
    dest_dir.mkdir(parents=True, exist_ok=True)
    last_result = PayloadResult(0, b"", b"")
    for remote_match in matches:
        if remote_match.endswith("/"):
            last_result = _apply_concrete_download_op(
                transport, role, str(dest_dir), remote_match
            )
        else:
            leaf = os.path.basename(remote_match.rstrip("/"))
            if not leaf:
                continue
            last_result = _apply_concrete_download_op(
                transport, role, str(dest_dir / leaf), remote_match
            )
        if last_result.returncode != 0:
            return last_result
    return last_result


def apply_download_op(
    transport: TransferTransport,
    role: Role,
    local_path: str,
    remote_path: str,
) -> PayloadResult:
    remote_clean = remote_path.rstrip("/")
    if _has_glob(remote_clean):
        return _apply_glob_download_op(transport, role, local_path, remote_clean)
    return _apply_concrete_download_op(transport, role, local_path, remote_path)


def apply_transfer_ops(
    ops: Sequence[TransferOp],
    phase: str,
    transport: TransferTransport,
    role: Role,
    *,
    log: LogFn | None = None,
) -> int:
    emit = log or _stderr_log
    op_count = len(ops)
    emit(
        "transfer-apply: phase={0} ops={1}".format(phase, op_count)
    )
    for index, op in enumerate(ops, start=1):
        local_path = op["local"]
        remote_path = op["remote"]
        emit(
            "transfer-apply [{0}/{1}] {2}: {3} -> {4}".format(
                index, op_count, phase, local_path, remote_path
            )
        )
        try:
            if phase == "upload":
                result = apply_upload_op(transport, role, local_path, remote_path)
            elif phase == "download":
                result = apply_download_op(transport, role, local_path, remote_path)
            else:
                raise TransferApplyError(
                    "phase must be 'upload' or 'download' (got {0!r})".format(phase)
                )
        except TransferApplyError:
            raise
        except (orch.PathUnreachable, orch.SessionEnsureFailed):
            raise
        if result.returncode != 0:
            if result.stderr:
                sys.stderr.buffer.write(result.stderr)
            return int(result.returncode)
    return 0


def apply_from_manifest_path(
    manifest_path: Path,
    case_root: Optional[Path],
    remote_root: str,
    phase: str,
    transport: TransferTransport,
    role: Role,
    stage: Optional[str] = None,
    *,
    log: LogFn | None = None,
) -> int:
    ops = plan_from_manifest_path(
        manifest_path, case_root, remote_root, phase, stage
    )
    return apply_transfer_ops(ops, phase, transport, role, log=log)


def _stderr_log(msg: str) -> None:
    print(msg, file=sys.stderr)


def _print_path_unreachable(exc: orch.PathUnreachable) -> None:
    print(exc.reason.value, file=sys.stderr)
    print(hpc_network_path_lib.failure_message(exc.reason), file=sys.stderr)


def _add_plan_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--case-root", type=Path, default=None)
    parser.add_argument("--remote-root", required=True)
    parser.add_argument(
        "--phase",
        choices=("upload", "download"),
        default="upload",
        help="Transfer phase (default: upload).",
    )
    parser.add_argument(
        "--stage",
        default=None,
        help="Required for download when download_default is stage-keyed.",
    )


def _add_orchestration_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--cluster", required=True)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--wait", action="store_true", default=False)
    parser.add_argument("--powershell-exe", default=None)
    parser.add_argument(
        "--host-role",
        default=None,
        help="Data or Login (default: Data for transfer-apply).",
    )


def _add_single_transfer_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--local", required=True, help="Local path.")
    parser.add_argument("--remote", required=True, help="Remote POSIX path.")


def _run_single_transfer_op(
    args: argparse.Namespace,
    apply_fn: Callable[[TransferTransport, Role, str, str], PayloadResult],
) -> int:
    try:
        role = resolve_transfer_role(args.host_role)
        orchestration = orch.load_daily_orchestration(
            args.config,
            wait=bool(args.wait),
            cluster=args.cluster,
            repo_root=args.repo_root,
            powershell_exe=args.powershell_exe,
        )
        transport = OrchestrationTransport(orchestration)
        result = apply_fn(transport, role, args.local, args.remote)
        if result.returncode != 0:
            if result.stderr:
                sys.stderr.buffer.write(result.stderr)
            return int(result.returncode)
        return 0
    except TransferApplyError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1
    except orch.PathUnreachable as exc:
        _print_path_unreachable(exc)
        print("ERROR: HPC network path unreachable", file=sys.stderr)
        return 1
    except orch.SessionEnsureFailed as exc:
        print(
            "ERROR: ensure-role {0} failed".format(exc.scope),
            file=sys.stderr,
        )
        return 1


def _cmd_upload(args: argparse.Namespace) -> int:
    return _run_single_transfer_op(args, apply_upload_op)


def _cmd_download(args: argparse.Namespace) -> int:
    return _run_single_transfer_op(args, apply_download_op)


def _cmd_plan(args: argparse.Namespace) -> int:
    try:
        ops = plan_from_manifest_path(
            args.manifest,
            args.case_root,
            args.remote_root,
            args.phase,
            args.stage,
        )
    except TransferPlanError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1

    json.dump(ops, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    try:
        role = resolve_transfer_role(args.host_role)
        orchestration = orch.load_daily_orchestration(
            args.config,
            wait=bool(args.wait),
            cluster=args.cluster,
            repo_root=args.repo_root,
            powershell_exe=args.powershell_exe,
        )
        transport = OrchestrationTransport(orchestration)
        return apply_from_manifest_path(
            args.manifest,
            args.case_root,
            args.remote_root,
            args.phase,
            transport,
            role,
            args.stage,
        )
    except TransferPlanError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1
    except TransferApplyError as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 1
    except orch.PathUnreachable as exc:
        _print_path_unreachable(exc)
        print("ERROR: HPC network path unreachable", file=sys.stderr)
        return 1
    except orch.SessionEnsureFailed as exc:
        print(
            "ERROR: ensure-role {0} failed".format(exc.scope),
            file=sys.stderr,
        )
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Plan and apply hpc_transfer.v1 transfer operations."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    plan_parser = sub.add_parser("plan", help="Validate manifest and emit planned ops as JSON.")
    _add_plan_args(plan_parser)
    plan_parser.set_defaults(func=_cmd_plan)

    apply_parser = sub.add_parser(
        "apply", help="Validate manifest, plan ops, and apply via orchestration."
    )
    _add_plan_args(apply_parser)
    _add_orchestration_args(apply_parser)
    apply_parser.set_defaults(func=_cmd_apply)

    upload_parser = sub.add_parser(
        "upload", help="Upload a single local path via orchestration."
    )
    _add_single_transfer_args(upload_parser)
    _add_orchestration_args(upload_parser)
    upload_parser.set_defaults(func=_cmd_upload)

    download_parser = sub.add_parser(
        "download", help="Download a single remote path via orchestration."
    )
    _add_single_transfer_args(download_parser)
    _add_orchestration_args(download_parser)
    download_parser.set_defaults(func=_cmd_download)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
