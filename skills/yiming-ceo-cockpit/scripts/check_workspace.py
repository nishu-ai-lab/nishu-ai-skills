#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
check_workspace.py — 知识库体检 + 上线自检（只读，不改任何文件）。

用法：
  python check_workspace.py --dir "D:/我的公司AI"            # 全量体检
  python check_workspace.py --dir "..." --part kb            # 只查知识库（初始化阶段）
  python check_workspace.py --dir "..." --part board         # 只查看板与自动更新（六个看板准备度；静态起步 / 动态运行）

输出：逐项 ✅ / ⚠ / ❌ + 一句「下一步该做什么」。定时任务在 AI Agent 里，脚本查不到，标「需人工确认」。
"""
import argparse
import os
import re
import sys
import time
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import find_profile, force_utf8_stdout, read_csv, read_profile_value, to_date  # noqa: E402

LIBS = ["01_品牌库", "02_产品库", "03_用户库", "04_案例库", "05_方法库", "06_判断库"]
PLACEHOLDER = ("", "待补", "（待补）", "-", "—")
results = []  # (级别, 项目, 说明)


def add(level, item, note=""):
    results.append((level, item, note))


def is_filled(v):
    return v is not None and str(v).strip() not in PLACEHOLDER


def docs_in(folder):
    if not os.path.isdir(folder):
        return []
    return [f for f in sorted(os.listdir(folder))
            if not f.startswith(("_", ".")) and os.path.isfile(os.path.join(folder, f))]


def check_kb(root):
    prof = find_profile(root)
    if not prof:
        add("❌", "企业档案", "没找到 _企业档案.md → 对 AI Agent 说「帮我补全企业档案」")
    else:
        fields = ["公司 / 品牌名", "行业 / 主营品类", "日销售目标", "当前战略重点（1–3 条）", "经营红线 / 原则（≥2 条）", "最痛的问题（一句话）"]
        miss = []
        for k in fields:
            v = read_profile_value(prof, k)
            if not is_filled(v):
                # 容错：标签带括号说明时用前缀匹配
                v = read_profile_value(prof, k.split("（")[0].strip())
            if not is_filled(v):
                miss.append(k.split("（")[0].strip())
        if miss:
            add("⚠", "企业档案", "还缺：%s（✅ 标记的第四节最关键）" % "、".join(miss))
        else:
            add("✅", "企业档案", "核心字段已填")

    total = 0
    for lib in LIBS:
        n = len(docs_in(os.path.join(root, lib)))
        total += n
        if n == 0:
            add("❌", lib, "空库：至少放 1 份核心资料（最低启动配置）")
        else:
            add("✅", lib, "%d 份资料" % n)
    add("✅" if total >= 6 else "⚠", "资料总量", "共 %d 份" % total)

    # 判断库：条目估算
    jd = os.path.join(root, "06_判断库")
    ids, bullets = set(), 0
    for fn in docs_in(jd):
        if not fn.lower().endswith(".md"):
            continue
        with open(os.path.join(jd, fn), encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        ids |= set(re.findall(r"(?<![A-Za-z])[VFT]\d{1,2}(?![A-Za-z0-9])", txt))
        if any(k in fn for k in ("原则", "红线", "口述", "访谈", "判断")):
            bullets += len(re.findall(r"^\s*(?:[-*]\s+\S|\d+[.、)]\s*\S|[①-⑩])", txt, re.M))
    est = max(len(ids), bullets)
    if est >= 5:
        add("✅", "判断库条目", "约 %d 条（已验证/已失败/待验证编号 %d 个）" % (est, len(ids)))
    elif est > 0:
        add("⚠", "判断库条目", "约 %d 条，建议补到 ≥ 5 条 → 对 AI Agent 说「帮我访谈老板」" % est)
    else:
        add("❌", "判断库条目", "没有可识别的判断条目 → 先用老板口述稿跑一遍「提炼判断」")

    # 导航台
    nav = os.path.join(root, "00_导航台.md")
    if not os.path.isfile(nav):
        add("❌", "导航台", "没有 00_导航台.md → 对 AI Agent 说「生成导航台」")
    else:
        with open(nav, encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        links = [l for l in re.findall(r"\]\(([^)#]+?)(?:#[^)]*)?\)", txt) if not re.match(r"^[a-z]+://", l)]
        broken = [l for l in links if not os.path.exists(os.path.join(root, os.path.normpath(l.replace("%20", " "))))]
        if not links:
            add("⚠", "导航台", "没有任何链接，只是个标题页")
        elif broken:
            add("⚠", "导航台链接", "%d/%d 条失效：%s" % (len(broken), len(links), "；".join(broken[:4])))
        else:
            add("✅", "导航台", "%d 条链接全部可达" % len(links))


def check_board(root, today):
    dd = os.path.join(root, "07_经营数据")
    table_ok = 0
    latest = None
    filled = {}  # 表前缀 -> 是否有数据行（用于六个看板准备度）
    for fn in sorted(os.listdir(dd)) if os.path.isdir(dd) else []:
        if not fn.endswith(".csv"):
            continue
        try:
            head, body = read_csv(os.path.join(dd, fn))
        except Exception as e:  # noqa: BLE001
            add("❌", fn, "读取失败：%s" % e)
            continue
        for pre in ("表0", "表1", "表2", "表3", "表4", "表5", "表6", "表7", "决策与行动日志"):
            if fn.startswith(pre):
                filled[pre] = bool(body)
        if body:
            table_ok += 1
            add("✅", fn, "%d 行" % len(body))
            if fn.startswith("表1") and "日期" in head:
                ds = [to_date(r[head.index("日期")]) for r in body if len(r) > head.index("日期")]
                ds = [d for d in ds if d]
                latest = max(ds) if ds else None
        else:
            soft = fn.startswith(("表5", "表6", "表7", "决策与行动日志"))
            add("➖" if soft else "⚠", fn, "只有表头（初始化后正常；后续随经营推进由 AI 追加行）" if soft else "只有表头，还没有数据")
    if table_ok == 0:
        add("❌", "经营数据底座", "至少要有 1 张表有数据（建议先表1）")
    if latest:
        age = (today - latest).days
        add("✅" if age <= 2 else "⚠", "数据新鲜度", "表1 最新数据日 %s（距今 %d 天）%s" % (
            latest, age, "" if age <= 2 else " → 看板会显示黄条；播报 / 导入补数据" ))

    # 六个看板准备度（静态起步与动态运行共用同一套结构）
    boards = [
        ("经营总览", ["表1"], "表1 每日销售明细（日度）"),
        ("商品经营", ["表2"], "表2 商品动销周表"),
        ("内容渠道", ["表1", "表4"], "表1 渠道 + 表4 内容投放笔记（笔记同步表）"),
        ("外部机会", ["表5"], "表5 外部机会验证表（外部机会地图 + 14 天验证卡）"),
        ("组织执行", ["决策与行动日志"], "决策与行动日志（带项目/优先级/异常说明）"),
        ("CEO 决策", ["表6"], "表6 经营决策卡（继续/增加/改善/停止）"),
    ]
    for name, deps, hint in boards:
        miss = [d for d in deps if not filled.get(d)]
        if not miss:
            add("✅", "看板 · " + name, "数据就绪")
        else:
            add("⚠", "看板 · " + name, "还缺 %s → %s（空表头也能出看板，页面会提示怎么补）" % ("、".join(miss), hint))

    # 目标与周会：AI 自动周报读的“同一份事实”（见 references/08）
    if os.path.isfile(os.path.join(dd, "表0_经营目标.csv")) or "表0" in filled:
        add("✅" if filled.get("表0") else "⚠", "目标台账（表0）",
            "有目标记录" if filled.get("表0") else "空的 → 对 AI Agent 说「本月 GMV 目标是 X 万」；没登记时只能退回档案里的静态数字")
    else:
        add("⚠", "目标台账（表0）", "没有这张表（旧版工作区）→ 重新运行 init_workspace.py 补建，再登记本月目标")
    if os.path.isfile(os.path.join(dd, "表7_周会结论.csv")):
        add("✅" if filled.get("表7") else "➖", "周会结论（表7）",
            "有周会记录" if filled.get("表7") else "还没有记录 → 周会后 24 小时内说「把今天周会的结论记下来」")
    else:
        add("⚠", "周会结论（表7）", "没有这张表（旧版工作区）→ 重新运行 init_workspace.py 补建")
    ctxf = os.path.join(root, "08_驾驶舱", "_经营上下文.md")
    if os.path.isfile(ctxf):
        age_c = (time.time() - os.path.getmtime(ctxf)) / 86400
        ready = None
        try:
            import json
            with open(os.path.join(root, "08_驾驶舱", "_数据摘要.json"), encoding="utf-8") as f:
                ready = (json.load(f).get("context") or {})
        except Exception:  # noqa: BLE001
            pass
        if ready and not ready.get("ready_for_weekly"):
            add("⚠", "经营上下文包", "周报还写不了：缺 %s" % "、".join(ready.get("must_have_missing") or ["?"]))
        else:
            add("✅" if age_c <= 3 else "⚠", "经营上下文包", "_经营上下文.md 已生成（%.0f 天前），周报可读" % age_c)
    else:
        add("⚠", "经营上下文包", "没有 _经营上下文.md → 重跑 compute_metrics.py（自动周报 / CEO 助手先读这份）")

    html = os.path.join(root, "08_驾驶舱", "CEO总览.html")
    if not os.path.isfile(html):
        # 兼容自定义交付名（如「某公司经营驾驶舱.html」）：自动匹配 08_驾驶舱 下任意 .html
        _bd = os.path.join(root, "08_驾驶舱")
        _cands = sorted(f for f in os.listdir(_bd) if f.endswith(".html")) if os.path.isdir(_bd) else []
        if _cands:
            html = os.path.join(_bd, _cands[0])
    if os.path.isfile(html):
        age_d = (time.time() - os.path.getmtime(html)) / 86400
        add("✅" if age_d <= 3 else "⚠", "CEO 总览看板", "已生成（%.0f 天前更新）" % age_d)
        with open(html, encoding="utf-8", errors="ignore") as f:
            htxt = f.read()
        miss_b = [n for n, _, _ in boards if n not in htxt]
        if miss_b:
            add("⚠", "看板结构", "旧版看板（缺少：%s）→ 重新运行 compute_metrics + build_dashboard 升级为六板块" % "、".join(miss_b))
        else:
            add("✅", "看板结构", "六个板块齐全（左侧菜单）")
    else:
        add("❌", "CEO 总览看板", "没生成 → 对 AI Agent 说「做个 CEO 看板」")

    n_rep = 0
    for sub in ("日报", "周报", "归因", "复盘"):
        n_rep += len([f for f in docs_in(os.path.join(root, "09_经营分析", sub)) if f.endswith(".md")])
    add("✅" if n_rep else "❌", "经营分析", "已有 %d 份日报/周报/归因/复盘" % n_rep if n_rep else "还没有，说「分析一下今天的生意」")

    prof = find_profile(root)
    if prof:
        with open(prof, encoding="utf-8", errors="ignore") as f:
            has_thr = "预警阈值" in f.read()
        add("✅" if has_thr else "⚠", "预警阈值", "档案里有「预警阈值」节（改成你们自己的口径更好）" if has_thr else "档案没有预警阈值节，会用默认值（达成率<70% / 退款率>15% / 可售<2周）")

    add("➖", "定时任务", "需人工确认：在 AI Agent 自动化列表里看有没有「每日经营简报」，且已收到至少 1 次")

    plan = os.path.join(root, "10_落地计划", "30天落地计划.md")
    if not os.path.isfile(plan):
        add("❌", "30 天落地计划", "没有 10_落地计划/30天落地计划.md")
    else:
        rows = ok = 0
        with open(plan, encoding="utf-8", errors="ignore") as f:
            for ln in f:
                if "|" in ln and ("☐" in ln or "☑" in ln or "✅" in ln):
                    cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                    if len(cells) >= 3:
                        rows += 1
                        if is_filled(cells[1]) and is_filled(cells[2]):
                            ok += 1
        if rows == 0:
            add("⚠", "30 天落地计划", "文件在，但没有识别到任务行")
        elif ok == rows:
            add("✅", "30 天落地计划", "%d 条任务都有责任人和截止日期" % rows)
        else:
            add("⚠", "30 天落地计划", "%d/%d 条有责任人+日期，其余补完才算落地" % (ok, rows))


def main():
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="知识库体检 + 上线自检")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--part", choices=["kb", "board", "all"], default="all")
    ap.add_argument("--today", default="", help="覆盖今天日期 YYYY-MM-DD（演示 / 测试用）")
    args = ap.parse_args()
    root = os.path.abspath(os.path.expanduser(args.dir))
    if not os.path.isdir(root):
        print("[错误] 目录不存在：%s" % root)
        return 1
    today = to_date(args.today) if args.today else date.today()

    if args.part in ("kb", "all"):
        check_kb(root)
        results.append(("", "", ""))
    if args.part in ("board", "all"):
        check_board(root, today)

    print("# 体检结果 · %s\n" % os.path.basename(root))
    for lv, item, note in results:
        if not lv:
            print()
            continue
        print("%s %s%s" % (lv, item, "：" + note if note else ""))
    flags = [r for r in results if r[0] in ("❌", "⚠")]
    bad = sum(1 for r in results if r[0] == "❌")
    print("\n汇总：%d 项待处理（❌ %d / ⚠ %d）" % (len(flags), bad, len(flags) - bad))
    return 0


if __name__ == "__main__":
    sys.exit(main())
