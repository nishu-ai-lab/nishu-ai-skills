# 主图、信息图与详情页规格库（场景 2–7）

所有场景均不预设具体生图模型，优先使用用户指定或当前对话环境已有生图能力；无生图工具时直接输出锁定后的完整提示词。

---

## 场景 2：亚马逊 / 全平台白底主图

### 平台硬规格
- **背景**：纯白 `RGB(255, 255, 255)` / `#FFFFFF`，无灰底、无明显重影。
- **占比**：商品主体最长边占画面 **≥ 85%**（修复脚本默认居中排布到 87%）。
- **尺寸**：最长边 ≥ 1000 px（开启放大镜），推荐 `1600–2000 px`，sRGB。
- **内容禁区**：只出现所售商品本身，严禁文字、徽章、促销贴纸、边框、水印或不含在包装内的道具。

### 提示词骨架
```text
{PRODUCT_IDENTITY_LOCK}
Commercial studio e-commerce main product photo on a seamless pure white #FFFFFF background.
Single centered product shown at a clean front three-quarter angle, filling roughly 87% of the square frame, fully visible with no cropping.
Soft even commercial studio lighting, crisp natural focus front to back, subtle soft contact shadow directly beneath the product only.
No text, no badges, no watermarks, no borders, no props, no extra items.
```
- **含包装盒**：补充 `Product box placed slightly behind and to the right, both fully visible, combined group fills 87% of the frame.`
- **多件装**：补充 `Exactly {N} identical units arranged neatly, no other items.`
- **服装隐形模特（Ghost Mannequin）**：改为 `invisible-mannequin 3D garment shape, front view, clean neckline interior, natural fabric drape.`

### 后处理脚本
```bash
python3 scripts/check_main_image.py main.png --min-coverage 0.85 --min-size 1000 --fix main-ready.jpg
```

---

## 场景 3：多角度套图（Multi-Angle Set）

- 常用 4–6 个机位：正面平视、45° 立体角、背面、侧面、顶视/底视、材质/五金/接口微距特写。
- 提示词要求：逐张保持相同光源色温（如 5500K 中性棚拍光）与相同背景底色，只改变机位与展示面，绝不改变商品结构与色彩。
- 拼合成总览展示图：
```bash
python3 scripts/make_grid.py front.png angle45.png back.png detail.png --cols 2 --cell 800 --gap 16 --out out/multi-angle-grid.png
```

---

## 场景 4：卖点信息图（Selling-Point Infographic）

### 核心原则
- **一图只讲一个核心卖点**（最多 3 个短标签），避免参数表堆砌。
- **文案逐字锁定**：所有标题、副标题、标注文字须用引号原样写入提示词，禁止模型自由编造功能或功效词。
- 常用版式：
  - **标注线拆解**：干净的引出线指向商品关键部位 + 简洁图标与 4–8 字短句。
  - **大数字视觉锚点**：超大数字（如 `24H`、`180g`）+ 商品主体 + 一句话解释。
  - **左右对比**：左侧本品 vs 右侧“普通款”（用 `✓/✗` 对比，不提竞品品牌名）。

---

## 场景 5：尺寸规格图（Size Chart）

- **跨境（Amazon）**：1:1（建议 `2000×2000`），同时标出 **cm 与 inch**；用清晰的双箭头尺寸线标明长、宽、高。
- **国内（淘宝/抖店）**：宽 `750px`，服装类输出尺码表（S/M/L/XL × 胸围/衣长/肩宽/袖长）+ 简易量法示意图。
- **硬底线**：绝不估算或编造任何尺寸数字；用户没给的维度一律留空或先确认。

---

## 场景 6：淘宝 / 天猫 / 拼多多 / 抖店详情长图（750 宽）

### 平台规格
- 手机端详情页统一宽 **`750 px`**（京东 PC 端可用 `990 px`）。
- 建议拆成 6–8 屏，每屏约 `750×1000` 至 `750×1400`，单切片高度 `≤ 1546 px`（兼容千牛上传限制）。

### 默认 8 屏结构（先给用户确认增删）
1. 首屏视觉钩子（大场景 + 核心一句话利益点）
2. 痛点共鸣 / 使用前困扰
3. 核心卖点 1（主功能/版型/材质大特写）
4. 核心卖点 2（工艺/结构/细节拆解）
5. 多场景上身 / 使用实景
6. 颜色 / SKU 全家福对比
7. 尺寸规格与参数表
8. 包装清单 / 售后与洗护说明

### 拼接与切片脚本
```bash
python3 scripts/stitch_long_image.py s01.png s02.png s03.png s04.png \
  --width 750 --slice 1546 --out out/detail-750.jpg
```

---

## 场景 7：亚马逊 A+ 页面模块图（Amazon A+）

### 常用模块像素规格（全部内置于 `crop_to_modules.py`）
| 预设名 (`--preset`) | 模块用途 | 精确尺寸 (px) |
| :--- | :--- | :--- |
| `aplus-header` | 标准图文头图 | `970 × 600` |
| `aplus-overlay` | 横幅文字叠加图 | `970 × 300` |
| `aplus-logo` | 品牌 Logo 模块 | `600 × 180` |
| `aplus-tile300` | 三栏/单栏配图 | `300 × 300` |
| `aplus-tile220` | 四栏图文配图 | `220 × 220` |
| `aplus-sidebar-main` | 侧边栏主图 | `300 × 400` |
| `aplus-sidebar` | 侧边栏小图 | `350 × 175` |
| `aplus-comparison` | 对比表商品图 | `150 × 300` |
| `aplus-brand-story` | 品牌故事背景图 | `1464 × 625` |
| `aplus-premium` | 高级 A+ 桌面全宽图 | `1464 × 600` |
| `aplus-premium-mobile` | 高级 A+ 移动端图 | `600 × 450` |

### 精准裁切脚本（自动控制文件体积符合 A+ 2 MB 限制）
```bash
python3 scripts/crop_to_modules.py raw-banner.png --preset aplus-header --out out/aplus-header.jpg
```
