---
name: yiming-ceo-cockpit
description: 服装企业 AI 知识库与 CEO 自动更新经营驾驶舱（一体化整合技能）。集成了六大企业知识库、服装经营数据底座与自动流入管道、离线自包含 6 板块 HTML 驾驶舱生成、日报/周报/人货场异常归因复盘、定时简报与异常预警、以及带公司上下文的 CEO 随问随答参谋 6 大子能力，并内置 9 个纯标准库 Python 计算与出图脚本。当服装企业老板或经营团队需要搭知识库、导入销售/货盘/投放表、更新经营看板、做日报周报、查异常波动或问经营问题时使用。
---

# 服装企业知识库与 CEO 经营驾驶舱 · yiming-ceo-cockpit

本技能将原有的企业知识库、数据底座、HTML 看板、经营分析、定时简报、CEO 助理等 7 个分散模块**合七为一**，形成服装企业开箱即用的单技能经营中枢。所有脚本仅依赖 Python 3.8+ 标准库，零外部依赖。

## 一体化六大能力路由（按需加载 `references/modules/`）

每次任务仅按需读取对应的 1 个子模块规范，不一次性全量加载：

| 用户意图 / 触发话术 | 读取子模块规范 | 配套核心脚本 |
|---|---|---|
| 初始化工作区、搭建或归档企业六大库（品牌/货盘产品/穿衣人群/爆款与失败案例/SOP方法/老板判断库） | `references/modules/01_企业六大知识库.md` + `references/01_六大库蓝图.md` | `scripts/init_workspace.py`, `scripts/ingest_text.py` |
| 搭建经营数据底座（6 张表）、导入 ERP/抖店/淘宝/小红书报表或口语播报日销 | `references/modules/02_服装经营数据底座与管道.md` + `references/02_数据底座与管道.md` | `scripts/import_table.py`, `scripts/ingest_text.py` |
| 刷新或生成离线自包含 6 板块 CEO 经营驾驶舱 HTML（支持双击查看与打印 PDF） | `references/modules/03_CEO六大看板生成.md` + `references/03_驾驶舱看板规范.md` | `scripts/compute_metrics.py`, `scripts/build_dashboard.py` |
| 生成经营日报/周报、销售额/退货率/ROAS 异常归因（人货场框架）、上新或大促复盘 | `references/modules/04_日报周报归因与复盘.md` + `references/04_分析输出结构.md` | `scripts/compute_metrics.py` |
| 配置每日/每周定时经营简报、设置退货率/动销/投产比/库存售罄异常阈值预警 | `references/modules/05_定时简报与异常预警.md` | `scripts/check_workspace.py`, `scripts/goals_context.py` |
| 带企业上下文随问随答（如“这批冬装要不要追单？”“哪个渠道拖了毛利？”） | `references/modules/06_CEO经营参谋问答.md` + `references/05_企业档案与上下文协议.md` | `scripts/check_workspace.py` |

## 服装企业专属数据口径提醒

1. **必须区分拍下 GMV、发货额与退后净实收**：服装高退货率场景下，禁止把含未退货订单的拍下 GMV 直接当净收入或利润；退货未成熟期（如近 7–15 天订单）须显式标注“未完全过退货期”。
2. **商品表必看款/色/码与波段**：核心关注单款动销率、累计售罄率、退货率、断码率、可售天数与毛利额，区分「正季追单款 / 试错测款 / 临期清仓款」。
3. **内容与投放归因不重复相加**：短视频/图文挂车、直播间引导与自然搜索订单分开核算，广告消耗缺失时不编造 ROAS。
4. **老板拍板底线**：所有计算必须经 `scripts/compute_metrics.py` 由 Python 精确算出，禁止心算或编数；缺数据时明确标注“未知/缺失”。

## 完整文件清单

- **脚本（`scripts/`）**：`_common.py`、`init_workspace.py`、`import_table.py`、`ingest_text.py`、`compute_metrics.py`、`build_dashboard.py`、`check_workspace.py`、`goals_context.py`、`make_demo_data.py`
- **子模块规范（`references/modules/`）**：`01_企业六大知识库.md` ~ `06_CEO经营参谋问答.md`
- **底层设计规范（`references/`）**：`00_经营体系与看板映射.md` ~ `08_目标与周会更新机制.md`
- **空白模板（`assets/`）**：`企业档案模板.md`、`导航台模板.md`、`日报播报格式.md`、`复盘模板.md`
