---
name: citation-check
description: 溯源核查能力——校验输出中的溯源标记 URL 有效性 + LLM 判定引用内容忠实度
user-invokable: false
---

## 溯源核查方法论

### 评估目标

评估大模型在生成内容时「引用原文 + 输出溯源链接」的能力。每个溯源标记（citation）是一条独立的评估样本。

### 两层评估

#### 第一层：URL 有效性（代码判定，无需 LLM）

检查溯源标记中的 URL 是否真实存在于输入 sources 中。

- data-prep 阶段已在 `metadata.url_valid` 中标注
- `url_valid == False` 的项直接标记 prediction="url_invalid"，score=0.0
- 不调用 LLM，节省 token

#### 第二层：内容忠实度（LLM judge）

对 URL 有效的 citation，用 LLM 判断输出内容是否被源文档支撑。

三分类判定：
- `supported` — 输出内容有源文档依据支撑
- `contradicted` — 输出内容与源文档矛盾
- `fabricated` — 输出内容在源文档中找不到任何依据（无中生有）

### 执行 SOP

1. **读取 prompt 模板**：从 `.claude/skills/citation-check/prompt.md` 读取 LLM judge prompt
2. **遍历每条 citation**：
   - URL 无效 → 直接标记，不调用 LLM
   - URL 有效 → 填充 `{source_chunks}` 和 `{cited_text}`，调用 `client.judge_json(prompt)`
3. **校验输出**：verdict 必须是 supported/contradicted/fabricated 之一
4. **构造 EvalResult**

### EvalResult 映射

| 字段 | 值 |
|------|-----|
| `prediction` | `"supported"` / `"contradicted"` / `"fabricated"` / `"url_invalid"` |
| `score` | 1.0 if supported, 0.0 otherwise |
| `passed` | verdict == "supported" |
| `reasoning` | LLM 判断理由（url_invalid 时为 "溯源 URL 在输入 sources 中不存在"）|

### 可用脚本工具

`scripts/metrics.py` 提供 `compute_citation_check_metrics(results)` 函数，计算：
- URL 有效率
- 内容忠实度（faithfulness_rate）
- 幻觉率（hallucination_rate）
- 各类别分布（supported / contradicted / fabricated）

### 输出规范

OperatorResults.metrics 应包含：
```json
{
  "total": 164,
  "url_valid_count": 162,
  "url_invalid_count": 2,
  "url_valid_rate": 0.9878,
  "verdict_distribution": {
    "supported": 150,
    "contradicted": 5,
    "fabricated": 7
  },
  "faithfulness_rate": 0.9259,
  "hallucination_rate": 0.0741
}
```
