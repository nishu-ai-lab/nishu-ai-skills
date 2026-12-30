#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
make_demo_data.py — 生成「某品牌」脱敏 **模拟** 演示数据（表1~表6 + 行动日志 + 企业档案），用于：
  · 上线前模拟演示（经营数据暂未齐备时，先用脱敏模拟数据跑通看板链路）
  · 验收两天同一套看板结构（经营总览 / 商品经营 / 内容渠道 / 外部机会 / 组织执行 / CEO 决策）

⚠ 所有数字、人名、笔记标题都是随机生成的模拟数据，不对应任何真实品牌或客户；
  演示时必须明确告知使用者“这是模拟数据，只用于演示从数据到判断的链路”，正式使用时替换为企业真实数据即可。

纯 Python 标准库。固定随机种子 → 每次生成的数据一致，方便测试复现。

用法：
  python make_demo_data.py --dir "D:/某品牌演示工作区"                  # 在 07_经营数据 下写 6 张表 + 日志，并写 _企业档案.md（已存在则不动）
  python make_demo_data.py --dir "..." --end 2026-10-16 --days 90     # 固定“今天”（建议与 compute_metrics --asof 同日）
  python make_demo_data.py --dir "..." --initial                      # 初始阶段口径：只有表1/表2/表3 + 档案（外部机会/决策/执行留空，页面显示“怎么补”）
