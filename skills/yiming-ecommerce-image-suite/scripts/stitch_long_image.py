#!/usr/bin/env python3
"""Stitch detail-page screens into one long image and export platform-compliant upload slices
with automatic file-size control for China's top 5 e-commerce platforms.

Supported --platform presets:
  taobao       width=750, slice=1500, max_kb=500   (淘宝/天猫无线详情)
  xiaohongshu  width=750, slice=1500, max_kb=2000  (小红书店铺详情，≤1546px, ≤2MB)
  douyin       width=750, slice=1500, max_kb=1000  (抖音小店详情，严守<2000px，建议≤1MB)
  kuaishou     width=750, slice=1500, max_kb=3000  (快手小店详情，≤3MB；后台另填纯文本参数)
  weixin       width=750, slice=1500, max_kb=3000  (微信小店/视频号详情，≤1500px，≤3MB)

Examples:
  python3 stitch_long_image.py --list-platforms
  python3 stitch_long_image.py s01.png s02.png s03.png --platform taobao --out out/taobao-detail.jpg
  python3 stitch_long_image.py s01.png s02.png --width 750 --slice 1500 --max-kb 500 --out out/detail.jpg

Requires: pillow
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path
import sys

try:
    from PIL import Image
except ImportError:
    sys.exit("缺少依赖，请先安装：pip install pillow")

PLATFORM_PRESETS: dict[str, dict] = {
    "taobao": {
        "label": "淘宝/天猫店铺",
        "width": 750,
        "slice": 1500,
        "max_kb": 500,
        "note": "手机端标准 750 宽，单张切片建议 ≤500KB 以保证秒开",
    },
    "xiaohongshu": {
        "label": "小红书店铺",
        "width": 750,
        "slice": 1500,
        "max_kb": 2000,
        "note": "单张宽 750–1242px、高 ≤1546px、≤2MB，不支持 GIF",
    },
    "douyin": {
        "label": "抖音小店（抖店）",
        "width": 750,
        "slice": 1500,
        "max_kb": 1000,
        "note": "单张边长严禁超 2000px，建议 ≤1MB（上限 5MB），最多 50 张",
    },
    "kuaishou": {
        "label": "快手小店",
        "width": 750,
        "slice": 1500,
        "max_kb": 3000,
        "note": "单张 ≤3MB；平台要求图文结合，基础参数与规格须在后台用纯文本填写",
    },
    "weixin": {
        "label": "微信小店（原视频号小店）",
        "width": 750,
        "slice": 1500,
        "max_kb": 3000,
        "note": "单张高建议 ≤1500px（不超 2000px）、≤3MB，前三屏优先放卖点与尺码",
    },
}


def save_jpeg_under_kb(im: Image.Image, dest: Path, max_kb: int | None, quality: int = 88) -> tuple[int, int]:
    """Save RGB image as JPEG, stepping down quality if max_kb is set and exceeded."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not max_kb or max_kb <= 0 or dest.suffix.lower() not in {".jpg", ".jpeg"}:
        save_kwargs = {"quality": quality, "optimize": True} if dest.suffix.lower() in {".jpg", ".jpeg", ".webp"} else {}
        im.save(dest, **save_kwargs)
        return dest.stat().st_size, quality

    limit_bytes = max_kb * 1024
    chosen_q = quality
    best_data: bytes | None = None
    for q in range(quality, 34, -5):
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=q, optimize=True)
        data = buf.getvalue()
        best_data = data
        chosen_q = q
        if len(data) <= limit_bytes:
            break
    assert best_data is not None
    dest.write_bytes(best_data)
    return len(best_data), chosen_q


def stitch(
    images: list[str],
    width: int = 750,
    slice_height: int = 1500,
    max_kb: int | None = None,
    out: str = "detail-750.jpg",
    sort_inputs: bool = False,
    quality: int = 88,
) -> tuple[str, tuple[int, int], list[tuple[str, int, int]]]:
    paths = sorted(images) if sort_inputs else list(images)
    if not paths:
        raise ValueError("至少需要传入一张图片")

    resized: list[Image.Image] = []
    for p in paths:
        with Image.open(p) as raw:
            im = raw.convert("RGB")
            new_h = max(1, round(im.height * width / im.width))
            resized.append(im.resize((width, new_h), Image.LANCZOS))

    total_h = sum(im.height for im in resized)
    long_img = Image.new("RGB", (width, total_h), "white")
    y = 0
    for im in resized:
        long_img.paste(im, (0, y))
        y += im.height

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_kwargs = {"quality": quality, "optimize": True} if out_path.suffix.lower() in {".jpg", ".jpeg", ".webp"} else {}
    long_img.save(out_path, **save_kwargs)

    slices: list[tuple[str, int, int]] = []
    if slice_height > 0:
        slice_dir = out_path.with_name(out_path.stem + "-slices")
        slice_dir.mkdir(parents=True, exist_ok=True)
        for idx, top in enumerate(range(0, total_h, slice_height), 1):
            sp = slice_dir / f"{idx:02d}.jpg"
            crop = long_img.crop((0, top, width, min(top + slice_height, total_h)))
            nbytes, used_q = save_jpeg_under_kb(crop, sp, max_kb=max_kb, quality=quality)
            slices.append((str(sp), nbytes, used_q))

    return str(out_path), (width, total_h), slices


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("images", nargs="*", help="按拼接顺序传入的各屏图片路径")
    ap.add_argument("--list-platforms", action="store_true", help="列出五大国内平台详情页预设参数")
    ap.add_argument("--platform", choices=sorted(PLATFORM_PRESETS), help="按国内平台自动套用宽度、切片高度与单张体积上限")
    ap.add_argument("--width", type=int, help="自定义宽度，默认 750")
    ap.add_argument("--slice", type=int, help="上传切片最大高度（0 表示不切片），默认 1500")
    ap.add_argument("--max-kb", type=int, help="单张切片最大体积（KB），超出时自动降质量压缩")
    ap.add_argument("--sort", action="store_true", help="按文件路径字母序排序后再拼接（默认保持传入顺序）")
    ap.add_argument("--quality", type=int, default=88, help="初始 JPEG 压缩质量，默认 88")
    ap.add_argument("--out", default="detail-750.jpg", help="输出长图路径")
    a = ap.parse_args()

    if a.list_platforms:
        for key, cfg in PLATFORM_PRESETS.items():
            print(f"{key:12s} {cfg['label']:16s} 宽={cfg['width']}px 切片={cfg['slice']}px 单张≤{cfg['max_kb']}KB | {cfg['note']}")
        return

    if not a.images:
        ap.error("请传入至少一张图片（或使用 --list-platforms 查看平台预设）")

    preset = PLATFORM_PRESETS[a.platform] if a.platform else None
    width = a.width if a.width is not None else (preset["width"] if preset else 750)
    slice_h = a.slice if a.slice is not None else (preset["slice"] if preset else 1500)
    max_kb = a.max_kb if a.max_kb is not None else (preset["max_kb"] if preset else None)

    out_file, (w, h), slices = stitch(
        a.images,
        width=width,
        slice_height=slice_h,
        max_kb=max_kb,
        out=a.out,
        sort_inputs=a.sort,
        quality=a.quality,
    )
    print(f"{out_file} ({w}x{h})")
    for sp, nbytes, used_q in slices:
        print(f"{sp} ({nbytes / 1024:.0f} KB, q={used_q})")


if __name__ == "__main__":
    main()
