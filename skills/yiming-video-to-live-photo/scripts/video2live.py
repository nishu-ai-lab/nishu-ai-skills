#!/usr/bin/env python3
"""Unified local Video -> Live Photo CLI (Apple .pvt + JPG/MOV & Android/Universal Motion Photo JPG).

Combines:
1) Apple native Live Photo packaging (JPG MakerNote + QuickTime MOV metadata + AirDrop-ready .pvt bundle + XHS/WeChat collage & presets)
2) Android / Google Motion Photo single-file dynamic JPG (*_MP.jpg) with byte-for-byte SHA-256 verification.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SWIFT_SRC = SCRIPT_DIR / "apple_livephoto_tool.swift"
SWIFT_BIN = SCRIPT_DIR / ".bin" / "apple_livephoto_tool"
MOTION_SCRIPT = SCRIPT_DIR / "motion_photo.mjs"

VIDEO_EXTS = {".mp4", ".mov", ".m4v"}

PVT_METADATA_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
\t<key>PFVideoComplementMetadataVersionKey</key>
\t<string>1</string>
</dict>
</plist>
"""

PRESETS: dict[str, dict[str, Any]] = {
    "raw": {"max_duration": None, "ratio": "keep", "suffix": "LIVE"},
    "xhs": {"max_duration": 5.0, "ratio": "keep", "suffix": "XHS_LIVE"},
    "xhs-34": {"max_duration": 5.0, "ratio": "3:4", "suffix": "XHS_34_LIVE"},
    "wechat": {"max_duration": 3.0, "ratio": "keep", "suffix": "WECHAT_LIVE"},
}


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        raise RuntimeError(f"Command failed ({' '.join(cmd[:3])}): {msg}")
    return proc


def ensure_apple_tool() -> Path:
    SWIFT_BIN.parent.mkdir(parents=True, exist_ok=True)
    if not SWIFT_BIN.exists() or SWIFT_BIN.stat().st_mtime < SWIFT_SRC.stat().st_mtime:
        run(["swiftc", "-O", str(SWIFT_SRC), "-o", str(SWIFT_BIN)])
    return SWIFT_BIN


def probe_video(path: Path) -> dict[str, Any]:
    proc = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,format_name:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of",
            "json",
            str(path),
        ]
    )
    data = json.loads(proc.stdout)
    duration = float(data.get("format", {}).get("duration") or 0.0)
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream or duration <= 0:
        raise RuntimeError(f"No valid video stream found in {path}")
    return {
        "duration": duration,
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "video_codec": v_stream.get("codec_name", ""),
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name", "") if a_stream else None,
    }


def build_vf_chain(ratio: str, speed: float) -> list[str]:
    filters: list[str] = []
    if speed != 1.0:
        filters.append(f"setpts=PTS/{speed:.6f}")
    if ratio == "3:4":
        filters.append(
            "scale=1080:1440:force_original_aspect_ratio=increase,crop=1080:1440,setsar=1"
        )
    elif ratio == "9:16":
        filters.append(
            "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
        )
    elif ratio == "1:1":
        filters.append(
            "scale=1080:1080:force_original_aspect_ratio=increase,crop=1080:1080,setsar=1"
        )
    elif ratio != "keep":
        raise ValueError(f"Unsupported ratio: {ratio}")
    # Ensure even dimensions for yuv420p H.264
    filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    return filters


def build_atempo_chain(speed: float) -> str:
    # ffmpeg atempo supports [0.5, 2.0] per stage
    parts: list[str] = []
    rem = speed
    while rem > 2.0:
        parts.append("atempo=2.0")
        rem /= 2.0
    while rem < 0.5:
        parts.append("atempo=0.5")
        rem /= 0.5
    parts.append(f"atempo={rem:.6f}")
    return ",".join(parts)


