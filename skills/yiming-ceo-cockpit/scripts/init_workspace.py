#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
init_workspace.py — 一键生成「企业 AI 知识库 + 经营驾驶舱」工作区骨架。

纯 Python 标准库，零依赖。Windows / macOS / Linux 通用。

用法：
  python init_workspace.py --dir "D:/我的公司AI" --company "某品牌"
  python init_workspace.py --dir "..." --company "..." --sample "<示例工作区路径>"      # 兜底：把成品样板的资料也带进来
  python init_workspace.py --dir "..." --company "..." --with-data "<演示起始包/数据>"   # 只带 07_经营数据

参数：
  --dir        目标工作区目录（不存在会自动创建）
  --company    公司/品牌名
  --sample     可选：示例工作区路径，复制 01-06 六大库文档 + 07 经营数据（含行动日志/xlsx）
  --with-data  可选：一个放着表1~表4 / 决策与行动日志 的目录，只复制数据
  --force      目标目录非空时仍然继续
"""
import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), "assets")

LIBS = [
    ("01_品牌库", "品牌库", "你是谁：品牌介绍、发展历程、定位调性、品牌故事、官方话术、媒体报道"),
    ("02_产品库", "产品库", "你卖什么：商品目录、SKU档案、价格体系、核心卖点、使用场景、产品FAQ、新品资料、缺点与适用边界"),
    ("03_用户库", "用户库", "你卖给谁：用户画像、人群分层、会员体系、典型用户故事、用户原声与评价、痛点痒点、复购数据"),
    ("04_案例库", "案例库", "你做过什么：营销战役、爆品、投放、门店成功案例，以及失败案例与复盘"),
    ("05_方法库", "方法库", "事情怎么做：内容/直播/上新/大促/门店/客服/达人对接SOP、复盘模板"),
    ("06_判断库", "判断库", "老板怎么判断：经营原则与红线、已验证清单、已失败清单、待验证、当前战略、重要会议结论（护城河，敏感库）"),
]

# 经营数据表：文件名 -> (CSV 表头, 说明)。与六个看板的对应关系：
#   经营总览 ← 表1 | 商品经营 ← 表2 | 内容渠道 ← 表1 + 表3 + 表4 |
#   外部机会 ← 表5 | 组织执行 ← 决策与行动日志 | CEO 决策 ← 表6 + 全部预警
# 表头在旧版基础上只“加列”不改名（旧工作区的数据照常能算）；导入脚本会自动补 周次/月份。
TABLES = {
    "表0_经营目标.csv": (
        "生效日,周期,适用期,范围,指标,目标值,来源,更新人,备注",
        "【目标台账·AI 读目标的唯一入口】每个目标一行；周会改目标 = 新增一行（生效日更晚），旧行保留，AI 取最新版本并能说出“谁什么时候改的”。"
        "周期：月/周/日；适用期：月写 2026-10，周写 2026-W42（或周起始日），日写具体日期；范围：全渠道 或 渠道名；指标：GMV/ROI/费比/退款率…；"
        "目标值可写 1200万、1.2亿；来源：档案/周会/老板口述/年度计划。读取优先级：命令行 > 表0 > 档案「月销售目标」> 日目标×天数",
    ),
    "表7_周会结论.csv": (
        "会议日期,周次,类型,结论,依据,负责人,生效日,状态,关联对象",
        "【周会结论台账】每次周会的结论一行一条。类型：目标调整/策略取舍/资源调配/风险处置/其它；状态：生效中/待确认/已执行/已失效；"
        "关联对象写 表0:2026-10月目标 / OPP1 / 决策卡:增加送礼内容 等。类型=目标调整 但表0 没有新版本 → 看板与简报标“目标未同步”高级预警",
    ),
    "表1_每日销售明细.csv": (
        "日期,周次,月份,渠道,访客数,订单数,销售额,退款额,新客数,投放花费",
        "【经营总览/内容渠道】每天每渠道一行（日维度）。必填：日期、渠道、销售额、订单数。"
        "派生：客单价、转化率、退款率、净成交、ROI、费比、新客占比、月目标完成率、缺口",
    ),
    "表2_商品动销周表.csv": (
        "周起始日,周次,SKU,吊牌价,周销量,周销售额,期末库存,本周到货,访客数,订单数,加购数,退款额",
        "【商品经营】每周（或每日）每SKU一行。必填：周起始日、SKU、周销量。访客数/订单数/加购数/退款额选填（有了才出转化与退款）。"
        "派生：销售贡献占比、转化率、退款率、近4周周均、可售周数、商品状态(爆品/平销/滞销)、库存状态(断货风险/积压)",
    ),
    "表3_会员运营表_周.csv": (
        "日期,周次,新增会员,活跃会员,复购人数,私域净增,复购率(%)",
        "【内容渠道·人群与私域】每周一行。派生：复购率",
    ),
    "表4_内容投放笔记.csv": (
        "发布日期,周次,笔记标题,账号类型,形式,主推SKU,人群切片,场景词,曝光量,点赞,收藏,评论,商访,加购,成交订单数,引导成交额,投放花费",
        "【内容渠道】每篇笔记一行（来自笔记同步表）。必填：发布日期、笔记标题、曝光量。"
        "商访=商品访客。派生：互动率、商访率、千次曝光成交额、笔记ROI、人群×场景排行、曝光→互动→商访→加购→成交漏斗",
    ),
    "表5_外部机会验证表.csv": (
        "机会编号,机会名称,类型,候选人群,场景,新需求,来源入口,证据摘要,匹配度,验证动作,验证指标,验证状态,负责人,开始日,验证截止日,结论,验证时限,启动时间,实测值,判定",
        "【外部机会 / 48小时验证】一个候选机会一行（外部机会地图 + 14天验证卡直接落这里）。类型：人群/场景/新需求/平台；"
        "匹配度：高/中/低；验证状态：待验证/验证中/已验证/已证伪/暂缓。验证截止日已过且仍未出结论 → 看板标红。"
        "48小时验证：验证时限写“48小时”、启动时间写 2026-10-15 10:00，看板自动倒计时、超时标高级预警；到点后填 实测值 与 判定（通过/未通过/待定）",
    ),
    "表6_经营决策卡.csv": (
        "日期,取舍,决策事项,依据,优先级,负责人,验证指标,状态,复查日",
        "【CEO 决策】一张决策卡一行（「经营取舍」环节产出）。取舍：继续/增加/改善/停止；优先级：P1/P2/P3；"
        "状态：待决策/已决策/执行中/已验证/已放弃。待决策超过7天、复查日已过未复查 → 看板标预警",
    ),
    "决策与行动日志.csv": (
        "日期,类型,内容,依据数据,负责人,状态,到期日,项目,优先级,异常说明",
        "【组织执行】每个任务/行动一行。类型：行动/判断/战略/复盘（战略与复盘不当待办）；"
        "状态：待启动/执行中/已闭环/已完成/卡住；项目=核心项目名（用来分组看进度）。到期日已过且未闭环 → 看板标红“逾期”",
    ),
}

NAV_TEMPLATE = """# {company} AI 知识库 · 导航台

