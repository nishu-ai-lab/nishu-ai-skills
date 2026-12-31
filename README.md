# nishu-ai-skills

一套面向 **服装企业 AI 增长与经营系统**、**AI 商业视觉生产**、**社媒爆款内容复刻**、**音视频无损处理** 与 **桌面效率自动化** 的 **Agent Skills** 源码开放合集（全系列统一 `yiming-*` 前缀，共 **17 个技能**；**个人学习免费，公司/团队使用及商用须获版权方书面授权**），兼容 Codex、Claude Code、Antigravity、Cursor、WorkBuddy 等支持 `SKILL.md` 规范的 AI 编程与创作助手。

每个技能都可以**独立安装、按需调用**：既支持纯对话 / 纯提示词零依赖使用，也内置了经过真实产线验证的本地校验、经营测算与自动化脚本。

---

## 收录技能（共 17 个 `yiming-*` 技能）

### 一、服装企业 AI 增长与经营体系（8 个技能）

| 技能目录 | 核心能力 | 适用场景 | 依赖说明 |
| :--- | :--- | :--- | :--- |
| [`yiming-growth-discovery`](skills/yiming-growth-discovery/SKILL.md) | **服装外部增量机会发现（增强总技能 · 14 模块）**：涵盖数据清洗（S1）、差评/买前问答/社媒情绪/竞争地图/搜索趋势/跨品类身份/06A V2.0 双引擎取证、四入口机会地图汇总（S2）、跨源评审（08）、14 天验证卡挑刺（S3）与总入口路由（09） | 服装品牌上新前找外部增量机会、差评供给缺口挖掘、跨品类破圈人群探索与最小验证 | 纯提示词模式零依赖；内置 `scene_share.py` 仅需 Python 3 标准库 |
| [`yiming-ceo-cockpit`](skills/yiming-ceo-cockpit/SKILL.md) | **服装企业知识库与 CEO 经营驾驶舱（原 7 合 1 一体化技能）**：集企业六大知识库、经营数据底座与自动流入管道、离线自包含 6 板块 HTML 驾驶舱、日报/周报/人货场归因复盘、定时简报异常预警与 CEO 随问随答参谋于一体 | 服装企业搭建 AI 知识库、导入 ERP/平台销售与货盘表、自动刷新离线老板看板、日常经营问答 | 零第三方依赖；9 个内置 Python 脚本仅需 Python 3.8+ 标准库，HTML 看板离线双击即开 |
| [`yiming-judge-growth`](skills/yiming-judge-growth/SKILL.md) | **服装经营增长判断总控**：调度商品、内容、组织三账，核算退货成熟度与库存约束下的业绩可达区间与目标缺口，输出 1–3 个优先动作经营决策卡（含 30 天聚焦与月度目标桥接模板） | 服装月度/换季目标拆解、经营复盘、预算与资源取舍、老板拍板决策卡 | 纯对话可用；内置 `forecast_bridge.py` 测算桥接脚本仅需 Python 3 标准库 |
| [`yiming-judge-products`](skills/yiming-judge-products/SKILL.md) | **服装商品与货盘经营判断**：按款/色/码结构核验动销率、售罄率、断码率、退货率与净实收及毛利质量，输出主力款「放大追单 / 修复优化 / 限时清仓 / 止损停推」判断 | 服装商品账复盘、主力款筛选、追单翻单评估与过季临期清仓决策 | 零依赖，直接上传服装商品/库存/销售报表即可分析 |
| [`yiming-judge-content`](skills/yiming-judge-content/SKILL.md) | **服装内容与渠道经营判断**：连接服装单款成交与图文/短视频/直播内容、投流效率、上身视觉卖点，按样本与复测轮次判定内容可复制级别，拒绝只看点赞不看实收 | 服装内容复盘、渠道账诊断、投流 ROAS 核验与爆款内容复用筛选 | 零依赖，直接上传笔记/短视频/成交/消耗报表即可分析 |
| [`yiming-judge-organization`](skills/yiming-judge-organization/SKILL.md) | **服装组织与资源配置判断**：围绕选款企划、视觉拍摄、内容剪辑、投放、客服与供应链翻单排查岗位产能与授权瓶颈，按当前生效规则核验绩效，不盲目建议招聘 | 服装团队人力配置、执行协作卡点排查与岗位量化绩效核验 | 零依赖，结合经营优先动作与岗位/任务数据使用 |
| [`yiming-content-studio`](skills/yiming-content-studio/SKILL.md) | **服装社媒内容洞察与爆款生产（9 模块）**：包含竞品爆款因子分析、**翼明自有服装七阶段消费者决策路径**（`Match → Stop & Click → Self-Relevance → Trust → Outcome Value → Risk Reversal → Action` + O/I/R 证据分层）、长尾词洞察、爆款词库与 5 套穿搭框架、品牌提示词生成器、封面四维与视觉母版、种草视频拉片 SOP、服装 AI 真实随拍生图与 48h/周报/仪表盘运营三件套 | 服装小红书/抖音爆款拆解、单视频七阶段诊断、内容元素中台搭建、图文/视频批产与投放周报 | 零依赖纯提示词与 SOP 模块，适配任意主流多模态 Agent |
| [`yiming-ceo-strategy`](skills/yiming-ceo-strategy/SKILL.md) | **服装老板高阶战略与复盘指令集（5 模块）**：反推原点穿衣人群与激增生活方式身份/确定性情绪看板、超越竞品爆文与 6 类搜索页承接矩阵、杠杆战略与胜负手 CEO 参谋、换季增长重做查账与机会地图 SOP、AI 时代服装团队成长月度复盘 | 服装创始人战略聚焦、人群破圈、搜索页矩阵布局、换季查账与月度团队成长 1v1 复盘 | 零依赖纯高阶战略与管理复盘模块，已全面参数化 |

