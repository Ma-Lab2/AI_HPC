#!/usr/bin/env python3
"""Regression tests for Windows residual entry (hpc_wsl.ps1) WSL-only policy."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HPC_WSL = REPO_ROOT / "scripts" / "hpc_wsl.ps1"
HPC_PASSWORD_STORE = REPO_ROOT / "scripts" / "hpc_password_store.ps1"
HPC_CREDENTIALS_LIB = REPO_ROOT / "scripts" / "hpc_credentials_lib.py"
HPC_ROUTE_LIB = REPO_ROOT / "scripts" / "hpc_route_lib.ps1"
MEASURE_PS1 = REPO_ROOT / "tests" / "connection_stability" / "lib" / "measure.ps1"
MEASURE_SH = REPO_ROOT / "tests" / "connection_stability" / "lib" / "measure.sh"
SMOKE_PS1 = REPO_ROOT / "demos" / "connection_smoke" / "validate.ps1"
CONSUMER_CONTRACT = REPO_ROOT / "docs" / "consumer_contract.md"
HPC_SH = REPO_ROOT / "scripts" / "hpc.sh"

ALLOWED_RESIDUAL_ACTIONS = frozenset(
    {
        "set-password",
        "password-status",
        "clear-password",
        "repair-routes",
        "repair-routes-elevated",
    }
)

REMOVED_ROUTE_LIB_SYMBOLS = (
    "Ensure-HpcNetworkPath",
    "Set-HpcSessionPathCacheValid",
    "Test-HpcSessionPathCacheValid",
    "Set-HpcNetworkPathCacheValid",
    "Test-HpcNetworkPathCacheValid",
    "Sync-HpcPathCacheVpnFingerprint",
    "Reset-HpcPathCaches",
    "Clear-HpcPathCaches",
    "Import-HpcPathCachesFromFile",
    "Save-HpcPathCachesToFile",
    "Get-HpcPathCacheFilePath",
    "Read-HpcPathCacheFile",
    "Write-HpcPathCacheFile",
)

REMOVED_RESIDUAL_ACTIONS = frozenset(
    {
        "doctor",
        "ensure-session",
        "connect",
        "open-session",
        "open-session-popup",
        "probe-network",
        "session-status",
        "open-session-host",
        "check-session",
        "probe-session",
        "close-session",
        "upload",
        "download",
        "run",
        "quota",
        "quota-json",
        "transfer-apply",
    }
)


def _parse_validate_set_actions(text: str) -> set[str]:
    match = re.search(
        r"\[ValidateSet\(\s*(.*?)\)\]",
        text,
        re.DOTALL,
    )
    if match is None:
        raise ValueError("hpc_wsl.ps1 must declare a ValidateSet for -Action")
    block = match.group(1)
    return {m.group(1) for m in re.finditer(r'"([^"]+)"', block)}


class HpcWslResidualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.wsl_text = HPC_WSL.read_text(encoding="utf-8")
        cls.route_lib_text = HPC_ROUTE_LIB.read_text(encoding="utf-8")
        cls.measure_text = MEASURE_PS1.read_text(encoding="utf-8")
        cls.measure_sh_text = MEASURE_SH.read_text(encoding="utf-8")
        cls.smoke_text = SMOKE_PS1.read_text(encoding="utf-8")
        cls.contract_text = CONSUMER_CONTRACT.read_text(encoding="utf-8")
        cls.hpc_sh_text = HPC_SH.read_text(encoding="utf-8")
        cls.residual_actions = _parse_validate_set_actions(cls.wsl_text)

    def test_residual_validate_set_exactly_five_actions(self) -> None:
        self.assertEqual(self.residual_actions, ALLOWED_RESIDUAL_ACTIONS)

    def test_removed_actions_not_in_validate_set(self) -> None:
        for action in REMOVED_RESIDUAL_ACTIONS:
            with self.subTest(action=action):
                self.assertNotIn(action, self.residual_actions)

    def test_no_soft_reject_helpers_remain(self) -> None:
        self.assertNotIn("DeprecatedSessionActions", self.wsl_text)
        self.assertNotIn("WslOnlyActions", self.wsl_text)
        self.assertNotIn("Invoke-WslHpcSh", self.wsl_text)
        self.assertNotIn("Throw-DeprecatedAction", self.wsl_text)

    def test_route_lib_orphan_ensure_and_path_cache_removed(self) -> None:
        for symbol in REMOVED_ROUTE_LIB_SYMBOLS:
            with self.subTest(symbol=symbol):
                self.assertNotIn(symbol, self.route_lib_text)
        self.assertIn("Repair-HpcNetworkPath", self.route_lib_text)
        self.assertIn("Get-HpcNetworkProbeMap", self.route_lib_text)

    def test_stability_harness_uses_hpc_sh(self) -> None:
        self.assertIn("./scripts/hpc.sh", self.measure_text)
        self.assertNotIn("hpc_wsl.ps1", self.measure_text)

    def test_wsl_stability_harness_uses_hpc_sh(self) -> None:
        self.assertIn("./scripts/hpc.sh", self.measure_sh_text)
        self.assertNotIn("hpc_wsl.ps1", self.measure_sh_text)
        self.assertNotIn("wsl.exe", self.measure_sh_text)

    def test_invoke_windows_action_uses_execution_policy_bypass(self) -> None:
        self.assertIn("-ExecutionPolicy Bypass", self.hpc_sh_text)

    def test_smoke_harness_uses_hpc_sh(self) -> None:
        self.assertIn("measure.ps1", self.smoke_text)
        self.assertNotIn("hpc_wsl.ps1", self.smoke_text)

    def test_connect_deprecation_points_to_wsl_ensure_session(self) -> None:
        match = re.search(
            r"connect\).*?die \"([^\"]+)\"",
            self.hpc_sh_text,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        message = match.group(1)
        self.assertIn("ensure-session", message)
        self.assertIn("hpc.sh", message)
        self.assertNotIn("hpc_wsl", message)

    def test_consumer_contract_wsl_only_calling_pattern(self) -> None:
        active = self.contract_text.split("## 归档")[0]
        self.assertNotIn("hpc_wsl.ps1", active)
        self.assertNotIn("ai_hpc_win_root", self.contract_text)
        self.assertNotIn("AI_HPC_WIN_ROOT", self.contract_text)
        self.assertIn("hpc.sh", active)

    def test_residual_password_actions_use_write_adapter(self) -> None:
        self.assertIn("hpc_password_store.ps1", self.wsl_text)
        self.assertIn("Set-HpcPortalPasswordSecure", self.wsl_text)
        self.assertIn("Test-HpcPortalPasswordConfigured", self.wsl_text)
        self.assertIn("Clear-HpcPortalPassword", self.wsl_text)
        self.assertNotIn("ConvertFrom-SecureString", self.wsl_text)

    def test_dpapi_encryption_only_in_password_store_adapter(self) -> None:
        password_store_text = HPC_PASSWORD_STORE.read_text(encoding="utf-8")
        credentials_text = HPC_CREDENTIALS_LIB.read_text(encoding="utf-8")
        self.assertIn("ConvertFrom-SecureString", password_store_text)
        self.assertNotIn("ConvertFrom-SecureString", credentials_text)
        self.assertIn("hpc_password_store.ps1", credentials_text)


if __name__ == "__main__":
    unittest.main()
