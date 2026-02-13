---
name: quality-scoring
description: 质量评分能力——LLM 按 rubric 逐条打分 + 分布统计
user-invocable: false
---

## 质量评分方法论

### 评估流程

1. **定义评分标准 (Rubric)**：明确每个分数等级的含义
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

### Prompt 构造规范

```
你是一个{领域}质量评估专家。请根据以下评分标准对内容进行打分。

## 评分标准
{rubric}

## 原始内容（参照）
{input_text}

## 待评估内容
{output_text}

## 输出要求
请严格以 JSON 格式回复：
{"score": 0-N的整数, "reasoning": "打分理由，指出具体的优缺点"}
```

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
