---
name: yiming-ecommerce-image-suite
description: 电商全套商品出图与本地后处理工作台（12 场景一体化 · 模型无关）。覆盖亚马逊/全平台白底主图、生活场景图、模特试穿、多角度套图、卖点信息图、尺寸规格图、大促 Banner、小红书 3:4 封面、淘宝/抖店 750 详情长图、亚马逊 A+ 页面、批量换背景换色与整套图总调度。不预设、不绑定任何多模态生图模型，优先使用用户指定或当前环境自带的生图能力，无生图工具时独立交付提示词；内置白底占比检测修复、详情长图拼接切片、A+/多平台裁切、网格拼图与模型无关批量调度 5 个本地 Python 脚本。
---

# 电商全套商品出图与后处理工作台（12 场景一体化 · 模型无关）

把「商品随手拍 → 平台合规套图 → 详情页拼接切片与质检」拆成 **12 个标准电商出图场景 + 5 个本地确定性后处理脚本**。支持按单张需求直接出图，也支持先出整套计划确认后再批量执行。

## 生图工具与模型原则（不预设具体模型）

- **用户指定了生图工具或模型，就用用户指定的。**
- **用户没指定时，直接使用当前对话或应用里已有且能完成任务的生图能力**，不要求用户另装工具、配置特定厂商 API Key、跳转第三方站点或预先选定某一款多模态模型。
- **需要同时参考多张商品图、保留原商品 Logo/小字或做局部编辑时**，按当前所用工具的实际能力核对是否支持多图参考与精准局部重绘；若当前工具缺少必要能力，如实说明缺口，交付可直接复制的最终提示词与参考图挂载说明，不擅自偷换服务、不漏掉商品原图、不假装已生成。
- **仅做规划、写提示词或跑本地后处理脚本时**，不需要连接任何生图平台；涉及批量生图或产生费用前，先列出张数、规格和预算上限请用户确认。

> **精细服装 / 锁脸专项分工提示**：如果任务是**高写实商业模特锁脸三视图**或**社媒爆款封面 1:1 空景剥离复刻**，优先搭配本仓库的 `yiming-commercial-face-three-view` 与 `yiming-cover-scene-extractor`；本技能聚焦通用电商全套上架图、标品/服饰卖点图、详情长图、大促 Banner 与本地合规后处理。

---

## 第一步：所有出图先做「产品身份锁定」

在写任何一条生图提示词前，先仔细看用户提供的商品原图，整理一份简短的 **商品身份锁定卡（Product Identity Lock）**，并原样带进每一张图的提示词里，防止“图很好看但商品变形、变色、Logo 拼错或凭空多出配件”。

```text
商品身份锁定（严禁改动）：
- 外形与比例：<如：修身直筒轮廓 / 圆柱瓶身，高 26cm、宽 7.5cm>
- 颜色与材质：<如：哑光鼠尾草绿 #8FA58C 主体，原木色盖子 / 磨毛羊绒质感>
- Logo 与文字：<精确拼写、字体风格、位置、颜色，缺图未见则写“无可见文字”>
- 结构与配件：<扣子、拉链、提手、接缝、标签、包装内含配件>
- 禁止出现：<包装外不存在的道具、编造的认证标志、额外 Logo 或虚构参数>
```

纪律：
1. 只写原图可见或用户明确提供的事实；未知参数（容量、尺寸、成分、认证）宁可不写或向用户确认，绝不编造。
2. 文案类图片（卖点信息图、尺寸表、大促 Banner、小红书封面）中的中文/英文卖点文案须与用户确认稿逐字一致，严禁模型自由发挥改写。
3. 详见 [产品身份锁定与整套图总调度](references/01-suite-and-identity-lock.md)。

---

## 第二步：12 个电商出图场景路由

按用户目标加载对应参考文档，无需一次加载全部内容：

| 场景类别 | 包含场景（12 个） | 参考文档 | 配套本地脚本 |
| :--- | :--- | :--- | :--- |
| **总控规划** | 1. 整套图总调度（Amazon 7 图 / 淘宝 5 主图+详情 / 抖店 / TikTok / 小红书，先给计划再出图） | [01-suite-and-identity-lock.md](references/01-suite-and-identity-lock.md) | — |
| **主图与详情规格** | 2. 亚马逊/全平台白底主图<br>3. 多角度套图<br>4. 卖点信息图<br>5. 尺寸规格图<br>6. 淘宝/抖店/拼多多 750 详情长图<br>7. 亚马逊 A+ 页面模块图 | [02-main-detail-specs.md](references/02-main-detail-specs.md) | `check_main_image.py`<br>`make_grid.py`<br>`stitch_long_image.py`<br>`crop_to_modules.py` |
| **场景、试穿与营销** | 8. 生活场景图<br>9. 模特试穿图<br>10. 批量换背景 / SKU 换色<br>11. 多平台大促 Banner<br>12. 小红书 3:4 种草封面 | [03-scene-model-social.md](references/03-scene-model-social.md) | `batch_runner.py`<br>`crop_to_modules.py` |