### 二、AI 商业视觉、内容创作与桌面效率（9 个技能）

| 技能目录 | 核心能力 | 适用场景 | 依赖说明 |
| :--- | :--- | :--- | :--- |
| [`yiming-commercial-face-three-view`](skills/yiming-commercial-face-three-view/SKILL.md) | **商业时尚模特人脸三视图**：中文自然选角问答、12 类原创防撞脸矩阵、多图分部位借鉴、按版本定向修脸、35°–40° 双锚派生侧脸、1:1 毛孔微距对照与 16:9 双眼齐平三联拼图 | AI 商业模特建档、锁脸换装/生视频母图制作、皮肤真实感与骨相返修 | 选角与提示词零依赖；本地预检、转角测算与拼图脚本需 macOS（Apple Vision / Swift）+ Python/`uv`；批产脚本可选接 LibTV CLI |
| [`yiming-cover-scene-extractor`](skills/yiming-cover-scene-extractor/SKILL.md) | **爆款封面图纯净空场景提取**：以「高还原四段式精拆」为核心，彻底清除人物、随身私物、主投影、接触暗晕、亮衣色溢、镜面/玻璃倒影、路人与花字水印，1:1 保留构图占比与光影 | 社媒爆款封面抠空景、下游换装/OOTD 场景底图复刻、大遮挡两步渐进清理 | 纯提示词模式零依赖（含中英双语模板与 6 套实战范例，适配任意图像编辑模型）；可选通过 `extract_scene.py` 接入 LibTV CLI 一键出图 |
| [`yiming-ecommerce-image-suite`](skills/yiming-ecommerce-image-suite/SKILL.md) | **国内五平台电商全套出图与后处理工作台（11 场景一体化 · 模型无关）**：面向淘宝/天猫、小红书店铺、抖音小店、快手小店、微信小店（视频号），覆盖整套图总调度、纯白底主图、3:4 竖版主图、多角度套图、卖点信息图、尺码规格图、五平台 750 详情长图切片与控体积、生活场景图、模特试穿、批量换底换色、大促 Banner 与小红书封面 | 国内五大店铺新品整套上架图规划与出图、白底主图合规修复、分平台 750 宽详情长图切片与体积压缩、多平台尺寸裁切与整目录批量换底 | 不预设也不绑定任何多模态生图模型（优先用当前环境或用户指定工具，无工具交付提示词）；内置 5 个本地 Python 后处理与批处理调度脚本（依赖 `Pillow`、`numpy`） |
| [`yiming-png-lossless-copy`](skills/yiming-png-lossless-copy/SKILL.md) | **原画质副本 2.0（图片元数据与隐形标识检查/清理）**：本地离线检查 PNG、APNG、JPEG、WebP、HEIC 的来源、C2PA 凭证与 AIGC 字段，并按需批量无损清理元数据另存原画质副本，逐帧核验像素、色彩与方向 | 图片来源/内容凭证核验、清理 EXIF/XMP/IPTC/C2PA/AIGC 等元数据并保留原始画面压缩数据、跨渠道下载图差异对比 | 全程本地离线运行，不上传外网；需 Python 3.11+（`uv`）、FFmpeg、Perl/ExifTool（内置 `setup.sh` 一键装配独立环境） |
| [`yiming-video-clean`](skills/yiming-video-clean/SKILL.md) | **短视频元数据与编码指纹无损清洗**：本地流式体检并零重编码清除 MP4/MOV/M4V 中的 C2PA、XMP、AIGC 隐形字段、编码器指纹（Lavf / Lavc / x264 / x265 / ffmpeg）与 H.264/HEVC SEI 单元，支持自动复检与逐帧解码 MD5 核验 | AI 短视频成片发布前体检、无损清除隐形标识与编码器指纹、整目录批量清洗 | 纯本地离线、零第三方 Python 包依赖；仅需 Python 3 与 `ffmpeg` / `ffprobe` |
| [`yiming-video-to-live-photo`](skills/yiming-video-to-live-photo/SKILL.md) | **双格式视频转实况图**：将本地 MP4/MOV/M4V 一键转为苹果原生实况图（可 AirDrop 进 iPhone 相册的 `.pvt` 包 + 配对 JPG/MOV）与安卓/通用单文件动态 JPG（`*_MP.jpg`），支持小红书单视频/二宫格/三连/四宫格实况拼图、倍速裁切、自定义封面与逐字节校验 | 视频转 iPhone / 安卓实况图、小红书 3:4 多图实况拼图、微信 3 秒实况图、整目录批转 | 纯本地离线、零第三方 Python 包依赖；需 Python 3、`ffmpeg` / `ffprobe`、`node` 及 macOS `swiftc`（生成苹果 `.pvt` 格式时自动编译） |
| [`yiming-moments-writing`](skills/yiming-moments-writing/SKILL.md) | **朋友圈内容创作与成稿质检**：面向实战派创作者与创始人的第一人称朋友圈草稿工作流，覆盖生活感悟/干货/信任型营销/热点观点四大骨架，内置 7 维机械质检脚本（拦截 Markdown 残留、高频 AI 套话、未脱敏隐私、已撤回案例与 5/7/8 张缺角配图）、近 30 天防撞题台账与发布后改稿风格学习 | 老板/创作者日常发圈草稿、去 AI 味体检、隐私脱敏核验、发布后改稿偏好复盘（仅准备草稿，不自动发圈） | 纯本地离线、零第三方 Python 包依赖；仅需 Python 3（所有个人风格档案与发文台账保存在外部工作目录，不写入技能目录） |
| [`yiming-wb-daily-checkin`](skills/yiming-wb-daily-checkin/SKILL.md) | **WorkBuddy 每日自动签到（可核验版）**：经本机已登录 WorkBuddy 的本地 IPC 通道幂等查询与领取每日签到积分，内置全链路环境体检（`doctor`）、近 7 天真实签到台账核验（`history`）、接口改路径只读日志探测，以及支持电脑休眠唤醒补签的 macOS 原生定时任务（先预览再授权安装） | WorkBuddy macOS 桌面端每日自动打卡领积分、7 天漏签核验、接口异常自定位 | 纯本地运行、零第三方 Python 包依赖；仅支持 macOS 且需已安装登录 WorkBuddy 桌面端 |
| [`yiming-media-sort-showcase`](skills/yiming-media-sort-showcase/SKILL.md) | **相册图片与视频智能视觉整理 + 卡片飞入动画展示**：支持四轮自然中文引导对话（小白无需记命令），只读扫描图片与视频、SHA-256 精确查重、拉普拉斯模糊度初筛、自动拼 4×4 编号联系表供多模态 Agent 真正看画面内容、与用户商量敲定 12–18 个简体中文文件夹，并生成单文件高颜值交互式「卡片从中央乱堆飞入文件夹」HTML 展示页（含纯净录屏模式、文件夹抽屉与 100% 一键撤回移动） | 整理个人相册/下载目录的图片与视频、制作高颜值 AI 整理动画展示页、去重查糊与零删除安全归档 | 纯本地离线、零第三方 Python 包依赖；需 Python 3 与 `ffmpeg`/`ffprobe`（macOS 优先使用原生 `sips`/`qlmanage`） |

