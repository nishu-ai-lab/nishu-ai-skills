#!/usr/bin/env python3
"""Check (and optionally fix) an e-commerce white-background main image.

Examples:
  python3 check_main_image.py product.png
  python3 check_main_image.py product.png --min-coverage 0.85 --min-size 800 --json
  python3 check_main_image.py product.png --fix fixed.jpg

Checks:
  white_background : share of outer 2% border pixels within `tolerance` of #FFFFFF (PASS >= 0.98)
  exact_ffffff     : share of background pixels that are exactly RGB(255,255,255) (informational, aim >= 0.95)
  coverage         : longest product bounding-box side / matching image side (PASS >= min-coverage)
  size             : longest image side in px (PASS >= min-size; 1600+ recommended for zoom)

Requires: pillow, numpy
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError:
    sys.exit("缺少依赖，请先安装：pip install pillow numpy")


def analyse(img: Image.Image, tolerance: int = 3, product_threshold: int = 12) -> dict:
    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    h, w, _ = rgb.shape
    dist = 255 - rgb.min(axis=2)  # 0 = pure white
    near_white = dist <= tolerance
    band = max(2, int(round(min(h, w) * 0.02)))
    border = np.zeros((h, w), dtype=bool)
    border[:band, :] = True
    border[-band:, :] = True
    border[:, :band] = True
    border[:, -band:] = True
    white_bg = float(near_white[border].mean())

    product = dist > product_threshold
    ys, xs = np.where(product)
    if len(xs) == 0:
        return {
            "width": w,
            "height": h,
            "white_background": white_bg,
            "exact_ffffff": 1.0,
            "coverage": 0.0,
            "bbox": None,
        }
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    coverage = max(bw / w, bh / h)
    bg_mask = np.ones((h, w), dtype=bool)
    bg_mask[y0 : y1 + 1, x0 : x1 + 1] = False
    exact = float((dist[bg_mask] == 0).mean()) if bg_mask.any() else 0.0
    return {
        "width": w,
        "height": h,
        "white_background": white_bg,
        "exact_ffffff": exact,
        "coverage": float(coverage),
        "bbox": [x0, y0, x1, y1],
    }


def fix(
    img: Image.Image,
    bbox: list[int] | None,
    out: str,
    tolerance: int = 8,
    target: float = 0.87,
    min_size: int = 800,
) -> str:
    rgb = np.asarray(img.convert("RGB")).copy()
    dist = 255 - rgb.min(axis=2)
    rgb[dist <= tolerance] = 255
    im = Image.fromarray(rgb)
    if bbox:
        x0, y0, x1, y1 = bbox
        im = im.crop((x0, y0, x1 + 1, y1 + 1))
    side = max(int(round(max(im.size) / target)), min_size)
    scale = side * target / max(im.size)
    if scale > 1.0:
        im = im.resize(
            (max(1, round(im.width * scale)), max(1, round(im.height * scale))),
            Image.LANCZOS,
        )
        side = max(int(round(max(im.size) / target)), min_size)
    canvas = Image.new("RGB", (side, side), (255, 255, 255))
    canvas.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_kwargs = {"quality": 95} if out_path.suffix.lower() in {".jpg", ".jpeg", ".webp"} else {}
    canvas.save(out_path, **save_kwargs)
    return str(out_path)


def evaluate(
    image_path: str,
    min_coverage: float = 0.85,
    min_size: int = 800,
    tolerance: int = 3,
    fix_out: str | None = None,
) -> dict:
    with Image.open(image_path) as img:
        r = analyse(img, tolerance=tolerance)
        longest = max(r["width"], r["height"])
        checks = {
            "white_background": (
                r["white_background"] >= 0.98,
                f"{r['white_background']:.1%} of border pixels are white (<= {tolerance} from #FFFFFF)",
            ),
            "exact_ffffff": (
                r["exact_ffffff"] >= 0.95,
                f"{r['exact_ffffff']:.1%} of background is exactly #FFFFFF",
            ),
            "coverage": (
                r["coverage"] >= min_coverage,
                f"product covers {r['coverage']:.1%} of the frame (need >= {min_coverage:.0%})",
            ),
            "size": (
                longest >= min_size,
                f"longest side {longest}px (need >= {min_size}px; 1600+ recommended)",
            ),
        }
        ok = all(v[0] for k, v in checks.items() if k != "exact_ffffff")
        fixed_path = None
        if fix_out:
            fixed_path = fix(img, r["bbox"], fix_out, min_size=min_size)
        return {
            "image": os.fspath(image_path),
            "pass": ok,
            "checks": {k: {"pass": v[0], "detail": v[1]} for k, v in checks.items()},
            "metrics": {
                "width": r["width"],
                "height": r["height"],
                "white_background": round(r["white_background"], 4),
                "exact_ffffff": round(r["exact_ffffff"], 4),
                "coverage": round(r["coverage"], 4),
            },
            "bbox": r["bbox"],
            "fixed": fixed_path,
        }


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("image", help="待检测的主图路径")
    ap.add_argument("--min-coverage", type=float, default=0.85, help="主体最小占比，默认 0.85")
    ap.add_argument("--min-size", type=int, default=800, help="最长边最小像素，默认 800（高清放大建议 1600）")
    ap.add_argument("--tolerance", type=int, default=3, help="判定纯白的最大色差容差，默认 3")
    ap.add_argument("--fix", metavar="OUT", help="自动修复近白底与主体占比并输出到指定路径")
    ap.add_argument("--json", action="store_true", help="以 JSON 格式输出检测结果")
    a = ap.parse_args()

    res = evaluate(
        a.image,
        min_coverage=a.min_coverage,
        min_size=a.min_size,
        tolerance=a.tolerance,
        fix_out=a.fix,
    )
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for k, info in res["checks"].items():
            tag = "PASS" if info["pass"] else ("WARN" if k == "exact_ffffff" else "FAIL")
            print(f"[{tag}] {k:17s} {info['detail']}")
        print("RESULT:", "PASS" if res["pass"] else "FAIL")
        if res["fixed"]:
            print("fixed ->", res["fixed"])
    sys.exit(0 if res["pass"] else 1)


if __name__ == "__main__":
    main()
