#!/usr/bin/env python3
"""End-to-end verification tests for yiming-video-to-live-photo skill."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CLI = SKILL_DIR / "scripts" / "video2live.py"


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(
            f"Command failed: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def make_sample_video(path: Path, *, duration: float = 3.0, color: str = "royalblue", with_audio: bool = True) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=720x960:rate=30:duration={duration}",
    ]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
    cmd += [
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]
    if with_audio:
        cmd += ["-c:a", "aac", "-b:a", "128k"]
    cmd.append(str(path))
    run(cmd)


def make_sample_cover(path: Path) -> None:
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=orange:s=720x960", "-frames:v", "1", str(path)])


def test_all() -> None:
    with tempfile.TemporaryDirectory(prefix="v2l_test_") as tmp:
        root = Path(tmp)
        v1 = root / "clip_audio.mp4"
        v2 = root / "clip_silent.mp4"
        v3 = root / "clip_long.mp4"
        cover = root / "custom_cover.png"

        make_sample_video(v1, duration=3.0, with_audio=True)
        make_sample_video(v2, duration=2.5, with_audio=False)
        make_sample_video(v3, duration=8.0, with_audio=True)
        make_sample_cover(cover)

        # 1. Single MP4 -> both formats (raw, preserves audio + exact MP4 bytes)
        out1 = root / "out_single"
        res1 = json.loads(run([sys.executable, str(CLI), "convert", str(v1), "-o", str(out1)]).stdout)
        item1 = res1["items"][0]
        assert item1["has_audio"] is True
        assert item1["apple"]["validation"] == "passed"
        assert item1["apple"]["checks"]["ids_match"] is True
        assert item1["apple"]["checks"]["has_audio_track"] is True
        assert item1["apple"]["checks"]["has_still_image_time_track"] is True
        assert (Path(item1["apple"]["pvt"]) / "metadata.plist").exists()
        assert item1["motion_photo"]["validation"] == "passed"
        assert item1["motion_photo"]["checks"]["exactVideoCopy"] is True
        assert item1["motion_photo"]["embedded_video_bytes"] == v1.stat().st_size
        print("[PASS] 1. Single MP4 -> Apple .pvt (with audio) + exact-byte Motion Photo JPG")

        # 2. Long video -> XHS 3:4 preset + 2x speed + custom cover
        out2 = root / "out_xhs"
        res2 = json.loads(
            run(
                [
                    sys.executable,
                    str(CLI),
                    "convert",
                    str(v3),
                    "-o",
                    str(out2),
                    "--preset",
                    "xhs-34",
                    "--speed",
                    "2.0",
                    "--cover-image",
                    str(cover),
                ]
            ).stdout
        )
        item2 = res2["items"][0]
        assert item2["resolution"] == "1080x1440"
        assert 3.5 <= item2["duration_sec"] <= 4.5
        assert item2["apple"]["validation"] == "passed"
        assert item2["motion_photo"]["validation"] == "passed"
        print("[PASS] 2. Long video -> XHS 3:4 + 2x speed + custom cover")

        # 3. Triple collage -> 1080x1440 XHS Live Photo (both formats)
        out3 = root / "out_collage"
        res3 = json.loads(
            run(
                [
                    sys.executable,
                    str(CLI),
                    "collage",
                    str(v1),
                    str(v2),
                    str(v3),
                    "-o",
                    str(out3),
                    "--layout",
                    "stack3",
                    "--preset",
                    "wechat",
                ]
            ).stdout
        )
        assert res3["resolution"] == "1080x1440"
        assert 2.8 <= res3["duration_sec"] <= 3.2
        assert res3["apple"]["validation"] == "passed"
        assert res3["motion_photo"]["validation"] == "passed"
        print("[PASS] 3. Triple stack3 collage -> 3s 1080x1440 Apple .pvt + Motion Photo JPG")

        # 4. Batch folder conversion
        batch_in = root / "batch_in"
        batch_in.mkdir()
        (batch_in / "a.mp4").write_bytes(v1.read_bytes())
        (batch_in / "b.mp4").write_bytes(v2.read_bytes())
        out4 = root / "out_batch"
        res4 = json.loads(
            run([sys.executable, str(CLI), "convert", str(batch_in), "-o", str(out4), "--preset", "xhs"]).stdout
        )
        assert res4["count"] == 2
        assert all(i["apple"]["validation"] == "passed" and i["motion_photo"]["validation"] == "passed" for i in res4["items"])
        assert (out4 / "livephoto_manifest.json").exists()
        print("[PASS] 4. Batch directory conversion (2 videos -> both formats + manifest)")

    print("ALL TESTS PASSED")


if __name__ == "__main__":
    test_all()
