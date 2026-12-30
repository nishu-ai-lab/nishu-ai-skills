---
name: yiming-media-sort-showcase
description: >-
  复刻并升级爆款“AI 看图整理相册并生成卡片飞入动画”工作流：全程采用自然口语分轮引导对话，不让用户背命令或填问卷；
  后台只读扫描本地图片与视频、自动哈希查重与画面模糊度检测、生成带编号的联系表拼图供多模态 Agent 真正查看画面内容，
  与用户商量敲定 12–18 个简体中文分类文件夹后，渲染单文件高颜值交互式「卡片从中央乱堆飞入文件夹」HTML 展示页
  （支持重播、调速、纯净录屏模式与文件夹明细抽屉）。严守“先分再移、零删除、100% 一键撤回”安全红线。
  用于“帮我整理相册图片和视频”“按内容分类照片和视频并做展示动画”“整理下载目录里的图和视频”“复刻整理照片动画”等任务。
---

# 相册图片与视频智能视觉整理 + 卡片飞入动画展示（`yiming-media-sort-showcase`）

收到用户需求后，**直接按自然对话开始引导，不要复述规则，不要先甩命令行或长问卷**。详细四轮对话节奏、跳过条件与话术范例见 [references/guided-dialogue.md](./references/guided-dialogue.md)。

## 默认引导对话节奏（前台说人话，后台跑脚本）

1. **第一轮 · 问清目录与大致用途**（若用户首轮已给出文件夹路径，直接跳过这一轮开扫）：只问一句话——要整理哪个文件夹、偏日常相册还是工作素材，同时明确承诺“先只读看图、零删除、绝不擅自移动”。
2. **第二轮 · 报真实家底 + 商量中文分类**：后台完成 `scan` 和抽样 `contact-sheet` 并真正看图后，用大白话报出照片数、视频数、重复数和偏模糊数，列出建议的 12–18 个简体中文文件夹，问用户有没有要合并、拆细或单建的主题夹。
3. **第三轮 · 交付卡片飞入动画展示页**：全量视觉打标并渲染 `整理相册动画.html`，提醒可调速、点文件夹抽查缩略图，以及右上角「🎥 录屏展示模式」适合直接拍成社媒展示视频；然后停下等用户看过后决定“只看动画”还是“确认移动”。
4. **第四轮 · 确认后安全归档 + 留好撤回后路**：用户明确说“确认移动”后，先静默预演再安全归档，汇报成果并告知随时说一句“撤回刚才的整理”就能 100% 退回原位。

---

## 五条不可逾越的底线

1. **看画面内容，不只猜文件名**：通过自动生成的带编号缩略图联系表，让多模态 Agent 真正查看照片画面与视频关键帧后再分类，**严禁只凭文件名、日期或后缀硬猜**。
2. **动态中文分类，宁待查不误分**：根据当前目录真实内容动态设计 **12–18 个简体中文文件夹**；完全重复副本进「重复文件」（原件留在主分类），明显模糊或极小低质图进「模糊与低质」，拿不准的一律进「待确认」。
3. **先看动画展示，再决定要不要移动**：默认全程只读，先交付单文件自包含、离线可双击打开的 **`整理相册动画.html`**，支持卡片从中央乱堆逐张飞入文件夹的丝滑动画、实时计数器跳动、纯净录屏展示模式与文件夹抽屉检查。
4. **零删除、防覆盖、100% 可撤回**：仅在用户明确批准后才执行 `apply` 移动文件；同名自动加 `_1`、`_2` 后缀绝不覆盖；自动写入 `_move_manifest.json`，随时一条命令 `undo` 原样还原全部文件。
5. **跨平台零第三方 Python 依赖**：核心脚本仅用 Python 3 标准库；缩略图与视频抽帧自动优先调用 macOS 原生 `sips` / `qlmanage`，无则自动回退 `ffmpeg`。

---

## 标准 6 步工作流

主脚本：`<skill-dir>/scripts/media_organizer.py`

### 第 1 步：只读扫描、查重与模糊度初筛（`scan`）
```bash
python3 -B "<skill-dir>/scripts/media_organizer.py" scan \
  --roots "/path/to/CameraRoll" \
  --work-dir "./media_sort_preview"
```
- 递归扫描图片（`jpg/jpeg/png/heic/heif/webp/gif/bmp/tiff/raw/dng` 等）与视频（`mp4/mov/m4v/mkv/webm/avi` 等），自动跳过符号链接与系统/代码/相册包目录（`Library`、`node_modules`、`.git`、`*.photoslibrary`、`*.app` 等）。
- 自动完成两阶段 SHA-256 精确查重、视频时长探测、缩略图缓存及**画面锐度（拉普拉斯方差）计算**，生成 `inventory.json`，**绝不触碰任何原文件**。

