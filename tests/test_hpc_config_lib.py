#!/usr/bin/env python3
"""Unit tests for scripts/hpc_config_lib.py."""

from __future__ import annotations

import json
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


if __name__ == "__main__":
    unittest.main()
