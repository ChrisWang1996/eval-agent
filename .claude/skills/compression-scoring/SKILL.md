---
name: compression-scoring
description: 信息压缩评估能力——LLM 对压缩效果三维度打分（0-5，保留一位小数）+ 问题类型标签
user-invokable: false
---

## 信息压缩评估方法论

### 评估背景

信息压缩是将一段原始内容按照特定目标进行精简的过程。压缩场景多样——可以是检索片段的去噪、长文档的摘要、会议记录的提炼等。本算子提供通用的信息压缩质量评估能力，不绑定特定业务场景。

压缩的"好坏"取决于**压缩目标**——同一段原文，为不同目标压缩，评价标准不同。因此压缩目标由 Orchestrator 在路由时通过 `config.compression_objective` 传入。

### 输入字段约定

| 字段 | 含义 |
|------|------|
| `input_text` | 压缩前的原始内容（评估参照） |
| `output_text` | 压缩后的内容（待评估对象） |
| `config.compression_objective` | 压缩目标描述（由 Orchestrator 传入，自由文本） |

`compression_objective` 示例：
- `"保留与用户查询'2024年新能源汽车销量'相关的关键事实和数据"`
- `"提取财报中的核心财务指标和同比变化"`
- `"保留会议中的决策结论和行动项，去除讨论过程"`

### 评估三维度

评分基于三个独立可观测的维度综合判定：

| 维度 | 评估问题 | 观测方法 |
|------|---------|---------|
| **信息保留** | 与压缩目标相关的关键信息是否完整？ | 逐一检查原文中的关键事实/数据/结论在压缩结果中是否存在 |
| **噪声去除** | 与压缩目标无关的内容是否被去除？ | 检查压缩结果中是否残留与目标无关的句子或段落 |
| **忠实度** | 压缩结果是否忠于原文？ | 检查是否存在数据篡改、语义扭曲、无中生有 |

> "关键信息"的定义始终以 `compression_objective` 为准。与目标无关的内容被去除是加分项。

### 评分标准（0-5 分，保留一位小数）

| 分值 | 信息保留 | 噪声去除 | 忠实度 |
|------|---------|---------|--------|
| **5.0** | 关键事实/数据/结论零丢失 | 无关内容全部去除 | 零失真，所有表述可溯源到原文 |
| **4.0–4.5** | 核心事实完整，丢失≤1处次要细节（如修饰语、背景补充） | 无关内容基本去除，残留≤1句 | 无实质失真，措辞可能微调但语义一致 |
| **3.0–3.5** | 核心结论保留，但丢失1-2处支撑论据或具体数据 | 有2-3句与目标明显无关的内容残留 | 有轻微表述偏差但不改变结论方向 |
| **2.0–2.5** | 丢失≥1个核心事实或关键数据点 | 大段无关内容残留（压缩率<30%），或几乎未压缩 | 有≥1处事实性偏差（数字错误、因果倒置等） |
| **1.0–1.5** | 多个核心事实丢失，仅剩碎片信息 | 噪声占比仍>50% | 多处失真或对原文的重新编造 |
| **0.0–0.5** | 核心信息完全丢失 | — | 内容与原文无关，或严重幻觉 |

> 半分适用于效果介于两个整分档位之间的情况（如 3.5 = 接近 4 但有一处明显缺陷）。

### 问题类型标签

每条评估结果输出一个或多个问题标签。无问题时输出 `["ok"]`：

| 标签 | 判定条件 | 典型表现 |
|------|---------|---------|
| `ok` | 三维度均无明显问题 | 分数≥4.0 的正常情况 |
| `over_compressed` | 信息保留维度失分：与目标相关的关键信息被删除 | 关键数据点、核心结论、必要上下文被去掉 |
| `under_compressed` | 噪声去除维度失分：大量与目标无关的内容残留 | 压缩后与原文长度接近，无关段落原样保留 |
| `info_distorted` | 忠实度维度失分：原文信息的语义被改变 | 数字被改错、因果关系倒置、程度词被替换（"下降"→"大幅下降"） |
| `hallucinated` | 忠实度维度失分：出现原文中不存在的内容 | 编造了原文未提及的数据、人名、结论 |
| `context_broken` | 压缩导致表达不完整，产生歧义或误导 | 句子被截断、指代关系丢失、条件句只保留结论不保留前提 |

> 多个标签可同时出现（如 `["over_compressed", "context_broken"]`）。

### 执行 SOP

1. **读取 prompt 模板**：从 `.claude/skills/compression-scoring/prompt.md` 读取 LLM judge prompt 模板
2. **填充变量**：将 `{compression_objective}`、`{input_text}`、`{output_text}` 替换为实际值
3. **调用 LLM**：使用 `client.judge_json(prompt)` 获取评分结果
4. **校验输出**：score 截断到 [0.0, 5.0]，issues 校验为合法标签列表
5. **构造 EvalResult**

### 字段映射与 EvalResult 构造

```python
EvalResult(
    eval_id=item.eval_id,
    operator="compression-evaluation",
    prediction=raw_score,               # LLM 给出的原始分数（float, 0.0-5.0）
    expected=item.eval_item.expected,   # 人工标注（如有）
    score=raw_score / 5.0,             # 归一化到 0-1
    passed=(raw_score >= 3.0),         # 3.0 及以上视为通过
    reasoning=llm_reasoning,
    llm_prompt=call_info["prompt"],
    llm_raw_response=call_info["response"],
    latency_ms=call_info["latency_ms"],
    metadata={"issues": issues},        # 问题标签列表写入 metadata
)
```

### 可用脚本工具

`scripts/metrics.py` 提供 `compute_compression_metrics(results)` 函数，计算：
- 平均分、中位数、最高/最低分
- 分数分布（0-1、1-2、2-3、3-4、4-5 各区间计数）
- 各问题标签的出现频次
- 通过率（score >= 3.0）

### 输出规范

OperatorResults.metrics 应包含：
```json
{
  "avg_score": 3.4,
  "median_score": 3.5,
  "min_score": 0.5,
  "max_score": 5.0,
  "pass_rate": 0.72,
  "score_distribution": {
    "0_to_1": 5,
    "1_to_2": 12,
    "2_to_3": 28,
    "3_to_4": 45,
    "4_to_5": 34
  },
  "issue_distribution": {
    "ok": 34,
    "over_compressed": 28,
    "under_compressed": 15,
    "info_distorted": 10,
    "hallucinated": 3,
    "context_broken": 12
  },
  "total": 124
}
```
