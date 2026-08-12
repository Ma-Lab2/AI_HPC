#!/usr/bin/env python3
"""Unit tests for scripts/hpc_transfer_lib.py (plan_upload_ops / plan_download_ops seams)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURES_DIR = Path(__file__).resolve().parent / "transfer" / "fixtures"

sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_transfer_lib  # noqa: E402
from validate_manifest import _load_toml  # noqa: E402


def _fixture(name: str):
    return _load_toml(FIXTURES_DIR / name)


class PlanUploadOpsTests(unittest.TestCase):
    def test_upload_paths_join_case_and_remote_roots(self) -> None:
        manifest = _fixture("flat_download.toml")
        case_root = Path("/case/root")
        ops = hpc_transfer_lib.plan_upload_ops(
            manifest,
            case_root,
            "/lustre/home/user/jobdir",
        )
        self.assertEqual(
            ops,
            [
                {
                    "local": "/case/root/input.py",
                    "remote": "/lustre/home/user/jobdir/input.py",
                }
            ],
        )


class PlanDownloadOpsTests(unittest.TestCase):
    def test_flat_download_default_needs_no_stage(self) -> None:
        manifest = _fixture("flat_download.toml")
        ops = hpc_transfer_lib.plan_download_ops(
            manifest,
            Path("/case/root"),
            "/lustre/home/user/jobdir",
            stage=None,
        )
        self.assertEqual(
            ops,
            [
                {
                    "local": "/case/root/out.txt",
                    "remote": "/lustre/home/user/jobdir/out.txt",
                }
            ],
        )

    def test_stage_keyed_download_resolves_stage(self) -> None:
        manifest = _fixture("staged_download.toml")
        ops = hpc_transfer_lib.plan_download_ops(
            manifest,
            Path("/case/root"),
            "/lustre/home/user/jobdir",
            stage="test",
        )
        self.assertEqual(
            ops,
            [
                {
                    "local": "/case/root/preflight.json",
                    "remote": "/lustre/home/user/jobdir/preflight.json",
                }
            ],
        )

    def test_stage_keyed_download_requires_stage(self) -> None:
        manifest = _fixture("staged_download.toml")
        with self.assertRaises(hpc_transfer_lib.TransferPlanError) as ctx:
            hpc_transfer_lib.plan_download_ops(
                manifest,
                Path("/case/root"),
                "/lustre/home/user/jobdir",
                stage=None,
            )
        self.assertIn("requires --stage", str(ctx.exception))

    def test_unknown_stage_is_actionable(self) -> None:
        manifest = _fixture("staged_download.toml")
        with self.assertRaises(hpc_transfer_lib.TransferPlanError) as ctx:
            hpc_transfer_lib.plan_download_ops(
                manifest,
                Path("/case/root"),
                "/lustre/home/user/jobdir",
                stage="plot",
            )
        self.assertIn("unknown stage 'plot'", str(ctx.exception))
        self.assertIn("run", str(ctx.exception))
        self.assertIn("test", str(ctx.exception))

    def test_glob_remote_is_rejected(self) -> None:
        manifest = _fixture("glob_download.toml")
        with self.assertRaises(hpc_transfer_lib.TransferPlanError) as ctx:
            hpc_transfer_lib.plan_download_ops(
                manifest,
                Path("/case/root"),
                "/lustre/home/user/jobdir",
                stage="test",
            )
        self.assertIn("glob patterns are not supported", str(ctx.exception))
        self.assertIn("smilei-test-*.out", str(ctx.exception))


class PlanFromManifestPathTests(unittest.TestCase):
    def test_case_root_defaults_to_manifest_parent(self) -> None:
        manifest_path = FIXTURES_DIR / "flat_download.toml"
        ops = hpc_transfer_lib.plan_from_manifest_path(
            manifest_path,
            case_root=None,
            remote_root="/remote/job",
            phase="upload",
        )
        self.assertEqual(
            ops[0]["local"],
            str((FIXTURES_DIR / "input.py").resolve()),
        )


if __name__ == "__main__":
    unittest.main()
