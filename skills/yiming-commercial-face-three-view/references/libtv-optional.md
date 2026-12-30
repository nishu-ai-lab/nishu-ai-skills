# 可选的 LibTV 自动化

仅当用户明确选用 LibTV 时使用。未选用时不检查登录、不安装、不调用生图命令。脚本仅适用于这一服务，参数、模型和额度按实际可用能力核对，使用 --model 指定支持的模型，模型不匹配时停止。保留原有确认、授权和验收规则。登录需要网页时在常用浏览器中完成授权。

## A1 原图直通

```bash
uv run "<skill-dir>/scripts/run_three_view.py" pure-white-batch \
  --out-dir "<run-dir>" --prefix face \
  <图1> [<图2> ...]
```

## A2 正脸校准

```bash
uv run "<skill-dir>/scripts/run_three_view.py" calibrate-front \
  --source "<主正脸原照>" --out-dir "<run-dir>" --model-id "<model-id>"
```

## A2 确认正脸后派生侧脸

```bash
uv run "<skill-dir>/scripts/run_three_view.py" derive-sides --run-dir "<run-dir>"
```

## 同角度返修

默认按底图背景与画幅自动匹配 A1/A2 固定物理摄影前缀，也可用 `--route a1` 或 `--route a2` 手动指定。

```bash
uv run "<skill-dir>/scripts/run_three_view.py" revise-side \
  --orig-side "<问题侧脸图>" --front-ref "<正脸参考图>" \
  --fix "淡化下唇下方暗沟，放松嘴形并微调唇部与下巴相对面中的前后关系" \
  --out-dir "<run-dir>/revise"
```

