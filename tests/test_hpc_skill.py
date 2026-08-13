#!/usr/bin/env python3
"""Validate the hpc Agent Skill against agentskills.io frontmatter rules."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / ".agents" / "skills" / "hpc"
SKILL_MD = SKILL_DIR / "SKILL.md"

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        raise ValueError("SKILL.md must start with YAML frontmatter")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError("SKILL.md frontmatter must close with ---")
    block = text[4:end]
    fields: dict[str, str] = {}
    current_key: str | None = None
    current_lines: list[str] = []
    for line in block.splitlines():
        if line and not line.startswith(" ") and ":" in line:
            if current_key is not None:
                fields[current_key] = "\n".join(current_lines).strip()
            key, value = line.split(":", 1)
            current_key = key.strip()
            current_lines = [value.strip()]
        elif current_key is not None:
            current_lines.append(line)
    if current_key is not None:
        fields[current_key] = "\n".join(current_lines).strip()
    return fields


class HpcSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text(encoding="utf-8")
        cls.frontmatter = parse_frontmatter(cls.skill_text)
        cls.body = cls.skill_text.split("\n---\n", 2)[-1]

    def test_skill_md_exists(self) -> None:
        self.assertTrue(SKILL_MD.is_file())

    def test_directory_name_matches_skill_name(self) -> None:
        self.assertEqual(self.frontmatter.get("name"), SKILL_DIR.name)

    def test_frontmatter_required_fields(self) -> None:
        name = self.frontmatter.get("name", "")
        description = self.frontmatter.get("description", "")
        self.assertTrue(name)
        self.assertTrue(description)
        self.assertLessEqual(len(name), 64)
        self.assertLessEqual(len(description), 1024)
        self.assertRegex(name, NAME_RE)
        self.assertFalse(name.startswith("-"))
        self.assertFalse(name.endswith("-"))
        self.assertNotIn("--", name)

    def test_body_covers_daily_behaviors(self) -> None:
        self.assertIn("封装优先", self.body)
        self.assertIn("hpc.sh", self.body)
        self.assertIn("传输优先 `transfer-apply`", self.body)
        self.assertIn("缺首次清单", self.body)
        self.assertIn("缺外仓指针", self.body)
        self.assertIn("工作面", self.body)
        self.assertIn("不要代做", self.body)
        self.assertNotRegex(self.body, r"^\s*\d+\.\s+克隆")

    def test_body_does_not_maintain_action_table(self) -> None:
        self.assertIn("不维护 action", self.body)


if __name__ == "__main__":
    unittest.main()
