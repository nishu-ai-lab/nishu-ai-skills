#!/usr/bin/env python3
"""Self-contained editorial HTML5 showcase renderer for media-sort-showcase.

Renders animation_data.json into a single offline HTML file featuring:
- Warm editorial macOS canvas modeled after the viral camera-roll sorting UI
- Top live-pulsing AI status + 5 animated metric counters + sleek progress bar
- Left Photos grid & Right Videos/Review grid with a floating 3D central photo pile
- Curved Bezier flying-card animations with floating category tag pills
- Speed controls (0.5x/1x/2x/4x), replay, pause, Showcase (screen-recording) mode,
  and interactive folder inspection modal with search & review reasons
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__PAGE_TITLE__</title>
<style>
  :root {
    --bg: #f4f1ea;
    --paper: #fcfbf8;
    --card: #ffffff;
    --border: #e7e2d8;
    --border-strong: #d6cfc2;
    --text: #18181b;
    --muted: #71717a;
    --blue: #2563eb;
    --green: #16a34a;
    --amber: #d97706;
    --shadow-win: 0 28px 72px rgba(24, 24, 27, 0.11), 0 4px 16px rgba(24, 24, 27, 0.05);
    --shadow-card: 0 2px 10px rgba(24, 24, 27, 0.045);
    --shadow-fly: 0 16px 36px rgba(24, 24, 27, 0.24);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    min-height: 100%;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    background: radial-gradient(circle at 18% 0%, #fbf9f4 0%, #eee9df 100%);
    color: var(--text);
    -webkit-font-smoothing: antialiased;
  }
  body {
    padding: 20px;
    display: flex;
    justify-content: center;
    align-items: flex-start;
  }
  body.showcase-mode {
    padding: 12px;
    background: #f5f2eb;
  }
  body.showcase-mode .titlebar,
  body.showcase-mode .controls,
  body.showcase-mode .filter-bar,
  body.showcase-mode .safety-banner {
    display: none !important;
  }
  body.showcase-mode .showcase-exit {
    display: inline-flex !important;
  }

  .mac-window {
    width: 100%;
    max-width: 1420px;
    background: var(--paper);
    border: 1px solid var(--border);
    border-radius: 20px;
    box-shadow: var(--shadow-win);
    overflow: hidden;
    position: relative;
  }

  /* macOS Titlebar */
  .titlebar {
    height: 42px;
    background: #f4f1ea;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 16px;
    user-select: none;
  }
  .traffic { display: flex; gap: 8px; align-items: center; }
  .tl { width: 12px; height: 12px; border-radius: 50%; }
  .tl.r { background: #ff5f57; border: 1px solid #e0443e; }
  .tl.y { background: #febc2e; border: 1px solid #d89e24; }
  .tl.g { background: #28c840; border: 1px solid #1aab29; }
  .titlebar-mid {
    font-size: 12.5px;
    color: var(--muted);
    font-weight: 500;
    letter-spacing: 0.01em;
  }
  .titlebar-pill {
    font-size: 11.5px;
    font-weight: 600;
    padding: 3px 10px;
    border-radius: 999px;
    background: #ecfdf5;
    color: #166534;
    border: 1px solid #bbf7d0;
  }

  /* Editorial Header */
  .header {
    padding: 16px 24px 14px;
    background: linear-gradient(180deg, #ffffff 0%, #fcfbf8 100%);
    border-bottom: 1px solid var(--border);
    position: relative;
  }
  .showcase-exit {
    display: none;
    position: fixed;
    top: 16px;
    right: 16px;
    z-index: 200;
    background: rgba(24, 24, 27, 0.78);
    color: #fff;
    border: none;
    border-radius: 999px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    backdrop-filter: blur(8px);
  }
  .header-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }
  .header-title-wrap { min-width: 0; flex: 1; }
  .eyebrow {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--blue);
    margin-bottom: 5px;
  }
  .eyebrow.done { color: var(--green); }
  .pulse-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--blue);
    box-shadow: 0 0 0 0 rgba(37, 99, 235, 0.45);
    animation: pulseRing 1.4s infinite;
  }
  .eyebrow.done .pulse-dot {
    background: var(--green);
    animation: none;
    box-shadow: none;
  }
  @keyframes pulseRing {
    0% { box-shadow: 0 0 0 0 rgba(37, 99, 235, 0.45); }
    70% { box-shadow: 0 0 0 7px rgba(37, 99, 235, 0); }
    100% { box-shadow: 0 0 0 0 rgba(37, 99, 235, 0); }
  }
  h1 {
    font-size: 25px;
    font-weight: 800;
    letter-spacing: -0.025em;
    line-height: 1.15;
    color: var(--text);
  }
  h1 .serif {
    font-family: Georgia, "Songti SC", "STSong", serif;
    font-style: italic;
    font-weight: 600;
    color: #52525b;
    margin-left: 8px;
    font-size: 22px;
  }
  .subtitle {
    margin-top: 3px;
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .controls {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .btn {
    border: 1px solid var(--border);
    background: #fff;
    color: var(--text);
    padding: 7px 13px;
    border-radius: 10px;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
  .btn:hover { background: #f4f1ea; border-color: var(--border-strong); transform: translateY(-1px); }
  .btn.primary { background: #18181b; color: #fff; border-color: #18181b; }
  .btn.primary:hover { background: #27272a; }
  .btn.active { background: #eff6ff; border-color: #93c5fd; color: #1d4ed8; }
  .speed-group {
    display: inline-flex;
    background: #f4f1ea;
    padding: 2px;
    border-radius: 10px;
    border: 1px solid var(--border);
  }
  .speed-btn {
    border: none;
    background: transparent;
    color: var(--muted);
    padding: 5px 9px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
  }
  .speed-btn.active {
    background: #fff;
    color: var(--text);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
  }

  /* 5 Editorial Metric Strip (single sleek row on desktop) */
  .metrics-strip {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 10px;
  }
  .metric {
    padding: 8px 12px;
    border-radius: 10px;
    background: #fff;
    border: 1px solid var(--border);
  }
  .metric-label {
    font-size: 10.5px;
    color: var(--muted);
    font-weight: 600;
    letter-spacing: 0.03em;
    margin-bottom: 2px;
    display: flex;
    justify-content: space-between;
  }
  .metric-val {
    font-size: 23px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.03em;
    line-height: 1.1;
  }
  .metric-val .denom {
    font-size: 14px;
    font-weight: 600;
    color: #a1a1aa;
    margin-left: 2px;
  }
  .metric-sub {
    font-size: 10.5px;
    color: var(--muted);
    margin-top: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .progress-row {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .progress-track {
    flex: 1;
    height: 6px;
    background: #ebe6dc;
    border-radius: 999px;
    overflow: hidden;
  }
  .progress-bar {
    height: 100%;
    width: 0%;
    background: linear-gradient(90deg, #2563eb 0%, #7c3aed 52%, #16a34a 100%);
    border-radius: 999px;
    transition: width 0.14s linear;
  }
  .progress-status {
    font-size: 12px;
    font-weight: 600;
    color: var(--muted);
    min-width: 150px;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  /* Filter tabs */
  .filter-bar {
    padding: 12px 28px 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .tabs { display: flex; gap: 6px; flex-wrap: wrap; }
  .tab {
    border: 1px solid transparent;
    background: transparent;
    color: var(--muted);
    padding: 5px 12px;
    border-radius: 999px;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
  }
  .tab:hover { color: var(--text); background: #f2eee6; }
  .tab.active {
    background: #18181b;
    color: #fff;
  }
  .legend-hint {
    font-size: 12px;
    color: var(--muted);
  }

  /* Main Board: Left Photos | Center Pile Dock | Right Videos + Review */
  .board {
    position: relative;
    padding: 14px 24px 24px;
    display: grid;
    grid-template-columns: 1.4fr 1fr;
    gap: 20px;
    align-items: start;
    min-height: 520px;
  }
  .col-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 9px;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }
  .col-title {
    font-size: 12.5px;
    font-weight: 700;
    color: var(--text);
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .col-count {
    font-size: 11.5px;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
    font-weight: 600;
  }

  .folder-grid {
    display: grid;
    gap: 10px;
  }
  .folder-grid.photo-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .folder-grid.video-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); margin-bottom: 14px; }
  .folder-grid.review-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }

  .folder-card {
    background: var(--card);
    border: 1.5px solid var(--border);
    border-radius: 14px;
    padding: 11px 12px;
    box-shadow: var(--shadow-card);
    cursor: pointer;
    transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.2s ease, box-shadow 0.2s ease, opacity 0.2s ease;
    position: relative;
  }
  .folder-card:hover {
    transform: translateY(-2px);
    border-color: var(--border-strong);
    box-shadow: 0 10px 26px rgba(24, 24, 27, 0.08);
  }
  .folder-card.dimmed { opacity: 0.26; }
  .folder-card.receiving {
    transform: scale(1.035);
    border-color: var(--fc, #2563eb);
    box-shadow: 0 0 0 3px color-mix(in srgb, var(--fc, #2563eb) 18%, transparent), 0 12px 26px rgba(24, 24, 27, 0.1);
  }
  .folder-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    margin-bottom: 8px;
  }
  .folder-name {
    display: flex;
    align-items: center;
    gap: 5px;
    font-size: 13px;
    font-weight: 700;
    min-width: 0;
  }
  .folder-name span.lbl {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .folder-count {
    font-size: 11.5px;
    font-weight: 800;
    color: #fff;
    background: var(--fc, #52525b);
    padding: 2px 8px;
    border-radius: 999px;
    font-variant-numeric: tabular-nums;
    flex-shrink: 0;
    transition: transform 0.18s ease;
  }
  .folder-card.receiving .folder-count { transform: scale(1.16); }

  .thumb-grid {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 4px;
    min-height: 78px;
    align-content: start;
  }
  .thumb-cell {
    position: relative;
    width: 100%;
    aspect-ratio: 1 / 1;
    border-radius: 6px;
    overflow: hidden;
    background: #efece5;
    border: 1px solid rgba(0, 0, 0, 0.06);
    animation: popThumb 0.3s cubic-bezier(0.22, 1, 0.36, 1);
  }
  .thumb-cell img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }
  .vid-chip {
    position: absolute;
    right: 2px;
    bottom: 2px;
    background: rgba(24, 24, 27, 0.78);
    color: #fff;
    font-size: 8.5px;
    font-weight: 700;
    padding: 1px 4px;
    border-radius: 4px;
    line-height: 1.2;
  }
  @keyframes popThumb {
    0% { transform: scale(0.35); opacity: 0; }
    100% { transform: scale(1); opacity: 1; }
  }
  .folder-foot {
    margin-top: 8px;
    display: flex;
    justify-content: space-between;
    font-size: 11px;
    color: var(--muted);
  }

  /* Central Messy Photo Pile (floating gracefully at lower center, never blocking header) */
  .pile-stage {
    position: fixed;
    left: 50%;
    bottom: 24px;
    transform: translateX(-50%);
    width: 244px;
    height: 166px;
    z-index: 45;
    pointer-events: none;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: opacity 0.55s ease, transform 0.55s cubic-bezier(0.22, 1, 0.36, 1);
  }
  .pile-stage.done {
    opacity: 0;
    transform: translateX(-50%) scale(0.68);
  }
  .pile-glow {
    position: absolute;
    inset: 6px;
    border-radius: 30px;
    background: radial-gradient(circle, rgba(255, 255, 255, 0.94) 0%, rgba(252, 251, 248, 0.74) 68%, rgba(252, 251, 248, 0) 100%);
    filter: blur(2px);
  }
  .pile-stack {
    position: relative;
    width: 196px;
    height: 140px;
  }
  .pile-item {
    position: absolute;
    width: 62px;
    height: 62px;
    border-radius: 9px;
    object-fit: cover;
    border: 2.5px solid #fff;
    box-shadow: 0 6px 16px rgba(24, 24, 27, 0.22);
    transition: opacity 0.22s ease, transform 0.22s ease;
  }
  .pile-pill {
    position: absolute;
    bottom: -4px;
    left: 50%;
    transform: translateX(-50%);
    background: #18181b;
    color: #fff;
    font-size: 11.5px;
    font-weight: 700;
    padding: 4px 12px;
    border-radius: 999px;
    box-shadow: 0 8px 20px rgba(24, 24, 27, 0.24);
    white-space: nowrap;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .pile-pill .dot-live {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #60a5fa;
  }

  /* Flying Card + Floating Category Tag */
  .fly-wrap {
    position: fixed;
    z-index: 90;
    pointer-events: none;
    will-change: transform, opacity;
  }
  .fly-img {
    width: 72px;
    height: 72px;
    border-radius: 11px;
    object-fit: cover;
    border: 3px solid #fff;
    box-shadow: var(--shadow-fly);
    display: block;
  }
  .fly-tag {
    position: absolute;
    left: 50%;
    bottom: -14px;
    transform: translateX(-50%);
    white-space: nowrap;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 10.5px;
    font-weight: 700;
    color: #fff;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.22);
  }

  /* Safety Footer */
  .safety-banner {
    margin: 0 28px 22px;
    padding: 13px 18px;
    border-radius: 13px;
    background: #f0fdf4;
    border: 1px solid #bbf7d0;
    color: #166534;
    font-size: 12.5px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }

  /* Folder Inspection Drawer Modal */
  .modal-mask {
    position: fixed;
    inset: 0;
    background: rgba(24, 24, 27, 0.45);
    backdrop-filter: blur(5px);
    z-index: 150;
    display: none;
    justify-content: center;
    align-items: center;
    padding: 22px;
  }
  .modal-mask.open { display: flex; }
  .modal-box {
    width: 100%;
    max-width: 920px;
    max-height: 84vh;
    background: #fff;
    border-radius: 18px;
    border: 1px solid var(--border);
    box-shadow: 0 28px 80px rgba(0, 0, 0, 0.25);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .modal-head {
    padding: 16px 22px;
    border-bottom: 1px solid var(--border);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  .modal-title { font-size: 17px; font-weight: 800; display: flex; align-items: center; gap: 8px; }
  .modal-desc { font-size: 12.5px; color: var(--muted); margin-top: 2px; }
  .modal-search {
    padding: 10px 22px;
    border-bottom: 1px solid var(--border);
    background: #faf8f5;
    display: flex;
    gap: 10px;
    align-items: center;
  }
  .modal-search input {
    flex: 1;
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 7px 12px;
    font-size: 13px;
    outline: none;
  }
  .modal-search input:focus { border-color: var(--blue); }
  .modal-body {
    padding: 18px 22px;
    overflow-y: auto;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 12px;
  }
  .file-tile {
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    background: #fcfbf8;
    display: flex;
    flex-direction: column;
  }
  .file-tile-media {
    position: relative;
    width: 100%;
    aspect-ratio: 4 / 3;
    background: #ece7df;
  }
  .file-tile-media img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .file-tile-info { padding: 8px 9px; }
  .file-tile-name {
    font-size: 12px;
    font-weight: 700;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .file-tile-meta {
    font-size: 10.5px;
    color: var(--muted);
    margin-top: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .file-reason {
    display: inline-block;
    margin-top: 4px;
    font-size: 10px;
    font-weight: 600;
    padding: 1px 6px;
    border-radius: 5px;
    background: #fef3c7;
    color: #92400e;
  }

  @media (max-width: 860px) {
    .board { grid-template-columns: 1fr; }
    .metrics-strip { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  }
  @media (max-width: 640px) {
    body { padding: 8px; }
    .header, .board, .filter-bar { padding-left: 14px; padding-right: 14px; }
    .folder-grid.photo-grid, .folder-grid.video-grid, .folder-grid.review-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
    .metrics-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
</style>
</head>
<body>
<button class="showcase-exit" id="exitShowcaseBtn">退出录屏模式 (Esc)</button>

<div class="mac-window">
  <div class="titlebar">
    <div class="traffic">
      <span class="tl r"></span><span class="tl y"></span><span class="tl g"></span>
    </div>
    <div class="titlebar-mid" id="titlebarFile">整理相册动画.html · 只读预览</div>
    <div class="titlebar-pill">零删除 · 100% 可撤回</div>
  </div>

  <div class="header">
    <div class="header-top">
      <div class="header-title-wrap">
        <div class="eyebrow" id="statusEyebrow">
          <span class="pulse-dot"></span>
          <span id="statusText">AI 正在逐张查看照片与视频内容...</span>
        </div>
        <h1>__MAIN_TITLE__<span class="serif">__SUB_SERIF__</span></h1>
        <div class="subtitle" id="metaSubtitle"></div>
      </div>

      <div class="controls">
        <button class="btn primary" id="togglePlayBtn">⏸ 暂停</button>
        <button class="btn" id="replayBtn">↺ 重播动画</button>
        <div class="speed-group" aria-label="播放速度">
          <button class="speed-btn" data-speed="0.5">0.5x</button>
          <button class="speed-btn active" data-speed="1">1x</button>
          <button class="speed-btn" data-speed="2">2x</button>
          <button class="speed-btn" data-speed="4">4x</button>
        </div>
        <button class="btn" id="showcaseBtn" title="隐藏按钮与横幅，方便录屏发小红书/抖音">🎥 录屏展示模式</button>
      </div>
    </div>

    <div class="metrics-strip">
      <div class="metric">
        <div class="metric-label"><span>已检查文件</span><span>TOTAL</span></div>
        <div class="metric-val" id="mTotal">0</div>
        <div class="metric-sub" id="mSize">0 MB</div>
      </div>
      <div class="metric">
        <div class="metric-label"><span>已分类照片</span><span>PHOTOS</span></div>
        <div class="metric-val" id="mPhotos">0</div>
        <div class="metric-sub">按画面内容识别</div>
      </div>
      <div class="metric">
        <div class="metric-label"><span>已分类视频</span><span>VIDEOS</span></div>
        <div class="metric-val" id="mVideos">0</div>
        <div class="metric-sub">抽取关键帧识别</div>
      </div>
      <div class="metric">
        <div class="metric-label"><span>分类文件夹</span><span>FOLDERS</span></div>
        <div class="metric-val"><span id="mFolders">0</span><span class="denom" id="mFoldersMax">/0</span></div>
        <div class="metric-sub">简体中文动态命名</div>
      </div>
      <div class="metric">
        <div class="metric-label"><span>重复与待审查</span><span>REVIEW</span></div>
        <div class="metric-val" id="mReview">0</div>
        <div class="metric-sub" id="mReviewSub">重复 · 模糊 · 待确认</div>
      </div>
    </div>

    <div class="progress-row">
      <div class="progress-track"><div class="progress-bar" id="progressBar"></div></div>
      <div class="progress-status" id="progressStatus">准备开始...</div>
    </div>
  </div>

  <div class="filter-bar">
    <div class="tabs" id="filterTabs">
      <button class="tab active" data-filter="all">全部视图</button>
      <button class="tab" data-filter="photo">仅看照片</button>
      <button class="tab" data-filter="video">仅看视频</button>
      <button class="tab" data-filter="review">重复与待审查</button>
    </div>
    <div class="legend-hint">点击任意文件夹卡片可展开核对真实缩略图与原路径</div>
  </div>

  <div class="board" id="board">
    <!-- Left Column: Photos -->
    <div class="col-left">
      <div class="col-head">
        <div class="col-title">📷 照片分类 · Photos</div>
        <div class="col-count" id="photoColCount">0 张</div>
      </div>
      <div class="folder-grid photo-grid" id="photoGrid"></div>
    </div>

    <!-- Right Column: Videos + Review -->
    <div class="col-right">
      <div class="col-head">
        <div class="col-title">🎬 视频分类 · Videos</div>
        <div class="col-count" id="videoColCount">0 条</div>
      </div>
      <div class="folder-grid video-grid" id="videoGrid"></div>

      <div class="col-head">
        <div class="col-title">🛡️ 重复与审查区 · Review（零删除）</div>
        <div class="col-count" id="reviewColCount">0 项</div>
      </div>
      <div class="folder-grid review-grid" id="reviewGrid"></div>
    </div>

    <!-- Floating Central Pile -->
    <div class="pile-stage" id="pileStage">
      <div class="pile-glow"></div>
      <div class="pile-stack" id="pileStack"></div>
      <div class="pile-pill"><span class="dot-live"></span><span id="pileLabel">待整理媒体池</span></div>
    </div>
  </div>

  <div class="safety-banner">
    <div>✅ <strong>当前为只读可视化预览</strong>：尚未移动、修改或删除任何原始照片与视频。确认分类无误后，执行 <code>apply</code> 即可安全归档，并支持随时一键 <code>undo</code> 全部还原。</div>
    <div id="targetDirNote"></div>
  </div>
</div>

<!-- Folder Inspection Modal -->
<div class="modal-mask" id="modalMask">
  <div class="modal-box" role="dialog" aria-modal="true">
    <div class="modal-head">
      <div>
        <div class="modal-title" id="modalTitle"></div>
        <div class="modal-desc" id="modalDesc"></div>
      </div>
      <button class="btn" id="modalCloseBtn">关闭</button>
    </div>
    <div class="modal-search">
      <input type="text" id="modalSearchInput" placeholder="按文件名、相对路径或审查原因筛选..." />
      <span style="font-size:12px;color:var(--muted)" id="modalCountNote"></span>
    </div>
    <div class="modal-body" id="modalBody"></div>
  </div>
</div>

<script>
const DATA = __ANIMATION_DATA_JSON__;

const fmtSize = (bytes) => {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0, v = bytes;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
};

const fmtDur = (sec) => {
  if (!sec || sec <= 0) return "▶";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `▶ ${m}:${String(s).padStart(2, "0")}`;
};

const catMap = new Map(DATA.categories.map(c => [c.id, c]));
const activeCats = DATA.categories.filter(c => c.count > 0 || c.group === "review");
const photoCats = activeCats.filter(c => c.group === "photo");
const videoCats = activeCats.filter(c => c.group === "video");
const reviewCats = activeCats.filter(c => c.group === "review");

const shortRoots = (DATA.roots || []).map(r => r.split("/").filter(Boolean).pop() || r);
const metaSubEl = document.getElementById("metaSubtitle");
metaSubEl.textContent =
  `来源目录：${shortRoots.join("、")} · 生成于 ${DATA.generated_at || ""} · 视觉分类共 ${DATA.stats.total_files.toLocaleString()} 个文件`;
metaSubEl.title = (DATA.roots || []).join(", ");
document.getElementById("targetDirNote").textContent =
  DATA.target_dir ? `目标目录：${DATA.target_dir}` : "";
document.getElementById("mSize").textContent = fmtSize(DATA.stats.total_bytes || 0);
document.getElementById("mFoldersMax").textContent = `/${DATA.stats.folders}`;
document.getElementById("mReviewSub").textContent =
  `重复 ${DATA.stats.duplicates || 0} · 模糊 ${DATA.stats.blurry || 0} · 待确认 ${DATA.stats.uncertain || 0}`;

function renderFolderGrid(containerId, cats) {
  const wrap = document.getElementById(containerId);
  wrap.innerHTML = "";
  cats.forEach(c => {
    const el = document.createElement("div");
    el.className = "folder-card";
    el.dataset.catId = c.id;
    el.dataset.group = c.group;
    el.style.setProperty("--fc", c.color || "#52525b");
    el.innerHTML = `
      <div class="folder-top">
        <div class="folder-name">
          <span>${c.icon || "📁"}</span>
          <span class="lbl" title="${c.name}">${c.name}</span>
        </div>
        <span class="folder-count" id="cnt-${CSS.escape(c.id)}">0</span>
      </div>
      <div class="thumb-grid" id="thumbs-${CSS.escape(c.id)}"></div>
      <div class="folder-foot">
        <span>${c.group === "video" ? "视频" : c.group === "review" ? "审查" : "照片"}</span>
        <span>${fmtSize(c.size_bytes)}</span>
      </div>
    `;
    el.addEventListener("click", () => openFolderModal(c.id));
    wrap.appendChild(el);
  });
}

renderFolderGrid("photoGrid", photoCats);
renderFolderGrid("videoGrid", videoCats);
renderFolderGrid("reviewGrid", reviewCats);

// Build central messy pile visual
const pileStack = document.getElementById("pileStack");
const pileStage = document.getElementById("pileStage");
const pileLabel = document.getElementById("pileLabel");
const cards = DATA.cards || [];

function buildPile() {
  pileStack.innerHTML = "";
  pileStage.classList.remove("done");
  const sample = cards.slice(0, Math.min(28, cards.length));
  sample.forEach((card, idx) => {
    const img = document.createElement("img");
    img.className = "pile-item";
    img.src = card.thumb;
    const angle = ((idx * 37) % 44) - 22;
    const ox = 66 + Math.cos(idx * 1.15) * (16 + (idx % 4) * 12);
    const oy = 38 + Math.sin(idx * 1.35) * (12 + (idx % 3) * 10);
    img.style.left = `${ox}px`;
    img.style.top = `${oy}px`;
    img.style.transform = `rotate(${angle}deg)`;
    img.style.zIndex = String(idx + 1);
    pileStack.appendChild(img);
  });
}

// Animation State
let speed = 1;
let paused = false;
let animTimer = null;
let cursor = 0;
const curCounts = {};
const shownFolders = new Set();

function resetAnimation() {
  if (animTimer) { clearTimeout(animTimer); animTimer = null; }
  cursor = 0;
  paused = false;
  shownFolders.clear();
  Object.keys(curCounts).forEach(k => delete curCounts[k]);
  document.getElementById("togglePlayBtn").textContent = "⏸ 暂停";
  document.getElementById("statusEyebrow").classList.remove("done");
  document.getElementById("statusText").textContent = "AI 正在逐张查看照片与视频内容...";
  document.querySelectorAll(".thumb-grid").forEach(g => g.innerHTML = "");
  document.querySelectorAll(".folder-count").forEach(b => b.textContent = "0");
  document.getElementById("mTotal").textContent = "0";
  document.getElementById("mPhotos").textContent = "0";
  document.getElementById("mVideos").textContent = "0";
  document.getElementById("mFolders").textContent = "0";
  document.getElementById("mReview").textContent = "0";
  document.getElementById("photoColCount").textContent = "0 张";
  document.getElementById("videoColCount").textContent = "0 条";
  document.getElementById("reviewColCount").textContent = "0 项";
  document.getElementById("progressBar").style.width = "0%";
  document.getElementById("progressStatus").textContent = `0 / ${DATA.stats.total_files.toLocaleString()}`;
  pileLabel.textContent = `待整理 ${DATA.stats.total_files.toLocaleString()} 个文件`;
  buildPile();
  scheduleNext(260);
}

function updateCounters(progressRatio) {
  const ease = Math.min(1, progressRatio);
  const tot = Math.round(DATA.stats.total_files * ease);
  const ph = Math.round(DATA.stats.photos * ease);
  const vd = Math.round(DATA.stats.videos * ease);
  const rv = Math.round((DATA.stats.duplicates + DATA.stats.blurry + DATA.stats.uncertain) * ease);

  document.getElementById("mTotal").textContent = tot.toLocaleString();
  document.getElementById("mPhotos").textContent = ph.toLocaleString();
  document.getElementById("mVideos").textContent = vd.toLocaleString();
  document.getElementById("mFolders").textContent = String(shownFolders.size);
  document.getElementById("mReview").textContent = rv.toLocaleString();
  document.getElementById("photoColCount").textContent = `${ph.toLocaleString()} 张`;
  document.getElementById("videoColCount").textContent = `${vd.toLocaleString()} 条`;
  document.getElementById("reviewColCount").textContent = `${rv.toLocaleString()} 项`;
  document.getElementById("progressBar").style.width = `${(ease * 100).toFixed(1)}%`;
  document.getElementById("progressStatus").textContent =
    `${tot.toLocaleString()} / ${DATA.stats.total_files.toLocaleString()} (${Math.round(ease * 100)}%)`;
}

function flyCardToFolder(card) {
  const cat = catMap.get(card.category);
  const folderEl = document.querySelector(`.folder-card[data-cat-id="${CSS.escape(card.category)}"]`);
  if (!cat || !folderEl) return;

  const pileRect = pileStage.getBoundingClientRect();
  const dstRect = folderEl.getBoundingClientRect();
  const startX = pileRect.left + pileRect.width / 2 - 36;
  const startY = pileRect.top + pileRect.height / 2 - 36;
  const endX = dstRect.left + Math.min(dstRect.width * 0.5, 110) - 24;
  const endY = dstRect.top + Math.min(dstRect.height * 0.6, 72) - 24;

  const wrap = document.createElement("div");
  wrap.className = "fly-wrap";
  wrap.style.left = `${startX}px`;
  wrap.style.top = `${startY}px`;
  wrap.innerHTML = `
    <img class="fly-img" src="${card.thumb}" alt="" />
    <span class="fly-tag" style="background:${cat.color || "#18181b"}">${cat.icon || ""} ${cat.name}</span>
  `;
  document.body.appendChild(wrap);

  const dx = endX - startX;
  const dy = endY - startY;
  const arcX = dx * 0.5 + (dx >= 0 ? -36 : 36);
  const arcY = Math.min(0, dy * 0.35) - 54;
  const rot = (Math.random() * 18 - 9).toFixed(1);
  const duration = Math.max(220, Math.round(520 / speed));

  const anim = wrap.animate(
    [
      { transform: `translate(0px, 0px) scale(0.85) rotate(${rot}deg)`, opacity: 0.95 },
      { transform: `translate(${arcX}px, ${arcY}px) scale(1.12) rotate(0deg)`, opacity: 1, offset: 0.42 },
      { transform: `translate(${dx}px, ${dy}px) scale(0.36) rotate(0deg)`, opacity: 0.2 }
    ],
    { duration, easing: "cubic-bezier(0.22, 1, 0.36, 1)", fill: "forwards" }
  );

  anim.onfinish = () => {
    wrap.remove();
    landCardInFolder(card, cat, folderEl);
  };
}

function landCardInFolder(card, cat, folderEl) {
  shownFolders.add(cat.id);
  curCounts[cat.id] = (curCounts[cat.id] || 0) + 1;

  // Scale displayed count smoothly toward true category count
  const cardsForCat = cards.filter(x => x.category === cat.id).length || 1;
  const scaled = Math.min(cat.count, Math.max(curCounts[cat.id], Math.round((curCounts[cat.id] / cardsForCat) * cat.count)));
  const badge = document.getElementById(`cnt-${CSS.escape(cat.id)}`);
  if (badge) badge.textContent = scaled.toLocaleString();

  const grid = document.getElementById(`thumbs-${CSS.escape(cat.id)}`);
  if (grid && grid.children.length < 15) {
    const cell = document.createElement("div");
    cell.className = "thumb-cell";
    cell.innerHTML = `<img src="${card.thumb}" alt="" />` +
      (card.type === "video" ? `<span class="vid-chip">${fmtDur(card.duration)}</span>` : "");
    grid.appendChild(cell);
  }

  folderEl.classList.add("receiving");
  setTimeout(() => folderEl.classList.remove("receiving"), Math.max(120, Math.round(240 / speed)));
}

function finishAnimation() {
  pileStage.classList.add("done");
  document.getElementById("statusEyebrow").classList.add("done");
  document.getElementById("statusText").textContent =
    `全部整理规划完成 · ${DATA.stats.total_files.toLocaleString()} 个文件已归位（未删除任何原文件）`;
  document.getElementById("mFolders").textContent = String(DATA.stats.folders);
  activeCats.forEach(c => {
    const badge = document.getElementById(`cnt-${CSS.escape(c.id)}`);
    if (badge) badge.textContent = c.count.toLocaleString();
  });
  updateCounters(1);
}

function stepAnimation() {
  if (paused) return;
  if (cursor >= cards.length) {
    setTimeout(finishAnimation, Math.max(200, Math.round(480 / speed)));
    return;
  }
  const batch = speed >= 4 ? 3 : speed >= 2 ? 2 : 1;
  for (let b = 0; b < batch && cursor < cards.length; b++) {
    const card = cards[cursor++];
    flyCardToFolder(card);
    // Shrink pile visual progressively
    const pileItems = pileStack.children;
    if (pileItems.length > 0 && cursor % Math.max(1, Math.floor(cards.length / 24)) === 0) {
      const top = pileItems[pileItems.length - 1];
      top.style.opacity = "0";
      top.style.transform += " scale(0.7)";
      setTimeout(() => top.remove(), 180);
    }
  }
  const progress = cards.length ? cursor / cards.length : 1;
  const remaining = Math.max(0, Math.round(DATA.stats.total_files * (1 - progress)));
  pileLabel.textContent = remaining > 0 ? `剩余 ${remaining.toLocaleString()} 个待归位` : "即将完成...";
  updateCounters(progress);

  const delay = Math.max(45, Math.round(135 / speed));
  scheduleNext(delay);
}

function scheduleNext(ms) {
  animTimer = setTimeout(stepAnimation, ms);
}

// Controls
document.getElementById("togglePlayBtn").addEventListener("click", (e) => {
  paused = !paused;
  e.target.textContent = paused ? "▶ 继续" : "⏸ 暂停";
  if (!paused) scheduleNext(60);
});
document.getElementById("replayBtn").addEventListener("click", resetAnimation);
document.querySelectorAll(".speed-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".speed-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    speed = parseFloat(btn.dataset.speed || "1");
  });
});

// Showcase (Screen Recording) mode
const toggleShowcase = (on) => {
  document.body.classList.toggle("showcase-mode", on);
  if (on) resetAnimation();
};
document.getElementById("showcaseBtn").addEventListener("click", () => toggleShowcase(true));
document.getElementById("exitShowcaseBtn").addEventListener("click", () => toggleShowcase(false));

// Filter tabs
document.querySelectorAll("#filterTabs .tab").forEach(tab => {
  tab.addEventListener("click", () => {
    document.querySelectorAll("#filterTabs .tab").forEach(t => t.classList.remove("active"));
    tab.classList.add("active");
    const mode = tab.dataset.filter;
    document.querySelectorAll(".folder-card").forEach(el => {
      const show = mode === "all" || el.dataset.group === mode;
      el.classList.toggle("dimmed", !show);
    });
  });
});

// Folder Inspection Modal
const modalMask = document.getElementById("modalMask");
const modalBody = document.getElementById("modalBody");
const modalSearch = document.getElementById("modalSearchInput");
let currentModalFiles = [];

function renderModalList(query = "") {
  const q = query.trim().toLowerCase();
  const list = q
    ? currentModalFiles.filter(f =>
        (f.name || "").toLowerCase().includes(q) ||
        (f.rel || "").toLowerCase().includes(q) ||
        (f.reason || "").toLowerCase().includes(q))
    : currentModalFiles;

  document.getElementById("modalCountNote").textContent = `显示 ${list.length} / ${currentModalFiles.length} 条预览`;
  modalBody.innerHTML = "";
  list.forEach(f => {
    const tile = document.createElement("div");
    tile.className = "file-tile";
    tile.innerHTML = `
      <div class="file-tile-media">
        ${f.thumb ? `<img src="${f.thumb}" alt="" />` : ""}
        ${f.type === "video" ? `<span class="vid-chip">${fmtDur(f.duration)}</span>` : ""}
      </div>
      <div class="file-tile-info">
        <div class="file-tile-name" title="${f.name}">${f.name}</div>
        <div class="file-tile-meta" title="${f.rel}">${fmtSize(f.size)} · ${f.rel}</div>
        ${f.reason ? `<span class="file-reason">${f.reason}</span>` : ""}
      </div>
    `;
    modalBody.appendChild(tile);
  });
}

function openFolderModal(catId) {
  const cat = catMap.get(catId);
  if (!cat) return;
  document.getElementById("modalTitle").textContent = `${cat.icon || "📁"} ${cat.name}（共 ${cat.count.toLocaleString()} 项）`;
  document.getElementById("modalDesc").textContent = cat.desc || "";
  currentModalFiles = (DATA.previews && DATA.previews[catId]) || [];
  modalSearch.value = "";
  renderModalList("");
  modalMask.classList.add("open");
}

modalSearch.addEventListener("input", () => renderModalList(modalSearch.value));
document.getElementById("modalCloseBtn").addEventListener("click", () => modalMask.classList.remove("open"));
modalMask.addEventListener("click", (e) => { if (e.target === modalMask) modalMask.classList.remove("open"); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    modalMask.classList.remove("open");
    if (document.body.classList.contains("showcase-mode")) toggleShowcase(false);
  }
});

// Start automatically
if (cards.length > 0) {
  resetAnimation();
} else {
  finishAnimation();
}
</script>
</body>
</html>
"""


def render_html(
    data: dict[str, Any],
    output_path: Path,
    *,
    title: str = "整理我的相册",
    sub_serif: str = "Sorting my camera roll",
) -> Path:
    safe_title = html.escape(title)
    safe_sub = html.escape(sub_serif)
    page_title = f"{safe_title} · {safe_sub}" if safe_sub else safe_title
    # Escape </script> defensively when embedding JSON inside <script>
    json_blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out = (
        HTML_TEMPLATE.replace("__PAGE_TITLE__", page_title)
        .replace("__MAIN_TITLE__", safe_title)
        .replace("__SUB_SERIF__", safe_sub)
        .replace("__ANIMATION_DATA_JSON__", json_blob)
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(out, encoding="utf-8")
    return output_path
