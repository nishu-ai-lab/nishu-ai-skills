#!/usr/bin/env python3
"""End-to-end tests for yiming-media-sort-showcase skill."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CLI = SKILL_DIR / "scripts" / "media_organizer.py"


def _make_sharp_image(path: Path, seed: int = 1) -> None:
    """Create a crisp high-contrast patterned PNG via ffmpeg."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", f"testsrc2=size=320x240:rate=1:duration=1",
            "-vf", f"hue=h={seed * 45}",
            "-frames:v", "1", str(path),
        ],
        check=True,
    )


def _make_blurry_image(path: Path) -> None:
    """Create a flat/heavily blurred low-sharpness PNG via ffmpeg."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "color=c=0x8899aa:s=320x240:d=1",
            "-frames:v", "1", str(path),
        ],
        check=True,
    )


def _make_video(path: Path, freq: int = 440) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=12:duration=1.2",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=1.2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(path),
        ],
        check=True,
    )


class TestMediaSortShowcase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="media_sort_test_")
        self.root = Path(self._tmp.name)
        self.src_dir = self.root / "CameraRoll"
        self.sub_a = self.src_dir / "AlbumA"
        self.sub_b = self.src_dir / "AlbumB"
        self.sub_a.mkdir(parents=True)
        self.sub_b.mkdir(parents=True)
        self.work_dir = self.root / "preview"
        self.target_dir = self.root / "SortedMedia"

        # 2 sharp unique photos with identical filename in different subdirs (collision test)
        _make_sharp_image(self.sub_a / "trip.png", seed=1)
        _make_sharp_image(self.sub_b / "trip.png", seed=3)
        # 1 exact duplicate of AlbumA/trip.png
        shutil.copy2(self.sub_a / "trip.png", self.sub_b / "trip_copy.png")
        # 1 blurry / flat photo
        _make_blurry_image(self.sub_a / "blurry.png")
        # 1 video
        _make_video(self.sub_a / "vlog.mp4")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-B", str(CLI), *args], capture_output=True, text=True)

    def test_full_pipeline_scan_contact_plan_render_apply_undo(self) -> None:
        # 1) Scan
        p_scan = self._run(
            "scan",
            "--roots", str(self.src_dir),
            "--work-dir", str(self.work_dir),
            "--target-dir", str(self.target_dir),
        )
        self.assertEqual(p_scan.returncode, 0, p_scan.stdout + p_scan.stderr)
        scan_res = json.loads(p_scan.stdout)
        self.assertEqual(scan_res["stats"]["total_files"], 5)
        self.assertEqual(scan_res["stats"]["photos"], 4)
        self.assertEqual(scan_res["stats"]["videos"], 1)
        self.assertEqual(scan_res["stats"]["duplicates"], 1)
        self.assertEqual(scan_res["stats"]["blurry_or_low_quality"], 1)

        inv_path = Path(scan_res["inventory_path"])
        inv = json.loads(inv_path.read_text(encoding="utf-8"))

        # 2) Contact sheet
        sheets_dir = self.work_dir / "sheets"
        p_cs = self._run("contact-sheet", "--inventory", str(inv_path), "--out-dir", str(sheets_dir))
        self.assertEqual(p_cs.returncode, 0, p_cs.stdout + p_cs.stderr)
        cs_res = json.loads(p_cs.stdout)
        self.assertEqual(cs_res["sheet_count"], 1)
        self.assertTrue(Path(cs_res["sheets"][0]["sheet"]).is_file())

        # 3) Plan with visual labels
        assignments = {}
        for item in inv["items"]:
            if item["type"] == "video":
                assignments[item["id"]] = "日常记录"
            elif item["name"] == "trip.png":
                assignments[item["id"]] = "旅行风景"

        labels_path = self.work_dir / "labels.json"
        labels_path.write_text(
            json.dumps(
                {
                    "categories": [
                        {"name": "旅行风景", "group": "photo", "icon": "🏔️", "color": "#0d9488"},
                        {"name": "日常记录", "group": "video", "icon": "🎬", "color": "#7c3aed"},
                    ],
                    "assignments": assignments,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        p_plan = self._run(
            "plan",
            "--inventory", str(inv_path),
            "--labels", str(labels_path),
            "--target-dir", str(self.target_dir),
            "--out-dir", str(self.work_dir),
        )
        self.assertEqual(p_plan.returncode, 0, p_plan.stdout + p_plan.stderr)
        plan_res = json.loads(p_plan.stdout)
        self.assertEqual(plan_res["stats"]["duplicates"], 1)
        self.assertEqual(plan_res["stats"]["blurry"], 1)

        # 4) Render self-contained HTML showcase
        html_path = self.work_dir / "整理相册动画.html"
        p_ren = self._run(
            "render",
            "--data", plan_res["animation_data_path"],
            "--output", str(html_path),
            "--title", "测试相册整理",
        )
        self.assertEqual(p_ren.returncode, 0, p_ren.stdout + p_ren.stderr)
        self.assertTrue(html_path.is_file())
        html_text = html_path.read_text(encoding="utf-8")
        self.assertIn("测试相册整理", html_text)
        self.assertIn("旅行风景", html_text)
        self.assertIn("data:image/jpeg;base64,", html_text)

        # 5) Dry-run leaves all original files untouched
        p_dry = self._run("apply", "--plan", plan_res["plan_path"], "--dry-run")
        self.assertEqual(p_dry.returncode, 0)
        self.assertTrue((self.sub_a / "trip.png").is_file())
        self.assertTrue((self.sub_b / "trip.png").is_file())

        # 6) Apply moves files safely without overwriting filename collision
        p_app = self._run("apply", "--plan", plan_res["plan_path"])
        self.assertEqual(p_app.returncode, 0, p_app.stdout + p_app.stderr)
        app_res = json.loads(p_app.stdout)
        self.assertEqual(app_res["moved"], 5)
        self.assertFalse((self.sub_a / "trip.png").exists())
        self.assertFalse((self.sub_b / "trip.png").exists())
        travel_files = sorted((self.target_dir / "01_旅行风景").iterdir())
        self.assertEqual([f.name for f in travel_files], ["trip.png", "trip_1.png"])

        # 7) Undo restores every single file to exact original path
        p_undo = self._run("undo", "--manifest", app_res["manifest_path"])
        self.assertEqual(p_undo.returncode, 0, p_undo.stdout + p_undo.stderr)
        undo_res = json.loads(p_undo.stdout)
        self.assertEqual(undo_res["restored"], 5)
        self.assertEqual(undo_res["conflicts"], [])
        self.assertTrue((self.sub_a / "trip.png").is_file())
        self.assertTrue((self.sub_b / "trip.png").is_file())
        self.assertTrue((self.sub_b / "trip_copy.png").is_file())
        self.assertTrue((self.sub_a / "blurry.png").is_file())
        self.assertTrue((self.sub_a / "vlog.mp4").is_file())


if __name__ == "__main__":
    unittest.main()
