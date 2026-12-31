#!/usr/bin/env python3
"""Unit tests for yiming-ecommerce-image-suite local processing scripts."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"


def _make_sample_image(path: Path, size: tuple[int, int], bg: tuple[int, int, int], box: tuple[int, int, int, int]) -> None:
    im = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(im)
    draw.rectangle(box, fill=(40, 90, 140))
    im.save(path)


class TestEcommerceScripts(unittest.TestCase):
    def test_check_main_image_and_fix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            raw = tmp / "raw.png"
            fixed = tmp / "fixed.png"
            # Near-white background (250,250,250) and small product (only 40% coverage, 600px) -> should FAIL
            _make_sample_image(raw, (600, 600), (250, 250, 250), (180, 180, 420, 420))

            res1 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "check_main_image.py"), str(raw), "--json", "--fix", str(fixed)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res1.returncode, 1)
            data1 = json.loads(res1.stdout)
            self.assertFalse(data1["pass"])
            self.assertTrue(fixed.is_file())

            # Re-check fixed image -> should PASS all hard checks
            res2 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "check_main_image.py"), str(fixed), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
            data2 = json.loads(res2.stdout)
            self.assertTrue(data2["pass"])
            self.assertGreaterEqual(data2["metrics"]["coverage"], 0.85)
            self.assertGreaterEqual(data2["metrics"]["width"], 800)

    def test_stitch_long_image_platform_presets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            s1 = tmp / "s1.png"
            s2 = tmp / "s2.png"
            _make_sample_image(s1, (1000, 1400), (255, 255, 255), (100, 100, 900, 1300))
            _make_sample_image(s2, (1000, 1400), (240, 240, 240), (100, 100, 900, 1300))

            for platform, max_kb in (("taobao", 500), ("xiaohongshu", 2000), ("douyin", 1000), ("kuaishou", 3000), ("weixin", 3000)):
                out = tmp / f"{platform}-detail.jpg"
                res = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "stitch_long_image.py"),
                        str(s1),
                        str(s2),
                        "--platform",
                        platform,
                        "--out",
                        str(out),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, f"{platform}: {res.stderr}")
                with Image.open(out) as im:
                    self.assertEqual(im.size, (750, 2100))
                slices = sorted((tmp / f"{platform}-detail-slices").glob("*.jpg"))
                self.assertEqual(len(slices), 2)
                for sp in slices:
                    self.assertLessEqual(sp.stat().st_size, max_kb * 1024)

    def test_crop_to_modules_domestic_presets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "src.png"
            _make_sample_image(src, (1200, 1200), (255, 255, 255), (200, 200, 1000, 1000))

            cases = [
                ("main-3x4", (750, 1000)),
                ("xhs-cover", (1080, 1440)),
                ("vertical-poster", (1080, 1920)),
                ("taobao-mobile-banner", (750, 390)),
            ]
            for preset, expected in cases:
                out = tmp / f"{preset}.jpg"
                r = subprocess.run(
                    [sys.executable, str(SCRIPTS_DIR / "crop_to_modules.py"), str(src), "--preset", preset, "--out", str(out)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(r.returncode, 0, r.stderr)
                with Image.open(out) as im:
                    self.assertEqual(im.size, expected)

    def test_make_grid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            imgs = []
            for i in range(4):
                p = tmp / f"img_{i}.png"
                _make_sample_image(p, (500, 500), (255, 255, 255), (50, 50, 450, 450))
                imgs.append(str(p))
            out = tmp / "grid.png"
            r = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "make_grid.py"), *imgs, "--cols", "2", "--cell", "200", "--gap", "10", "--out", str(out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with Image.open(out) as im:
                self.assertEqual(im.size, (430, 430))

    def test_batch_runner_plan_exec_resume_and_budget(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            in_dir = tmp / "in"
            out_dir = tmp / "out"
            in_dir.mkdir()
            for name in ("p1.png", "p2.png"):
                _make_sample_image(in_dir / name, (200, 200), (255, 255, 255), (40, 40, 160, 160))
            prompt_tpl = tmp / "tpl.txt"
            prompt_tpl.write_text("Replace background with {bg}", encoding="utf-8")

            r_plan = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "batch_runner.py"),
                    str(in_dir),
                    str(out_dir),
                    "--prompt-file",
                    str(prompt_tpl),
                    "--var",
                    "bg=studio_white",
                    "--var",
                    "bg=warm_wood",
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_plan.returncode, 0, r_plan.stderr)
            plan_data = json.loads(r_plan.stdout)
            self.assertEqual(plan_data["total_jobs"], 4)
            self.assertEqual(plan_data["pending_jobs"], 4)

            r_exec1 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "batch_runner.py"),
                    str(in_dir),
                    str(out_dir),
                    "--prompt-file",
                    str(prompt_tpl),
                    "--var",
                    "bg=studio_white",
                    "--var",
                    "bg=warm_wood",
                    "--max-images",
                    "2",
                    "--exec-cmd",
                    "cp {input} {output}",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_exec1.returncode, 0, r_exec1.stderr)
            d1 = json.loads(r_exec1.stdout)
            self.assertEqual(d1["ok"], 2)
            self.assertTrue(d1["budget_capped"])

            r_exec2 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "batch_runner.py"),
                    str(in_dir),
                    str(out_dir),
                    "--prompt-file",
                    str(prompt_tpl),
                    "--var",
                    "bg=studio_white",
                    "--var",
                    "bg=warm_wood",
                    "--max-images",
                    "5",
                    "--exec-cmd",
                    "cp {input} {output}",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_exec2.returncode, 0, r_exec2.stderr)
            d2 = json.loads(r_exec2.stdout)
            self.assertEqual(d2["skipped"], 2)
            self.assertEqual(d2["ok"], 2)
            self.assertFalse(d2["budget_capped"])


if __name__ == "__main__":
    unittest.main()
