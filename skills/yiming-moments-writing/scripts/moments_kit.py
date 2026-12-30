#!/usr/bin/env python3
"""Local deterministic toolkit for moments-writing skill.

Features (Python 3 standard library only, 100% offline):
  - init-profile : initialize an external user style_profile.json template
  - lint         : 7-dimension deterministic quality & privacy gate for drafts
  - diff-style   : compare AI draft vs user-published version to propose style updates
  - archive      : append draft/published metadata to external ledger.jsonl
  - recent       : list recent N days posts and check topic/text duplication
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_IMAGE_COUNTS = {0, 1, 2, 3, 4, 6, 9}

DEFAULT_AI_CLICHES = [
    "赋能",
    "抓手",
    "底层逻辑",
    "顶层设计",
    "闭环",
    "颗粒度",
    "组合拳",
    "心智占领",
    "价值跃迁",
    "不得不说",
    "不可否认的是",
    "在这个时代",
    "在这个快节奏的时代",
    "总而言之",
    "综上所述",
    "值得一提的是",
    "归根结底",
    "狠狠拿捏",
    "狠狠破防",
    "格局打开",
    "双向奔赴",
    "人间清醒",
    "与君共勉",
    "一起共勉",
    "谁懂啊家人们",
    "家人们谁懂啊",
]

INTERNAL_LEAK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("placeholder_bracket", re.compile(r"\[(?:待填|待补充|填入|此处填写|TODO)[^\]]*\]", re.IGNORECASE)),
    ("internal_tag", re.compile(r"【(?:来源|参考|内部|状态|配图建议|草稿|核验)[^】]*】")),
    ("todo_marker", re.compile(r"\b(?:TODO|TBD|FIXME)\b")),
    ("source_prefix", re.compile(r"(?m)^\s*(?:来源|参考资料|素材来源|配图建议|发布状态)\s*[:：]")),
]

MARKDOWN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("md_bold", re.compile(r"\*\*[^*\n]{1,60}\*\*")),
    ("md_heading", re.compile(r"(?m)^\s*#{1,6}\s+\S")),
    ("md_link", re.compile(r"\[[^\]\n]{1,40}\]\(https?://[^\)\s]+\)")),
    ("md_code_fence", re.compile(r"```")),
    ("md_inline_code", re.compile(r"`[^`\n]{1,40}`")),
]

PRIVACY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("cn_phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("cn_id_card", re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("secret_key", re.compile(r"\b(?:sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b")),
    ("local_path", re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\)")),
]

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "]",
    flags=re.UNICODE,
)


def _now_local() -> dt.datetime:
    return dt.datetime.now().astimezone()


def _emit(payload: dict[str, Any], *, pretty: bool = False) -> None:
    if pretty:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(payload, ensure_ascii=False))


def _read_text_input(text: str | None, file_path: str | None) -> str:
    if text is not None:
        return text
    if file_path:
        path = Path(file_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"找不到正文文件: {path}")
        return path.read_text(encoding="utf-8")
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise ValueError("请通过 --file、--text 或标准输入提供朋友圈正文")


def _load_profile(profile_path: str | None) -> dict[str, Any]:
    if not profile_path:
        return {}
    path = Path(profile_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"找不到风格档案文件: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("风格档案必须是 JSON 对象")
    return data


def _normalize_for_similarity(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", text).lower()


def _text_similarity(a: str, b: str) -> float:
    na, nb = _normalize_for_similarity(a), _normalize_for_similarity(b)
    if not na or not nb:
        return 0.0
    return round(difflib.SequenceMatcher(None, na, nb).ratio(), 3)


def _default_profile_template() -> dict[str, Any]:
    return {
        "version": 1,
        "updated_at": _now_local().isoformat(timespec="seconds"),
        "tone_notes": [
            "第一人称自然口语，直接说真实细节和判断，不端着、不硬凑金句",
            "事实与观点分开写，未证实内容不写成定论",
        ],
        "preferred_length_chars": {"min": 40, "max": 320},
        "max_paragraph_chars": 110,
        "banned_phrases": [],
        "allowed_phrases": [],
        "retracted_topics": [],
        "pending_preferences": [],
    }


def cmd_init_profile(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace).expanduser()
    workspace.mkdir(parents=True, exist_ok=True)
    target = workspace / "style_profile.json"
    if target.exists() and not args.force:
        _emit(
            {
                "ok": True,
                "action": "init_profile_skipped",
                "path": str(target),
                "reason": "风格档案已存在（如需重置请显式加 --force）",
            },
            pretty=args.pretty,
        )
        return 0

    template = _default_profile_template()
    target.write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _emit(
        {
            "ok": True,
            "action": "init_profile_created",
            "path": str(target),
            "note": "个人风格档案保存在你的外部工作目录，请勿提交到公开仓库",
        },
        pretty=args.pretty,
    )
    return 0


def lint_text(
    text: str,
    *,
    profile: dict[str, Any],
    image_count: int | None = None,
    images: list[str] | None = None,
) -> dict[str, Any]:
    clean = text.strip()
    hard_issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    if not clean:
        hard_issues.append({"code": "empty_text", "message": "朋友圈正文为空"})

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", clean) if p.strip()]
    lines = [ln for ln in clean.splitlines() if ln.strip()]
    char_count = len(re.sub(r"\s+", "", clean))
    max_para_chars = max((len(re.sub(r"\s+", "", p)) for p in paragraphs), default=0)
    first_para_chars = len(re.sub(r"\s+", "", paragraphs[0])) if paragraphs else 0
    emoji_count = len(EMOJI_RE.findall(clean))
    excl_count = clean.count("!") + clean.count("！")

    # 1. Markdown leakage (hard)
    for code, pat in MARKDOWN_PATTERNS:
        hits = pat.findall(clean)
        if hits:
            hard_issues.append(
                {
                    "code": code,
                    "message": "正文包含微信朋友圈不支持渲染的 Markdown 语法，请转为纯文本",
                    "samples": hits[:3],
                }
            )

    # 2. Internal note / placeholder leakage (hard)
    for code, pat in INTERNAL_LEAK_PATTERNS:
        hits = pat.findall(clean)
        if hits:
            hard_issues.append(
                {
                    "code": code,
                    "message": "正文混入了内部注释、来源标签或待填占位符，必须移至正文外附注",
                    "samples": hits[:3],
                }
            )

    # 3. Privacy & secret leakage (hard)
    for code, pat in PRIVACY_PATTERNS:
        hits = pat.findall(clean)
        if hits:
            masked = [h[:3] + "***" + h[-2:] if len(h) > 6 else "***" for h in hits[:3]]
            hard_issues.append(
                {
                    "code": f"privacy_{code}",
                    "message": f"检测到疑似未脱敏敏感信息（{code}），发布前必须脱敏或删除",
                    "samples": masked,
                }
            )

    # 4. Retracted / forbidden business topics (hard)
    retracted = [str(x).strip() for x in profile.get("retracted_topics", []) if str(x).strip()]
    retracted_hits = [term for term in retracted if term in clean]
    if retracted_hits:
        hard_issues.append(
            {
                "code": "retracted_topic",
                "message": "正文命中个人档案中标记为已撤回/禁提的案例或关键词",
                "samples": retracted_hits,
            }
        )

    # 5. AI cliché & user banned phrases
    allowed = {str(x).strip() for x in profile.get("allowed_phrases", []) if str(x).strip()}
    user_banned = [str(x).strip() for x in profile.get("banned_phrases", []) if str(x).strip()]
    cliche_pool = [w for w in DEFAULT_AI_CLICHES if w not in allowed]
    cliche_hits = [w for w in cliche_pool if w in clean]
    user_banned_hits = [w for w in user_banned if w not in allowed and w in clean]

    if user_banned_hits:
        hard_issues.append(
            {
                "code": "user_banned_phrase",
                "message": "正文命中你在个人风格档案中明确禁用的表达",
                "samples": user_banned_hits,
            }
        )
    if cliche_hits:
        warnings.append(
            {
                "code": "ai_cliche",
                "message": "检测到高频 AI 套话/公关黑话，建议改写成具体细节或自然口语",
                "samples": cliche_hits,
            }
        )

    # 6. Mobile readability & rhythm (warnings)
    max_para_limit = int(profile.get("max_paragraph_chars", 110))
    if max_para_chars > max_para_limit:
        warnings.append(
            {
                "code": "long_paragraph",
                "message": f"单段最长 {max_para_chars} 字（超过建议值 {max_para_limit} 字），手机端易压迫，建议拆分短段",
            }
        )
    if first_para_chars > 95:
        warnings.append(
            {
                "code": "first_fold_heavy",
                "message": f"首段 {first_para_chars} 字，容易在微信 6 行折叠线前失去重点，建议提炼开头一两句",
            }
        )
    if excl_count >= 4:
        warnings.append(
            {
                "code": "excessive_exclamation",
                "message": f"正文包含 {excl_count} 个感叹号，情绪略显用力，建议适当收敛",
            }
        )

    # 7. Image grid count & file existence
    resolved_count = image_count
    missing_images: list[str] = []
    if images is not None:
        resolved_count = len(images)
        for img in images:
            p = Path(img).expanduser()
            if not p.is_file():
                missing_images.append(str(p))
    if missing_images:
        hard_issues.append(
            {
                "code": "missing_image_file",
                "message": "声明的配图文件在本地不存在，不能虚报配图",
                "samples": missing_images,
            }
        )
    if resolved_count is not None and resolved_count not in VALID_IMAGE_COUNTS:
        hard_issues.append(
            {
                "code": "invalid_image_grid",
                "message": f"配图数量为 {resolved_count} 张，朋友圈推荐 0/1/2/3/4/6/9 张，避免 5/7/8 张缺角排版",
            }
        )

    passed = len(hard_issues) == 0
    return {
        "ok": True,
        "action": "lint",
        "passed": passed,
        "stats": {
            "char_count": char_count,
            "paragraph_count": len(paragraphs),
            "line_count": len(lines),
            "first_paragraph_chars": first_para_chars,
            "max_paragraph_chars": max_para_chars,
            "emoji_count": emoji_count,
            "exclamation_count": excl_count,
            "image_count": resolved_count,
        },
        "hard_issues": hard_issues,
        "warnings": warnings,
    }


def cmd_lint(args: argparse.Namespace) -> int:
    try:
        text = _read_text_input(args.text, args.file)
        profile = _load_profile(args.profile)
    except Exception as exc:
        _emit({"ok": False, "action": "error", "error": str(exc)}, pretty=args.pretty)
        return 1

    report = lint_text(
        text,
        profile=profile,
        image_count=args.image_count,
        images=args.images,
    )
    _emit(report, pretty=args.pretty)
    return 0 if report["passed"] else 2


def cmd_diff_style(args: argparse.Namespace) -> int:
    try:
        draft = Path(args.draft).expanduser().read_text(encoding="utf-8").strip()
        published = Path(args.published).expanduser().read_text(encoding="utf-8").strip()
        profile = _load_profile(args.profile)
    except Exception as exc:
        _emit({"ok": False, "action": "error", "error": str(exc)}, pretty=args.pretty)
        return 1

    draft_chars = len(re.sub(r"\s+", "", draft))
    pub_chars = len(re.sub(r"\s+", "", published))
    char_delta = pub_chars - draft_chars
    ratio = round((pub_chars / draft_chars), 2) if draft_chars else 1.0

    draft_paras = [p.strip() for p in re.split(r"\n\s*\n", draft) if p.strip()]
    pub_paras = [p.strip() for p in re.split(r"\n\s*\n", published) if p.strip()]

    draft_emoji = len(EMOJI_RE.findall(draft))
    pub_emoji = len(EMOJI_RE.findall(published))
    draft_excl = draft.count("!") + draft.count("！")
    pub_excl = published.count("!") + published.count("！")

    # Detect removed clichés and edited segments
    removed_cliches = [w for w in DEFAULT_AI_CLICHES if w in draft and w not in published]
    kept_cliches = [w for w in DEFAULT_AI_CLICHES if w in draft and w in published]

    matcher = difflib.SequenceMatcher(None, draft.splitlines(), published.splitlines())
    removed_lines: list[str] = []
    added_lines: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in {"delete", "replace"}:
            removed_lines.extend(ln for ln in draft.splitlines()[i1:i2] if ln.strip())
        if tag in {"insert", "replace"}:
            added_lines.extend(ln for ln in published.splitlines()[j1:j2] if ln.strip())

    suggestions: list[dict[str, Any]] = []
    if draft_chars >= 40 and ratio <= 0.75:
        suggestions.append(
            {
                "type": "length_preference",
                "suggestion": f"实际发布稿比原草稿精简了约 {round((1 - ratio) * 100)}%（{draft_chars}→{pub_chars} 字），后续草稿宜更精炼",
            }
        )
    elif draft_chars >= 40 and ratio >= 1.35:
        suggestions.append(
            {
                "type": "length_preference",
                "suggestion": f"实际发布稿扩充了约 {round((ratio - 1) * 100)}%（{draft_chars}→{pub_chars} 字），后续可补充更多实景细节",
            }
        )
    if removed_cliches:
        suggestions.append(
            {
                "type": "add_banned_phrases",
                "phrases": removed_cliches,
                "suggestion": f"你手动删掉了这些套话：{', '.join(removed_cliches)}，建议加入个人 style_profile.json 的 banned_phrases",
            }
        )
    if draft_emoji > 0 and pub_emoji == 0:
        suggestions.append(
            {
                "type": "emoji_preference",
                "suggestion": "你删掉了全部 Emoji，后续正文默认可不放 Emoji",
            }
        )
    if draft_excl >= 2 and pub_excl == 0:
        suggestions.append(
            {
                "type": "punctuation_preference",
                "suggestion": "你把感叹号改成了克制标点，后续默认少用或不用感叹号",
            }
        )

    existing_banned = set(profile.get("banned_phrases", []))
    new_banned_candidates = [w for w in removed_cliches if w not in existing_banned]

    payload = {
        "ok": True,
        "action": "diff_style",
        "status": "pending_user_confirmation",
        "note": "以下仅为基于本次改稿的风格更新建议，未经本人明确确认不会自动改写 style_profile.json",
        "metrics": {
            "draft_chars": draft_chars,
            "published_chars": pub_chars,
            "char_delta": char_delta,
            "length_ratio": ratio,
            "paragraph_change": f"{len(draft_paras)} -> {len(pub_paras)}",
            "emoji_change": f"{draft_emoji} -> {pub_emoji}",
            "exclamation_change": f"{draft_excl} -> {pub_excl}",
            "similarity": _text_similarity(draft, published),
        },
        "removed_cliches": removed_cliches,
        "kept_cliches": kept_cliches,
        "new_banned_candidates": new_banned_candidates,
        "removed_lines": removed_lines[:8],
        "added_lines": added_lines[:8],
        "proposed_updates": suggestions,
    }
    _emit(payload, pretty=args.pretty)
    return 0


def _read_ledger(workspace: Path) -> list[dict[str, Any]]:
    ledger = workspace / "ledger.jsonl"
    if not ledger.is_file():
        return []
    items: list[dict[str, Any]] = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                items.append(obj)
        except json.JSONDecodeError:
            continue
    return items


def cmd_archive(args: argparse.Namespace) -> int:
    try:
        text = _read_text_input(args.text, args.file).strip()
    except Exception as exc:
        _emit({"ok": False, "action": "error", "error": str(exc)}, pretty=args.pretty)
        return 1

    if not text:
        _emit({"ok": False, "action": "error", "error": "正文为空，无法入账"}, pretty=args.pretty)
        return 1

    workspace = Path(args.workspace).expanduser()
    workspace.mkdir(parents=True, exist_ok=True)
    ledger_path = workspace / "ledger.jsonl"

    norm = _normalize_for_similarity(text)
    content_hash = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
    existing = _read_ledger(workspace)
    duplicates = [
        {
            "date": item.get("event_date") or item.get("recorded_at", "")[:10],
            "topic": item.get("topic"),
            "status": item.get("status"),
            "similarity": _text_similarity(text, str(item.get("excerpt", ""))),
        }
        for item in existing
        if item.get("content_hash") == content_hash
        or _text_similarity(text, str(item.get("excerpt", ""))) >= 0.65
    ]

    entry = {
        "recorded_at": _now_local().isoformat(timespec="seconds"),
        "event_date": args.event_date or _now_local().strftime("%Y-%m-%d"),
        "topic": args.topic.strip(),
        "category": args.category,
        "status": args.status,
        "char_count": len(re.sub(r"\s+", "", text)),
        "content_hash": content_hash,
        "excerpt": text[:160],
    }
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    _emit(
        {
            "ok": True,
            "action": "archived",
            "ledger_path": str(ledger_path),
            "entry": entry,
            "duplicate_warnings": duplicates,
        },
        pretty=args.pretty,
    )
    return 0


def cmd_recent(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace).expanduser()
    items = _read_ledger(workspace)
    cutoff = (_now_local().date() - dt.timedelta(days=max(1, args.days))).strftime("%Y-%m-%d")

    recent_items = [
        item
        for item in items
        if str(item.get("event_date") or item.get("recorded_at", "")[:10]) >= cutoff
    ]

    check_text: str | None = None
    if args.check_file or args.check_text:
        try:
            check_text = _read_text_input(args.check_text, args.check_file).strip()
        except Exception as exc:
            _emit({"ok": False, "action": "error", "error": str(exc)}, pretty=args.pretty)
            return 1

    overlaps: list[dict[str, Any]] = []
    if check_text:
        for item in recent_items:
            sim = _text_similarity(check_text, str(item.get("excerpt", "")))
            topic_sim = _text_similarity(args.check_topic or "", str(item.get("topic", ""))) if args.check_topic else 0.0
            if sim >= 0.45 or topic_sim >= 0.6:
                overlaps.append(
                    {
                        "event_date": item.get("event_date"),
                        "topic": item.get("topic"),
                        "status": item.get("status"),
                        "text_similarity": sim,
                        "topic_similarity": topic_sim,
                    }
                )
    elif args.check_topic:
        for item in recent_items:
            topic_sim = _text_similarity(args.check_topic, str(item.get("topic", "")))
            if topic_sim >= 0.6:
                overlaps.append(
                    {
                        "event_date": item.get("event_date"),
                        "topic": item.get("topic"),
                        "status": item.get("status"),
                        "topic_similarity": topic_sim,
                    }
                )

    _emit(
        {
            "ok": True,
            "action": "recent",
            "days": args.days,
            "count": len(recent_items),
            "items": recent_items[-30:],
            "overlap_warnings": overlaps,
        },
        pretty=args.pretty,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pretty", action="store_true", help="缩进格式化输出 JSON")

    parser = argparse.ArgumentParser(
        prog="moments_kit.py",
        description="朋友圈内容创作本地质检、改稿风格学习与防撞题台账工具",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-profile", parents=[common], help="在外部工作目录初始化 style_profile.json")
    p_init.add_argument("--workspace", required=True, help="外部个人工作目录（勿指向技能目录）")
    p_init.add_argument("--force", action="store_true", help="覆盖已有风格档案")

    p_lint = sub.add_parser("lint", parents=[common], help="对朋友圈草稿做 7 维机械质检")
    p_lint.add_argument("--file", help="正文文本文件路径")
    p_lint.add_argument("--text", help="直接传入正文字符串")
    p_lint.add_argument("--profile", help="个人 style_profile.json 路径")
    p_lint.add_argument("--image-count", type=int, help="计划配图张数（校验是否为 0/1/2/3/4/6/9）")
    p_lint.add_argument("--images", nargs="*", help="计划配图本地文件路径列表（同时校验格数与文件存在）")

    p_diff = sub.add_parser("diff-style", parents=[common], help="对比原草稿与实际发布稿，生成待确认偏好建议")
    p_diff.add_argument("--draft", required=True, help="AI 原草稿文件路径")
    p_diff.add_argument("--published", required=True, help="本人实际发布稿文件路径")
    p_diff.add_argument("--profile", help="已有 style_profile.json 路径")

    p_arch = sub.add_parser("archive", parents=[common], help="登记草稿或已发朋友圈至本地防撞题台账")
    p_arch.add_argument("--workspace", required=True, help="外部个人工作目录")
    p_arch.add_argument("--file", help="正文文本文件路径")
    p_arch.add_argument("--text", help="直接传入正文字符串")
    p_arch.add_argument("--topic", required=True, help="主题短标签")
    p_arch.add_argument("--category", choices=["life", "method", "marketing", "hot_take"], default="life")
    p_arch.add_argument("--event-date", help="真实事件日期 YYYY-MM-DD（默认今日）")
    p_arch.add_argument("--status", choices=["draft", "published"], default="draft")

    p_rec = sub.add_parser("recent", parents=[common], help="查询近 N 天台账并检查是否撞题")
    p_rec.add_argument("--workspace", required=True, help="外部个人工作目录")
    p_rec.add_argument("--days", type=int, default=30, help="回溯天数（默认 30）")
    p_rec.add_argument("--check-file", help="待查重的新草稿文件")
    p_rec.add_argument("--check-text", help="待查重的新草稿正文")
    p_rec.add_argument("--check-topic", help="待查重的新选题关键词")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "init-profile":
        return cmd_init_profile(args)
    if args.command == "lint":
        return cmd_lint(args)
    if args.command == "diff-style":
        return cmd_diff_style(args)
    if args.command == "archive":
        return cmd_archive(args)
    if args.command == "recent":
        return cmd_recent(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
