#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
compute_metrics.py — 读经营数据表 → 算派生指标 → 输出看板数据源 JSON（管道的"自动算"那一步）。

纯 Python 标准库，零依赖。自动识别表（按文件名关键词）与字段（按中文表头别名），
渠道名自动归一（线下门店/线下直营 → 线下；私域小程序/企微 → 私域 ……）。

数据 → 六个看板（静态起步与动态运行共用同一套结构）：
  经营总览  ← 表1 每日销售明细       （日度：今日成交/消耗/ROI、本月目标/完成率/缺口）
  商品经营  ← 表2 商品动销周表       （日/周：SKU 成交、销售贡献、转化、退款、重点商品）
  内容渠道  ← 表1 + 表3 + 表4        （日/周：高价值笔记、人群场景、商访、加购、成交、投放 ROI）
  外部机会  ← 表5 外部机会验证表     （周度：候选人群、场景、新需求、验证状态）
  组织执行  ← 决策与行动日志         （日/周：核心项目、任务负责人、完成状态、异常）
  CEO 决策  ← 表6 经营决策卡 + 全部预警（周度：高价值动作、经营风险、待决策、下周优先级）

用法：
  python compute_metrics.py --data-dir "C:/.../07_经营数据"
  python compute_metrics.py --data-dir "..." --out "C:/.../08_驾驶舱/_数据摘要.json" --company "某品牌"
  python compute_metrics.py --data-dir "..." --daily-target 430000 --monthly-target 13000000 --asof 2026-10-16

目标：不传时读工作区根目录 _企业档案.md 的「日销售目标」「月销售目标」；只填其一时另一个按天数折算。
--asof：用来判断"数据多久没更新""行动是否逾期""验证是否到期"，默认今天。

输出：
  <out>                      _数据摘要.json   （看板数据源，供 build_dashboard.py 使用）
  <out 同目录>/_指标速览.md   给人看的一页速览
