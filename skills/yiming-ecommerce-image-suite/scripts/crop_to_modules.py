#!/usr/bin/env python3
"""Resize and centre-crop an image to exact e-commerce platform / Amazon A+ module sizes.

Examples:
  python3 crop_to_modules.py --list
  python3 crop_to_modules.py raw.png --preset aplus-header --out out/header.jpg
  python3 crop_to_modules.py raw.png --preset xhs-cover --out out/xhs-3x4.jpg
  python3 crop_to_modules.py raw.png --size 1464x600 --out out/custom.jpg

Requires: pillow
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("缺少依赖，请先安装：pip install pillow")

PRESETS: dict[str, tuple[int, int]] = {
    # Amazon A+ modules
    "aplus-header": (970, 600),
    "aplus-overlay": (970, 300),
    "aplus-logo": (600, 180),
    "aplus-tile300": (300, 300),
    "aplus-tile220": (220, 220),
    "aplus-sidebar-main": (300, 400),
    "aplus-sidebar": (350, 175),
    "aplus-comparison": (150, 300),
    "aplus-brand-story": (1464, 625),
    "aplus-premium": (1464, 600),
    "aplus-premium-mobile": (600, 450),
    # Multi-platform covers & banners
    "xhs-cover": (1080, 1440),
    "square-main": (1600, 1600),
    "square-2000": (2000, 2000),
    "taobao-banner": (1920, 600),
    "taobao-mobile-banner": (750, 390),
    "shopee-banner": (1200, 600),
    "tiktok-banner": (1080, 1920),
}


def parse_size(size_str: str) -> tuple[int, int]:
    parts = size_str.lower().split("x")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError(f"无效尺寸格式: {size_str}（示例：1464x600）")
    w, h = int(parts[0]), int(parts[1])
    if w <= 0 or h <= 0:
        raise ValueError("宽高必须为正整数")
    return w, h


def crop_image(image_path: str, size: tuple[int, int], out: str | None = None, quality: int = 90) -> tuple[str, int]:
    w, h = size
    src = Path(image_path)
    out_path = Path(out) if out else src.with_name(f"{src.stem}-{w}x{h}.jpg")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as raw:
        fitted = ImageOps.fit(raw.convert("RGB"), (w, h), Image.LANCZOS)
        save_kwargs = {"quality": quality, "optimize": True} if out_path.suffix.lower() in {".jpg", ".jpeg", ".webp"} else {}
        fitted.save(out_path, **save_kwargs)
    return str(out_path), out_path.stat().st_size


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("image", nargs="?", help="输入图片路径")
    ap.add_argument("--list", action="store_true", help="列出全部内置平台与 A+ 尺寸预设")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--preset", choices=sorted(PRESETS), help="使用内置平台/A+ 尺寸预设")
    g.add_argument("--size", help="自定义尺寸 WxH（例如 1464x600）")
    ap.add_argument("--quality", type=int, default=90, help="JPEG 压缩质量，默认 90")
    ap.add_argument("--out", help="输出文件路径")
    a = ap.parse_args()

    if a.list:
        for name, (w, h) in PRESETS.items():
            print(f"{name:22s} {w}x{h}")
        return

    if not a.image or (not a.preset and not a.size):
        ap.error("请提供输入图片以及 --preset 或 --size（或使用 --list 查看预设）")

    target_size = PRESETS[a.preset] if a.preset else parse_size(a.size)
    out_file, nbytes = crop_image(a.image, target_size, out=a.out, quality=a.quality)
    print(f"{out_file} ({target_size[0]}x{target_size[1]}, {nbytes / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
