#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ingest_text.py — 口语播报 → 结构化记录 → 追加进「表1 每日销售明细」（管道①）。

店长在群里随口一句（语音转写一坨也行），脚本负责容错解析。
核心纪律：先预览、不猜、不填 0、缺必填字段不写入、重复不重复写。

纯 Python 标准库，零依赖。

用法（两步走，不会交互提问，AI Agent 里直接这样调）：
  # 第 1 步：预览（默认，不写文件）
  python ingest_text.py --target "C:/.../07_经营数据/表1_每日销售明细.csv" --text "今天天猫卖了12万3千，270单，退了1万1，投了2万"
  # 第 2 步：用户确认后，加 --yes 真正写入
  python ingest_text.py --target "..." --text "..." --yes

  多条：--file 播报.txt（一行一条），或 --text 里用换行 / 分号分隔
  日期兜底：--date 2026-10-05（文本里没写日期时用；不给就按"今天"并在预览里标注）
  覆盖同日同渠道已有记录：--replace

解析能力：
  · 中文金额：12万3千=123000  1万1=11000  3万5=35000  五万六千=56000  8.6万=86000  4千=4000
  · 日期：今天/昨天/前天/10月7号/10-07/2026-10-07/十月七号
  · 渠道别名：淘宝→天猫、门店/直营→线下、企微/小程序→私域 …（见 _common.py）
  · 顺序打乱也认（按关键词）；也认「日期 渠道 销售额 订单数 退款额 投放花费」的纯数字位置格式