def prepare_clips(
    src: Path,
    tmp_dir: Path,
    *,
    start: float | None,
    duration: float | None,
    max_duration: float | None,
    speed: float,
    ratio: str,
    mute: bool,
    need_apple: bool,
    need_motion: bool,
) -> tuple[Path | None, Path | None, dict[str, Any]]:
    """Prepare compliant MOV (for Apple) and MP4 (for Motion Photo)."""
    info = probe_video(src)
    src_duration = info["duration"]
    eff_start = max(0.0, start or 0.0)
    avail = max(0.0, src_duration - eff_start)
    if avail <= 0.05:
        raise RuntimeError(f"Start time {eff_start}s exceeds video duration {src_duration:.2f}s")

    # Effective output duration target
    target_out_dur = duration
    if target_out_dur is None and max_duration is not None:
        projected = avail / speed
        if projected > max_duration + 0.05:
            target_out_dur = max_duration

    needs_transform = (
        eff_start > 0.0
        or target_out_dur is not None
        or abs(speed - 1.0) > 1e-4
        or ratio != "keep"
        or mute
    )

    vf = ",".join(build_vf_chain(ratio, speed))
    common_in: list[str] = ["ffmpeg", "-y"]
    if eff_start > 0:
        common_in += ["-ss", f"{eff_start:.6f}"]
    common_in += ["-i", str(src)]

    # If speed > 1 and target_out_dur is set, read enough source seconds
    read_dur_args: list[str] = []
    if target_out_dur is not None:
        read_dur_args = ["-t", f"{target_out_dur * speed:.6f}"]

    audio_args: list[str]
    if mute or not info["has_audio"]:
        audio_args = ["-an"]
    else:
        audio_args = ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"]
        if abs(speed - 1.0) > 1e-4:
            audio_args = ["-af", build_atempo_chain(speed)] + audio_args

    out_dur_args = ["-t", f"{target_out_dur:.6f}"] if target_out_dur is not None else []

    mov_path: Path | None = None
    mp4_path: Path | None = None

    if need_motion:
        if not needs_transform and src.suffix.lower() == ".mp4":
            # Preserve exact source MP4 bytes (android-live-photo guarantee)
            mp4_path = src
        else:
            mp4_path = tmp_dir / "prepared.mp4"
            cmd = (
                common_in
                + read_dur_args
                + [
                    "-vf",
                    vf,
                    "-c:v",
                    "libx264",
                    "-profile:v",
                    "high",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "18",
                    "-r",
                    "30",
                    "-movflags",
                    "+faststart",
                ]
                + audio_args
                + out_dur_args
                + [str(mp4_path)]
            )
            run(cmd)

    if need_apple:
        mov_path = tmp_dir / "prepared.mov"
        if mp4_path is not None and mp4_path != src:
            # Fast lossless remux from already-compliant H.264/AAC MP4
            run(["ffmpeg", "-y", "-i", str(mp4_path), "-c", "copy", "-f", "mov", str(mov_path)])
        else:
            cmd = (
                common_in
                + read_dur_args
                + [
                    "-vf",
                    vf,
                    "-c:v",
                    "libx264",
                    "-profile:v",
                    "high",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "18",
                    "-r",
                    "30",
                ]
                + audio_args
                + out_dur_args
                + ["-f", "mov", str(mov_path)]
            )
            run(cmd)

    final_info = probe_video(mov_path or mp4_path or src)
    return mov_path, mp4_path, final_info


def extract_cover_jpg(
    video_path: Path,
    cover_out: Path,
    *,
    cover_at: float | None,
    cover_image: Path | None,
    ratio: str,
) -> float:
    info = probe_video(video_path)
    duration = info["duration"]
    eff_cover_at = max(0.0, min(cover_at if cover_at is not None else duration / 2.0, max(0.0, duration - 0.001)))

    if cover_image is not None:
        vf_parts: list[str] = []
        if ratio == "3:4":
            vf_parts.append("scale=1080:1440:force_original_aspect_ratio=increase,crop=1080:1440,setsar=1")
        elif ratio == "9:16":
            vf_parts.append("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1")
        elif ratio == "1:1":
            vf_parts.append("scale=1080:1080:force_original_aspect_ratio=increase,crop=1080:1080,setsar=1")
        cmd = ["ffmpeg", "-y", "-i", str(cover_image)]
        if vf_parts:
            cmd += ["-vf", ",".join(vf_parts)]
        cmd += ["-frames:v", "1", "-q:v", "2", "-update", "1", str(cover_out)]
        run(cmd)
    else:
        run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{eff_cover_at:.6f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                "-update",
                "1",
                str(cover_out),
            ]
        )
    return eff_cover_at