"""
import argparse
import csv
import os
import random
import re
import sys
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), "assets")

CHANNELS = [("天猫", 0.36, 22, 0.10), ("抖音", 0.28, 30, 0.12), ("小红书", 0.14, 26, 0.09),
            ("线下", 0.14, 0, 0.06), ("私域", 0.08, 8, 0.05)]     # 名称, 占比, 费比%, 退款率
SKUS = [  # 名称, 吊牌价, 周基准销量, 期初库存系数(周数), 周到货, 访客转化%
    ("S1 主力爆款", 299, 900, 5.0, 900, 3.4),
    ("S2 次主力款", 359, 520, 7.0, 500, 2.8),
    ("S3 引流小件", 99, 1500, 2.6, 1300, 4.6),
    ("S4 高客单款", 899, 120, 6.0, 120, 1.6),
    ("S5 季节新品", 459, 260, 1.4, 0, 3.1),      # 库存紧 → 断货风险
    ("S6 老款清仓", 259, 70, 14.0, 0, 1.1),      # 库存高 → 滞销
]
PERSONAS = ["新手入门人群", "进阶升级人群", "送礼人群", "家庭囤货人群"]
SCENES = ["第一次买怎么选", "通勤随手带", "送人不踩雷", "换季囤货", "测评对比"]
FORMS = ["图文", "视频"]
ACCTS = ["自营", "达人", "素人"]
OWNERS = ["运营负责人", "内容负责人", "商品负责人", "投放负责人", "客服负责人"]


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        cols = header.split(",")
        w.writerow(cols)
        w.writerows([list(r) + [""] * (len(cols) - len(r)) for r in rows])   # 旧行补齐新增列


def monday(d):
    return d - timedelta(days=d.weekday())


def main():
    ap = argparse.ArgumentParser(description="生成某品牌脱敏模拟演示数据")
    ap.add_argument("--dir", required=True, help="工作区目录（数据写入其下 07_经营数据）")
    ap.add_argument("--end", default="", help="数据最后一天 YYYY-MM-DD（默认昨天）")
    ap.add_argument("--days", type=int, default=90, help="表1 覆盖天数")
    ap.add_argument("--seed", type=int, default=20261016)
    ap.add_argument("--initial", action="store_true", help="初始阶段口径：只生成表1/2/3（+ 可选表4），不生成表5/表6/行动日志")
    ap.add_argument("--company", default="某品牌")
    ap.add_argument("--overwrite", action="store_true", help="已存在的数据表也覆盖（默认不覆盖有数据的表）")
    args = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    rnd = random.Random(args.seed)
    end = datetime.strptime(args.end, "%Y-%m-%d").date() if args.end else date.today() - timedelta(days=1)
    start = end - timedelta(days=args.days - 1)
    root = os.path.abspath(os.path.expanduser(args.dir))
    data_dir = os.path.join(root, "07_经营数据")
    os.makedirs(data_dir, exist_ok=True)

    def guard(name):
        p = os.path.join(data_dir, name)
        if os.path.isfile(p) and not args.overwrite:
            with open(p, encoding="utf-8-sig", errors="ignore") as f:
                if len(f.readlines()) > 1:
                    print("[跳过] %s 已有数据（要覆盖请加 --overwrite）" % name)
                    return None
        return p

    # ---------------- 表1 每日销售明细 ----------------
    base = 400000.0
    rows1 = []
    first_mon = monday(start)
    d = start
    while d <= end:
        wk = (d - first_mon).days // 7 + 1
        dow = d.weekday()
        season = 1 + 0.12 * (1 if dow in (4, 5, 6) else -0.04 * dow) + 0.0028 * (d - start).days     # 周末更高、整体缓慢向上
        if d.day in (1, 11, 18):                                                                      # 模拟小促销日
            season *= 1.35
        for name, share, fee, refund in CHANNELS:
            amt = base * share * season * rnd.uniform(0.86, 1.14)
            aov = {"天猫": 318, "抖音": 262, "小红书": 396, "线下": 468, "私域": 355}[name] * rnd.uniform(0.93, 1.07)
            orders = max(1, round(amt / aov))
            visitors = round(orders / (rnd.uniform(0.025, 0.045) if name != "线下" else rnd.uniform(0.08, 0.12)))
            ref = amt * refund * rnd.uniform(0.8, 1.25)
            spend = amt * fee / 100 * rnd.uniform(0.85, 1.2)
            new_c = round(orders * rnd.uniform(0.35, 0.55))
            rows1.append([d.isoformat(), "W%02d" % wk, d.strftime("%Y-%m"), name, visitors, orders,
                          round(amt), round(ref), new_c, round(spend)])
        d += timedelta(days=1)
    p = guard("表1_每日销售明细.csv")
    if p:
        write_csv(p, "日期,周次,月份,渠道,访客数,订单数,销售额,退款额,新客数,投放花费", rows1)

    # ---------------- 表2 商品动销周表（含 访客数/订单数/加购数/退款额） ----------------
    rows2 = []
    weeks = []
    w = monday(start)
    while w <= end:
        weeks.append(w)
        w += timedelta(days=7)
    weeks = weeks[-12:]
    end_cover = {"S1 主力爆款": 3.5, "S2 次主力款": 4.5, "S3 引流小件": 2.6, "S4 高客单款": 6.0,
                 "S5 季节新品": 1.2, "S6 老款清仓": 14.0}           # 期末库存按“可售周数”倒推，保证看板上有现货/紧缺/滞销三种状态
    arrive_ratio = {"S5 季节新品": 0.7, "S6 老款清仓": 0.0}          # 其余款每周到货≈销量
    for sku, price, wq, _cover, _arrive, cvr in SKUS:
        qtys = []
        for i in range(len(weeks)):
            trend = {"S1 主力爆款": 1.0 + 0.05 * i, "S5 季节新品": 0.6 + 0.12 * i, "S6 老款清仓": 1.0 - 0.04 * i}.get(sku, 1.0)
            qtys.append(max(1, round(wq * trend * rnd.uniform(0.88, 1.12))))
        arrives = [round(q * arrive_ratio.get(sku, rnd.uniform(0.9, 1.1))) for q in qtys]
        stocks = [0] * len(weeks)
        stocks[-1] = round(end_cover[sku] * sum(qtys[-4:]) / 4)
        for i in range(len(weeks) - 1, 0, -1):                     # 倒推：上周末库存 = 本周末 + 本周销量 - 本周到货
            stocks[i - 1] = max(0, stocks[i] + qtys[i] - arrives[i])
        for i, wk in enumerate(weeks):
            qty = qtys[i]
            amt = qty * price * rnd.uniform(0.9, 0.97)
            orders = round(qty * rnd.uniform(0.82, 0.92))
            visitors = round(orders / (cvr / 100) * rnd.uniform(0.95, 1.05))
            cart = round(visitors * rnd.uniform(0.07, 0.12))
            refund = amt * (0.19 if sku == "S4 高客单款" else rnd.uniform(0.05, 0.1))
            rows2.append([wk.isoformat(), "W%02d" % (i + 1), sku, price, qty, round(amt), stocks[i],
                          arrives[i], visitors, orders, cart, round(refund)])
    p = guard("表2_商品动销周表.csv")
    if p:
        write_csv(p, "周起始日,周次,SKU,吊牌价,周销量,周销售额,期末库存,本周到货,访客数,订单数,加购数,退款额", rows2)

    # ---------------- 表3 会员运营表_周 ----------------
    rows3 = []
    active = 38000
    for i, wk in enumerate(weeks):
        active += rnd.randint(200, 700)
        new_m = rnd.randint(1400, 2100)
        rep = round(active * rnd.uniform(0.17, 0.22))
        rows3.append([wk.isoformat(), "W%02d" % (i + 1), new_m, active, rep, rnd.randint(500, 1100),
                      round(rep / active * 100, 1)])
    p = guard("表3_会员运营表_周.csv")
    if p:
        write_csv(p, "日期,周次,新增会员,活跃会员,复购人数,私域净增,复购率(%)", rows3)

    # ---------------- 表4 内容投放笔记 ----------------
    rows4 = []
    n_notes = 64
    note_span = min(args.days, 60)
    for i in range(n_notes):
        pd_ = end - timedelta(days=rnd.randint(0, note_span - 1))
        persona = rnd.choice(PERSONAS)
        scene = rnd.choice(SCENES)
        sku = rnd.choice(SKUS)[0]
        good = scene in ("第一次买怎么选", "送人不踩雷") and persona in ("新手入门人群", "送礼人群")
        imp = round(rnd.uniform(8000, 60000) * (1.5 if good else 1.0))
        eng = rnd.uniform(0.03, 0.06)
        like, fav, com = round(imp * eng * 0.55), round(imp * eng * 0.35), round(imp * eng * 0.10)
        pv = round(imp * rnd.uniform(0.012, 0.03) * (1.4 if good else 1.0))
        cart = round(pv * rnd.uniform(0.08, 0.16))
        od = round(cart * rnd.uniform(0.25, 0.45))
        gmv = od * rnd.uniform(240, 360)
        spend = round(imp * rnd.uniform(0.004, 0.012)) if rnd.random() < 0.5 else ""
        rows4.append([pd_.isoformat(), "W%02d" % (((pd_ - first_mon).days // 7) + 1),
                      "%s｜%s（模拟标题%02d）" % (scene, persona[:4], i + 1), rnd.choice(ACCTS), rnd.choice(FORMS), sku,
                      persona, scene, imp, like, fav, com, pv, cart, od, round(gmv), spend])
    p = guard("表4_内容投放笔记.csv")
    if p:
        write_csv(p, "发布日期,周次,笔记标题,账号类型,形式,主推SKU,人群切片,场景词,曝光量,点赞,收藏,评论,商访,加购,成交订单数,引导成交额,投放花费", rows4)

    def dd(n):
        return (end + timedelta(days=n)).isoformat()

    # ---------------- 表0 经营目标（目标台账：初始阶段只有月度计划一版；持续运行阶段周会上调 = 新增一版） ----------------
    month_start = end.replace(day=1).isoformat()
    month_label = end.strftime("%Y-%m")
    iy, iw, _ = end.isocalendar()
    rows0 = [
        [month_start, "月", month_label, "全渠道", "GMV", "1200万", "月度计划", "运营负责人", "月初按全年计划拆解"],
        [month_start, "月", month_label, "全渠道", "ROI", "4.5", "月度计划", "投放负责人", ""],
    ]
    if not args.initial:
        meet_day = (end - timedelta(days=end.weekday())).isoformat()       # 本周一开周会
        rows0.append([meet_day, "月", month_label, "全渠道", "GMV", "1300万", "周会", "CEO", "周会上调：送礼场景放量，见表7"])
        rows0.append([meet_day, "周", "%d-W%02d" % (iy, iw), "全渠道", "GMV", "380万", "周会", "运营负责人", "本周冲刺目标"])
        rows0.append([meet_day, "周", "%d-W%02d" % (iy, iw), "全渠道", "本轮测试切片", "送礼人群 × 送人不踩雷", "周会", "内容负责人", "48 小时验证围绕这个切片"])
    p = guard("表0_经营目标.csv")
    if p:
        write_csv(p, "生效日,周期,适用期,范围,指标,目标值,来源,更新人,备注", rows0)

    if not args.initial:
        # ---------------- 表7 周会结论 ----------------
        meet_day = (end - timedelta(days=end.weekday())).isoformat()
        prev_meet = (end - timedelta(days=end.weekday() + 7)).isoformat()
        rows_m = [
            [meet_day, "W%02d" % iw, "目标调整", "10 月 GMV 目标由 1200 万上调到 1300 万", "前 9 天完成进度领先，送礼场景验证有效", "CEO", meet_day, "生效中", "表0:%s月目标" % month_label],
            [meet_day, "W%02d" % iw, "策略取舍", "送礼场景内容从每周 3 篇提到 6 篇", "OPP1 千次曝光成交额领先", "内容负责人", meet_day, "生效中", "决策卡:增加送礼内容"],
            [meet_day, "W%02d" % iw, "风险处置", "S5 季节新品本周内必须下补货单", "可售周数 1.2 周", "商品负责人", meet_day, "生效中", "行动日志:S5 补货下单"],
            [meet_day, "W%02d" % iw, "资源调配", "投放预算向小红书倾斜 10%", "小红书 ROI 高于均值，待下周数据确认", "投放负责人", "", "待确认", ""],
            [prev_meet, "W%02d" % (iw - 1), "策略取舍", "S1 主力爆款保现货、维持投放节奏", "近 4 周贡献最高", "商品负责人", prev_meet, "已执行", "决策卡:继续S1"],
        ]
        p = guard("表7_周会结论.csv")
        if p:
            write_csv(p, "会议日期,周次,类型,结论,依据,负责人,生效日,状态,关联对象", rows_m)

        # ---------------- 表5 外部机会验证表 ----------------
        rows5 = [
            ["OPP1", "送礼场景的“不踩雷清单”", "场景", "送礼人群", "节日前送人", "怕买错、怕显得敷衍", "入口③ 社媒场景", "近28天相关搜索词增长，头部品牌几乎没有对应内容", "高",
             "发 6 篇清单类笔记 + 1 个组合装测试", "千次曝光成交额 ≥ 均值 1.2 倍", "验证中", "内容负责人", dd(-8), dd(6), ""],
            ["OPP2", "新手第一次买的“避坑选购”", "人群", "新手入门人群", "第一次买怎么选", "怕选错浪费钱", "入口① 差评分析", "差评里“不会选”占比高", "高",
             "详情页加选购指南 + 3 篇测评", "详情页转化率 +0.3pp", "已验证", "运营负责人", dd(-20), dd(-6), "转化率 +0.4pp，进入放大候选"],
            ["OPP3", "家庭囤货的“月度订阅”", "新需求", "家庭囤货人群", "换季囤货", "不想反复比价", "入口② 搜索词变化", "搜索词“囤货装”两期增长 40%", "中",
             "上线囤货装并投 3 天小额", "加购率 ≥ 8%", "待验证", "商品负责人", dd(-3), dd(11), ""],
            ["OPP4", "小红书“对比测评”流量", "平台", "进阶升级人群", "测评对比", "想要被说服的理由", "入口④ 竞争地图", "红海程度中，场景占位空缺", "中",
             "找 3 个达人做对比测评", "笔记 ROI ≥ 2", "验证中", "投放负责人", dd(-18), dd(-4), ""],      # 逾期未出结论
            ["OPP5", "银发礼品场景", "人群", "", "", "", "入口③ 社媒场景", "仅有少量零散声音", "低", "继续观察", "", "暂缓", "", "", "", "证据不足，暂缓"],
            # 48 小时验证：启动时间 + 48 小时 → 看板倒计时；一个即将到点、一个已超时
            ["OPP6", "送礼组合装 48 小时测款", "新需求", "送礼人群", "送人不踩雷", "组合装省心", "入口③ 社媒场景", "OPP1 内容里组合装咨询多", "高",
             "上 3 篇定向笔记 + 1 个组合装链接", "加购率 ≥ 8%", "验证中", "商品负责人", dd(-1), dd(1), "", "48小时", "%s 20:00" % dd(-1), "", ""],
            ["OPP7", "新手入门“避坑清单”48 小时验证", "场景", "新手入门人群", "第一次买怎么选", "怕选错", "入口① 差评分析", "差评里不会选占比高", "中",
             "2 条短视频 + 详情页置顶清单", "千次曝光成交额 ≥ 均值", "验证中", "内容负责人", dd(-3), dd(-1), "", "48小时", "%s 10:00" % dd(-3), "", ""],
        ]
        p = guard("表5_外部机会验证表.csv")
        if p:
            write_csv(p, "机会编号,机会名称,类型,候选人群,场景,新需求,来源入口,证据摘要,匹配度,验证动作,验证指标,验证状态,负责人,开始日,验证截止日,结论,验证时限,启动时间,实测值,判定", rows5)

        # ---------------- 表6 经营决策卡 ----------------
        rows6 = [
            [dd(-2), "增加", "把送礼场景内容从每周 3 篇提到 6 篇", "OPP1 验证中且千次曝光成交额领先", "P1", "内容负责人", "千次曝光成交额 ≥ 均值 1.2 倍", "已决策", dd(12)],
            [dd(-2), "继续", "S1 主力爆款维持当前投放节奏，保证现货", "近 4 周贡献最高且转化稳定", "P1", "商品负责人", "可售周数 ≥ 3 周", "执行中", dd(7)],
            [dd(-1), "改善", "S4 高客单款退款偏高：先查详情页描述与售后话术", "近 4 周退款率超过红线", "P2", "客服负责人", "退款率回到 15% 以下", "待决策", dd(14)],
            [dd(-9), "停止", "S6 老款清仓：停止继续补货与付费推广", "可售周数过长、周均销量低", "P2", "商品负责人", "库存周数 ≤ 8", "待决策", dd(10)],
        ]
        p = guard("表6_经营决策卡.csv")
        if p:
            write_csv(p, "日期,取舍,决策事项,依据,优先级,负责人,验证指标,状态,复查日", rows6)

        # ---------------- 决策与行动日志（组织执行） ----------------
        rows7 = [
            [dd(-10), "判断", "送礼场景是下一阶段内容重点", "表4 场景词千次曝光成交额排名第一", "运营负责人", "已验证", "", "", "", ""],
            [dd(-22), "战略", "本季主战场：新手入门 + 送礼两个人群", "季度经营会", "CEO", "执行中", dd(60), "", "", ""],
            [dd(-7), "行动", "送礼清单笔记第 1 批（3 篇）上线", "OPP1", "内容负责人", "已完成", dd(-4), "送礼场景验证", "P1", ""],
            [dd(-5), "行动", "送礼清单笔记第 2 批（3 篇）上线", "OPP1", "内容负责人", "执行中", dd(2), "送礼场景验证", "P1", ""],
            [dd(-5), "行动", "组合装详情页与定价确认", "OPP1", "商品负责人", "执行中", dd(-1), "送礼场景验证", "P2", ""],
            [dd(-12), "行动", "S5 季节新品补货下单", "表2 可售周数 < 2 周", "商品负责人", "卡住", dd(-3), "库存与补货", "P1", "供应商排期未确认"],
            [dd(-6), "行动", "S6 清仓方案与折扣红线确认", "表2 滞销", "商品负责人", "待启动", dd(5), "库存与补货", "P2", ""],
            [dd(-4), "行动", "S4 退款原因抽样 30 单", "表2 退款偏高", "客服负责人", "执行中", dd(3), "售后与退款", "P2", ""],
            [dd(-4), "行动", "S4 详情页尺寸/材质描述改版", "表2 退款偏高", "运营负责人", "待启动", dd(7), "售后与退款", "P2", ""],
            [dd(-9), "行动", "每日经营简报定时任务上线", "自动化", "AI 负责人", "已完成", dd(-6), "AI 工作系统", "P3", ""],
            [dd(-3), "行动", "笔记同步表每日自动入表", "内容中台", "数据负责人", "执行中", dd(4), "AI 工作系统", "P2", ""],
        ]
        p = guard("决策与行动日志.csv")
        if p:
            write_csv(p, "日期,类型,内容,依据数据,负责人,状态,到期日,项目,优先级,异常说明", rows7)

    # ---------------- 企业档案（没有就用模板建；已有则只填“空/待补”的行） ----------------
    prof = os.path.join(root, "_企业档案.md")
    fill = [("公司 / 品牌名", args.company), ("行业 / 主营品类", "某消费品（模拟）"),
            ("主要销售渠道", "天猫、抖音、小红书、线下、私域"),
            ("日销售目标", "40万元"), ("月销售目标", "1200万元"),
            ("当前战略重点（1–3 条）", "放大送礼与新手入门两个人群；控制老款库存"),
            ("经营红线 / 原则（≥2 条）", "退款率不超过 15%；不做低于成本价促销"),
            ("最痛的问题（一句话）", "看数看不过来，机会和动作对不上")]
    t = ""
    if os.path.isfile(prof):
        with open(prof, encoding="utf-8") as f:
            t = f.read()
    else:
        tpl = os.path.join(ASSETS, "企业档案模板.md")
        if os.path.isfile(tpl):
            with open(tpl, encoding="utf-8") as f:
                t = f.read().replace("（公司名）", args.company).replace("{公司名}", args.company)
    if t:
        for key, val in fill:
            pat = re.compile(r"(?m)^\|\s*%s\s*\|([^|\n]*)\|?[ \t]*$" % re.escape(key))
            m = pat.search(t)
            if m:
                if m.group(1).strip() in ("", "待补"):
                    t = t[:m.start()] + "| %s | %s |" % (key, val) + t[m.end():]
            elif key == "月销售目标":                        # 老档案没有这一行 → 插到日销售目标后
                m2 = re.search(r"(?m)^\|\s*日销售目标\s*\|[^\n]*$", t)
                if m2:
                    t = t[:m2.end()] + "\n| 月销售目标 | %s |" % val + t[m2.end():]
        with open(prof, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
        print("[写入] _企业档案.md（空/待补字段已填模拟值）")

    print("[完成] 某品牌模拟演示数据（数据区间 %s ~ %s）→ %s" % (start.isoformat(), end.isoformat(), data_dir))
    print("      下一步：python compute_metrics.py --data-dir \"%s\" --asof %s" % (data_dir, (end + timedelta(days=1)).isoformat()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
