#!/usr/bin/env python3
"""PNG 原画质副本 2.0 – inspect by default, publish only with --out."""

import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

RUNTIME = Path(
    os.environ.get(
        "PNG_COPY_RUNTIME", Path.home() / ".local/share/png-lossless-copy/2.0.0"
    )
)
python = RUNTIME / "env/bin/python"
if python.is_file() and Path(sys.prefix) != python.parent.parent:
    os.execv(
        str(python), [str(python), "-B", str(Path(__file__).resolve()), *sys.argv[1:]]
    )
try:
    from engine import VERSION, process
    from PIL import Image
except ImportError as error:
    raise SystemExit(f"缺少独立依赖 {error}。先检查 scripts/setup.sh 和运行环境。")

SUFFIXES = {".png", ".apng", ".jpg", ".jpeg", ".webp", ".heic", ".heif"}
STATES = {
    "created": "新建",
    "failed": "未通过",
    "reused": "复用",
    "inspected": "已检查",
}


def collect(files, out):
    seen = set()
    for arg in files:
        base = arg.expanduser().resolve()
        if out and base.is_dir() and out == base:
            raise ValueError("输出目录不可与输入文件夹相同")
        if base.is_dir():
            candidates = (
                (f, Path(base.name) / f.relative_to(base).parent)
                for f in sorted(base.rglob("*"))
                if f.is_file()
                and not f.is_symlink()
                and f.suffix.lower() in SUFFIXES
                and not f.stem.endswith("-原画质")
                and not (out and out in f.parents)
            )
        else:
            candidates = [(base, Path())]
        for src, rel in candidates:
            if src not in seen:
                seen.add(src)
                yield src, out / rel if out else None


def text(item):
    return (
        str(item)
        .replace("|", "／")
        .replace("\n", " ")
        .replace("\r", " ")
        .replace("<", "＜")
        .replace(">", "＞")
        .replace("`", "ˋ")
    )


def size(n):
    return f"{n:,}" if n is not None else "—"


def credential(r):
    c = r.get("credential", {})
    if c.get("state") == "absent":
        return "未检出"
    if (
        c.get("state") in ("Valid", "Trusted")
        and c.get("signature_valid")
        and c.get("binding_valid")
    ):
        return "签名及内容匹配"
    return c.get("state", "—")


def markdown(rows):
    counts = {s: sum(r["status"] == s for r in rows) for s in STATES}
    lines = [
        "# 原画质副本检查报告",
        "",
        f"共 {len(rows)} 张。"
        + "，".join(f"{STATES[k]} {v} 张" for k, v in counts.items())
        + "。",
        "",
        "| 输入 | 尺寸 | 原文件（字节） | 副本（字节） | C2PA 原文件 → 副本 | 画面核对 | 结果 |",
        "|---|---|---:|---:|---|---|---|",
    ]
    notes = []
    for r in rows:
        name = text(Path(r["source"]).name)
        if r["status"] == "failed":
            lines.append(f"| {name} | — | — | — | — | — | 未通过 |")
            notes.append(f"- **{name}**　{text(r['error'])}")
            continue
        cred = credential(r)
        exported = "output" in r
        if exported:
            cred += " → 未检出"
        match = "一致" if exported else "仅检查"
        lines.append(
            f"| {name} | {r['width']} × {r['height']} | {size(r['source_bytes'])} | "
            f"{size(r.get('output_bytes'))} | {cred} | {match} | {STATES[r['status']]} |"
        )
        c = r["credential"]
        evidence = (
            r["model_clues"] + c.get("agents", []) + c.get("sources", []) + r["signals"]
        )
        if c.get("soft_binding_declared"):
            evidence.append("有软绑定声明，未做像素水印检测")
        if r.get("single_full_frame"):
            evidence.append("单帧 APNG" + (" 已另存为静态 PNG" if exported else ""))
        elif r.get("apng"):
            evidence.append(f"动画共 {r['animation_frames']} 帧")
        if r.get("trailing_bytes"):
            evidence.append(f"原文件末尾另有 {r['trailing_bytes']} 字节")
        if r.get("output_signals"):
            evidence.append("副本仍有字段线索 " + "、".join(r["output_signals"]))
        if evidence:
            notes.append(f"- **{name}**　" + text("，".join(evidence)))
    if notes:
        lines.extend(["", "## 核对记录", "", *notes])
    lines.extend(
        [
            "",
            "## 判读范围",
            "",
            "每份副本与各自输入文件比较。画面一致表示压缩图像数据、解码像素、尺寸、帧数、ICC 配置及已读取的方向与色彩字段均通过核对。原先已经损失的画质不会恢复。",
            "",
            "C2PA 仅检查内嵌凭证及离线签名和内容绑定，未做在线证书信任或吊销检查。未检出凭证不能证明拍摄来源。未测试平台判定或专有隐形水印。",
            "",
        ]
    )
    return "\n".join(lines)


def write_report(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        require_header = "# 原画质副本检查报告\n"
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.read_text().startswith(require_header)
        ):
            raise ValueError(f"已有同名非本工具报告，未覆盖 {path}")
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as tmp:
        tmp.write(content)
    os.replace(tmp.name, path)


def previous(log):
    if not log or not log.exists():
        return {}
    if log.is_symlink() or not log.is_file():
        raise ValueError("请使用独立的报告目录")
    history = {}
    with log.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                continue
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("version") != VERSION:
                raise ValueError("请勿混用不同版本的记录")
            if row.get("status") in ("created", "reused"):
                history[row["source"]] = row
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="另存目录。省略时只读检查。")
    parser.add_argument(
        "--report-dir", type=Path, help="专用目录，写入中文 Markdown 和逐项 JSONL 记录"
    )
    parser.add_argument("--recheck", action="store_true", help="跳过历史记录，完整复验")
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("files", nargs="+", type=Path, help="文件或文件夹")
    args = parser.parse_args()
    out = args.out.expanduser().resolve() if args.out else None
    report = args.report_dir.expanduser().resolve() if args.report_dir else None
    log = report / "checks.jsonl" if report else None
    prior = previous(log)
    inputs = list(collect(args.files, out))
    if not inputs:
        parser.error("没有匹配的输入文件")
    if report:
        report.mkdir(parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size:
            with log.open("rb") as f:
                f.seek(-1, 2)
                if f.read(1) != b"\n":
                    raise ValueError(
                        "上次记录末行不完整，请保留原记录并换新报告目录重验"
                    )
    rows = []
    for src, dest in inputs:
        try:
            record = process(src, dest, None if args.recheck else prior.get(str(src)))
        except (
            OSError,
            ValueError,
            RuntimeError,
            SyntaxError,
            EOFError,
            struct.error,
            subprocess.SubprocessError,
            Image.DecompressionBombError,
        ) as exc:
            record = {
                "source": str(src),
                "version": VERSION,
                "status": "failed",
                "error": f"{type(exc).__name__} {exc}",
            }
        rows.append(record)
        line = json.dumps(record, ensure_ascii=False)
        if log and not record.get("resumed"):
            with log.open("a", encoding="utf-8") as entry:
                entry.write(line + "\n")
                entry.flush()
                os.fsync(entry.fileno())
        print(line, flush=True)
    if report:
        write_report(report / "检查报告.md", markdown(rows))
    print(
        "  ".join(
            f"{label} {sum(r['status'] == k for r in rows)}"
            for k, label in STATES.items()
        ),
        file=sys.stderr,
    )
    return int(any(r["status"] == "failed" for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