> **说明**：`yiming-png-lossless-copy` 与 `yiming-video-clean` 清理的是图片与视频文件内部的元数据、隐形内容凭证（C2PA / AIGC）及编码器指纹，严格保留原始像素/音画流，**不会**修改画面上肉眼可见的文字或角标水印；如需清除图片画面中的可见人物与文字水印，请搭配 `yiming-cover-scene-extractor` 使用。

---

## 快速安装

### 方式一：使用 `skills` CLI 安装（推荐）

```bash
# 安装本仓库全部 17 个技能
npx skills add nishu-ai-lab/nishu-ai-skills

# 按需安装【服装企业 AI 增长与经营体系】技能
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-growth-discovery
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-ceo-cockpit
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-judge-growth
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-judge-products
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-judge-content
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-judge-organization
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-content-studio
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-ceo-strategy

# 按需安装【商业视觉、内容创作与桌面效率】技能
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-commercial-face-three-view
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-cover-scene-extractor
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-ecommerce-image-suite
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-png-lossless-copy
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-video-clean
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-video-to-live-photo
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-moments-writing
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-wb-daily-checkin
npx skills add nishu-ai-lab/nishu-ai-skills --skill yiming-media-sort-showcase
```

### 方式二：手动克隆并链接到你的 Agent 技能目录

