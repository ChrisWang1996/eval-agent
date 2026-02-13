---
name: summarize-results
description: 汇总评估结果，计算各类聚合指标
user-invocable: false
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

**二分类算子** (`binary-classification`):
- `accuracy`, `precision`, `recall`, `f1`
- `confusion_matrix`: {tp, fp, fn, tn}

**质量评分算子** (`quality-scoring`):
- `avg_score`, `median_score`, `min_score`, `max_score`
- `label_distribution`: 每个分数等级的数量

### 可用脚本工具
`scripts/metrics.py` 提供：
- `compute_binary_metrics(results)` — 二分类指标
- `compute_scoring_metrics(results)` — 评分指标

### 输出格式
- 算子级别汇总写入 `OperatorResults` schema
- 报告级别汇总写入 `EvalReport` schema
