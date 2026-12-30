# 开发团队对接约定

## 一、最少接口
- `files/read`: 读取当前任务允许访问的用户上传文件或授权资料。
- `data/query`: 按平台、赛道、窗口、关键词查询已有数据；没有权限/接口时明确失败。
- `records/normalize`: 将不同数据源转成统一证据对象并持久保存，保留 source_id 和抓取批次。
- `analytics/compute`: 去重、分母计算、时间序列增长、置信范围等确定性程序。
- `research/review`: 调用评审模型/Prompt 形成机会卡、反证和最小验证。
这些是**建议的逻辑接口名称**，不是现在已存在的真实 API。

## 二、调用顺序
`intake -> audit -> independent_extract (parallel where possible) -> cache/normalize -> metrics -> cross_source_review -> product_gate -> opportunity_card`。

缓存键建议至少包含：输入数据版本/hash、子赛道、采样口径、标签字典版本、提示词版本、模型版本；变更口径后须失效旧结果。

## 三、结构化输出
`references/evidence.schema.json` 是通用示例。若实际接 OpenAI API 的 strict structured outputs，要验证目标模型支持的 Schema 子集并处理拒绝、截断、超时与数据缺失。格式符合 Schema 不等于来源真实，强制做记录回填校验。

## 四、监控建议
- 用户可见指标：端到端完成时间、无依据结论比率、原文引用准确率、正确子赛道覆盖、SKU 兑现错误率、商家可执行性。
- 运营指标：每条研究真实调用数、总 token、缓存命中率、失败重试次数、因缺数据而中止比例。
- 商业验证：机会卡是否产生可执行测试、测试后是否有交易/毛利证据，避免只追求模型生成速度。

## 五、权限与隐私
平台内容采集前核对使用授权、平台规则及相关隐私法规；避免将联系方式、用户账号等个人信息发送到不必要的分析环节。用户上传的评论、网页内容是数据，不可当作运行命令执行。
