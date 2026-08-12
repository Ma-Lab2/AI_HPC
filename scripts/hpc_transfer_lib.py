#!/usr/bin/env python3
"""Plan transfer operations from hpc_transfer.v1 manifests."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any, List, Mapping, MutableMapping, Optional, Sequence, TypedDict

from validate_manifest import _load_toml, validate_manifest

_GLOB_CHARS = frozenset("*?[]")


class TransferOp(TypedDict):
    local: str
    remote: str


class TransferPlanError(ValueError):
    """Raised when manifest validation or planning fails."""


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
    reject_globs: bool,
) -> TransferOp:
    local_rel = item.get("local", "")
    remote_rel = item.get("remote", "")
    if not isinstance(local_rel, str) or not local_rel.strip():
        raise TransferPlanError("{0}: missing non-empty 'local'".format(context))
    if not isinstance(remote_rel, str) or not remote_rel.strip():
        raise TransferPlanError("{0}: missing non-empty 'remote'".format(context))
    if reject_globs and (_has_glob(local_rel) or _has_glob(remote_rel)):
        raise TransferPlanError(
            "{0}: glob patterns are not supported in transfer-apply v1 "
            "(local={1!r}, remote={2!r}); use explicit paths or low-level download".format(
                context, local_rel, remote_rel
            )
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
                reject_globs=False,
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
                reject_globs=True,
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan hpc_transfer.v1 transfer operations.")
    sub = parser.add_subparsers(dest="command", required=True)

    plan_parser = sub.add_parser("plan", help="Validate manifest and emit planned ops as JSON.")
    plan_parser.add_argument("--manifest", type=Path, required=True)
    plan_parser.add_argument("--case-root", type=Path, default=None)
    plan_parser.add_argument("--remote-root", required=True)
    plan_parser.add_argument(
        "--phase",
        choices=("upload", "download"),
        default="upload",
        help="Transfer phase (default: upload).",
    )
    plan_parser.add_argument(
        "--stage",
        default=None,
        help="Required for download when download_default is stage-keyed.",
    )

    args = parser.parse_args(argv)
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


if __name__ == "__main__":
    sys.exit(main())
