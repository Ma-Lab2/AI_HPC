#!/usr/bin/env python3
"""Gate: ADR connection-layer module docstrings must have three public-surface sections."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"

SECTION_TITLES = ("行为", "不变量", "何时必须下钻")

# All eight ADR connection-layer public-surface modules.
GATED_MODULE_FILES = [
    SCRIPTS_DIR / "hpc_session_lib.py",
    SCRIPTS_DIR / "hpc_ssh_kernel.py",
    SCRIPTS_DIR / "hpc_network_path_lib.py",
    SCRIPTS_DIR / "hpc_credentials_lib.py",
    SCRIPTS_DIR / "hpc_orchestration_lib.py",
    SCRIPTS_DIR / "hpc_transfer_lib.py",
    SCRIPTS_DIR / "hpc_quota_lib.py",
    SCRIPTS_DIR / "hpc_config_lib.py",
]

# Non-public implementation fragments and thin CLI wrappers in scripts/.
INTERNAL_HELPER_FILES = [
    SCRIPTS_DIR / "hpc_ssh_interactive.py",
    SCRIPTS_DIR / "hpc_totp.py",
    SCRIPTS_DIR / "validate_config.py",
    SCRIPTS_DIR / "validate_manifest.py",
]


def _module_docstring(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    doc = ast.get_docstring(tree, clean=False)
    if doc is None:
        raise ValueError("{0} has no module docstring".format(path))
    return doc


def _parse_sections(doc: str) -> dict[str, str]:
    title_pattern = "|".join(re.escape(title) for title in SECTION_TITLES)
    matches = list(re.finditer(r"^({0})$".format(title_pattern), doc, re.MULTILINE))
    if not matches:
        return {}
    sections: dict[str, str] = {}
    for index, match in enumerate(matches):
        title = match.group(1)
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(doc)
        sections[title] = doc[start:end].strip()
    return sections


class PublicSurfaceGateTests(unittest.TestCase):
    def test_gated_modules_have_three_nonempty_sections(self) -> None:
        for path in GATED_MODULE_FILES:
            with self.subTest(module=path.name):
                doc = _module_docstring(path)
                sections = _parse_sections(doc)
                for title in SECTION_TITLES:
                    self.assertIn(title, sections, msg=path.name)
                    self.assertTrue(sections[title], msg="{0} section {1} is empty".format(path.name, title))

    def test_all_scripts_python_files_are_accounted_for(self) -> None:
        gated = {p.name for p in GATED_MODULE_FILES}
        internal = {p.name for p in INTERNAL_HELPER_FILES}
        self.assertEqual(gated & internal, set(), "file listed in both gated and internal sets")

        actual = {p.name for p in SCRIPTS_DIR.glob("*.py")}
        self.assertEqual(
            actual,
            gated | internal,
            msg="Every scripts/*.py module must be gated or explicitly declared internal",
        )
        for name in sorted(actual):
            if name.startswith("hpc_") and name.endswith("_lib.py"):
                self.assertIn(name, gated, msg="hpc_*_lib.py module must be gated")


if __name__ == "__main__":
    unittest.main()