def package_apple_live(
    raw_jpg: Path,
    raw_mov: Path,
    output_dir: Path,
    base_name: str,
    still_time_sec: float,
) -> dict[str, Any]:
    tool = ensure_apple_tool()
    asset_id = str(uuid.uuid4()).upper()

    live_jpg = output_dir / f"{base_name}.JPG"
    live_mov = output_dir / f"{base_name}.MOV"
    pvt_dir = output_dir / f"{base_name}.pvt"

    run([str(tool), "write-jpg", str(raw_jpg), str(live_jpg), asset_id])
    run([str(tool), "write-mov", str(raw_mov), str(live_mov), asset_id, "--still-time-sec", f"{still_time_sec:.6f}"])

    verify_proc = run([str(tool), "verify", str(live_jpg), str(live_mov)])
    verify_data = json.loads(verify_proc.stdout)
    if not verify_data.get("valid"):
        raise RuntimeError(f"Apple Live Photo verification failed: {verify_data}")

    if pvt_dir.exists():
        shutil.rmtree(pvt_dir)
    pvt_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(live_jpg, pvt_dir / live_jpg.name)
    shutil.copy2(live_mov, pvt_dir / live_mov.name)
    (pvt_dir / "metadata.plist").write_text(PVT_METADATA_PLIST, encoding="utf-8")

    # Also verify inside .pvt bundle
    pvt_verify = json.loads(run([str(tool), "verify", str(pvt_dir / live_jpg.name), str(pvt_dir / live_mov.name)]).stdout)
    if not pvt_verify.get("valid"):
        raise RuntimeError(f".pvt bundle verification failed: {pvt_verify}")

    return {
        "asset_id": asset_id,
        "jpg": str(live_jpg),
        "mov": str(live_mov),
        "pvt": str(pvt_dir),
        "validation": "passed",
        "checks": pvt_verify,
    }


def package_motion_photo(
    mp4_path: Path,
    output_dir: Path,
    base_name: str,
    *,
    cover_at: float | None,
    cover_image: Path | None,
) -> dict[str, Any]:
    out_jpg = output_dir / f"{base_name}_MP.jpg"
    cmd = ["node", str(MOTION_SCRIPT), "--input", str(mp4_path), "--output", str(out_jpg)]
    if cover_at is not None:
        cmd += ["--cover-at", f"{cover_at:.6f}"]
    if cover_image is not None:
        cmd += ["--cover-image", str(cover_image)]
    proc = run(cmd)
    return json.loads(proc.stdout)


def convert_one(
    src: Path,
    output_dir: Path,
    *,
    fmt: str,
    preset: str,
    start: float | None,
    duration: float | None,
    speed: float,
    ratio: str | None,
    cover_at: float | None,
    cover_image: Path | None,
    mute: bool,
    name_override: str | None = None,
) -> dict[str, Any]:
    preset_cfg = PRESETS[preset]
    eff_ratio = ratio or preset_cfg["ratio"]
    max_duration = preset_cfg["max_duration"]
    need_apple = fmt in ("apple", "both")
    need_motion = fmt in ("motion", "both")

    output_dir.mkdir(parents=True, exist_ok=True)
    stem = name_override or src.stem
    safe_stem = "".join(c if (c.isalnum() or c in "-_") else "_" for c in stem).strip("_") or "video"
    base_name = f"IMG_{safe_stem}_{preset_cfg['suffix']}"

    with tempfile.TemporaryDirectory(prefix="video2live_") as tmp:
        tmp_dir = Path(tmp)
        mov_path, mp4_path, final_info = prepare_clips(
            src,
            tmp_dir,
            start=start,
            duration=duration,
            max_duration=max_duration,
            speed=speed,
            ratio=eff_ratio,
            mute=mute,
            need_apple=need_apple,
            need_motion=need_motion,
        )

        result: dict[str, Any] = {
            "source": str(src),
            "preset": preset,
            "ratio": eff_ratio,
            "duration_sec": round(final_info["duration"], 3),
            "resolution": f"{final_info['width']}x{final_info['height']}",
            "has_audio": final_info["has_audio"],
        }

        if need_apple and mov_path is not None:
            raw_cover = tmp_dir / "cover.jpg"
            eff_cover_at = extract_cover_jpg(
                mov_path, raw_cover, cover_at=cover_at, cover_image=cover_image, ratio=eff_ratio
            )
            result["apple"] = package_apple_live(raw_cover, mov_path, output_dir, base_name, eff_cover_at)

        if need_motion and mp4_path is not None:
            # If user provided a custom cover image with ratio cropping, normalize cover first
            motion_cover = cover_image
            if cover_image is not None and eff_ratio != "keep":
                motion_cover = tmp_dir / "motion_cover.jpg"
                extract_cover_jpg(
                    mp4_path, motion_cover, cover_at=cover_at, cover_image=cover_image, ratio=eff_ratio
                )
            result["motion_photo"] = package_motion_photo(
                mp4_path,
                output_dir,
                base_name,
                cover_at=cover_at,
                cover_image=motion_cover,
            )

    return result