```bash
git clone https://github.com/nishu-ai-lab/nishu-ai-skills.git
cd nishu-ai-skills

# 按你使用的工具选择对应技能目录（可软链接或直接复制）：
# Codex:        ~/.codex/skills/
# Claude Code:  ~/.claude/skills/
# Antigravity:  ~/.gemini/config/skills/
# 通用标准目录: ~/.agents/skills/

mkdir -p ~/.agents/skills
cp -R skills/* ~/.agents/skills/
```

---

## 各技能快速上手

### 1. `yiming-commercial-face-three-view` — 商业模特人脸三视图

- **纯对话 / 提示词模式**：直接告诉 Agent“帮我选一个轻熟极简风女装模特脸”或附上参考图说明要借鉴哪张图的骨相与眉眼，Agent 会先按自然问答拆解选角卡，再输出物理摄影前缀锁定的提示词。
- **本地只读预检与微距核验（macOS）**：
  ```bash
  uv run skills/yiming-commercial-face-three-view/scripts/run_three_view.py preflight /path/to/photo.png
  ```
- 详见 [skills/yiming-commercial-face-three-view/SKILL.md](skills/yiming-commercial-face-three-view/SKILL.md)。

### 2. `yiming-cover-scene-extractor` — 爆款封面图扒空场景

- **纯提示词模式**：把封面图发给 Agent，说“用 `yiming-cover-scene-extractor` 把这张封面图背景扒干净，给我提示词”，即可获得做完 5 项读图排查后的四段式精拆提示词（支持中英文）。
- **可选 LibTV CLI 一键出图**：
  ```bash
  # 可选：多账号环境下锁定预期账号 ID，防误扣其他账号
  export LIBTV_EXPECTED_ACCOUNT_ID="your_account_id"

  python3 skills/yiming-cover-scene-extractor/scripts/extract_scene.py \
    --image /path/to/cover.jpg \
    --prompt-file /path/to/scene_prompt.txt \
    --out-dir ./output \
    --name cover01_clean_bg
  ```
- 详见 [skills/yiming-cover-scene-extractor/SKILL.md](skills/yiming-cover-scene-extractor/SKILL.md) 与 [6 套实战提示词范例](skills/yiming-cover-scene-extractor/references/prompt-templates.md)。

