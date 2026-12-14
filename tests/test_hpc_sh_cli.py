#!/usr/bin/env python3
"""Unit and smoke tests for the WSL CLI seam scripts/hpc.sh."""

from __future__ import annotations

import json
import shutil
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
HPC_SH = SCRIPTS_DIR / "hpc.sh"
EXAMPLE_MANIFEST = REPO_ROOT / "schemas" / "hpc_transfer.v1.example.toml"
SCHEMA_JSON = REPO_ROOT / "schemas" / "hpc_transfer.v1.json"
EXAMPLE_CONFIG = REPO_ROOT / "configs" / "hpc_ai_config.wm2.example.json"


class HpcShStructureTests(unittest.TestCase):
    def test_bash_syntax_ok(self) -> None:
        proc = subprocess.run(
            ["bash", "-n", str(HPC_SH)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_dead_orchestration_put_get_removed(self) -> None:
        text = HPC_SH.read_text(encoding="utf-8")
        self.assertNotIn("orchestration_put", text)
        self.assertNotIn("orchestration_get", text)

    def test_quota_json_does_not_swallow_stderr(self) -> None:
        text = HPC_SH.read_text(encoding="utf-8")
        self.assertNotIn('orchestration_ssh Login "$QUOTA_TOOL" 2>/dev/null', text)


class ManifestValidateCliTests(unittest.TestCase):
    def test_help_via_subcommand_and_action_flag(self) -> None:
        for argv in (
            [str(HPC_SH), "manifest-validate", "--help"],
            [str(HPC_SH), "--action", "manifest-validate", "--help"],
        ):
            with self.subTest(argv=argv):
                proc = subprocess.run(
                    argv,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                self.assertIn("--manifest", proc.stdout)
                self.assertIn("--schema", proc.stdout)

    def test_valid_manifest_succeeds_without_cluster(self) -> None:
        cases = (
            [str(HPC_SH), "--action", "manifest-validate", "--manifest", str(EXAMPLE_MANIFEST)],
            [str(HPC_SH), "manifest-validate", "--manifest", str(EXAMPLE_MANIFEST)],
            [str(HPC_SH), "manifest-validate", str(EXAMPLE_MANIFEST)],
            [
                str(HPC_SH),
                "--action",
                "manifest-validate",
                "--manifest",
                str(EXAMPLE_MANIFEST),
                "--schema",
                str(SCHEMA_JSON),
            ],
            [
                str(HPC_SH),
                "--cluster",
                "wm2",
                "--action",
                "manifest-validate",
                "--manifest",
                str(EXAMPLE_MANIFEST),
            ],
        )
        for argv in cases:
            with self.subTest(argv=argv):
                proc = subprocess.run(
                    argv,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                self.assertIn("OK:", proc.stdout)
                self.assertIn("schema_version=1", proc.stdout)

    def test_invalid_manifest_exits_1_with_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "hpc_transfer.toml"
            bad.write_text("schema_version = 2\n", encoding="utf-8")
            proc = subprocess.run(
                [str(HPC_SH), "--action", "manifest-validate", "--manifest", str(bad)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("INVALID:", proc.stderr)
            self.assertEqual(proc.stdout.strip(), "")

    def test_missing_manifest_exits_2_with_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.toml"
            proc = subprocess.run(
                [str(HPC_SH), "manifest-validate", str(missing)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("manifest not found", proc.stderr)

    def test_missing_manifest_flag_exits_1(self) -> None:
        proc = subprocess.run(
            [str(HPC_SH), "--action", "manifest-validate"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("manifest-validate requires --manifest", proc.stderr)


class QuotaJsonStderrTests(unittest.TestCase):
    def _stage_repo_with_stub_orchestration(self, tmp: Path, stub_body: str) -> tuple[Path, Path]:
        scripts = tmp / "scripts"
        configs = tmp / "configs"
        scripts.mkdir(parents=True)
        configs.mkdir(parents=True)
        for name in ("hpc.sh", "hpc_config_lib.py", "hpc_quota_lib.py"):
            shutil.copy2(SCRIPTS_DIR / name, scripts / name)
        hpc_sh = scripts / "hpc.sh"
        hpc_sh.chmod(hpc_sh.stat().st_mode | stat.S_IXUSR)
        stub = scripts / "hpc_orchestration_lib.py"
        stub.write_text(textwrap.dedent(stub_body), encoding="utf-8")
        cfg = configs / "hpc_ai_config.wm2.json"
        shutil.copy2(EXAMPLE_CONFIG, cfg)
        return hpc_sh, cfg

    def test_quota_json_preserves_stderr_and_emits_pure_json_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpc_sh, cfg = self._stage_repo_with_stub_orchestration(
                Path(tmp),
                """
                import sys
                print("no_campus_path", file=sys.stderr)
                print("ERROR: HPC network path unreachable", file=sys.stderr)
                raise SystemExit(1)
                """,
            )
            proc = subprocess.run(
                [str(hpc_sh), "--cluster", "wm2", "--config", str(cfg), "--action", "quota-json"],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "failed")
            self.assertEqual(payload["cluster"], "wm2")
            self.assertIn("no_campus_path", proc.stderr)
            self.assertIn("HPC network path unreachable", proc.stderr)

    def test_quota_json_preserves_stderr_and_emits_pure_json_on_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpc_sh, cfg = self._stage_repo_with_stub_orchestration(
                Path(tmp),
                """
                import sys
                print("Network probe failed; requesting Windows route repair...", file=sys.stderr)
                print("Filesystem  Used  Soft  Hard")
                print("/lustre/home/user1  12.5G  40G  50G")
                raise SystemExit(0)
                """,
            )
            proc = subprocess.run(
                [str(hpc_sh), "--cluster", "wm2", "--config", str(cfg), "--action", "quota-json"],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["format"], "lustre")
            self.assertEqual(payload["used_human"], "12.5G")
            self.assertEqual(payload["limit_human"], "50G")
            self.assertIn("requesting Windows route repair", proc.stderr)


if __name__ == "__main__":
    unittest.main()