def build_collage_video(
    inputs: list[Path],
    out_mp4: Path,
    *,
    layout: str,
    duration: float,
    gap: int = 16,
    bg_color: str = "#FFFFFF",
    mute: bool = True,
) -> Path:
    """Compose 1-4 videos into a 1080x1440 (3:4) Xiaohongshu Live Photo collage."""
    n = len(inputs)
    if n < 1 or n > 4:
        raise ValueError("Collage supports 1 to 4 input videos.")

    if layout == "auto":
        layout = {1: "single", 2: "grid2v", 3: "stack3", 4: "grid4"}[n]

    W, H = 1080, 1440
    bg_hex = bg_color.lstrip("#")

    cmd: list[str] = ["-y"]
    for p in inputs:
        cmd += ["-stream_loop", "-1", "-i", str(p)]

    filters: list[str] = [f"color=c=0x{bg_hex}:s={W}x{H}:r=30:d={duration:.6f}[bg]"]

    def tile(idx: int, tw: int, th: int) -> str:
        return (
            f"[{idx}:v]trim=0:{duration:.6f},setpts=PTS-STARTPTS,"
            f"fps=30,scale={tw}:{th}:force_original_aspect_ratio=increase,"
            f"crop={tw}:{th},setsar=1[v{idx}]"
        )

    if layout == "single":
        filters.append(tile(0, W, H))
        filters.append("[bg][v0]overlay=0:0:shortest=1[outv]")
    elif layout == "grid2v":
        # Top + bottom 2-grid
        if n < 2:
            raise ValueError("grid2v requires 2 videos")
        tw = W - 2 * gap
        th = (H - 3 * gap) // 2
        filters += [tile(0, tw, th), tile(1, tw, th)]
        filters.append(f"[bg][v0]overlay={gap}:{gap}[t0]")
        filters.append(f"[t0][v1]overlay={gap}:{gap * 2 + th}:shortest=1[outv]")
    elif layout == "grid2h":
        # Left + right 2-grid
        if n < 2:
            raise ValueError("grid2h requires 2 videos")
        tw = (W - 3 * gap) // 2
        th = H - 2 * gap
        filters += [tile(0, tw, th), tile(1, tw, th)]
        filters.append(f"[bg][v0]overlay={gap}:{gap}[t0]")
        filters.append(f"[t0][v1]overlay={gap * 2 + tw}:{gap}:shortest=1[outv]")
    elif layout == "stack3":
        # Classic Xiaohongshu triple vertical stack (三连实况拼图)
        if n < 3:
            raise ValueError("stack3 requires 3 videos")
        tw = W - 2 * gap
        th = (H - 4 * gap) // 3
        filters += [tile(0, tw, th), tile(1, tw, th), tile(2, tw, th)]
        filters.append(f"[bg][v0]overlay={gap}:{gap}[t0]")
        filters.append(f"[t0][v1]overlay={gap}:{gap * 2 + th}[t1]")
        filters.append(f"[t1][v2]overlay={gap}:{gap * 3 + th * 2}:shortest=1[outv]")
    elif layout == "triptych":
        # Left big + right 2 stacked
        if n < 3:
            raise ValueError("triptych requires 3 videos")
        lw = (W - 3 * gap) // 2
        lh = H - 2 * gap
        rw = W - 3 * gap - lw
        rh = (H - 3 * gap) // 2
        filters += [tile(0, lw, lh), tile(1, rw, rh), tile(2, rw, rh)]
        filters.append(f"[bg][v0]overlay={gap}:{gap}[t0]")
        filters.append(f"[t0][v1]overlay={gap * 2 + lw}:{gap}[t1]")
        filters.append(f"[t1][v2]overlay={gap * 2 + lw}:{gap * 2 + rh}:shortest=1[outv]")
    elif layout == "grid4":
        if n < 4:
            raise ValueError("grid4 requires 4 videos")
        tw = (W - 3 * gap) // 2
        th = (H - 3 * gap) // 2
        filters += [tile(i, tw, th) for i in range(4)]
        filters.append(f"[bg][v0]overlay={gap}:{gap}[t0]")
        filters.append(f"[t0][v1]overlay={gap * 2 + tw}:{gap}[t1]")
        filters.append(f"[t1][v2]overlay={gap}:{gap * 2 + th}[t2]")
        filters.append(f"[t2][v3]overlay={gap * 2 + tw}:{gap * 2 + th}:shortest=1[outv]")
    else:
        raise ValueError(f"Unsupported layout: {layout}")

    cmd += [
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[outv]",
        "-t",
        f"{duration:.6f}",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        "-r",
        "30",
        "-movflags",
        "+faststart",
    ]
    if mute:
        cmd += ["-an"]
    else:
        # Keep first clip's audio if present
        info0 = probe_video(inputs[0])
        if info0["has_audio"]:
            cmd += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "128k", "-shortest"]
        else:
            cmd += ["-an"]
    cmd.append(str(out_mp4))
    run(["ffmpeg"] + cmd)
    return out_mp4


