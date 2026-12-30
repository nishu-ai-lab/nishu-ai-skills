#!/usr/bin/env python3
"""
video-clean: 无损清除短视频中的 C2PA、AIGC 元数据及编码器指纹（Lavf / Lavc / x264 / SEI），并自动复检。

用法：
  video-clean <视频.mp4>                  # 默认在同目录输出 <视频_clean.mp4>
  video-clean <视频1.mp4> <视频2.mp4>      # 批量清洗多个文件
  video-clean <目录/>                     # 批量清洗目录下全部 mp4/mov/m4v（跳过 *_clean.*）
  video-clean <视频.mp4> -o <输出路径>     # 指定输出文件或输出目录
  video-clean -i <视频.mp4 或 目录/>       # 验净后原地安全替换
  video-clean --check <视频.mp4 或 目录/>  # 仅体检，检查是否存在 C2PA / AIGC / 编码指纹
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
from typing import Any


VIDEO_EXTS = {".mp4", ".mov", ".m4v"}

C2PA_UUID = uuid.UUID("d8fec3d6-1b0e-483c-9297-5828877ec481").bytes
XMP_UUID = uuid.UUID("be7acfcb-97a9-42e8-9c71-999491e3afac").bytes

AIGC_KEYWORDS = [
    b"c2pa",
    b"jumb",
    b"jumd",
    b"aigc",
    b"contentproducer",
    b"produceid",
    b"contentpropagator",
    b"propagateid",
    b"reservedcode1",
    b"reservedcode2",
    b"digitalsourcetype",
    b"trainedalgorithmicmedia",
    b"claim_generator",
    b"contentauth",
    b"xmpmeta",
]

ENCODER_KEYWORDS = [
    b"lavf",
    b"lavc",
    b"x264",
    b"x265",
    b"ffmpeg",
]


def find_bin(name: str) -> str:
    local = Path.home() / ".local/bin" / name
    if local.is_file() and os.access(local, os.X_OK):
        return str(local)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"未找到必需命令: {name}")


FFMPEG = find_bin("ffmpeg")
FFPROBE = find_bin("ffprobe")


def probe_video(path: Path) -> dict[str, Any]:
    cmd = [
        FFPROBE,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe 读取失败 ({path.name}): {res.stderr.strip()}")
    return json.loads(res.stdout)


def extract_non_mdat_bytes(path: Path) -> tuple[bytes, list[str], int]:
    """流式扫描 MP4/MOV 容器，跳过 mdat 仅读取元数据区块，避免大视频占内存。"""
    total = path.stat().st_size
    chunks = bytearray()
    uuids: list[str] = []
    pos = 0
    with path.open("rb") as f:
        while pos + 8 <= total:
            f.seek(pos)
            header = f.read(8)
            if len(header) < 8:
                break
            size, btype = struct.unpack(">I4s", header)
            hdr = 8
            if size == 1:
                ext = f.read(8)
                if len(ext) < 8:
                    break
                size = struct.unpack(">Q", ext)[0]
                hdr = 16
            elif size == 0:
                size = total - pos
            if size < hdr or pos + size > total:
                f.seek(pos)
                chunks.extend(f.read(min(total - pos, 1024 * 1024)))
                break
            if btype == b"uuid" and size >= hdr + 16:
                f.seek(pos + hdr)
                uuids.append(str(uuid.UUID(bytes=f.read(16))))
            if btype != b"mdat":
                f.seek(pos)
                chunks.extend(f.read(size))
            pos += size
    return bytes(chunks), uuids, total


def count_sei_units(path: Path, codec_name: str) -> tuple[int, list[str], bytes]:
    """统计视频流里的 SEI NAL 单元数量、摘要文本及合并后的 SEI 原始字节。"""
    if codec_name == "h264":
        bsf = "h264_mp4toannexb"
        fmt = "h264"
    elif codec_name in ("hevc", "h265"):
        bsf = "hevc_mp4toannexb"
        fmt = "hevc"
    else:
        return 0, [], b""

    cmd = [
        FFMPEG,
        "-v",
        "error",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-c:v",
        "copy",
        "-bsf:v",
        bsf,
        "-f",
        fmt,
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        return 0, [], b""

    nals = re.split(rb"\x00\x00(?:\x00)?\x01", res.stdout)
    sei_count = 0
    samples: list[str] = []
    sei_blob = bytearray()
    for nal in nals:
        if not nal:
            continue
        if codec_name == "h264":
            is_sei = (nal[0] & 0x1F) == 6
        else:
            is_sei = ((nal[0] >> 1) & 0x3F) in (39, 40)
        if is_sei:
            sei_count += 1
            sei_blob.extend(nal)
            if len(samples) < 3:
                ascii_parts = re.findall(rb"[ -~]{4,}", nal)
                preview = " ".join(p.decode("ascii", errors="ignore") for p in ascii_parts)[:120]
                samples.append(preview or f"binary({len(nal)}B)")
    return sei_count, samples, bytes(sei_blob)


def inspect_video(path: Path) -> dict[str, Any]:
    info = probe_video(path)
    streams = info.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream:
        raise RuntimeError(f"未找到视频轨: {path}")

    codec_name = str(v_stream.get("codec_name", ""))
    non_mdat, uuids, file_size = extract_non_mdat_bytes(path)
    sei_count, sei_samples, sei_blob = count_sei_units(path, codec_name)

    scan_low = (non_mdat + b"\x00" + sei_blob).lower()

    has_c2pa = (C2PA_UUID in non_mdat) or (C2PA_UUID in sei_blob) or (
        "d8fec3d6-1b0e-483c-9297-5828877ec481" in uuids
    )
    has_xmp = (XMP_UUID in non_mdat) or ("be7acfcb-97a9-42e8-9c71-999491e3afac" in uuids)

    aigc_hits = [kw.decode() for kw in AIGC_KEYWORDS if kw in scan_low]
    encoder_hits = [kw.decode() for kw in ENCODER_KEYWORDS if kw in scan_low]

    fmt_tags = info.get("format", {}).get("tags", {}) or {}
    v_tags = v_stream.get("tags", {}) or {}
    extra_fmt_tags = {
        k: v
        for k, v in fmt_tags.items()
        if k.lower() not in {"major_brand", "minor_version", "compatible_brands"}
    }
    extra_v_tags = {
        k: v
        for k, v in v_tags.items()
        if k.lower() not in {"language", "handler_name", "vendor_id"}
    }

    clean = (
        not has_c2pa
        and not has_xmp
        and not aigc_hits
        and not encoder_hits
        and sei_count == 0
        and not extra_fmt_tags
        and not extra_v_tags
    )

    return {
        "file": str(path),
        "clean": clean,
        "codec": codec_name,
        "width": v_stream.get("width"),
        "height": v_stream.get("height"),
        "nb_frames": v_stream.get("nb_frames"),
        "has_audio": a_stream is not None,
        "duration": info.get("format", {}).get("duration"),
        "size_bytes": file_size,
        "has_c2pa": has_c2pa,
        "has_xmp": has_xmp,
        "aigc_hits": aigc_hits,
        "encoder_hits": encoder_hits,
        "sei_count": sei_count,
        "sei_samples": sei_samples,
        "extra_format_tags": extra_fmt_tags,
        "extra_video_tags": extra_v_tags,
    }


def compute_decoded_md5(path: Path) -> str:
    cmd = [FFMPEG, "-v", "error", "-i", str(path), "-f", "md5", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"解码校验失败 ({path.name}): {res.stderr.strip()}")
    return res.stdout.strip()


def clean_single_video(
    src: Path,
    dst: Path,
    in_place: bool = False,
    verify_md5: bool = False,
) -> dict[str, Any]:
    before = inspect_video(src)
    codec = before["codec"]

    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.stem}.clean.", suffix=dst.suffix, dir=str(dst.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        cmd = [
            FFMPEG,
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
            "-map",
            "0:v",
            "-map",
            "0:a?",
            "-c",
            "copy",
        ]
        if codec == "h264":
            cmd += ["-bsf:v", "filter_units=remove_types=6"]
        elif codec in ("hevc", "h265"):
            cmd += ["-bsf:v", "filter_units=remove_types=39|40"]

        cmd += [
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-fflags",
            "+bitexact",
            "-flags:v",
            "+bitexact",
            "-flags:a",
            "+bitexact",
            "-movflags",
            "+faststart",
            str(tmp_path),
        ]

        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg 清洗失败: {res.stderr.strip()}")

        after = inspect_video(tmp_path)

        # 结构一致性核验
        if (
            after["width"] != before["width"]
            or after["height"] != before["height"]
            or after["nb_frames"] != before["nb_frames"]
            or after["has_audio"] != before["has_audio"]
        ):
            raise RuntimeError(
                f"输出流参数与原文件不一致: before=({before['width']}x{before['height']}, frames={before['nb_frames']}, audio={before['has_audio']}) "
                f"after=({after['width']}x{after['height']}, frames={after['nb_frames']}, audio={after['has_audio']})"
            )

        md5_match = None
        if verify_md5:
            src_md5 = compute_decoded_md5(src)
            dst_md5 = compute_decoded_md5(tmp_path)
            md5_match = src_md5 == dst_md5
            if not md5_match:
                raise RuntimeError(f"无损解码 MD5 不一致: src={src_md5}, dst={dst_md5}")

        if not after["clean"]:
            raise RuntimeError(
                f"复检仍有残留标识: c2pa={after['has_c2pa']}, xmp={after['has_xmp']}, "
                f"aigc={after['aigc_hits']}, encoder={after['encoder_hits']}, sei={after['sei_count']}, "
                f"tags={after['extra_format_tags']}/{after['extra_video_tags']}"
            )

        os.replace(tmp_path, dst)
        after["file"] = str(dst)
        return {
            "source": str(src),
            "output": str(dst),
            "in_place": in_place,
            "verified_clean": True,
            "md5_match": md5_match,
            "removed": {
                "c2pa": before["has_c2pa"],
                "xmp": before["has_xmp"],
                "aigc_hits": before["aigc_hits"],
                "encoder_hits": before["encoder_hits"],
                "sei_count": before["sei_count"],
                "extra_format_tags": before["extra_format_tags"],
                "extra_video_tags": before["extra_video_tags"],
            },
            "after": after,
        }
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def collect_targets(inputs: list[str], recursive: bool, include_clean: bool) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw).expanduser().resolve()
        if not p.exists():
            raise FileNotFoundError(f"找不到路径: {raw}")
        if p.is_file():
            if p not in seen:
                seen.add(p)
                files.append(p)
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.glob("*")
            for child in sorted(iterator):
                if not child.is_file():
                    continue
                if child.suffix.lower() not in VIDEO_EXTS:
                    continue
                if not include_clean and child.stem.endswith("_clean"):
                    continue
                if child not in seen:
                    seen.add(child)
                    files.append(child)
    return files


def resolve_output_path(src: Path, output_arg: str | None, in_place: bool, batch: bool) -> Path:
    if in_place:
        return src
    if output_arg:
        out = Path(output_arg).expanduser().resolve()
        if batch or out.is_dir() or output_arg.endswith(os.sep):
            return out / src.name
        return out
    stem = src.stem[:-6] if src.stem.endswith("_clean") else src.stem
    return src.with_name(f"{stem}_clean{src.suffix}")


def format_issues(rep: dict[str, Any]) -> str:
    issues: list[str] = []
    if rep["has_c2pa"]:
        issues.append("C2PA")
    if rep["has_xmp"]:
        issues.append("XMP")
    if rep["aigc_hits"]:
        issues.append(f"AIGC({','.join(rep['aigc_hits'])})")
    if rep["encoder_hits"]:
        issues.append(f"编码器({','.join(rep['encoder_hits'])})")
    if rep["sei_count"]:
        issues.append(f"SEI×{rep['sei_count']}")
    if rep["extra_format_tags"]:
        issues.append(f"容器标签({','.join(rep['extra_format_tags'].keys())})")
    if rep["extra_video_tags"]:
        issues.append(f"视频标签({','.join(rep['extra_video_tags'].keys())})")
    return "、".join(issues) if issues else "无"


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="video-clean",
        description="无损清除短视频中的 C2PA、AIGC 隐形元数据与编码器指纹（Lavf / Lavc / x264 / SEI），并自动复检。",
    )
    parser.add_argument("inputs", nargs="+", help="视频文件或包含视频的目录")
    parser.add_argument("-o", "--output", help="指定输出文件（单文件）或输出目录（批量）")
    parser.add_argument("-i", "--in-place", action="store_true", help="验净后原地安全替换原文件")
    parser.add_argument("-c", "--check", action="store_true", help="只体检不修改（0=干净，2=有标识或编码指纹）")
    parser.add_argument("-r", "--recursive", action="store_true", help="目录模式下递归扫描子目录")
    parser.add_argument("--verify-md5", action="store_true", help="清洗后额外做逐帧像素与音频 MD5 一致性校验")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    args = parser.parse_args()

    if args.in_place and args.output:
        print("错误：-i/--in-place 与 -o/--output 不能同时使用。", file=sys.stderr)
        return 1

    try:
        targets = collect_targets(args.inputs, recursive=args.recursive, include_clean=args.check)
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    if not targets:
        print("未找到可处理的视频文件（支持 .mp4 / .mov / .m4v）。", file=sys.stderr)
        return 1

    batch = len(targets) > 1 or any(Path(i).expanduser().is_dir() for i in args.inputs)
    if args.output and batch and Path(args.output).expanduser().is_file():
        print("错误：批量处理时 -o/--output 必须是目录路径。", file=sys.stderr)
        return 1

    results: list[dict[str, Any]] = []
    has_dirty = False
    has_error = False

    for src in targets:
        try:
            if args.check:
                rep = inspect_video(src)
                results.append(rep)
                if not rep["clean"]:
                    has_dirty = True
                if not args.json:
                    status = "干净" if rep["clean"] else f"发现残留：{format_issues(rep)}"
                    print(f"[{'OK' if rep['clean'] else 'DIRTY'}] {src.name} -> {status}")
            else:
                dst = resolve_output_path(src, args.output, args.in_place, batch)
                res = clean_single_video(src, dst, in_place=args.in_place, verify_md5=args.verify_md5)
                results.append(res)
                if not args.json:
                    removed_rep = {
                        "has_c2pa": res["removed"]["c2pa"],
                        "has_xmp": res["removed"]["xmp"],
                        "aigc_hits": res["removed"]["aigc_hits"],
                        "encoder_hits": res["removed"]["encoder_hits"],
                        "sei_count": res["removed"]["sei_count"],
                        "extra_format_tags": res["removed"]["extra_format_tags"],
                        "extra_video_tags": res["removed"]["extra_video_tags"],
                    }
                    cleared = format_issues(removed_rep)
                    md5_note = "，像素与音频MD5 100%一致" if res["md5_match"] else ""
                    print(f"[CLEAN] {src.name} -> {dst}（已清除：{cleared}{md5_note}，自动复检通过）")
        except Exception as exc:
            has_error = True
            results.append({"source": str(src), "error": str(exc)})
            if not args.json:
                print(f"[FAIL] {src.name} -> {exc}", file=sys.stderr)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))

    if has_error:
        return 1
    if args.check and has_dirty:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
