#!/usr/bin/env python3
"""Unit tests for scripts/hpc_transfer_lib.py (plan and apply seams)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURES_DIR = Path(__file__).resolve().parent / "transfer" / "fixtures"

sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_orchestration_lib as orch  # noqa: E402
import hpc_transfer_lib  # noqa: E402
from validate_manifest import _load_toml  # noqa: E402


def _fixture(name: str):
    return _load_toml(FIXTURES_DIR / name)


class FakeTransferTransport:
    def __init__(self) -> None:
        self.ssh_calls: list[tuple[str, tuple[str, ...]]] = []
        self.put_calls: list[tuple[str, str, str, bool]] = []
        self.get_calls: list[tuple[str, str, str, bool]] = []

    def ssh(self, role: orch.Role, argv: tuple[str, ...] | list[str]) -> orch.PayloadResult:
        self.ssh_calls.append((role, tuple(argv)))
        return orch.PayloadResult(0, b"", b"")

    def put(
        self,
        role: orch.Role,
        local_path: str,
        remote_path: str,
        *,
        recursive: bool = False,
    ) -> orch.PayloadResult:
        self.put_calls.append((role, local_path, remote_path, recursive))
        return orch.PayloadResult(0, b"", b"")

    def get(
        self,
        role: orch.Role,
        remote_path: str,
        local_path: str,
        *,
        recursive: bool = False,
    ) -> orch.PayloadResult:
        self.get_calls.append((role, remote_path, local_path, recursive))
        return orch.PayloadResult(0, b"", b"")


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


class ApplyUploadOpTests(unittest.TestCase):
    def test_file_upload_mkdirs_then_puts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local_file = Path(tmp) / "input.py"
            local_file.write_text("x", encoding="utf-8")
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_upload_op(
                transport,
                "Data",
                str(local_file),
                "/lustre/home/user/jobdir/input.py",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(len(transport.ssh_calls), 1)
            self.assertIn("mkdir -p /lustre/home/user/jobdir", transport.ssh_calls[0][1][0])
            self.assertEqual(
                transport.put_calls,
                [("Data", str(local_file), "/lustre/home/user/jobdir/input.py", False)],
            )

    def test_directory_upload_requires_matching_leaf_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local_dir = Path(tmp) / "inputs"
            local_dir.mkdir()
            transport = FakeTransferTransport()
            with self.assertRaises(hpc_transfer_lib.TransferApplyError) as ctx:
                hpc_transfer_lib.apply_upload_op(
                    transport,
                    "Data",
                    str(local_dir),
                    "/lustre/home/user/jobdir/outputs",
                )
            self.assertIn("matching leaf names", str(ctx.exception))
            self.assertEqual(transport.ssh_calls, [])
            self.assertEqual(transport.put_calls, [])

    def test_directory_upload_mkdirs_rms_then_puts_recursive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local_dir = Path(tmp) / "inputs"
            local_dir.mkdir()
            (local_dir / "a.txt").write_text("a", encoding="utf-8")
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_upload_op(
                transport,
                "Data",
                str(local_dir),
                "/lustre/home/user/jobdir/inputs",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(len(transport.ssh_calls), 1)
            mkdir_cmd = transport.ssh_calls[0][1][0]
            self.assertIn("mkdir -p /lustre/home/user/jobdir", mkdir_cmd)
            self.assertIn("rm -rf /lustre/home/user/jobdir/inputs", mkdir_cmd)
            self.assertEqual(
                transport.put_calls,
                [
                    (
                        "Data",
                        str(local_dir),
                        "/lustre/home/user/jobdir/",
                        True,
                    )
                ],
            )


class ApplyDownloadOpTests(unittest.TestCase):
    def test_missing_local_with_extension_downloads_as_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local_path = str(Path(tmp) / "out.txt")
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                local_path,
                "/lustre/home/user/jobdir/out.txt",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [
                    (
                        "Data",
                        "/lustre/home/user/jobdir/out.txt",
                        local_path,
                        False,
                    )
                ],
            )
            self.assertTrue(Path(local_path).parent.is_dir())

    def test_missing_local_without_extension_downloads_as_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local_path = str(Path(tmp) / "results")
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                local_path,
                "/lustre/home/user/jobdir/results",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [
                    (
                        "Data",
                        "/lustre/home/user/jobdir/results",
                        local_path + "/",
                        True,
                    )
                ],
            )
            self.assertTrue(Path(local_path).is_dir())


class ApplyTransferOpsTests(unittest.TestCase):
    def test_apply_runs_ops_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a.py"
            second = Path(tmp) / "b.py"
            first.write_text("a", encoding="utf-8")
            second.write_text("b", encoding="utf-8")
            transport = FakeTransferTransport()
            ops = [
                {
                    "local": str(first),
                    "remote": "/remote/job/a.py",
                },
                {
                    "local": str(second),
                    "remote": "/remote/job/b.py",
                },
            ]
            rc = hpc_transfer_lib.apply_transfer_ops(
                ops,
                "upload",
                transport,
                "Data",
                log=lambda _msg: None,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(len(transport.ssh_calls), 2)
            self.assertEqual(len(transport.put_calls), 2)
            self.assertEqual(transport.put_calls[0][1], str(first))
            self.assertEqual(transport.put_calls[1][1], str(second))


if __name__ == "__main__":
    unittest.main()
