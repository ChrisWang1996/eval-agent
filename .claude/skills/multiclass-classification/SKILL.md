---
name: multiclass-classification
description: 多分类评估能力——LLM 逐条分类判断 + 混淆矩阵 + 各标签 P/R/F1 + 全局 ACC
user-invokable: false
---

## 多分类评估方法论

### 评估流程

1. **逐条 LLM 判断**：对每条数据的 `output_text`（待评估内容），构造 prompt 列出所有合法标签，让 LLM 选择一个
2. **与真值对比**：LLM 的判断结果 (prediction) vs 数据集中的人工标注 (expected)
3. **计算多分类指标**：全局 Accuracy、各标签 P/R/F1/Support、宏平均、N×N 混淆矩阵

### 执行 SOP

1. **读取 prompt 模板**：从 `.claude/skills/multiclass-classification/prompt.md` 读取
2. **填充变量**：将 `{input_text}`、`{output_text}`、`{label_list}` 替换为实际值。`{label_list}` 由 config 中的 labels 定义生成
3. **调用 LLM**：使用 `client.judge_json(prompt)` 获取分类结果
4. **校验输出**：prediction 必须是 `config.labels` 中的合法标签值（字符串比较），不合法时标记 `status=FAILED`
5. **构造 EvalResult**

### LLM 响应解析

从 LLM 回复中提取 JSON，支持三种格式：
1. 直接 JSON 字符串
2. ` ```json ` 代码块包裹
3. 文本中嵌入的 JSON 对象

### 指标计算

设类别集合为 L = {l₀, l₁, ..., lₙ}，混淆矩阵 M[actual][predicted]：

**全局指标：**
```
Accuracy = 对角线之和 / 总数
```

**各标签指标（对标签 lᵢ）：**
```
TP_i  = M[lᵢ][lᵢ]
FP_i  = Σ M[j][lᵢ]  (j ≠ lᵢ)  ← 其他类被预测为 lᵢ 的数量
FN_i  = Σ M[lᵢ][j]  (j ≠ lᵢ)  ← lᵢ 被预测为其他类的数量

Precision_i = TP_i / (TP_i + FP_i)
Recall_i    = TP_i / (TP_i + FN_i)
F1_i        = 2 * P_i * R_i / (P_i + R_i)
Support_i   = Σ M[lᵢ][j]  (该类的真实样本数)
```

**宏平均（Macro Average）：**
```
Macro-P  = mean(Precision_i for all i)
Macro-R  = mean(Recall_i for all i)
Macro-F1 = mean(F1_i for all i)
```

### 可用脚本工具

`scripts/metrics.py` 提供 `compute_multiclass_metrics(results)` 函数，输入 EvalResult 列表，自动计算上述全部指标。

### 输出规范

OperatorResults.metrics 应包含：
```json
{
  "accuracy": 0.82,
  "macro_precision": 0.80,
  "macro_recall": 0.79,
  "macro_f1": 0.79,
  "per_class_metrics": {
    "0": {"precision": 0.90, "recall": 0.85, "f1": 0.87, "support": 120},
    "1": {"precision": 0.75, "recall": 0.80, "f1": 0.77, "support": 85},
    "2": {"precision": 0.74, "recall": 0.72, "f1": 0.73, "support": 50}
  },
  "confusion_matrix": {
    "0": {"0": 102, "1": 12, "2": 6},
    "1": {"0": 10,  "1": 68, "2": 7},
    "2": {"0": 4,   "1": 10, "2": 36}
  },
  "labels": ["0", "1", "2"],
  "total": 255
}
```
