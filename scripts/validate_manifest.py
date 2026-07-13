#!/usr/bin/env python3
"""Minimal hpc_transfer.v1 manifest validator (AI_HPC-owned schema)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, MutableMapping, Sequence, Union


def _load_toml(path: Path) -> MutableMapping[str, Any]:
    data = path.read_bytes()
    try:
        import tomllib  # Python 3.11+

        return tomllib.loads(data.decode("utf-8"))
    except ModuleNotFoundError:
        pass
    try:
        import tomli  # type: ignore

        return tomli.loads(data.decode("utf-8"))
    except ModuleNotFoundError as exc:
        raise SystemExit(
            "Need Python 3.11+ (tomllib) or the 'tomli' package to read TOML.\n"
            "Tried this interpreter: {0}".format(sys.executable)
        ) from exc


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_transfer_item(item: Any, path: str, errors: List[str]) -> None:
    if not isinstance(item, Mapping):
        errors.append("{0}: each entry must be a table/object with local and remote".format(path))
        return
    if "local" not in item or not _is_nonempty_str(item.get("local")):
        errors.append("{0}: missing non-empty 'local'".format(path))
    if "remote" not in item or not _is_nonempty_str(item.get("remote")):
        errors.append("{0}: missing non-empty 'remote'".format(path))
    unknown = set(item.keys()) - {"local", "remote"}
    if unknown:
        errors.append("{0}: unknown keys {1}".format(path, sorted(unknown)))


def _check_item_list(value: Any, path: str, errors: List[str]) -> None:
    if not isinstance(value, list):
        errors.append("{0}: must be an array of transfer items".format(path))
        return
    for i, item in enumerate(value):
        _check_transfer_item(item, "{0}[{1}]".format(path, i), errors)


def _check_stage_or_flat(
    value: Any,
    path: str,
    errors: List[str],
    *,
    allow_empty_object: bool,
) -> None:
    if isinstance(value, list):
        _check_item_list(value, path, errors)
        return
    if isinstance(value, Mapping):
        if not value and not allow_empty_object:
            errors.append("{0}: stage map must contain at least one stage".format(path))
            return
        for stage, items in value.items():
            if not _is_nonempty_str(stage):
                errors.append("{0}: stage name must be a non-empty string".format(path))
                continue
            _check_item_list(items, "{0}.{1}".format(path, stage), errors)
        return
    errors.append("{0}: must be a stage map or a flat array".format(path))


def validate_manifest(data: Mapping[str, Any]) -> List[str]:
    errors: List[str] = []
    allowed = {"schema_version", "upload", "download_default", "download_optional"}
    unknown = set(data.keys()) - allowed
    if unknown:
        errors.append("unknown top-level keys: {0}".format(sorted(unknown)))

    if "schema_version" not in data:
        errors.append("missing required field: schema_version")
    else:
        version = data["schema_version"]
        if version != 1:
            errors.append("schema_version must be 1 (got {0!r})".format(version))

    if "upload" not in data:
        errors.append("missing required field: upload")
    else:
        _check_item_list(data["upload"], "upload", errors)

    if "download_default" not in data:
        errors.append("missing required field: download_default")
    else:
        _check_stage_or_flat(
            data["download_default"],
            "download_default",
            errors,
            allow_empty_object=False,
        )

    if "download_optional" in data and data["download_optional"] is not None:
        _check_stage_or_flat(
            data["download_optional"],
            "download_optional",
            errors,
            allow_empty_object=True,
        )

    return errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate an hpc_transfer.toml against hpc_transfer.v1 (structural checks)."
    )
    parser.add_argument(
        "manifest",
        type=Path,
        help="Path to hpc_transfer.toml",
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=None,
        help="Optional path to hpc_transfer.v1.json (loaded for existence check only)",
    )
    args = parser.parse_args(argv)

    manifest_path = args.manifest.resolve()
    if not manifest_path.is_file():
        print("ERROR: manifest not found: {0}".format(manifest_path), file=sys.stderr)
        return 2

    schema_path = args.schema
    if schema_path is None:
        schema_path = Path(__file__).resolve().parents[1] / "schemas" / "hpc_transfer.v1.json"
    else:
        schema_path = schema_path.resolve()
    if not schema_path.is_file():
        print("ERROR: schema file not found: {0}".format(schema_path), file=sys.stderr)
        return 2
    # Ensure schema is readable JSON (authority file present).
    json.loads(schema_path.read_text(encoding="utf-8"))

    try:
        data = _load_toml(manifest_path)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — surface parse errors to the user
        print("ERROR: failed to parse TOML: {0}".format(exc), file=sys.stderr)
        return 2

    errors = validate_manifest(data)
    if errors:
        print("INVALID: {0}".format(manifest_path), file=sys.stderr)
        for err in errors:
            print("  - {0}".format(err), file=sys.stderr)
        return 1

    stages: Union[str, List[str]]
    dd = data["download_default"]
    if isinstance(dd, Mapping):
        stages = sorted(str(k) for k in dd.keys())
    else:
        stages = "(flat)"
    print("OK: {0}".format(manifest_path))
    print("  schema_version=1")
    print("  upload_items={0}".format(len(data.get("upload", []))))
    print("  download_default_stages={0}".format(stages))
    return 0


if __name__ == "__main__":
    sys.exit(main())
