#!/usr/bin/env python3
"""README first-run checklist matches shared-connection spec."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
CONSUMER_CONTRACT = REPO_ROOT / "docs" / "consumer_contract.md"


def _quick_start_section(text: str) -> str:
    match = re.search(
        r"## (?:WSL )?首次清单.*?(?=\n## |\Z)",
        text,
        re.DOTALL,
    )
    if match is None:
        raise ValueError("README must contain a first-run checklist section")
    return match.group(0)


class ReadmeFirstRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.readme = README.read_text(encoding="utf-8")
        cls.quick_start = _quick_start_section(cls.readme)
        cls.contract = CONSUMER_CONTRACT.read_text(encoding="utf-8")

    def test_readme_exists(self) -> None:
        self.assertTrue(README.is_file())

    def test_checklist_steps_in_order(self) -> None:
        markers = [
            "集群配置",
            "存凭据",
            "Agent 说明书",
            "校园 VPN",
            "Ivanti",
            "UAC",
            "外仓指针",
        ]
        positions = [self.quick_start.find(m) for m in markers]
        self.assertTrue(all(p != -1 for p in positions), msg=markers)
        self.assertEqual(positions, sorted(positions))

    def test_on_demand_vpn_and_uac(self) -> None:
        self.assertIn("按需：校园 VPN", self.quick_start)
        self.assertIn("按需：UAC", self.quick_start)
        self.assertIn("默认处在校园网", self.quick_start)
        self.assertIn("没有工作面就跳过", self.quick_start)

    def test_totp_prompt_explains_authenticator_key(self) -> None:
        self.assertIn("FreeOTP+", self.quick_start)
        self.assertIn("金钥", self.quick_start)
        creds_step = self.quick_start.split("### 2.", 1)[1].split("### 3.", 1)[0]
        self.assertIn("6 位", creds_step)

    def test_checklist_commands(self) -> None:
        self.assertIn("validate_config.py", self.quick_start)
        self.assertIn("store-credentials", self.quick_start)
        self.assertIn("repair-routes-elevated", self.quick_start)
        self.assertIn("ensure-session", self.quick_start)
        self.assertIn("ai_hpc_root", self.quick_start)
        self.assertIn("ln -s", self.quick_start)
        self.assertIn(".agents/skills/hpc", self.quick_start)

    def test_checklist_excludes_shallow_steps(self) -> None:
        code_blocks = re.findall(r"```.*?```", self.quick_start, re.DOTALL)
        code_text = "\n".join(code_blocks)
        forbidden_in_commands = [
            "hpc_totp.py store",
            "install_watchdog",
            "AI_HPC_WIN_ROOT",
            "git clone",
            "set-password",
        ]
        for item in forbidden_in_commands:
            with self.subTest(item=item):
                self.assertNotIn(item, code_text)
        self.assertNotIn("export AI_HPC_ROOT", code_text)

    def test_store_credentials_without_cluster(self) -> None:
        creds_step = self.quick_start.split("### 2.", 1)[1].split("### 3.", 1)[0]
        self.assertIn("store-credentials", creds_step)
        self.assertIn("不带 `--cluster`", creds_step)

    def test_consumer_contract_wsl_entry(self) -> None:
        status = self.contract.split("## 后续")[0]
        self.assertIn("store-credentials", status)
        self.assertIn("hpc.sh", status)
        self.assertNotIn("AI_HPC_WIN_ROOT", status)
        self.assertNotIn("ai_hpc_win_root", status)
        self.assertNotIn("hpc_totp.py store", status)


if __name__ == "__main__":
    unittest.main()
