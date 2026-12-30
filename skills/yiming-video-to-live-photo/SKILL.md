---
name: yiming-video-to-live-photo
description: 将本地视频（MP4/MOV/M4V）一键转为苹果原生实况图（.pvt 隔空投送包 + 配对 JPG/MOV）与安卓/通用单文件动态 JPG（Motion Photo *_MP.jpg），同时支持小红书单视频/二宫格/三连/四宫格实况拼图、时长裁切倍速、自定义封面图、整目录批量转换与自动元数据/逐字节校验。用户说“视频转live图”“视频转实况图”“做小红书实况图”“做苹果Live Photo”“做动态JPG”“多视频实况拼图”“批量转实况图”时使用。
---

# Video to Live Photo（双格式实况图合体技能）

本技能合并了社区两套高评价方案的核心能力，纯本地零云端依赖、零第三方 Python 包依赖，依赖本机 `ffmpeg`、`ffprobe`、`swiftc`（macOS）与 `node`：

1. **苹果原生实况图（来源能力：归藏 `guizang-social-card-skill` + `makelive` `.pvt` 规范）**：
   - 使用 macOS 原生 `ImageIO` + `AVFoundation` 写入配对 `AssetIdentifier` 与 `still-image-time` 元数据，保留原视频音轨。
   - 自动打包为可直接隔空投送（AirDrop）进 iPhone 相册的 **`.pvt` 实况包**（同时输出配对 `.JPG` + `.MOV`），并反向读取元数据核验 ID 一致性。
   - 内置小红书 3:4 实况拼图（单视频、二宫格、三连、四宫格）与平台时长预设（小红书 5 秒 / 微信 3 秒）。
2. **安卓/通用单文件动态 JPG（来源能力：`jacky-skills/android-live-photo`）**：
   - 输出单文件 `*_MP.jpg`（JPEG 封面 + Google Motion Photo XMP + 内嵌 MP4）。
   - 未启用裁切/倍速/比例改动且源为 MP4 时，直接原字节无损内嵌源视频；自动通过 7 项含 SHA-256 的逐字节校验。

## 场景路由

| 用户需求 | 默认执行方式 |
| :--- | :--- |
| 「把这个视频转成 Live 图 / 实况图」（未指明设备） | `--format both --preset raw`（同时输出苹果 `.pvt` + 配对文件，以及通用单文件 `*_MP.jpg`） |
| 「转成发小红书的实况图」 | `--format both --preset xhs`（超 5 秒自动截断或按需 `--speed` 加速；需要 3:4 满屏用 `--preset xhs-34`） |
| 「只要发微信/公众号的 3 秒实况图」 | `--format both --preset wechat` |
| 「只要 iPhone 相册用的 / 苹果 Live Photo」 | `--format apple` |
| 「只要单文件动态 JPG / 安卓实况图」 | `--format motion` |
| 「把这 2/3/4 个视频拼成小红书实况拼图」 | `collage` 子命令（自动生成 1080×1440 3:4 实况拼图并输出双格式） |
| 「把这个文件夹里的视频批量转成 Live 图」 | `convert <目录>` 直接批处理 |

## 核心命令

主脚本：`<skill-dir>/scripts/video2live.py`

### 1. 单视频或整目录批量转换

```bash
python3 "<skill-dir>/scripts/video2live.py" convert \
  "/path/to/video.mp4" \
  -o "/path/to/output_dir" \
  --format both \
  --preset raw
```

常用参数：
- `--format both|apple|motion`：输出格式，默认 `both`
- `--preset raw|xhs|xhs-34|wechat`：
  - `raw`：保持原时长与原比例（默认；源为 MP4 时 `*_MP.jpg` 原字节无损嵌入）
  - `xhs`：小红书时长上限 5 秒，保持原比例
  - `xhs-34`：小红书时长上限 5 秒 + 1080×1440 3:4 居中裁切
  - `wechat`：微信时长上限 3 秒
- `--start <秒>` / `--duration <秒>`：截取片段
- `--speed <倍率>`：倍速压缩长视频（如 `--speed 2.0` 把 10 秒压成 5 秒，音画同步变速）
- `--ratio keep|3:4|9:16|1:1`：单独指定裁切比例
- `--cover-at <秒>`：指定封面帧时间点（默认视频正中点）
- `--cover-image "/path/to/cover.png"`：使用自定义高清封面图（静态封面 + 动态视频）
- `--mute`：去除音频轨
- `--name <自定义文件名>`：单文件输出自定义前缀

### 2. 小红书 3:4 实况拼图（1–4 条视频）

```bash
python3 "<skill-dir>/scripts/video2live.py" collage \
  "/path/to/v1.mp4" "/path/to/v2.mp4" "/path/to/v3.mp4" \
  -o "/path/to/output_dir" \
  --layout auto \
  --preset xhs \
  --format both
```

可选布局 `--layout`：
- `auto`：按视频数量自动匹配（1→`single`，2→`grid2v`，3→`stack3`，4→`grid4`）
- `single`（单视频满屏）、`grid2v`（上下二宫格）、`grid2h`（左右二宫格）、`stack3`（经典三连横条）、`triptych`（左大右二）、`grid4`（2×2 四宫格）
- `--gap 16`、`--bg "#FFFFFF"`：控制拼图边框留白与底色；默认静音，需保留第一段声音加 `--keep-audio`

## 验收与交付铁律

1. **必须看校验结果才算完成**：
   - 苹果格式必须确认输出 JSON 中 `apple.validation == "passed"`、`ids_match == true` 且 `has_still_image_time_track == true`。
   - 单文件动态 JPG 必须确认 `motion_photo.validation == "passed"` 且 `checks.exactVideoCopy == true`。
2. **交付给用户时务必写明对应传手机方式**：
   - **传 iPhone / 发 iOS 小红书**：直接隔空投送（AirDrop）**`IMG_xxx.pvt`** 文件夹包进 iPhone 相册（不要分开传散的 JPG 和 MOV，否则 iPhone 会拆成两张独立文件），再从手机端小红书选择发帖。
   - **传安卓或通用单文件实况图**：使用 **`IMG_xxx_MP.jpg`**，务必以**原文件**传输，严禁经过聊天软件压缩发图或修图软件重新保存（重编码会剥离尾部的 MP4，变回静态图）。
3. **长视频处理原则**：如果用户给的视频超过 10 秒且要发小红书，先问清要“截哪 5 秒”还是“加速压进 5 秒”，不要擅自乱切核心画面。
4. **交付前复核**：批转多条视频时，先随机抽一条传手机实测长按动效，再整批发出。
