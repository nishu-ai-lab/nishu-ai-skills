# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "onnxruntime"]
# ///
"""商业时尚模特人脸三视图 · 端到端批量生产与验收总控脚本（LibTV 通道）。

子命令:
  preflight        输入体检 + 自动分流（A1高精纯白直通 / A2普通照校准）+ 批量防撞脸矩阵
  pure-white-batch 路线 A1 一键批产：中格原图零损耗 + General Image 3 2K 派生左右侧脸 + 1:1毛孔微距 + 16:9三联 + qa.md
  calibrate-front  路线 A2 第1步：裁切/直通 + 正脸最小改校准 + 相似度/比例初筛 + 原照对照审片图
  derive-sides     路线 A2 第2-3步：基于已确认正脸双锚回源派生左右侧脸 + 连续偏航角初筛 + 1:1毛孔微距 + 16:9三联 + qa.md
  revise-side      侧脸同角度公平返修：固定原转角与鼻尖位置只调指定细节，自动输出同角度对照图与转角漂移校验
  make-macro       独立生成左/中/右 1:1 原像素毛孔/雀斑/小痣微距对照图
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
LIBTV = str(Path.home() / ".libtv/libtv")
CROP_SCRIPT = str(HERE / "crop_face_3x4.py")
SIM_SCRIPT = str(HERE / "face_similarity.py")
ASM_SCRIPT = str(HERE / "assemble_triptych.py")
MEASURE_BIN = HERE / "face_measure"
MEASURE_SRC = HERE / "face_measure.swift"


def ensure_measure_bin() -> Path:
    if not MEASURE_BIN.exists() or MEASURE_SRC.stat().st_mtime > MEASURE_BIN.stat().st_mtime:
        subprocess.run(["swiftc", "-O", "-o", str(MEASURE_BIN), str(MEASURE_SRC)], check=True)
    return MEASURE_BIN


def run_libtv(args: list[str]) -> str:
    r = subprocess.run([LIBTV] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"libtv 执行失败: {' '.join(args)}\nSTDOUT: {r.stdout}\nSTDERR: {r.stderr}")
    return r.stdout.strip()


def parse_json_tail(text: str) -> dict:
    try:
        return json.loads(text)
    except Exception:
        for line in reversed(text.splitlines()):
            s = line.strip()
            if s.startswith("{"):
                return json.loads(s)
        raise ValueError(f"无法解析 JSON 输出:\n{text[:400]}")


def extract_key(obj, keys=("nodeKey", "nodeId", "id")) -> str | None:
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and isinstance(obj[k], str) and obj[k]:
                return obj[k]
        for v in obj.values():
            res = extract_key(v, keys)
            if res:
                return res
    elif isinstance(obj, list):
        for item in obj:
            res = extract_key(item, keys)
            if res:
                return res
    return None


def ensure_project(project_id: str | None, name: str, desc: str) -> str:
    if project_id:
        return project_id
    out = run_libtv(["project", "create", name, "-d", desc])
    data = parse_json_tail(out)
    pid = extract_key(data, ("projectUuid", "uuid"))
    if not pid:
        raise RuntimeError(f"创建 LibTV 画布失败，未返回 uuid: {out}")
    return pid


def archive_readonly(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        shutil.copy2(src, dst)
        os.chmod(dst, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    return dst


def analyze_source(img_path: Path) -> dict:
    bin_path = ensure_measure_bin()
    out = subprocess.run([str(bin_path), str(img_path)], capture_output=True, text=True).stdout
    info = next((json.loads(l) for l in out.splitlines() if l.startswith("{")), {"error": "measure_failed"})
    im = cv2.imread(str(img_path))
    if im is None or "five_points" not in info:
        return {"source": str(img_path), "error": info.get("error", "decode_or_no_face")}
    h, w = im.shape[:2]
    bw, bh = info["face_box_px"]
    # 采样左右顶角判断是否为纯白/纯浅色无缝底
    tl = im[0:24, 0:24].reshape(-1, 3)
    tr = im[0:24, max(0, w - 24):w].reshape(-1, 3)
    corners = np.vstack([tl, tr])
    bg_median = np.median(corners, axis=0)
    bg_std = float(np.std(corners))
    is_pure_white_bg = bool(np.min(bg_median) >= 238 and bg_std <= 8.0)
    is_clean_solid_bg = bool(bg_std <= 10.0)
    aspect = w / float(h)
    is_a1_ready = bool(
        is_pure_white_bg
        and min(w, h) >= 1500
        and bw >= 800
        and abs(float(info.get("yaw", 0.0))) < 15
    )
    return {
        "source": str(img_path),
        "size": [w, h],
        "aspect": round(aspect, 3),
        "face_box_px": [int(bw), int(bh)],
        "face_w_ratio": round(bw / float(w), 3),
        "yaw_vision": round(float(info.get("yaw", 0.0)), 1),
        "bg_median_bgr": [int(x) for x in bg_median],
        "bg_corner_std": round(bg_std, 2),
        "is_pure_white_bg": is_pure_white_bg,
        "is_clean_solid_bg": is_clean_solid_bg,
        "recommended_route": "A1_pure_white_pores" if is_a1_ready else "A2_calibrate_then_sides",
    }


def native_tile(im: np.ndarray, cx: float, cy: float, size: int = 560) -> np.ndarray:
    """按原像素取样。靠边时移入画面，原图不足时用灰边补齐，不缩放。"""
    h, w = im.shape[:2]
    cw, ch = min(w, size), min(h, size)
    x = max(0, min(round(cx - cw / 2), w - cw))
    y = max(0, min(round(cy - ch / 2), h - ch))
    tile = np.full((size, size, 3), 235, dtype=im.dtype)
    dx, dy = (size - cw) // 2, (size - ch) // 2
    tile[dy:dy + ch, dx:dx + cw] = im[y:y + ch, x:x + cw]
    return tile


def make_macro_strip(left_path: Path, front_path: Path, right_path: Path, out_path: Path, title: str = "") -> Path:
    """生成左/中/右 1:1 皮肤毛孔、雀斑与小痣微距对照图。"""
    def crop_cheek(p: Path, shift_x: float) -> np.ndarray:
        im = cv2.imread(str(p))
        if im is None:
            raise FileNotFoundError(f"无法读取图片: {p}")
        h, w = im.shape[:2]
        # 自动根据人脸大小决定取样框（优先围绕面中眼下-鼻翼-面颊）
        bin_path = ensure_measure_bin()
        out = subprocess.run([str(bin_path), str(p)], capture_output=True, text=True).stdout
        info = next((json.loads(l) for l in out.splitlines() if l.startswith("{")), {})
        if "five_points" in info and "face_box_px" in info:
            pts = np.array(info["five_points"])
            bh = float(info["face_box_px"][1])
            cx = float(pts[2, 0]) + shift_x * bh
            cy = float(0.45 * np.mean(pts[:2, 1]) + 0.55 * pts[2, 1]) + 0.08 * bh
        else:
            print(f"提示：{p.name} 未取得关键点，按画面比例定位，请人工核对取样位置。", file=sys.stderr)
            cx, cy = w * (0.46 + shift_x), h * 0.55
        return native_tile(im, cx, cy)

    m_l = crop_cheek(left_path, -0.10)
    m_f = crop_cheek(front_path, 0.0)
    m_r = crop_cheek(right_path, +0.10)
    gap = np.full((560, 8, 3), 235, dtype=np.uint8)
    row = np.hstack([m_l, gap, m_f, gap, m_r])
    banner = np.full((38, row.shape[1], 3), 28, dtype=np.uint8)
    label = title or "1:1 MACRO PORES | Left Side  |  Middle Front  |  Right Side"
    cv2.putText(banner, label, (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.66, (255, 255, 255), 2, cv2.LINE_AA)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    params = [int(cv2.IMWRITE_JPEG_QUALITY), 95] if out_path.suffix.lower() in {".jpg", ".jpeg"} else []
    if not cv2.imwrite(str(out_path), np.vstack([banner, row]), params):
        raise OSError(f"无法保存微距对照图：{out_path}")
    return out_path


PHYSICAL_PREFIX_A1 = (
    "85mm定焦平视，5500K中性明亮棚拍柔光，纯白无缝底，1:1裸肩特写，高信噪比高清商业原片无颗粒无滤镜。"
)

PHYSICAL_PREFIX_A2 = (
    "85mm定焦平视，5500K中性日光棚拍，侧前35度柔和主光配轻补光，均匀浅灰无缝底，"
    "纯白无标圆领棉T恤，3:4头肩近景，高信噪比高清实拍无颗粒无滤镜。"
)

REFERENCE_SKIN = (
    "仅保留参考可见的眉眼自然差异、眼下细纹理、分区毛孔与肤色、绒毛碎发、唇纹和原有痣斑。"
    "不新增或镜像痣斑，不加红、不磨皮、不铺纹、不锐化、不蒙雾。"
)


def select_revise_prefix(route: str, ratio: str, orig_side: Path) -> str:
    if route == "a1":
        return PHYSICAL_PREFIX_A1
    if route == "a2":
        return PHYSICAL_PREFIX_A2
    if ratio == "3:4":
        return PHYSICAL_PREFIX_A2
    im = cv2.imread(str(orig_side))
    if im is not None:
        h, w = im.shape[:2]
        tl = im[0:min(24, h), 0:min(24, w)].reshape(-1, 3)
        tr = im[0:min(24, h), max(0, w - 24):w].reshape(-1, 3)
        corners = np.vstack([tl, tr])
        if float(np.min(np.median(corners, axis=0))) >= 230 and float(np.std(corners)) <= 10.0:
            return PHYSICAL_PREFIX_A1
        return PHYSICAL_PREFIX_A2
    return PHYSICAL_PREFIX_A1 if ratio == "1:1" else PHYSICAL_PREFIX_A2


def side_direction(side: str) -> str:
    toward, visible = ("右", "左") if side == "left" else ("左", "右")
    return (
        f"头肩转约35至40度，鼻尖朝画面{toward}侧，双眼可见，目视画面{toward}前方，"
        f"露出画面{visible}侧脸颊、颧骨与鼻梁侧影。"
        "远侧颧眶紧致不鼓颊，山根与鼻基底过渡平顺，双唇微收于鼻颏线内，"
        "无下唇深沟或唇颏前顶，下颌缘贴骨清晰。"
    )


def prompt_a1_side(src_key: str, side: str) -> str:
    return (
        f"{PHYSICAL_PREFIX_A1}"
        f"{{{{Node {src_key}}}}} 为本人原照。{side_direction(side)}"
        "保持本人骨相、五官比例、年龄、妆发和肤色，光位明暗、脸部占比和头顶留白照原图，不拉远。"
        f"{REFERENCE_SKIN}保留睫毛根，无文字水印。"
    )


def prompt_a2_front(src_key: str, is_square_closeup: bool) -> str:
    pullback = "微退至3:4头肩近景，完整头顶留白约10%，下至上肩口，" if is_square_closeup else "完整头顶留白约10%，下至上肩口，"
    return (
        f"{PHYSICAL_PREFIX_A2}"
        f"以 {{{{Node {src_key}}}}} 正脸原照为底图。本人骨相、下颌、五官位置大小、眉眼与眼睑、"
        "年龄、妆容、肤色、发型发色、表情、头部角度和镜头透视完全不变。"
        f"{pullback}露领口，去耳环首饰，保留立体明暗。"
        f"{REFERENCE_SKIN}无文字水印。"
    )


def prompt_a2_side(front_key: str, src_key: str, side: str, extra_side_key: str | None = None) -> str:
    extra = f"侧面结构参照 {{{{Node {extra_side_key}}}}} 同侧实拍。" if extra_side_key else ""
    return (
        f"{PHYSICAL_PREFIX_A2}"
        f"{{{{Node {front_key}}}}} 定稿正脸与 {{{{Node {src_key}}}}} 本人原照共同锁定骨相、五官比例、年龄、妆发肤色。"
        f"{extra}{side_direction(side)}"
        "沿用定稿头肩比例与顶空。"
        f"{REFERENCE_SKIN}无文字水印。"
    )


def build_model_flags(model: str, ratio: str, resolution: str) -> list[str]:
    if model == "General Image 3":
        return ["-s", f"model={model}", "-s", "modeType=image2image", "-s", f"resolution={resolution}", "-s", f"ratio={ratio}", "-s", "thinking=HIGH", "-s", "count=1"]
    if model == "Seedream 5.5":
        return ["-s", f"model={model}", "-s", "modeType=image2image", "-s", f"quality={resolution}", "-s", f"ratio={ratio}", "-s", "count=1"]
    if model == "Kling Image 4.0":
        return ["-s", f"model={model}", "-s", "modeType=image2image", "-s", "result_type=single", "-s", f"resolution={resolution.lower()}", "-s", f"ratio={ratio}", "-s", "count=1"]
    return ["-s", f"model={model}", "-s", "modeType=image2image", "-s", f"resolution={resolution}", "-s", f"ratio={ratio}", "-s", "count=1"]


def cmd_preflight(args):
    sources = [Path(p).expanduser().resolve() for p in args.images]
    items = [analyze_source(p) for p in sources]
    batch_report = None
    if len(sources) >= 2:
        r = subprocess.run(["uv", "run", SIM_SCRIPT, "--check-batch", "--collision-threshold", str(args.collision_threshold)] + [str(p) for p in sources], capture_output=True, text=True, check=True)
        batch_report = json.loads(r.stdout)
    out = {
        "count": len(items),
        "models": items,
        "collision_check": batch_report,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_pure_white_batch(args):
    sources = [Path(p).expanduser().resolve() for p in args.images]
    out_root = Path(args.out_dir).expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")

    # 1. 体检 + 防撞脸
    batch_warnings = []
    if len(sources) >= 2:
        rb = subprocess.run(["uv", "run", SIM_SCRIPT, "--check-batch"] + [str(p) for p in sources], capture_output=True, text=True, check=True)
        bdata = json.loads(rb.stdout)
        batch_warnings = bdata.get("warnings", [])
        (out_root / "batch_collision_check.json").write_text(json.dumps(bdata, ensure_ascii=False, indent=2))

    # 2. 画布准备
    pid = ensure_project(args.project_id, args.project_name or f"商业模特三视图-{today}-原毛孔批产", f"路线A1 原毛孔纯白底无损三视图（{args.model} {args.resolution}）")
    canvas_url = f"https://www.liblib.tv/canvas?projectId={pid}"
    (out_root / "libtv_project_id.txt").write_text(pid + "\n")

    # 3. 归档原图并上传
    state = {"projectId": pid, "canvasUrl": canvas_url, "route": "A1_pure_white_pores", "model": args.model, "resolution": args.resolution, "models": {}}
    model_ids = [f"{args.prefix}-{i:02d}" for i in range(1, len(sources) + 1)]

    def upload_one(idx: int):
        mid = model_ids[idx]
        src = sources[idx]
        mdir = out_root / mid
        archived = archive_readonly(src, mdir / "sources" / f"{mid}_source{src.suffix.lower()}")
        y_pos = idx * 700
        up_out = run_libtv(["upload", f"{mid}-原图", "-p", pid, "-f", str(archived), "--x", "0", "--y", str(y_pos)])
        src_key = extract_key(parse_json_tail(up_out))
        assert src_key, f"上传原图失败: {up_out}"
        return mid, str(archived), src_key, y_pos

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(args.workers, len(sources))) as ex:
        for mid, archived, src_key, y_pos in ex.map(upload_one, range(len(sources))):
            state["models"][mid] = {"source": archived, "source_key": src_key, "y_pos": y_pos}

    # 4. 并发生成左/右 2K 原毛孔侧脸
    flags = build_model_flags(args.model, "1:1", args.resolution)

    def gen_side(mid: str, side: str):
        info = state["models"][mid]
        src_key = info["source_key"]
        y_pos = info["y_pos"]
        x_pos = 560 if side == "left" else 1120
        node_name = f"{mid}-原毛孔左格" if side == "left" else f"{mid}-原毛孔右格"
        out_dir = out_root / mid / "raw" / side
        out_dir.mkdir(parents=True, exist_ok=True)
        out = run_libtv(["node", "create", node_name, "-p", pid, "-t", "image"] + flags + ["--left", src_key, "--prompt", prompt_a1_side(src_key, side), "--run"])
        gkey = extract_key(parse_json_tail(out))
        assert gkey, f"生成侧脸失败 ({mid} {side}): {out}"
        subprocess.run([LIBTV, "node", gkey, "-p", pid, "--x", str(x_pos), "--y", str(y_pos)], capture_output=True)
        run_libtv(["download", "-p", pid, "-n", gkey, "--watermark", "false", "-o", str(out_dir)])
        cand = sorted([p for p in out_dir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")])[0]
        return mid, side, gkey, str(cand)

    tasks = [(mid, s) for mid in model_ids for s in ("left", "right")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(gen_side, mid, s) for mid, s in tasks]
        for fut in concurrent.futures.as_completed(futs):
            mid, side, gkey, cand = fut.result()
            state["models"][mid][f"{side}_key"] = gkey
            state["models"][mid][f"{side}_raw"] = cand
            print(f"[DONE] {mid} {side}: {gkey}", flush=True)

    # 5. 逐套命名交付、初筛、拼 16:9 三联、切 1:1 毛孔微距、写 qa.md
    summary = []
    for mid in model_ids:
        mdir = out_root / mid
        info = state["models"][mid]
        src = Path(info["source"])
        out_front = mdir / f"{mid}_front_orig{src.suffix.lower()}"
        out_left = mdir / f"{mid}_left_2k.png"
        out_right = mdir / f"{mid}_right_2k.png"
        shutil.copy2(src, out_front)
        shutil.copy2(info["left_raw"], out_left)
        shutil.copy2(info["right_raw"], out_right)

        r_sim = subprocess.run(["uv", "run", SIM_SCRIPT, "--primary", str(out_front), "--mode", "side", str(out_left), str(out_right)], capture_output=True, text=True, check=True)
        s_res = json.loads(r_sim.stdout)["results"]
        l_r, r_r = s_res[0], s_res[1]

        out_sheet = mdir / f"{mid}_face-sheet_16x9_final.jpg"
        r_asm = subprocess.run(["uv", "run", ASM_SCRIPT, str(out_left), str(out_front), str(out_right), str(out_sheet), "--face-ratio", "0.44", "--eye-y-ratio", "0.455"], capture_output=True, text=True, check=True)
        asm = json.loads(r_asm.stdout)
        eye_ys = [p["aligned_eye_y"] for p in asm["panels"]]
        eye_diff = round(max(eye_ys) - min(eye_ys), 1)

        out_macro = mdir / f"{mid}_macro_pores.jpg"
        make_macro_strip(out_left, out_front, out_right, out_macro, f"{mid.upper()} 1:1 MACRO PORES | Left ({l_r['yaw']:+.1f}deg) | Source | Right ({r_r['yaw']:+.1f}deg)")

        qa = f"""# 商业模特人脸三视图质检记录 · 路线 A1 原毛孔无损版（{mid} · {today}）