> 知识库首页。人和 AI 都从这里进入。不用一次做漂亮，先把入口放对。

## 六大库（企业记忆）

| 库 | 回答的问题 | 入口 |
| :--- | :--- | :--- |
{lib_rows}

## CEO 经营驾驶舱（企业数据 · 六个看板，两天同一套结构）

入口：[CEO 经营驾驶舱.html](08_驾驶舱/CEO总览.html)（左侧菜单切换六个看板）

| 看板 | 看什么 | 更新逻辑 | 数据来源 |
| :--- | :--- | :--- | :--- |
| 经营总览 | 本月目标、累计成交、目标完成率、目标缺口（含今日成交 / 消耗 / ROI） | 日度 | 表1 |
| 商品经营 | SKU 成交、销售贡献、转化、退款、重点商品 | 日 / 周 | 表2 |
| 内容渠道 | 高价值笔记、人群场景、商访、加购、成交、投放 ROI | 日 / 周 | 表1 + 表3 + 表4 |
| 外部机会 | 候选人群、场景、新需求、验证状态 | 周度 | 表5 |
| 组织执行 | 核心项目、任务负责人、完成状态、异常 | 日 / 周 | 决策与行动日志 |
| CEO 决策 | 高价值动作、经营风险、待决策事项、下周优先级 | 周度 | 表6 + 全部预警 |