def cmd_convert(args: argparse.Namespace) -> None:
    inp = Path(args.input).expanduser().resolve()
    out_dir = Path(args.output).expanduser().resolve()
    cover_img = Path(args.cover_image).expanduser().resolve() if args.cover_image else None

    if not inp.exists():
        raise SystemExit(f"Input not found: {inp}")
    if cover_img is not None and not cover_img.exists():
        raise SystemExit(f"Cover image not found: {cover_img}")

    files: list[Path]
    if inp.is_dir():
        files = sorted(p for p in inp.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS)
        if not files:
            raise SystemExit(f"No video files ({', '.join(sorted(VIDEO_EXTS))}) found in {inp}")
    else:
        files = [inp]

    results = []
    for f in files:
        res = convert_one(
            f,
            out_dir,
            fmt=args.format,
            preset=args.preset,
            start=args.start,
            duration=args.duration,
            speed=args.speed,
            ratio=args.ratio,
            cover_at=args.cover_at,
            cover_image=cover_img if len(files) == 1 else None,
            mute=args.mute,
            name_override=args.name if len(files) == 1 else None,
        )
        results.append(res)

    summary = {"count": len(results), "output_dir": str(out_dir), "items": results}
    manifest_path = out_dir / "livephoto_manifest.json"
    manifest_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def cmd_collage(args: argparse.Namespace) -> None:
    inputs = [Path(p).expanduser().resolve() for p in args.inputs]
    for p in inputs:
        if not p.exists():
            raise SystemExit(f"Input not found: {p}")

    out_dir = Path(args.output).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    preset_cfg = PRESETS[args.preset]
    dur = args.duration or preset_cfg["max_duration"] or 5.0

    with tempfile.TemporaryDirectory(prefix="video2live_collage_") as tmp:
        collage_mp4 = Path(tmp) / "collage.mp4"
        build_collage_video(
            inputs,
            collage_mp4,
            layout=args.layout,
            duration=dur,
            gap=args.gap,
            bg_color=args.bg,
            mute=not args.keep_audio,
        )
        res = convert_one(
            collage_mp4,
            out_dir,
            fmt=args.format,
            preset="raw",
            start=None,
            duration=None,
            speed=1.0,
            ratio="keep",
            cover_at=args.cover_at,
            cover_image=Path(args.cover_image).expanduser().resolve() if args.cover_image else None,
            mute=not args.keep_audio,
            name_override=args.name or f"collage_{len(inputs)}grid",
        )
        res["collage_layout"] = args.layout
        res["collage_sources"] = [str(p) for p in inputs]

    manifest_path = out_dir / "livephoto_manifest.json"
    manifest_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video2live",
        description="Convert local video(s) to Apple Live Photo (.pvt + JPG/MOV) and Android/Universal Motion Photo (*_MP.jpg).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_conv = sub.add_parser("convert", help="Convert a video file or folder of videos to Live Photo(s).")
    p_conv.add_argument("input", help="Input video file (.mp4/.mov/.m4v) or folder.")
    p_conv.add_argument("-o", "--output", required=True, help="Output directory.")
    p_conv.add_argument(
        "--format",
        choices=["both", "apple", "motion"],
        default="both",
        help="Output format: both (default), apple (.pvt + JPG/MOV), or motion (*_MP.jpg).",
    )
    p_conv.add_argument(
        "--preset",
        choices=list(PRESETS.keys()),
        default="raw",
        help="Platform preset: raw (keep duration/ratio), xhs (<=5s), xhs-34 (<=5s, 3:4), wechat (<=3s).",
    )
    p_conv.add_argument("--start", type=float, default=None, help="Start timestamp in seconds.")
    p_conv.add_argument("--duration", type=float, default=None, help="Output clip duration in seconds.")
    p_conv.add_argument("--speed", type=float, default=1.0, help="Playback speed multiplier (e.g. 2.0 for 2x).")
    p_conv.add_argument(
        "--ratio",
        choices=["keep", "3:4", "9:16", "1:1"],
        default=None,
        help="Override aspect ratio crop.",
    )
    p_conv.add_argument("--cover-at", type=float, default=None, help="Cover frame timestamp in seconds (default: midpoint).")
    p_conv.add_argument("--cover-image", default=None, help="Custom cover image path (PNG/JPG/WEBP).")
    p_conv.add_argument("--mute", action="store_true", help="Strip audio track.")
    p_conv.add_argument("--name", default=None, help="Custom output base name (single file only).")
    p_conv.set_defaults(func=cmd_convert)

    p_col = sub.add_parser("collage", help="Compose 1-4 videos into a 3:4 Xiaohongshu Live Photo collage.")
    p_col.add_argument("inputs", nargs="+", help="1 to 4 input video files.")
    p_col.add_argument("-o", "--output", required=True, help="Output directory.")
    p_col.add_argument(
        "--layout",
        choices=["auto", "single", "grid2v", "grid2h", "stack3", "triptych", "grid4"],
        default="auto",
        help="Collage layout (default: auto by clip count).",
    )
    p_col.add_argument(
        "--format",
        choices=["both", "apple", "motion"],
        default="both",
        help="Output format (default: both).",
    )
    p_col.add_argument("--preset", choices=["xhs", "wechat"], default="xhs", help="Duration preset (xhs=5s, wechat=3s).")
    p_col.add_argument("--duration", type=float, default=None, help="Explicit output duration in seconds.")
    p_col.add_argument("--gap", type=int, default=16, help="Grid border/gap pixels (default: 16).")
    p_col.add_argument("--bg", default="#FFFFFF", help="Background hex color (default: #FFFFFF).")
    p_col.add_argument("--cover-at", type=float, default=None, help="Cover frame timestamp in seconds.")
    p_col.add_argument("--cover-image", default=None, help="Custom cover image path.")
    p_col.add_argument("--keep-audio", action="store_true", help="Keep first clip's audio (default: muted for collage).")
    p_col.add_argument("--name", default=None, help="Custom output base name.")
    p_col.set_defaults(func=cmd_collage)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
