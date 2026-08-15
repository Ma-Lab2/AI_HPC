#!/usr/bin/env python3
"""Unit tests for scripts/hpc_config_lib.py."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
CONFIGS_DIR = REPO_ROOT / "configs"

sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_config_lib  # noqa: E402


class ValidateConfigTests(unittest.TestCase):
    def test_example_configs_validate(self) -> None:
        for cluster in ("wm1", "wmsk1", "wm2"):
            path = CONFIGS_DIR / "hpc_ai_config.{0}.example.json".format(cluster)
            with self.subTest(cluster=cluster):
                errors = hpc_config_lib.validate_config(json.loads(path.read_text(encoding="utf-8")))
                self.assertEqual(errors, [])

    def test_missing_required_key(self) -> None:
        errors = hpc_config_lib.validate_config({"cluster": "wm2"})
        self.assertTrue(any("user" in err for err in errors))

    def test_unknown_key_rejected(self) -> None:
        sample = json.loads(
            (CONFIGS_DIR / "hpc_ai_config.wm2.example.json").read_text(encoding="utf-8")
        )
        sample["extra"] = True
        errors = hpc_config_lib.validate_config(sample)
        self.assertTrue(any("unknown keys" in err for err in errors))

    def test_invalid_cluster_rejected(self) -> None:
        sample = json.loads(
            (CONFIGS_DIR / "hpc_ai_config.wm2.example.json").read_text(encoding="utf-8")
        )
        sample["cluster"] = "wm9"
        errors = hpc_config_lib.validate_config(sample)
        self.assertTrue(any("cluster must be one of" in err for err in errors))


class ResolveConfigPathTests(unittest.TestCase):
    def test_resolve_local_override(self) -> None:
        local = CONFIGS_DIR / "hpc_ai_config.wm2.json"
        if not local.is_file():
            self.skipTest("local override not present")
        path = hpc_config_lib.resolve_config_path(REPO_ROOT, "wm2")
        self.assertEqual(path, local.resolve())

    def test_resolve_missing_points_to_example(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "configs").mkdir()
            example = repo / "configs" / "hpc_ai_config.wm1.example.json"
            example.write_text(
                (CONFIGS_DIR / "hpc_ai_config.wm1.example.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with self.assertRaises(FileNotFoundError) as ctx:
                hpc_config_lib.resolve_config_path(repo, "wm1")
            self.assertIn("example.json", str(ctx.exception))


class DumpShellVarsTests(unittest.TestCase):
    def test_dump_includes_nested_ips_and_cluster_label(self) -> None:
        cfg = {
            "cluster": "wm2",
            "cluster_label": "未名二号",
            "user": "alice",
            "login_host": "login.example",
            "data_host": "data.example",
            "quota_tool": "/lustre/tools/quota",
            "hpc_endpoints": {"login_ip": "10.0.0.1", "data_ip": "10.0.0.2"},
        }
        dump = hpc_config_lib.dump_shell_vars(cfg, cluster_fallback="wm2")
        self.assertIn("LOGIN_IP=10.0.0.1", dump)
        self.assertIn("DATA_IP=10.0.0.2", dump)
        self.assertIn("CLUSTER_LABEL=", dump)
        self.assertIn("未名二号", dump)
        self.assertIn("USER_NAME=alice", dump)

    def test_cluster_label_defaults_to_cluster_name(self) -> None:
        cfg = {
            "cluster": "wm2",
            "user": "alice",
            "login_host": "login.example",
            "data_host": "data.example",
            "quota_tool": "/tool",
        }
        dump = hpc_config_lib.dump_shell_vars(cfg, cluster_fallback="wm2")
        self.assertIn("CLUSTER_LABEL=wm2", dump)

    def test_invalid_json_fails_dump_shell_cli(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write("{ invalid")
            bad_path = f.name
        try:
            rc = hpc_config_lib.main(
                ["dump-shell", "--config", bad_path, "--cluster", "wm2"]
            )
            self.assertNotEqual(rc, 0)
        finally:
            os.unlink(bad_path)


if __name__ == "__main__":
    unittest.main()
