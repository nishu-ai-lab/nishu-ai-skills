# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""全分辨率无损 3:4 头肩高清锚点裁切（不放大小图，留足头顶呼吸边与颈肩领口；满幅正方形大头母图自动无损直通防切发）。

用法:
  uv run crop_face_3x4.py <输出目录> <原照1> [<原照2> ...] [--allow-lowres] [--min-face 160]
"""
import argparse, json, shutil, subprocess, sys
from pathlib import Path
import cv2, numpy as np

HERE = Path(__file__).resolve().parent


def ensure_measure_bin() -> Path:
    bin_path = HERE / "face_measure"
    src_path = HERE / "face_measure.swift"
    if not bin_path.exists() or src_path.stat().st_mtime > bin_path.stat().st_mtime:
        subprocess.run(["swiftc", "-O", "-o", str(bin_path), str(src_path)], check=True)
    return bin_path


def measure_files(bin_path: Path, paths: list[Path]) -> list[dict]:
    out = subprocess.run([str(bin_path)] + [str(p) for p in paths], capture_output=True, text=True).stdout
    return [json.loads(l) for l in out.splitlines() if l.startswith("{")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("sources", nargs="+")
    ap.add_argument("--allow-lowres", action="store_true", help="允许人脸宽低于 160px 的图片继续裁切（仅作预览）")
    ap.add_argument("--min-face", type=int, default=160, help="最低拒收人脸像素宽（默认 160；推荐 ≥500）")
    args = ap.parse_args()

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    sources = [Path(s).expanduser().resolve() for s in args.sources]
    for s in sources:
        if not s.is_file():
            sys.exit(f"原图不存在: {s}")

    bin_path = ensure_measure_bin()
    infos = measure_files(bin_path, sources)
    results = []

    for idx, (src, info) in enumerate(zip(sources, infos), 1):
        if "error" in info or "five_points" not in info:
            sys.exit(f"未检测到清晰单人人脸: {src.name} ({info.get('error', 'no_landmarks')})")
        bw, bh = info["face_box_px"]
        if bw < args.min_face and not args.allow_lowres:
            sys.exit(f"原图人脸过小（{bw}px < {args.min_face}px），请换更高清原图或加 --allow-lowres 仅作预览: {src.name}")

        img = cv2.imread(str(src))
        if img is None:
            sys.exit(f"无法读取原图: {src}")
        H, W = img.shape[:2]
        aspect = W / float(H)
        face_w_ratio = bw / float(W)
        warn = "ok" if bw >= 500 else ("low_warn" if bw >= 300 else "very_low_warn")

        # 满幅近正方形大头母图（如 2000×2000 裸肩/特写母图）若强行 3:4 内裁会切掉两鬓头发与肩线，改为无损直通
        if 0.85 <= aspect <= 1.18 and face_w_ratio >= 0.42:
            dst = out_dir / f"anchor-{idx:02d}_{src.stem}_full.jpg"
            if src.suffix.lower() in (".jpg", ".jpeg"):
                shutil.copy2(src, dst)
            else:
                cv2.imwrite(str(dst), img, [int(cv2.IMWRITE_JPEG_QUALITY), 96])
            results.append({
                "anchor": str(dst),
                "source": str(src),
                "mode": "square_full_passthrough",
                "crop_size": [int(W), int(H)],
                "face_box_px": [int(bw), int(bh)],
                "yaw": round(float(info.get("yaw", 0.0)), 1),
                "roll": round(float(info.get("roll", 0.0)), 1),
                "quality_tier": warn,
                "note": "满幅大头母图已无损直通，第1步生图时微退构图至3:4头肩近景即可",
            })
            continue

        pts = np.array(info["five_points"])
        cx = float(np.mean(pts[:2, 0]))
        cy = float(pts[2, 1])

        crop_h = int(round(bh * 2.75))
        crop_w = int(round(crop_h * 3 / 4))
        if crop_w > W:
            crop_w = W
            crop_h = int(round(crop_w * 4 / 3))
        if crop_h > H:
            crop_h = H
            crop_w = int(round(crop_h * 3 / 4))

        x1 = max(0, min(int(round(cx - crop_w / 2)), W - crop_w))
        y1 = max(0, min(int(round(cy - crop_h * 0.50)), H - crop_h))
        crop = img[y1:y1 + crop_h, x1:x1 + crop_w]

        dst = out_dir / f"anchor-{idx:02d}_{src.stem}_3x4.jpg"
        cv2.imwrite(str(dst), crop, [int(cv2.IMWRITE_JPEG_QUALITY), 96])
        results.append({
            "anchor": str(dst),
            "source": str(src),
            "mode": "crop_3x4",
            "crop_size": [int(crop.shape[1]), int(crop.shape[0])],
            "face_box_px": [int(bw), int(bh)],
            "yaw": round(float(info.get("yaw", 0.0)), 1),
            "roll": round(float(info.get("roll", 0.0)), 1),
            "quality_tier": warn,
        })

    print(json.dumps({"anchors": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
