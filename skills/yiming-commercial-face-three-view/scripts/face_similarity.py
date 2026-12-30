# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "onnxruntime"]
# ///
"""本地人脸身份相似度、连续偏航角与批量防撞脸初筛工具（基于 Apple Vision 关键点 + InsightFace buffalo_l）。

用法:
  1) 单模特正脸/侧脸验收:
     uv run face_similarity.py --primary 原照主锚.jpg [--ref 其他原照.jpg ...] \
         [--front-cal 校准正脸.png] [--mode front|side] [--compare-out 对照图.jpg] \
         候选1.png [--split 3 候选三联.jpg] ...
  2) 批量跨模特防撞脸体检:
     uv run face_similarity.py --check-batch 模特1.jpg 模特2.jpg ... [--collision-threshold 0.50]
"""
import argparse, json, math, subprocess, sys, tempfile
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

HERE = Path(__file__).resolve().parent
MODEL = Path.home() / ".cache/face-models/buffalo_l/w600k_r50.onnx"
TEMPLATE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                     [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float32)
# 标准成人人脸 5 点 3D 几何参考（单位 mm：左眼、右眼、鼻尖、左嘴角、右嘴角，坐标随图像轴）
MODEL_3D_5PTS = np.array([
    [-31.5, -34.0, -30.0],
    [31.5, -34.0, -30.0],
    [0.0, 0.0, 0.0],
    [-24.0, 32.0, -24.0],
    [24.0, 32.0, -24.0],
], dtype=np.float64)


def estimate_continuous_yaw(info: dict, pts: np.ndarray) -> float:
    """基于脸廓左右可见宽度不对称比 + 鼻尖相对双眼/嘴角偏移估算连续偏航角（度）。
    正值 = 鼻尖朝画面右侧（左格）；负值 = 鼻尖朝画面左侧（右格）。单调稳定，无 PnP 共面翻转。"""
    le, re, nose, lm, rm = pts[0], pts[1], pts[2], pts[3], pts[4]
    eye_mid_x = 0.5 * (le[0] + re[0])
    mouth_mid_x = 0.5 * (lm[0] + rm[0])
    iod = max(float(np.hypot(re[0] - le[0], re[1] - le[1])), 1.0)
    mid_x = 0.65 * eye_mid_x + 0.35 * mouth_mid_x
    nose_ratio = float((nose[0] - mid_x) / iod)
    nose_yaw = math.degrees(math.atan2(nose_ratio, 0.44))

    cxr = info.get("contour_x_range")
    if cxr and len(cxr) == 2 and (cxr[1] - cxr[0]) > 10:
        left_w = max(float(eye_mid_x - cxr[0]), 1.0)
        right_w = max(float(cxr[1] - eye_mid_x), 1.0)
        # 鼻尖朝右(+)时，画面左侧脸颊(left_w)露出多、右侧(right_w)收窄，asym > 0
        asym = (left_w - right_w) / (left_w + right_w)
        contour_yaw = max(-65.0, min(65.0, asym * 72.0))
        return round(0.55 * contour_yaw + 0.45 * nose_yaw, 1)
    return round(nose_yaw, 1)


def ensure_measure_bin() -> Path:
    bin_path = HERE / "face_measure"
    src_path = HERE / "face_measure.swift"
    if not bin_path.exists() or src_path.stat().st_mtime > bin_path.stat().st_mtime:
        subprocess.run(["swiftc", "-O", "-o", str(bin_path), str(src_path)], check=True)
    return bin_path


