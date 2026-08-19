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


def _markdown_section(body: str, heading: str) -> str:
    matches = list(re.finditer(r"^## (.+)$", body, re.MULTILINE))
    for index, match in enumerate(matches):
        if match.group(1) != heading:
            continue
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        return body[start:end]
    return ""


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

    def test_model_invoked_triggers(self) -> None:
        self.assertEqual(self.frontmatter.get("name"), "hpc")
        self.assertNotIn("disable-model-invocation", self.frontmatter)
        description = self.frontmatter.get("description", "")
        for trigger in ("建连", "传文件", "远端命令", "配额", "交作业", "改连接层 module"):
            with self.subTest(trigger=trigger):
                self.assertIn(trigger, description)
        for skip in ("求解器本地改代码", "画图", "写论文"):
            with self.subTest(skip=skip):
                self.assertIn(skip, description)
        self.assertIn("不触发", description)

    def test_only_one_skill(self) -> None:
        skills_root = REPO_ROOT / ".agents" / "skills"
        skill_dirs = sorted(
            p.name
            for p in skills_root.iterdir()
            if p.is_dir() and (p / "SKILL.md").is_file()
        )
        self.assertEqual(skill_dirs, ["hpc"])

    def test_body_covers_daily_behaviors(self) -> None:
        self.assertIn("封装优先", self.body)
        self.assertIn("hpc.sh", self.body)
        self.assertIn("传输优先 `transfer-apply`", self.body)
        self.assertIn("缺首次清单", self.body)
        self.assertIn("缺外仓指针", self.body)
        self.assertIn("工作面", self.body)
        self.assertIn("不要代做", self.body)
        self.assertNotIn("清单六步", self.body)
        self.assertNotIn("本仓", self.body)
        self.assertIn("共享连接层", self.body)
        self.assertNotRegex(self.body, r"^\s*\d+\.\s+克隆")

    def test_body_does_not_maintain_action_table(self) -> None:
        self.assertIn("不维护 action", self.body)

    def test_pointer_then_wrapper_then_wsl_entry(self) -> None:
        daily = _markdown_section(self.body, "每次")
        pointer = daily.find("读外仓指针")
        thin_wrapper = daily.find("封装优先")
        direct = daily.find("直调 WSL 入口")
        self.assertNotEqual(pointer, -1)
        self.assertNotEqual(thin_wrapper, -1)
        self.assertNotEqual(direct, -1)
        self.assertLess(pointer, thin_wrapper)
        self.assertLess(thin_wrapper, direct)
        self.assertIn("单仓根", daily)
        self.assertNotIn("公开面", daily)

    def test_edit_module_branch_is_independent(self) -> None:
        headings = re.findall(r"^## (.+)$", self.body, re.MULTILINE)
        self.assertIn("改连接层 module", headings)
        self.assertIn("每次", headings)
        self.assertNotEqual(headings.index("改连接层 module"), headings.index("每次"))
        branch = _markdown_section(self.body, "改连接层 module")
        self.assertIn("公开面", branch)
        self.assertIn("行为", branch)
        self.assertIn("不变量", branch)
        self.assertIn("何时必须下钻", branch)
        self.assertIn("外仓指针", branch)
        self.assertIn("单仓根", branch)
        self.assertIn("ai_hpc_root", branch)
        self.assertIn("$ai_hpc_root/scripts/", branch)
        self.assertIn("不维护八文件名单", branch)

    def test_repo_root_has_no_editor_instruction_files(self) -> None:
        self.assertFalse((REPO_ROOT / "AGENTS.md").exists())


if __name__ == "__main__":
    unittest.main()