### 3. `yiming-png-lossless-copy` — 原画质无损去图片元数据 / 查凭证

- **首次安装独立本地运行环境**（仅安装阶段联网下载依赖，运行全程离线）：
  ```bash
  bash skills/yiming-png-lossless-copy/scripts/setup.sh
  ```
- **仅检查图片属性、C2PA 与 AIGC 字段**：
  ```bash
  python3 -B skills/yiming-png-lossless-copy/scripts/png_copy.py /path/to/image.png
  ```
- **批量另存原画质副本并生成中文核验报告**：
  ```bash
  python3 -B skills/yiming-png-lossless-copy/scripts/png_copy.py \
    --out ./output/images \
    --report-dir ./output/report \
    /path/to/input_folder
  ```
- 详见 [skills/yiming-png-lossless-copy/SKILL.md](skills/yiming-png-lossless-copy/SKILL.md)。

### 4. `yiming-video-clean` — 短视频无损清元数据与编码指纹

- **体检短视频是否存在 C2PA / AIGC / 编码器指纹 / SEI**：
  ```bash
  python3 -B skills/yiming-video-clean/scripts/video_clean.py --check /path/to/video.mp4
  ```
- **无损清洗并做逐帧解码 + 音频 MD5 一致性校验**：
  ```bash
  python3 -B skills/yiming-video-clean/scripts/video_clean.py --verify-md5 /path/to/video.mp4
  ```
- 详见 [skills/yiming-video-clean/SKILL.md](skills/yiming-video-clean/SKILL.md)。

### 5. `yiming-video-to-live-photo` — 双格式视频转实况图 & 小红书拼图

- **单视频或整目录转双格式实况图（苹果 `.pvt` + 通用单文件 `*_MP.jpg`）**：
  ```bash
  python3 -B skills/yiming-video-to-live-photo/scripts/video2live.py convert \
    /path/to/video.mp4 \
    -o ./output \
    --format both \
    --preset xhs
  ```
- **多视频合成小红书 3:4 实况拼图（1–4 条）**：
  ```bash
  python3 -B skills/yiming-video-to-live-photo/scripts/video2live.py collage \
    /path/to/v1.mp4 /path/to/v2.mp4 /path/to/v3.mp4 \
    -o ./output \
    --layout auto \
    --preset xhs \
    --format both
  ```
- 详见 [skills/yiming-video-to-live-photo/SKILL.md](skills/yiming-video-to-live-photo/SKILL.md)。

### 6. `yiming-moments-writing` — 朋友圈内容创作与成稿质检

- **初始化个人风格档案（存于外部工作目录，不写入仓库）**：
  ```bash
  python3 -B skills/yiming-moments-writing/scripts/moments_kit.py init-profile \
    --workspace ./moments_workspace
  ```
- **交付前 7 维机械质检（拦截 Markdown 残留、AI 套话、敏感信息、已撤回案例与 5/7/8 张缺角配图）**：
  ```bash
  python3 -B skills/yiming-moments-writing/scripts/moments_kit.py lint \
    --file ./moments_workspace/draft.txt \
    --profile ./moments_workspace/style_profile.json \
    --image-count 4
  ```
- **发布后对比“原草稿 vs 实际发布稿”，生成待确认偏好建议**：
  ```bash
  python3 -B skills/yiming-moments-writing/scripts/moments_kit.py diff-style \
    --draft ./moments_workspace/draft.txt \
    --published ./moments_workspace/published.txt
  ```
- 详见 [skills/yiming-moments-writing/SKILL.md](skills/yiming-moments-writing/SKILL.md) 与 [四大内容骨架与去 AI 味对照](skills/yiming-moments-writing/references/style-and-structures.md)。

### 7. `yiming-wb-daily-checkin` — WorkBuddy 每日自动签到（可核验版）

- **全链路环境体检与只读查状态**：
  ```bash
  python3 -B skills/yiming-wb-daily-checkin/scripts/wb_checkin.py doctor --pretty
  python3 -B skills/yiming-wb-daily-checkin/scripts/wb_checkin.py status
  ```
