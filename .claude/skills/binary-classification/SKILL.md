---
name: binary-classification
description: 二分类评估能力——LLM 逐条判断 + 分类指标计算
user-invocable: false
---

## 二分类评估方法论

### 评估流程

1. **逐条 LLM 判断**：对每条数据的 `output_text`（待评估内容），构造 prompt 让 LLM 做二分类判断
2. **与真值对比**：LLM 的判断结果 (prediction) vs 数据集中的人工标注 (expected)
3. **计算分类指标**：Accuracy, Precision, Recall, F1

### Prompt 构造规范

评估 prompt 需要清晰地包含：
- 任务描述：让 LLM 知道在判断什么
- 输入数据：把 `input_text`（上下文）和 `output_text`（待判断内容）提供给 LLM
- 输出要求：严格 JSON 格式

示例 prompt 结构：
```
你是一个{领域}评估专家。请判断以下内容是否{判断标准}。

## 上下文
{input_text}

## 待评估内容
{output_text}

## 输出要求
请严格以 JSON 格式回复：
{"prediction": 0或1, "reasoning": "判断理由"}

其中 prediction=1 表示{正例含义}，prediction=0 表示{负例含义}。
```

### LLM 响应解析

从 LLM 回复中提取 JSON，支持三种格式：
1. 直接 JSON 字符串
2. ```json 代码块包裹
3. 文本中嵌入的 JSON 对象

提取后校验：
- `prediction` 必须是 0 或 1
- `reasoning` 为字符串

### 指标计算

设 LLM 判断为 prediction，数据集真值为 expected：
- **TP**: prediction=1 且 expected=1
- **FP**: prediction=1 且 expected=0
- **FN**: prediction=0 且 expected=1
- **TN**: prediction=0 且 expected=0

```
Accuracy  = (TP + TN) / (TP + TN + FP + FN)
Precision = TP / (TP + FP)
Recall    = TP / (TP + FN)
F1        = 2 * Precision * Recall / (Precision + Recall)
```

### 可用脚本工具

`scripts/metrics.py` 提供 `compute_binary_metrics(results)` 函数，输入 EvalResult 列表，自动计算上述指标。

### 输出规范

OperatorResults.metrics 应包含：
```json
{
  "accuracy": 0.85,
  "precision": 0.82,
  "recall": 0.90,
  "f1": 0.86,
  "confusion_matrix": {"tp": 45, "fp": 10, "fn": 5, "tn": 40}
}
```
