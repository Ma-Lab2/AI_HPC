#!/usr/bin/env python3
"""Issue #5: accept first-run checklist completion on member runtime."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
HPC_SH = REPO_ROOT / "scripts" / "hpc.sh"
sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_credentials_lib as cred  # noqa: E402

HPC_SKILL_LINK = Path.home() / ".agents" / "skills" / "hpc"
POWERSHELL_EXE = Path(
    "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
)
TOTP_SEED = Path(
    os.environ.get(
        "HPC_TOTP_SEED_FILE",
        Path.home() / ".local/share/AI_HPC/totp_seed",
    )
)


def _workspace_root() -> Path | None:
    env = os.environ.get("HPC_ACCEPTANCE_WORKSPACE", "").strip()
    if env:
        return Path(env)
    return None


def _workspace_hpc_config(workspace: Path) -> Path | None:
    for name in ("hpc.local.toml", "hpc.toml"):
        candidate = workspace / "config" / name
        if candidate.is_file():
            return candidate
    return None


class FirstRunAcceptanceTests(unittest.TestCase):
    """Member-runtime acceptance for issue #5 (no credential wipe / UAC)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._totp_seed_stat = TOTP_SEED.stat() if TOTP_SEED.is_file() else None

    def test_cluster_config_validates(self) -> None:
        validated = 0
        for cluster in ("wm2", "wm1", "wmsk1"):
            config = REPO_ROOT / "configs" / f"hpc_ai_config.{cluster}.json"
            if not config.is_file():
                continue
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "validate_config.py"),
                    str(config),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
            validated += 1
        self.assertGreaterEqual(validated, 1, "need at least one cluster config")

    @unittest.skipUnless(POWERSHELL_EXE.is_file(), "powershell.exe not available")
    def test_credentials_module_doctor_reports_configured(self) -> None:
        module = cred.load_credentials_module()
        lines = module.format_doctor_lines()
        joined = "\n".join(lines)
        self.assertIn("DPAPI password: configured", joined)
        self.assertRegex(joined, r"TOTP seed: ok")
        for secret_marker in ("otpauth://", "portal-secret"):
            self.assertNotIn(secret_marker, joined)

    @unittest.skipUnless(POWERSHELL_EXE.is_file(), "powershell.exe not available")
    def test_hpc_sh_doctor_reports_credentials_without_secrets(self) -> None:
        proc = subprocess.run(
            [str(HPC_SH), "--cluster", "wm2", "--action", "doctor"],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        combined = proc.stdout + proc.stderr
        self.assertIn("DPAPI password: configured", combined)
        self.assertRegex(combined, r"TOTP seed: ok")
        for secret_marker in ("otpauth://", "portal-secret"):
            self.assertNotIn(secret_marker, combined)

    def test_user_level_hpc_skill_link(self) -> None:
        self.assertTrue(HPC_SKILL_LINK.exists())
        target = HPC_SKILL_LINK.resolve()
        skill_md = target / "SKILL.md"
        self.assertTrue(skill_md.is_file())
        self.assertEqual(target, (REPO_ROOT / ".agents" / "skills" / "hpc").resolve())

    def test_workspace_pointer_single_wsl_root(self) -> None:
        workspace = _workspace_root()
        if workspace is None:
            self.skipTest("set HPC_ACCEPTANCE_WORKSPACE to a work-surface repo root")
        config_path = _workspace_hpc_config(workspace)
        self.assertIsNotNone(config_path, "workspace config/hpc.local.toml or hpc.toml")
        text = config_path.read_text(encoding="utf-8")
        self.assertIn("ai_hpc_root", text)
        self.assertNotIn("ai_hpc_win_root", text)
        self.assertNotIn("AI_HPC_WIN_ROOT", text)
        match = re.search(r'ai_hpc_root\s*=\s*"(/[^"]+)"', text)
        self.assertIsNotNone(match, msg=text)
        root = Path(match.group(1))
        self.assertEqual(root.resolve(), REPO_ROOT.resolve())
        self.assertTrue(str(root).startswith("/"))

    @unittest.skipUnless(POWERSHELL_EXE.is_file(), "powershell.exe not available")
    def test_ensure_session_zero_input_when_healthy(self) -> None:
        status_proc = subprocess.run(
            [str(HPC_SH), "--cluster", "wm2", "--action", "session-status"],
            check=False,
            capture_output=True,
            text=True,
        )
        if status_proc.returncode != 0:
            self.skipTest("session-status unavailable (network or config)")

        output = status_proc.stdout + status_proc.stderr
        if "healthy" not in output.lower():
            self.skipTest("wm2 sessions not healthy; connect VPN and run ensure-session")

        ensure_proc = subprocess.run(
            [str(HPC_SH), "--cluster", "wm2", "--action", "ensure-session"],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            ensure_proc.returncode,
            0,
            msg=ensure_proc.stderr or ensure_proc.stdout,
        )
        combined = ensure_proc.stdout + ensure_proc.stderr
        self.assertNotIn("store-credentials", combined.lower())

    def test_credentials_not_destroyed_by_acceptance(self) -> None:
        if self._totp_seed_stat is None:
            self.skipTest("totp_seed not present on this runtime")
        self.assertTrue(TOTP_SEED.is_file())
        current = TOTP_SEED.stat()
        self.assertEqual(current.st_size, self._totp_seed_stat.st_size)


if __name__ == "__main__":
    unittest.main()
