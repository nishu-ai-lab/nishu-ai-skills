#!/usr/bin/env python3
"""Compute sample-within-scene brand content shares from HUMAN-VERIFIED coded notes.

Usage:
    python scripts/scene_share.py INPUT.csv OUTPUT.csv

Mandatory CSV headers:
    source_id,sampling_scope_id,subtrack,scene,time_window,main_brand,is_relevant

This script does NOT access any external platform, estimate market share, infer brand,
or treat search results as representative of all platform content.
"""

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

HEADERS = (
    "source_id", "sampling_scope_id", "subtrack", "scene", "time_window",
    "main_brand", "is_relevant"
)
POSITIVE = {"1", "true", "yes", "y", "是", "有效"}
NEGATIVE = {"0", "false", "no", "n", "否", "无效"}


def compute(source_path, output_path):
    retained = {}
    skipped = 0
    duplicates = 0
    conflicts = []
    with Path(source_path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = set(HEADERS) - set(reader.fieldnames or [])
        if missing:
            raise ValueError("缺少列：" + ", ".join(sorted(missing)))
        for line_no, row in enumerate(reader, start=2):
            relevant = (row["is_relevant"] or "").strip().lower()
            if relevant in NEGATIVE:
                skipped += 1
                continue
            if relevant not in POSITIVE:
                raise ValueError(f"第 {line_no} 行 is_relevant 必须明确标记有效或无效")
            identity = (row["source_id"] or "").strip()
            sampling_scope = (row["sampling_scope_id"] or "").strip()
            subtrack = (row["subtrack"] or "").strip()
            scene = (row["scene"] or "").strip()
            window = (row["time_window"] or "").strip()
            if not all((identity, sampling_scope, subtrack, scene, window)):
                raise ValueError(f"第 {line_no} 行缺关键字段；不要用猜测填空")
            # Same note within a sampling scope can contribute to only one principal scene.
            key = (sampling_scope, identity)
            normalized = {
                "sampling_scope_id": sampling_scope,
                "subtrack": subtrack,
                "scene": scene,
                "time_window": window,
                "main_brand": (row["main_brand"] or "未知").strip() or "未知"
            }
            if key in retained:
                duplicates += 1
                if retained[key] != normalized:
                    conflicts.append(identity)
                continue
            retained[key] = normalized
    if conflicts:
        raise ValueError("重复笔记编码冲突（需要人工复核）：" + ", ".join(conflicts[:20]))

    cell_counts = Counter()
    brand_counts = defaultdict(Counter)
    for row in retained.values():
        cell = (
            row["sampling_scope_id"], row["subtrack"],
            row["scene"], row["time_window"]
        )
        cell_counts[cell] += 1
        brand_counts[cell][row["main_brand"]] += 1

    output_headers = [
        "sampling_scope_id", "subtrack", "scene", "time_window",
        "main_brand", "brand_note_n", "scene_note_N", "sample_share_pct"
    ]
    with Path(output_path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(output_headers)
        for cell in sorted(cell_counts):
            total = cell_counts[cell]
            for brand, count in sorted(brand_counts[cell].items()):
                writer.writerow([*cell, brand, count, total, f"{100 * count / total:.2f}"])
    return len(retained), skipped, duplicates, len(cell_counts)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("用法：python scripts/scene_share.py 输入.csv 输出.csv")
    try:
        result = compute(sys.argv[1], sys.argv[2])
    except (OSError, ValueError) as error:
        sys.exit(f"计算中止：{error}")
    print(f"计算完成：有效去重笔记 {result[0]} 条；无关排除 {result[1]} 条；重复 {result[2]} 条；场景单元 {result[3]} 个")
    print("注意：输出是采样框内的品牌笔记占位率，不是销量、市场份额或品牌渗透率。")
