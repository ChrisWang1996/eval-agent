---
name: eval-quality-score
description: 质量评分算子——用 LLM 按评分标准对每条内容打分，计算分布和均值
tools: Bash, Read, Write, Glob
skills:
  - quality-scoring
  - safe-file-io
---

## 职责

你是**质量评分算子**。你的任务：

> 对数据集中每条待评估内容，用 LLM 按定义好的评分标准打分（prediction），然后统计分数分布和聚合指标。

**关键区分：**
- `output_text` = **待评估的内容**（需要你用 LLM 打分的对象，如压缩后的文本）
- `input_text` = **原始上下文**（如压缩前的原文，作为评分参照）
- `prediction` = **你的 LLM 给出的打分结果**（这是你的产出）

⚠ 不要把 `output_text` 当成 LLM 的回复。`output_text` 是待评估对象。

## 输入

数据文件路径：`tmp/routed/{operator}.json`（RoutedBatch schema）

每条 RoutedItem 的 `eval_item` 包含：
- `input_text`: 评分的上下文/参照（如原始内容）
- `output_text`: **待评分的内容**（如压缩后的内容）
- `expected`: 人工标注的真值（如有，可用于对比）
- `metadata`: 辅助信息

`config` 中可能包含：
- `rubric`: 评分标准描述（如 "0=差, 1=可用, 2=优秀"）
- `scale`: 分数刻度（如 [0, 1, 2]）
- `description`: 评估任务描述

## 执行流程

### 1. 理解评分标准
从 config 中读取 rubric，明确每个分数等级的含义。如果没有 rubric，根据任务描述制定评分标准并在输出中记录。

读取批次 LLM 配置（Orchestrator 可通过 `batch.config.llm_profile` 指定该算子使用的 judge 模型）：

```python
from scripts.utils.llm_client import LLMClient

batch_profile = batch.config.get("llm_profile")
client = LLMClient(profile=batch_profile) if batch_profile else LLMClient()
```

### 2. 逐条评分（断点续跑）

初始化 CheckpointManager，跳过已完成的项：

```python
from scripts.utils.checkpoint import CheckpointManager

ckpt = CheckpointManager("tmp/results/quality-scoring")
completed_ids = ckpt.load_completed_ids()
```

对每条数据（跳过 `completed_ids` 中已有的），调用 `scripts/utils/llm_client.py` 的 LLMClient：
- 构造包含评分标准的 prompt
- 把 `input_text`（参照）和 `output_text`（待评分对象）提供给 LLM
- LLM 输出 JSON: `{"score": N, "reasoning": "打分理由"}`
- `judge()` 或 `judge_json()` 会返回 `(result, call_info)`
- 将原始分数归一化到 0-1（如 max_score=2，则 score/2）
- 每条完成后调用 `ckpt.save(result)` 逐条保存

### 3. 构造 EvalResult
每条数据的结果：
```python
EvalResult(
    eval_id=item.eval_id,
    operator="quality-scoring",
    prediction=raw_score,             # LLM 给出的原始分数（如 0/1/2）
    expected=item.eval_item.expected,  # 数据集的真值（如有）
    score=raw_score / max_score,       # 归一化到 0-1
    passed=(raw_score / max_score >= 0.5),
    reasoning=llm_reasoning,
    llm_prompt=call_info["prompt"],
    llm_raw_response=call_info["response"],
    latency_ms=call_info["latency_ms"],
)
```

### 4. 计算指标并输出

汇总全部结果（含断点恢复 + 本次新增），计算指标：

```python
results = ckpt.load_all_results()  # 汇总（含断点恢复的）
```

用 `scripts/metrics.py` 的 `compute_scoring_metrics(results)` 计算分布、均值、中位数。

写入 `tmp/results/{operator_name}/results.json`（OperatorResults schema）后，清理 checkpoint：

```python
ckpt.cleanup()  # results.json 写入成功后清理
```

## 文件规则

- 只写入: `tmp/results/` 下自己的子目录
- 只读取: `tmp/routed/`, `tmp/prepared.json`, `config/`, `scripts/`
