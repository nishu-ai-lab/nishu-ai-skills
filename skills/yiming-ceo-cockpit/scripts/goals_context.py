#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
goals_context.py — 目标 / 周会结论 / 经营上下文包（由 compute_metrics.py 调用，不单独运行）

解决的问题：以前 AI 只能从 _企业档案.md 读一个静态数字，不知道 GMV 目标被周会改过，
也不知道上周开会定了什么。现在：

  表0 经营目标       —— 带“生效日 / 来源 / 更新人”的目标台账，同一周期可以有多个版本（周会调整 = 新增一行）
  表7 周会结论       —— 每周例会的结论台账（目标调整 / 策略取舍 / 资源调配 / 风险处置）
  _经营上下文.md/json —— 把【目标 + 周会结论 + 历史策略 + 48 小时验证 + 经营结果】合成一份，
                         自动周报、CEO 助理、定时简报开工前必须先读它（见 references/08）

目标读取优先级：命令行 --monthly-target  >  表0 当月最新版本  >  档案「月销售目标」  >  日目标 × 当月天数。
"""
import re
from datetime import date, datetime, timedelta

GMV_NAMES = {"GMV", "成交", "成交额", "销售额", "销售目标", "成交金额"}
ALL_SCOPE = {"", "全渠道", "全部", "总", "整体", "全店"}
MEET_LIVE = {"生效中", "待确认", "执行中", ""}


# ---------------------------------------------------------------- 基础解析
def _g(idx, r, k):
    return r[idx[k]].strip() if k in idx and idx[k] < len(r) else ""


def _num(raw, parse_cn_number):
    s = re.sub(r"[^\d.万千亿kKwW零一二两三四五六七八九十百]", "", str(raw or ""))
    if not s:
        return None
    try:
        return parse_cn_number(s) or None
    except Exception:  # noqa: BLE001
        return None


def norm_period(s):
    s = (s or "").strip()
    if s.startswith("月") or "month" in s.lower():
        return "月"
    if s.startswith("周") or "week" in s.lower():
        return "周"
    if s.startswith("日") or "day" in s.lower():
        return "日"
    return s


def iso_week_label(d):
    y, w, _ = d.isocalendar()
    return "%d-W%02d" % (y, w)


def norm_applies(period, s, to_date):
    s = (s or "").strip()
    if not s:
        return ""
    if period == "周":
        m = re.match(r"^(\d{4})\D{0,3}[Ww](\d{1,2})$", s)
        if m:
            return "%04d-W%02d" % (int(m.group(1)), int(m.group(2)))
        d = to_date(s)                      # 写成周起始日也认
        if d:
            return iso_week_label(d)
        return s
    if period == "月":
        m = re.match(r"^(\d{4})\D{0,2}(\d{1,2})", s)
        if m:
            return "%04d-%02d" % (int(m.group(1)), int(m.group(2)))
    return s


# ---------------------------------------------------------------- 表0 经营目标
def load_goals(path, read_csv, to_date, parse_cn_number):
    rows = []
    if not path:
        return rows
    h, rs = read_csv(path)
    idx = {x.strip(): i for i, x in enumerate(h)}
    for r in rs:
        raw = _g(idx, r, "目标值")
        if not raw:
            continue
        period = norm_period(_g(idx, r, "周期"))
        eff = to_date(_g(idx, r, "生效日"))
        rows.append({
            "生效日": eff.isoformat() if eff else "",
            "周期": period,
            "适用期": norm_applies(period, _g(idx, r, "适用期"), to_date),
            "范围": _g(idx, r, "范围") or "全渠道",
            "指标": _g(idx, r, "指标") or "GMV",
            "目标值": _num(raw, parse_cn_number),
            "目标原文": raw,
            "来源": _g(idx, r, "来源"),
            "更新人": _g(idx, r, "更新人"),
            "备注": _g(idx, r, "备注"),
        })
    return rows


def _is_gmv(m):
    return m.strip().upper() in {x.upper() for x in GMV_NAMES}


def pick_goal(goals, period, applies, on_date, scope_all=True):
    """取某周期某适用期的**最新生效版本**，并带出上一版（用来说明“目标被谁、什么时候改过”）。"""
    cands = [g for g in goals
             if g["周期"] == period and g["适用期"] == applies and g["目标值"]
             and _is_gmv(g["指标"]) and (g["范围"] in ALL_SCOPE) == scope_all
             and g["生效日"] and g["生效日"] <= on_date.isoformat()]
    if not cands:
        return None
    cands.sort(key=lambda g: g["生效日"])
    cur = dict(cands[-1])
    cur["上一版"] = cands[-2] if len(cands) >= 2 else None
    cur["版本数"] = len(cands)
    return cur


def other_goals(goals, applies_month, on_date, applies_week=""):
    """当月 / 当周的非“全渠道 GMV”目标：ROI、费比、退款率、渠道目标，以及文字型目标
    （例如指标=本轮测试切片，目标值=“送礼人群×送人不踩雷”）。每个（周期,范围,指标）取最新版本。"""
    best = {}
    for g in goals:
        ok = (g["周期"] == "月" and g["适用期"] == applies_month) or \
             (g["周期"] == "周" and applies_week and g["适用期"] == applies_week)
        if not ok or not g["目标原文"] or not g["生效日"] or g["生效日"] > on_date.isoformat():
            continue
        if _is_gmv(g["指标"]) and g["范围"] in ALL_SCOPE:
            continue
        k = (g["周期"], g["范围"], g["指标"])
        if k not in best or g["生效日"] >= best[k]["生效日"]:
            best[k] = g
    return sorted(best.values(), key=lambda x: (x["周期"], x["范围"], x["指标"]))


# ---------------------------------------------------------------- 时间窗口（48 小时 / 周 / 近 7 天 / 月）
def _agg(days):
    a = {"成交": 0.0, "订单": 0.0, "消耗": 0.0, "访客": 0.0, "退款": 0.0, "天数": len(days)}
    for d in days:
        a["成交"] += d.get("amount") or 0
        a["订单"] += d.get("orders") or 0
        a["消耗"] += d.get("spend") or 0
        a["访客"] += d.get("visitors") or 0
        a["退款"] += d.get("refund") or 0
    a["ROI"] = round(a["成交"] / a["消耗"], 2) if a["消耗"] else None
    a["转化率"] = round(a["订单"] / a["访客"] * 100, 2) if a["访客"] else None
    a["客单价"] = round(a["成交"] / a["订单"], 2) if a["订单"] else None
    a["退款率"] = round(a["退款"] / a["成交"] * 100, 1) if a["成交"] else None
    return a


def _chg(cur, prev):
    return round((cur - prev) / prev * 100, 1) if prev else None


def build_windows(daily):
    """半周（48 小时）/ 周 / 近 7 天 / 本月 四个窗口，各带上一窗口对比。
    “48 小时”按**最近 2 个完整数据日**算（日表没有小时粒度，口径写在 note 里）。"""
    ds = [dict(d, _d=date.fromisoformat(str(d["date"])[:10])) for d in (daily or [])]
    if not ds:
        return []
    last = ds[-1]["_d"]
    out = []

    def add(name, cur_days, prev_days, note):
        if not cur_days:
            return
        c, p = _agg(cur_days), (_agg(prev_days) if prev_days else None)
        row = {"窗口": name, "区间": "%s ~ %s" % (cur_days[0]["_d"], cur_days[-1]["_d"]), "说明": note, "指标": c}
        if p:
            row["对比区间"] = "%s ~ %s" % (prev_days[0]["_d"], prev_days[-1]["_d"])
            row["环比"] = {k: _chg(c[k], p[k]) for k in ("成交", "订单", "消耗", "访客")}
            row["环比"]["ROI"] = _chg(c["ROI"], p["ROI"]) if c["ROI"] and p["ROI"] else None
        out.append(row)

    add("48 小时（半周）", ds[-2:], ds[-4:-2], "最近 2 个完整数据日 vs 再前 2 天；日表无小时粒度")
    mon = last - timedelta(days=last.weekday())
    add("本周（周一至最新日）", [d for d in ds if mon <= d["_d"] <= last],
        [d for d in ds if mon - timedelta(days=7) <= d["_d"] <= last - timedelta(days=7)], "对比上周同期天数")
    add("近 7 天", ds[-7:], ds[-14:-7], "最近 7 个数据日 vs 前 7 天")
    ms = last.replace(day=1)
    py, pm = (ms.year - 1, 12) if ms.month == 1 else (ms.year, ms.month - 1)
    add("本月累计", [d for d in ds if d["_d"] >= ms],
        [d for d in ds if d["_d"].year == py and d["_d"].month == pm and d["_d"].day <= last.day], "对比上月同期天数")
    return out


# ---------------------------------------------------------------- 表7 周会结论
def load_meetings(path, read_csv, to_date):
    rows = []
    if not path:
        return rows
    h, rs = read_csv(path)
    idx = {x.strip(): i for i, x in enumerate(h)}
    for r in rs:
        concl = _g(idx, r, "结论")
        if not concl:
            continue
        d0 = to_date(_g(idx, r, "会议日期") or _g(idx, r, "日期"))
        eff = to_date(_g(idx, r, "生效日"))
        rows.append({"会议日期": d0.isoformat() if d0 else "", "周次": _g(idx, r, "周次"),
                     "类型": _g(idx, r, "类型") or "其它", "结论": concl, "依据": _g(idx, r, "依据"),
                     "负责人": _g(idx, r, "负责人"), "生效日": eff.isoformat() if eff else "",
                     "状态": _g(idx, r, "状态") or "生效中", "关联对象": _g(idx, r, "关联对象")})
    rows.sort(key=lambda m: m["会议日期"], reverse=True)
    return rows


def meeting_summary(meetings, asof):
    if not meetings:
        return {"has_data": False, "rows": [], "latest_date": None, "days_since": None, "latest": [], "pending": [], "live": []}
    dated = [m for m in meetings if m["会议日期"]]
    latest_date = max((m["会议日期"] for m in dated), default=None)
    days_since = (asof - date.fromisoformat(latest_date)).days if latest_date else None
    return {
        "has_data": True, "rows": meetings[:30], "latest_date": latest_date, "days_since": days_since,
        "latest": [m for m in meetings if m["会议日期"] == latest_date],
        "pending": [m for m in meetings if m["状态"] == "待确认"],
        "live": [m for m in meetings if m["状态"] in MEET_LIVE],
    }


def meeting_alerts(goals, meetings, asof):
    """返回 [(级别, 指标, 说明)]：周会结论过期；周会调整了目标但表0 没有跟上（AI 就会用旧目标）。"""
    out = []
    ms = meeting_summary(meetings, asof)
    if ms["has_data"] and ms["days_since"] is not None and ms["days_since"] > 10:
        out.append(("中", "周会结论未更新",
                    "最近一次周会结论是 %s（已 %d 天），本周的会开了吗？结论要记进表7，AI 才知道" % (ms["latest_date"], ms["days_since"])))
    for m in meetings:
        if m["类型"] != "目标调整" or m["状态"] not in ("生效中", "待确认", "") or not m["会议日期"]:
            continue
        synced = any(g["生效日"] >= m["会议日期"] for g in goals)
        if not synced:
            out.append(("高", "目标未同步",
                        "%s 周会定了「%s」，但表0 经营目标在这之后没有新版本——AI 仍会按旧目标算完成率，请补一行表0" % (
                            m["会议日期"], m["结论"][:30])))
    return out


# ---------------------------------------------------------------- 48 小时验证（表5 扩展列）
def parse_dt(s):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def verification_clock(limit_text, start_text, due_date, now):
    """48 小时 / N 小时 / N 天 验证的倒计时。返回 dict 或 None。
    优先：启动时间 + 时限；没有启动时间就退回验证截止日（当天 23:59）。"""
    limit_text = (limit_text or "").strip()
    hours = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(小时|h|H)", limit_text)
    if m:
        hours = float(m.group(1))
    else:
        m = re.search(r"(\d+(?:\.\d+)?)\s*天", limit_text)
        if m:
            hours = float(m.group(1)) * 24
    start = parse_dt(start_text)
    deadline = None
    if start and hours:
        deadline = start + timedelta(hours=hours)
    elif due_date:
        deadline = datetime.combine(due_date, datetime.min.time()) + timedelta(hours=23, minutes=59)
    if not deadline:
        return None
    left_h = round((deadline - now).total_seconds() / 3600, 1)
    return {"时限": limit_text or "", "启动时间": start.strftime("%Y-%m-%d %H:%M") if start else "",
            "截止时刻": deadline.strftime("%Y-%m-%d %H:%M"), "剩余小时": left_h,
            "是48小时": bool(hours and abs(hours - 48) < 0.01)}


# ---------------------------------------------------------------- 经营上下文包
def _wan(v):
    if v is None:
        return "—"
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    return "%.1f万" % (v / 10000) if abs(v) >= 10000 else "{:,.0f}".format(v)


def knowledge_refs(root):
    """知识库与历史结论的文件路径清单（自动周报的第二个输入：品牌知识库 / 历史结论 / 上次会议纪要）。只列路径，不读内容。"""
    import os
    refs = {"判断库": [], "上一份周报": None, "最近日报": None, "归因与复盘": []}
    if not root:
        return refs
    jd = os.path.join(root, "06_判断库")
    if os.path.isdir(jd):
        refs["判断库"] = [os.path.join("06_判断库", f) for f in sorted(os.listdir(jd))
                       if f.lower().endswith(".md") and not f.startswith("_")]

    def newest(sub):
        p = os.path.join(root, "09_经营分析", sub)
        if not os.path.isdir(p):
            return []
        fs = [f for f in os.listdir(p) if f.lower().endswith(".md") and not f.startswith("_")]
        return [os.path.join("09_经营分析", sub, f) for f in sorted(fs, reverse=True)]
    wk = newest("周报")
    refs["上一份周报"] = wk[0] if wk else None
    dl = newest("日报")
    refs["最近日报"] = dl[0] if dl else None
    refs["归因与复盘"] = (newest("归因")[:2] + newest("复盘")[:2])
    return refs


def build_context(summary, goals, meetings, asof, goal_pick_month, goal_pick_week, root=None):
    boards = summary.get("boards") or {}
    ov = boards.get("overview") or {}
    tgt = ov.get("target") or {}
    dec = boards.get("decision") or {}
    opp = boards.get("opportunity") or {}
    exe = boards.get("execution") or {}
    ms = meeting_summary(meetings, asof)

    must, should, warn = [], [], []
    if not tgt.get("月目标"):
        must.append("本月 GMV 目标（表0 经营目标 / 档案「月销售目标」都没有）")
    elif not goal_pick_month:
        warn.append("本月目标来自档案或日目标折算，不是表0 的有版本记录——建议在表0 登记（写明来源、更新人），周会改目标时才追得到")
    if not ov.get("has_data"):
        must.append("经营结果（表1 没有数据）")
    if not ms["has_data"]:
        should.append("周会结论（表7 为空；第一次周报可写“无周会结论”）")
    elif ms["days_since"] is not None and ms["days_since"] > 10:
        warn.append("最近一次周会结论已 %d 天前（%s）" % (ms["days_since"], ms["latest_date"]))
    if not dec.get("has_data"):
        should.append("历史策略（表6 经营决策卡为空；第一次周报可写“无回看对象”）")

    month_hist = []
    if tgt.get("月份"):
        month_hist = sorted([g for g in goals if g["周期"] == "月" and g["适用期"] == tgt["月份"]],
                            key=lambda g: g["生效日"])
    wk_label = iso_week_label(date.fromisoformat(summary["latest_data_date"])) if summary.get("latest_data_date") else ""
    other = other_goals(goals, tgt.get("月份", ""), asof, wk_label) if tgt.get("月份") else []
    windows = build_windows(summary.get("daily"))
    refs = knowledge_refs(root)
    if not refs["判断库"]:
        should.append("知识库 / 历史结论（06_判断库 里没有资料；周报的“上次会议纪要 / 历史结论”无处可读）")

    strategies = []
    for c in (dec.get("cards") or [])[:40]:
        need_review = bool(c.get("复查日") and c["复查日"] <= asof.isoformat() and c["状态"] not in ("已验证", "已放弃"))
        strategies.append(dict(c, 需回看=need_review))

    verification = [r for r in (opp.get("rows") or [])]
    day = ov.get("day") or {}
    wk = ov.get("week") or {}

    def kmap(block):
        return {k["name"]: {"value": k["value"], "cmps": k.get("cmps")} for k in (block or {}).get("kpis", [])}

    ctx = {
        "asof": asof.isoformat(), "company": summary.get("company"),
        "latest_data_date": summary.get("latest_data_date"),
        "ready_for_weekly": not must, "must_have_missing": must, "should_have_missing": should, "warnings": warn,
        "goals": {
            "月GMV目标": tgt.get("月目标"), "目标月份": tgt.get("月份"), "来源": tgt.get("来源"),
            "生效版本": goal_pick_month, "本月历史版本": month_hist,
            "累计成交": tgt.get("累计成交"), "完成率": tgt.get("完成率"), "时间进度": tgt.get("时间进度"),
            "缺口": tgt.get("缺口"), "剩余日均需完成": tgt.get("剩余日均需完成"), "预计月底": tgt.get("预计月底"),
            "日目标": tgt.get("日目标"), "本周": tgt.get("本周目标") or ({"目标": goal_pick_week["目标值"]} if goal_pick_week else None),
            "其它目标": other,
        },
        "meetings": ms,
        "strategies": strategies,
        "verification": verification,
        "windows": windows,
        "knowledge_refs": refs,
        "results": {
            "最新日": {"date": day.get("date"), "kpis": kmap(day)},
            "近7天": kmap(wk),
            "渠道": [{k: c.get(k) for k in ("name", "销售额", "占比", "环比", "ROI", "退款率")} for c in (summary.get("channels") or [])],
            "商品风险": [{"SKU": s["name"], "标签": s["状态"], "库存状态": s["库存状态"], "可售周数": s.get("可售周数")}
                     for s in (summary.get("skus") or []) if s["状态"] != "平销" or s["库存状态"] != "正常"],
            "项目进度": [{k: p.get(k) for k in ("项目", "进度", "任务数", "逾期", "异常")} for p in (exe.get("projects") or [])],
            "预警": summary.get("alerts") or [],
        },
    }
    return ctx, context_md(ctx)


def context_md(c):
    g, ms = c["goals"], c["meetings"]
    L = ["# 经营上下文包 · %s" % (c.get("company") or ""), "",
         "> 生成：%s　数据截止：%s　**自动周报 / CEO 助理 / 定时简报开工前必须先读这一份**（目标 + 周会结论 + 历史策略 + 48 小时验证 + 经营结果）。" % (
             c["asof"], c.get("latest_data_date") or "—"), ""]
    if c["must_have_missing"]:
        L += ["## ⛔ 缺必需输入，周报不能硬写", ""] + ["- %s" % x for x in c["must_have_missing"]] + [""]
    if c["should_have_missing"]:
        L += ["## ⚠ 缺口（周报里要写明“无”，不要编）", ""] + ["- %s" % x for x in c["should_have_missing"]] + [""]
    if c["warnings"]:
        L += ["## 提示", ""] + ["- %s" % x for x in c["warnings"]] + [""]

    L += ["## 一、目标", ""]
    if g.get("月GMV目标"):
        L.append("- **本月（%s）GMV 目标 %s**　来源：%s" % (g.get("目标月份"), _wan(g["月GMV目标"]), g.get("来源") or "—"))
        v = g.get("生效版本")
        if v:
            L.append("- 生效版本：%s 生效｜来源=%s｜更新人=%s%s" % (
                v["生效日"], v.get("来源") or "—", v.get("更新人") or "—", ("｜备注：" + v["备注"]) if v.get("备注") else ""))
            if v.get("上一版"):
                pv = v["上一版"]
                delta = (v["目标值"] or 0) - (pv["目标值"] or 0)
                L.append("- **目标被调整过**：上一版 %s（%s 生效，来源=%s）→ 现行 %s（%+.1f万）" % (
                    _wan(pv["目标值"]), pv["生效日"], pv.get("来源") or "—", _wan(v["目标值"]), delta / 10000))
        if g.get("完成率") is not None:
            L.append("- 本月累计 %s，完成 %.1f%%，时间进度 %.1f%%，缺口 %s，剩余日均需 %s，预计月底 %s（简单外推）" % (
                _wan(g["累计成交"]), g["完成率"], g["时间进度"], _wan(g["缺口"]),
                _wan(g.get("剩余日均需完成")), _wan(g.get("预计月底"))))
    else:
        L.append("- （没有 GMV 目标——先问老板，写入表0 或档案）")
    wk = g.get("本周")
    if wk and wk.get("目标"):
        L.append("- 本周（%s）GMV 目标 %s，本周累计 %s，完成 %s" % (
            wk.get("适用期", ""), _wan(wk["目标"]), _wan(wk.get("累计")),
            ("%.1f%%" % wk["完成率"]) if wk.get("完成率") is not None else "—"))
    if g.get("日目标"):
        L.append("- 日目标 %s" % _wan(g["日目标"]))
    for o in g.get("其它目标") or []:
        L.append("- [%s目标] %s｜%s：%s（%s 生效，来源=%s）" % (
            o["周期"], o["范围"], o["指标"], o["目标原文"], o["生效日"], o.get("来源") or "—"))

    L += ["", "## 二、周会结论", ""]
    if not ms["has_data"]:
        L.append("- （表7 还没有周会结论）")
    else:
        L.append("最近一次周会：**%s**（距今 %s 天）" % (ms["latest_date"], ms["days_since"]))
        L += ["", "| 日期 | 类型 | 结论 | 负责人 | 生效日 | 状态 | 关联 |", "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |"]
        for m in ms["rows"][:12]:
            L.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                m["会议日期"], m["类型"], m["结论"], m["负责人"] or "—", m["生效日"] or "—", m["状态"], m["关联对象"] or "—"))

    L += ["", "## 三、历史策略（表6 经营决策卡，周报必须逐条回看）", ""]
    if not c["strategies"]:
        L.append("- （表6 为空）")
    else:
        L += ["| 日期 | 取舍 | 决策事项 | 依据 | 验证指标 | 状态 | 复查日 | 要不要回看 |", "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |"]
        for s in c["strategies"][:20]:
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                s["日期"], s["取舍"], s["事项"], s["依据"] or "—", s["验证指标"] or "—", s["状态"], s["复查日"] or "—",
                "**到期，必须回看**" if s["需回看"] else "—"))
        L += ["", "回看写法：当时怎么定的 → 验证指标的实际结果（引用数字）→ 有效 / 无效 / 还没数据。"]

    L += ["", "## 四、48 小时验证 / 外部机会", ""]
    if not c["verification"]:
        L.append("- （表5 为空）")
    else:
        L += ["| 编号 | 机会 | 状态 | 时限 | 截止时刻 | 剩余 | 验证指标 | 实测值 | 判定 | 结论 |", "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |"]
        for r in c["verification"]:
            left = r.get("剩余小时")
            ltxt = "—" if left is None else (("剩 %.0f 小时" % left) if left >= 0 else ("**已超 %.0f 小时**" % -left))
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                r["编号"] or "—", r["名称"], r["状态"], r.get("时限") or "—", r.get("截止时刻") or r["截止日"] or "—", ltxt,
                r["验证指标"] or "—", r.get("实测值") or "—", r.get("判定") or "—", r["结论"] or "—"))

    res = c["results"]
    L += ["", "## 五、经营结果", ""]
    if c.get("windows"):
        L += ["### 时间窗口（48 小时复盘 / 周报直接取用，各自对比上一窗口）", "",
              "| 窗口 | 区间 | 成交 | 环比 | 消耗 | ROI | 转化率 | 客单价 | 退款率 |", "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for w in c["windows"]:
            m, ch = w["指标"], (w.get("环比") or {})
            pc = lambda v: "—" if v is None else "%+.1f%%" % v   # noqa: E731
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                w["窗口"], w["区间"], _wan(m["成交"]), pc(ch.get("成交")), _wan(m["消耗"]),
                m["ROI"] if m["ROI"] is not None else "—", ("%s%%" % m["转化率"]) if m["转化率"] is not None else "—",
                m["客单价"] if m["客单价"] is not None else "—", ("%s%%" % m["退款率"]) if m["退款率"] is not None else "—"))
        L += ["", "> 48 小时口径：" + c["windows"][0]["说明"], ""]
    day = res.get("最新日") or {}
    if day.get("kpis"):
        L.append("- 最新日（%s）：%s" % (day.get("date"), "；".join(
            "%s %s" % (k, _wan(v["value"]) if k in ("成交额", "净成交额", "消耗（投放花费）") else v["value"])
            for k, v in list(day["kpis"].items())[:6])))
    if res.get("渠道"):
        L.append("- 渠道（近期窗口）：" + "；".join("%s %s（占比 %s%%，ROI %s）" % (
            x["name"], _wan(x["销售额"]), x["占比"], x["ROI"] if x["ROI"] is not None else "—") for x in res["渠道"]))
    if res.get("商品风险"):
        L.append("- 商品风险：" + "；".join("%s（%s / %s，可售 %s 周）" % (
            x["SKU"], x["标签"], x["库存状态"], x["可售周数"]) for x in res["商品风险"]))
    if res.get("项目进度"):
        L.append("- 项目进度：" + "；".join("%s %s%%（逾期 %s）" % (p["项目"], p["进度"], p["逾期"]) for p in res["项目进度"]))
    if res.get("预警"):
        L += ["", "### 预警", ""] + ["- **[%s]** [%s] %s：%s" % (a["级别"], a.get("看板", ""), a["指标"], a["说明"]) for a in res["预警"]]

    kr = c.get("knowledge_refs") or {}
    L += ["", "## 六、知识库与历史结论（路径；写周报前按需打开，不要凭印象）", ""]
    if kr.get("判断库"):
        L.append("- 判断库：" + "、".join(kr["判断库"]))
    L.append("- 上一份周报：%s" % (kr.get("上一份周报") or "（还没有，第一次周报）"))
    if kr.get("最近日报"):
        L.append("- 最近日报：%s" % kr["最近日报"])
    if kr.get("归因与复盘"):
        L.append("- 归因 / 复盘：" + "、".join(kr["归因与复盘"]))

    L += ["", "## 七、周报必须回答（对照这份清单自检）", "",
          "1. 本月 / 本周 GMV 目标是多少、**是谁什么时候定或改的**，现在完成多少、差多少？",
          "2. 上一次周会定了什么？本周有没有落实？（表7）",
          "3. 上一轮策略（表6）逐条回看：有效 / 无效 / 还没数据，各引用数字。",
          "4. 48 小时验证（表5）：到点的给判定（通过 / 未通过 / 待定），没到点的写剩余时间。",
          "5. 本周经营结果与目标的关系（领先 / 落后原因，人货场）。",
          "6. 下一轮取舍（继续 / 增加 / 改善 / 停止）——写完交给 CEO 助理记进表6，周会结论记进表7，目标若调整记进表0。", ""]
    return "\n".join(L)
