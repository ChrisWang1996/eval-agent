---
name: summarize-results
description: 汇总评估结果，计算各类聚合指标
user-invokable: false
---

## 结果汇总

算子完成评估后，需要汇总结果。

### 通用汇总指标

对一组 `EvalResult` 列表计算：

| 指标 | 计算方式 |
|------|---------|
| `total_count` | 结果总条数 |
| `success_count` | `status == SUCCESS` 的条数 |
| `failed_count` | `total_count - success_count` |

### 按算子类型的专项指标

**多分类算子** (`multiclass-classification`):
- `accuracy` — 全局准确率
- `macro_precision`, `macro_recall`, `macro_f1` — 宏平均指标
- `per_class_metrics`: 每个标签的 `{precision, recall, f1, support}`
- `confusion_matrix`: N×N 矩阵，`confusion_matrix[actual][predicted]`
- `labels`: 所有类别标签列表

**质量评分算子** (`quality-scoring`):
- `avg_score`, `median_score`, `min_score`, `max_score`
- `label_distribution`: 每个分数等级的数量

### 可用脚本工具
`scripts/metrics.py` 提供：
- `compute_multiclass_metrics(results)` — 分类指标（支持任意标签，含二分类）：混淆矩阵 + 各标签 P/R/F1 + 全局 ACC + 宏平均
- `compute_scoring_metrics(results)` — 评分指标

### 输出格式
- 算子级别汇总写入 `OperatorResults` schema
- 报告级别汇总写入 `EvalReport` schema