- **幂等签到并查近 7 天真实到账台账**：
  ```bash
  python3 -B skills/yiming-wb-daily-checkin/scripts/wb_checkin.py
  python3 -B skills/yiming-wb-daily-checkin/scripts/wb_checkin.py history --days 7 --pretty
  ```
- **预览并按需安装 macOS 休眠补签定时任务**：
  ```bash
  python3 -B skills/yiming-wb-daily-checkin/scripts/wb_checkin.py schedule preview --hour 9 --minute 5
  python3 -B skills/yiming-wb-daily-checkin/scripts/wb_checkin.py schedule install --hour 9 --minute 5
  ```
- 详见 [skills/yiming-wb-daily-checkin/SKILL.md](skills/yiming-wb-daily-checkin/SKILL.md)。

### 8. `yiming-media-sort-showcase` — 相册图片与视频智能视觉整理 & 卡片飞入展示

- **自然对话引导模式（推荐，无需记任何命令）**：直接跟 Agent 说“用 `yiming-media-sort-showcase` 帮我整理照片和视频”，它会按四轮自然中文对话带你一步步定目录、报扫描家底、商量中文分类文件夹、打开卡片飞入动画预览，并在你确认后再安全移动。
- **命令行进阶用法 — 只读扫描图片与视频（自动精确查重 + 模糊度评分 + 视频抽帧）**：
  ```bash
  python3 -B skills/yiming-media-sort-showcase/scripts/media_organizer.py scan \
    --roots "/path/to/CameraRoll" \
    --work-dir "./media_sort_preview"
  ```
- **生成带编号 4×4 联系表供 Agent 看图分类，并渲染单文件卡片飞入动画展示页**：
  ```bash
  python3 -B skills/yiming-media-sort-showcase/scripts/media_organizer.py contact-sheet \
    --inventory "./media_sort_preview/inventory.json" \
    --out-dir "./media_sort_preview/sheets_sample" \
    --sample 150

  python3 -B skills/yiming-media-sort-showcase/scripts/media_organizer.py plan \
    --inventory "./media_sort_preview/inventory.json" \
    --labels "./media_sort_preview/labels.json" \
    --target-dir "/path/to/已整理相册" \
    --out-dir "./media_sort_preview"

  python3 -B skills/yiming-media-sort-showcase/scripts/media_organizer.py render \
    --data "./media_sort_preview/animation_data.json" \
    --output "./media_sort_preview/整理相册动画.html" \
    --title "整理我的相册"
  ```
- **用户看过动画并明确确认后安全移动（支持 `--dry-run` 预演与 100% 一键 `undo` 还原）**：
  ```bash
  python3 -B skills/yiming-media-sort-showcase/scripts/media_organizer.py apply \
    --plan "./media_sort_preview/classification_plan.json" --dry-run
  python3 -B skills/yiming-media-sort-showcase/scripts/media_organizer.py apply \
    --plan "./media_sort_preview/classification_plan.json"
  python3 -B skills/yiming-media-sort-showcase/scripts/media_organizer.py undo \
    --manifest "/path/to/已整理相册/_move_manifest.json"
  ```
- 详见 [skills/yiming-media-sort-showcase/SKILL.md](skills/yiming-media-sort-showcase/SKILL.md)、[四轮自然口语引导指南](skills/yiming-media-sort-showcase/references/guided-dialogue.md) 与 [动态分类体系与打标规范](skills/yiming-media-sort-showcase/references/taxonomy-and-rules.md)。

### 9. `yiming-ecommerce-image-suite` — 国内五平台电商全套出图与本地后处理（模型无关）

