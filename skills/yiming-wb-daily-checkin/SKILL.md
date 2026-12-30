---
name: yiming-wb-daily-checkin
description: >-
  WorkBuddy 每日自动签到领积分（macOS 桌面端，兼容 Codex / Claude Code / Antigravity / WorkBuddy 多端调用）。
  通过本机已登录 WorkBuddy 的本地 IPC 通道幂等查询并领取每日签到积分，内置全链路环境体检（doctor）、本地签到台账与近 7 天真实验收（history）、
  接口变更只读日志探测，以及支持电脑休眠唤醒补签的 macOS 原生定时任务（LaunchAgent，先预览再授权安装）。
  用于“WorkBuddy 每日签到”“自动领积分”“查今天签没签”“设置每天自动签到”“核验最近一周有没有漏签”“排查签到失败”等任务。
---

# WorkBuddy 每日自动签到（企业可核验版）

本技能纯本地运行、零第三方 Python 依赖（仅使用 Python 3 标准库），不保存账号密码，不向任何第三方服务器发送数据。相比基础版“只签一次”的脚本，本版本补齐了**环境体检、本地真实签到台账、7 天漏签核验、休眠唤醒补签定时与全链路单测**，严格遵守「有定时配置不等于执行成功、以真实回执为准」的核验纪律。

## 前置条件与安全边界

- **仅支持 macOS**，且本机已安装并登录 WorkBuddy 桌面端。
- **默认绝不擅自启动应用、绝不擅自写入系统定时任务**：
  - 仅在用户显式允许时才传 `--auto-launch`（后台无焦点唤起 WorkBuddy 等待就绪后签到）；
  - 配置本机定时任务前，必须先用 `schedule preview` 展示配置，获用户明确确认后再执行 `schedule install`。
- **凭据脱敏红线**：本地通讯 `ticket` 仅在内存中用于握手计算，任何正常输出、报错信息与本地台账文件均严禁落盘或打印凭据原文。

## 核心命令

主脚本：`<skill-dir>/scripts/wb_checkin.py`

```bash
# 1) 幂等签到（默认模式：先查状态，今日未签则领取，自动写入本地签到台账）
python3 -B "<skill-dir>/scripts/wb_checkin.py"

# 2) 纯只读查今日签到状态与连签天数（不触发领取）
python3 -B "<skill-dir>/scripts/wb_checkin.py" status

# 3) 全链路环境体检（查系统、App 安装、运行态、通讯文件、握手连通性、定时任务与最近真实回执）
python3 -B "<skill-dir>/scripts/wb_checkin.py" doctor

# 4) 核验最近 7 天真实签到台账（区分已签 / 未开启 / 失败 / 缺失，绝不把无记录当作已签）
python3 -B "<skill-dir>/scripts/wb_checkin.py" history --days 7

# 5) 若用户明确允许在 App 未开时自动后台唤起并签到
python3 -B "<skill-dir>/scripts/wb_checkin.py" run --auto-launch

# 6) macOS 原生定时自动签到（LaunchAgent 支持电脑休眠唤醒后自动补签，比纯 00:05 定时更稳）
python3 -B "<skill-dir>/scripts/wb_checkin.py" schedule status
python3 -B "<skill-dir>/scripts/wb_checkin.py" schedule preview --hour 9 --minute 5
python3 -B "<skill-dir>/scripts/wb_checkin.py" schedule install --hour 9 --minute 5
python3 -B "<skill-dir>/scripts/wb_checkin.py" schedule uninstall
```

> **输出与退出码规范**：所有子命令均输出结构化 JSON（默认单行，便于自动化消费；加 `--pretty` 输出缩进格式）。
> - `0`：操作成功（`claimed`、`already_checked_in`、`status`、`history`、`schedule`、`doctor` 全通过）
> - `2`：非故障业务状态（`skip` 活动未开启、`claim_rejected` 服务端拒绝、`doctor` 检出前置项未就绪）
> - `1`：执行报错（非 macOS、App 未运行、握手/鉴权/网络/接口异常）

## 汇报口径（按 `action` 字段）

| `action` | 含义 | 向用户汇报方式 |
| :--- | :--- | :--- |
| `claimed` | 本次成功领取 | 告知到账 `credit` 积分、连续签到 `streak_days` 天（若 `is_streak_day` 为真可一并说明） |
| `already_checked_in` | 今日已签 | 简短确认今日已签及连签天数即可，不重复打扰 |
| `status` | 仅查询状态 | 汇报今日是否已签、今日可领积分与当前连签天数 |
| `skip` | 活动当前未开启 | 如实说明活动暂未开启，不伪装成功 |
| `claim_rejected` | 服务端拒绝 | 原样转述 `msg`，提醒在 WorkBuddy 内核对活动状态 |
| `ok: false` | 环境或接口异常 | 优先跑一次 `doctor` 定位具体卡点后再汇报原因与处理建议 |

## 多端定时方案（按你常用的工具选其一）

1. **macOS 原生 LaunchAgent（推荐，跨工具通用、支持休眠补签）**：
   - 先执行 `schedule preview --hour 9 --minute 5` 给用户确认；用户同意后运行 `schedule install --hour 9 --minute 5`（若用户希望未开 App 时自动后台拉起签到，再加 `--auto-launch`）。
   - macOS `launchd` 的 `StartCalendarInterval` 会在电脑合盖休眠错过触发点后，**下次唤醒时自动补跑一次**，避免凌晨电脑休眠导致漏签。
2. **WorkBuddy 内置自动化**：创建每日循环任务（如 `FREQ=DAILY;BYHOUR=9;BYMINUTE=5`），命令运行 `python3 -B "<skill-dir>/scripts/wb_checkin.py"` 并按 `action` 字段简短汇报。
3. **Antigravity `/schedule` 或 Codex 计划任务**：新建每日定时，执行同一条脚本命令并定期用 `history --days 7` 核对真实到账记录。

## 故障排查与接口变更自定位

| 现象 | 常见原因 | 处理方式 |
| :--- | :--- | :--- |
| `doctor` 显示 App 未运行或通讯文件不存在 | WorkBuddy 桌面端未打开 | 打开 WorkBuddy 并登录，或在用户授权下加 `--auto-launch` |
| 握手或鉴权失败 | App 刚升级或会话票据轮换 | 重启 WorkBuddy 后重跑 `doctor` |
| `HTTP 404` | 新版 WorkBuddy 调整了签到接口路径 | 运行 `python3 -B "<skill-dir>/scripts/wb_checkin.py" doctor --probe-log` 只读扫描本地日志提取新路径候选，再通过 `--status-path` / `--claim-path` 或环境变量 `WB_CHECKIN_STATUS_PATH` / `WB_CHECKIN_CLAIM_PATH` 临时覆盖验证 |
| 查询状态失败 / 登录过期 | WorkBuddy 登录态已失效 | 请用户在 WorkBuddy 内重新登录后再试 |

## 执行纪律

- 只问“今天签没签”或“看看状态”时，一律先跑 `status` 或 `history`，不要擅自触发领取。
- 每次宣称“自动签到已生效”前，必须核对 `schedule status` 与至少一次真实执行回执；仅有定时配置不能代表签到成功。
- 任何情况下不得修改 WorkBuddy 自身目录、不得读取或打印用户登录凭据原文。
- 如本机多日未启动桌面端导致 `history` 出现漏签，打开应用补跑一次 `run` 即可继续记账。
