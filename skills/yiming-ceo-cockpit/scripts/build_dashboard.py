#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
build_dashboard.py — 读 _数据摘要.json → 生成自包含 HTML 的「CEO 经营驾驶舱」（左侧菜单 · 六个看板）。

六个看板（静态起步与动态运行共用同一套结构）：
  1 经营总览（日度）   本月目标 · 累计成交 · 目标完成率 · 目标缺口；含今日成交 / 消耗 / ROI
  2 商品经营（日/周）  SKU 成交 · 销售贡献 · 转化 · 退款 · 重点商品
  3 内容渠道（日/周）  高价值笔记 · 人群场景 · 商访 · 加购 · 成交 · 投放 ROI
  4 外部机会（周度）   候选人群 · 场景 · 新需求 · 验证状态
  5 组织执行（日/周）  核心项目 · 任务负责人 · 完成状态 · 异常
  6 CEO 决策（周度）   高价值动作 · 经营风险 · 待决策事项 · 下周优先级

纯 Python 标准库，零依赖。产物特点：
  · 完全自包含（内联 CSS + 内联 SVG + 少量内联 JS 做菜单切换），不联网、不依赖任何 CDN，双击即开
  · 左侧菜单切换六个看板；经营总览里「最新日 / 近7天 / 本月」可切换（日维度）
  · 中文友好（系统字体栈），浅色米白主题，涨红跌绿（中国市场习惯）
  · 可直接用浏览器打印成 A4 横向 PDF（打印时六个看板依次排开）
  · 没有数据的看板不会空白：显示“还缺什么、怎么补”，所以初期只有基础数据也能出完整结构

用法：
  python build_dashboard.py --summary "C:/.../08_驾驶舱/_数据摘要.json"
  python build_dashboard.py --summary "..." --company "某品牌" --out "C:/.../CEO总览.html" --mode dynamic
  python build_dashboard.py --summary "..." --brief "C:/.../简报.md"   # 把 AI 周报嵌进「CEO 决策」看板
