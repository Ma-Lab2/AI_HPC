#!/usr/bin/env python3
"""Unit tests for scripts/hpc_quota_lib.py (convert_to_quota_json seam)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
FIXTURES_DIR = Path(__file__).resolve().parent / "quota" / "fixtures"

sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_quota_lib  # noqa: E402


def _fixture(name: str) -> str:
    return (FIXTURES_DIR / name).read_text(encoding="utf-8")


class ConvertToQuotaJsonTests(unittest.TestCase):
    def test_lustre_fixture_parses_ok(self) -> None:
        text = _fixture("lustre_ok.txt")
        payload = hpc_quota_lib.convert_to_quota_json(
            text,
            query_command="/lustre/tools/quota",
            cluster="wm2",
        )
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["format"], "lustre")
        self.assertEqual(payload["cluster"], "wm2")
        self.assertEqual(payload["query_command"], "/lustre/tools/quota")
        self.assertEqual(payload["filesystem"], "/lustre/home/user1")
        self.assertEqual(payload["used_human"], "12.5G")
        self.assertEqual(payload["limit_human"], "50G")
        self.assertEqual(payload["used_bytes"], 13_421_772_800)
        self.assertEqual(payload["limit_bytes"], 53_687_091_200)
        self.assertEqual(payload["free_bytes"], 40_265_318_400)
        self.assertEqual(payload["used_percent"], 25.0)

    def test_gpfs_fixture_parses_ok(self) -> None:
        text = _fixture("gpfs_ok.txt")
        payload = hpc_quota_lib.convert_to_quota_json(
            text,
            query_command="/gpfs/share/tools/quota",
            cluster="wm1",
        )
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["format"], "gpfs")
        self.assertEqual(payload["cluster"], "wm1")
        self.assertEqual(payload["query_command"], "/gpfs/share/tools/quota")
        self.assertEqual(payload["filesystem"], "gpfs/home")
        self.assertEqual(payload["used_human"], "10G")
        self.assertEqual(payload["limit_human"], "100G")
        self.assertEqual(payload["used_bytes"], 10_737_418_240)
        self.assertEqual(payload["limit_bytes"], 107_374_182_400)
        self.assertEqual(payload["free_bytes"], 96_636_764_160)
        self.assertEqual(payload["used_percent"], 10.0)

    def test_unrecognized_output_is_parse_failed(self) -> None:
        text = _fixture("parse_failed.txt")
        payload = hpc_quota_lib.convert_to_quota_json(
            text,
            query_command="/gpfs/share/tools/quota",
            cluster="wmsk1",
        )
        self.assertEqual(payload["status"], "parse_failed")
        self.assertEqual(payload["cluster"], "wmsk1")
        self.assertEqual(payload["query_command"], "/gpfs/share/tools/quota")
        self.assertEqual(payload["raw_output"], text.strip())
        self.assertNotIn("used_bytes", payload)


class FromRemoteTests(unittest.TestCase):
    def test_nonzero_rc_is_failed(self) -> None:
        payload = hpc_quota_lib.from_remote(
            1,
            "",
            query_command="/gpfs/share/tools/quota",
            cluster="wm1",
        )
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["cluster"], "wm1")
        self.assertEqual(payload["query_command"], "/gpfs/share/tools/quota")
        self.assertEqual(
            payload["error"],
            "remote quota command failed (exit 1)",
        )
        self.assertNotIn("raw_output", payload)


if __name__ == "__main__":
    unittest.main()