必填：日期、渠道、销售额、订单数。退款额/投放花费没提就留空（不是 0），预览里会标出来。
"""
import argparse
import os
import re
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (NUM_RUN, channel_style, _CN_DIGIT, force_utf8_stdout, find_channel_in_text,  # noqa: E402
                     monday_of, norm_channel, parse_cn_number, read_csv, to_date, week_label, write_csv, detect_table)

REQUIRED = ["日期", "渠道", "销售额", "订单数"]
OPTIONAL = ["退款额", "投放花费", "访客数", "新客数"]
FIELD_ORDER = ["销售额", "订单数", "退款额", "投放花费"]       # 纯数字位置格式的顺序

SALES_KEYS = r"销售额|销售|成交额|成交|gmv|营业额|流水|卖了|卖|收了|做了"
REFUND_KEYS = r"退款额|退货额|退款|退货|退了|退"
SPEND_KEYS = r"投放花费|投放费用|广告费|花费|消耗|投放|投了|投"
ORDER_KEYS = r"订单数|订单量|订单|单量|单数"
VISITOR_KEYS = r"访客数|访客|uv|流量"
NEWCUST_KEYS = r"新客数|新客|新用户"
FILLER = r"(?:是|为|了|约|大约|大概|共|有|达到|:|：|=)*"

ZERO_SPEND = re.compile(r"(?:没投|未投|无投放|不投|没有投放|没做投放|投放\s*0|花费\s*0)")
MONTH_DAY = re.compile(r"(?:(\d{4})\s*[-/年]\s*)?(\d{1,2})\s*[-/月]\s*(\d{1,2})\s*[号日]?")
CN_MONTH_DAY = re.compile(r"([零一二两三四五六七八九十]{1,3})月\s*([零一二两三四五六七八九十]{1,3}|\d{1,2})\s*[号日]")


def cn_small_int(s):
    """十 / 十二 / 二十 / 三十一 → int"""
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, _, b = s.partition("十")
        hi = _CN_DIGIT.get(a, 1) if a else 1
        lo = _CN_DIGIT.get(b, 0) if b else 0
        return hi * 10 + lo
    v = 0
    for ch in s:
        if ch not in _CN_DIGIT:
            return None
        v = v * 10 + _CN_DIGIT[ch]
    return v


def parse_date_in_text(text, fallback=None):
    """返回 (date 或 None, 命中的原文片段 或 None, 是否用了兜底)"""
    today = fallback or date.today()
    for word, delta in (("前天", 2), ("昨天", 1), ("昨日", 1), ("今天", 0), ("今日", 0)):
        if word in text:
            return today - timedelta(days=delta), word, False
    m = CN_MONTH_DAY.search(text)
    if m:
        mo, dy = cn_small_int(m.group(1)), cn_small_int(m.group(2))
        if mo and dy:
            try:
                return date(today.year, mo, dy), m.group(0), False
            except ValueError:
                pass
    m = MONTH_DAY.search(text)
    if m:
        y = int(m.group(1)) if m.group(1) else today.year
        try:
            return date(y, int(m.group(2)), int(m.group(3))), m.group(0), False
        except ValueError:
            pass
    return None, None, True


def _next_char(text, pos):
    return text[pos:pos + 1]


def find_amount(text, keys, deny_next="单件人个笔次"):
    """关键词后面的金额/数量 → (值, 命中区间)。后面紧跟「单/件/人」说明是个数不是金额，跳过。"""
    pat = re.compile(r"(?:%s)\s*%s\s*(%s)" % (keys, FILLER, NUM_RUN), re.I)
    for m in pat.finditer(text):
        nxt = _next_char(text, m.end(1))
        if nxt and nxt in deny_next:          # 注意：空串 "" in 任何字符串都是 True，必须先判非空
            continue
        v = parse_cn_number(m.group(1))
        if v is not None:
            return v, (m.start(), m.end())
    return None, None


def find_orders(text):
    """「270单」「八十单」「订单270」「订单数是270」→ (值, 命中区间)"""
    for m in re.finditer(r"(%s)\s*(?:笔订单|个订单|单)" % NUM_RUN, text):
        before = text[max(0, m.start() - 2):m.start()]
        if "退" in before:                       # 「退了3单」是退款笔数，不是订单数
            continue
        v = parse_cn_number(m.group(1))
        if v is not None:
            return v, (m.start(), m.end())
    m = re.search(r"(?:%s)\s*%s\s*(%s)" % (ORDER_KEYS, FILLER, NUM_RUN), text)
    if m:
        v = parse_cn_number(m.group(1))
        if v is not None:
            return v, (m.start(), m.end())
    return None, None


def _blank(text, span):
    s, e = span
    return text[:s] + " " * (e - s) + text[e:]


def parse_one(text, fallback_date=None):
    rec, notes = {}, []
    work = text

    d, hit, used_fallback = parse_date_in_text(text, fallback_date)
    if d:
        rec["日期"] = d.isoformat()
        work = work.replace(hit, " " * len(hit), 1)
    ch, hit_ch = find_channel_in_text(work)
    if ch:
        rec["渠道"] = ch
        work = work.replace(hit_ch, " " * len(hit_ch), 1)

    # ---- 关键词模式：命中一个就把那段文字抹掉，剩下的才是"没带标签的数字" ----
    v, sp = find_amount(work, SALES_KEYS)
    if v is not None:
        rec["销售额"] = v
        work = _blank(work, sp)
    v, sp = find_orders(work)
    if v is not None:
        rec["订单数"] = v
        work = _blank(work, sp)
    v, sp = find_amount(work, REFUND_KEYS)
    if v is not None:
        rec["退款额"] = v
        work = _blank(work, sp)
    z = ZERO_SPEND.search(work)
    if z:
        rec["投放花费"] = 0
        work = _blank(work, z.span())
    else:
        v, sp = find_amount(work, SPEND_KEYS)
        if v is not None:
            rec["投放花费"] = v
            work = _blank(work, sp)
    v, sp = find_amount(work, VISITOR_KEYS)
    if v is not None:
        rec["访客数"] = v
        work = _blank(work, sp)
    v, sp = find_amount(work, NEWCUST_KEYS)
    if v is not None:
        rec["新客数"] = v
        work = _blank(work, sp)

    # ---- 位置模式：没带标签的数字，按「销售额 订单数 退款额 投放花费」顺序补给还缺的字段 ----
    missing_fields = [k for k in FIELD_ORDER if k not in rec]
    if missing_fields:
        toks = [t for t in re.findall(NUM_RUN, work) if re.search(r"[0-9零〇一二两三四五六七八九]", t)]
        toks = [t for t in toks if parse_cn_number(t) is not None]
        used = False
        for name, t in zip(missing_fields, toks):
            rec[name] = parse_cn_number(t)
            used = True
        if used:
            notes.append("有数字没带标签，已按「销售额 订单数 退款额 投放花费」的顺序对号入座，请核对")

    for k in list(rec):
        if isinstance(rec[k], float) and rec[k].is_integer():
            rec[k] = int(rec[k])
    if "日期" not in rec and used_fallback:
        fb = fallback_date or date.today()
        rec["日期"] = fb.isoformat()
        notes.append("文本里没写日期，按 %s 处理" % fb.isoformat())
    rec["_notes"] = notes
    return rec


def split_texts(chunks):
    out = []
    for c in chunks:
        for line in re.split(r"[\r\n；;]+", c):
            line = line.strip()
            if line:
                out.append(line)
    return out


def main():
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="口语播报解析入表（先预览，--yes 才写入）")
    ap.add_argument("--target", required=True, help="目标 CSV（表1 每日销售明细）")
    ap.add_argument("--text", default="")
    ap.add_argument("--file", default="", help="播报文本文件，一行一条")
    ap.add_argument("--stdin", action="store_true")
    ap.add_argument("--date", default="", help="没写日期时用的兜底日期 YYYY-MM-DD（默认今天）")
    ap.add_argument("--yes", action="store_true", help="确认写入（不加就只预览）")
    ap.add_argument("--replace", action="store_true", help="同日同渠道已存在时覆盖（默认跳过并提示）")
    args = ap.parse_args()

    chunks = []
    if args.text:
        chunks.append(args.text)
    if args.file:
        p = os.path.abspath(os.path.expanduser(args.file))
        if not os.path.isfile(p):
            print("[错误] 文件不存在：%s" % p)
            return 1
        chunks.append(open(p, "r", encoding="utf-8-sig", errors="ignore").read())
    if args.stdin:
        chunks.append(sys.stdin.read())
    texts = split_texts(chunks)
    if not texts:
        print("[错误] 没有待解析文本，请用 --text / --file / --stdin 之一")
        return 1

    target = os.path.abspath(os.path.expanduser(args.target))
    if not os.path.isfile(target):
        print("[错误] 目标 CSV 不存在：%s" % target)
        return 1
    if detect_table(target) != "sales":
        print("[提示] 口语播报目前只支持「表1 每日销售明细」。")
        print("      其它表（商品/会员/内容）请用 import_table.py 导入文件，或让 AI Agent 整理后追加。")
        return 3

    fallback = None
    if args.date:
        try:
            fallback = datetime.strptime(args.date, "%Y-%m-%d").date()
        except ValueError:
            print("[错误] --date 格式应为 YYYY-MM-DD")
            return 1

    header, body = read_csv(target)
    idx = {h.strip(): i for i, h in enumerate(header)}
    for need in REQUIRED:
        if need not in idx:
            print("[错误] 目标表缺少列「%s」，不是标准的表1。表头：%s" % (need, ",".join(header)))
            return 1

    # 已有记录索引 (日期, 标准渠道) -> 行号
    existing = {}
    first_date = None
    for n, r in enumerate(body):
        try:
            dd = to_date(r[idx["日期"]])
        except IndexError:
            continue
        if dd:
            existing[(dd.isoformat(), norm_channel(r[idx["渠道"]]))] = n
            first_date = dd if first_date is None or dd < first_date else first_date

    style = channel_style(r[idx["渠道"]] for r in body if idx["渠道"] < len(r))
    records = []
    seen_in_batch = set()
    for t in texts:
        rec = parse_one(t, fallback)
        rec["_原文"] = t
        missing = [k for k in REQUIRED if k not in rec]
        if missing:
            rec["_状态"] = "待补：" + "、".join(missing)
        else:
            key = (rec["日期"], norm_channel(rec["渠道"]))
            rec["渠道"] = style.get(norm_channel(rec["渠道"]), rec["渠道"])   # 表里叫「线下门店」就写「线下门店」
            if key in seen_in_batch:
                rec["_状态"] = "本批内重复，跳过"
                records.append(rec)
                continue
            seen_in_batch.add(key)
            if key in existing:
                rec["_状态"] = "覆盖已有" if args.replace else "重复，跳过（同日同渠道已有，加 --replace 可覆盖）"
                rec["_dup_row"] = existing[key]
            else:
                rec["_状态"] = "可写入"
        records.append(rec)

    # ---------------- 预览 ----------------
    print("解析结果（目标表：%s）" % os.path.basename(target))
    print("| # | 日期 | 渠道 | 销售额 | 订单数 | 退款额 | 投放花费 | 状态 |")
    print("|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(records, 1):
        def cell(k):
            return str(r[k]) if k in r else "（未提及）" if k in OPTIONAL else "—"
        print("| %d | %s | %s | %s | %s | %s | %s | %s |" % (
            i, r.get("日期", "—"), r.get("渠道", "—"), cell("销售额"), cell("订单数"),
            cell("退款额"), cell("投放花费"), r["_状态"]))
    for i, r in enumerate(records, 1):
        for n in r["_notes"]:
            print("  · 第%d条：%s" % (i, n))
        if r["_状态"].startswith("待补"):
            print("  · 第%d条原文「%s」→ %s。请补一句再提交，不会猜、不会填 0。" % (i, r["_原文"], r["_状态"]))
    blanks = [i for i, r in enumerate(records, 1) if r["_状态"] in ("可写入", "覆盖已有") and
              ("退款额" not in r or "投放花费" not in r)]
    if blanks:
        print("  · 第%s条的「退款额/投放花费」没提到，会留空（留空≠0，不会污染均值）。" %
              "、".join(map(str, blanks)))

    writable = [r for r in records if r["_状态"] in ("可写入", "覆盖已有")]
    if not args.yes:
        print("\n【预览模式】还没写入任何数据。可写入 %d 条 / 共 %d 条。" % (len(writable), len(records)))
        print("确认无误后，加 --yes 重跑一次即真正写入。")
        return 0
    if not writable:
        print("\n没有可写入的记录，未改动文件。")
        return 0

    # ---------------- 写入 ----------------
    if first_date is None:
        first_date = min(datetime.strptime(r["日期"], "%Y-%m-%d").date() for r in writable)
    first_monday = monday_of(first_date)
    rows = [list(r) + [""] * (len(header) - len(r)) for r in body]
    written = replaced = 0
    for r in writable:
        row = [""] * len(header)
        for k, v in r.items():
            if k in idx and not k.startswith("_"):
                row[idx[k]] = v
        d = datetime.strptime(r["日期"], "%Y-%m-%d").date()
        if "周次" in idx:
            row[idx["周次"]] = week_label(d, first_monday)
        if "月份" in idx:
            row[idx["月份"]] = d.strftime("%Y-%m")
        if "_dup_row" in r:
            rows[r["_dup_row"]] = row
            replaced += 1
        else:
            rows.append(row)
            written += 1
    write_csv(target, header, rows)
    skipped = len(records) - len(writable)
    print("\n[完成] 新增 %d 条，覆盖 %d 条，跳过 %d 条 → %s" % (written, replaced, skipped, target))
    print("下一步：python compute_metrics.py 重算指标 → python build_dashboard.py 刷新看板。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