| 其他入口 | 看什么 |
| :--- | :--- |
| [经营数据表](07_经营数据/) | 表0 经营目标 / 表1 每日销售 / 表2 商品动销 / 表3 会员 / 表4 内容投放 / 表5 外部机会(含48小时验证) / 表6 经营决策卡 / 表7 周会结论 / 决策与行动日志 |
| [经营上下文包](08_驾驶舱/_经营上下文.md) | 目标 + 周会结论 + 历史策略 + 48小时验证 + 经营结果（周报与 AI 开工前必读） |
| [经营日报](09_经营分析/日报/) | 每天一条 AI 分析 |
| [经营周报](09_经营分析/周报/) | 每周环比 + 上一轮策略回看 |
| [30 天落地计划](10_落地计划/30天落地计划.md) | 责任人与日期 |

## 常用指令（说一句话就行，可以语音说）

- 「帮我把这份资料归到产品库」/「知识库里还缺什么」/「做个知识库体检」
- 「我们品牌的核心定位是什么」
- 「把这份 Excel 导进经营数据表」/「10月5号天猫卖了15万6千，301单，记一下」
- 「做个 CEO 看板」/「看板刷新一下」/「今天成交多少、消耗多少」
- 「把机会地图里这三个机会记进外部机会表」/「这条取舍记进决策卡」
- 「本月 GMV 目标改成 1300 万，周会定的」/「把今天周会的结论记下来」（写入表0 / 表7）
- 「分析一下今天的生意」/「写个周报」/「抖音退款率为什么高」
- 「每天早上八点半给我一份经营简报」/「达成率低于70%就提醒我」
- 「下个月要不要加大抖音投放」
"""

PLAN_TEMPLATE = """# 30 天落地计划 · {company}

> 每一条必须有**责任人**和**截止日期**，缺哪项就当场补。AI 负责人：（待定）　｜　最痛的切入场景：（待定）

## 第 1 周 · 固化：让原型真正跑起来

| 要做的事 | 责任人 | 截止日期 | 完成 |
| :--- | :--- | :--- | :---: |
| 判断库补到 ≥ 5 条老板经营原则 / 红线 | | | ☐ |
| 正式启用已跑通的数据管道（播报 / 导入） | | | ☐ |
| 定时简报改为正式时间（建议每天 08:30） | | | ☐ |
| 全公司开始用 CEO 助理问答（老板带头） | | | ☐ |
| 书面确定 AI 负责人及备份人 | | | ☐ |

## 第 2–3 周 · 扩展：接齐看板、沉淀 SOP

| 要做的事 | 责任人 | 截止日期 | 完成 |
| :--- | :--- | :--- | :---: |
| 接齐表2 / 表3 / 表4 的更新管道（商品 / 会员 / 内容笔记同步表） | | | ☐ |
| 外部机会表（表5）每周更新一次：新增候选机会、回填 14 天验证结论 | | | ☐ |
| 组织执行：把核心项目拆成任务、挂上负责人与到期日（行动日志） | | | ☐ |
| 经营决策卡（表6）每周复查：待决策清零、到期复查 | | | ☐ |
| 每周例会后 24 小时内：结论记进表7，目标若调整记进表0（周报只认这两张表） | | | ☐ |
| 各岗位把 1 份 SOP 沉淀进方法库 | | | ☐ |
| 养成"开会转写、做完复盘、有问题问助理"的习惯 | | | ☐ |

