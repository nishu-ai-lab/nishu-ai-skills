# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""将左格、正脸、右格三张高清单图按双眼水平线与脸部大小精准对齐，拼出严格 16:9 三联图。

用法:
  uv run assemble_triptych.py <左格图> <正脸图> <右格图> <输出.jpg> [--width 2592] [--face-ratio 0.31]
输出默认 2592×1458（严格 16:9，单格宽 864 px，可被 3 整除，4px 纯白细竖线）。
"""
import argparse, json, subprocess, sys
from pathlib import Path
import cv2, numpy as np

HERE = Path(__file__).resolve().parent


def ensure_measure_bin() -> Path:
    bin_path = HERE / "face_measure"
    src_path = HERE / "face_measure.swift"
    if not bin_path.exists() or src_path.stat().st_mtime > bin_path.stat().st_mtime:
        subprocess.run(["swiftc", "-O", "-o", str(bin_path), str(src_path)], check=True)
    return bin_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("left_img")
    ap.add_argument("front_img")
    ap.add_argument("right_img")
    ap.add_argument("output")
    ap.add_argument("--width", type=int, default=2592, help="总像素宽（须为 48 的倍数以满足 16:9 与 3 等分，默认 2592）")
    ap.add_argument("--face-ratio", type=float, default=0.308, help="脸框高度占画高比例（默认 0.308，兼顾完整头顶呼吸边与白 T 领口）")
    ap.add_argument("--eye-y-ratio", type=float, default=0.415, help="双眼中心对齐画高比例（默认 0.415）")
    args = ap.parse_args()

    if args.width % 48 != 0 or args.width < 960:
        sys.exit("width 必须是 >=960 且能被 48 整除的像素宽度（如 2592、2016、1920）")
    target_w = args.width // 3
    target_h = args.width * 9 // 16

    paths = [Path(p).expanduser().resolve() for p in (args.left_img, args.front_img, args.right_img)]
    for p in paths:
        if not p.is_file():
            sys.exit(f"输入图不存在: {p}")

    bin_path = ensure_measure_bin()
    out = subprocess.run([str(bin_path)] + [str(p) for p in paths], capture_output=True, text=True).stdout
    infos = [json.loads(l) for l in out.splitlines() if l.startswith("{")]
    if len(infos) != 3 or any("five_points" not in i for i in infos):
        sys.exit(f"人脸测量失败，无法自动对齐: {infos}")

    target_bh = target_h * args.face_ratio
    target_eye_y = target_h * args.eye_y_ratio

    # 第一遍：预缩放并检测每张图顶边是否触及头发（非纯色背景），若触顶则统一收紧三格共享的 eff_eye_y，避免对头发做竖条拉伸
    prepared = []
    eff_eye_y = target_eye_y
    for p, info in zip(paths, infos):
        im = cv2.imread(str(p))
        ih, iw = im.shape[:2]
        pts = np.array(info["five_points"])
        bh = float(info["face_box_px"][1])
        eye_x = float(np.mean(pts[:2, 0]))
        eye_y = float(np.mean(pts[:2, 1]))
        min_bot_scale = (target_h - target_eye_y) / max(ih - eye_y, 1.0)
        scale = max(target_bh / bh, target_w / iw, min_bot_scale)
        nw, nh = int(round(iw * scale)), int(round(ih * scale))
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LANCZOS4
        rim = cv2.resize(im, (nw, nh), interpolation=interp)

        # 检查顶部前 4 行中间区域是否碰到头发/非背景像素
        top_strip = rim[0:4, int(nw * 0.2):int(nw * 0.8)]
        bg_ref = np.median(rim[0:10, 0:10].reshape(-1, 3), axis=0)
        top_touches_subject = float(np.max(np.abs(top_strip.astype(np.float32) - bg_ref))) > 28.0
        scaled_eye_y = eye_y * scale
        if top_touches_subject and scaled_eye_y < eff_eye_y:
            eff_eye_y = scaled_eye_y
        prepared.append((p, info, rim, iw, ih, bh, eye_x, eye_y, scale, top_touches_subject))

    # 若 eff_eye_y 下移或上移，确认三格底部仍够高（不足时仅对对应格微抬 scale）
    aligned = []
    report = []
    for p, info, rim, iw, ih, bh, eye_x, eye_y, scale, top_touches_subject in prepared:
        need_bot = target_h - eff_eye_y
        if (ih - eye_y) * scale < need_bot:
            scale = max(scale, need_bot / max(ih - eye_y, 1.0))
            nw, nh = int(round(iw * scale)), int(round(ih * scale))
            interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LANCZOS4
            rim = cv2.resize(cv2.imread(str(p)), (nw, nh), interpolation=interp)
        else:
            nh, nw = rim.shape[:2]

        cx = (iw * 0.5 * 0.55 + eye_x * 0.45) * scale
        x1 = max(0, min(int(round(cx - target_w / 2)), nw - target_w))
        raw_y1 = int(round(eye_y * scale - eff_eye_y))

        # 仅在顶边为纯色背景且未触及头发时做无缝延展；否则直接贴顶裁切，彻底杜绝发丝拉条
        top_pad = max(0, -raw_y1)
        if top_pad > 0 and not top_touches_subject:
            rim = cv2.copyMakeBorder(rim, top_pad, 0, 0, 0, cv2.BORDER_REPLICATE)
            y1 = 0
        else:
            top_pad = 0
            y1 = max(0, min(raw_y1, rim.shape[0] - target_h))

        crop = rim[y1:y1 + target_h, x1:x1 + target_w]
        aligned.append(crop)
        report.append({
            "source": p.name,
            "yaw": round(float(info.get("yaw", 0.0)), 1),
            "scale": round(scale, 3),
            "aligned_eye_y": round(eye_y * scale + top_pad - y1, 1),
            "aligned_face_h": round(bh * scale, 1),
        })

    sheet = np.hstack(aligned)
    # 自动识别纯白底 vs 浅灰底：纯白底用 2px 极浅灰分隔线，浅灰底用 4px 纯白分隔线
    top_corner_luma = float(np.median(sheet[0:20, 0:20]))
    if top_corner_luma > 242:
        sheet[:, target_w - 1:target_w + 1] = 232
        sheet[:, target_w * 2 - 1:target_w * 2 + 1] = 232
    else:
        sheet[:, target_w - 2:target_w + 2] = 255
        sheet[:, target_w * 2 - 2:target_w * 2 + 2] = 255

    dst = Path(args.output).expanduser().resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(dst), sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    print(json.dumps({
        "output": str(dst),
        "size": [args.width, target_h],
        "panel_width": target_w,
        "panels": report,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
