# 五大国内平台主图、信息图与详情页规格库（场景 2–6）

所有场景均不预设具体生图模型，优先使用用户指定或当前对话环境已有生图能力；无生图工具时直接输出锁定后的完整提示词。

---

## 一、五大平台商品详情页要求速查对照

| 维度 | 淘宝 / 天猫 | 小红书店铺 | 抖音小店（抖店） | 快手小店 | 微信小店（视频号） |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **标准宽度** | `750px`（PC 750/790px） | `750px`（支持 750–1242px） | `750px`（通用最稳） | `750px` | `750px` |
| **单张切片高度** | 建议 `1000–1500px`（上限 ≤2500px） | `≤ 1546px`（切片上传） | **严禁超 2000px**，建议 `1200–1500px` | 建议 `1200–1500px` | 建议 `≤ 1500px`（不超 2000px） |
| **单张体积红线** | **强烈建议 ≤ 500KB**（整页 3–5MB） | **≤ 2MB** | 建议 **≤ 1MB**（上限 5MB） | **≤ 3MB**（上限 3–5MB） | **≤ 3MB**（上限 3–5MB） |
| **支持格式** | JPG / JPEG / PNG（RGB） | JPG / JPEG / PNG（**禁 GIF**） | JPG / JPEG / PNG（**禁 GIF**） | JPG / JPEG / PNG | JPG / JPEG / PNG |
| **平台核心特色与避坑** | 详情页怕超重卡顿，正文字号 ≥24px（750 宽下）；第 5 主图常需纯白底透明图 | 弱化硬广牛皮癣，重真实自然光与生活感；禁极限词、禁站外引流 | 严打牛皮癣与低质抠图，首图文字占比低；最多约 50 张；强推 3:4 导购主图 | **必须图文结合**：商品基本参数/材质/规格必须纯文本填写，不能全用图片替代文字；严禁友商/外链/二维码 | 私域与直播转化链路短，前三屏直接亮核心卖点+参数+尺码表；严禁过度 P 图致货不对板 |
| **内置脚本预设** | `--platform taobao` | `--platform xiaohongshu` | `--platform douyin` | `--platform kuaishou` | `--platform weixin` |

**五平台共通红线**：
1. 必须为 **RGB** 色彩模式（禁用 CMYK）。
2. `750px` 宽详情图内正文字号不低于 **24px**，确保手机端一眼看清。
3. 严禁出现他平台名称、站外链接、二维码、无关水印与广告法极限词（最、第一、绝对、全网最低）。

---

## 场景 2：通用纯白底主图（1:1 / 3:4）

### 规格要点
- **背景**：纯白 `#FFFFFF`，无灰底、无重影、无杂物。
- **主体占比**：商品主体最长边占画面 **≥ 85%**（修复脚本默认居中排布到 87%）。
- **尺寸**：1:1 至少 `800×800`（推荐 `1600×1600` 清晰放大）；3:4 推荐 `750×1000` 或 `1080×1440`。
- **内容禁区**：只放所售商品本体，无文字、无促销贴纸、无边框、无水印。

### 提示词骨架
```text
{PRODUCT_IDENTITY_LOCK}
Commercial studio e-commerce main product photo on a seamless pure white #FFFFFF background.
Single centered product shown cleanly, filling roughly 87% of the frame, fully visible with no cropping.
Soft even commercial studio lighting, crisp natural focus front to back, subtle soft contact shadow directly beneath the product only.
No text, no badges, no watermarks, no borders, no props, no extra items.
```

### 后处理脚本
```bash
python3 scripts/check_main_image.py main.png --min-coverage 0.85 --min-size 800 --fix main-ready.jpg
```

---

## 场景 3：多角度套图（Multi-Angle Set）

- 适配快手小店“禁止主图同角度”及全平台详情页多维度展示需求。
- 常用 4–6 个机位：正面平视、45° 立体角、背面、侧面、顶/底视、面料/五金/工艺微距特写。
- 要求：逐张保持同一色温（如 5500K 中性棚拍光）与统一背景底色，只变机位不变色、不变形。
- 拼合网格总览图：
```bash
python3 scripts/make_grid.py front.png angle45.png back.png detail.png --cols 2 --cell 800 --gap 16 --out out/multi-angle-grid.png
```

---

## 场景 4：卖点信息图（Selling-Point Infographic）

- **一图只讲一个核心卖点**（最多 3 个短标签），避免字海堆砌。
- **文案逐字锁定**：所有标题与标注文字须按用户确认稿原样写入，严禁模型编造功效或参数。
- 常用版式：
  - **标注线拆解**：干净引出线指向商品关键结构/面料 + 简洁图标与 4–8 字短句。
  - **大数字锚点**：醒目真实数据（如 `280g 重磅`、`UPF50+`）+ 商品主体 + 一句话解释。
  - **左右对比**：左侧本品 vs 右侧普通款（`✓/✗` 对比，不提任何竞品品牌名）。

---

## 场景 5：尺寸 / 服装尺码规格图（Size Chart）

- **宽度**：`750px`（详情页）或 `1:1`（主图位）。
- **服装类**：标准尺码表（S/M/L/XL × 胸围/衣长/肩宽/袖长/建议体重）+ 简易平铺量法示意图。
- **标品类**：清晰双箭头标注长、宽、高（单位 cm）及容量/重量。
- **硬底线**：绝不估算或编造任何数字；用户未提供的维度留空或先确认。快手小店须额外同步一份纯文本参数给商家后台填写。

---

## 场景 6：五平台 750 宽详情长图与切片（Detail Long Image）

### 默认 8 屏骨架（先给用户确认增删）
1. **首屏钩子**：大场景/上身图 + 一句话核心利益点（视频号/抖店前三屏尤为关键）
2. **痛点共鸣**：买前顾虑或普通款痛点对比
3. **核心卖点 1**：主面料 / 核心功能特写拆解
4. **核心卖点 2**：版型 / 工艺 / 走线 / 细节微距
5. **多场景实拍**：通勤 / 居家 / 户外等真实使用与穿搭实景
6. **颜色 / SKU 全家福**：全色号直观对比（与后台 SKU 名称一致）
7. **尺寸 / 尺码规格表**：实测参数与选购建议
8. **实拍保障 / 洗护与售后**：包装清单、洗护说明或服务承诺

### 分平台一键拼接切片并自动控体积
```bash
# 淘宝（750 宽、1500 高切片、自动压到 ≤500KB/张）
python3 scripts/stitch_long_image.py s01.png s02.png s03.png --platform taobao --out out/taobao-detail.jpg

# 抖音小店（750 宽、1500 高切片、严守 <2000px、自动压到 ≤1MB/张）
python3 scripts/stitch_long_image.py s01.png s02.png s03.png --platform douyin --out out/douyin-detail.jpg

# 小红书店铺（750 宽、1500 高切片、≤2MB/张）
python3 scripts/stitch_long_image.py s01.png s02.png s03.png --platform xiaohongshu --out out/xhs-detail.jpg

# 快手小店 / 微信小店（750 宽、1500 高切片、≤3MB/张）
python3 scripts/stitch_long_image.py s01.png s02.png s03.png --platform kuaishou --out out/ks-detail.jpg
python3 scripts/stitch_long_image.py s01.png s02.png s03.png --platform weixin --out out/wx-detail.jpg
```