---

## 第三步：本地确定性后处理脚本（零厂商绑定，离线可跑）

脚本位于 `scripts/` 目录，依赖 `Pillow`（`check_main_image.py` 另需 `numpy`），完全本地运行，不调用任何外部 API：

### 1. 白底主图合规检查与一键修复（`scripts/check_main_image.py`）
检查纯白边框占比（≥98%）、背景精确 `#FFFFFF` 占比、商品主体画面占比（默认 ≥85%）、最长边分辨率（默认 ≥1000px），支持 `--fix` 自动将近白背景归一为纯白 `#FFFFFF` 并居中重排至 87% 占比方图。

```bash
# 检查单张图（支持 --json 输出结构化结果）
python3 scripts/check_main_image.py product.png --min-coverage 0.85 --min-size 1000

# 检查并一键修复输出合规纯白底主图
python3 scripts/check_main_image.py product.png --fix product-fixed.jpg
```

### 2. 淘宝 / 天猫 / 抖店 / 拼多多详情长图拼接与自动切片（`scripts/stitch_long_image.py`）
按传入顺序将多屏图片统一缩放到指定宽度（默认 `750px`）拼接为长图，并按平台上传高度限制自动切片（默认每片最高 `1546px`；`--slice 0` 关闭切片；`--sort` 按文件名排序）。

```bash
python3 scripts/stitch_long_image.py screen-01.png screen-02.png screen-03.png \
  --width 750 --slice 1546 --out out/detail-750.jpg
```

### 3. 多平台模块尺寸精准裁切（`scripts/crop_to_modules.py`）
按电商平台标准尺寸做高质量缩放与居中裁切。内置亚马逊 A+ 全部 11 种规格、小红书 3:4（`1080x1440`）、淘宝/亚马逊方图主图（`1600x1600` / `2000x2000`）、抖店/TikTok 竖版（`1080x1920`）等，也支持 `--size WxH` 自定义任意尺寸。

```bash
# 使用内置预设（--list 查看全部预设）
python3 scripts/crop_to_modules.py input.png --preset aplus-header --out out/header-970x600.jpg
python3 scripts/crop_to_modules.py input.png --preset xhs-cover --out out/xhs-3x4.jpg

# 自定义任意宽高
python3 scripts/crop_to_modules.py input.png --size 1464x600 --out out/premium.jpg
```

### 4. 多角度套图 / 对比图网格拼图（`scripts/make_grid.py`）
将多张商品图按指定列数、单格尺寸、间距与背景色合成整洁网格图。

```bash
python3 scripts/make_grid.py front.png side.png back.png detail.png \
  --cols 2 --cell 800 --gap 16 --bg "#FFFFFF" --out out/angles-grid.png
```

### 5. 模型无关批量任务编排与调度器（`scripts/batch_runner.py`）
用于整目录商品图批量换背景、SKU 换色或多变体生成。**不绑定任何特定生图模型或 API**：
- **纯规划模式（`--dry-run`，默认安全模式）**：扫描目录、按 `--var` 展开 `{占位符}` 变量，输出逐条提示词文件与 `manifest.json` 队列清单，方便交给当前 Agent 或任意外部生图工具执行。
- **外部命令挂接模式（`--exec-cmd`）**：传入任意本机生图命令模板（可用 `{input}`、`{prompt_file}`、`{output}`、`{stem}`、`{tag}` 占位符），自动提供**已有输出跳过（断点续跑）**、**`--max-images` 硬预算上限**、**失败重试**与 **`log.csv` 进度台账**。

```bash
# 1) 先生成批处理任务清单与展开后的提示词文件（不调用任何外部工具）
python3 scripts/batch_runner.py ./photos ./out \
  --prompt-file swap_bg.txt \
  --var color="藏青色 (#1F2A44)" --var color="米白色 (#F5F2EB)" \
  --max-images 40 --dry-run

# 2) 挂接用户自选的任意命令行生图工具执行（带断点续跑与预算上限）
python3 scripts/batch_runner.py ./photos ./out \
  --prompt-file swap_bg.txt \
  --max-images 40 --retries 2 \
  --exec-cmd 'your-image-cli --image "{input}" --prompt-file "{prompt_file}" --out "{output}"'
```

---

## 致谢与许可

本技能的电商场景规划与部分本地图像处理脚本思路致谢自开源项目 [xianyu110/ecommerce-image-skills](https://github.com/xianyu110/ecommerce-image-skills)（MIT License），并在此基础上完成了全场景一体化整合、彻底去除特定模型与第三方 API 绑定、增强多平台预设与模型无关批量调度。
