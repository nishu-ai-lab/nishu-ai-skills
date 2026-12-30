#!/usr/bin/env python3
"""End-to-end verification tests for yiming-video-clean skill."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CLI = SKILL_DIR / "scripts" / "video_clean.py"


def run(cmd: list[str], *, allow_codes: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode not in allow_codes:
        raise AssertionError(
            f"Unexpected exit {proc.returncode}: {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def make_dirty_video(path: Path) -> None:
    run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=24:duration=1.5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-metadata",
            "comment=AIGC trainedAlgorithmicMedia test",
            "-metadata",
            "encoder=Lavf61.0.0",
            str(path),
        ]
    )


def test_all() -> None:
    with tempfile.TemporaryDirectory(prefix="video_clean_test_") as tmp:
        root = Path(tmp)
        src = root / "sample.mp4"
        out = root / "sample_out.mp4"
        make_dirty_video(src)

        # 1. Check detects encoder/SEI/AIGC metadata (exit code 2)
        chk1 = run([sys.executable, str(CLI), "--check", "--json", str(src)], allow_codes=(2,))
        rep1 = json.loads(chk1.stdout)[0]
        assert rep1["clean"] is False
        assert rep1["aigc_hits"] or rep1["encoder_hits"] or rep1["sei_count"] > 0
        print("[PASS] 1. --check detected AIGC/encoder/SEI metadata")

        # 2. Clean with --verify-md5 verifies lossless pixel & audio identity
        cln = run([sys.executable, str(CLI), "--verify-md5", "--json", str(src), "-o", str(out)])
        res = json.loads(cln.stdout)[0]
        assert res["verified_clean"] is True
        assert res["md5_match"] is True
        assert out.is_file()
        print("[PASS] 2. Clean succeeded with 100% lossless decoded MD5 match")

        # 3. Re-check cleaned output returns exit code 0 and clean=True
        chk2 = run([sys.executable, str(CLI), "--check", "--json", str(out)], allow_codes=(0,))
        rep2 = json.loads(chk2.stdout)[0]
        assert rep2["clean"] is True
        assert rep2["sei_count"] == 0
        assert not rep2["aigc_hits"]
        assert not rep2["encoder_hits"]
        print("[PASS] 3. Re-check confirmed zero residual metadata/fingerprints")

    print("ALL VIDEO-CLEAN TESTS PASSED")


if __name__ == "__main__":
    test_all()
