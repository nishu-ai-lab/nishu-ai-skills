#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic LibTV CLI runner for extracting a clean empty scene plate (图 5)
from a high-click social media cover image using Seedream 5.5 (default 9:16 · 1.5K).

Supports both:
- Standard single-pass extraction (`--image <local_cover>`)
- Step-2 chained refinement (`--project <uuid> --from-node <step1_node_id>`) for
  heavy-occlusion or complex scenes without re-uploading.

Features:
- Uses LibTV CLI (~/.libtv/libtv, overridable via LIBTV_BIN).
- Optional account ID guard via LIBTV_EXPECTED_ACCOUNT_ID or --expected-account-id.
- Automatic PNG conversion for .avif/.webp/.heic/.heif via sips/ffmpeg.
- Prompt placeholder `{NODE}` auto-replaced with `{{Node <source_node_id>}}`.
- Watermark-free download (`--watermark false`) and output pixel dimension check.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

LIBTV_BIN = Path(os.environ.get("LIBTV_BIN", str(Path.home() / ".libtv/libtv")))
ENV_EXPECTED_ACCOUNT_ID = os.environ.get("LIBTV_EXPECTED_ACCOUNT_ID", "").strip()
CONVERT_EXTS = {".avif", ".webp", ".heic", ".heif"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

DEFAULT_FALLBACK_PROMPT = (
    "严格以 {NODE} 为唯一场景依据，输出一张 100% 纯净无人物、无文字水印的 9:16 竖屏实拍空场景底图："
    "彻底清除画面中的人物、衣帽随身私物、人物主投影、脚底与座椅接触暗晕、亮衣色溢反光、"
    "镜面或玻璃中的人影与摄影师倒影、背景路人，以及全部文字、花字、贴纸和平台水印；"
    "被遮挡区域按相邻建筑材质、纹理与透视规律无缝自然补全为平整空置状态；"
    "1:1 锁定原始机位距离、视角比例、曝光明暗与冷暖色温，暗调绝不提亮、冷调绝不加暖黄滤镜。"
    "除上述明确清除与补全的区域外，画面其余所有像素、结构与道具位置保持 100% 原样不变，0 人物残留、0 文字残留。"
)


def extract_json(raw: str) -> Any:
    raw = (raw or "").strip()
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except Exception:
        pass
    for line in reversed([ln.strip() for ln in raw.splitlines() if ln.strip()]):
        if line.startswith("{") or line.startswith("["):
            try:
                return json.loads(line)
            except Exception:
                continue
    m = re.search(r"(\{[\s\S]*\})\s*$", raw)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    return {"raw": raw}


def run_libtv(args: list[str], timeout: int = 120) -> Any:
    if not LIBTV_BIN.is_file():
        raise RuntimeError(f"未找到本机 LibTV CLI：{LIBTV_BIN}")
    proc = subprocess.run([str(LIBTV_BIN), *args], capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"libtv {' '.join(args[:3])} 执行失败（退出码 {proc.returncode}）：{err[:500]}")
    return extract_json(proc.stdout)


def find_first_key(obj: Any, keys: tuple[str, ...]) -> str:
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v).strip()
        for v in obj.values():
            found = find_first_key(v, keys)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = find_first_key(item, keys)
            if found:
                return found
    return ""


def check_account(expected_account_id: str = "", allow_any: bool = False) -> dict[str, Any]:
    info = run_libtv(["account", "info"], timeout=30)
    active = info.get("activeAccount") if isinstance(info, dict) else {}
    acct_id = active.get("accountId") if isinstance(active, dict) else None
    acct_name = active.get("accountName") if isinstance(active, dict) else ""
    team_id = info.get("teamId") if isinstance(info, dict) else None
    expected_str = (expected_account_id or ENV_EXPECTED_ACCOUNT_ID).strip()
    if acct_id is None:
        raise RuntimeError("未检测到已登录的 LibTV 激活账号，请先完成 libtv 登录。")
    matched = (not expected_str) or (str(acct_id) == expected_str)
    result = {
        "accountId": acct_id,
        "accountName": acct_name,
        "teamId": team_id,
        "expectedAccountId": expected_str or None,
        "matched": matched,
    }
    if not allow_any and expected_str and not matched:
        raise RuntimeError(
            f"当前 LibTV 激活账号为 {acct_id}（{acct_name}），与预期账号 {expected_str} 不一致，"
            "请先切换账号或显式确认后再执行（传 --allow-any-account 可跳过此校验）。"
        )
    return result


