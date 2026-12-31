#!/usr/bin/env python3
"""Stitch detail-page screens into one long image at a fixed width (Taobao/Tmall/PDD/Douyin: 750 px)
and optionally export upload slices.

Examples:
  python3 stitch_long_image.py s01.png s02.png s03.png --width 750 --slice 1546 --out out/detail-750.jpg
  python3 stitch_long_image.py screens/*.png --sort --slice 0 --out out/detail-full.jpg

Requires: pillow
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

try:
    from PIL import Image
except ImportError:
    sys.exit("缺少依赖，请先安装：pip install pillow")


def stitch(
    images: list[str],
    width: int = 750,
    slice_height: int = 1546,
    out: str = "detail-750.jpg",
    sort_inputs: bool = False,
    quality: int = 88,
) -> tuple[str, tuple[int, int], list[str]]:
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

    slices: list[str] = []
    if slice_height > 0:
        slice_dir = out_path.with_name(out_path.stem + "-slices")
        slice_dir.mkdir(parents=True, exist_ok=True)
        for idx, top in enumerate(range(0, total_h, slice_height), 1):
            sp = slice_dir / f"{idx:02d}.jpg"
            long_img.crop((0, top, width, min(top + slice_height, total_h))).save(
                sp, quality=quality, optimize=True
            )
            slices.append(str(sp))

    return str(out_path), (width, total_h), slices


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("images", nargs="+", help="按拼接顺序传入的各屏图片路径")
    ap.add_argument("--width", type=int, default=750, help="统一目标宽度，默认 750")
    ap.add_argument("--slice", type=int, default=1546, help="上传切片最大高度（0 表示不切片），默认 1546")
    ap.add_argument("--sort", action="store_true", help="按文件路径字母序排序后再拼接（默认保持传入顺序）")
    ap.add_argument("--quality", type=int, default=88, help="JPEG 压缩质量，默认 88")
    ap.add_argument("--out", default="detail-750.jpg", help="输出长图路径")
    a = ap.parse_args()

    out_file, (w, h), slices = stitch(
        a.images,
        width=a.width,
        slice_height=a.slice,
        out=a.out,
        sort_inputs=a.sort,
        quality=a.quality,
    )
    print(f"{out_file} ({w}x{h})")
    for sp in slices:
        print(sp)


if __name__ == "__main__":
    main()
