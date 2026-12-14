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
    def __init__(self, ssh_responses: list[orch.PayloadResult] | None = None) -> None:
        self.ssh_calls: list[tuple[str, tuple[str, ...]]] = []
        self.put_calls: list[tuple[str, str, str, bool]] = []
        self.get_calls: list[tuple[str, str, str, bool]] = []
        self._ssh_responses = list(ssh_responses or [])

    def ssh(self, role: orch.Role, argv: tuple[str, ...] | list[str]) -> orch.PayloadResult:
        self.ssh_calls.append((role, tuple(argv)))
        if self._ssh_responses:
            return self._ssh_responses.pop(0)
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


    def test_upload_paths_reject_remote_glob(self) -> None:
        manifest = {
            "schema_version": 1,
            "upload": [{"local": "input.py", "remote": "inputs/*.py"}],
            "download_default": [],
        }
        with self.assertRaises(hpc_transfer_lib.TransferPlanError) as ctx:
            hpc_transfer_lib.plan_upload_ops(
                manifest,
                Path("/case/root"),
                "/lustre/home/user/jobdir",
            )
        self.assertIn("remote upload paths", str(ctx.exception))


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

    def test_glob_remote_is_planned(self) -> None:
        manifest = _fixture("glob_download.toml")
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
                    "local": "/case/root/smilei-test.out",
                    "remote": "/lustre/home/user/jobdir/smilei-test-*.out",
                }
            ],
        )

    def test_glob_local_is_rejected(self) -> None:
        manifest = {
            "schema_version": 1,
            "upload": [],
            "download_default": {
                "test": [{"local": "out-*.txt", "remote": "smilei-test-*.out"}]
            },
        }
        with self.assertRaises(hpc_transfer_lib.TransferPlanError) as ctx:
            hpc_transfer_lib.plan_download_ops(
                manifest,
                Path("/case/root"),
                "/lustre/home/user/jobdir",
                stage="test",
            )
        self.assertIn("local paths", str(ctx.exception))
        self.assertIn("out-*.txt", str(ctx.exception))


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

    def test_dotted_parent_dir_does_not_force_file_download(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "1PW_3.5um"
            case_dir.mkdir()
            local_path = str(case_dir / "results")
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                local_path,
                "/lustre/home/user/1PW_3.5um/results",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [
                    (
                        "Data",
                        "/lustre/home/user/1PW_3.5um/results",
                        local_path + "/",
                        True,
                    )
                ],
            )
            self.assertTrue(Path(local_path).is_dir())

    def test_dotted_parent_dir_with_file_leaf_downloads_as_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "1PW_3.5um"
            case_dir.mkdir()
            local_path = str(case_dir / "case_summary.json")
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                local_path,
                "/lustre/home/user/1PW_3.5um/case_summary.json",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [
                    (
                        "Data",
                        "/lustre/home/user/1PW_3.5um/case_summary.json",
                        local_path,
                        False,
                    )
                ],
            )
            self.assertFalse(Path(local_path).is_dir())

    def test_trailing_slash_on_local_or_remote_forces_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "1PW_3.5um"
            case_dir.mkdir()
            local_with_slash = str(case_dir / "v1.0") + "/"
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                local_with_slash,
                "/lustre/home/user/1PW_3.5um/v1.0",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [
                    (
                        "Data",
                        "/lustre/home/user/1PW_3.5um/v1.0",
                        local_with_slash,
                        True,
                    )
                ],
            )
            self.assertTrue((case_dir / "v1.0").is_dir())

            transport2 = FakeTransferTransport()
            local_no_slash = str(case_dir / "v2.0")
            result2 = hpc_transfer_lib.apply_download_op(
                transport2,
                "Data",
                local_no_slash,
                "/lustre/home/user/1PW_3.5um/v2.0/",
            )
            self.assertEqual(result2.returncode, 0)
            self.assertEqual(
                transport2.get_calls,
                [
                    (
                        "Data",
                        "/lustre/home/user/1PW_3.5um/v2.0",
                        local_no_slash + "/",
                        True,
                    )
                ],
            )

    def test_existing_dir_with_dot_in_name_downloads_as_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            existing_dir = Path(tmp) / "1PW_3.5um"
            existing_dir.mkdir()
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                str(existing_dir),
                "/lustre/home/user/1PW_3.5um",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [("Data", "/lustre/home/user/1PW_3.5um", str(existing_dir) + "/", True)],
            )

    def test_existing_file_without_extension_downloads_as_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            existing_file = Path(tmp) / "README"
            existing_file.write_text("hi", encoding="utf-8")
            transport = FakeTransferTransport()
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                str(existing_file),
                "/lustre/home/user/README",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [("Data", "/lustre/home/user/README", str(existing_file), False)],
            )

    def test_remote_glob_single_match_into_explicit_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            local_path = str(Path(tmp) / "1PW_3.5um" / "smilei-test.out")
            transport = FakeTransferTransport(
                ssh_responses=[
                    orch.PayloadResult(0, b"/remote/job/smilei-test-12345.out\n", b"")
                ]
            )
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                local_path,
                "/remote/job/smilei-test-*.out",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(len(transport.ssh_calls), 1)
            self.assertEqual(
                transport.get_calls,
                [("Data", "/remote/job/smilei-test-12345.out", local_path, False)],
            )

    def test_remote_glob_multiple_matches_into_parent_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp) / "1PW_3.5um"
            local_path = str(case_dir / "smilei-test.out")
            transport = FakeTransferTransport(
                ssh_responses=[
                    orch.PayloadResult(
                        0,
                        b"/remote/job/smilei-test-1.out\n/remote/job/smilei-test-2.out\n",
                        b"",
                    )
                ]
            )
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                local_path,
                "/remote/job/smilei-test-*.out",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [
                    ("Data", "/remote/job/smilei-test-1.out", str(case_dir / "smilei-test-1.out"), False),
                    ("Data", "/remote/job/smilei-test-2.out", str(case_dir / "smilei-test-2.out"), False),
                ],
            )

    def test_remote_glob_into_directory_under_dotted_parent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest_dir = Path(tmp) / "1PW_3.5um" / "pics"
            transport = FakeTransferTransport(
                ssh_responses=[
                    orch.PayloadResult(
                        0,
                        b"/remote/job/pics_0.5um/\n/remote/job/summary.json\n",
                        b"",
                    )
                ]
            )
            result = hpc_transfer_lib.apply_download_op(
                transport,
                "Data",
                str(dest_dir),
                "/remote/job/*",
            )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                transport.get_calls,
                [
                    ("Data", "/remote/job/pics_0.5um", str(dest_dir) + "/", True),
                    ("Data", "/remote/job/summary.json", str(dest_dir / "summary.json"), False),
                ],
            )

    def test_remote_glob_zero_matches_raises_apply_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            transport = FakeTransferTransport(
                ssh_responses=[orch.PayloadResult(0, b"", b"")]
            )
            with self.assertRaises(hpc_transfer_lib.TransferApplyError) as ctx:
                hpc_transfer_lib.apply_download_op(
                    transport,
                    "Data",
                    str(Path(tmp) / "smilei-test.out"),
                    "/remote/job/smilei-test-*.out",
                )
            self.assertIn("matched no paths", str(ctx.exception))

    def test_remote_glob_expand_command_runs_in_sh(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "smilei-test-10.out").write_text("ok", encoding="utf-8")
            (root / "pics_0.5um").mkdir()
            cmd = hpc_transfer_lib._remote_glob_expand_cmd(str(root / "*"))
            proc = subprocess.run(
                ["sh", "-c", cmd],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            lines = [ln for ln in proc.stdout.splitlines() if ln]
            self.assertEqual(
                lines,
                [
                    str(root / "pics_0.5um") + "/",
                    str(root / "smilei-test-10.out"),
                ],
            )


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
