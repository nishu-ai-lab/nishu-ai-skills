"""Lossless container operations. Input bytes are immutable."""

import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

from PIL import Image
from pillow_heif import register_heif_opener

register_heif_opener()
RUNTIME = Path(
    os.environ.get(
        "PNG_COPY_RUNTIME", Path.home() / ".local/share/png-lossless-copy/2.0.0"
    )
)
MAGIC = b"\x89PNG\r\n\x1a\n"
KEEP = set(
    b"IHDR PLTE IDAT IEND tRNS cHRM gAMA iCCP sBIT sRGB cICP mDCV cLLI pHYs sTER acTL fcTL fdAT".split()
)
ANIMATION = {b"acTL", b"fcTL", b"fdAT"}
FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "HEIF": "heic"}
MAX_PIXELS = 80_000_000
MAX_FRAMES = 256


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse(data):
    require(data.startswith(MAGIC), "PNG 文件头错误")
    parts = []
    pos = len(MAGIC)
    while pos + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + size + 12
        require(end <= len(data) and kind.isalpha(), f"PNG 块损坏，偏移 {pos}")
        crc = int.from_bytes(data[end - 4 : end], "big")
        require(zlib.crc32(data[pos + 4 : end - 4]) == crc, f"{kind!r} CRC 错误")
        parts.append((kind, data[pos:end]))
        pos = end
        if kind == b"IEND":
            require(size == 0, "IEND 长度异常")
            break
    kinds = [k for k, _ in parts]
    require(
        kinds
        and kinds[0] == b"IHDR"
        and len(parts[0][1]) == 25
        and kinds.count(b"IHDR") == 1
        and b"IDAT" in kinds
        and kinds[-1] == b"IEND",
        "PNG 头、图像数据或结尾不完整",
    )
    start = kinds.index(b"IDAT")
    require(
        all(k == b"IDAT" for k in kinds[start : start + kinds.count(b"IDAT")]),
        "IDAT 不连续",
    )
    return parts, data[pos:]


def png_info(parts, tail):
    width, height, depth, color = struct.unpack_from(">IIBB", parts[0][1], 8)
    kinds = [k for k, _ in parts]
    frames, loops, static_ok = 1, None, False
    if ANIMATION.intersection(kinds):
        acts = [b[8:-4] for k, b in parts if k == b"acTL"]
        controls = [b[8:-4] for k, b in parts if k == b"fcTL"]
        require(
            len(acts) == 1
            and len(acts[0]) == 8
            and kinds.index(b"acTL") < kinds.index(b"IDAT"),
            "APNG 控制块错误",
        )
        frames, loops = struct.unpack(">II", acts[0])
        require(
            frames == len(controls) and 0 < frames <= MAX_FRAMES, "APNG 帧数异常或过大"
        )
        seq = 0
        for k, b in parts:
            if k in (b"fcTL", b"fdAT"):
                require(
                    len(b) >= 16 and int.from_bytes(b[8:12], "big") == seq,
                    "APNG 帧序错误",
                )
                seq += 1
        for control in controls:
            require(len(control) == 26, "APNG 帧描述长度错误")
            _, w, h, x, y, _, _, dispose, blend = struct.unpack(">IIIIIHHBB", control)
            require(
                w
                and h
                and x + w <= width
                and y + h <= height
                and dispose <= 2
                and blend <= 1,
                "APNG 帧边界或混合方式错误",
            )
        static_ok = (
            frames == 1
            and b"fdAT" not in kinds
            and kinds.index(b"fcTL") < kinds.index(b"IDAT")
            and w == width
            and h == height
            and not x
            and not y
            and blend == 0
        )
    return {
        "width": width,
        "height": height,
        "depth": depth,
        "color_type": color,
        "apng": loops is not None,
        "animation_frames": frames,
        "loops": loops,
        "single_full_frame": static_ok,
        "trailing_bytes": len(tail),
        "tail_sha256": sha(tail) if tail else None,
        "caBX_count": kinds.count(b"caBX"),
        "chunks": sorted({k.decode() for k in kinds}),
    }


def chunk(kind, payload):
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload))
    )