## 第 4 周 · 闭环：让 AI 进入经营

| 要做的事 | 责任人 | 截止日期 | 完成 |
| :--- | :--- | :--- | :---: |
| 开一次由 AI 提供材料的经营会 | | | ☐ |
| 用驾驶舱 / CEO 助理辅助做一个真实决策 | | | ☐ |
| 复盘一个月：哪些自动化省了时间、哪些数据不准 | | | ☐ |
| 迭代知识库与看板，进入日常经营闭环 | | | ☐ |

## 落地三关键

1. 指定一名对结果负责的 **AI 负责人**（不必是技术岗）；
2. 从**最痛的一个场景**切入，跑通一个再复制；
3. **老板自己先用**——你不看简报、不问助理，团队一定不会用。
"""

PROFILE_FALLBACK = """---
company: "{company}"
updated: ""
---

# {company} · 企业档案

> 企业上下文的单一事实来源。标注「待补」的字段不阻塞任务。

## 一、基本信息

| 项目 | 内容 |
| :--- | :--- |
| 公司 / 品牌名 | {company} |
| 行业 / 主营品类 | 待补 |
| 年销规模 | 待补 |
| 团队人数 | 待补 |

## 三、目标与口径

| 项目 | 内容 |
| :--- | :--- |
| 日销售目标 | 待补 |
| 金额单位（默认：元） | 元 |
| 周起始日（默认：周一） | 周一 |

## 四、战略与红线 ✅

| 项目 | 内容 |
| :--- | :--- |
| 当前战略重点（1–3 条） | 待补 |
| 经营红线 / 原则（≥2 条） | 待补 |
| 最痛的问题（一句话） | 待补 |
"""

LIB_INDEX_TEMPLATE = """# {name}（{desc}）

> 最低启动配置：本库至少放 1 份核心资料。**先"有"，再"全"。**

## 本库应包含的内容

- （建档后由 AI 根据你的行业与规模生成完整目录）

## 资料清单

- （待补充）

## 待收集

