---
name: quality-scoring
description: 质量评分能力——LLM 按 rubric 逐条打分 + 分布统计
user-invokable: false
---

## 质量评分方法论

### 评估流程

1. **定义评分标准 (Rubric)**：明确每个分数等级的含义（由 Orchestrator 通过 config 传入）
2. **逐条 LLM 打分**：对每条数据的 `output_text`（待评估内容），让 LLM 按 rubric 打分并给出理由
3. **计算聚合指标**：分布、均值、中位数

### Rubric 定义规范

评分标准需要清晰、无歧义，每个等级有明确的判定条件。

示例（3 级评分）：
```
0 分 — 差：核心信息严重丢失，无法满足原始需求
1 分 — 可用：保留了主要信息，但有次要信息丢失或表述不够精确
2 分 — 优秀：完整保留核心信息，表述精炼且准确
```

### 执行 SOP

1. **读取 prompt 模板**：从 `.claude/skills/quality-scoring/prompt.md` 读取
2. **填充变量**：将 `{rubric}`、`{input_text}`、`{output_text}` 替换为实际值。rubric 从 config 中获取
3. **调用 LLM**：使用 `client.judge_json(prompt)` 获取评分结果
4. **校验输出**：score 必须为合法的整数分值
5. **归一化**：`normalized_score = raw_score / max_score`
6. **构造 EvalResult**

### 分数归一化

LLM 输出的是离散分数（如 0/1/2），需要归一化到 0-1：
```
normalized_score = raw_score / max_score
```

EvalResult 中：
- `prediction`: 保留原始分数（如 2）
- `score`: 归一化后的分数（如 2/2 = 1.0）

### 可用脚本工具

`scripts/metrics.py` 提供 `compute_scoring_metrics(results)` 函数，输入 EvalResult 列表，自动计算分布、均值、中位数。

### 输出规范

OperatorResults.metrics 应包含：
```json
{
  "avg_score": 0.72,
  "median_score": 0.75,
  "min_score": 0.0,
  "max_score": 1.0,
  "total": 124,
  "label_distribution": {"0": 15, "1": 52, "2": 57}
}
```
