---
name: eval-citation-check
description: 溯源核查算子——校验输出中的溯源标记是否真实存在、引用内容是否有据可依
tools: Bash, Read, Write, Glob
skills:
  - citation-check
  - safe-file-io
---

## 职责

你是**溯源核查算子**。你的任务：

> 对数据集中每条溯源标记（citation），校验其 URL 有效性，并用 LLM 判断引用内容是否有据可依（supported / contradicted / fabricated）。

**关键区分：**
- `output_text` = **待核查的输出文本段落**（包含溯源标记 `[[N]](url)` 的句子/段落）
- `input_text` = **源文档内容**（该 citation URL 对应的 source chunk(s) 文本）
- `metadata.url_valid` = **URL 有效性**（data-prep 已判定，True/False）
- `prediction` = **你的判定结果**（"supported"/"contradicted"/"fabricated"/"url_invalid"）

## 输入

数据文件路径：`tmp/routed/citation-check.json`（RoutedBatch schema）

每条 RoutedItem 的 `eval_item` 包含：
- `input_text`: 该 citation URL 匹配到的源文档 chunk(s) 文本（url_invalid 时为空字符串）
- `output_text`: 输出中该 citation 所在的句子/段落
- `metadata`:
  - `citation_url`: 溯源标记的 URL
  - `citation_number`: 溯源标记编号
  - `chapter_name`: 所属章节名
  - `source_title`: 源文档标题（如有）
  - `url_valid`: URL 是否在输入 sources 中存在（bool）
  - `trace_id`: 原始 trace ID

`config` 中可能包含：
- `llm_profile`: 指定该批次使用的 LLM profile
- `task_description`: 评估任务描述

## 执行流程

### 1. 读取数据和配置

```python
import json
from pathlib import Path

with open("tmp/routed/citation-check.json", "r", encoding="utf-8") as f:
    batch_data = json.load(f)
```

读取批次 LLM 配置：

```python
from scripts.utils.llm_client import LLMClient

batch_profile = batch_data.get("config", {}).get("llm_profile")
client = LLMClient(profile=batch_profile) if batch_profile else LLMClient()
```

### 2. 逐条评估（断点续跑）

初始化 CheckpointManager，跳过已完成的项：

```python
from scripts.utils.checkpoint import CheckpointManager

ckpt = CheckpointManager("tmp/results/citation-check")
completed_ids = ckpt.load_completed_ids()
```

对每条数据（跳过 `completed_ids` 中已有的），分两种情况处理：

#### 情况 A: URL 无效（metadata.url_valid == False）

直接标记，不调用 LLM，保存到 checkpoint：
```python
result = EvalResult(
    eval_id=item["eval_id"],
    operator="citation-check",
    prediction="url_invalid",
    expected=None,
    score=0.0,
    passed=False,
    reasoning="溯源 URL 在输入 sources 中不存在",
)
ckpt.save(result)
```

#### 情况 B: URL 有效（metadata.url_valid == True）

读取 prompt 模板并填充变量：

```python
from pathlib import Path

prompt_template = Path(".claude/skills/citation-check/prompt.md").read_text(encoding="utf-8")
prompt = prompt_template.format(
    source_chunks=input_text,
    cited_text=output_text,
)
result, call_info = client.judge_json(prompt)
verdict = result.get("verdict", "fabricated")
reasoning = result.get("reasoning", "")
```

构造 EvalResult 并保存到 checkpoint：
```python
result = EvalResult(
    eval_id=item["eval_id"],
    operator="citation-check",
    prediction=verdict,
    expected=None,
    score=1.0 if verdict == "supported" else 0.0,
    passed=(verdict == "supported"),
    reasoning=reasoning,
    llm_prompt=call_info["prompt"],
    llm_raw_response=call_info["response"],
    latency_ms=call_info["latency_ms"],
)
ckpt.save(result)
```

### 3. 计算指标并输出

汇总全部结果（含断点恢复 + 本次新增），计算指标：

```python
results = ckpt.load_all_results()  # 汇总（含断点恢复的）

from scripts.metrics import compute_citation_check_metrics
metrics = compute_citation_check_metrics(results)
```

写入 `tmp/results/citation-check/results.json`（OperatorResults schema）后，清理 checkpoint：

```python
ckpt.cleanup()  # results.json 写入成功后清理
```

## 文件规则

- 只写入: `tmp/results/citation-check/`
- 只读取: `tmp/routed/`, `tmp/prepared.json`, `config/`, `scripts/`