def convert_if_needed(src: Path, work_dir: Path) -> Path:
    if not src.is_file():
        raise FileNotFoundError(f"封面原图不存在：{src}")
    if src.suffix.lower() not in CONVERT_EXTS:
        return src
    work_dir.mkdir(parents=True, exist_ok=True)
    dst = work_dir / f"{src.stem}.png"
    if sys.platform == "darwin" and shutil.which("sips"):
        proc = subprocess.run(["sips", "-s", "format", "png", str(src), "--out", str(dst)], capture_output=True, text=True)
        if proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
            return dst
    if shutil.which("ffmpeg"):
        proc = subprocess.run(["ffmpeg", "-y", "-i", str(src), str(dst)], capture_output=True, text=True)
        if proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
            return dst
    raise RuntimeError(f"无法将 {src.name} 转为 PNG（已尝试 sips 与 ffmpeg）。")


def inspect_dims(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return {"format": "png", "width": w, "height": h}
    if shutil.which("sips"):
        proc = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", "-g", "format", str(path)], capture_output=True, text=True)
        if proc.returncode == 0:
            w = re.search(r"pixelWidth:\s*(\d+)", proc.stdout)
            h = re.search(r"pixelHeight:\s*(\d+)", proc.stdout)
            fmt = re.search(r"format:\s*(\S+)", proc.stdout)
            if w and h:
                return {
                    "format": fmt.group(1) if fmt else path.suffix.lstrip("."),
                    "width": int(w.group(1)),
                    "height": int(h.group(1)),
                }
    return {"format": path.suffix.lstrip(".") or "unknown", "width": None, "height": None}


def poll_until_done(project_uuid: str, node_ref: str, max_wait_sec: int = 360) -> dict[str, Any]:
    deadline = time.time() + max_wait_sec
    last_info: dict[str, Any] = {}
    while time.time() < deadline:
        info = run_libtv(["node", "-p", project_uuid, node_ref], timeout=45)
        if isinstance(info, dict):
            last_info = info
        raw_upper = json.dumps(info, ensure_ascii=False).upper()
        status_val = find_first_key(info, ("taskStatus", "status", "generateStatus", "state")).upper()
        if status_val in ("FAILED", "ERROR", "CANCELLED", "CANCELED", "REJECTED"):
            err_msg = find_first_key(info, ("errorMessage", "errorMsg", "failReason", "message")) or status_val
            raise RuntimeError(f"LibTV 生成失败：{err_msg}")
        out_url = find_first_key(info, ("imageUrl", "outputUrl", "resultUrl", "url"))
        if status_val in ("SUCCEEDED", "SUCCESS", "COMPLETED", "DONE", "FINISHED") or (
            out_url and "HTTP" in out_url.upper() and "RUNNING" not in raw_upper and "PENDING" not in raw_upper
        ):
            return last_info
        time.sleep(4)
    raise RuntimeError(f"等待 LibTV 节点 {node_ref} 超时（超过 {max_wait_sec} 秒）。")


def download_node_image(project_uuid: str, node_ref: str, out_dir: Path, target_stem: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    before = {p.name for p in out_dir.iterdir() if p.is_file()}
    run_libtv(["download", "-p", project_uuid, "-n", node_ref, "-o", str(out_dir), "--watermark", "false"], timeout=120)
    after = [p for p in out_dir.iterdir() if p.is_file() and p.name not in before and p.suffix.lower() in IMAGE_EXTS]
    if not after:
        after = [p for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    if not after:
        raise RuntimeError(f"下载完成但未在 {out_dir} 找到图片文件。")
    latest = sorted(after, key=lambda p: p.stat().st_mtime, reverse=True)[0]
    if target_stem:
        renamed = out_dir / f"{target_stem}{latest.suffix.lower()}"
        if renamed != latest:
            if renamed.exists():
                renamed = out_dir / f"{target_stem}_{int(time.time())}{latest.suffix.lower()}"
            latest.rename(renamed)
            return renamed
    return latest


def main() -> int:
    parser = argparse.ArgumentParser(description="通过 LibTV Seedream 5.5 从高点击封面图提取纯净空场景底图（图 5）。")
    parser.add_argument("--check-account", action="store_true", help="仅检查当前 LibTV 激活账号（支持配合 --expected-account-id 或 LIBTV_EXPECTED_ACCOUNT_ID）")
    parser.add_argument("--expected-account-id", default="", help="可选：限制必须匹配的 LibTV accountId（也可通过环境变量 LIBTV_EXPECTED_ACCOUNT_ID 设置）")
    parser.add_argument("--image", default="", help="本地高点击封面原图路径（单步首跑必填）")
    parser.add_argument("--from-node", default="", help="可选：复用同画布已有节点 ID 直接做第二步精修（需配合 --project）")
    parser.add_argument("--prompt", default="", help="四段式抠场景提示词（可用 {NODE} 占位自动替换为 {{Node <源节点ID>}}）")
    parser.add_argument("--prompt-file", default="", help="包含四段式抠场景提示词的文本文件路径")
    parser.add_argument("--out-dir", default=".", help="空场景成品下载目录")
    parser.add_argument("--name", default="", help="输出节点名与本地文件名前缀")
    parser.add_argument("--project", default="", help="可选：复用已有 LibTV 画布 UUID；不传则自动新建画布")
    parser.add_argument("--project-title", default="", help="新建画布时的名称（默认 SceneExtract_<name>）")
    parser.add_argument("--ratio", default="9:16", help="目标画幅比例（默认 9:16）")
    parser.add_argument("--quality", default="1.5K", help="目标清晰度（默认 1.5K）")
    parser.add_argument("--model", default="Seedream 5.5", help="LibTV 生图模型名（默认 Seedream 5.5）")
    parser.add_argument("--max-wait", type=int, default=360, help="轮询超时时间（秒，默认 360）")
    parser.add_argument("--allow-any-account", action="store_true", help="允许非默认团队账号执行")
    args = parser.parse_args()

    acct = check_account(expected_account_id=args.expected_account_id, allow_any=args.allow_any_account)
    if args.check_account:
        print(json.dumps({"status": "ok", "account": acct}, ensure_ascii=False, indent=2))
        return 0

    if not args.image and not args.from_node:
        parser.error("必须提供 --image <封面原图路径> 或 --from-node <已有画布节点ID>（配合 --project）")
    if args.from_node and not args.project.strip():
        parser.error("使用 --from-node 做第二步精修时必须同时传 --project <画布UUID>")

    out_dir = Path(args.out_dir).expanduser().resolve()
    ts = int(time.time())

    if args.prompt_file:
        prompt_tpl = Path(args.prompt_file).expanduser().read_text(encoding="utf-8").strip()
    elif args.prompt.strip():
        prompt_tpl = args.prompt.strip()
    else:
        prompt_tpl = DEFAULT_FALLBACK_PROMPT

    project_uuid = args.project.strip()
    if args.from_node:
        source_node_id = args.from_node.strip()
        stem = args.name.strip() or f"{source_node_id}_refine_bg"
    else:
        src_path = Path(args.image).expanduser().resolve()
        stem = args.name.strip() or f"{src_path.stem}_clean_bg"
        upload_file = convert_if_needed(src_path, out_dir / "_converted")
        if not project_uuid:
            proj_title = (args.project_title.strip() or f"SceneExtract_{stem}")[:48]
            created_proj = run_libtv(["project", "create", proj_title], timeout=60)
            project_uuid = find_first_key(created_proj, ("projectUuid", "uuid", "projectId", "id"))
            if not project_uuid:
                raise RuntimeError(f"新建 LibTV 画布未返回 projectUuid：{json.dumps(created_proj, ensure_ascii=False)[:240]}")
        orig_node_name = f"{stem}_orig_{ts}"
        uploaded = run_libtv(["upload", "-p", project_uuid, "-f", str(upload_file), orig_node_name], timeout=90)
        source_node_id = find_first_key(uploaded, ("nodeId", "id", "nodeKey")) or orig_node_name

    node_token = f"{{{{Node {source_node_id}}}}}"
    if "{NODE}" in prompt_tpl:
        final_prompt = prompt_tpl.replace("{NODE}", node_token)
    elif "{{Node " not in prompt_tpl:
        final_prompt = f"严格以 {node_token} 为唯一场景依据。{prompt_tpl}"
    else:
        final_prompt = prompt_tpl

    out_node_name = f"{stem}_bg5_{ts}"
    create_args = [
        "node",
        "create",
        "-p",
        project_uuid,
        "-t",
        "image",
        "--prompt",
        final_prompt,
        "-s",
        f"model={args.model}",
        "-s",
        f"ratio={args.ratio}",
        "-s",
        f"quality={args.quality}",
        "-s",
        "count=1",
        "--left",
        source_node_id,
        "-r",
        out_node_name,
    ]
    created_node = run_libtv(create_args, timeout=90)
    out_node_id = find_first_key(created_node, ("nodeId", "id", "nodeKey")) or out_node_name

    poll_until_done(project_uuid, out_node_id, max_wait_sec=args.max_wait)
    saved_path = download_node_image(project_uuid, out_node_id, out_dir, stem)
    dims = inspect_dims(saved_path)

    print(
        json.dumps(
            {
                "status": "ok",
                "accountId": acct["accountId"],
                "projectId": project_uuid,
                "canvasUrl": f"https://www.liblib.tv/canvas?projectId={project_uuid}",
                "sourceNodeId": source_node_id,
                "sceneNodeId": out_node_id,
                "outputPath": str(saved_path),
                "dims": dims,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
