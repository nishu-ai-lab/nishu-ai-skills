---
name: yiming-video-clean
description: 在本地无损体检并清除短视频（MP4/MOV/M4V）中的 C2PA、XMP、AIGC 隐形元数据、编码器指纹（Lavf / Lavc / x264 / x265 / ffmpeg）及 H.264/HEVC SEI 单元，支持自动结构复检与逐帧解码 MD5 校验。用户说“清洗视频元数据”“去视频 C2PA/AIGC 标识”“清除视频编码指纹”“检查视频有没有 AI 隐形标识”“批量清理短视频元数据”时使用。不负责去除画面上肉眼可见的文字或角标水印。
---

# Video Clean（短视频隐形元数据与编码指纹无损清洗）

本技能纯本地离线运行，零第三方 Python 包依赖，仅依赖 Python 3 与本机 `ffmpeg` / `ffprobe`。通过流式容器扫描 + 无损重封装（`-c copy` + `filter_units` 剥离 SEI + `+bitexact` 禁止写入新编码器标记），在不重编码画面的前提下彻底清除视频容器与码流中的隐形标识，并自动完成复检。

## 核心能力

1. **流式容器体检（`--check`）**：跳过 `mdat` 视频主体，仅扫描非 `mdat` 区块与 H.264/HEVC SEI NAL 单元，精准检测：
   - **C2PA**（UUID `d8fec3d6-1b0e-483c-9297-5828877ec481` / `jumb` / `jumd`）与 **XMP**（UUID `be7acfcb-97a9-42e8-9c71-999491e3afac`）
   - **AIGC 常见声明字段**（`aigc`、`contentproducer`、`produceid`、`digitalsourcetype`、`trainedalgorithmicmedia`、`claim_generator`、`contentauth` 等）
   - **编码器与封装指纹**（`Lavf`、`Lavc`、`x264`、`x265`、`ffmpeg`）
   - **码流 SEI 单元**（H.264 NAL type 6；HEVC NAL types 39/40）及多余容器/视频轨标签
2. **零重编码无损清洗**：保持原始视频与音频压缩流逐比特不变，仅清除元数据、章节、SEI 与编码器指纹，并开启 `+faststart`。
3. **自动双重验净**：
   - 自动比对清洗前后的宽高、总帧数、音频轨存在状态，并重新全项扫描确认 0 残留；
   - 加 `--verify-md5` 可额外逐帧解码校验视频与音频 MD5 与原文件 100% 一致；
   - 使用临时文件验净后再原子替换，失败绝不破坏原文件。

> **边界说明**：本工具只清理文件容器与码流内的隐形元数据、内容凭证和编码器指纹，**不会**修改画面像素，因此不会去除画面上可见的文字或角标水印。

## 核心命令

主脚本：`<skill-dir>/scripts/video_clean.py`

```bash
# 1) 仅体检（退出码 0 = 干净，2 = 检出残留，1 = 报错）
python3 "<skill-dir>/scripts/video_clean.py" --check "/path/to/video.mp4"

# 2) 单视频无损清洗（默认在同目录输出 <文件名>_clean.mp4，保留原文件）
python3 "<skill-dir>/scripts/video_clean.py" "/path/to/video.mp4"

# 3) 清洗并做逐帧解码 + 音频 MD5 一致性校验
python3 "<skill-dir>/scripts/video_clean.py" --verify-md5 "/path/to/video.mp4" -o "/path/to/output_dir/"

# 4) 递归批量清洗整个目录（自动跳过 *_clean.* 文件）
python3 "<skill-dir>/scripts/video_clean.py" -r "/path/to/videos_dir" -o "/path/to/clean_dir/"

# 5) 验净后原地安全替换（仅在用户明确要求覆盖原文件时使用）
python3 "<skill-dir>/scripts/video_clean.py" -i "/path/to/video.mp4"

# 6) 输出结构化 JSON 报告（适合流水线集成）
python3 "<skill-dir>/scripts/video_clean.py" --json --check "/path/to/videos_dir"
```

## 执行纪律

- 用户只问“这个视频有没有 AI 标记 / 元数据 / 编码指纹”时，一律先跑 `--check`，不修改原文件。
- 默认输出 `<原名>_clean.<后缀>` 副本，除非用户明确要求原地覆盖，否则不要主动传 `-i / --in-place`。
- 清洗完成必须确认输出为 `[CLEAN]` 且 `verified_clean == true` 后再交付；涉及重要成片建议默认带上 `--verify-md5`。
- 整目录批处理建议单独指定 `-o` 输出目录，保留源素材方便随时回溯。