- **纯对话 / 套图规划模式**：发一张商品图并说“用 `yiming-ecommerce-image-suite` 给这款商品规划淘宝/小红书/抖店/快手/微信小店全套主图和详情页”，Agent 会先锁定商品身份、按目标平台规格列清套图计划，再优先调用当前环境或你指定的生图能力（无生图工具时输出可直接复制的提示词）。
- **本地合规检测、分平台详情切片控体积、尺寸裁切与批处理调度**：
  ```bash
  # 白底主图纯白度 + 85% 占比检查并一键修复
  uv run --with pillow --with numpy python skills/yiming-ecommerce-image-suite/scripts/check_main_image.py \
    product.png --fix product-fixed.jpg

  # 按平台预设一键拼接 750 宽详情长图、切片并自动控制单张体积（taobao/xiaohongshu/douyin/kuaishou/weixin）
  uv run --with pillow python skills/yiming-ecommerce-image-suite/scripts/stitch_long_image.py \
    s01.png s02.png s03.png --platform taobao --out out/taobao-detail.jpg

  # 国内五平台常用尺寸精准裁切（main-3x4 / xhs-cover / vertical-poster / taobao-mobile-banner 等）
  uv run --with pillow python skills/yiming-ecommerce-image-suite/scripts/crop_to_modules.py \
    raw.png --preset main-3x4 --out out/main-750x1000.jpg

  # 模型无关批量换底规划（生成展开后的提示词与 manifest.json，支持 --exec-cmd 挂接任意生图命令）
  python3 skills/yiming-ecommerce-image-suite/scripts/batch_runner.py \
    ./photos ./out --prompt-file swap_bg.txt --max-images 40 --dry-run
  ```
- 详见 [skills/yiming-ecommerce-image-suite/SKILL.md](skills/yiming-ecommerce-image-suite/SKILL.md)。

### 10–17. 服装企业 AI 增长与经营体系（8 个 `yiming-*` 闭环技能）

推荐按「**找增量 → 做内容 → 算真账 → 沉淀驾驶舱**」四步组合使用：

- **外部增量机会发现（`yiming-growth-discovery`）**：上传差评、买前问答、社媒笔记或搜索词表，直接说“用 `yiming-growth-discovery` 先按 S1 清洗数据，再排查外部供给缺口并输出 14 天验证卡”。详见 [SKILL.md](skills/yiming-growth-discovery/SKILL.md)。
- **社媒内容洞察与生产（`yiming-content-studio`）**：上传 100–300 篇同品类服装笔记或单条带货视频，说“用 `yiming-content-studio` 按翼明七阶段（Match → Action）做证据分层拆解，输出缺失环节补强方案和内容元素中台”。详见 [SKILL.md](skills/yiming-content-studio/SKILL.md)。
- **老板高阶战略与复盘（`yiming-ceo-strategy`）**：用于原点穿衣人群反推、激增生活方式身份挖掘、6 类搜索页承接矩阵、杠杆胜负手推演与换季查账复盘。详见 [SKILL.md](skills/yiming-ceo-strategy/SKILL.md)。
- **四大内部经营判断（`yiming-judge-growth` / `products` / `content` / `organization`）**：上传服装月度商品、内容、投放与团队数据，调度三账算清退后净实收、追单/清仓货盘、内容复测级别与产能瓶颈，输出 1–3 个优先动作决策卡。
- **一体化企业知识库与 CEO 经营驾驶舱（`yiming-ceo-cockpit`）**：
  ```bash
  # 初始化企业六大库与经营数据底座（仅需 Python 3.8+ 标准库）
  python3 -B skills/yiming-ceo-cockpit/scripts/init_workspace.py /path/to/company_cockpit
  # 计算经营指标并生成离线 6 板块 CEO 经营驾驶舱 HTML
  python3 -B skills/yiming-ceo-cockpit/scripts/compute_metrics.py /path/to/company_cockpit
  python3 -B skills/yiming-ceo-cockpit/scripts/build_dashboard.py /path/to/company_cockpit
  ```
  详见 [skills/yiming-ceo-cockpit/SKILL.md](skills/yiming-ceo-cockpit/SKILL.md)。

---

## 许可协议与授权说明

本项目采用 **个人学习与非商业使用许可协议**（详见 [LICENSE](LICENSE)），**非 MIT 开源协议**：

- **个人学习与研究**：允许个人免费查看、克隆、学习、研究及用于个人非商业工作流。
- **公司使用与商业用途**：未经版权方（倪叔 / 翼明 AI / `nishu-ai-lab`）事先书面授权，**禁止**任何公司、团队内部业务部署、客户交付、付费产品/课程集成、打包再分发或任何商业盈利用途。
- **申请企业 / 商业授权**：请通过本仓库 Issue 或直接联系版权方本人获取正式书面许可；发起咨询本身不构成自动授权。