"""
import argparse
import html
import json
import math
import os
import re
import sys
from datetime import datetime

BG = "#F6F4EF"
CARD = "#FFFFFF"
INK = "#26241F"
SUB = "#6B6459"
LINE = "#E3DED2"
RED = "#C0392B"      # 涨 / 预警
GREEN = "#1E8449"    # 跌
BLUE = "#2E5C8A"
GOLD = "#B8860B"
GREY = "#9A9284"

PALETTE = [BLUE, RED, GOLD, GREEN, "#7D5BA6", "#3E8E8E", "#B5651D", "#5D6D7E"]

# (页面 id, 菜单名, 更新逻辑, 序号)
BOARDS = [
    ("overview", "经营总览", "日度", "1"),
    ("product", "商品经营", "日 / 周", "2"),
    ("content", "内容渠道", "日 / 周", "3"),
    ("opp", "外部机会", "周度", "4"),
    ("exec", "组织执行", "日 / 周", "5"),
    ("decision", "CEO 决策", "周度", "6"),
]
BOARD_ALERT_KEY = {"overview": "经营总览", "product": "商品经营", "content": "内容渠道",
                   "opp": "外部机会", "exec": "组织执行", "decision": "CEO 决策"}


def e(s):
    return html.escape(str(s if s is not None else ""))


def fm(v):
    """金额格式化"""
    if v is None:
        return "—"
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    a = abs(v)
    if a >= 1e8:
        return "%.2f亿" % (v / 1e8)
    if a >= 1e4:
        return "%.1f万" % (v / 1e4)
    if a >= 100:
        return "{:,.0f}".format(v)
    return "{:,.1f}".format(v)


def fn(v):
    if v is None:
        return "—"
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    return "{:,.0f}".format(v)


def fp(v):
    return "—" if v is None else "%+.1f%%" % v


def f1(v, suffix=""):
    return "—" if v is None else ("%.1f" % v) + suffix


def f2(v, suffix=""):
    return "—" if v is None else ("%.2f" % v) + suffix


# ============================ SVG 图表 ============================

def svg_multiline(labels, series, w=760, h=270, hline=None, hline_label=""):
    """多折线。series: [{'name','color','values':[v|None],'dash':bool,'width':float,'area':bool}]"""
    n = len(labels)
    allv = [v for s in series for v in s["values"] if v is not None]
    if not n or not allv:
        return "<p class='empty'>暂无趋势数据</p>"
    pad_l, pad_r, pad_t, pad_b = 62, 18, 24, 42
    iw, ih = w - pad_l - pad_r, h - pad_t - pad_b
    vmax = max(allv + ([hline] if hline else []))
    vmin = 0
    vmax = vmax * 1.1 or 1
    span = (vmax - vmin) or 1

    def X(i):
        return pad_l + (iw * i / max(1, n - 1))

    def Y(v):
        return pad_t + ih - ih * (v - vmin) / span

    parts = ["<svg viewBox='0 0 %d %d' class='chart' role='img'>" % (w, h)]
    for g in range(5):
        gv = vmin + span * g / 4
        gy = Y(gv)
        parts.append("<line x1='%d' y1='%.1f' x2='%d' y2='%.1f' stroke='%s' stroke-width='1'/>"
                     % (pad_l, gy, w - pad_r, gy, LINE))
        parts.append("<text x='%d' y='%.1f' class='ax' text-anchor='end'>%s</text>" % (pad_l - 8, gy + 4, fm(gv)))
    if hline:
        hy = Y(hline)
        parts.append("<line x1='%d' y1='%.1f' x2='%d' y2='%.1f' stroke='%s' stroke-width='1.2' stroke-dasharray='5 4'/>"
                     % (pad_l, hy, w - pad_r, hy, GREY))
        parts.append("<text x='%d' y='%.1f' class='ax' text-anchor='end' style='fill:%s'>%s %s</text>"
                     % (w - pad_r, hy - 5, GREY, e(hline_label), fm(hline)))
    for s in series:
        pts_i = [(i, v) for i, v in enumerate(s["values"]) if v is not None]
        if not pts_i:
            continue
        pts = " ".join("%.1f,%.1f" % (X(i), Y(v)) for i, v in pts_i)
        if s.get("area"):
            area = "M %.1f,%.1f L %s L %.1f,%.1f Z" % (
                X(pts_i[0][0]), pad_t + ih, pts.replace(" ", " L "), X(pts_i[-1][0]), pad_t + ih)
            parts.append("<path d='%s' fill='%s' opacity='0.10'/>" % (area, s["color"]))
        parts.append("<polyline points='%s' fill='none' stroke='%s' stroke-width='%s' stroke-linejoin='round' "
                     "stroke-linecap='round'%s/>" % (pts, s["color"], s.get("width", 2.2),
                                                      " stroke-dasharray='5 4'" if s.get("dash") else ""))
        if not s.get("dash") and len(pts_i) <= 62:
            for i, v in pts_i:
                parts.append("<circle cx='%.1f' cy='%.1f' r='2.2' fill='%s'/>" % (X(i), Y(v), s["color"]))
    step = max(1, n // 8)
    for i in range(0, n, step):
        parts.append("<text x='%.1f' y='%d' class='ax' text-anchor='middle'>%s</text>"
                     % (X(i), h - 16, e(labels[i][5:] if len(labels[i]) >= 8 else labels[i])))
    # 图例
    lx = pad_l
    for s in series:
        parts.append("<rect x='%d' y='6' width='14' height='3' fill='%s'/>" % (lx, s["color"]))
        parts.append("<text x='%d' y='11' class='lg'>%s</text>" % (lx + 19, e(s["name"])))
        lx += 19 + 13 * len(s["name"]) + 14
    parts.append("</svg>")
    return "".join(parts)


def svg_bars(items, w=420, h=260):
    """items: [(label, value)]"""
    if not items:
        return "<p class='empty'>暂无数据</p>"
    n = len(items)
    pad_l, pad_r, pad_t, pad_b = 66, 14, 14, 46
    iw, ih = w - pad_l - pad_r, h - pad_t - pad_b
    vmax = max(v for _, v in items) or 1
    bw = iw / n * 0.62
    gap = iw / n
    parts = ["<svg viewBox='0 0 %d %d' class='chart'>" % (w, h)]
    parts.append("<line x1='%d' y1='%d' x2='%d' y2='%d' stroke='%s'/>" % (pad_l, pad_t + ih, w - pad_r, pad_t + ih, LINE))
    for i, (lab, v) in enumerate(items):
        bh = ih * (v / vmax)
        x = pad_l + gap * i + (gap - bw) / 2
        y = pad_t + ih - bh
        c = PALETTE[i % len(PALETTE)]
        parts.append("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' rx='3' fill='%s'/>" % (x, y, bw, bh, c))
        parts.append("<text x='%.1f' y='%.1f' class='val' text-anchor='middle'>%s</text>" % (x + bw / 2, y - 6, fm(v)))
        parts.append("<text x='%.1f' y='%d' class='ax' text-anchor='middle'>%s</text>"
                     % (x + bw / 2, pad_t + ih + 18, e(lab)))
    parts.append("</svg>")
    return "".join(parts)


def svg_donut(items, w=420, h=260):
    """items: [(label, value)]"""
    if not items:
        return "<p class='empty'>暂无数据</p>"
    total = sum(v for _, v in items) or 1
    cx, cy, r, thick = 132, h / 2, 88, 30
    parts = ["<svg viewBox='0 0 %d %d' class='chart'>" % (w, h)]
    start = -90.0
    for i, (lab, v) in enumerate(items):
        ang = 360.0 * v / total
        if ang <= 0:
            continue
        if ang >= 359.99:
            ang = 359.99
        end = start + ang
        large = 1 if ang > 180 else 0
        x1 = cx + r * math.cos(math.radians(start))
        y1 = cy + r * math.sin(math.radians(start))
        x2 = cx + r * math.cos(math.radians(end))
        y2 = cy + r * math.sin(math.radians(end))
        ri = r - thick
        x3 = cx + ri * math.cos(math.radians(end))
        y3 = cy + ri * math.sin(math.radians(end))
        x4 = cx + ri * math.cos(math.radians(start))
        y4 = cy + ri * math.sin(math.radians(start))
        d = ("M %.2f %.2f A %.2f %.2f 0 %d 1 %.2f %.2f L %.2f %.2f A %.2f %.2f 0 %d 0 %.2f %.2f Z"
             % (x1, y1, r, r, large, x2, y2, x3, y3, ri, ri, large, x4, y4))
        parts.append("<path d='%s' fill='%s'/>" % (d, PALETTE[i % len(PALETTE)]))
        start = end
    parts.append("<text x='%.0f' y='%.0f' class='dnum' text-anchor='middle'>%s</text>" % (cx, cy, fm(total)))
    parts.append("<text x='%.0f' y='%.0f' class='dlab' text-anchor='middle'>合计</text>" % (cx, cy + 20))
    ly = 30
    for i, (lab, v) in enumerate(items):
        parts.append("<rect x='%d' y='%d' width='10' height='10' rx='2' fill='%s'/>" % (250, ly - 9, PALETTE[i % len(PALETTE)]))
        parts.append("<text x='%d' y='%d' class='lg'>%s　%s　%.1f%%</text>" % (266, ly, e(lab), fm(v), v / total * 100))
        ly += 24
    parts.append("</svg>")
    return "".join(parts)


def svg_hbars(items, w=520, h=300):
    """items: [(label, value, status, note)] 横向排行。
    颜色：爆品红 / 滞销灰 / 断货风险金 / 平销蓝。note 显示在数值下面（如「贡献 23% · 库存仅1.1周」）。"""
    if not items:
        return "<p class='empty'>暂无数据</p>"
    n = len(items)
    pad_l, pad_r, pad_t = 126, 12, 10
    row_h = (h - pad_t - 6) / n
    iw = w - pad_l - pad_r - 70
    vmax = max(it[1] for it in items) or 1
    parts = ["<svg viewBox='0 0 %d %d' class='chart'>" % (w, h)]
    for i, it in enumerate(items):
        lab, v, st = it[0], it[1], it[2]
        note = it[3] if len(it) > 3 else ""
        y = pad_t + row_h * i
        bh = min(row_h * 0.5, 20)
        bw = iw * (v / vmax)
        c = GOLD if "断货" in note else (RED if st == "爆品" else (GREY if st == "滞销" else BLUE))
        parts.append("<text x='%d' y='%.1f' class='lab'>%s</text>" % (pad_l - 8, y + bh / 2 + 4, e(lab[:11])))
        parts.append("<rect x='%d' y='%.1f' width='%.1f' height='%.1f' rx='3' fill='%s' opacity='0.85'/>"
                     % (pad_l, y, max(bw, 2), bh, c))
        parts.append("<text x='%.1f' y='%.1f' class='val2'>%s</text>" % (pad_l + max(bw, 2) + 8, y + bh / 2 + 4, fm(v)))
        if note:
            parts.append("<text x='%d' y='%.1f' class='val2' style='fill:%s;font-weight:600'>%s</text>"
                         % (pad_l, y + bh + 12, GOLD if "断货" in note else SUB, e(note)))
    parts.append("</svg>")
    return "".join(parts)


def svg_funnel(steps, w=520, h=290):
    """steps: [(label, value, rate_text)]"""
    if len(steps) < 2:
        return "<p class='empty'>漏斗至少要两个环节的数据</p>"
    pad_t, pad_b, pad_l = 10, 10, 14
    lab_w = 150
    iw = w - pad_l * 2 - lab_w
    n = len(steps)
    row_h = (h - pad_t - pad_b) / n
    vmax = max(s[1] for s in steps) or 1
    parts = ["<svg viewBox='0 0 %d %d' class='chart'>" % (w, h)]
    prev_w = None
    lx = pad_l + iw + 12
    for i, (lab, v, rate) in enumerate(steps):
        y = pad_t + row_h * i
        cw = max(iw * (v / vmax) ** 0.45, iw * 0.12)
        x = pad_l + (iw - cw) / 2
        c = PALETTE[i % len(PALETTE)]
        if prev_w is None:
            d = "M %.1f %.1f L %.1f %.1f L %.1f %.1f L %.1f %.1f Z" % (
                x, y, x + cw, y, x + cw, y + row_h * 0.8, x, y + row_h * 0.8)
        else:
            px = pad_l + (iw - prev_w) / 2
            d = "M %.1f %.1f L %.1f %.1f L %.1f %.1f L %.1f %.1f Z" % (
                px, y, px + prev_w, y, x + cw, y + row_h * 0.8, x, y + row_h * 0.8)
        parts.append("<path d='%s' fill='%s' opacity='0.88'/>" % (d, c))
        parts.append("<text x='%d' y='%.1f' class='val2'>%s</text>" % (lx, y + row_h * 0.34, e(lab)))
        parts.append("<text x='%d' y='%.1f' class='val2' font-weight='600'>%s%s</text>"
                     % (lx, y + row_h * 0.66, fn(v), ("　" + e(rate)) if rate else ""))
        prev_w = cw
    parts.append("</svg>")
    return "".join(parts)


# ============================ 简报 markdown 简易渲染 ============================

def inline(s):
    s = e(s)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)


def md_to_html(text):
    out, in_list, in_table = [], False, False
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            if in_list:
                out.append("</ul>")
                in_list = False
            if in_table:
                out.append("</tbody></table>")
                in_table = False
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            if not in_table:
                out.append("<table><thead>")
                out.append("<tr>" + "".join("<th>%s</th>" % inline(c) for c in cells) + "</tr>")
                out.append("</thead><tbody>")
                in_table = True
            else:
                out.append("<tr>" + "".join("<td>%s</td>" % inline(c) for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</tbody></table>")
            in_table = False
        if line.startswith("#"):
            lvl = min(len(line) - len(line.lstrip("#")), 4)
            out.append("<h%d>%s</h%d>" % (lvl, inline(line.lstrip("# ").strip()), lvl))
            continue
        if line.startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append("<li>%s</li>" % inline(line[2:]))
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        out.append("<p>%s</p>" % inline(line))
    if in_list:
        out.append("</ul>")
    if in_table:
        out.append("</tbody></table>")
    return "\n".join(out)


# ============================ 通用 HTML 组件 ============================

def badge(text, kind="g"):
    """kind: h 红 / m 金 / g 灰 / b 蓝 / ok 绿"""
    return "<span class='badge %s'>%s</span>" % (kind, e(text))


def table(headers, rows, aligns=None, cls=""):
    """headers: [str]；rows: [[html_str,...]]（单元格已是 HTML）；aligns: 'l'/'r'/'c' 列表"""
    aligns = aligns or ["l"] + ["r"] * (len(headers) - 1)
    th = "".join("<th class='%s'>%s</th>" % (aligns[i], e(h)) for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join("<td class='%s'>%s</td>" % (aligns[i], c) for i, c in enumerate(r)) + "</tr>"
                   for r in rows)
    return "<table class='t %s'><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (cls, th, body)


def card(title, inner, span2=False, extra=""):
    return "<div class='card%s %s'><h2>%s</h2>%s</div>" % (" span2" if span2 else "", extra, title, inner)


def empty_state(what, how):
    return ("<div class='emptybox'><div class='eb-t'>%s</div><div class='eb-h'>怎么补：%s</div></div>"
            % (e(what), e(how)))


def kpi_card(k):
    u, v = k.get("unit") or "", k.get("value")
    if u == "%":
        val, unit = (("%.2f" % v) if k["name"] == "转化率" else ("%.1f" % v)), "%"
    elif u == "元":
        val, unit = fm(v), ""
    elif u == "":
        val, unit = ("%.2f" % v), ""
    else:
        val, unit = fn(v), u
    cmp_html, flag = "", ""
    for c in k.get("cmps", []):
        p = c.get("pct")
        if p is None:
            cmp_html += "<div class='d flat'>— <i>%s</i></div>" % e(c["label"])
            continue
        cls = "up" if p > 0 else ("down" if p < 0 else "flat")
        arrow = "↑" if p > 0 else ("↓" if p < 0 else "—")
        txt = ("%+.1fpp" % p) if c.get("kind") == "pp" else ("%+.1f%%" % p)
        cmp_html += "<div class='d %s'>%s %s <i>%s</i></div>" % (cls, arrow, txt, e(c["label"]))
        if c.get("kind") != "pp" and abs(p) >= 30:
            flag = "<span class='flag'>!</span>"
    lb = "<span class='lb'>越低越好</span>" if k.get("lower_better") else ""
    return ("<div class='kpi'>%s<div class='n'>%s%s</div><div class='v'>%s<small>%s</small></div>%s</div>"
            % (flag, e(k["name"]), lb, e(val), e(unit), cmp_html))


def kpi_grid(kpis):
    return "<div class='kpis'>%s</div>" % "".join(kpi_card(k) for k in kpis) if kpis else \
        "<p class='empty'>暂无指标</p>"


def alert_list(alerts, empty_text="本看板本次计算未触发预警。"):
    if not alerts:
        return "<ul class='alerts'><li class='ok'>%s</li></ul>" % e(empty_text)
    return "<ul class='alerts'>%s</ul>" % "".join(
        "<li class='%s'><span class='badge %s'>%s</span><strong>%s</strong>　%s</li>" % (
            "h" if a["级别"] == "高" else "m", "h" if a["级别"] == "高" else "m",
            e(a["级别"]), e(a["指标"]), e(a["说明"])) for a in alerts)


def prio_badge(p):
    return badge(p or "P3", {"P1": "h", "P2": "m", "P3": "g"}.get(p or "P3", "g"))


def status_badge(s):
    kind = {"已验证": "ok", "验证中": "b", "待验证": "g", "已证伪": "h", "暂缓": "m",
            "待决策": "m", "已决策": "b", "执行中": "b", "已放弃": "g", "卡住": "h",
            "已闭环": "ok", "已完成": "ok", "待启动": "g",
            "生效中": "b", "待确认": "m", "已执行": "ok", "已失效": "g"}.get(s, "g")
    return badge(s, kind)


def progress_bar(pct_done, marker=None, color=BLUE):
    mk = "<i class='mk' style='left:%.1f%%'></i>" % min(100, marker) if marker is not None else ""
    return ("<div class='pbar'><div class='pfill' style='width:%.1f%%;background:%s'></div>%s</div>"
            % (max(0, min(100, pct_done)), color, mk))


# ============================ 六个看板页面 ============================

def page_overview(d, ctx):
    ov = (d.get("boards") or {}).get("overview") or {}
    nar = d.get("narrative") or {}
    if not ov.get("has_data"):
        return empty_state("经营总览还没有数据（表1 每日销售明细是空的）",
                           "对 AI Agent 说「把这份 Excel 导进来」或直接播报「10月5号天猫卖了15万6千，301单，投放2万3」")
    out = []
    if nar.get("headline"):
        out.append("<div class='headline'>%s</div>" % e(nar["headline"]))
    # --- 月目标进度 hero ---
    t = ov.get("target") or {}
    if t.get("月目标"):
        col = {"领先": GREEN, "正常": BLUE, "落后": RED}.get(t.get("状态"), BLUE)
        hero = (
            "<div class='hero'><div class='hero-l'>"
            "<div class='hn'>本月（%s）目标完成率</div>"
            "<div class='hv' style='color:%s'>%.1f<small>%%</small></div>"
            "<div class='hs'>时间进度 %.1f%% · %s %s</div>%s"
            "</div><div class='hero-r'>"
            "<div><span>月目标</span><b>%s</b></div>"
            "<div><span>累计成交</span><b>%s</b></div>"
            "<div><span>目标缺口</span><b class='%s'>%s</b></div>"
            "<div><span>剩余 %d 天需日均</span><b>%s</b></div>"
            "<div><span>预计月底</span><b>%s</b><em>%s</em></div>"
            "</div></div>" % (
                e(t.get("月份")), col, t["完成率"], t["时间进度"], badge(t["状态"], {"领先": "ok", "正常": "b", "落后": "h"}[t["状态"]]),
                ("<span class='hs'> 进度差 %+.1f pp</span>" % t["进度差"]),
                progress_bar(t["完成率"], t["时间进度"], col),
                fm(t["月目标"]), fm(t["累计成交"]), "up" if t["缺口"] else "", fm(t["缺口"]),
                t.get("剩余天数") or 0, fm(t.get("剩余日均需完成")),
                fm(t.get("预计月底")), ("完成 %.1f%%" % t["预计完成率"]) if t.get("预计完成率") is not None else ""))
        src = ("月目标来源：%s" % t.get("来源")) if t.get("来源") else ""
        ver = t.get("版本") or {}
        if ver.get("上一版"):
            src += "；已调整过：%s → %s（%s 起）" % (fm(ver["上一版"]["目标值"]), fm(t["月目标"]), ver.get("生效日") or "")
        wkt = t.get("本周目标")
        if wkt:
            src += "；本周（%s）GMV 目标 %s，已完成 %s（%.1f%%，时间进度 %.0f%%）" % (
                wkt["适用期"], fm(wkt["目标"]), fm(wkt["累计"]), wkt["完成率"], wkt["时间进度"])
        out.append(hero)
        out.append("<p class='fine'>%s。预测口径：%s。进度条上的竖线 = 今天应该走到的位置。</p>" % (
            e(src), e(t.get("预测口径") or "—")))
    else:
        out.append("<div class='note warn'>还没有月销售目标，目标完成率与缺口无法计算。"
                   "在 <b>_企业档案.md</b> 的「月销售目标」（或「日销售目标」）填一个数，重跑即可出现。</div>")
    # --- 日维度切换：最新日 / 近7天 / 本月累计 ---
    day, wk, mo = ov.get("day") or {}, ov.get("week") or {}, ov.get("month") or {}
    tabs = ("<div class='tabs' data-group='ov'>"
            "<button class='tab on' data-t='ov-day'>今日（最新日 %s 周%s）</button>"
            "<button class='tab' data-t='ov-week'>近 7 天（%s ~ %s）</button>"
            "<button class='tab' data-t='ov-month'>本月累计（%s）</button></div>"
            % (e(day.get("date", "—")[5:]), e(day.get("weekday", "")), e((wk.get("start") or "")[5:]),
               e((wk.get("end") or "")[5:]), e(mo.get("label", ""))))
    out.append(tabs)
    out.append("<div class='tabpane on' id='ov-day'>%s</div>" % kpi_grid(day.get("kpis")))
    out.append("<div class='tabpane' id='ov-week'>%s</div>" % kpi_grid(wk.get("kpis")))
    out.append("<div class='tabpane' id='ov-month'>%s</div>" % kpi_grid(mo.get("kpis")))
    # --- 图表 ---
    daily = d.get("daily") or []
    last = daily[-60:]
    labels = [x["date"] for x in last]
    series = [
        {"name": "成交额", "color": BLUE, "values": [x["amount"] for x in last], "area": True},
        {"name": "7日均线", "color": GOLD, "values": [x.get("ma7") for x in last], "dash": True, "width": 1.8},
        {"name": "消耗(投放花费)", "color": RED, "values": [x["spend"] if x.get("spend") else None for x in last], "width": 1.6},
    ]
    chart1 = svg_multiline(labels, series, hline=d.get("daily_target"), hline_label="日目标")
    cum = ov.get("cum") or []
    cum_chart = ""
    if cum:
        cum_series = [{"name": "累计成交", "color": BLUE, "values": [x["actual"] for x in cum], "area": True}]
        if any(x["pace"] for x in cum):
            cum_series.append({"name": "目标进度线（匀速）", "color": GREY,
                               "values": [x["pace"] for x in cum], "dash": True, "width": 1.6})
        cum_chart = svg_multiline(["%s-%02d" % (t.get("月份", "0000-00"), x["day"]) for x in cum], cum_series)
    out.append("<div class='grid'>%s%s</div>" % (
        card("成交与消耗（近 60 天，每日）", chart1, span2=not cum_chart),
        card("本月累计成交 vs 目标进度线", cum_chart) if cum_chart else ""))
    # --- 今日分渠道 ---
    chd = day.get("by_channel") or []
    if chd:
        rows = []
        for c in chd:
            cp = c.get("较昨日")
            rows.append([e(c["name"]), fm(c["成交额"]), fn(c["订单数"]), fm(c["消耗"]),
                         f2(c.get("ROI")),
                         ("<span class='%s'>%s</span>" % ("up" if (cp or 0) > 0 else "down", fp(cp))) if cp is not None else "—",
                         f1(c.get("退款率"), "%")])
        out.append(card("今日分渠道：成交 · 消耗 · ROI（%s）" % e(day.get("date", "")),
                        table(["渠道", "成交额", "订单", "消耗", "ROI", "成交较昨日", "退款率"], rows), span2=True))
    out.append(card("本看板预警", alert_list(ctx["alerts"].get("overview")), span2=True))
    return "".join(out)


def page_product(d, ctx):
    pr = (d.get("boards") or {}).get("product") or {}
    skus = d.get("skus") or []
    if not pr.get("has_data"):
        return empty_state("商品经营还没有数据（表2 商品动销周表是空的）",
                           "对 AI Agent 说「把商品销售导出表导进来」；想看转化与退款，请在表2 补 访客数 / 订单数 / 加购数 / 退款额 四列")
    out = []
    n_boom = sum(1 for s in skus if s["状态"] == "爆品")
    n_risk = sum(1 for s in skus if s["库存状态"] == "断货风险")
    n_dead = sum(1 for s in skus if s["状态"] == "滞销")
    stats = [("在售 SKU", len(skus), ""), ("TOP3 贡献占比", f1(pr.get("top3_share"), "%"), ""),
             ("爆品", n_boom, "up"), ("断货风险", n_risk, "warn"), ("滞销", n_dead, "grey")]
    out.append("<div class='stats'>%s</div>" % "".join(
        "<div class='stat'><span>%s</span><b class='%s'>%s</b></div>" % (e(a), c, e(b)) for a, b, c in stats))
    wk = pr.get("weeks") or []
    out.append("<p class='fine'>口径：近 %d 周（%s ~ %s）。销售贡献 = 该 SKU 近4周销售额 ÷ 全部 SKU 合计；"
               "可售周数 = 最新库存 ÷ 近4周周均销量。</p>" % (len(wk), e(wk[0] if wk else "—"), e(wk[-1] if wk else "—")))
    items = []
    for s in skus[:8]:
        note = "贡献 %.1f%%" % s["贡献占比"]
        if s["库存状态"] == "断货风险":
            note += " · 断货风险·仅%s周" % (s.get("可售周数") if s.get("可售周数") is not None else "?")
        elif s["状态"] == "滞销":
            note += " · 滞销·可售%s周" % s.get("可售周数")
        elif s["状态"] == "爆品":
            note += " · 爆品"
        items.append((s["name"], s["近4周销售额"], s["状态"], note))
    out.append("<div class='grid'>%s%s</div>" % (
        card("SKU 成交排行（近 4 周销售额）", svg_hbars(items)),
        card("销售贡献：谁在撑业绩", svg_donut([(s["name"][:8], s["近4周销售额"]) for s in skus[:6]]
                                          + ([("其他", sum(s["近4周销售额"] for s in skus[6:]))] if len(skus) > 6 else []))))
    )
    rows = []
    for s in skus[:12]:
        tags = " ".join(badge(t, {"爆品": "h", "断货风险": "m", "滞销": "g", "退款偏高": "h", "近4周下滑": "m"}.get(t, "g"))
                        for t in s["标签"]) or "—"
        ch = s.get("4周环比")
        rows.append([e(s["name"]), fm(s["近4周销售额"]), "%.1f%%" % s["贡献占比"], "%.1f%%" % s["累计贡献"],
                     ("<span class='%s'>%s</span>" % ("up" if ch > 0 else "down", fp(ch))) if ch is not None else "—",
                     f2(s.get("转化率"), "%"), f1(s.get("退款率"), "%"), f2(s.get("加购率"), "%"),
                     fn(s.get("库存")), f1(s.get("可售周数")), tags])
    hint = ""
    if not pr.get("has_funnel_cols") or not pr.get("has_refund_cols"):
        hint = ("<p class='fine'>转化率 / 加购率 / 退款率显示「—」是因为表2 还没有 访客数 / 订单数 / 加购数 / 退款额 列的数据；"
                "补上之后重跑，这几列自动出现。</p>")
    out.append(card("SKU 明细：贡献 · 转化 · 退款 · 库存", table(
        ["SKU", "近4周成交", "贡献", "累计贡献", "较前4周", "转化率", "退款率", "加购率", "库存", "可售周数", "标签"],
        rows, aligns=["l"] + ["r"] * 9 + ["l"]) + hint, span2=True))
    focus = pr.get("focus") or []
    if focus:
        lis = "".join("<li><strong>%s</strong>　%s</li>" % (
            e(s["name"]), "、".join(e(t) for t in s["标签"])) for s in focus)
        out.append(card("重点商品（有标签的才上榜）", "<ul class='plain'>%s</ul>" % lis, span2=True))
    out.append(card("本看板预警", alert_list(ctx["alerts"].get("product")), span2=True))
    return "".join(out)


def page_content(d, ctx):
    cb = (d.get("boards") or {}).get("content_channel") or {}
    channels = d.get("channels") or []
    per = d.get("period") or {}
    out = []
    if channels:
        rows = []
        for c in channels:
            rr = c.get("退款率")
            red = " style='color:%s;font-weight:700'" % RED if rr is not None and rr > ctx["thr_refund"] else ""
            rows.append([e(c["name"]), fm(c["销售额"]), "%.1f%%" % c["占比"], fp(c.get("环比")),
                         fn(c.get("访客数")), f2(c.get("转化率"), "%"), fm(c.get("客单价")),
                         fm(c.get("投放花费")), f1(c.get("费比"), "%"), f2(c.get("ROI")),
                         "<span%s>%s</span>" % (red, f1(rr, "%"))])
        out.append("<p class='fine'>渠道口径：近 %s 天（%s ~ %s），环比对比区间 %s。</p>" % (
            e(per.get("days")), e(per.get("start")), e(per.get("end")), e(per.get("对比区间") or "暂无")))
        out.append("<div class='grid'>%s%s</div>" % (
            card("渠道成交对比", svg_bars([(c["name"], c["销售额"]) for c in channels][:8])),
            card("渠道结构占比", svg_donut([(c["name"], c["销售额"]) for c in channels][:8]))))
        out.append(card("渠道效率体检：成交 · 消耗 · ROI · 转化", table(
            ["渠道", "成交额", "占比", "环比", "访客", "转化率", "客单价", "投放花费", "费比", "ROI", "退款率"], rows),
            span2=True))
    else:
        out.append(empty_state("渠道数据还没有（表1 每日销售明细是空的）", "先导入或播报每日销售"))
    # --- 内容：漏斗 + 高价值笔记 + 人群场景 ---
    if cb.get("has_data"):
        out.append("<p class='fine'>笔记口径：%s。</p>" % e(cb.get("window") or "全部"))
        fun = cb.get("funnel") or []
        steps = []
        for i, f in enumerate(fun):
            rate = ""
            if i > 0 and fun[i - 1]["值"]:
                rate = "%.1f%%" % (f["值"] / fun[i - 1]["值"] * 100)
            steps.append((f["步骤"], f["值"], rate))
        extra = []
        if cb.get("gmv_per_1k") is not None:
            extra.append("千次曝光成交额 <b>%.1f</b> 元" % cb["gmv_per_1k"])
        c = d.get("content") or {}
        if c.get("笔记ROI") is not None:
            extra.append("笔记投放 ROI <b>%.2f</b>" % c["笔记ROI"])
        if c.get("互动率") is not None:
            extra.append("互动率 <b>%.2f%%</b>" % c["互动率"])
        out.append("<div class='grid'>%s%s</div>" % (
            card("内容转化漏斗：曝光 → 互动 → 商访 → 加购 → 成交", svg_funnel(steps) +
                 ("<p class='fine'>%s　（右侧小字 = 较上一环节转化率）</p>" % "　·　".join(extra) if extra else "")),
            card("内容概览", "<div class='stats vert'>%s</div>" % "".join(
                "<div class='stat'><span>%s</span><b>%s</b></div>" % (e(a), e(b)) for a, b in [
                    ("笔记数", fn(c.get("笔记数"))), ("总曝光", fn(c.get("曝光"))), ("总互动", fn(c.get("互动"))),
                    ("引导成交额", fm(c.get("成交"))), ("千次曝光成交额", f1(c.get("千次曝光成交额"), " 元"))]))))
        top = cb.get("top_notes") or []
        rows = [[e(n["标题"]), e(n.get("主推SKU") or "—"), e(n.get("人群") or "—"), e(n.get("场景词") or "—"),
                 fn(n["曝光"]), fn(n.get("商访")), fn(n.get("加购")), fm(n["成交"]),
                 f1(n.get("千次曝光成交额")), f2(n.get("ROI"))] for n in top]
        out.append(card("高价值笔记 TOP（按引导成交额）", table(
            ["笔记", "主推SKU", "人群", "场景", "曝光", "商访", "加购", "引导成交", "千次曝光成交", "ROI"], rows,
            aligns=["l", "l", "l", "l"] + ["r"] * 6), span2=True))
        ps = cb.get("persona_scene") or []
        if ps:
            rows = [[e(x["人群"]), e(x["场景词"]), fn(x["篇数"]), fn(x["曝光"]), fn(x.get("商访")), fn(x.get("加购")),
                     fm(x["成交"]), f1(x.get("千次曝光成交额"))] for x in ps]
            out.append(card("人群 × 场景：哪类内容在成交", table(
                ["人群切片", "场景词", "篇数", "曝光", "商访", "加购", "成交", "千次曝光成交"], rows,
                aligns=["l", "l"] + ["r"] * 6), span2=True))
        elif not any(n.get("人群") for n in top):
            out.append("<p class='fine'>表4 还没有「人群切片」「场景词」列的数据，补上后这里自动出现人群 × 场景排行。</p>")
    else:
        out.append(empty_state("内容笔记数据还没有（表4 内容投放笔记是空的）",
                               "把笔记同步表导出的 Excel 导进来：「把这份笔记数据导进表4」（列名对不上用 --map）"))
    mem = cb.get("member")
    if mem:
        out.append(card("人群与私域（最新一周 %s）" % e(mem.get("日期", "")),
                        "<div class='stats'>%s</div>" % "".join(
                            "<div class='stat'><span>%s</span><b>%s</b></div>" % (e(a), e(b)) for a, b in [
                                ("新增会员", fn(mem.get("新增会员"))), ("活跃会员", fn(mem.get("活跃会员"))),
                                ("复购率", f1(mem.get("复购率"), "%")), ("私域净增", fn(mem.get("私域净增")))]),
                        span2=True))
    out.append(card("本看板预警", alert_list(ctx["alerts"].get("content")), span2=True))
    return "".join(out)


def page_opp(d, ctx):
    op = (d.get("boards") or {}).get("opportunity") or {}
    if not op.get("has_data"):
        return empty_state("外部机会还没有数据（表5 外部机会验证表是空的）",
                           "把前期产出的「机会地图」和「14天验证卡」交给 AI Agent 客户端：「把这三个机会记进外部机会表」——每个机会一行，写清人群 / 场景 / 新需求 / 验证指标 / 截止日")
    out = []
    counts = op.get("counts") or {}
    order = ["待验证", "验证中", "已验证", "已证伪", "暂缓"]
    cls = {"待验证": "grey", "验证中": "blue", "已验证": "down", "已证伪": "up", "暂缓": "warn"}
    out.append("<div class='stats'>%s</div>" % "".join(
        "<div class='stat'><span>%s</span><b class='%s'>%d</b></div>" % (s, cls[s], counts.get(s, 0)) for s in order))
    rows = []
    for r in op["rows"]:
        left = r.get("剩余天数")
        lh = r.get("剩余小时")
        if r["状态"] in ("待验证", "验证中") and r.get("是48小时") and lh is not None and not r.get("判定"):
            # 48 小时验证：按小时倒计时
            due = ("<span class='up'>已超 %.0f 小时</span>" % -lh) if lh < 0 else (
                "<span class='warnc'>剩 %.0f 小时</span>" % lh if lh <= 12 else "剩 %.0f 小时" % lh)
        elif r["状态"] in ("待验证", "验证中") and left is not None:
            due = ("<span class='up'>已逾期 %d 天</span>" % -left) if left < 0 else (
                "<span class='warnc'>剩 %d 天</span>" % left if left <= 3 else "剩 %d 天" % left)
        else:
            due = "—"
        concl = r["结论"] or ""
        if r.get("判定") or r.get("实测值"):
            concl = ("判定：%s　实测：%s　%s" % (r.get("判定") or "—", r.get("实测值") or "—", concl)).strip()
        r = dict(r, 结论=concl, 名称=r["名称"] + ("　[48h]" if r.get("是48小时") else ""))
        fit = r.get("匹配度") or "—"
        rows.append([e(r["编号"] or "—"), "<strong>%s</strong>" % e(r["名称"]), e(r["类型"] or "—"),
                     e(r["人群"] or "—"), e(r["场景"] or "—"), e(r["新需求"] or "—"),
                     badge(fit, {"高": "ok", "中": "m", "低": "g"}.get(fit, "g")), status_badge(r["状态"]),
                     e(r["验证指标"] or "—"), e(r["负责人"] or "—"), e(r["截止日"] or "—"), due,
                     e(r["结论"] or "—")])
    out.append(card("候选机会：人群 · 场景 · 新需求 · 验证状态", table(
        ["编号", "机会", "类型", "候选人群", "场景", "新需求", "匹配度", "状态", "验证指标", "负责人", "截止日", "倒计时", "结论"],
        rows, aligns=["l"] * 13, cls="small"), span2=True))
    out.append("<p class='fine'>更新逻辑：周度。验证状态流转：待验证 → 验证中 → 已验证 / 已证伪 / 暂缓；"
               "到了截止日还没出结论的会标红并进入预警。「已验证」的机会才有资格进入 CEO 决策的取舍。</p>")
    out.append(card("本看板预警", alert_list(ctx["alerts"].get("opp")), span2=True))
    return "".join(out)


def page_exec(d, ctx):
    ex = (d.get("boards") or {}).get("execution") or {}
    if not ex.get("has_data"):
        return empty_state("组织执行还没有数据（决策与行动日志里没有任务）",
                           "对 AI Agent 说「把这三个动作拆成任务，挂上负责人和到期日」——类型填「行动」，项目填核心项目名")
    out = []
    pct_done = round(ex["closed"] / ex["total"] * 100) if ex["total"] else 0
    stats = [("任务总数", ex["total"], ""), ("已闭环", "%d（%d%%）" % (ex["closed"], pct_done), "down"),
             ("未闭环", ex["total"] - ex["closed"], "blue"), ("逾期", ex["overdue"], "up"),
             ("异常 / 卡住", len([a for a in ex["open"] if a["状态"] == "卡住" or a["异常说明"]]), "warn")]
    out.append("<div class='stats'>%s</div>" % "".join(
        "<div class='stat'><span>%s</span><b class='%s'>%s</b></div>" % (e(a), c, e(b)) for a, b, c in stats))
    rows = []
    for p in ex["projects"]:
        col = RED if p["逾期"] else (GOLD if p["异常"] else GREEN)
        rows.append([e(p["项目"]), progress_bar(p["进度"], None, col) + "<small>%d%%</small>" % p["进度"],
                     "%d / %d" % (p["已闭环"], p["任务数"]),
                     ("<span class='up'>%d</span>" % p["逾期"]) if p["逾期"] else "0",
                     ("<span class='warnc'>%d</span>" % p["异常"]) if p["异常"] else "0",
                     e(p["负责人"]), e(p.get("下个到期") or "—")])
    out.append(card("核心项目进度（按「项目」分组）", table(
        ["项目", "进度", "任务（闭/总）", "逾期", "异常", "负责人", "下个到期"], rows,
        aligns=["l", "l", "r", "r", "r", "l", "r"]), span2=True))
    own = ex.get("owners") or []
    open_rows = []
    for a in ex["open"][:15]:
        tag = badge("逾期%d天" % a["逾期天数"], "h") if a["逾期天数"] else (
            badge("卡住", "h") if a["状态"] == "卡住" else "")
        open_rows.append([tag + e(a["内容"][:40]), e(a["项目"]), e(a["负责人"] or "—"), status_badge(a["状态"]),
                          e(a["到期日"] or "—"), e(a["异常说明"] or "—")])
    left_html = card("负责人负载（谁手里的事最多 / 最危险）", table(
        ["负责人", "未闭环", "逾期", "已闭环"],
        [[e(o["负责人"]), str(o["未闭环"]), ("<span class='up'>%d</span>" % o["逾期"]) if o["逾期"] else "0",
          str(o["已闭环"])] for o in own], aligns=["l", "r", "r", "r"])) if own else ""
    out.append("<div class='grid'>%s%s</div>" % (left_html, card(
        "异常清单（逾期 / 卡住 / 有异常说明）",
        alert_list([a for a in (d.get("alerts") or []) if a.get("看板") == "组织执行"], "没有异常事项。"))))
    out.append(card("未闭环任务（谁在管 · 管到哪了）", table(
        ["任务", "项目", "负责人", "状态", "到期日", "异常说明"], open_rows,
        aligns=["l", "l", "l", "l", "r", "l"]) if open_rows else "<p class='empty'>所有任务都已闭环 ✓</p>", span2=True))
    return "".join(out)


def page_decision(d, ctx, brief_html):
    dc = (d.get("boards") or {}).get("decision") or {}
    nar = d.get("narrative") or {}
    out = []
    # --- 目标版本 + 周会结论：AI 与老板读的是同一份“目标是多少、周会定了什么” ---
    tg = ((d.get("boards") or {}).get("overview") or {}).get("target") or {}
    mt = dc.get("meetings") or {}
    if tg.get("月目标"):
        ver = tg.get("版本") or {}
        lines = ["<li><strong>%s 月 GMV 目标 %s</strong>　完成 %s%%（时间进度 %s%%）</li>" % (
            e(tg.get("月份", "")), e(fm(tg["月目标"])), e(tg.get("完成率", "—")), e(tg.get("时间进度", "—")))]
        lines.append("<li>来源：%s</li>" % e(tg.get("来源") or "—"))
        if ver.get("上一版"):
            lines.append("<li class='warnc'>目标被调整过：%s → %s（%s 生效，来源 %s）</li>" % (
                e(fm(ver["上一版"]["目标值"])), e(fm(tg["月目标"])), e(ver.get("生效日") or ""), e(ver.get("来源") or "—")))
        if tg.get("本周目标"):
            w = tg["本周目标"]
            lines.append("<li>本周 %s：目标 %s，已完成 %s（%.1f%%）</li>" % (e(w["适用期"]), e(fm(w["目标"])), e(fm(w["累计"])), w["完成率"]))
        left_card = card("目标（含版本）", "<ul class='plain'>%s</ul>" % "".join(lines))
    else:
        left_card = card("目标（含版本）", "<p class='empty'>还没有 GMV 目标——在表0 经营目标登记（写明来源与更新人）</p>")
    if mt.get("has_data"):
        mrows = [[e(m["会议日期"]), e(m["类型"]), "<strong>%s</strong>" % e(m["结论"]), e(m["负责人"] or "—"), status_badge(m["状态"])]
                 for m in (mt.get("latest") or [])[:8]]
        right_card = card("最近一次周会结论（%s，距今 %s 天）" % (e(mt.get("latest_date") or "—"), e(mt.get("days_since"))),
                          table(["日期", "类型", "结论", "负责人", "状态"], mrows, aligns=["l", "l", "l", "l", "c"], cls="small"))
    else:
        right_card = card("最近一次周会结论", "<p class='empty'>表7 周会结论还没有记录——周会后对 AI Agent 说「把今天周会的结论记下来」</p>")
    out.append("<div class='grid'>%s%s</div>" % (left_card, right_card))
    # --- 取舍矩阵：继续 / 增加 / 改善 / 停止 ---
    if dc.get("has_data"):
        cols = ""
        colcls = {"继续": "keep", "增加": "add", "改善": "fix", "停止": "stop"}
        for k in ["继续", "增加", "改善", "停止"]:
            items = (dc.get("matrix") or {}).get(k) or []
            lis = "".join("<li>%s <strong>%s</strong>%s<small>%s</small></li>" % (
                prio_badge(c["优先级"]), e(c["事项"]), status_badge(c["状态"]),
                ("　负责人 %s · 复查 %s" % (e(c["负责人"] or "待定"), e(c["复查日"] or "待定")))) for c in items)
            cols += "<div class='mx %s'><h3>%s <em>%d</em></h3><ul>%s</ul></div>" % (
                colcls[k], k, len(items), lis or "<li class='none'>暂无</li>")
        out.append(card("经营取舍：继续什么 · 增加什么 · 改善什么 · 停止什么", "<div class='matrix'>%s</div>" % cols, span2=True))
        # 高价值动作 + 待决策
        hv = dc.get("high_value") or []
        rows = [[prio_badge(c["优先级"]), e(c["取舍"]), "<strong>%s</strong>" % e(c["事项"]), e(c["依据"] or "—"),
                 e(c["负责人"] or "—"), e(c["验证指标"] or "—"), status_badge(c["状态"])] for c in hv]
        left = card("高价值动作", table(["优先级", "取舍", "动作", "依据", "负责人", "验证指标", "状态"], rows,
                                    aligns=["c", "l", "l", "l", "l", "l", "l"], cls="small")
                    if rows else "<p class='empty'>还没有已决策的 P1/P2 动作</p>")
        pend = dc.get("pending") or []
        rows = [[prio_badge(c["优先级"]), "<strong>%s</strong>" % e(c["事项"]), e(c["取舍"] or "—"),
                 e(c["负责人"] or "老板"), ("%d 天" % c["待决策天数"]) if c.get("待决策天数") is not None else "—"]
                for c in pend]
        right = card("待决策事项", table(["优先级", "事项", "取舍", "谁拍板", "已等待"], rows,
                                      aligns=["c", "l", "l", "l", "r"])
                     if rows else "<p class='empty'>没有待决策事项 ✓</p>")
        out.append("<div class='grid'>%s%s</div>" % (left, right))
    else:
        out.append(empty_state("经营决策卡还没有数据（表6 经营决策卡是空的）",
                               "完成「经营取舍」后对 AI Agent 说「把这三个取舍记进决策卡」——继续 / 增加 / 改善 / 停止，各带依据、优先级、负责人、验证指标"))
    # --- 经营风险 + 下周优先级 ---
    risks = [a for a in (d.get("alerts") or [])]
    risk_html = "<ul class='alerts'>%s</ul>" % "".join(
        "<li class='%s'><span class='badge %s'>%s</span><span class='badge g'>%s</span><strong>%s</strong>　%s</li>" % (
            "h" if a["级别"] == "高" else "m", "h" if a["级别"] == "高" else "m", e(a["级别"]),
            e(a.get("看板", "")), e(a["指标"]), e(a["说明"])) for a in risks[:10]) if risks else \
        "<ul class='alerts'><li class='ok'>本次计算未触发任何预警。</li></ul>"
    pri = dc.get("priorities") or []
    nxt = nar.get("next_actions") or []
    if pri:
        pri_html = "<ol class='prio'>%s</ol>" % "".join(
            "<li>%s <strong>%s</strong><small>负责人 %s · 验证指标 %s · 复查 %s</small></li>" % (
                prio_badge(c["优先级"]), e(c["事项"]), e(c["负责人"] or "待定"), e(c["验证指标"] or "待补"),
                e(c["复查日"] or "待定")) for c in pri)
    elif nxt:
        pri_html = "<ol class='prio'>%s</ol>" % "".join(
            "<li><strong>%s</strong><small>责任 %s · 检查标准 %s</small></li>" % (
                e(n["事项"]), e(n["责任"]), e(n["检查标准"])) for n in nxt)
    else:
        pri_html = "<p class='empty'>还没有可排优先级的事项（需要决策卡或任务）。</p>"
    out.append("<div class='grid'>%s%s</div>" % (card("经营风险（全部看板的预警汇总）", risk_html),
                                                   card("下周优先级（最多三件）", pri_html)))
    # --- 三块文字：总评 / 亮点预警 / 下一步 ---
    if brief_html:
        out.append(card("AI 经营简报", "<div class='brief'>%s</div>" % brief_html, span2=True))
    else:
        parts = []
        if nar.get("headline"):
            parts.append("<p><strong>一句话总评</strong>　%s</p>" % e(nar["headline"]))
        if nar.get("highlights"):
            parts.append("<h4>三个亮点</h4><ul>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in nar["highlights"]))
        if nar.get("warnings"):
            parts.append("<h4>三个预警</h4><ul>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in nar["warnings"]))
        if nxt:
            parts.append("<h4>下一步最该做的三件事</h4>" + table(
                ["事项", "责任", "检查标准"], [[e(n["事项"]), e(n["责任"]), e(n["检查标准"])] for n in nxt],
                aligns=["l", "l", "l"]))
        out.append(card("一句话总评 · 亮点 · 预警 · 下一步（自动生成，AI 简报可替换）",
                        "<div class='brief'>%s</div>" % "".join(parts), span2=True))
    return "".join(out)


# ============================ 页面骨架与样式 ============================

CSS = """
:root{--bg:__BG__;--card:__CARD__;--ink:__INK__;--sub:__SUB__;--line:__LINE__;--red:__RED__;--green:__GREEN__;--blue:__BLUE__;--gold:__GOLD__;--grey:__GREY__}
*{box-sizing:border-box}
html,body{margin:0}
body{background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei","Hiragino Sans GB",sans-serif;font-size:14px;line-height:1.6;-webkit-font-smoothing:antialiased}
.app{display:flex;min-height:100vh}
.side{width:216px;flex:0 0 216px;background:var(--ink);color:#EDE8DC;padding:20px 12px 16px;position:sticky;top:0;height:100vh;display:flex;flex-direction:column}
.brand{display:flex;gap:10px;align-items:center;padding:0 8px 16px;border-bottom:1px solid rgba(255,255,255,.12);margin-bottom:12px}
.brand .logo{width:32px;height:32px;border-radius:8px;background:var(--gold);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700}
.brand b{display:block;font-size:14px;letter-spacing:.5px}
.brand small{display:block;font-size:11px;color:#B9B2A2;margin-top:2px}
.side nav{flex:1;overflow:auto}
.nav-item{display:flex;align-items:center;gap:10px;padding:10px 10px;border-radius:8px;color:#D9D3C4;text-decoration:none;cursor:pointer;margin-bottom:4px;font-size:14px;position:relative}
.nav-item:hover{background:rgba(255,255,255,.07)}
.nav-item.on{background:#F6F4EF;color:var(--ink);font-weight:700}
.nav-item .ico{width:22px;height:22px;border-radius:6px;background:rgba(255,255,255,.14);display:flex;align-items:center;justify-content:center;font-size:12px;flex:0 0 22px}
.nav-item.on .ico{background:var(--ink);color:#fff}
.nav-item .nm{flex:1}
.nav-item .cad{font-size:10px;opacity:.7;font-weight:400}
.nav-item .cnt{position:absolute;right:8px;top:-2px;background:var(--red);color:#fff;font-size:10px;padding:0 5px;border-radius:8px;line-height:15px}
.nav-item .cnt.m{background:var(--gold)}
.side-foot{font-size:11px;color:#B9B2A2;border-top:1px solid rgba(255,255,255,.12);padding:12px 8px 0;line-height:1.7}
.mode{display:inline-block;margin-top:4px;padding:1px 8px;border-radius:9px;background:rgba(255,255,255,.14);color:#fff}
main{flex:1;min-width:0;padding:22px 28px 30px}
.topnotes{margin-bottom:10px}
.page{display:none}
.page.on{display:block}
.ph{display:flex;align-items:flex-end;justify-content:space-between;flex-wrap:wrap;gap:8px;border-bottom:2px solid var(--ink);padding-bottom:10px;margin-bottom:16px}
.ph h1{margin:0;font-size:24px;letter-spacing:.5px}
.ph h1 small{display:block;font-size:12px;color:var(--sub);font-weight:400;letter-spacing:0;margin-top:3px}
.ph .meta{font-size:12px;color:var(--sub);text-align:right}
.ph .cad{display:inline-block;background:var(--ink);color:#fff;font-size:11px;padding:1px 9px;border-radius:10px;margin-left:8px;vertical-align:middle;font-weight:400}
.headline{background:#FFFDF6;border:1px solid #E8D9A8;border-left:4px solid var(--gold);padding:10px 14px;border-radius:6px;margin-bottom:14px;font-size:14px}
.hero{display:flex;gap:18px;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin-bottom:6px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.hero-l{flex:1 1 280px}
.hn{font-size:12px;color:var(--sub)}
.hv{font-size:44px;font-weight:800;letter-spacing:-1px;line-height:1.1;margin:2px 0}
.hv small{font-size:18px;font-weight:600}
.hs{font-size:12px;color:var(--sub)}
.hero-r{flex:2 1 420px;display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:10px;align-content:center}
.hero-r div{background:#FAF8F4;border-radius:8px;padding:8px 12px}
.hero-r span{display:block;font-size:11px;color:var(--sub)}
.hero-r b{font-size:19px;letter-spacing:-.3px}
.hero-r em{display:block;font-size:11px;color:var(--sub);font-style:normal}
.pbar{position:relative;height:9px;background:#ECE7DB;border-radius:6px;margin:8px 0 2px;overflow:visible;min-width:90px;display:inline-block;width:100%;vertical-align:middle}
.pfill{height:100%;border-radius:6px}
.pbar .mk{position:absolute;top:-4px;width:2px;height:17px;background:var(--ink);border-radius:1px}
td .pbar{width:70%;margin-right:6px}
.fine{font-size:12px;color:var(--sub);margin:4px 2px 12px}
.tabs{display:flex;gap:6px;margin:12px 0 10px;flex-wrap:wrap}
.tab{border:1px solid var(--line);background:#fff;color:var(--ink);padding:6px 14px;border-radius:16px;cursor:pointer;font-size:13px;font-family:inherit}
.tab.on{background:var(--ink);color:#fff;border-color:var(--ink)}
.tabpane{display:none}
.tabpane.on{display:block}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(176px,1fr));gap:12px;margin-bottom:14px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;position:relative;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.kpi .n{font-size:12px;color:var(--sub)}
.kpi .lb{font-size:10px;color:var(--sub);border:1px solid var(--line);border-radius:6px;padding:0 4px;margin-left:5px}
.kpi .v{font-size:23px;font-weight:700;margin:3px 0 3px;letter-spacing:-.5px}
.kpi .v small{font-size:12px;font-weight:400;color:var(--sub);margin-left:2px}
.kpi .d{font-size:12px;line-height:1.5}
.kpi .d i{font-style:normal;color:var(--sub);margin-left:3px}
.up{color:var(--red)}.down{color:var(--green)}.flat{color:var(--sub)}.warnc{color:var(--gold);font-weight:600}.blue{color:var(--blue)}.grey{color:var(--grey)}.warn{color:var(--gold)}
.kpi .flag{position:absolute;top:9px;right:10px;background:var(--red);color:#fff;font-size:10px;padding:1px 5px;border-radius:8px}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px}
.stats.vert{flex-direction:column;gap:6px;margin:0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:9px 16px;min-width:116px}
.stats.vert .stat{display:flex;justify-content:space-between;align-items:center;min-width:0;padding:6px 12px;border-radius:8px}
.stat span{display:block;font-size:12px;color:var(--sub)}
.stats.vert .stat span{display:inline}
.stat b{font-size:22px;letter-spacing:-.5px}
.stats.vert .stat b{font-size:16px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.span2{grid-column:1/-1}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px;box-shadow:0 1px 2px rgba(0,0,0,.04);break-inside:avoid;overflow:auto}
.card h2{margin:0 0 10px;font-size:14px;font-weight:700;display:flex;align-items:center;gap:6px}
.card h2:before{content:"";width:3px;height:13px;background:var(--blue);border-radius:2px}
.chart{width:100%;height:auto;display:block}
.empty{color:var(--sub);font-size:13px;padding:24px 0;text-align:center}
.emptybox{border:1.5px dashed var(--line);border-radius:12px;padding:34px 24px;background:#FBF9F4;text-align:center}
.eb-t{font-size:16px;font-weight:700;margin-bottom:6px}
.eb-h{font-size:13px;color:var(--sub)}
svg text.ax{font-size:10px;fill:__SUB__}
svg text.val{font-size:10px;fill:__INK__;font-weight:600}
svg text.val2{font-size:10px;fill:__INK__}
svg text.lab{font-size:11px;fill:__INK__;text-anchor:end}
svg text.lg{font-size:11px;fill:__INK__}
svg text.dnum{font-size:19px;font-weight:700;fill:__INK__}
svg text.dlab{font-size:11px;fill:__SUB__}
.note{padding:8px 12px;border-radius:6px;margin-bottom:8px;font-size:13px}
.note.warn{background:#FDF8EC;border:1px solid #E8D9A8;color:#6B5200}
.alerts{list-style:none;margin:0;padding:0}
.alerts li{padding:7px 10px;border-left:3px solid var(--line);margin-bottom:7px;background:#FAF8F4;border-radius:0 6px 6px 0}
.alerts li.h{border-left-color:var(--red);background:#FDF1EF}
.alerts li.m{border-left-color:var(--gold);background:#FDF8EC}
.alerts li.ok{border-left-color:var(--green);background:#F1F8F3;color:#1D5A33}
.badge{display:inline-block;font-size:10px;padding:1px 7px;border-radius:8px;color:#fff;margin-right:6px;white-space:nowrap}
.badge.h{background:var(--red)}.badge.m{background:var(--gold)}.badge.g{background:var(--grey)}.badge.b{background:var(--blue)}.badge.ok{background:var(--green)}
table.t{border-collapse:collapse;width:100%;font-size:13px}
table.t th,table.t td{border:1px solid var(--line);padding:6px 9px;vertical-align:top}
table.t th{background:#F2EEE6;font-weight:600;white-space:nowrap}
table.t .l{text-align:left}.t .r{text-align:right}.t .c{text-align:center}
table.t.small{font-size:12px}
table.t td small{color:var(--sub);margin-left:4px}
ul.plain{margin:0;padding-left:18px}ul.plain li{margin:4px 0}
.matrix{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.mx{border-radius:10px;padding:10px 12px;border:1px solid var(--line);background:#FAF8F4}
.mx h3{margin:0 0 6px;font-size:15px;display:flex;align-items:center;gap:6px}
.mx h3 em{font-style:normal;font-size:11px;background:var(--ink);color:#fff;border-radius:9px;padding:0 7px}
.mx ul{list-style:none;margin:0;padding:0}
.mx li{padding:6px 0;border-top:1px dashed var(--line);font-size:13px}
.mx li small{display:block;color:var(--sub);font-size:11px;margin-top:2px}
.mx li.none{color:var(--sub);border-top:none}
.mx.keep{border-top:3px solid var(--blue)}.mx.add{border-top:3px solid var(--red)}.mx.fix{border-top:3px solid var(--gold)}.mx.stop{border-top:3px solid var(--grey)}
ol.prio{margin:0;padding-left:20px}ol.prio li{margin-bottom:9px}ol.prio small{display:block;color:var(--sub);font-size:12px}
.brief h3,.brief h4{margin:12px 0 6px;font-size:14px}
.brief ul{margin:6px 0;padding-left:20px}
.brief table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}
.brief th,.brief td{border:1px solid var(--line);padding:6px 9px;text-align:left}
.brief th{background:#F2EEE6;font-weight:600}
footer{margin-top:18px;padding-top:10px;border-top:1px solid var(--line);font-size:11px;color:var(--sub)}
@media(max-width:1000px){.grid{grid-template-columns:1fr}.side{width:170px;flex-basis:170px}}
@media(max-width:700px){.app{flex-direction:column}.side{width:100%;height:auto;position:static;flex-basis:auto}.side nav{display:flex;flex-wrap:wrap;gap:4px}}
@media print{
 @page{size:A4 landscape;margin:10mm}
 body{background:#fff}
 .side,.tabs,.topnotes .tabs{display:none}
 main{padding:0}
 .page{display:block !important;break-after:page}
 .page:last-of-type{break-after:auto}
 .tabpane{display:block !important}
 .card,.kpi,.hero{box-shadow:none;break-inside:avoid}
}
""".replace("__BG__", BG).replace("__CARD__", CARD).replace("__INK__", INK).replace("__SUB__", SUB) \
   .replace("__LINE__", LINE).replace("__RED__", RED).replace("__GREEN__", GREEN).replace("__BLUE__", BLUE) \
   .replace("__GOLD__", GOLD).replace("__GREY__", GREY)

JS = """
(function(){
  var pages=document.querySelectorAll('.page'),navs=document.querySelectorAll('.nav-item');
  function show(id){
    var ok=false;
    pages.forEach(function(p){var on=(p.id==='page-'+id);if(on)ok=true;p.classList.toggle('on',on);});
    if(!ok){id='overview';pages[0].classList.add('on');}
    navs.forEach(function(n){n.classList.toggle('on',n.getAttribute('data-page')===id);});
    try{history.replaceState(null,'','#'+id);}catch(e){}
    window.scrollTo(0,0);
  }
  navs.forEach(function(n){n.addEventListener('click',function(ev){ev.preventDefault();show(n.getAttribute('data-page'));});});
  document.querySelectorAll('.tabs .tab').forEach(function(t){
    t.addEventListener('click',function(){
      var g=t.parentNode;
      g.querySelectorAll('.tab').forEach(function(x){x.classList.remove('on');});
      t.classList.add('on');
      var ids=[];g.querySelectorAll('.tab').forEach(function(x){ids.push(x.getAttribute('data-t'));});
      ids.forEach(function(i){var el=document.getElementById(i);if(el)el.classList.toggle('on',i===t.getAttribute('data-t'));});
    });
  });
  show((location.hash||'#overview').slice(1));
})();
"""

NOSCRIPT = "<noscript><style>.page,.tabpane{display:block !important}.page{margin-bottom:30px}</style></noscript>"


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from _common import force_utf8_stdout
        force_utf8_stdout()
    except ImportError:
        pass
    ap = argparse.ArgumentParser(description="生成 CEO 经营驾驶舱 HTML（左侧菜单 · 六个看板）")
    ap.add_argument("--summary", required=True, help="_数据摘要.json 路径")
    ap.add_argument("--out", default="", help="输出 HTML 路径（默认与 summary 同目录 CEO总览.html）")
    ap.add_argument("--company", default="", help="公司名（默认取 JSON 里的）")
    ap.add_argument("--brief", default="", help="可选：AI 生成的简报 .md，嵌入「CEO 决策」看板")
    ap.add_argument("--title", default="CEO 经营驾驶舱")
    ap.add_argument("--mode", choices=["static", "dynamic"], default="static",
                    help="static=静态快照（某一时点）；dynamic=动态更新（数据驱动、重跑即更新）。只改角标文案，不改结构")
    args = ap.parse_args()

    sp = os.path.abspath(os.path.expanduser(args.summary))
    if not os.path.isfile(sp):
        print("[错误] 找不到摘要文件：%s" % sp)
        return 1
    with open(sp, "r", encoding="utf-8") as f:
        d = json.load(f)
    if "boards" not in d:
        print("[错误] 摘要文件是旧版格式（没有 boards 字段），请先用新版 compute_metrics.py 重算一次")
        return 1

    out = args.out or os.path.join(os.path.dirname(sp), "CEO总览.html")
    out = os.path.abspath(os.path.expanduser(out))
    os.makedirs(os.path.dirname(out), exist_ok=True)

    company = args.company or d.get("company") or "我的公司"
    per = d.get("period", {})

    # 预警按看板分组
    by_board = {}
    for a in d.get("alerts", []):
        for pid, key in BOARD_ALERT_KEY.items():
            if a.get("看板") == key:
                by_board.setdefault(pid, []).append(a)
    ctx = {"alerts": by_board, "thr_refund": float((d.get("thresholds") or {}).get("退款率", 15.0))}

    brief_html = ""
    if args.brief and os.path.isfile(args.brief):
        with open(args.brief, "r", encoding="utf-8") as f:
            brief_html = md_to_html(f.read())

    # 全局黄条
    notes = ""
    age = d.get("data_age_days")
    if age is not None and age >= 3:
        notes += ("<div class='note warn'>数据已 %d 天未更新：最新一天是 %s（基准日 %s）。"
                  "数据不进来，看板就只是一张旧图——请补数据，或设定时任务让它自己更新。</div>"
                  % (age, e(d.get("latest_data_date")), e(d.get("asof"))))
    pd_ = d.get("partial_day")
    if pd_:
        notes += ("<div class='note warn'>%s 只有 %s 有数据（缺：%s），该日暂不计入趋势与环比，补齐后自动计入。</div>"
                  % (e(pd_["date"]), e("、".join(pd_["have"])), e("、".join(pd_["missing"]) or "—")))

    src = {
        "overview": "数据：表1 每日销售明细　最新数据日 %s" % (d.get("latest_data_date") or "—"),
        "product": "数据：表2 商品动销周表　最新一周 %s" % (((d.get("boards") or {}).get("product") or {}).get("latest_week") or "—"),
        "content": "数据：表1 + 表3 + 表4（笔记同步表）",
        "opp": "数据：表5 外部机会验证表（外部机会地图 + 14 天验证卡）",
        "exec": "数据：决策与行动日志（按「项目」分组）",
        "decision": "数据：表6 经营决策卡 + 全部看板预警",
    }
    renderers = {
        "overview": lambda: page_overview(d, ctx),
        "product": lambda: page_product(d, ctx),
        "content": lambda: page_content(d, ctx),
        "opp": lambda: page_opp(d, ctx),
        "exec": lambda: page_exec(d, ctx),
        "decision": lambda: page_decision(d, ctx, brief_html),
    }

    nav_html, pages_html = [], []
    for pid, name, cad, no in BOARDS:
        al = by_board.get(pid, [])
        hi = sum(1 for a in al if a["级别"] == "高")
        cnt = ("<span class='cnt%s'>%d</span>" % ("" if hi else " m", len(al))) if al else ""
        nav_html.append("<a class='nav-item' data-page='%s' href='#%s'><span class='ico'>%s</span>"
                        "<span class='nm'>%s</span><span class='cad'>%s</span>%s</a>" % (pid, pid, no, name, cad, cnt))
        try:
            body = renderers[pid]()
        except Exception as ex:  # noqa: BLE001  单个看板出错不拖垮整页
            body = "<div class='note warn'>本看板生成失败：%s。请检查原始数据表字段与编码后重试。</div>" % e(ex)
        pages_html.append(
            "<section class='page' id='page-%s'><header class='ph'><h1>%s<span class='cad'>更新逻辑 · %s</span>"
            "<small>%s · %s</small></h1><div class='meta'>%s</div></header>%s</section>" % (
                pid, e(name), e(cad), e(company), e(src[pid]),
                "渠道窗口 %s ~ %s（%s 天）" % (e(per.get("start") or "—"), e(per.get("end") or "—"), e(per.get("days") or 0))
                if pid in ("content",) else "生成 %s" % e(d.get("generated_at") or datetime.now().strftime("%Y-%m-%d %H:%M")),
                body))

    mode_txt = "静态快照" if args.mode == "static" else "动态更新"
    mode_foot = ("本页为某一时点的快照；新数据进来后重跑「算指标 → 出看板」即得到同结构的新版本。"
                 if args.mode == "static" else
                 "动态更新：数据进表 → 重算指标 → 看板自动刷新（可挂定时任务）；结构与静态快照完全一致。")
    page = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · {company}</title>
<style>{css}</style>{noscript}</head>
<body><div class="app">
<aside class="side">
  <div class="brand"><div class="logo">▣</div><div><b>{title}</b><small>{company}</small></div></div>
  <nav>{nav}</nav>
  <div class="side-foot">数据截至 {latest}<br>生成 {now}<br><span class="mode">{mode}</span></div>
</aside>
<main>
<div class="topnotes">{notes}</div>
{pages}
<footer>
  {mode_foot}　六个看板：经营总览 / 商品经营 / 内容渠道 / 外部机会 / 组织执行 / CEO 决策。
  涨用红色、跌用绿色（中国市场习惯；退款率、费比等「越低越好」的指标已单独标注）。
  可用浏览器「打印 → 另存为 PDF」导出 A4 横向版（六个看板依次排开）。本看板由「企业知识库与经营驾驶舱」技能自动生成。
</footer>
</main></div>
<script>{js}</script>
</body></html>""".format(
        title=e(args.title), company=e(company), css=CSS, noscript=NOSCRIPT, nav="".join(nav_html),
        latest=e(d.get("latest_data_date") or "—"),
        now=e(d.get("generated_at") or datetime.now().strftime("%Y-%m-%d %H:%M")),
        mode=mode_txt, notes=notes, pages="".join(pages_html), mode_foot=e(mode_foot), js=JS)

    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("[完成] 看板已生成：%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