### 第 2 步：生成带编号联系表拼图，让 Agent 真正看图（`contact-sheet`）
```bash
# 先抽样最多 150 张（默认每张拼图 4x4=16 格）用于观察相册全貌并设计分类目录
python3 -B "<skill-dir>/scripts/media_organizer.py" contact-sheet \
  --inventory "./media_sort_preview/inventory.json" \
  --out-dir "./media_sort_preview/sheets_sample" \
  --sample 150

# 分类体系敲定后，按需把全量未重复素材分批拼成联系表供 Agent 逐批看图打标
python3 -B "<skill-dir>/scripts/media_organizer.py" contact-sheet \
  --inventory "./media_sort_preview/inventory.json" \
  --out-dir "./media_sort_preview/sheets_all"
```
- Agent 使用读图能力依次打开联系表图片，根据每格左上角的 `#0001` 编号识别真实拍摄内容（视频格会带 `🎬` 标识与抽帧画面）。

### 第 3 步：动态设计 12–18 个简体中文文件夹并输出视觉分类映射
- 不要机械照搬固定目录，按实际看到的画面设计最贴合本批素材的 **12–18 个简体中文文件夹**（参考分类词表与分组规范见 [references/taxonomy-and-rules.md](./references/taxonomy-and-rules.md)）。
- 写出 `labels.json`（包含自定义 `categories` 数组与 `assignments` 映射：`{"#0001": "美食与咖啡", "#0002": "人物讲话", ...}`）。任何不确定的编号直接归入 `待确认`。

### 第 4 步：合并分类规划并生成卡片飞入动画展示页（`plan` + `render`）
```bash
# 生成最终分类计划（classification_plan.json）与动画数据（animation_data.json）
python3 -B "<skill-dir>/scripts/media_organizer.py" plan \
  --inventory "./media_sort_preview/inventory.json" \
  --labels "./media_sort_preview/labels.json" \
  --target-dir "/path/to/已整理相册" \
  --out-dir "./media_sort_preview"

# 渲染单文件可离线双击打开的高颜值动画展示页
python3 -B "<skill-dir>/scripts/media_organizer.py" render \
  --data "./media_sort_preview/animation_data.json" \
  --output "./media_sort_preview/整理相册动画.html" \
  --title "整理我的相册"
```
- 交付给用户直接打开 `整理相册动画.html` 预览：
  - 支持 **0.5x / 1x / 2x / 4x 调速、暂停、重播**；
  - 支持点击右上角 **「录屏展示模式」**，隐藏操作栏保留居中纯净动画画布，方便直接录屏发社媒展示；
  - 点击任意文件夹卡片可展开详情抽屉，核对每张真实缩略图、原文件路径及大小。

### 第 5 步：仅在用户明确确认后，预演并执行安全移动（`apply`）
```bash
# 先 dry-run 预演，确认无冲突、无缺失
python3 -B "<skill-dir>/scripts/media_organizer.py" apply \
  --plan "./media_sort_preview/classification_plan.json" \
  --dry-run

# 用户明确点头后正式移动（绝不删除任何文件，自动生成 _move_manifest.json）
python3 -B "<skill-dir>/scripts/media_organizer.py" apply \
  --plan "./media_sort_preview/classification_plan.json"
```

### 第 6 步：随时 100% 一键撤回（`undo`）
```bash
python3 -B "<skill-dir>/scripts/media_organizer.py" undo \
  --manifest "/path/to/已整理相册/_move_manifest.json"
```
- 逆序把全部已移动文件恢复到原始路径，并安全清理本次新建的空分类目录。

---

## 执行纪律

- **未获用户明确确认前，严禁运行 `apply` 移动原文件**；默认只做到生成 `整理相册动画.html` 给用户审阅。
- **严禁删除任何原始照片或视频**；重复与模糊文件一律移入对应审查文件夹，由用户事后自行处置。
- 所有扫描中间文件、缩略图缓存与展示页均写入 `--work-dir` 指定的外部临时/输出目录，**绝不写入技能目录或提交到代码仓库**。
- 若用户只想录屏做展示，停在动画预览页即可，不要催促执行移动。
