#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
import_table.py — 把 ERP/POS/电商后台导出的 Excel/CSV 导入标准经营数据表（管道③）。

做四件事：字段映射 → 渠道/日期/金额归一 → 同键去重 → 对账。
默认只预览，不写文件；确认映射对了，加 --yes 才写入。

纯 Python 标准库（有 openpyxl 会自动用，没有也能读 xlsx）。

用法：
  # 预览：看字段怎么对上、渠道名怎么归一、行数和合计金额
  python import_table.py --source "C:/.../ERP导出_W13.xlsx" --target "C:/.../07_经营数据/表1_每日销售明细.csv"
  # 确认后写入
  python import_table.py --source "..." --target "..." --yes
  # 同键已存在时覆盖（默认跳过）：加 --replace
  # 手动指定映射（自动对不上时）：--map "成交金额=销售额" --map "店铺名称=渠道"
  # 多个工作表：--sheet "日明细"

目标表按文件名自动识别（表1 每日销售 / 表2 商品动销 / 表3 会员 / 表4 内容投放）。
表4（内容投放笔记）的数据通常来自「笔记同步表」导出（内容数据中台），列名对不上用 --map。
表5 外部机会 / 表6 经营决策卡 / 行动日志 体量小，由 AI 直接追加，不走本脚本。
"""
import argparse
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (FIELD_ALIASES, TABLE_SPECS, detect_table, force_utf8_stdout, monday_of,  # noqa: E402
                     norm_channel, channel_style, norm_key, read_csv, read_table_any, to_date, to_num, week_label, write_csv)

KIND_NAME = {"sales": "表1 每日销售明细", "sku": "表2 商品动销周表", "member": "表3 会员运营表", "content": "表4 内容投放笔记"}


def auto_map(src_header, target_cols, manual):
    """target 列名 → src 列下标。先精确、后包含；手动映射优先。"""
    nk = [norm_key(h) for h in src_header]
    used, mapping = set(), {}
    for sname, tname in manual.items():
        for i, h in enumerate(src_header):
            if h.strip() == sname.strip() and tname in target_cols:
                mapping[tname] = i
                used.add(i)
    for t in target_cols:
        if t in mapping:
            continue
        cands = [norm_key(c) for c in FIELD_ALIASES.get(t, [t])]
        if norm_key(t) not in cands:
            cands.insert(0, norm_key(t))
        hit = None
        for c in cands:                       # 精确
            for i, h in enumerate(nk):
                if i not in used and h == c:
                    hit = i
                    break
            if hit is not None:
                break
        if hit is None:
            for c in cands:                   # 包含（≥2 字，避免 "日" 之类误伤）
                if len(c) < 2:
                    continue
                for i, h in enumerate(nk):
                    if i not in used and h and c in h:
                        hit = i
                        break
                if hit is not None:
                    break
        if hit is not None:
            mapping[t] = hit
            used.add(hit)
    return mapping


def fmt_money(v):
    if v is None:
        return "—"
    return "{:,.0f}".format(v)


def main():
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="Excel/CSV 导入标准经营数据表（先预览，--yes 才写入）")
    ap.add_argument("--source", required=True, help="后台导出的 xlsx / csv")
    ap.add_argument("--target", required=True, help="目标标准表 CSV（07_经营数据 下的表1~表4）")
    ap.add_argument("--sheet", default="", help="xlsx 工作表名（默认第一个）")
    ap.add_argument("--map", action="append", default=[], help="手动映射 源列=目标列，可多次")
    ap.add_argument("--yes", action="store_true", help="确认写入")
    ap.add_argument("--replace", action="store_true", help="同键已存在时覆盖（默认跳过）")
    args = ap.parse_args()

    src = os.path.abspath(os.path.expanduser(args.source))
    tgt = os.path.abspath(os.path.expanduser(args.target))
    for p, nm in ((src, "源文件"), (tgt, "目标表")):
        if not os.path.isfile(p):
            print("[错误] %s不存在：%s" % (nm, p))
            return 1
    kind = detect_table(tgt)
    if kind in ("opp", "decision", "log", "goal", "meeting"):
        print("[提示] 「%s」是小体量的人工/AI 维护表（经营目标 / 周会结论 / 外部机会 / 经营决策卡 / 行动日志），不走 Excel 导入。"
              % os.path.basename(tgt))
        print("      直接对 AI Agent 说「本月目标改成1300万，周会定的」「把今天周会的结论记下来」「把这个机会记进外部机会表」，由 AI 追加一行。")
        return 1
    if kind not in TABLE_SPECS:
        print("[错误] 认不出目标表类型（文件名需含：每日销售/商品动销/会员/内容投放 或 表1~表4）：%s" % os.path.basename(tgt))
        return 1
    spec = TABLE_SPECS[kind]

    manual = {}
    for m in args.map:
        if "=" in m:
            a, b = m.split("=", 1)
            manual[a.strip()] = b.strip()

    t_header, t_body = read_csv(tgt)
    t_header = [h.strip() for h in t_header]
    s_header, s_rows = read_table_any(src, args.sheet or None)
    if not s_header:
        print("[错误] 源文件是空的：%s" % src)
        return 1

    auto_cols = [h for h in t_header if h not in ("周次", "月份") and not h.endswith("(%)")]
    mapping = auto_map(s_header, auto_cols, manual)

    # ---------------- 映射报告 ----------------
    print("目标：%s　来源：%s（%d 行）" % (KIND_NAME[kind], os.path.basename(src), len(s_rows)))
    print("\n字段映射（源文件列 → 标准列）")
    print("| 标准列 | 源文件列 | 备注 |")
    print("|---|---|---|")
    for t in auto_cols:
        if t in mapping:
            same = "" if norm_key(s_header[mapping[t]]) == norm_key(t) else "别名对上"
            print("| %s | %s | %s |" % (t, s_header[mapping[t]], same))
        else:
            tag = "**必填缺失**" if t in spec["required"] else "留空"
            print("| %s | （没找到） | %s |" % (t, tag))
    unmapped = [h for i, h in enumerate(s_header) if i not in mapping.values() and h]
    if unmapped:
        print("\n源文件里没用到的列：%s" % "、".join(unmapped))
    miss_req = [t for t in spec["required"] if t not in mapping]
    if miss_req:
        print("\n[停止] 必填列没对上：%s。请用 --map \"源列名=标准列名\" 手动指定后重跑。" % "、".join(miss_req))
        return 2

    # ---------------- 逐行转换 ----------------
    idx_t = {h: i for i, h in enumerate(t_header)}
    date_cols, ch_cols, num_cols = spec["date_cols"], spec["channel_cols"], spec["num_cols"]
    good, bad = [], []
    alias_changes = {}
    style = {}
    for c in ch_cols:
        if c in idx_t:
            style.update(channel_style(r[idx_t[c]] for r in t_body if idx_t[c] < len(r)))
    for n, r in enumerate(s_rows, 2):
        row = {}
        for t, ci in mapping.items():
            v = r[ci] if ci < len(r) else None
            if t in date_cols:
                row[t] = to_date(v)
            elif t in ch_cols:
                raw = str(v).strip() if v is not None else ""
                std = norm_channel(raw)
                std = style.get(std, std)
                if raw and std != raw:
                    alias_changes[raw] = std
                row[t] = std
            elif t in num_cols:
                row[t] = to_num(v)
            else:
                row[t] = "" if v is None else str(v).strip()
        reason = None
        if any(str(c).strip() in ("合计", "总计", "小计", "汇总", "合 计") for c in r if c is not None):
            bad.append((n, "合计 / 汇总行（已自动忽略，不会进表）"))
            continue
        for key in spec["required"]:
            val = row.get(key)
            if val is None or val == "":
                reason = "缺「%s」" % key
                break
        if reason:
            bad.append((n, reason))
            continue
        good.append(row)

    # ---------------- 去重 ----------------
    def keyof(rowdict):
        parts = []
        for k in spec["key"]:
            v = rowdict.get(k)
            if k in ch_cols:
                v = norm_channel(v)          # 比对时用标准名，写入时才用表里已有的叫法
            parts.append(v.isoformat() if isinstance(v, date) else str(v))
        return tuple(parts)

    existing = {}
    for n, r in enumerate(t_body):
        d = {}
        for k in spec["key"]:
            if k in idx_t and idx_t[k] < len(r):
                v = r[idx_t[k]]
                if k in date_cols:
                    dd = to_date(v)
                    d[k] = dd
                elif k in ch_cols:
                    d[k] = norm_channel(v)
                else:
                    d[k] = str(v).strip()
        existing[keyof(d)] = n
    to_add, to_replace, dup_skip, batch_seen = [], [], 0, set()
    for row in good:
        k = keyof(row)
        if k in batch_seen:
            dup_skip += 1
            continue
        batch_seen.add(k)
        if k in existing:
            if args.replace:
                to_replace.append((existing[k], row))
            else:
                dup_skip += 1
        else:
            to_add.append(row)

    # ---------------- 对账报告 ----------------
    print("\n清洗结果")
    if alias_changes:
        print("- 渠道名归一：" + "；".join("%s → %s" % (a, b) for a, b in sorted(alias_changes.items())))
    dcol = date_cols[0]
    ds = [r[dcol] for r in good if r.get(dcol)]
    if ds:
        print("- 日期范围：%s ~ %s" % (min(ds).isoformat(), max(ds).isoformat()))
    print("- 源文件 %d 行：可导入 %d 行（新增 %d，覆盖 %d），因已存在/重复跳过 %d 行，格式有问题 %d 行" % (
        len(s_rows), len(good), len(to_add), len(to_replace), dup_skip, len(bad)))
    for n, why in bad[:8]:
        print("  · 源文件第 %d 行：%s" % (n, why))
    money_col = {"sales": "销售额", "sku": "周销售额", "content": "引导成交额"}.get(kind)
    if money_col and money_col in mapping:
        src_total = sum((r.get(money_col) or 0) for r in good)
        print("- 对账：%s 合计 %s 元（请与后台报表核对）" % (money_col, fmt_money(src_total)))
    if kind == "sales" and good:
        chs = sorted({r["渠道"] for r in good})
        print("- 涉及渠道：%s" % "、".join(chs))

    if not args.yes:
        print("\n【预览模式】还没写入任何数据。确认映射和对账都没问题，加 --yes 重跑即写入。")
        return 0
    if not to_add and not to_replace:
        print("\n没有需要写入的行，未改动文件。")
        return 0

    # ---------------- 写入 ----------------
    all_dates = [to_date(r[idx_t[date_cols[0]]]) for r in t_body if date_cols[0] in idx_t and idx_t[date_cols[0]] < len(r)]
    all_dates = [d for d in all_dates if d] + [r[date_cols[0]] for r in to_add + [x[1] for x in to_replace]]
    first_monday = monday_of(min(all_dates)) if all_dates else None

    def build(row):
        out = [""] * len(t_header)
        for t, i in idx_t.items():
            if t in row and row[t] is not None:
                v = row[t]
                if isinstance(v, date):
                    out[i] = v.isoformat()
                elif isinstance(v, float) and v.is_integer():
                    out[i] = int(v)
                else:
                    out[i] = v
        d0 = row.get(date_cols[0])
        if isinstance(d0, date):
            if "周次" in idx_t and first_monday:
                out[idx_t["周次"]] = week_label(d0, first_monday)
            if "月份" in idx_t:
                out[idx_t["月份"]] = d0.strftime("%Y-%m")
        return out

    rows = [list(r) + [""] * (len(t_header) - len(r)) for r in t_body]
    for n, row in to_replace:
        rows[n] = build(row)
    for row in to_add:
        rows.append(build(row))
    write_csv(tgt, t_header, rows)
    print("\n[完成] 新增 %d 行，覆盖 %d 行 → %s" % (len(to_add), len(to_replace), tgt))
    print("下一步：python compute_metrics.py 重算指标 → python build_dashboard.py 刷新看板。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