def make_png(parts, info, orientation, color_space):
    require(
        not info["trailing_bytes"] or info["single_full_frame"],
        "静态或多帧 PNG 存在未知尾随数据，请单独核对",
    )
    keep = KEEP.copy()
    if info["single_full_frame"]:
        keep -= ANIMATION
    if info["color_type"] in (4, 6) or "tRNS" in info["chunks"]:
        keep.add(b"bKGD")
    require(not any(k[0] < 97 and k not in keep for k, _ in parts), "未知 PNG 关键块")
    result = bytearray(MAGIC)
    for kind, raw in parts:
        if kind == b"eXIf":
            exif = Image.Exif()
            if orientation is not None:
                exif[274] = orientation
            if color_space is not None:
                exif[34665] = {40961: color_space}
            if exif:
                result.extend(chunk(b"eXIf", exif.tobytes()[6:]))
        elif kind in keep:
            result.extend(raw)
    out = bytes(result)
    other, tail = parse(out)
    require(
        not tail and not any(k == b"caBX" for k, _ in other), "副本仍有凭证块或尾部数据"
    )
    require(
        [(k, b) for k, b in parts if k in keep]
        == [(k, b) for k, b in other if k in keep],
        "原始图像、颜色或动画数据发生变化",
    )
    return out


def run(cmd, data=None):
    proc = subprocess.run(cmd, check=False, input=data, capture_output=True, timeout=90)
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace")[:350] or "外部校验未通过")
    return proc


def exif_command():
    exe = RUNTIME / "package/bin/exiftool"
    if exe.is_file():
        return ["perl", str(exe), "-config", ""]
    require(shutil.which("exiftool"), "缺少 ExifTool，请检查独立运行环境")
    return ["exiftool", "-config", ""]


def tags(path):
    fields = (
        "ImageDataHash Orientation ColorSpace Rotation ColorPrimaries TransferCharacteristics "
        "MatrixCoefficients DigitalSourceType AIGC JUMDLabel Warning Error Mirror ImageWidth ImageHeight"
    )
    result = run(
        exif_command()
        + ["-j", "-G1", "-s", "-n", "-api", "ImageHashType=SHA256"]
        + ["-" + k for k in fields.split()]
        + [str(path)]
    )
    values = json.loads(result.stdout)[0]
    require(not values.get("ExifTool:Error"), str(values.get("ExifTool:Error")))
    return values


def render_tags(values):
    names = {
        "Orientation",
        "Rotation",
        "Mirror",
        "ColorSpace",
        "ColorPrimaries",
        "TransferCharacteristics",
        "MatrixCoefficients",
    }
    return {
        k: v
        for k, v in values.items()
        if k.split(":")[-1] in names and not k.startswith(("IFD1:", "Thumbnail:"))
    }


def make_other(source, dest, technical):
    # ExifTool edits the container. No fallback to a pixel encoder.
    args = ["-EXIF:all=", "-XMP:all=", "-IPTC:all=", "-JUMBF:all=", "-Comment="]
    for tag in ("IFD0:Orientation", "ExifIFD:ColorSpace"):
        if tag in technical:
            args.append(f"-{tag}#={int(technical[tag])}")
    proc = run(exif_command() + args + ["-o", str(dest), str(source)])
    require(
        dest.is_file() and not proc.stderr.strip(),
        proc.stderr.decode(errors="replace")[:300] or "未生成副本",
    )
    return dest.read_bytes()


def decoded(data):
    with Image.open(io.BytesIO(data)) as im:
        require(im.format in FORMATS, f"不支持的格式 {im.format}")
        count = getattr(im, "n_frames", 1)
        require(
            0 < count <= MAX_FRAMES and im.width * im.height * count <= MAX_PIXELS,
            "累计像素或帧数超过安全上限，未进行大规模解码",
        )
        fmt = im.format
        info = {
            "format": fmt,
            "width": im.width,
            "height": im.height,
            "frames": count,
            "icc_sha256": sha(im.info.get("icc_profile") or b""),
            "mode": im.mode,
            "bit_depth": im.info.get("bit_depth"),
        }
        digest = hashlib.sha256()
        for index in range(count):
            im.seek(index)
            im.load()
            digest.update(im.convert("RGBA").tobytes())
        info["decoded_sha256"] = digest.hexdigest()
    # Preserve 16-bit precision and check the raw default image separately.
    if fmt == "PNG":
        exe = shutil.which("ffmpeg") or str(Path.home() / ".local/bin/ffmpeg")
        cmd = [
            exe,
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-f",
            "image2pipe",
            "-c:v",
            "png",
            "-i",
            "pipe:0",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgba64le",
            "-c:v",
            "rawvideo",
            "-f",
            "hash",
            "-hash",
            "sha256",
            "pipe:1",
        ]
        result = run(cmd, data)
        m = re.fullmatch(rb"SHA256=([0-9a-f]{64})", result.stdout.strip())
        require(
            not result.stderr and m and m[1].decode() != sha(b""),
            "FFmpeg 单帧解码未通过",
        )
        info["rgba64_sha256"] = m[1].decode()
    return info
