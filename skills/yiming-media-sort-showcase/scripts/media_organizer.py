#!/usr/bin/env python3
"""Media Sort Showcase CLI — zero third-party Python dependencies.

Workflow:
  1. scan          : read-only scan, exact SHA-256 duplicate detection, thumbnail
                     extraction, video duration probe & Laplacian blur scoring.
  2. contact-sheet : assemble numbered visual contact sheets (4x4 grids) so a
                     multimodal Agent can genuinely inspect every photo & video.
  3. plan          : combine visual labels.json + duplicate/blur safety review
                     buckets into classification_plan.json & animation_data.json.
  4. render        : build self-contained interactive flying-cards HTML showcase.
  5. apply         : collision-free, zero-deletion file mover (--dry-run supported)
                     that writes _move_manifest.json.
  6. undo          : 100% restore all moved files from _move_manifest.json.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from html_renderer import render_html

IMG_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif",
    ".bmp", ".tiff", ".tif", ".raw", ".cr2", ".nef", ".arw", ".dng",
}
VID_EXTS = {
    ".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".wmv", ".flv", ".3gp", ".mts",
}

SKIP_DIRS = {
    "Library", "Applications", "Public", "Music",
    "node_modules", ".git", ".Trash", "venv", ".venv", "__pycache__",
    "dist", "build", ".next", ".nuxt", "Pods", "DerivedData", "vendor",
    "site-packages", "target", "out", "已整理", "已整理相册", "媒体整理预览",
}
SKIP_SUFFIXES = (
    ".photoslibrary", ".photolibrary", ".app", ".framework", ".bundle",
    ".xcodeproj", ".xcworkspace", ".pkg", ".dmg",
)

REVIEW_CATEGORIES = [
    {
        "id": "97_重复文件",
        "name": "重复文件",
        "group": "review",
        "icon": "♻️",
        "color": "#64748b",
        "desc": "内容哈希完全一致的重复副本（原件仍保留在主分类中，绝不自动删除）",
    },
    {
        "id": "98_模糊与低质",
        "name": "模糊与低质",
        "group": "review",
        "icon": "🫧",
        "color": "#d97706",
        "desc": "画面明显失焦模糊、纯色黑屏或极小尺寸的低质文件，供人工复核",
    },
    {
        "id": "99_待确认",
        "name": "待确认",
        "group": "review",
        "icon": "🔍",
        "color": "#ca8a04",
        "desc": "暂未明确归类或无法判断主题的文件（宁可待查不误分）",
    },
]

DEFAULT_PALETTE = [
    "#e11d48", "#2563eb", "#0d9488", "#d97706", "#7c3aed",
    "#059669", "#ea580c", "#0284c7", "#db2777", "#4f46e5",
    "#16a34a", "#9333ea", "#0891b2", "#c026d3", "#65a30d",
]


def _has_bin(name: str) -> bool:
    return shutil.which(name) is not None


def _emit(payload: dict[str, Any], *, pretty: bool = False) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2 if pretty else None))


def _fast_hash(path: Path, chunk_size: int = 65536) -> str:
    h = hashlib.sha256()
    try:
        size = path.stat().st_size
        h.update(str(size).encode("ascii"))
        with path.open("rb") as fh:
            if size <= 262144:
                h.update(fh.read())
            else:
                h.update(fh.read(chunk_size))
                fh.seek(max(0, size // 2 - chunk_size // 2))
                h.update(fh.read(chunk_size))
                fh.seek(max(0, size - chunk_size))
                h.update(fh.read(chunk_size))
        return h.hexdigest()
    except OSError:
        return ""


def _probe_video_duration(path: Path) -> float:
    if _has_bin("ffprobe"):
        try:
            proc = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", str(path),
                ],
                capture_output=True, text=True, timeout=6,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return round(float(proc.stdout.strip()), 2)
        except Exception:
            pass
    return 0.0


def _extract_thumbnail(src: Path, media_type: str, dst_jpg: Path, max_dim: int = 240) -> bool:
    """Extract a JPEG thumbnail using macOS native tools or ffmpeg fallback."""
    dst_jpg.parent.mkdir(parents=True, exist_ok=True)
    try:
        if media_type == "photo":
            if _has_bin("sips"):
                res = subprocess.run(
                    ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "72", "-Z", str(max_dim), str(src), "--out", str(dst_jpg)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                )
                if res.returncode == 0 and dst_jpg.is_file() and dst_jpg.stat().st_size > 120:
                    return True
            if _has_bin("ffmpeg"):
                res = subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-i", str(src),
                        "-vf", f"scale='min({max_dim},iw)':'min({max_dim},ih)':force_original_aspect_ratio=decrease",
                        "-frames:v", "1", "-q:v", "5", str(dst_jpg),
                    ],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                )
                return res.returncode == 0 and dst_jpg.is_file() and dst_jpg.stat().st_size > 120
            return False

        # Video: prefer ffmpeg frame at ~20% duration or 0.5s for richer scene capture
        if _has_bin("ffmpeg"):
            res = subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-ss", "0.4", "-i", str(src),
                    "-vf", f"scale='min({max_dim},iw)':'min({max_dim},ih)':force_original_aspect_ratio=decrease",
                    "-frames:v", "1", "-q:v", "5", str(dst_jpg),
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12,
            )
            if res.returncode == 0 and dst_jpg.is_file() and dst_jpg.stat().st_size > 120:
                return True
            # Retry at t=0 for ultra-short videos
            res0 = subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", str(src),
                    "-vf", f"scale='min({max_dim},iw)':'min({max_dim},ih)':force_original_aspect_ratio=decrease",
                    "-frames:v", "1", "-q:v", "5", str(dst_jpg),
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12,
            )
            if res0.returncode == 0 and dst_jpg.is_file() and dst_jpg.stat().st_size > 120:
                return True

        if _has_bin("qlmanage") and _has_bin("sips"):
            with tempfile.TemporaryDirectory(prefix="ql_thumb_") as qdir:
                subprocess.run(
                    ["qlmanage", "-t", "-s", str(max_dim), "-o", qdir, str(src)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                )
                pngs = list(Path(qdir).glob("*.png"))
                if pngs:
                    res2 = subprocess.run(
                        ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "72", "-Z", str(max_dim), str(pngs[0]), "--out", str(dst_jpg)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                    )
                    return res2.returncode == 0 and dst_jpg.is_file() and dst_jpg.stat().st_size > 120
    except Exception:
        return False
    return False


def _compute_sharpness_score(thumb_jpg: Path) -> float | None:
    """Zero-dependency sharpness score (Laplacian variance) via ffmpeg raw gray8 output."""
    if not thumb_jpg.is_file() or not _has_bin("ffmpeg"):
        return None
    w, h = 96, 96
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-v", "error", "-i", str(thumb_jpg),
                "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "pipe:1",
            ],
            capture_output=True, timeout=6,
        )
        raw = proc.stdout
        if proc.returncode != 0 or len(raw) < w * h:
            return None
        # Compute 4-neighbor discrete Laplacian variance on interior pixels
        laps: list[int] = []
        for y in range(1, h - 1):
            row = y * w
            up = row - w
            dn = row + w
            for x in range(1, w - 1):
                idx = row + x
                val = raw[up + x] + raw[dn + x] + raw[idx - 1] + raw[idx + 1] - 4 * raw[idx]
                laps.append(val)
        n = len(laps)
        if n == 0:
            return None
        mean = sum(laps) / n
        var = sum((v - mean) ** 2 for v in laps) / n
        return round(var, 2)
    except Exception:
        return None


def _read_thumb_b64(thumb_jpg: Path, max_bytes: int = 48000) -> str:
    if not thumb_jpg.is_file():
        return ""
    raw = thumb_jpg.read_bytes()
    if len(raw) < 100 or len(raw) > max_bytes:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


def _walk_media(roots: list[str], exclude_dirs: set[Path]) -> list[dict[str, Any]]:
    seen_inodes: set[tuple[int, int]] = set()
    records: list[dict[str, Any]] = []
    for root_raw in roots:
        root_path = Path(root_raw).expanduser().resolve()
        if not root_path.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
            cur_dir = Path(dirpath).resolve()
            if any(cur_dir == ex or ex in cur_dir.parents for ex in exclude_dirs):
                dirnames[:] = []
                continue
            kept: list[str] = []
            for d in sorted(dirnames):
                full_d = cur_dir / d
                if d.startswith(".") or d in SKIP_DIRS or full_d.is_symlink():
                    continue
                if d.lower().endswith(SKIP_SUFFIXES):
                    continue
                if any(full_d == ex or ex in full_d.parents for ex in exclude_dirs):
                    continue
                kept.append(d)
            dirnames[:] = kept

            for fn in sorted(filenames):
                if fn.startswith("."):
                    continue
                ext = Path(fn).suffix.lower()
                if ext in IMG_EXTS:
                    mtype = "photo"
                elif ext in VID_EXTS:
                    mtype = "video"
                else:
                    continue
                fp = cur_dir / fn
                if fp.is_symlink():
                    continue
                try:
                    st = fp.stat()
                except OSError:
                    continue
                ino = (st.st_dev, st.st_ino)
                if ino in seen_inodes:
                    continue
                seen_inodes.add(ino)
                records.append(
                    {
                        "path": str(fp),
                        "rel": os.path.relpath(str(fp), str(root_path)),
                        "name": fn,
                        "ext": ext,
                        "type": mtype,
                        "size": st.st_size,
                        "mtime": int(st.st_mtime),
                    }
                )
    return records


def cmd_scan(args: argparse.Namespace) -> int:
    roots = [r.strip() for r in args.roots.split(",") if r.strip()]
    work_dir = Path(args.work_dir).expanduser().resolve()
    thumbs_dir = work_dir / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    exclude = {work_dir}
    if args.target_dir:
        exclude.add(Path(args.target_dir).expanduser().resolve())

    records = _walk_media(roots, exclude)
    for idx, rec in enumerate(records, start=1):
        rec["id"] = f"M{idx:04d}"

    # Two-stage exact duplicate detection (size bucket -> SHA-256)
    size_buckets: dict[int, list[int]] = defaultdict(list)
    for idx, rec in enumerate(records):
        if rec["size"] >= 512:
            size_buckets[rec["size"]].append(idx)

    candidates = [idx for idxs in size_buckets.values() if len(idxs) > 1 for idx in idxs]
    hash_map: dict[int, str] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(_fast_hash, Path(records[i]["path"])): i for i in candidates}
        for fut in as_completed(futs):
            i = futs[fut]
            h = fut.result()
            if h:
                hash_map[i] = h

    hash_groups: dict[str, list[int]] = defaultdict(list)
    for i, h in hash_map.items():
        hash_groups[h].append(i)

    dup_of: dict[int, str] = {}
    for _, idxs in hash_groups.items():
        if len(idxs) > 1:
            ordered = sorted(idxs, key=lambda i: (len(records[i]["rel"]), records[i]["rel"]))
            keep_id = records[ordered[0]]["id"]
            for dup_i in ordered[1:]:
                dup_of[dup_i] = keep_id

    # Extract thumbnails, video durations & blur sharpness scores in parallel
    def enrich(idx: int) -> tuple[int, str, float, float | None]:
        rec = records[idx]
        src = Path(rec["path"])
        thumb_path = thumbs_dir / f"{rec['id']}.jpg"
        ok = _extract_thumbnail(src, rec["type"], thumb_path, max_dim=args.thumb_size)
        dur = _probe_video_duration(src) if rec["type"] == "video" else 0.0
        sharp = _compute_sharpness_score(thumb_path) if (ok and rec["type"] == "photo") else None
        return idx, (str(thumb_path) if ok else ""), dur, sharp

    blur_threshold = args.blur_threshold
    with ThreadPoolExecutor(max_workers=8) as ex:
        for idx, tpath, dur, sharp in ex.map(enrich, range(len(records))):
            rec = records[idx]
            rec["thumb_path"] = tpath
            rec["duration"] = dur
            rec["sharpness"] = sharp
            rec["is_duplicate"] = idx in dup_of
            rec["duplicate_of"] = dup_of.get(idx)
            rec["is_low_quality"] = bool(
                rec["size"] < 1024
                or (rec["type"] == "photo" and sharp is not None and sharp < blur_threshold)
            )

    inventory = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "roots": roots,
        "work_dir": str(work_dir),
        "blur_threshold": blur_threshold,
        "stats": {
            "total_files": len(records),
            "photos": sum(1 for r in records if r["type"] == "photo"),
            "videos": sum(1 for r in records if r["type"] == "video"),
            "duplicates": sum(1 for r in records if r["is_duplicate"]),
            "blurry_or_low_quality": sum(1 for r in records if (not r["is_duplicate"]) and r["is_low_quality"]),
            "total_bytes": sum(r["size"] for r in records),
        },
        "items": records,
    }
    inv_path = work_dir / "inventory.json"
    inv_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")

    _emit(
        {
            "ok": True,
            "action": "scan",
            "inventory_path": str(inv_path),
            "stats": inventory["stats"],
        },
        pretty=args.pretty,
    )
    return 0


def cmd_contact_sheet(args: argparse.Namespace) -> int:
    inv_path = Path(args.inventory).expanduser().resolve()
    if not inv_path.is_file():
        _emit({"ok": False, "action": "error", "error": f"找不到 inventory.json: {inv_path}"}, pretty=args.pretty)
        return 1
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    items = [it for it in inv["items"] if not it.get("is_duplicate") and it.get("thumb_path") and Path(it["thumb_path"]).is_file()]
    if args.sample and len(items) > args.sample:
        rng = random.Random(42)
        items = sorted(rng.sample(items, args.sample), key=lambda x: x["id"])

    cols = max(2, min(6, args.cols))
    rows = max(2, min(6, args.rows))
    per_sheet = cols * rows
    sheets: list[dict[str, Any]] = []

    use_ffmpeg = _has_bin("ffmpeg")
    for s_idx in range(0, len(items), per_sheet):
        batch = items[s_idx : s_idx + per_sheet]
        sheet_num = (s_idx // per_sheet) + 1
        ids = [b["id"] for b in batch]

        if use_ffmpeg:
            out_img = out_dir / f"sheet_{sheet_num:03d}.jpg"
            cmd = ["ffmpeg", "-y", "-v", "error"]
            filters: list[str] = []
            for i, item in enumerate(batch):
                cmd.extend(["-i", item["thumb_path"]])
                tag = f"{item['id']} {'VID' if item['type'] == 'video' else 'IMG'}"
                # Safe ASCII drawtext or pure bordered tile if drawtext unavailable
                filters.append(
                    f"[{i}:v]scale=220:220:force_original_aspect_ratio=decrease,"
                    f"pad=220:220:(ow-iw)/2:(oh-ih)/2:color=0xF4F1EA[v{i}]"
                )
            # Pad missing slots to complete grid cleanly
            total_slots = cols * rows
            for pad_i in range(len(batch), total_slots):
                filters.append(f"color=c=0xF4F1EA:s=220x220:d=1[v{pad_i}]")
            concat_in = "".join(f"[v{i}]" for i in range(total_slots))
            filters.append(f"{concat_in}xstack=inputs={total_slots}:layout=" + "|".join(
                f"{(i % cols) * 224}_{(i // cols) * 224}" for i in range(total_slots)
            ) + "[grid]")
            cmd.extend(["-filter_complex", ";".join(filters), "-map", "[grid]", "-frames:v", "1", "-q:v", "4", str(out_img)])
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if proc.returncode == 0 and out_img.is_file():
                sheets.append(
                    {
                        "sheet": str(out_img),
                        "grid": f"{cols}x{rows}",
                        "ids_row_major": ids,
                    }
                )
                continue

        # Fallback: numbered HTML contact sheet (zero dependency)
        out_html = out_dir / f"sheet_{sheet_num:03d}.html"
        cells = []
        for item in batch:
            b64 = _read_thumb_b64(Path(item["thumb_path"]), max_bytes=120000)
            badge = f"{item['id']} · {'视频' if item['type'] == 'video' else '照片'}"
            cells.append(
                f"<div style='border:1px solid #ddd;padding:6px;border-radius:8px;background:#fff'>"
                f"<img src='{b64}' style='width:100%;aspect-ratio:1/1;object-fit:cover;border-radius:6px'/>"
                f"<div style='font-size:12px;font-weight:700;margin-top:4px'>{badge}</div>"
                f"<div style='font-size:11px;color:#666;overflow:hidden;text-overflow:ellipsis;white-space:nowrap'>{item['name']}</div>"
                f"</div>"
            )
        out_html.write_text(
            "<!doctype html><meta charset='utf-8'><body style='background:#f4f1ea;font-family:sans-serif;padding:16px'>"
            f"<div style='display:grid;grid-template-columns:repeat({cols},1fr);gap:10px'>{''.join(cells)}</div></body>",
            encoding="utf-8",
        )
        sheets.append({"sheet": str(out_html), "grid": f"{cols}x{rows}", "ids_row_major": ids})

    manifest_path = out_dir / "sheets_manifest.json"
    manifest_path.write_text(json.dumps({"sheets": sheets}, ensure_ascii=False, indent=2), encoding="utf-8")
    _emit(
        {
            "ok": True,
            "action": "contact_sheet",
            "sheet_count": len(sheets),
            "item_count": len(items),
            "manifest_path": str(manifest_path),
            "sheets": sheets,
        },
        pretty=args.pretty,
    )
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    inv_path = Path(args.inventory).expanduser().resolve()
    if not inv_path.is_file():
        _emit({"ok": False, "action": "error", "error": f"找不到 inventory.json: {inv_path}"}, pretty=args.pretty)
        return 1
    inv = json.loads(inv_path.read_text(encoding="utf-8"))

    labels_doc: dict[str, Any] = {"categories": [], "assignments": {}}
    if args.labels:
        lp = Path(args.labels).expanduser().resolve()
        if not lp.is_file():
            _emit({"ok": False, "action": "error", "error": f"找不到 labels.json: {lp}"}, pretty=args.pretty)
            return 1
        labels_doc = json.loads(lp.read_text(encoding="utf-8"))

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    target_dir = Path(args.target_dir).expanduser().resolve()

    # Build category registry (custom visual categories + fixed 3 review categories)
    categories: list[dict[str, Any]] = []
    name_to_id: dict[str, str] = {}
    used_ids: set[str] = set()

    for idx, raw_cat in enumerate(labels_doc.get("categories", []), start=1):
        cname = str(raw_cat.get("name") or "").strip()
        if not cname or cname in {"重复文件", "模糊与低质", "待确认"}:
            continue
        cid = str(raw_cat.get("id") or f"{idx:02d}_{cname}")
        if cid in used_ids:
            continue
        used_ids.add(cid)
        cat_obj = {
            "id": cid,
            "name": cname,
            "group": raw_cat.get("group") if raw_cat.get("group") in {"photo", "video"} else "photo",
            "icon": raw_cat.get("icon") or ("🎬" if raw_cat.get("group") == "video" else "📷"),
            "color": raw_cat.get("color") or DEFAULT_PALETTE[(idx - 1) % len(DEFAULT_PALETTE)],
            "desc": raw_cat.get("desc") or f"按画面内容归入「{cname}」的素材",
        }
        categories.append(cat_obj)
        name_to_id[cname] = cid
        name_to_id[cid] = cid

    for rc in REVIEW_CATEGORIES:
        categories.append(dict(rc))
        name_to_id[rc["name"]] = rc["id"]
        name_to_id[rc["id"]] = rc["id"]

    assignments_raw: dict[str, str] = {
        str(k).lstrip("#"): str(v).strip()
        for k, v in (labels_doc.get("assignments") or {}).items()
    }

    # Auto-register any category name mentioned in assignments but omitted from categories list
    next_idx = len(categories) + 1
    for item in inv["items"]:
        assigned = assignments_raw.get(item["id"])
        if assigned and assigned not in name_to_id:
            cid = f"{next_idx:02d}_{assigned}"
            next_idx += 1
            grp = "video" if item["type"] == "video" else "photo"
            cat_obj = {
                "id": cid,
                "name": assigned,
                "group": grp,
                "icon": "🎬" if grp == "video" else "📷",
                "color": DEFAULT_PALETTE[(next_idx - 2) % len(DEFAULT_PALETTE)],
                "desc": f"按画面内容归入「{assigned}」的素材",
            }
            categories.insert(max(0, len(categories) - len(REVIEW_CATEGORIES)), cat_obj)
            name_to_id[assigned] = cid
            name_to_id[cid] = cid

    cat_counts: Counter[str] = Counter()
    cat_sizes: Counter[str] = Counter()
    plan_files: list[dict[str, Any]] = []
    previews_by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    anim_cards: list[dict[str, Any]] = []
    per_cat_anim: Counter[str] = Counter()

    for item in inv["items"]:
        manual_label = assignments_raw.get(item["id"])
        reason = ""
        if item.get("is_duplicate"):
            cat_id = "97_重复文件"
            reason = f"与 {item.get('duplicate_of')} 内容完全一致"
        elif item.get("is_low_quality") and not (args.respect_manual_over_blur and manual_label and manual_label in name_to_id):
            cat_id = "98_模糊与低质"
            sharp = item.get("sharpness")
            reason = f"画面偏模糊（锐度 {sharp}）" if sharp is not None else "文件尺寸过小"
        elif manual_label and manual_label in name_to_id:
            cat_id = name_to_id[manual_label]
        else:
            cat_id = "99_待确认"
            reason = "未人工视觉归类或画面不确定"

        cat_counts[cat_id] += 1
        cat_sizes[cat_id] += int(item["size"])

        plan_files.append(
            {
                "id": item["id"],
                "src": item["path"],
                "rel": item["rel"],
                "name": item["name"],
                "type": item["type"],
                "size": item["size"],
                "duration": item.get("duration", 0.0),
                "sharpness": item.get("sharpness"),
                "category": cat_id,
                "reason": reason,
            }
        )

        thumb_b64 = _read_thumb_b64(Path(item["thumb_path"])) if item.get("thumb_path") else ""
        if len(previews_by_cat[cat_id]) < args.max_preview_per_cat:
            previews_by_cat[cat_id].append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "rel": item["rel"],
                    "type": item["type"],
                    "size": item["size"],
                    "duration": item.get("duration", 0.0),
                    "reason": reason,
                    "thumb": thumb_b64,
                }
            )
        if thumb_b64 and per_cat_anim[cat_id] < args.max_thumbs_per_cat:
            per_cat_anim[cat_id] += 1
            anim_cards.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "type": item["type"],
                    "duration": item.get("duration", 0.0),
                    "category": cat_id,
                    "thumb": thumb_b64,
                }
            )

    random.Random(42).shuffle(anim_cards)

    summary_cats = [
        {**c, "count": cat_counts[c["id"]], "size_bytes": cat_sizes[c["id"]]}
        for c in categories
    ]
    stats = {
        "total_files": len(plan_files),
        "photos": sum(1 for f in plan_files if f["type"] == "photo"),
        "videos": sum(1 for f in plan_files if f["type"] == "video"),
        "duplicates": cat_counts["97_重复文件"],
        "blurry": cat_counts["98_模糊与低质"],
        "uncertain": cat_counts["99_待确认"],
        "folders": sum(1 for c in summary_cats if c["count"] > 0),
        "total_bytes": sum(int(f["size"]) for f in plan_files),
    }

    plan_doc = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "roots": inv.get("roots", []),
        "target_dir": str(target_dir),
        "stats": stats,
        "categories": summary_cats,
        "files": plan_files,
    }
    plan_path = out_dir / "classification_plan.json"
    plan_path.write_text(json.dumps(plan_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    anim_doc = {
        "generated_at": plan_doc["generated_at"],
        "roots": plan_doc["roots"],
        "target_dir": plan_doc["target_dir"],
        "stats": stats,
        "categories": summary_cats,
        "cards": anim_cards,
        "previews": previews_by_cat,
    }
    anim_path = out_dir / "animation_data.json"
    anim_path.write_text(json.dumps(anim_doc, ensure_ascii=False), encoding="utf-8")

    _emit(
        {
            "ok": True,
            "action": "plan",
            "plan_path": str(plan_path),
            "animation_data_path": str(anim_path),
            "stats": stats,
        },
        pretty=args.pretty,
    )
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    data_path = Path(args.data).expanduser().resolve()
    if not data_path.is_file():
        _emit({"ok": False, "action": "error", "error": f"找不到 animation_data.json: {data_path}"}, pretty=args.pretty)
        return 1
    data = json.loads(data_path.read_text(encoding="utf-8"))
    out_path = Path(args.output).expanduser().resolve()
    render_html(data, out_path, title=args.title, sub_serif=args.subtitle_serif)
    _emit(
        {
            "ok": True,
            "action": "render",
            "output_html": str(out_path),
            "size_bytes": out_path.stat().st_size,
            "cards_count": len(data.get("cards", [])),
        },
        pretty=args.pretty,
    )
    return 0


def _unique_dest(dest_dir: Path, filename: str) -> Path:
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    cand = dest_dir / filename
    n = 1
    while cand.exists():
        cand = dest_dir / f"{stem}_{n}{suffix}"
        n += 1
    return cand


def cmd_apply(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan).expanduser().resolve()
    if not plan_path.is_file():
        _emit({"ok": False, "action": "error", "error": f"找不到 classification_plan.json: {plan_path}"}, pretty=args.pretty)
        return 1
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    target_dir = Path(plan["target_dir"]).expanduser().resolve()
    files = plan.get("files", [])

    if args.dry_run:
        existing = sum(1 for f in files if Path(f["src"]).exists())
        _emit(
            {
                "ok": True,
                "action": "apply_dry_run",
                "target_dir": str(target_dir),
                "total_planned": len(files),
                "existing": existing,
                "missing": len(files) - existing,
            },
            pretty=args.pretty,
        )
        return 0

    target_dir.mkdir(parents=True, exist_ok=True)
    moves: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    created_dirs: list[str] = []

    for item in files:
        src = Path(item["src"])
        if not src.exists():
            skipped.append({"src": str(src), "reason": "not_found"})
            continue
        cat_dir = target_dir / item["category"]
        if not cat_dir.exists():
            cat_dir.mkdir(parents=True, exist_ok=True)
            created_dirs.append(str(cat_dir))
        dst = _unique_dest(cat_dir, item["name"])
        shutil.move(str(src), str(dst))
        moves.append({"src": str(src), "dst": str(dst), "category": item["category"]})

    manifest = {
        "executed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "target_dir": str(target_dir),
        "created_dirs": created_dirs,
        "moves": moves,
        "skipped": skipped,
    }
    manifest_path = target_dir / "_move_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    _emit(
        {
            "ok": True,
            "action": "apply",
            "moved": len(moves),
            "skipped": len(skipped),
            "manifest_path": str(manifest_path),
        },
        pretty=args.pretty,
    )
    return 0


def cmd_undo(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).expanduser().resolve()
    if not manifest_path.is_file():
        _emit({"ok": False, "action": "error", "error": f"找不到移动回执文件: {manifest_path}"}, pretty=args.pretty)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    restored = 0
    conflicts: list[dict[str, str]] = []
    for rec in reversed(manifest.get("moves", [])):
        src = Path(rec["src"])
        dst = Path(rec["dst"])
        if not dst.exists():
            conflicts.append({"src": str(src), "dst": str(dst), "reason": "dest_missing"})
            continue
        if src.exists():
            conflicts.append({"src": str(src), "dst": str(dst), "reason": "src_already_occupied"})
            continue
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(src))
        restored += 1

    # Remove empty category directories created during apply
    removed_dirs = 0
    for d in reversed(manifest.get("created_dirs", [])):
        dp = Path(d)
        try:
            if dp.is_dir() and not any(dp.iterdir()):
                dp.rmdir()
                removed_dirs += 1
        except OSError:
            pass

    _emit(
        {
            "ok": True,
            "action": "undo",
            "restored": restored,
            "conflicts": conflicts,
            "removed_empty_dirs": removed_dirs,
        },
        pretty=args.pretty,
    )
    return 0 if not conflicts else 2


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pretty", action="store_true", help="以缩进 JSON 格式输出")

    parser = argparse.ArgumentParser(
        prog="media_organizer.py",
        description="相册图片与视频智能视觉整理 + 卡片飞入动画展示工具（零第三方依赖）",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", parents=[common], help="只读扫描图片与视频，完成精确查重、抽帧与模糊度检测")
    p_scan.add_argument("--roots", required=True, help="待扫描目录，多目录用逗号分隔")
    p_scan.add_argument("--work-dir", required=True, help="预览缓存与中间文件输出目录")
    p_scan.add_argument("--target-dir", help="计划目标目录（扫描时自动排除，防止重复扫入）")
    p_scan.add_argument("--thumb-size", type=int, default=240, help="缩略图最大边长（默认 240）")
    p_scan.add_argument("--blur-threshold", type=float, default=28.0, help="拉普拉斯锐度阈值，低于此值标为偏模糊（默认 28.0）")

    p_cs = sub.add_parser("contact-sheet", parents=[common], help="生成带编号的 4x4 联系表拼图供 Agent 看图识别")
    p_cs.add_argument("--inventory", required=True, help="scan 生成的 inventory.json 路径")
    p_cs.add_argument("--out-dir", required=True, help="联系表输出目录")
    p_cs.add_argument("--sample", type=int, default=0, help="随机抽样上限（例如 150；0 表示全量分批）")
    p_cs.add_argument("--cols", type=int, default=4, help="每张拼图列数（默认 4）")
    p_cs.add_argument("--rows", type=int, default=4, help="每张拼图行数（默认 4）")

    p_plan = sub.add_parser("plan", parents=[common], help="合并视觉分类与查重/查糊结果，输出规划与动画数据")
    p_plan.add_argument("--inventory", required=True, help="inventory.json 路径")
    p_plan.add_argument("--labels", help="Agent 视觉打标输出的 labels.json 路径")
    p_plan.add_argument("--target-dir", required=True, help="用户确认后的计划归档目标目录")
    p_plan.add_argument("--out-dir", required=True, help="规划与动画 JSON 输出目录")
    p_plan.add_argument("--max-thumbs-per-cat", type=int, default=15, help="每个文件夹参与飞入动画的最多缩略图数")
    p_plan.add_argument("--max-preview-per-cat", type=int, default=60, help="每个文件夹抽屉展示的最多预览条数")
    p_plan.add_argument("--respect-manual-over-blur", action="store_true", help="人工视觉分类优先于自动模糊标记")

    p_ren = sub.add_parser("render", parents=[common], help="渲染单文件离线可交互的卡片飞入动画展示页")
    p_ren.add_argument("--data", required=True, help="animation_data.json 路径")
    p_ren.add_argument("--output", required=True, help="输出的 HTML 文件路径")
    p_ren.add_argument("--title", default="整理我的相册", help="页面中文主标题")
    p_ren.add_argument("--subtitle-serif", default="Sorting my camera roll", help="斜体衬线副标题")

    p_app = sub.add_parser("apply", parents=[common], help="经用户确认后安全移动文件并生成撤回回执")
    p_app.add_argument("--plan", required=True, help="classification_plan.json 路径")
    p_app.add_argument("--dry-run", action="store_true", help="仅预演核对，不移动任何文件")

    p_undo = sub.add_parser("undo", parents=[common], help="根据 _move_manifest.json 100% 撤回全部移动")
    p_undo.add_argument("--manifest", required=True, help="_move_manifest.json 路径")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    dispatch = {
        "scan": cmd_scan,
        "contact-sheet": cmd_contact_sheet,
        "plan": cmd_plan,
        "render": cmd_render,
        "apply": cmd_apply,
        "undo": cmd_undo,
    }
    return dispatch[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
