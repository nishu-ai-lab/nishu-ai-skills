#!/usr/bin/env python3
"""Resize and centre-crop an image to standard China e-commerce platform sizes
(Taobao/Tmall, Xiaohongshu, Douyin, Kuaishou, WeChat Shop).

Examples:
  python3 crop_to_modules.py --list
  python3 crop_to_modules.py raw.png --preset main-3x4 --out out/main-750x1000.jpg
  python3 crop_to_modules.py raw.png --preset xhs-cover --out out/xhs-1080x1440.jpg
  python3 crop_to_modules.py raw.png --size 750x1200 --out out/custom.jpg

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
    # 五平台通用主图与导购竖图
    "main-1x1": (800, 800),
    "main-1x1-hd": (1600, 1600),
    "main-3x4": (750, 1000),
    "xhs-cover": (1080, 1440),
    # 五平台 750 宽详情单屏
    "detail-screen": (750, 1000),
    "detail-tall": (750, 1500),
    # 店铺横幅与直播/大促竖版海报
    "taobao-pc-banner": (1920, 600),
    "taobao-mobile-banner": (750, 390),
    "vertical-poster": (1080, 1920),
}


def parse_size(size_str: str) -> tuple[int, int]:
    parts = size_str.lower().split("x")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError(f"无效尺寸格式: {size_str}（示例：750x1000）")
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
    ap.add_argument("--list", action="store_true", help="列出全部国内五平台常用尺寸预设")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--preset", choices=sorted(PRESETS), help="使用内置国内平台尺寸预设")
    g.add_argument("--size", help="自定义尺寸 WxH（例如 750x1000）")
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