- **流程与模型**：路线 A1 原毛孔直通模式（中格 100% 零损耗直用原图 + LibTV `{args.model}` `{args.resolution}` `1:1` 派生左右侧脸）
- **LibTV 画布**：{canvas_url}
- **侧脸证据状态**：纯白底正脸原图推演，标注为**预览级**。

| 格位 | 节点 ID | 脸宽 | 连续偏航角 | vs 原图相似度 | 结论 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 左格（鼻尖朝右） | `{info['left_key']}` | `{l_r['face_box_px'][0]}px` | `{l_r['yaw']:+.1f}°` | **{l_r['vs_primary']:.3f}** | **{l_r['verdict']}** |
| 中格（正脸零损耗） | `{info['source_key']}` | 原图无损 | `0.0°` | `1.000` | **原图直通** |
| 右格（鼻尖朝左） | `{info['right_key']}` | `{r_r['face_box_px'][0]}px` | `{r_r['yaw']:+.1f}°` | **{r_r['vs_primary']:.3f}** | **{r_r['verdict']}** |

- **双眼水平对齐偏差**：`{eye_diff} px`（`eye_y = {eye_ys}`）
- **交付物**：`{out_sheet.name}`、`{out_left.name}`、`{out_front.name}`、`{out_right.name}`、`{out_macro.name}`
"""
        (mdir / "qa.md").write_text(qa)
        summary.append({
            "model": mid,
            "left": l_r,
            "right": r_r,
            "eye_diff_px": eye_diff,
            "sheet": str(out_sheet),
            "macro": str(out_macro),
            "singles": [str(out_left), str(out_front), str(out_right)],
        })

    state["summary"] = summary
    state["batch_warnings"] = batch_warnings
    (out_root / "run_state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2))
    print(json.dumps({"canvasUrl": canvas_url, "warnings": batch_warnings, "summary": summary}, ensure_ascii=False, indent=2))


def cmd_calibrate_front(args):
    src = Path(args.source).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    mid = args.model_id or src.stem

    archived = archive_readonly(src, out_dir / "sources" / f"{mid}_source{src.suffix.lower()}")
    r_crop = subprocess.run(["uv", "run", CROP_SCRIPT, str(out_dir / "crops"), str(archived)], capture_output=True, text=True, check=True)
    anchor_info = json.loads(r_crop.stdout)["anchors"][0]
    anchor_path = Path(anchor_info["anchor"])
    is_sq = anchor_info.get("mode") == "square_full_passthrough"

    pid = ensure_project(args.project_id, args.project_name or f"商业模特三视图-{today}-{mid}", f"路线A2 正脸校准（{args.model} {args.resolution}）")
    (out_dir / "libtv_project_id.txt").write_text(pid + "\n")

    up_out = run_libtv(["upload", f"{mid}-主锚", "-p", pid, "-f", str(anchor_path), "--x", "0", "--y", "0"])
    src_key = extract_key(parse_json_tail(up_out))
    flags = build_model_flags(args.model, "3:4", args.resolution)
    gen_out = run_libtv(["node", "create", f"{mid}-正脸校准", "-p", pid, "-t", "image"] + flags + ["--left", src_key, "--prompt", prompt_a2_front(src_key, is_sq), "--run"])
    front_key = extract_key(parse_json_tail(gen_out))
    subprocess.run([LIBTV, "node", front_key, "-p", pid, "--x", "520", "--y", "0"], capture_output=True)

    fdir = out_dir / "step1_front"
    fdir.mkdir(parents=True, exist_ok=True)
    run_libtv(["download", "-p", pid, "-n", front_key, "--watermark", "false", "-o", str(fdir)])
    cand = sorted([p for p in fdir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg") and not p.name.startswith("compare_")])[0]

    cmp_out = fdir / "compare_front.jpg"
    r_sim = subprocess.run(["uv", "run", SIM_SCRIPT, "--primary", str(archived), "--mode", "front", "--compare-out", str(cmp_out), str(cand)], capture_output=True, text=True, check=True)
    sim_res = json.loads(r_sim.stdout)["results"][0]

    st = {
        "model_id": mid,
        "projectId": pid,
        "canvasUrl": f"https://www.liblib.tv/canvas?projectId={pid}",
        "source": str(archived),
        "anchor": str(anchor_path),
        "source_key": src_key,
        "front_key": front_key,
        "front_file": str(cand),
        "compare_front": str(cmp_out),
        "front_metrics": sim_res,
    }
    (out_dir / "a2_state.json").write_text(json.dumps(st, ensure_ascii=False, indent=2))
    print(json.dumps(st, ensure_ascii=False, indent=2))


def cmd_derive_sides(args):
    out_dir = Path(args.run_dir).expanduser().resolve()
    st = json.loads((out_dir / "a2_state.json").read_text())
    pid = st["projectId"]
    mid = st["model_id"]
    src_key, front_key = st["source_key"], st["front_key"]
    flags = build_model_flags(args.model, "3:4", args.resolution)

    def gen_side(side: str):
        x_pos = 1040 if side == "left" else 1560
        node_name = f"{mid}-左格35度" if side == "left" else f"{mid}-右格35度"
        sdir = out_dir / "step2_sides" / side
        sdir.mkdir(parents=True, exist_ok=True)
        out = run_libtv(["node", "create", node_name, "-p", pid, "-t", "image"] + flags + ["--left", front_key, "--left", src_key, "--prompt", prompt_a2_side(front_key, src_key, side), "--run"])
        gkey = extract_key(parse_json_tail(out))
        subprocess.run([LIBTV, "node", gkey, "-p", pid, "--x", str(x_pos), "--y", "0"], capture_output=True)
        run_libtv(["download", "-p", pid, "-n", gkey, "--watermark", "false", "-o", str(sdir)])
        cand = sorted([p for p in sdir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")])[0]
        return side, gkey, str(cand)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        for side, gkey, cand in ex.map(gen_side, ("left", "right")):
            st[f"{side}_key"] = gkey
            st[f"{side}_file"] = cand

    out_left = out_dir / f"{mid}_left35.png"
    out_front = out_dir / f"{mid}_front.png"
    out_right = out_dir / f"{mid}_right35.png"
    shutil.copy2(st["left_file"], out_left)
    shutil.copy2(st["front_file"], out_front)
    shutil.copy2(st["right_file"], out_right)

    r_sim = subprocess.run(["uv", "run", SIM_SCRIPT, "--primary", st["source"], "--front-cal", str(out_front), "--mode", "side", str(out_left), str(out_right)], capture_output=True, text=True, check=True)
    side_res = json.loads(r_sim.stdout)["results"]

    out_sheet = out_dir / f"{mid}_face-sheet_16x9_final.jpg"
    r_asm = subprocess.run(["uv", "run", ASM_SCRIPT, str(out_left), str(out_front), str(out_right), str(out_sheet)], capture_output=True, text=True, check=True)
    asm = json.loads(r_asm.stdout)
    out_macro = out_dir / f"{mid}_macro_pores.jpg"
    make_macro_strip(out_left, out_front, out_right, out_macro, f"{mid.upper()} 1:1 MACRO PORES | Left | Calibrated Front | Right")

    st["side_metrics"] = side_res
    st["triptych"] = str(out_sheet)
    st["macro"] = str(out_macro)
    st["triptych_report"] = asm
    (out_dir / "a2_state.json").write_text(json.dumps(st, ensure_ascii=False, indent=2))
    print(json.dumps({"canvasUrl": st["canvasUrl"], "side_metrics": side_res, "triptych": str(out_sheet), "macro": str(out_macro)}, ensure_ascii=False, indent=2))


def cmd_revise_side(args):
    """侧脸同角度公平返修：固定原转头角度与鼻尖位置，只修指定唇颏/下巴等局部结构，并校验转角漂移。"""
    orig_side = Path(args.orig_side).expanduser().resolve()
    front_ref = Path(args.front_ref).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # 先测原侧脸连续偏航角
    r0 = subprocess.run(["uv", "run", SIM_SCRIPT, "--primary", str(front_ref), "--mode", "side", str(orig_side)], capture_output=True, text=True, check=True)
    orig_yaw = json.loads(r0.stdout)["results"][0]["yaw"]

    pid = ensure_project(args.project_id, f"侧脸同角度返修-{orig_side.stem}", "固定原转角与鼻尖位置的局部侧颜精修")
    up_side = extract_key(parse_json_tail(run_libtv(["upload", f"{orig_side.stem}-原侧脸", "-p", pid, "-f", str(orig_side), "--x", "0", "--y", "0"])))
    up_front = extract_key(parse_json_tail(run_libtv(["upload", f"{orig_side.stem}-正脸参考", "-p", pid, "-f", str(front_ref), "--x", "0", "--y", "600"])))

    prefix = select_revise_prefix(args.route, args.ratio, orig_side)
    prompt = (
        f"{prefix}"
        f"{{{{Node {up_side}}}}} 原侧脸底图，{{{{Node {up_front}}}}} 本人正脸参考。"
        f"固定原转角（约{abs(orig_yaw):.0f}度）、鼻尖位置、双目视线、头发轮廓、背景色、光线明暗、原有肤质和构图占比完全不变（不要把头转回正脸）。"
        f"只修：{args.fix}。"
        f"按正脸保持身份骨相。{REFERENCE_SKIN}无文字水印。"
    )
    flags = build_model_flags(args.model, args.ratio, args.resolution)
    out = run_libtv(["node", "create", f"{orig_side.stem}-同角度返修", "-p", pid, "-t", "image"] + flags + ["--left", up_side, "--left", up_front, "--prompt", prompt, "--run"])
    gkey = extract_key(parse_json_tail(out))
    run_libtv(["download", "-p", pid, "-n", gkey, "--watermark", "false", "-o", str(out_dir)])
    revised = sorted([p for p in out_dir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg") and not p.name.startswith("compare_")])[0]

    cmp_path = out_dir / "compare_same_angle.jpg"
    r1 = subprocess.run(["uv", "run", SIM_SCRIPT, "--primary", str(front_ref), "--mode", "side", "--compare-out", str(cmp_path), str(orig_side), str(revised)], capture_output=True, text=True, check=True)
    res_list = json.loads(r1.stdout)["results"]
    new_yaw = res_list[1]["yaw"]
    yaw_drift = round(abs(new_yaw - orig_yaw), 1)
    print(json.dumps({
        "canvasUrl": f"https://www.liblib.tv/canvas?projectId={pid}",
        "orig_yaw": orig_yaw,
        "new_yaw": new_yaw,
        "yaw_drift_deg": yaw_drift,
        "angle_fair_compare": yaw_drift <= 5.0,
        "warning": None if yaw_drift <= 5.0 else f"转角漂移 {yaw_drift}° > 5°，不符合同角度公平对照要求，请重出",
        "revised_file": str(revised),
        "compare_image": str(cmp_path),
        "metrics": res_list,
    }, ensure_ascii=False, indent=2))


def cmd_make_macro(args):
    p = make_macro_strip(
        Path(args.left).expanduser().resolve(),
        Path(args.front).expanduser().resolve(),
        Path(args.right).expanduser().resolve(),
        Path(args.output).expanduser().resolve(),
        args.title or "",
    )
    print(json.dumps({"macro_image": str(p)}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description="商业模特人脸三视图端到端生产与验收总控")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pre = sub.add_parser("preflight", help="输入体检、自动分流路线 A1/A2 与批量防撞脸体检")
    p_pre.add_argument("images", nargs="+")
    p_pre.add_argument("--collision-threshold", type=float, default=0.50)
    p_pre.set_defaults(func=cmd_preflight)

    p_a1 = sub.add_parser("pure-white-batch", help="路线 A1：高精纯白底母图一键批产（中格原图零损耗 + 2K原毛孔侧脸 + 三联 + 微距）")
    p_a1.add_argument("--out-dir", required=True)
    p_a1.add_argument("--project-id", help="可选：复用已有 LibTV 画布 UUID")
    p_a1.add_argument("--project-name", help="新建画布名称")
    p_a1.add_argument("--prefix", default="face", help="模特编号前缀（默认 face -> face-01..）")
    p_a1.add_argument("--model", default="General Image 3", help="默认 General Image 3")
    p_a1.add_argument("--resolution", default="2K", help="默认 2K")
    p_a1.add_argument("--workers", type=int, default=6)
    p_a1.add_argument("images", nargs="+")
    p_a1.set_defaults(func=cmd_pure_white_batch)

    p_cf = sub.add_parser("calibrate-front", help="路线 A2 第1步：普通生活照正脸最小改校准")
    p_cf.add_argument("--source", required=True)
    p_cf.add_argument("--out-dir", required=True)
    p_cf.add_argument("--model-id")
    p_cf.add_argument("--project-id")
    p_cf.add_argument("--project-name")
    p_cf.add_argument("--model", default="General Image 3")
    p_cf.add_argument("--resolution", default="2K")
    p_cf.set_defaults(func=cmd_calibrate_front)

    p_ds = sub.add_parser("derive-sides", help="路线 A2 第2-3步：基于已确认正脸派生左右侧脸并拼三联")
    p_ds.add_argument("--run-dir", required=True)
    p_ds.add_argument("--model", default="General Image 3")
    p_ds.add_argument("--resolution", default="2K")
    p_ds.set_defaults(func=cmd_derive_sides)

    p_rev = sub.add_parser("revise-side", help="侧脸同角度公平返修（固定原转角与鼻尖位置）")
    p_rev.add_argument("--orig-side", required=True)
    p_rev.add_argument("--front-ref", required=True)
    p_rev.add_argument("--fix", required=True, help="局部修正说明，例如：淡化下唇下方暗沟，放松嘴形并微收唇颏前后关系")
    p_rev.add_argument("--out-dir", required=True)
    p_rev.add_argument("--project-id")
    p_rev.add_argument("--model", default="General Image 3")
    p_rev.add_argument("--resolution", default="2K")
    p_rev.add_argument("--ratio", default="1:1")
    p_rev.add_argument("--route", choices=("auto", "a1", "a2"), default="auto", help="固定物理摄影前缀路线（默认按底图与画幅自动判定）")
    p_rev.set_defaults(func=cmd_revise_side)

    p_mac = sub.add_parser("make-macro", help="生成左/中/右 1:1 皮肤毛孔与小痣微距对照图")
    p_mac.add_argument("left")
    p_mac.add_argument("front")
    p_mac.add_argument("right")
    p_mac.add_argument("output")
    p_mac.add_argument("--title", default="")
    p_mac.set_defaults(func=cmd_make_macro)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