def measure_one(bin_path: Path, img_path: Path) -> dict:
    out = subprocess.run([str(bin_path), str(img_path)], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith("{"):
            return json.loads(line)
    return {"error": "measure_failed"}


def embed(sess, img_bgr, pts):
    m, _ = cv2.estimateAffinePartial2D(pts, TEMPLATE, method=cv2.LMEDS)
    face = cv2.warpAffine(img_bgr, m, (112, 112), borderValue=0)
    blob = ((face[:, :, ::-1].astype(np.float32) - 127.5) / 127.5).transpose(2, 0, 1)[None]
    v = sess.run(None, {sess.get_inputs()[0].name: blob})[0][0]
    return v / np.linalg.norm(v)


def save_compare(paths: list[Path], out_path: Path, height: int = 1200):
    imgs = [cv2.imread(str(p)) for p in paths]
    imgs = [im for im in imgs if im is not None]
    if len(imgs) < 2:
        return
    resized = [cv2.resize(im, (int(round(im.shape[1] * height / im.shape[0])), height), interpolation=cv2.INTER_AREA) for im in imgs]
    gap = np.full((height, 14, 3), 255, dtype=np.uint8)
    parts = []
    for i, r in enumerate(resized):
        if i:
            parts.append(gap)
        parts.append(r)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), np.hstack(parts), [int(cv2.IMWRITE_JPEG_QUALITY), 94])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--primary", help="主正脸原照（或裁切锚点）")
    ap.add_argument("--ref", action="append", default=[], help="其余同人原照（可选，用于计算多图均值）")
    ap.add_argument("--front-cal", help="已确认的校准正脸（用于侧脸一致性打分）")
    ap.add_argument("--mode", choices=["front", "side", "auto"], default="auto")
    ap.add_argument("--compare-out", help="可选：保存原照与候选的并排对比拼图路径")
    ap.add_argument("--check-batch", action="store_true", help="批量防撞脸体检：计算传入多张模特正脸的两两相似度矩阵")
    ap.add_argument("--collision-threshold", type=float, default=0.50, help="撞脸预警阈值（默认 0.50）")
    ap.add_argument("items", nargs="+", help="候选图（或在 --check-batch 模式下传入多张模特正脸）；在某张前加 --split 3 表示三联图")
    a, rest = ap.parse_known_args()

    if not MODEL.is_file():
        sys.exit(f"缺少本地人脸识别模型: {MODEL}（可下载 insightface buffalo_l.zip 解压至 ~/.cache/face-models/buffalo_l/）")

    bin_path = ensure_measure_bin()
    sess = ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])

    if a.check_batch:
        paths = [Path(p).expanduser().resolve() for p in (a.items + rest)]
        entries = []
        for p in paths:
            im = cv2.imread(str(p))
            info = measure_one(bin_path, p)
            if im is None or "five_points" not in info:
                sys.exit(f"防撞脸体检失败，未检测到单人人脸: {p}")
            pts = np.array(info["five_points"], dtype=np.float32)
            entries.append((p.name, embed(sess, im, pts), info["face_box_px"]))
        matrix = {}
        warnings = []
        for i, (ni, ei, _) in enumerate(entries):
            matrix[ni] = {}
            for j, (nj, ej, _) in enumerate(entries):
                sim = round(float(ei @ ej), 3)
                matrix[ni][nj] = sim
                if j > i and sim >= a.collision_threshold:
                    warnings.append({"pair": [ni, nj], "similarity": sim, "note": "骨相偏近，矩阵账号建议错开赛道使用"})
        print(json.dumps({
            "mode": "check_batch",
            "count": len(entries),
            "collision_threshold": a.collision_threshold,
            "warnings": warnings,
            "matrix": matrix,
        }, ensure_ascii=False, indent=2))
        return

    if not a.primary:
        sys.exit("非 --check-batch 模式必须提供 --primary 主参考照")

    primary_path = Path(a.primary).expanduser().resolve()
    p_info = measure_one(bin_path, primary_path)
    if "five_points" not in p_info:
        sys.exit(f"主参考照未检测到人脸: {primary_path}")
    p_emb = embed(sess, cv2.imread(str(primary_path)), np.array(p_info["five_points"], dtype=np.float32))
    p_ratios = p_info.get("ratios", {})

    all_refs = [(primary_path.name, p_emb)]
    for r in a.ref:
        rp = Path(r).expanduser().resolve()
        if rp == primary_path:
            continue
        ri = measure_one(bin_path, rp)
        if "five_points" in ri:
            all_refs.append((rp.name, embed(sess, cv2.imread(str(rp)), np.array(ri["five_points"], dtype=np.float32))))

    f_emb = None
    if a.front_cal:
        fp = Path(a.front_cal).expanduser().resolve()
        fi = measure_one(bin_path, fp)
        if "five_points" in fi:
            f_emb = embed(sess, cv2.imread(str(fp)), np.array(fi["five_points"], dtype=np.float32))

    argv = a.items + rest
    results = []
    compare_paths = [primary_path]

    with tempfile.TemporaryDirectory() as td:
        split = 1
        it = iter(argv)
        for tok in it:
            if tok == "--split":
                split = int(next(it))
                continue
            cand_path = Path(tok).expanduser().resolve()
            img = cv2.imread(str(cand_path))
            if img is None:
                results.append({"image": str(cand_path), "error": "decode"})
                split = 1
                continue
            if split == 1:
                compare_paths.append(cand_path)
                cells = [(cand_path.name, cand_path, img)]
            else:
                w = img.shape[1] // split
                cells = []
                for i in range(split):
                    c = img[:, i * w:(i + 1) * w]
                    cp = Path(td) / f"{cand_path.stem}_{i + 1}.png"
                    cv2.imwrite(str(cp), c)
                    cells.append((f"{cand_path.name}#{i + 1}", cp, c))

            for label, p, cim in cells:
                info = measure_one(bin_path, p)
                if "five_points" not in info:
                    results.append({"image": label, "error": "no_face"})
                    continue
                pts = np.array(info["five_points"], dtype=np.float32)
                e = embed(sess, cim, pts)
                vs_primary = round(float(e @ p_emb), 3)
                mean_all = round(float(np.mean([float(e @ v) for _, v in all_refs])), 3)
                vs_front = round(float(e @ f_emb), 3) if f_emb is not None else None
                yaw_vision = round(float(info.get("yaw", 0.0)), 1)
                yaw = estimate_continuous_yaw(info, pts)
                eff_mode = a.mode if a.mode != "auto" else ("front" if abs(yaw) < 15 else "side")

                ratio_max_diff = None
                if eff_mode == "front" and p_ratios and info.get("ratios") and p_info["face_box_px"][0] >= 200:
                    diffs = [abs(info["ratios"][k] - p_ratios[k]) / p_ratios[k] * 100 for k in p_ratios]
                    ratio_max_diff = round(float(max(diffs)), 1)

                yaw_note = None
                if eff_mode == "front":
                    ratio_ok = (ratio_max_diff is None) or (ratio_max_diff <= 4.0)
                    verdict = "PASS" if (vs_primary >= 0.60 and ratio_ok) else ("REVIEW" if vs_primary >= 0.50 else "FAIL")
                else:
                    front_ok = (vs_front is None) or (vs_front >= 0.62)
                    yaw_ok = 22.0 <= abs(yaw) <= 52.0
                    if not yaw_ok:
                        yaw_note = f"连续偏航角 {yaw}° 超出推荐区间（22°–52°）"
                    verdict = "PASS" if (vs_primary >= 0.55 and front_ok and yaw_ok) else ("REVIEW" if vs_primary >= 0.48 else "FAIL")

                row = {
                    "image": label,
                    "mode": eff_mode,
                    "yaw": yaw,
                    "yaw_vision": yaw_vision,
                    "face_box_px": info.get("face_box_px"),
                    "vs_primary": vs_primary,
                    "vs_all_refs_mean": mean_all,
                    "verdict": verdict,
                }
                if yaw_note:
                    row["yaw_note"] = yaw_note
                if vs_front is not None:
                    row["vs_front_cal"] = vs_front
                if ratio_max_diff is not None:
                    row["front_ratio_max_diff_pct"] = ratio_max_diff
                results.append(row)
            split = 1

    if a.compare_out:
        save_compare(compare_paths, Path(a.compare_out).expanduser().resolve())

    print(json.dumps({"primary": primary_path.name, "results": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
