#!/usr/bin/env python3
"""Model-agnostic batch job planner & runner for e-commerce background swap / SKU variants.

Does NOT hardcode or lock any image generation model or vendor API.

Modes:
  1) Dry-run / plan mode (default when --exec-cmd is omitted, or with --dry-run):
     Scans IN_DIR, expands {var} placeholders, writes per-task prompt files under OUT_DIR/prompts/,
     and exports OUT_DIR/manifest.json for any multimodal Agent or external CLI to consume.
  2) Custom command mode (--exec-cmd):
     Runs a user-supplied shell command template per task with placeholders:
       {input} {output} {prompt_file} {stem} {tag}
     Features: resume (skip existing outputs), hard budget cap (--max-images), retries, and OUT_DIR/log.csv.

Examples:
  python3 batch_runner.py ./photos ./out --prompt-file swap.txt --var color="Navy" --var color="Ivory" --dry-run
  python3 batch_runner.py ./photos ./out --prompt-file swap.txt --max-images 30 \\
    --exec-cmd 'my-image-cli --ref "{input}" --prompt-file "{prompt_file}" --out "{output}"'
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "_", text).strip("_")
    return cleaned[:24] or "var"


def parse_variants(raw_vars: list[str]) -> list[dict[str, str]]:
    if not raw_vars:
        return [{}]
    variants: list[dict[str, str]] = []
    for item in raw_vars:
        if "=" not in item:
            raise ValueError(f"--var 参数必须为 key=value 格式：{item}")
        k, v = item.split("=", 1)
        variants.append({k.strip(): v.strip()})
    return variants


def build_jobs(
    in_dir: Path,
    out_dir: Path,
    template: str,
    variants: list[dict[str, str]],
    ext: str = ".png",
) -> list[dict]:
    files = sorted(p for p in in_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
    prompts_dir = out_dir / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)

    jobs: list[dict] = []
    for src in files:
        for var in variants:
            tag = "-".join(slugify(v) for v in var.values())
            out_name = f"{src.stem}-{tag}{ext}" if tag else f"{src.stem}{ext}"
            out_path = out_dir / out_name
            prompt_text = template
            for k, v in var.items():
                prompt_text = prompt_text.replace("{" + k + "}", v)
            prompt_file = prompts_dir / (f"{src.stem}-{tag}.txt" if tag else f"{src.stem}.txt")
            prompt_file.write_text(prompt_text, encoding="utf-8")
            jobs.append(
                {
                    "input": str(src.resolve()),
                    "stem": src.stem,
                    "variant": var,
                    "tag": tag,
                    "prompt_file": str(prompt_file.resolve()),
                    "output": str(out_path.resolve()),
                    "already_exists": out_path.exists(),
                }
            )
    return jobs


def run_batch(
    in_dir: str,
    out_dir: str,
    prompt_file: str,
    raw_vars: list[str] | None = None,
    max_images: int = 50,
    retries: int = 1,
    ext: str = ".png",
    exec_cmd: str | None = None,
    dry_run: bool = False,
) -> dict:
    in_path = Path(in_dir).expanduser().resolve()
    out_path = Path(out_dir).expanduser().resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    template = Path(prompt_file).read_text(encoding="utf-8")
    variants = parse_variants(raw_vars or [])
    if not ext.startswith("."):
        ext = "." + ext

    jobs = build_jobs(in_path, out_path, template, variants, ext=ext)
    manifest_path = out_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "in_dir": str(in_path),
                "out_dir": str(out_path),
                "total_jobs": len(jobs),
                "pending_jobs": sum(1 for j in jobs if not j["already_exists"]),
                "max_images": max_images,
                "jobs": jobs,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if dry_run or not exec_cmd:
        return {
            "mode": "plan",
            "manifest": str(manifest_path),
            "total_jobs": len(jobs),
            "pending_jobs": sum(1 for j in jobs if not j["already_exists"]),
            "skipped": sum(1 for j in jobs if j["already_exists"]),
            "executed": 0,
            "ok": 0,
            "failed": 0,
            "budget_capped": False,
        }

    log_path = out_path / "log.csv"
    new_log = not log_path.exists()
    calls = 0
    ok_count = 0
    fail_count = 0
    skipped_count = 0
    budget_capped = False

    with log_path.open("a", newline="", encoding="utf-8") as lf:
        writer = csv.writer(lf)
        if new_log:
            writer.writerow(["input", "variant", "output", "status", "seconds", "note"])

        for job in jobs:
            if Path(job["output"]).exists():
                skipped_count += 1
                continue
            if calls >= max_images:
                budget_capped = True
                break

            cmd_str = exec_cmd.format(
                input=shlex.quote(job["input"]),
                output=shlex.quote(job["output"]),
                prompt_file=shlex.quote(job["prompt_file"]),
                stem=shlex.quote(job["stem"]),
                tag=shlex.quote(job["tag"]),
            )
            t0 = time.time()
            status = "fail"
            note = ""
            for attempt in range(retries + 1):
                calls += 1
                proc = subprocess.run(cmd_str, shell=True, capture_output=True, text=True)
                if proc.returncode == 0 and Path(job["output"]).is_file():
                    status = "ok"
                    note = ""
                    break
                note = (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()[:200]
                if calls >= max_images:
                    budget_capped = True
                    break

            elapsed = round(time.time() - t0, 2)
            if status == "ok":
                ok_count += 1
            else:
                fail_count += 1
            writer.writerow([
                os.path.basename(job["input"]),
                json.dumps(job["variant"], ensure_ascii=False),
                job["output"] if status == "ok" else "",
                status,
                elapsed,
                note,
            ])
            lf.flush()
            if budget_capped:
                break

    return {
        "mode": "exec",
        "manifest": str(manifest_path),
        "log_csv": str(log_path),
        "total_jobs": len(jobs),
        "skipped": skipped_count,
        "executed": calls,
        "ok": ok_count,
        "failed": fail_count,
        "budget_capped": budget_capped,
    }


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("in_dir", help="输入图片目录")
    ap.add_argument("out_dir", help="输出目录")
    ap.add_argument("--prompt-file", required=True, help="提示词模板文件路径（可含 {变量名}）")
    ap.add_argument("--var", action="append", default=[], help="变量赋值 key=value，可重复传入")
    ap.add_argument("--max-images", type=int, default=50, help="单次最多调用次数硬上限，默认 50")
    ap.add_argument("--retries", type=int, default=1, help="单张失败重试次数，默认 1")
    ap.add_argument("--ext", default=".png", help="输出文件后缀，默认 .png")
    ap.add_argument("--exec-cmd", help="可选：用户自选的外部生图命令模板，支持 {input} {output} {prompt_file} {stem} {tag}")
    ap.add_argument("--dry-run", action="store_true", help="仅生成 manifest.json 与展开提示词，不执行外部命令")
    a = ap.parse_args()

    summary = run_batch(
        a.in_dir,
        a.out_dir,
        a.prompt_file,
        raw_vars=a.var,
        max_images=a.max_images,
        retries=a.retries,
        ext=a.ext,
        exec_cmd=a.exec_cmd,
        dry_run=a.dry_run,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["mode"] == "exec" and summary["failed"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
