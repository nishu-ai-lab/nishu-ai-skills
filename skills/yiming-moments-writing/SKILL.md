---
name: yiming-moments-writing
description: >-
  面向老板、创始人与实战派创作者的朋友圈内容创作与成稿质检技能（兼容 Codex / Claude Code / Antigravity / WorkBuddy）。
  基于用户授权的真实素材、个人风格档案与历史表达习惯，自主选题并输出去 AI 味、可直接复制的第一人称朋友圈草稿与配图方案；
  内置纯本地 Python 脚本（moments_kit.py），完成无 Markdown 残留/去 AI 套话/隐私脱敏/已撤回案例拦截/黄金配图格数（1/2/3/4/6/9）机械质检，
  以及发布后原稿与改稿差异学习（生成待确认偏好建议）和防撞题台账管理。
  仅准备草稿与配图清单，严禁自动发布。用于“写条朋友圈”“润色朋友圈”“从这段素材提炼朋友圈”“检查朋友圈有没有 AI 味”“对照我改后的朋友圈学我的风格”等任务。
---

# 朋友圈内容创作与成稿质检（企业实战版）

本技能坚持「**真事实、真视角、无 AI 味、可核验、不自动外发**」五条底线：Agent 负责素材梳理、切口判断与语感打磨，内置零依赖本地脚本 `scripts/moments_kit.py` 负责去 AI 味红牌拦截、隐私脱敏、配图格数校验、防撞题查重与改稿偏好复盘。

## 四步闭环工作流

### 第 1 步：素材溯源与事实边界核验
- 优先使用用户本轮提供的素材或明确授权的本地记录（笔记、会议/语音转写稿、照片说明、已授权的历史朋友圈或本地微信知识库）。
- **四类信息严格切分**：`已核实事实`、`个人判断/观点`、`未证实推测`、`已撤回/禁提案例`。已撤回或未授权案例严禁入稿。
- **时间口径锁死**：以**事件真实发生时间**为准，不把文件导入或整理时间当成发生时间；“昨天/前天”按预计发布日期推算，拿不准就写具体日期或省略。
- **风格学习边界**：只有读到足量本人历史朋友圈或外部 `style_profile.json` 时，才按个人风格写作；历史不可得时，写克制自然的中文，**绝不宣称已学会个人风格**。
- 详细素材对接与隐私脱敏规则见 [references/source-and-privacy-rules.md](./references/source-and-privacy-rules.md)。

### 第 2 步：选定骨架与写作（单条直出或同材多切口）
- 根据目的选择对应结构（完整骨架、开头/结尾节奏与正反范例见 [references/style-and-structures.md](./references/style-and-structures.md)）：
  - **生活记录 / 感悟**：真实场景切入（时间/人/具体细节）→ 真实感受或反差，避免强拔高度。
  - **方法 / 实操干货**：问题场景 → 具体做法/踩坑数字 → 适用边界，让同行看得懂、用得上。
  - **信任型营销**：目标人群具体痛点 → 真实案例与解决思路 → 自然落到产品或服务，绝不虚构战绩与承诺效果。
  - **热点观点**：先核实一手事实 → 提出真实分歧与反例 → 落到读者真正关心的影响与判断，不替用户虚构立场。
- 用户要求“多给几个角度”或连写多条时，先用脚本检查近 30 天台账防撞题，再输出结构与视角完全不重复的版本（如「实操复盘版」与「犀利观点版」）。
- **正文与内部注释物理隔离**：交付给用户复制的朋友圈正文必须是纯文本，**严禁**出现 `**加粗**`、`###`、来源标注、内部流程状态或 `[待填]` 占位符。

### 第 3 步：配图匹配与真实性底线
- 张数严格遵守微信视觉黄金格数：**`0、1、2、3、4、6、9` 张**，默认拦截尴尬的 `5、7、8` 张。
- 优先级：**用户授权相册中的真实原图 > 合理说明来源的公开参考图 > 明确标注为示意的 AI 绘图**；网络图与 AI 图绝不可冒充真实现场。
- 找不到或读不到图片时如实说明，绝不用不相关的旧图凑数。

### 第 4 步：交付前机械质检 & 发布后改稿学习
- **交付前必须跑一遍质检脚本**：用 `scripts/moments_kit.py lint` 拦截 Markdown 残留、高频 AI 套话、未脱敏手机号/邮箱/密钥/本地路径、已撤回禁提词及不合规配图张数。
- **发布后复盘闭环**：当用户提供“我最后是这样发的”实际发布稿时，运行 `diff-style` 对比原草稿与发布稿，提炼删词倾向、篇幅习惯和句式偏好，输出**待确认的风格更新建议**；**只有用户明确同意后**，才更新用户外部工作目录下的 `style_profile.json`。

## 核心命令（零第三方依赖）

主脚本：`<skill-dir>/scripts/moments_kit.py`

> **数据隔离红线**：所有个人风格档案与发文台账一律保存在用户自己的工作目录（例如 `./moments_workspace/`），**严禁写入技能目录或提交到公开 Git 仓库**。

```bash
# 1) 初始化个人风格档案模板（写入用户外部工作目录）
python3 -B "<skill-dir>/scripts/moments_kit.py" init-profile \
  --workspace ./moments_workspace

# 2) 成稿 7 维机械质检（退出码 0 = 通过，2 = 命中硬红线需修改）
python3 -B "<skill-dir>/scripts/moments_kit.py" lint \
  --file ./moments_workspace/draft.txt \
  --profile ./moments_workspace/style_profile.json \
  --image-count 4

# 3) 校验真实配图文件是否存在 + 格数合规
python3 -B "<skill-dir>/scripts/moments_kit.py" lint \
  --file ./moments_workspace/draft.txt \
  --images /path/to/p1.jpg /path/to/p2.jpg /path/to/p3.jpg /path/to/p4.jpg

# 4) 登记草稿/已发台账，并与近 30 天记录做防撞题检测
python3 -B "<skill-dir>/scripts/moments_kit.py" archive \
  --workspace ./moments_workspace \
  --file ./moments_workspace/draft.txt \
  --topic "AI 落地踩坑复盘" \
  --category method \
  --event-date 2026-12-30 \
  --status draft

python3 -B "<skill-dir>/scripts/moments_kit.py" recent \
  --workspace ./moments_workspace \
  --days 30 \
  --check-file ./moments_workspace/new_draft.txt

# 5) 发布后对比“原草稿 vs 实际发布稿”，生成待确认的个人风格偏好建议
python3 -B "<skill-dir>/scripts/moments_kit.py" diff-style \
  --draft ./moments_workspace/draft.txt \
  --published ./moments_workspace/published.txt \
  --profile ./moments_workspace/style_profile.json
```

## 交付格式约定

向用户交付时，严格分成两块：
1. **可直接复制的正文**（单独成块，纯文本、零 Markdown 符号、零内部注释）；
2. **附注说明（正文之外）**：注明素材来源与时间核对、配图清单（张数/真实性标注）、质检脚本结果，以及若存在信息缺口或待确认细节需由本人拍板的项。

## 执行纪律

- 只交付草稿和配图方案，**绝不调用任何自动发圈或对外发送动作**。
- `lint` 报硬红线（Markdown 残留、隐私信息、已撤回案例、非法配图格数、占位符）时必须先修干净再交付。
- `diff-style` 产出的偏好建议一律标为「待你确认」，未经用户点头不得静默写入长期风格档案。
