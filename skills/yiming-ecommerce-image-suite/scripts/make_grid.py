#!/usr/bin/env python3
"""Combine multiple product images into a clean grid.

Example:
  python3 make_grid.py front.png side.png back.png detail.png --cols 2 --cell 800 --gap 16 --out out/grid.png

Requires: pillow
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("缺少依赖，请先安装：pip install pillow")


def make_grid(
    images: list[str],
    cols: int = 3,
    cell: int = 800,
    gap: int = 16,
    bg: str = "#FFFFFF",
    out: str = "grid.png",
) -> tuple[str, tuple[int, int]]:
    if not images:
        raise ValueError("至少需要传入一张图片")
    if cols <= 0 or cell <= 0 or gap < 0:
        raise ValueError("cols 与 cell 必须为正整数，gap 不可为负")

    rows = math.ceil(len(images) / cols)
    width = cols * cell + (cols + 1) * gap
    height = rows * cell + (rows + 1) * gap
    canvas = Image.new("RGB", (width, height), bg)

    for idx, p in enumerate(images):
        with Image.open(p) as raw:
            im = ImageOps.fit(raw.convert("RGB"), (cell, cell), Image.LANCZOS)
        r, c = divmod(idx, cols)
        canvas.paste(im, (gap + c * (cell + gap), gap + r * (cell + gap)))

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_kwargs = {"quality": 92, "optimize": True} if out_path.suffix.lower() in {".jpg", ".jpeg", ".webp"} else {}
    canvas.save(out_path, **save_kwargs)
    return str(out_path), (width, height)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("images", nargs="+", help="要拼合的图片路径列表")
    ap.add_argument("--cols", type=int, default=3, help="每行列数，默认 3")
    ap.add_argument("--cell", type=int, default=800, help="单格边长像素，默认 800")
    ap.add_argument("--gap", type=int, default=16, help="格子间距像素，默认 16")
    ap.add_argument("--bg", default="#FFFFFF", help="背景色，默认 #FFFFFF")
    ap.add_argument("--out", default="grid.png", help="输出文件路径")
    a = ap.parse_args()

    out_file, (w, h) = make_grid(a.images, cols=a.cols, cell=a.cell, gap=a.gap, bg=a.bg, out=a.out)
    print(f"{out_file} ({w}x{h})")


if __name__ == "__main__":
    main()