"""
import argparse
import calendar
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (find_profile, force_utf8_stdout, norm_channel, norm_key,  # noqa: E402
                     parse_cn_number, read_csv, read_profile_value, to_date, to_num)
import goals_context as gc  # noqa: E402  目标 / 周会结论 / 经营上下文包

# ---------- 表识别（命中关键词即归类，先具体后宽泛；决策卡必须排在行动日志前） ----------
TABLE_PATTERNS = [
    ("goal", ["经营目标", "目标台账", "表0"]),
    ("meeting", ["周会结论", "周会纪要", "表7"]),
    ("decision", ["经营决策卡", "决策卡", "表6"]),
    ("opp", ["外部机会", "机会验证", "表5"]),
    ("log", ["决策", "行动日志"]),
    ("sales", ["每日销售", "销售明细", "日销售", "日经营明细", "表1"]),
    ("sku", ["商品动销", "动销", "sku", "表2"]),
    ("member", ["会员", "表3"]),
    ("content", ["内容投放", "笔记", "内容", "表4"]),
]

# ---------- 字段别名 ----------
ALIASES = {
    "date": ["日期", "周起始日", "发布日期", "统计日期", "日", "date"],
    "channel": ["渠道", "平台", "channel"],
    "visitors": ["访客数", "访客", "uv"],
    "orders": ["订单数", "订单", "单量", "orders"],
    "amount": ["销售额", "销售金额", "成交金额", "gmv", "金额", "amount"],
    "refund": ["退款额", "退货额", "退款", "退货"],
    "new_cust": ["新客数", "新客", "新客人数"],
    "spend": ["投放花费", "花费", "消耗", "广告花费", "spend"],
    "sku": ["sku", "商品", "商品名称", "品名", "款式"],
    "price": ["吊牌价", "单价", "零售价", "price"],
    "qty": ["周销量", "销量", "销售数量", "qty"],
    "stock": ["期末库存", "库存", "stock"],
    "arrival": ["本周到货", "到货"],
    "cart": ["加购数", "加购", "加购人数", "购物车"],
    "new_member": ["新增会员", "新增", "new_member"],
    "active_member": ["活跃会员", "活跃"],
    "repurchase": ["复购人数", "复购"],
    "private_gain": ["私域净增", "私域"],
    "title": ["笔记标题", "标题", "内容名称", "名称", "title"],
    "scene": ["场景词", "关键词"],
    "persona": ["人群切片", "目标人群", "人群标签", "人群"],
    "acct": ["账号类型", "账号"],
    "form": ["形式", "笔记类型"],
    "main_sku": ["主推sku", "主推", "关联商品"],
    "impression": ["曝光量", "曝光", "展现", "impression"],
    "like": ["点赞", "赞"],
    "fav": ["收藏"],
    "comment": ["评论"],
    "pv": ["商访", "商品访客", "商品访客数", "商品页访客", "进店访客", "商详访客"],
    "note_cart": ["加购", "加购数", "加购人数", "购物车"],
    "note_orders": ["成交订单数", "引导成交订单", "成交订单", "成交笔数"],
    "gmvi": ["引导成交额", "引导成交", "成交额", "成交"],
}

# 行动日志里算"已闭环"的状态（文档约定：已闭环 / 已完成 都算闭环）
CLOSED_STATUS = {"已闭环", "已完成", "已验证", "已关闭", "完成", "已发生", "已取消", "已终止", "已放弃"}
# 不当成待办的类型（战略是方向，不是待办）
NON_TODO_TYPES = {"战略", "复盘", "判断"}

# 外部机会 / 决策卡 状态集合
OPP_OPEN = {"待验证", "验证中"}
OPP_DONE = {"已验证", "已证伪", "暂缓"}
DEC_PENDING = {"待决策"}
DEC_ACTIVE = {"已决策", "执行中"}
DEC_CLOSED = {"已验证", "已放弃"}
TRADEOFFS = ["继续", "增加", "改善", "停止"]
PRIO_RANK = {"P1": 1, "P2": 2, "P3": 3}

RECENT_WEEKS = 4        # SKU 动销用"近 N 周"，避免新品爬坡、断货期把均值拉偏

BOARD_OVERVIEW, BOARD_PRODUCT, BOARD_CONTENT = "经营总览", "商品经营", "内容渠道"
BOARD_OPP, BOARD_EXEC, BOARD_DECISION = "外部机会", "组织执行", "CEO 决策"


def detect_table(fname):
    low = fname.lower()
    for kind, pats in TABLE_PATTERNS:
        for p in pats:
            if p.lower() in low:
                return kind
    return None


def pick(headers, *keys):
    """在表头里找第一个匹配的列下标，找不到返回 None（先精确、后包含）"""
    normed = [norm_key(h) for h in headers]
    for k in keys:
        for cand in ALIASES.get(k, [k]):
            c = norm_key(cand)
            for i, h in enumerate(normed):
                if h == c:
                    return i
        for cand in ALIASES.get(k, [k]):
            c = norm_key(cand)
            for i, h in enumerate(normed):
                if c and len(c) >= 2 and c in h:
                    return i
    return None


def pct(new, old):
    if old in (None, 0) or new is None:
        return None
    return round((new - old) / abs(old) * 100, 1)


def cell(r, i):
    return r[i] if i is not None and i < len(r) else ""


def num(r, i, default=0.0):
    v = to_num(cell(r, i))
    return default if v is None else v


def opt_num(r, i):
    """可选数值列：列不存在或单元格为空 → None（不是 0）"""
    if i is None:
        return None
    return to_num(cell(r, i))


def txt(r, i):
    return str(cell(r, i) or "").strip()


def money(v):
    """金额口语化：≥1 万用「万」"""
    if v is None:
        return "—"
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    if abs(v) >= 10000:
        return "%.1f万" % (v / 10000)
    return "{:,.0f}".format(v)


def get_target(profile_path, label):
    raw = read_profile_value(profile_path, label) if profile_path else None
    if not raw:
        return None
    return parse_cn_number(re.sub(r"[^\d.万千亿kKwW零一二两三四五六七八九十百]", "", raw)) or None


# ============================== 主流程 ==============================

THR_REF = {"v": {"达成率": 70.0, "环比跌幅": 30.0, "退款率": 15.0, "可售周数": 2.0}}

# 每个周期的指标定义：(名称, 键, 单位, 越低越好)
KPI_DEFS = [
    ("成交额", "amount", "元", False),
    ("订单数", "orders", "单", False),
    ("客单价", "aov", "元", False),
    ("访客数", "visitors", "人", False),
    ("转化率", "cvr", "%", False),
    ("净成交（退款后）", "net", "元", False),
    ("退款率", "refund_rate", "%", True),
    ("消耗（投放花费）", "spend", "元", None),
    ("投放ROI", "roi", "", False),
    ("费比", "spend_ratio", "%", True),
    ("新客数", "new_cust", "人", False),
]


def metrics_of(recs):
    """一组「每日合计」→ 一组指标（缺数据的口径给 None，不拿 0 冒充）"""
    if not recs:
        return None
    a = sum(r["amount"] for r in recs)
    o = sum(r["orders"] for r in recs)
    rf = sum(r["refund"] for r in recs)
    sp = sum(r["spend"] for r in recs)
    vi = sum(r["visitors"] for r in recs)
    nc = sum(r.get("new_cust", 0) for r in recs)
    return {
        "amount": round(a, 2), "orders": o,
        "aov": round(a / o, 2) if o else None,
        "visitors": vi or None,
        "cvr": round(o / vi * 100, 2) if vi else None,
        "net": round(a - rf, 2),
        "refund_rate": round(rf / a * 100, 1) if a else None,
        "spend": round(sp, 2),
        "roi": round(a / sp, 2) if sp else None,
        "spend_ratio": round(sp / a * 100, 1) if a and sp else None,
        "new_cust": nc or None,
        "days": len(recs),
    }


def make_kpis(cur, comps):
    """cur: metrics_of 结果；comps: [(标签, metrics_of 结果或 None)] → KPI 卡列表"""
    out = []
    if not cur:
        return out
    for name, key, unit, lower in KPI_DEFS:
        v = cur.get(key)
        if v is None:
            continue
        cmps = []
        for label, base in comps:
            b = base.get(key) if base else None
            if b is None:
                cmps.append({"label": label, "pct": None, "kind": "pct"})
            elif unit == "%":
                cmps.append({"label": label, "pct": round(v - b, 2), "kind": "pp"})
            else:
                cmps.append({"label": label, "pct": pct(v, b), "kind": "pct"})
        out.append({"name": name, "value": v, "unit": unit, "lower_better": lower, "cmps": cmps})
    return out


def main():
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="计算经营派生指标（六个看板的数据源）")
    ap.add_argument("--data-dir", required=True, help="07_经营数据 目录")
    ap.add_argument("--out", default="", help="输出 JSON 路径（默认 <data-dir>/../08_驾驶舱/_数据摘要.json）")
    ap.add_argument("--company", default="")
    ap.add_argument("--daily-target", type=float, default=0, help="日销售目标（元）；不传则读 _企业档案.md")
    ap.add_argument("--monthly-target", type=float, default=0, help="月销售目标（元）；不传则读 _企业档案.md，再不行用日目标×当月天数")
    ap.add_argument("--days", type=int, default=7, help="渠道环比对比窗口天数")
    ap.add_argument("--content-days", type=int, default=28, help="内容渠道只看最近 N 天发布的笔记（0=全部）")
    ap.add_argument("--asof", default="", help="统计基准日 YYYY-MM-DD（默认今天），用于数据新鲜度、行动逾期、验证到期")
    ap.add_argument("--profile", default="", help="企业档案路径（默认自动向上找 _企业档案.md）")
    args = ap.parse_args()

    data_dir = os.path.abspath(os.path.expanduser(args.data_dir))
    if not os.path.isdir(data_dir):
        print("[错误] 目录不存在：%s" % data_dir)
        return 1
    out = args.out or os.path.join(os.path.dirname(data_dir), "08_驾驶舱", "_数据摘要.json")
    out = os.path.abspath(os.path.expanduser(out))
    os.makedirs(os.path.dirname(out), exist_ok=True)

    asof = date.today()
    if args.asof:
        try:
            asof = datetime.strptime(args.asof, "%Y-%m-%d").date()
        except ValueError:
            print("[错误] --asof 格式应为 YYYY-MM-DD")
            return 1

    profile_path = args.profile or find_profile(data_dir)
    company = args.company
    if not company and profile_path:
        company = read_profile_value(profile_path, "公司 / 品牌名") or ""
    company = company or "我的公司"

    daily_target = args.daily_target
    target_src = "命令行参数" if daily_target else ""
    if not daily_target:
        v = get_target(profile_path, "日销售目标")
        if v:
            daily_target, target_src = v, "企业档案"
    monthly_target_in = args.monthly_target or get_target(profile_path, "月销售目标") or 0
    # 预警阈值：默认值 + 企业档案「预警阈值」表里的覆盖（| 目标达成率 | < 80% | …）
    thr = {"达成率": 70.0, "环比跌幅": 30.0, "退款率": 15.0, "可售周数": 2.0}
    if profile_path:
        for key, label in (("达成率", "目标达成率"), ("环比跌幅", "渠道销售额环比"),
                           ("退款率", "渠道退款率"), ("可售周数", "SKU 可售周数")):
            raw = read_profile_value(profile_path, label)
            m = re.search(r"\d+(?:\.\d+)?", raw) if raw else None
            if m:
                thr[key] = float(m.group())
    THR_REF["v"] = thr
    if daily_target:
        print("日销售目标：%.0f 元/天（来源：%s）" % (daily_target, target_src))
    if monthly_target_in:
        print("月销售目标：%.0f 元（来源：%s；表0 有当月版本时以表0 为准）" % (monthly_target_in, "命令行参数" if args.monthly_target else "企业档案"))
    if not daily_target and not monthly_target_in:
        print("[提示] 没有日/月销售目标，达成率与目标缺口不计算。可在 _企业档案.md 填「日销售目标」「月销售目标」或加 --daily-target / --monthly-target")

    files = [f for f in sorted(os.listdir(data_dir)) if f.lower().endswith(".csv") and not f.startswith("_")]
    tables = {}
    for f in files:
        kind = detect_table(f)
        if kind and kind not in tables:
            tables[kind] = os.path.join(data_dir, f)
    print("[1/6] 识别到数据表：%s" % ("、".join(os.path.basename(p) for p in tables.values()) or "无"))
    alerts = []

    def add_alert(level, metric, text, board):
        alerts.append({"级别": level, "指标": metric, "说明": text, "看板": board})

    # ---------- 表0 经营目标 / 表7 周会结论（让 AI 知道“目标是多少、周会定了什么”） ----------
    goal_rows = gc.load_goals(tables.get("goal"), read_csv, to_date, parse_cn_number)
    meeting_rows = gc.load_meetings(tables.get("meeting"), read_csv, to_date)
    meet_sum = gc.meeting_summary(meeting_rows, asof)
    for lv, mt, tx in gc.meeting_alerts(goal_rows, meeting_rows, asof):
        add_alert(lv, mt, tx, BOARD_DECISION)
    goal_pick_month, goal_pick_week = None, None
    if goal_rows or meeting_rows:
        print("      表0 目标 %d 行 / 表7 周会结论 %d 条%s" % (
            len(goal_rows), len(meeting_rows),
            "（最近一次周会 %s）" % meet_sum["latest_date"] if meet_sum["latest_date"] else ""))

    # ---------- 表1 销售 ----------
    sales = []
    if "sales" in tables:
        h, rs = read_csv(tables["sales"])
        m = {"date": pick(h, "date"), "channel": pick(h, "channel"), "orders": pick(h, "orders"),
             "amount": pick(h, "amount"), "refund": pick(h, "refund"), "spend": pick(h, "spend"),
             "visitors": pick(h, "visitors"), "new_cust": pick(h, "new_cust")}
        for r in rs:
            d = to_date(cell(r, m["date"]))
            if d is None:
                continue
            sales.append({"date": d, "channel": norm_channel(cell(r, m["channel"])),
                          "orders": num(r, m["orders"]), "amount": num(r, m["amount"]),
                          "refund": num(r, m["refund"]), "spend": num(r, m["spend"]),
                          "visitors": num(r, m["visitors"]), "new_cust": num(r, m["new_cust"])})

    # 每日合计 + 每日渠道数（用来识别"最新一天渠道没报全"）
    daily_map, day_channels = {}, {}
    for s in sales:
        d = daily_map.setdefault(s["date"], {"date": s["date"], "amount": 0, "orders": 0, "refund": 0,
                                             "spend": 0, "visitors": 0, "new_cust": 0})
        for f in ("amount", "orders", "refund", "spend", "visitors", "new_cust"):
            d[f] += s[f]
        day_channels.setdefault(s["date"], set()).add(s["channel"])
    daily = sorted(daily_map.values(), key=lambda x: x["date"])

    partial = None
    if daily:
        cnts = [len(day_channels[d["date"]]) for d in daily]
        expected = max(set(cnts), key=cnts.count)            # 多数天有几个渠道
        all_ch = set().union(*day_channels.values())
        last = daily[-1]["date"]
        if len(day_channels[last]) < expected and len(daily) > 3:
            typical = set(c for c in all_ch if sum(1 for dd in day_channels.values() if c in dd) >= len(daily) * 0.5)
            miss = sorted(typical - day_channels[last])
            partial = {"date": last.isoformat(), "have": sorted(day_channels[last]), "missing": miss, "expected": expected}
            daily = daily[:-1]                              # 不全的最新日不进趋势/环比，避免误判"暴跌"
            add_alert("中", "数据完整性",
                      "%s 只有 %d/%d 个渠道有数据（缺：%s），该日暂不计入统计，补齐后自动计入" % (
                          last.isoformat(), len(day_channels[last]), expected, "、".join(miss) or "—"), BOARD_OVERVIEW)
    for d in daily:
        d["客单价"] = round(d["amount"] / d["orders"], 2) if d["orders"] else None
        d["退款率"] = round(d["refund"] / d["amount"] * 100, 1) if d["amount"] else None
        d["ROI"] = round(d["amount"] / d["spend"], 2) if d["spend"] else None
        d["达成率"] = round(d["amount"] / daily_target * 100, 1) if daily_target else None
        d["净成交"] = round(d["amount"] - d["refund"], 2)
        d["转化率"] = round(d["orders"] / d["visitors"] * 100, 2) if d["visitors"] else None
    # 7 日均线（成交额），趋势图叠加用
    for i, d in enumerate(daily):
        w = daily[max(0, i - 6):i + 1]
        d["ma7"] = round(sum(x["amount"] for x in w) / len(w), 2)

    # ---------- 渠道环比窗口（沿用旧口径：最近 N 天 vs 前 N 天） ----------
    dates = [d["date"] for d in daily]
    window = args.days
    if len(dates) >= 2:
        n_cur = min(window, max(1, len(dates) // 2))
        cur_dates = dates[-n_cur:]
        prev_dates = dates[-2 * n_cur:-n_cur] if len(dates) >= 2 * n_cur else []
    else:
        cur_dates, prev_dates = dates, []
    cur_set, prev_set = set(cur_dates), set(prev_dates)

    def agg(keys):
        a = {"amount": 0, "orders": 0, "refund": 0, "spend": 0, "visitors": 0}
        n = 0
        for d in daily:
            if d["date"] in keys:
                for f in a:
                    a[f] += d[f]
                n += 1
        a["days"] = n
        a["客单价"] = round(a["amount"] / a["orders"], 2) if a["orders"] else None
        a["退款率"] = round(a["refund"] / a["amount"] * 100, 1) if a["amount"] else None
        a["ROI"] = round(a["amount"] / a["spend"], 2) if a["spend"] else None
        a["日均销售额"] = round(a["amount"] / n, 2) if n else None
        return a

    cur = agg(cur_set)
    prev = agg(prev_set) if prev_dates else None

    kpi = []     # 旧版平铺指标卡（保留，给 yiming-ceo-cockpit（经营分析模块） / 简报读）

    def add_kpi(name, val, pv, unit=""):
        kpi.append({"name": name, "value": val, "prev": pv,
                    "delta_pct": pct(val, pv) if pv is not None else None, "unit": unit})

    if cur["days"]:
        add_kpi("销售额", round(cur["amount"], 2), round(prev["amount"], 2) if prev else None, "元")
        add_kpi("日均销售额", round(cur["amount"] / cur["days"], 2),
                round(prev["amount"] / max(1, prev["days"]), 2) if prev else None, "元")
        add_kpi("订单数", cur["orders"], prev["orders"] if prev else None, "单")
        add_kpi("客单价", cur["客单价"], prev["客单价"] if prev else None, "元")
        add_kpi("退款率", cur["退款率"], prev["退款率"] if prev else None, "%")
        add_kpi("投放ROI", cur["ROI"], prev["ROI"] if prev else None, "")
    ach = None
    if daily_target and cur["days"]:
        ach = round(cur["amount"] / (daily_target * cur["days"]) * 100, 1)
        pach = round(prev["amount"] / (daily_target * prev["days"]) * 100, 1) if prev and prev["days"] else None
        add_kpi("目标达成率", ach, pach, "%")

    # ---------- 渠道（含效率：ROI / 退款率 / 客单价 / 转化 / 费比） ----------
    def ch_agg(keys):
        res = {}
        for s in sales:
            if s["date"] in keys:
                a = res.setdefault(s["channel"], {"amount": 0, "orders": 0, "refund": 0, "spend": 0,
                                                  "visitors": 0, "new_cust": 0})
                for f in a:
                    a[f] += s[f]
        return res
    ch_cur, ch_prev = ch_agg(cur_set), ch_agg(prev_set)
    total_cur = sum(a["amount"] for a in ch_cur.values()) or 1
    channels = []
    for name, a in sorted(ch_cur.items(), key=lambda x: -x[1]["amount"]):
        pv = ch_prev.get(name)
        channels.append({
            "name": name, "销售额": round(a["amount"], 2), "占比": round(a["amount"] / total_cur * 100, 1),
            "环比": pct(a["amount"], pv["amount"]) if pv else None,
            "订单数": a["orders"],
            "访客数": a["visitors"] or None,
            "转化率": round(a["orders"] / a["visitors"] * 100, 2) if a["visitors"] else None,
            "客单价": round(a["amount"] / a["orders"], 1) if a["orders"] else None,
            "退款率": round(a["refund"] / a["amount"] * 100, 1) if a["amount"] else None,
            "投放花费": round(a["spend"], 2),
            "费比": round(a["spend"] / a["amount"] * 100, 1) if a["amount"] and a["spend"] else None,
            "ROI": round(a["amount"] / a["spend"], 2) if a["spend"] else None,
            "新客占比": round(a["new_cust"] / a["orders"] * 100, 1) if a["orders"] and a["new_cust"] else None,
        })
    print("[2/6] 渠道 %d 个，销售日 %d 天" % (len(channels), len(daily)))

    # ================= 经营总览：今日 / 近7天 / 本月 + 月目标进度 =================
    overview = {"has_data": bool(daily)}
    latest = dates[-1] if dates else None
    dmap = {d["date"]: d for d in daily}
    if latest:
        # --- 今日（最新一个完整日）---
        day_rec = dmap[latest]
        yest = dmap.get(latest - timedelta(days=1))
        lastwk = dmap.get(latest - timedelta(days=7))
        day_m = metrics_of([day_rec])
        day_kpis = make_kpis(day_m, [("较昨日", metrics_of([yest]) if yest else None),
                                     ("较上周同日", metrics_of([lastwk]) if lastwk else None)])
        # 今日分渠道（成交 / 消耗 / ROI）
        by_ch_day = {}
        for s in sales:
            if s["date"] == latest:
                a = by_ch_day.setdefault(s["channel"], {"amount": 0, "orders": 0, "refund": 0, "spend": 0})
                for f in a:
                    a[f] += s[f]
        by_ch_yest = {}
        for s in sales:
            if s["date"] == latest - timedelta(days=1):
                by_ch_yest[s["channel"]] = by_ch_yest.get(s["channel"], 0) + s["amount"]
        ch_day = []
        for name, a in sorted(by_ch_day.items(), key=lambda x: -x[1]["amount"]):
            ch_day.append({"name": name, "成交额": round(a["amount"], 2), "订单数": a["orders"],
                           "消耗": round(a["spend"], 2),
                           "ROI": round(a["amount"] / a["spend"], 2) if a["spend"] else None,
                           "退款率": round(a["refund"] / a["amount"] * 100, 1) if a["amount"] else None,
                           "较昨日": pct(a["amount"], by_ch_yest.get(name)) if name in by_ch_yest else None})
        # --- 近 7 天 ---
        w0 = latest - timedelta(days=6)
        pw0, pw1 = latest - timedelta(days=13), latest - timedelta(days=7)
        wk_recs = [d for d in daily if w0 <= d["date"] <= latest]
        pwk_recs = [d for d in daily if pw0 <= d["date"] <= pw1]
        wk_kpis = make_kpis(metrics_of(wk_recs), [("较前7天", metrics_of(pwk_recs) if len(pwk_recs) >= 3 else None)])
        # --- 本月累计 ---
        y, mo = latest.year, latest.month
        mdays = calendar.monthrange(y, mo)[1]
        mtd_recs = [d for d in daily if d["date"].year == y and d["date"].month == mo and d["date"] <= latest]
        py, pmo = (y - 1, 12) if mo == 1 else (y, mo - 1)
        prev_mtd = [d for d in daily if d["date"].year == py and d["date"].month == pmo and d["date"].day <= latest.day]
        mtd_m = metrics_of(mtd_recs)
        month_kpis = make_kpis(mtd_m, [("较上月同期", metrics_of(prev_mtd) if prev_mtd else None)])
        # --- 月目标进度 ---
        # 目标优先级：命令行 > 表0 当月最新版本 > 档案「月销售目标」 > 日目标 × 当月天数
        goal_pick_month = gc.pick_goal(goal_rows, "月", "%d-%02d" % (y, mo), asof)
        if args.monthly_target:
            monthly_target, tsrc = args.monthly_target, "命令行 --monthly-target"
        elif goal_pick_month:
            monthly_target = goal_pick_month["目标值"]
            tsrc = "表0 经营目标（%s 生效，来源=%s，更新人=%s）" % (
                goal_pick_month["生效日"], goal_pick_month["来源"] or "—", goal_pick_month["更新人"] or "—")
        elif monthly_target_in:
            monthly_target, tsrc = monthly_target_in, "企业档案：月销售目标（静态，未登记到表0）"
        elif daily_target:
            monthly_target, tsrc = daily_target * mdays, "日销售目标×当月天数"
        else:
            monthly_target, tsrc = None, None
        target = {"月目标": monthly_target,
                  "来源": tsrc,
                  "版本": ({"生效日": goal_pick_month["生效日"], "来源": goal_pick_month["来源"],
                          "更新人": goal_pick_month["更新人"], "版本数": goal_pick_month["版本数"],
                          "上一版": ({"目标值": goal_pick_month["上一版"]["目标值"], "生效日": goal_pick_month["上一版"]["生效日"],
                                    "来源": goal_pick_month["上一版"]["来源"]} if goal_pick_month["上一版"] else None)}
                         if goal_pick_month and not args.monthly_target else None),
                  "日目标": daily_target or None, "月份": "%d-%02d" % (y, mo), "当月天数": mdays,
                  "已过天数": latest.day, "累计成交": mtd_m["amount"] if mtd_m else 0}
        avg7 = (sum(d["amount"] for d in wk_recs) / len(wk_recs)) if wk_recs else None
        remaining = mdays - latest.day
        if monthly_target:
            done = target["累计成交"]
            target["完成率"] = round(done / monthly_target * 100, 1)
            target["时间进度"] = round(latest.day / mdays * 100, 1)
            target["进度差"] = round(target["完成率"] - target["时间进度"], 1)
            target["缺口"] = round(max(0.0, monthly_target - done), 2)
            target["剩余天数"] = remaining
            target["剩余日均需完成"] = round(target["缺口"] / remaining, 2) if remaining > 0 else None
            target["近7日日均"] = round(avg7, 2) if avg7 is not None else None
            if avg7 is not None:
                fc = done + avg7 * remaining
                target["预计月底"] = round(fc, 2)
                target["预计完成率"] = round(fc / monthly_target * 100, 1)
                target["预测口径"] = "累计 + 近7日日均 × 剩余天数（简单外推，不含大促/季节因素）"
            diff = target["进度差"]
            target["状态"] = "领先" if diff >= 3 else ("正常" if diff >= -5 else "落后")
            if diff < -20:
                add_alert("高", "月目标进度", "完成率 %.1f%%，时间进度 %.1f%%，落后 %.1f 个百分点；缺口 %s，剩余 %d 天需日均 %s" % (
                    target["完成率"], target["时间进度"], -diff, money(target["缺口"]), remaining,
                    money(target["剩余日均需完成"]) if target["剩余日均需完成"] is not None else "—"), BOARD_OVERVIEW)
            elif diff < -10:
                add_alert("中", "月目标进度", "完成率 %.1f%%，时间进度 %.1f%%，落后 %.1f 个百分点；缺口 %s" % (
                    target["完成率"], target["时间进度"], -diff, money(target["缺口"])), BOARD_OVERVIEW)
        # 本周目标（表0 周期=周；适用期 = ISO 周，如 2026-W42，也可写成周起始日）
        wlabel = gc.iso_week_label(latest)
        goal_pick_week = gc.pick_goal(goal_rows, "周", wlabel, asof)
        if goal_pick_week:
            wk0 = latest - timedelta(days=latest.weekday())
            wk_done = sum(d["amount"] for d in daily if wk0 <= d["date"] <= latest)
            target["本周目标"] = {"适用期": wlabel, "目标": goal_pick_week["目标值"], "累计": round(wk_done, 2),
                              "完成率": round(wk_done / goal_pick_week["目标值"] * 100, 1),
                              "时间进度": round((latest.weekday() + 1) / 7 * 100, 1),
                              "生效日": goal_pick_week["生效日"], "来源": goal_pick_week["来源"]}
        # 累计曲线（实际 vs 按天匀速目标线）
        cum, run = [], 0.0
        by_day = {d["date"].day: d["amount"] for d in mtd_recs}
        for dd in range(1, mdays + 1):
            if dd <= latest.day:
                run += by_day.get(dd, 0)
            cum.append({"day": dd, "actual": round(run, 2) if dd <= latest.day else None,
                        "pace": round(monthly_target * dd / mdays, 2) if monthly_target else None})
        overview.update({
            "latest_day": latest.isoformat(),
            "day": {"date": latest.isoformat(), "weekday": "一二三四五六日"[latest.weekday()],
                    "kpis": day_kpis, "by_channel": ch_day},
            "week": {"start": w0.isoformat(), "end": latest.isoformat(), "kpis": wk_kpis},
            "month": {"label": "%d-%02d" % (y, mo), "kpis": month_kpis},
            "target": target, "cum": cum,
        })
        # 今日环比跌幅预警（较上周同日）
        if lastwk and lastwk["amount"]:
            dd_pct = pct(day_rec["amount"], lastwk["amount"])
            if dd_pct is not None and dd_pct <= -thr["环比跌幅"]:
                add_alert("中", "最新日成交", "%s 成交 %s，较上周同日 %+.1f%%，跌幅超过 %g%%" % (
                    latest.isoformat(), money(day_rec["amount"]), dd_pct, thr["环比跌幅"]), BOARD_OVERVIEW)

    # ================= 商品经营（表2，近 4 周口径） =================
    skus = []
    product = {"has_data": False}
    if "sku" in tables:
        h, rs = read_csv(tables["sku"])
        m = {"date": pick(h, "date"), "sku": pick(h, "sku"), "qty": pick(h, "qty"),
             "amount": pick(h, "amount"), "stock": pick(h, "stock"), "price": pick(h, "price"),
             "visitors": pick(h, "visitors"), "orders": pick(h, "orders"), "cart": pick(h, "cart"),
             "refund": pick(h, "refund")}
        by = {}
        for r in rs:
            name = str(cell(r, m["sku"])).strip()
            d = to_date(cell(r, m["date"]))
            if not name or d is None:
                continue
            by.setdefault(name, []).append({
                "d": d, "qty": num(r, m["qty"]), "amount": num(r, m["amount"]),
                "stock": to_num(cell(r, m["stock"])), "price": to_num(cell(r, m["price"])),
                "visitors": opt_num(r, m["visitors"]), "orders": opt_num(r, m["orders"]),
                "cart": opt_num(r, m["cart"]), "refund": opt_num(r, m["refund"])})
        all_weeks = sorted({x["d"] for v in by.values() for x in v})
        recent_weeks = all_weeks[-RECENT_WEEKS:]
        prior_weeks = all_weeks[-2 * RECENT_WEEKS:-RECENT_WEEKS] if len(all_weeks) > RECENT_WEEKS else []
        latest_week = all_weeks[-1] if all_weeks else None
        lst = []

        def ssum(rows, k):
            vals = [x[k] for x in rows if x[k] is not None]
            return sum(vals) if vals else None

        for name, v in by.items():
            v.sort(key=lambda x: x["d"])
            first = v[0]["d"]
            rec_rows = [x for x in v if x["d"] in set(recent_weeks)]
            pri_rows = [x for x in v if x["d"] in set(prior_weeks)]
            n_weeks = max(1, len([w for w in recent_weeks if w >= first]))
            q4 = sum(x["qty"] for x in rec_rows)
            avg4 = q4 / n_weeks
            last_row = v[-1]
            stock = last_row["stock"]
            wk = round(stock / avg4, 1) if (stock is not None and avg4 > 0) else None
            sold_all = sum(x["qty"] for x in v)
            amt4 = sum(x["amount"] for x in rec_rows)
            vis4, ord4, cart4, ref4 = (ssum(rec_rows, "visitors"), ssum(rec_rows, "orders"),
                                       ssum(rec_rows, "cart"), ssum(rec_rows, "refund"))
            lst.append({
                "name": name, "销量": sold_all, "销售额": round(sum(x["amount"] for x in v), 2),
                "近4周销量": q4, "近4周销售额": round(amt4, 2),
                "前4周销售额": round(sum(x["amount"] for x in pri_rows), 2) if pri_rows else None,
                "库存": stock, "price": last_row["price"] or 0,
                "周均销量": round(avg4, 1), "可售周数": wk,
                "访客数": vis4, "订单数": ord4, "加购数": cart4, "退款额": ref4,
                "转化率": round(ord4 / vis4 * 100, 2) if (ord4 is not None and vis4) else None,
                "加购率": round(cart4 / vis4 * 100, 2) if (cart4 is not None and vis4) else None,
                "退款率": round(ref4 / amt4 * 100, 1) if (ref4 is not None and amt4) else None,
                "售罄率": round(q4 / (q4 + stock) * 100, 1) if stock is not None and (q4 + stock) else None,
                "上架周数": len([w for w in all_weeks if w >= first]),
                "库存日期": last_row["d"].isoformat(),
                "库存过期": bool(latest_week and last_row["d"] < latest_week),
            })
        mean4 = sum(x["周均销量"] for x in lst) / len(lst) if lst else 0
        tot_amt4 = sum(a["近4周销售额"] for a in lst) or 1
        for a in lst:
            wk = a["可售周数"]
            if mean4 and a["周均销量"] >= mean4 * 1.5:
                a["状态"] = "爆品"
            elif wk is not None and (wk > 8 or (wk > 6 and mean4 and a["周均销量"] <= mean4 * 0.5)):
                a["状态"] = "滞销"
            else:
                a["状态"] = "平销"
            a["库存状态"] = "断货风险" if (wk is not None and wk < THR_REF["v"]["可售周数"]) or a["库存"] == 0 else (
                "积压" if wk is not None and wk > 8 else "正常")
            a["贡献占比"] = round(a["近4周销售额"] / tot_amt4 * 100, 1)
            a["4周环比"] = pct(a["近4周销售额"], a["前4周销售额"]) if a["前4周销售额"] else None
        skus = sorted(lst, key=lambda x: -x["近4周销售额"])
        cum_share = 0.0
        for a in skus:
            cum_share += a["贡献占比"]
            a["累计贡献"] = round(min(cum_share, 100.0), 1)
            tags = []
            if a["状态"] == "爆品":
                tags.append("爆品")
            if a["库存状态"] == "断货风险":
                tags.append("断货风险")
            if a["状态"] == "滞销":
                tags.append("滞销")
            if a["退款率"] is not None and a["退款率"] > THR_REF["v"]["退款率"]:
                tags.append("退款偏高")
            if a["4周环比"] is not None and a["4周环比"] <= -30:
                tags.append("近4周下滑")
            a["标签"] = tags
        top3 = sum(a["贡献占比"] for a in skus[:3])
        product = {
            "has_data": bool(skus), "weeks": [w.isoformat() for w in recent_weeks],
            "latest_week": latest_week.isoformat() if latest_week else None,
            "top3_share": round(top3, 1) if skus else None,
            "focus": [a for a in skus if a["标签"]][:8],
            "has_funnel_cols": any(a["访客数"] is not None for a in skus),
            "has_refund_cols": any(a["退款额"] is not None for a in skus),
        }

    # ---------- 表3 会员 ----------
    member = {"最新": None, "趋势": []}
    if "member" in tables:
        h, rs = read_csv(tables["member"])
        m = {"date": pick(h, "date"), "new": pick(h, "new_member"), "active": pick(h, "active_member"),
             "rep": pick(h, "repurchase"), "priv": pick(h, "private_gain")}
        rows = []
        for r in rs:
            d = to_date(cell(r, m["date"]))
            if d is None:
                continue
            nm, ac, rp, pv = num(r, m["new"]), num(r, m["active"]), num(r, m["rep"]), num(r, m["priv"])
            rows.append({"date": d, "新增会员": nm, "活跃会员": ac, "复购人数": rp, "私域净增": pv,
                         "复购率": round(rp / ac * 100, 1) if ac else None})
        rows.sort(key=lambda x: x["date"])
        member["趋势"] = [dict(x, date=x["date"].isoformat()) for x in rows]
        if rows:
            last, before = rows[-1], rows[-2] if len(rows) > 1 else None
            member["最新"] = {
                "日期": last["date"].isoformat(), "新增会员": last["新增会员"], "活跃会员": last["活跃会员"],
                "复购率": last["复购率"], "私域净增": last["私域净增"],
                "新增会员环比": pct(last["新增会员"], before["新增会员"]) if before else None,
                "复购率环比": pct(last["复购率"], before["复购率"]) if before else None}
            add_kpi("新增会员", last["新增会员"], before["新增会员"] if before else None, "人")
            add_kpi("复购率", last["复购率"], before["复购率"] if before else None, "%")

    # ================= 内容渠道：表4 笔记（高价值笔记 / 人群场景 / 漏斗） =================
    content = {"曝光": 0, "互动": 0, "成交": 0, "笔记数": 0, "TOP": [], "场景词": [], "人群": [], "人群场景": []}
    content_board = {"has_data": False}
    if "content" in tables:
        h, rs = read_csv(tables["content"])
        m = {"date": pick(h, "date"), "title": pick(h, "title"), "scene": pick(h, "scene"),
             "persona": pick(h, "persona"), "acct": pick(h, "acct"), "form": pick(h, "form"),
             "main_sku": pick(h, "main_sku"), "imp": pick(h, "impression"),
             "like": pick(h, "like"), "fav": pick(h, "fav"), "com": pick(h, "comment"),
             "pv": pick(h, "pv"), "cart": pick(h, "note_cart"), "ord": pick(h, "note_orders"),
             "gmvi": pick(h, "gmvi"), "spend": pick(h, "spend")}
        all_notes = []
        for r in rs:
            imp, lk, fv, cm, gm = (num(r, m["imp"]), num(r, m["like"]), num(r, m["fav"]),
                                   num(r, m["com"]), num(r, m["gmvi"]))
            pv, ct, od, sp = (opt_num(r, m["pv"]), opt_num(r, m["cart"]), opt_num(r, m["ord"]),
                              opt_num(r, m["spend"]))
            all_notes.append({
                "date": to_date(cell(r, m["date"])), "标题": (txt(r, m["title"]) or "未命名")[:28],
                "账号类型": txt(r, m["acct"]), "形式": txt(r, m["form"]), "主推SKU": txt(r, m["main_sku"]),
                "人群": txt(r, m["persona"]), "场景词": txt(r, m["scene"]),
                "曝光": imp, "互动": lk + fv + cm, "商访": pv, "加购": ct, "成交订单": od,
                "成交": round(gm, 2), "花费": sp})
        note_dates = [n["date"] for n in all_notes if n["date"]]
        win_note = ""
        notes_use = all_notes
        if args.content_days and note_dates:
            cutoff = max(note_dates) - timedelta(days=args.content_days - 1)
            sel = [n for n in all_notes if n["date"] and n["date"] >= cutoff]
            if sel:
                notes_use = sel
                win_note = "%s ~ %s（最近 %d 天发布）" % (cutoff.isoformat(), max(note_dates).isoformat(), args.content_days)
        if not win_note and note_dates:
            win_note = "%s ~ %s（全部）" % (min(note_dates).isoformat(), max(note_dates).isoformat())

        def sumv(rows, k):
            vals = [x[k] for x in rows if x[k] is not None]
            return sum(vals) if vals else None

        for n in notes_use:
            n["千次曝光成交额"] = round(n["成交"] / n["曝光"] * 1000, 2) if n["曝光"] else None
            n["商访率"] = round(n["商访"] / n["曝光"] * 100, 2) if (n["商访"] is not None and n["曝光"]) else None
            n["ROI"] = round(n["成交"] / n["花费"], 2) if n["花费"] else None
            n["互动率"] = round(n["互动"] / n["曝光"] * 100, 2) if n["曝光"] else None
        tot = {"曝光": sum(n["曝光"] for n in notes_use), "互动": sum(n["互动"] for n in notes_use),
               "成交": round(sum(n["成交"] for n in notes_use), 2), "笔记数": len(notes_use),
               "商访": sumv(notes_use, "商访"), "加购": sumv(notes_use, "加购"),
               "成交订单": sumv(notes_use, "成交订单"), "花费": sumv(notes_use, "花费")}
        content.update({k: tot[k] for k in ("曝光", "互动", "成交", "笔记数")})
        pub = [{"标题": n["标题"], "曝光": n["曝光"], "互动": n["互动"], "成交": n["成交"],
                "千次曝光成交额": n["千次曝光成交额"]} for n in notes_use]
        content["TOP"] = sorted(pub, key=lambda x: -(x["成交"] or 0))[:8]

        def group_by(keyf, label_keys):
            g = {}
            for n in notes_use:
                key = keyf(n)
                if not all(key):
                    continue
                a = g.setdefault(key, {"篇数": 0, "曝光": 0, "成交": 0.0, "商访": None, "加购": None, "成交订单": None})
                a["篇数"] += 1
                a["曝光"] += n["曝光"]
                a["成交"] += n["成交"]
                for fk in ("商访", "加购", "成交订单"):
                    if n[fk] is not None:
                        a[fk] = (a[fk] or 0) + n[fk]
            res = []
            for key, a in g.items():
                row = dict(zip(label_keys, key))
                row.update({"篇数": a["篇数"], "曝光": a["曝光"], "成交": round(a["成交"], 2),
                            "商访": a["商访"], "加购": a["加购"], "成交订单": a["成交订单"],
                            "千次曝光成交额": round(a["成交"] / a["曝光"] * 1000, 2) if a["曝光"] else None})
                res.append(row)
            return res

        scenes = group_by(lambda n: (n["场景词"],), ["场景词"])
        personas = group_by(lambda n: (n["人群"],), ["人群"])
        ps = group_by(lambda n: (n["人群"], n["场景词"]), ["人群", "场景词"])
        content["场景词"] = sorted(scenes, key=lambda x: -(x["千次曝光成交额"] or 0))[:8]
        content["人群"] = sorted(personas, key=lambda x: -(x["成交"] or 0))[:8]
        content["人群场景"] = sorted(ps, key=lambda x: -(x["成交"] or 0))[:8]
        if tot["曝光"]:
            content["互动率"] = round(tot["互动"] / tot["曝光"] * 100, 2)
            content["千次曝光成交额"] = round(tot["成交"] / tot["曝光"] * 1000, 2)
        if tot["花费"]:
            content["笔记ROI"] = round(tot["成交"] / tot["花费"], 2)
        content_board = {
            "has_data": bool(notes_use), "window": win_note,
            "top_notes": sorted(
                [{k: v for k, v in n.items() if k != "date"} for n in notes_use],
                key=lambda x: -(x["成交"] or 0))[:8],
            "persona_scene": content["人群场景"], "personas": content["人群"], "scenes": content["场景词"],
            "spend_total": tot["花费"],
        }
    # 漏斗：曝光 → 互动 → 商访 → 加购 → 成交订单（只取有数据的环节，至少 2 步）
    funnel = []
    if "content" in tables and content["曝光"]:
        steps = [("曝光", content["曝光"]), ("互动", content["互动"])]
        for lab, key in (("商访(商品访客)", "商访"), ("加购", "加购"), ("成交订单", "成交订单")):
            vv = tot.get(key)
            if vv:
                steps.append((lab, vv))
        if len(steps) == 2 and content["成交"]:
            steps.append(("成交金额(元)", round(content["成交"], 0)))
        funnel = [{"步骤": a, "值": b} for a, b in steps]
        content_board["funnel"] = funnel
        content_board["gmv_per_1k"] = content.get("千次曝光成交额")

    # ================= 外部机会：表5（含 48 小时验证倒计时） =================
    # “现在”：跑今天用真实时刻；回溯历史（--asof 指定日期）用该日中午，保证可复现
    now_dt = datetime.now() if asof == date.today() else datetime.combine(asof, datetime.min.time()) + timedelta(hours=12)
    opp = {"has_data": False, "rows": [], "counts": {}, "overdue": [], "due_soon": []}
    if "opp" in tables:
        h, rs = read_csv(tables["opp"])
        idx = {x.strip(): i for i, x in enumerate(h)}
        g = lambda r, k: (r[idx[k]].strip() if k in idx and idx[k] < len(r) else "")
        rows = []
        for r in rs:
            if not (g(r, "机会名称") or g(r, "机会编号")):
                continue
            st = g(r, "验证状态") or "待验证"
            due = to_date(g(r, "验证截止日"))
            start = to_date(g(r, "开始日"))
            left = (due - asof).days if due else None
            clock = gc.verification_clock(g(r, "验证时限"), g(r, "启动时间"), due, now_dt)
            rows.append({
                "编号": g(r, "机会编号"), "名称": g(r, "机会名称") or g(r, "机会编号"), "类型": g(r, "类型"),
                "人群": g(r, "候选人群"), "场景": g(r, "场景"), "新需求": g(r, "新需求"),
                "来源": g(r, "来源入口"), "证据": g(r, "证据摘要"), "匹配度": g(r, "匹配度"),
                "验证动作": g(r, "验证动作"), "验证指标": g(r, "验证指标"), "状态": st,
                "负责人": g(r, "负责人"), "开始日": start.isoformat() if start else "",
                "截止日": due.isoformat() if due else "", "剩余天数": left, "结论": g(r, "结论"),
                "时限": (clock or {}).get("时限", ""), "启动时间": (clock or {}).get("启动时间", ""),
                "截止时刻": (clock or {}).get("截止时刻", ""), "剩余小时": (clock or {}).get("剩余小时"),
                "是48小时": bool((clock or {}).get("是48小时")),
                "实测值": g(r, "实测值"), "判定": g(r, "判定"),
                "逾期": bool(due and left is not None and left < 0 and st in OPP_OPEN)
                        or bool(clock and clock["剩余小时"] < 0 and st in OPP_OPEN and not g(r, "判定"))})
        counts = {}
        for r in rows:
            counts[r["状态"]] = counts.get(r["状态"], 0) + 1
        opp = {"has_data": bool(rows), "rows": rows, "counts": counts,
               "overdue": [r for r in rows if r["逾期"]],
               "due_soon": [r for r in rows if r["状态"] in OPP_OPEN and r["剩余天数"] is not None and 0 <= r["剩余天数"] <= 3],
               "no_owner": [r for r in rows if r["状态"] in OPP_OPEN and not r["负责人"]]}
        for r in opp["overdue"][:3]:
            if r["是48小时"] and r["剩余小时"] is not None:
                add_alert("高", "48小时验证超时", "「%s」48 小时验证应在 %s 前出判定，已超 %.0f 小时仍是「%s」，需判定（通过 / 未通过 / 待定）" % (
                    r["名称"][:24], r["截止时刻"], -r["剩余小时"], r["状态"]), BOARD_OPP)
            else:
                add_alert("中", "机会验证到期", "「%s」验证截止日 %s，已过 %d 天仍是「%s」，需出结论（继续 / 证伪 / 暂缓）" % (
                    r["名称"][:24], r["截止日"], -(r["剩余天数"] or 0), r["状态"]), BOARD_OPP)
        for r in rows:
            if r["是48小时"] and r["状态"] in OPP_OPEN and r["剩余小时"] is not None and 0 <= r["剩余小时"] <= 12 and not r["判定"]:
                add_alert("中", "48小时验证即将到点", "「%s」还剩 %.0f 小时（%s 截止），准备好实测值与判定" % (
                    r["名称"][:24], r["剩余小时"], r["截止时刻"]), BOARD_OPP)

    # ================= 组织执行：行动日志（核心项目 / 任务 / 负责人 / 异常） =================
    actions, all_tasks = [], []
    if "log" in tables:
        h, rs = read_csv(tables["log"])
        idx = {x.strip(): i for i, x in enumerate(h)}
        g = lambda r, k: (r[idx[k]].strip() if k in idx and idx[k] < len(r) else "")
        for r in rs:
            status, typ = g(r, "状态"), g(r, "类型")
            if typ in NON_TODO_TYPES or not g(r, "内容"):
                continue
            due = to_date(g(r, "到期日"))
            closed = status in CLOSED_STATUS
            overdue = (asof - due).days if (due and due < asof and not closed) else 0
            task = {"日期": g(r, "日期"), "类型": typ, "内容": g(r, "内容"), "负责人": g(r, "负责人"),
                    "状态": status or "未标注", "到期日": due.isoformat() if due else "",
                    "逾期天数": overdue, "依据": g(r, "依据数据"), "项目": g(r, "项目") or "未归项目",
                    "优先级": g(r, "优先级"), "异常说明": g(r, "异常说明"), "已闭环": closed}
            all_tasks.append(task)
            if not closed:
                actions.append(task)
        actions.sort(key=lambda a: (-a["逾期天数"], a["到期日"] or "9999"))
    for a in actions:
        if a["逾期天数"] > 0:
            add_alert("高", "行动逾期", "「%s」（%s）到期日 %s，已逾期 %d 天，当前状态：%s" % (
                a["内容"][:30], a["负责人"] or "无人负责", a["到期日"], a["逾期天数"], a["状态"]), BOARD_EXEC)
        elif a["状态"] == "卡住" or a["异常说明"]:
            add_alert("中", "任务异常", "「%s」（%s）%s" % (
                a["内容"][:30], a["负责人"] or "无人负责", a["异常说明"] or "状态：卡住"), BOARD_EXEC)
    projects, owners = {}, {}
    for t in all_tasks:
        p = projects.setdefault(t["项目"], {"项目": t["项目"], "任务数": 0, "已闭环": 0, "逾期": 0, "异常": 0,
                                           "负责人": set(), "下个到期": None})
        p["任务数"] += 1
        if t["已闭环"]:
            p["已闭环"] += 1
        else:
            if t["逾期天数"]:
                p["逾期"] += 1
            if t["状态"] == "卡住" or t["异常说明"]:
                p["异常"] += 1
            if t["到期日"] and t["逾期天数"] == 0 and (p["下个到期"] is None or t["到期日"] < p["下个到期"]):
                p["下个到期"] = t["到期日"]
        if t["负责人"]:
            p["负责人"].add(t["负责人"])
            o = owners.setdefault(t["负责人"], {"负责人": t["负责人"], "未闭环": 0, "逾期": 0, "已闭环": 0})
            if t["已闭环"]:
                o["已闭环"] += 1
            else:
                o["未闭环"] += 1
                if t["逾期天数"]:
                    o["逾期"] += 1
    proj_list = []
    for p in projects.values():
        p["进度"] = round(p["已闭环"] / p["任务数"] * 100) if p["任务数"] else 0
        p["负责人"] = "、".join(sorted(p["负责人"])) or "—"
        proj_list.append(p)
    proj_list.sort(key=lambda x: (-x["逾期"], -x["异常"], x["进度"]))
    execution = {"has_data": bool(all_tasks), "projects": proj_list,
                 "owners": sorted(owners.values(), key=lambda x: (-x["逾期"], -x["未闭环"])),
                 "open": actions, "total": len(all_tasks), "closed": sum(1 for t in all_tasks if t["已闭环"]),
                 "overdue": sum(1 for a in actions if a["逾期天数"]),
                 "exceptions": [a for a in actions if a["逾期天数"] or a["状态"] == "卡住" or a["异常说明"]]}

    # ================= CEO 决策：表6 =================
    decision = {"has_data": False, "cards": [], "pending": [], "active": [], "matrix": {k: [] for k in TRADEOFFS},
                "review_due": [], "priorities": [], "high_value": []}
    if "decision" in tables:
        h, rs = read_csv(tables["decision"])
        idx = {x.strip(): i for i, x in enumerate(h)}
        g = lambda r, k: (r[idx[k]].strip() if k in idx and idx[k] < len(r) else "")
        cards = []
        for r in rs:
            if not g(r, "决策事项"):
                continue
            d0, rv = to_date(g(r, "日期")), to_date(g(r, "复查日"))
            st = g(r, "状态") or "待决策"
            cards.append({
                "日期": d0.isoformat() if d0 else "", "取舍": g(r, "取舍"), "事项": g(r, "决策事项"),
                "依据": g(r, "依据"), "优先级": g(r, "优先级") or "P3", "负责人": g(r, "负责人"),
                "验证指标": g(r, "验证指标"), "状态": st, "复查日": rv.isoformat() if rv else "",
                "待决策天数": (asof - d0).days if (d0 and st in DEC_PENDING) else None,
                "复查逾期": (asof - rv).days if (rv and rv < asof and st in DEC_ACTIVE) else 0})
        live = [c for c in cards if c["状态"] not in DEC_CLOSED]
        key = lambda c: (PRIO_RANK.get(c["优先级"], 9), c["复查日"] or "9999")
        pending = sorted([c for c in cards if c["状态"] in DEC_PENDING], key=key)
        active = sorted([c for c in cards if c["状态"] in DEC_ACTIVE], key=key)
        matrix = {k: [c for c in live if c["取舍"] == k] for k in TRADEOFFS}
        decision = {
            "has_data": bool(cards), "cards": cards, "pending": pending, "active": active, "matrix": matrix,
            "review_due": [c for c in cards if c["复查逾期"] > 0],
            "priorities": sorted(live, key=key)[:3],
            "high_value": [c for c in sorted(cards, key=key)
                           if c["取舍"] in ("增加", "继续", "改善") and c["优先级"] in ("P1", "P2")
                           and c["状态"] in (DEC_ACTIVE | {"已验证"})][:5]}
        for c in decision["pending"]:
            if c["待决策天数"] is not None and c["待决策天数"] > 7:
                add_alert("中", "待决策积压", "「%s」（%s）已等待拍板 %d 天" % (
                    c["事项"][:26], c["优先级"], c["待决策天数"]), BOARD_DECISION)
        for c in decision["review_due"]:
            add_alert("中", "决策复查到期", "「%s」复查日 %s 已过 %d 天，尚未回看结果" % (
                c["事项"][:26], c["复查日"], c["复查逾期"]), BOARD_DECISION)
    print("[3/6] 外部机会 %d 条 / 行动 %d 条 / 决策卡 %d 张" % (
        len(opp["rows"]), execution["total"], len(decision["cards"])))

    # ---------- 预警（经营类） ----------
    T = THR_REF["v"]
    if daily_target and ach is not None and ach < T["达成率"]:
        add_alert("高", "目标达成率", "近 %d 天达成率 %.1f%%，低于 %g%% 阈值（日目标 %.0f 元）" % (
            cur["days"], ach, T["达成率"], daily_target), BOARD_OVERVIEW)
    for c in channels:
        if c["环比"] is not None and c["环比"] <= -T["环比跌幅"]:
            add_alert("高", "%s 销售额" % c["name"], "环比 %.1f%%，跌幅超过 %g%%" % (c["环比"], T["环比跌幅"]), BOARD_CONTENT)
        if c["占比"] and c["占比"] > 50 and len(channels) > 1:
            add_alert("中", "渠道结构", "%s 占比 %.1f%%，单一渠道依赖偏高" % (c["name"], c["占比"]), BOARD_CONTENT)
        if c["退款率"] is not None and c["退款率"] > T["退款率"]:
            add_alert("高", "%s 退款率" % c["name"], "近 %d 天退款率 %.1f%%，超过 %g%% 红线（ROI %s）" % (
                cur["days"], c["退款率"], T["退款率"], c["ROI"] if c["ROI"] is not None else "—"), BOARD_CONTENT)
        elif c["退款率"] is not None and c["退款率"] > T["退款率"] - 3:
            add_alert("中", "%s 退款率" % c["name"], "近 %d 天退款率 %.1f%%，接近 %g%% 红线" % (
                cur["days"], c["退款率"], T["退款率"]), BOARD_CONTENT)
    for s in skus:
        wk = s.get("可售周数")
        if s["库存"] == 0:
            add_alert("高", s["name"], "库存为 0，已断货", BOARD_PRODUCT)
        elif s["库存状态"] == "断货风险":
            add_alert("高", s["name"], "库存 %d 件，按近 %d 周周均销量 %d 件只够卖 %.1f 周，需尽快补货" % (
                s["库存"] or 0, RECENT_WEEKS, s["周均销量"], wk), BOARD_PRODUCT)
        if s["状态"] == "滞销":
            add_alert("中", s["name"], "滞销：库存 %d 件，可售 %s 周，周均仅 %d 件" % (s["库存"] or 0, wk, s["周均销量"]), BOARD_PRODUCT)
        if "退款偏高" in s.get("标签", []):
            add_alert("中", s["name"], "近 4 周退款率 %.1f%%，超过 %g%% 红线" % (s["退款率"], T["退款率"]), BOARD_PRODUCT)
        if s.get("库存过期"):
            add_alert("中", s["name"], "库存数据停在 %s，不是最新一周，请核对" % s["库存日期"], BOARD_PRODUCT)
    if cur.get("退款率") and cur["退款率"] > T["退款率"]:
        add_alert("高", "整体退款率", "退款率 %.1f%%，高于 %g%% 红线" % (cur["退款率"], T["退款率"]), BOARD_OVERVIEW)
    alerts.sort(key=lambda a: 0 if a["级别"] == "高" else 1)
    print("[4/6] 预警 %d 条（高 %d）" % (len(alerts), sum(1 for a in alerts if a["级别"] == "高")))

    # ---------- 数据新鲜度 ----------
    age = (asof - latest).days if latest else None
    print("[5/6] 最新数据日：%s%s" % (latest, "（距 %s 已 %d 天）" % (asof, age) if age is not None else ""))

    # ---------- 自动叙述：一句话总评 / 三亮点 / 三预警 / 下一步三件事（全部来自上面的数据，不编造） ----------
    narrative = build_narrative(overview, channels, skus, content, opp, decision, execution, alerts, latest)

    summary = {
        "company": company,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "asof": asof.isoformat(),
        "latest_data_date": latest.isoformat() if latest else None,
        "data_age_days": age,
        "partial_day": partial,
        "period": {
            "start": cur_dates[0].isoformat() if cur_dates else None,
            "end": cur_dates[-1].isoformat() if cur_dates else None,
            "days": cur["days"],
            "对比区间": (prev_dates[0].isoformat() + " ~ " + prev_dates[-1].isoformat()) if prev_dates else None,
        },
        "tables_found": {k: os.path.basename(v) for k, v in tables.items()},
        "kpi": kpi, "current": {k: v for k, v in cur.items() if k != "days"},
        "daily": [dict(d, date=d["date"].isoformat()) for d in daily],
        "channels": channels, "skus": skus, "member": member, "content": content, "funnel": funnel,
        "actions": actions, "alerts": alerts,
        "daily_target": daily_target or None,
        "thresholds": thr,
        "boards": {
            "overview": overview,
            "product": product,
            "content_channel": dict(content_board, channels=channels, member=member.get("最新")),
            "opportunity": opp,
            "execution": execution,
            "decision": decision,
        },
        "narrative": narrative,
        "goal_rows": goal_rows,
        "meetings": meet_sum,
    }
    summary["boards"]["decision"]["meetings"] = meet_sum
    ctx, ctx_md = gc.build_context(summary, goal_rows, meeting_rows, asof, goal_pick_month, goal_pick_week,
                                   root=os.path.dirname(data_dir))
    summary["context"] = ctx
    ctx_path = os.path.join(os.path.dirname(out), "_经营上下文.md")
    with open(ctx_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(ctx_md + "\n")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2, default=str)
    print("      经营上下文包：%s（周报就绪：%s）" % (ctx_path, "是" if ctx["ready_for_weekly"] else "否，缺 " + "；".join(ctx["must_have_missing"])))

    md = quick_view_md(summary, cur, kpi, channels, skus)
    md_path = os.path.join(os.path.dirname(out), "_指标速览.md")
    with open(md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md) + "\n")
    print("[6/6] 已输出：\n      %s\n      %s\n      %s" % (out, md_path, ctx_path))
    return 0


# ============================== 叙述与速览 ==============================

def build_narrative(overview, channels, skus, content, opp, decision, execution, alerts, latest):
    """规则生成的叙述：每句话都带数字，来源只有已算出的指标。没有数据的部分直接不写。"""
    head, hi, warn, nxt = "", [], [], []
    tgt = (overview or {}).get("target") or {}
    day = ((overview or {}).get("day") or {})
    day_k = {k["name"]: k for k in day.get("kpis", [])}
    if overview and overview.get("has_data"):
        parts = []
        if "成交额" in day_k:
            parts.append("最新日（%s）成交 %s" % (day["date"], money(day_k["成交额"]["value"])))
            if "消耗（投放花费）" in day_k:
                parts.append("消耗 %s" % money(day_k["消耗（投放花费）"]["value"]))
            if "投放ROI" in day_k:
                parts.append("ROI %.2f" % day_k["投放ROI"]["value"])
        if tgt.get("月目标"):
            parts.append("本月累计 %s，完成 %.1f%%（时间进度 %.1f%%，%s），缺口 %s" % (
                money(tgt["累计成交"]), tgt["完成率"], tgt["时间进度"], tgt["状态"], money(tgt["缺口"])))
        head = "；".join(parts) + "。" if parts else ""
        # 亮点
        if "成交额" in day_k:
            for c in day_k["成交额"]["cmps"]:
                if c["pct"] is not None and c["pct"] >= 10:
                    hi.append("最新日成交 %s，%s %+.1f%%" % (money(day_k["成交额"]["value"]), c["label"], c["pct"]))
                    break
        if tgt.get("状态") == "领先":
            hi.append("月目标进度领先：完成 %.1f%% > 时间进度 %.1f%%" % (tgt["完成率"], tgt["时间进度"]))
    rc = [c for c in channels if c.get("ROI")]
    if len(rc) >= 2:
        best = max(rc, key=lambda c: c["ROI"])
        hi.append("渠道 ROI 最高：%s %.2f（占比 %.1f%%）" % (best["name"], best["ROI"], best["占比"]))
    boom = [s["name"] for s in skus if s["状态"] == "爆品"][:3]
    if boom:
        hi.append("爆品：%s（近4周周均销量高于均值 1.5 倍）" % "、".join(boom))
    sc = (content.get("场景词") or [])
    if sc and sc[0].get("千次曝光成交额"):
        hi.append("内容：场景词「%s」千次曝光成交额 %.1f 元，排第一" % (sc[0]["场景词"], sc[0]["千次曝光成交额"]))
    verified = (opp.get("counts") or {}).get("已验证")
    if verified:
        hi.append("外部机会：%d 个已验证，可进入放大决策" % verified)
    hi = hi[:3]
    for a in alerts[:3]:
        warn.append("[%s] %s：%s" % (a["级别"], a["指标"], a["说明"]))
    # 下一步三件事：待决策 → 逾期任务 → 断货/滞销 → 验证到期
    for c in (decision.get("pending") or [])[:2]:
        nxt.append({"事项": "拍板：%s" % c["事项"], "责任": c["负责人"] or "老板",
                    "检查标准": c["验证指标"] or "（决策卡未写验证指标，先补）"})
    for a in (execution.get("open") or []):
        if a["逾期天数"] and len(nxt) < 3:
            nxt.append({"事项": "催办逾期：%s（逾期 %d 天）" % (a["内容"][:28], a["逾期天数"]),
                        "责任": a["负责人"] or "（无人负责，先指定）", "检查标准": "状态改为已闭环，或给出新到期日"})
    for s in skus:
        if s["库存状态"] == "断货风险" and len(nxt) < 3:
            nxt.append({"事项": "评估补货：%s（可售 %s 周）" % (s["name"], s.get("可售周数")),
                        "责任": "商品/供应链负责人（待指定）", "检查标准": "当天给出补货量与到货日"})
    for r in (opp.get("overdue") or []):
        if len(nxt) < 3:
            nxt.append({"事项": "给验证出结论：%s" % r["名称"][:24], "责任": r["负责人"] or "（待指定）",
                        "检查标准": r["验证指标"] or "对照验证卡里的指标判断继续/证伪"})
    return {"headline": head, "highlights": hi, "warnings": warn, "next_actions": nxt[:3]}


def fmt_kpi(v, unit=""):
    if v is None:
        return "—"
    s = fmt_num(v)
    if unit == "元" and s.endswith(("万", "亿")):
        return s
    return s + (unit or "")


def fmt_int(v):
    if v is None:
        return "—"
    try:
        return "{:,.0f}".format(float(v))
    except (TypeError, ValueError):
        return "—"


def fmt_num(v):
    if v is None:
        return "—"
    if isinstance(v, (int, float)) and abs(v) >= 10000:
        return "%.1f万" % (v / 10000)
    if isinstance(v, float):
        return ("%.2f" % v).rstrip("0").rstrip(".")
    return str(v)


def quick_view_md(summary, cur, kpi, channels, skus):
    """给人看的一页速览（日报 / 周报 / 助理都可以直接引用）"""
    per = summary["period"]
    latest = summary["latest_data_date"]
    md = ["# 指标速览 · %s" % summary["company"], "",
          "> 生成时间：%s　数据区间：%s ~ %s（%d 天）　最新数据日：%s" % (
              summary["generated_at"], per["start"], per["end"], cur["days"], latest),
          ""]
    nar = summary.get("narrative") or {}
    if nar.get("headline"):
        md += ["## 一句话总评", "", nar["headline"], ""]
    ov = summary["boards"]["overview"]
    if ov.get("has_data"):
        md += ["## 经营总览", ""]
        t = ov.get("target") or {}
        if t.get("月目标"):
            md += ["- 本月（%s）目标 %s，累计 %s，完成率 %.1f%%，时间进度 %.1f%%（%s）；缺口 %s，剩余 %d 天需日均 %s" % (
                t["月份"], fmt_num(t["月目标"]), fmt_num(t["累计成交"]), t["完成率"], t["时间进度"], t["状态"],
                fmt_num(t["缺口"]), t["剩余天数"], fmt_num(t["剩余日均需完成"])),
                   "- 预计月底 %s（完成 %s%%）——口径：%s" % (
                       fmt_num(t.get("预计月底")), t.get("预计完成率", "—"), t.get("预测口径", "—")), ""]
        for title, key in (("最新日", "day"), ("近7天", "week"), ("本月累计", "month")):
            ks = ov[key]["kpis"]
            if not ks:
                continue
            md += ["### %s" % title, "", "| 指标 | 数值 | 对比 |", "| :--- | ---: | :--- |"]
            for k in ks:
                cmp_txt = "；".join("%s %s" % (c["label"], ("%+.1f%s" % (c["pct"], "pp" if c["kind"] == "pp" else "%"))
                                              if c["pct"] is not None else "—") for c in k["cmps"])
                md.append("| %s | %s | %s |" % (k["name"], fmt_kpi(k["value"], k["unit"]), cmp_txt))
            md.append("")
    md += ["## 核心指标（近 %d 天 vs 前一窗口）" % per["days"], "", "| 指标 | 本期 | 上期 | 环比 |", "| :--- | ---: | ---: | ---: |"]
    for k in kpi:
        md.append("| %s | %s | %s | %s |" % (
            k["name"], fmt_kpi(k["value"], k["unit"]),
            fmt_kpi(k["prev"], k["unit"]) if k["prev"] is not None else "—",
            ("%+.1f%%" % k["delta_pct"]) if k["delta_pct"] is not None else "—"))
    md += ["", "## 渠道", "", "| 渠道 | 销售额 | 占比 | 环比 | 客单价 | 退款率 | ROI |",
           "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for c in channels:
        md.append("| %s | %s | %.1f%% | %s | %s | %s | %s |" % (
            c["name"], fmt_num(c["销售额"]), c["占比"],
            ("%+.1f%%" % c["环比"]) if c["环比"] is not None else "—",
            fmt_num(c["客单价"]), ("%.1f%%" % c["退款率"]) if c["退款率"] is not None else "—",
            fmt_num(c["ROI"])))
    if skus:
        md += ["", "## 商品（近%d周口径）" % RECENT_WEEKS, "",
               "| SKU | 近%d周销售额 | 贡献占比 | 周均销量 | 库存 | 可售周数 | 状态 | 库存状态 |" % RECENT_WEEKS,
               "| :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |"]
        for s in skus[:12]:
            md.append("| %s | %s | %.1f%% | %s | %s | %s | %s | %s |" % (
                s["name"], fmt_num(s["近4周销售额"]), s["贡献占比"], fmt_int(s.get("周均销量")), fmt_int(s["库存"] or 0),
                fmt_num(s.get("可售周数")), s["状态"], s["库存状态"]))
    opp = summary["boards"]["opportunity"]
    if opp["has_data"]:
        md += ["", "## 外部机会（验证状态）", "",
               "- " + "　".join("%s %d" % (k, v) for k, v in opp["counts"].items())]
        for r in opp["overdue"]:
            md.append("- ⚠ 逾期：%s（截止 %s，%s）" % (r["名称"], r["截止日"], r["状态"]))
    ex = summary["boards"]["execution"]
    if ex["has_data"]:
        md += ["", "## 组织执行", "", "- 任务 %d 个，已闭环 %d，逾期 %d" % (ex["total"], ex["closed"], ex["overdue"]), ""]
        md += ["| 项目 | 进度 | 任务 | 逾期 | 异常 | 负责人 |", "| :--- | ---: | ---: | ---: | ---: | :--- |"]
        for p in ex["projects"]:
            md.append("| %s | %d%% | %d/%d | %d | %d | %s |" % (
                p["项目"], p["进度"], p["已闭环"], p["任务数"], p["逾期"], p["异常"], p["负责人"]))
        md += ["", "### 未闭环事项（谁在管、管到哪了）", "",
               "| 事项 | 负责人 | 状态 | 到期日 | 逾期 |", "| :--- | :--- | :--- | :--- | ---: |"]
        for a in ex["open"]:
            md.append("| %s | %s | %s | %s | %s |" % (
                a["内容"][:36], a["负责人"] or "—", a["状态"], a["到期日"] or "—",
                ("%d天" % a["逾期天数"]) if a["逾期天数"] else "—"))
    dc = summary["boards"]["decision"]
    if dc["has_data"]:
        md += ["", "## CEO 决策", ""]
        for k in TRADEOFFS:
            items = dc["matrix"].get(k) or []
            if items:
                md.append("- **%s**：%s" % (k, "；".join("%s（%s）" % (c["事项"][:20], c["优先级"]) for c in items)))
        if dc["pending"]:
            md.append("- 待决策：%s" % "；".join("%s（等了 %s 天）" % (c["事项"][:20], c["待决策天数"]) for c in dc["pending"]))
    if summary["alerts"]:
        md += ["", "## 预警", ""]
        for a in summary["alerts"]:
            md.append("- **[%s]** [%s] %s：%s" % (a["级别"], a.get("看板", ""), a["指标"], a["说明"]))
    if nar.get("next_actions"):
        md += ["", "## 下一步最该做的三件事", "", "| 事项 | 责任 | 检查标准 |", "| :--- | :--- | :--- |"]
        for n in nar["next_actions"]:
            md.append("| %s | %s | %s |" % (n["事项"], n["责任"], n["检查标准"]))
    return md


if __name__ == "__main__":
    sys.exit(main())