- （由 AI 访谈生成：向谁收集、用什么问题收集）
"""


def write(path, content, encoding="utf-8"):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding=encoding, newline="\n") as f:
        f.write(content)


def profile_text(company):
    p = os.path.join(ASSETS, "企业档案模板.md")
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            t = f.read()
        t = t.replace("（公司名）", company).replace("{公司名}", company)
        t = t.replace("| 公司 / 品牌名 | |", "| 公司 / 品牌名 | %s |" % company)
        return t
    return PROFILE_FALLBACK.format(company=company)


def copy_data(src, data_dir):
    n = 0
    for base in [src] + [os.path.join(src, s) for s in ("CSV", "Excel", "csv", "excel")]:
        if not os.path.isdir(base):
            continue
        for fn in sorted(os.listdir(base)):
            fp = os.path.join(base, fn)
            if os.path.isfile(fp) and fn.lower().endswith((".csv", ".xlsx")):
                shutil.copy2(fp, os.path.join(data_dir, fn))
                n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description="初始化企业 AI 知识库 + 经营驾驶舱工作区")
    ap.add_argument("--dir", required=True, help="目标工作区目录")
    ap.add_argument("--company", default="我的公司", help="公司/品牌名")
    ap.add_argument("--sample", default="", help="可选：示例工作区路径，复制其中的六大库与经营数据")
    ap.add_argument("--with-data", default="", help="可选：只复制这个目录里的 csv/xlsx 到 07_经营数据")
    ap.add_argument("--force", action="store_true", help="目标目录非空时仍然继续")
    args = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    root = os.path.abspath(os.path.expanduser(args.dir))
    if os.path.isdir(root) and os.listdir(root) and not args.force:
        print("[跳过] 目录已存在且非空：%s" % root)
        print("      如确要继续，加 --force")
        return 1

    os.makedirs(root, exist_ok=True)
    print("[1/4] 创建工作区：%s" % root)

    # 企业档案 + 导航台（已存在的不覆盖，避免 --force 时冲掉已填内容）
    prof = os.path.join(root, "_企业档案.md")
    if not os.path.isfile(prof):
        write(prof, profile_text(args.company))
    lib_rows = "\n".join(
        "| %s | %s | [%s/](%s/) |" % (n, d.split("：")[0], folder, folder)
        for folder, n, d in LIBS
    )
    nav = os.path.join(root, "00_导航台.md")
    if not os.path.isfile(nav):
        write(nav, NAV_TEMPLATE.format(company=args.company, lib_rows=lib_rows))
    print("[2/4] 已生成 _企业档案.md 与 00_导航台.md")

    for folder, name, desc in LIBS:
        lib_dir = os.path.join(root, folder)
        os.makedirs(lib_dir, exist_ok=True)
        idx = os.path.join(lib_dir, "_库说明.md")
        if not os.path.isfile(idx):
            write(idx, LIB_INDEX_TEMPLATE.format(name=name, desc=desc))
    print("[3/4] 六大库目录已建立：%s" % "、".join(f for f, _, _ in LIBS))

    data_dir = os.path.join(root, "07_经营数据")
    os.makedirs(data_dir, exist_ok=True)
    for fname, (header, desc) in TABLES.items():
        fp = os.path.join(data_dir, fname)
        if not os.path.isfile(fp):
            write(fp, header + "\n", encoding="utf-8-sig")
        base = os.path.splitext(fname)[0]
        write(os.path.join(data_dir, "_说明_%s.txt" % base), "%s\n字段：%s\n" % (desc, header))
    for d in ["08_驾驶舱", "09_经营分析/日报", "09_经营分析/周报",
              "09_经营分析/复盘", "09_经营分析/归因", "10_落地计划"]:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    plan = os.path.join(root, "10_落地计划", "30天落地计划.md")
    if not os.path.isfile(plan):
        write(plan, PLAN_TEMPLATE.format(company=args.company))
    print("[4/4] 数据表头（表1~表6 + 决策与行动日志，对应六个看板）、驾驶舱 / 分析 / 落地计划目录已建立")

    if args.sample:
        src = os.path.abspath(os.path.expanduser(args.sample))
        if not os.path.isdir(src):
            print("[警告] 示例工作区路径无效：%s" % src)
        else:
            copied = 0
            for folder, _, _ in LIBS:
                s = os.path.join(src, folder)
                if os.path.isdir(s):
                    for fn in sorted(os.listdir(s)):
                        if fn.lower().endswith((".md", ".txt", ".docx", ".pdf", ".pptx", ".xlsx", ".csv")):
                            shutil.copy2(os.path.join(s, fn), os.path.join(root, folder, fn))
                            copied += 1
            copied += copy_data(os.path.join(src, "07_经营数据"), data_dir)
            for fn in ("_企业档案.md", "00_导航台.md"):
                fp = os.path.join(src, fn)
                if os.path.isfile(fp):
                    shutil.copy2(fp, os.path.join(root, fn))
                    copied += 1
            print("[附加] 已从示例工作区复制 %d 个文件（含企业档案与导航台，兜底用）" % copied)

    if args.with_data:
        src = os.path.abspath(os.path.expanduser(args.with_data))
        if os.path.isdir(src):
            print("[附加] 已复制数据文件 %d 个 → 07_经营数据" % copy_data(src, data_dir))
        else:
            print("[警告] --with-data 路径无效：%s" % src)

    print("\n完成。接下来对着 AI Agent 说一句话即可：")
    print("  1) 「帮我补全企业档案」        → 口语问答 5 轮，自动写入 _企业档案.md")
    print("  2) 「把这批资料归到六大库」    → 自动分库、生成 _库说明.md 与导航台")
    print("  3) 「做个 CEO 看板」           → 导入数据后自动生成 08_驾驶舱/CEO总览.html（左侧菜单六个看板）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
