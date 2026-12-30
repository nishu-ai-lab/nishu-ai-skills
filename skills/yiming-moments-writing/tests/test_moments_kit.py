#!/usr/bin/env python3
"""Unit and CLI tests for yiming-moments-writing skill."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CLI = SKILL_DIR / "scripts" / "moments_kit.py"


class TestMomentsKit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="moments_kit_test_")
        self.root = Path(self._tmp.name)
        self.ws = self.root / "workspace"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-B", str(CLI), *args], capture_output=True, text=True)

    def test_clean_post_passes_with_valid_images(self) -> None:
        draft = self.root / "clean.txt"
        draft.write_text(
            "下午和两位做面料的老朋友喝了杯茶，聊到今年秋冬最难的还是翻单速度。\n\n"
            "他们把高频复购的三个基础色单独留了备坯，交期直接压到了一周以内。小改动，但真管用。",
            encoding="utf-8",
        )
        img1 = self.root / "a.jpg"
        img2 = self.root / "b.jpg"
        img1.write_bytes(b"fakejpg")
        img2.write_bytes(b"fakejpg")

        proc = self._run("lint", "--file", str(draft), "--images", str(img1), str(img2))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        res = json.loads(proc.stdout)
        self.assertTrue(res["passed"])
        self.assertEqual(res["hard_issues"], [])
        self.assertEqual(res["stats"]["image_count"], 2)

    def test_lint_blocks_markdown_privacy_internal_notes_and_bad_grid(self) -> None:
        dirty = self.root / "dirty.txt"
        dirty.write_text(
            "**重点复盘**\n"
            "【来源：内部会议】今天联系了客户 13812345678，方案存在 /Users/demo/secret/plan.md，[待填客户名]。\n"
            "不得不说，赋能和底层逻辑真的很重要！",
            encoding="utf-8",
        )
        proc = self._run("lint", "--file", str(dirty), "--image-count", "5")
        self.assertEqual(proc.returncode, 2)
        res = json.loads(proc.stdout)
        self.assertFalse(res["passed"])
        codes = {item["code"] for item in res["hard_issues"]}
        self.assertIn("md_bold", codes)
        self.assertIn("internal_tag", codes)
        self.assertIn("placeholder_bracket", codes)
        self.assertIn("privacy_cn_phone", codes)
        self.assertIn("privacy_local_path", codes)
        self.assertIn("invalid_image_grid", codes)
        warn_codes = {item["code"] for item in res["warnings"]}
        self.assertIn("ai_cliche", warn_codes)
        # Ensure phone number is masked in output
        self.assertNotIn("13812345678", proc.stdout)

    def test_profile_retracted_topics_and_allowed_phrases(self) -> None:
        p_init = self._run("init-profile", "--workspace", str(self.ws))
        self.assertEqual(p_init.returncode, 0)
        profile_path = self.ws / "style_profile.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        profile["retracted_topics"] = ["旧款试水项目X"]
        profile["allowed_phrases"] = ["闭环"]
        profile["banned_phrases"] = ["超级炸裂"]
        profile_path.write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")

        # Retracted topic & user banned phrase must be blocked
        proc = self._run(
            "lint",
            "--profile",
            str(profile_path),
            "--text",
            "上周聊的旧款试水项目X今天有个超级炸裂的进展，流程已经闭环。",
        )
        self.assertEqual(proc.returncode, 2)
        res = json.loads(proc.stdout)
        codes = {item["code"] for item in res["hard_issues"]}
        self.assertIn("retracted_topic", codes)
        self.assertIn("user_banned_phrase", codes)
        # "闭环" is in allowed_phrases so it should not appear in warnings
        for w in res["warnings"]:
            self.assertNotIn("闭环", w.get("samples", []))

    def test_diff_style_proposes_pending_updates(self) -> None:
        draft = self.root / "draft.txt"
        pub = self.root / "pub.txt"
        draft.write_text(
            "不得不说，在这个时代用工具赋能团队，底层逻辑就是降本增效！🔥\n\n"
            "今天我们把审核流程改了一版，大家格局打开，一起共勉！",
            encoding="utf-8",
        )
        pub.write_text(
            "今天把审核流程改成了自动检查，少了不少返工。",
            encoding="utf-8",
        )
        proc = self._run("diff-style", "--draft", str(draft), "--published", str(pub))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout)
        self.assertEqual(res["status"], "pending_user_confirmation")
        self.assertIn("赋能", res["removed_cliches"])
        self.assertIn("底层逻辑", res["removed_cliches"])
        proposal_types = {p["type"] for p in res["proposed_updates"]}
        self.assertIn("length_preference", proposal_types)
        self.assertIn("add_banned_phrases", proposal_types)
        self.assertIn("emoji_preference", proposal_types)
        self.assertIn("punctuation_preference", proposal_types)

    def test_archive_and_recent_overlap_detection(self) -> None:
        text = "这周把发布前的核验改成了自动脚本，每天能省下快一小时，漏查率直接清零。"
        p1 = self._run(
            "archive",
            "--workspace",
            str(self.ws),
            "--text",
            text,
            "--topic",
            "发布核验自动化",
            "--category",
            "method",
            "--event-date",
            "2026-12-30",
            "--status",
            "published",
        )
        self.assertEqual(p1.returncode, 0, p1.stderr)

        p2 = self._run(
            "recent",
            "--workspace",
            str(self.ws),
            "--days",
            "30",
            "--check-text",
            "这周把发布前核验改成了自动脚本，每天省下一小时，漏查清零。",
            "--check-topic",
            "发布核验自动化",
        )
        self.assertEqual(p2.returncode, 0, p2.stderr)
        res = json.loads(p2.stdout)
        self.assertEqual(res["count"], 1)
        self.assertGreaterEqual(len(res["overlap_warnings"]), 1)


if __name__ == "__main__":
    unittest.main()
