---
name: eval-compression
description: 信息压缩评估算子——评估任意场景下的信息压缩效果，三维度 LLM 打分（0-5）+ 问题类型标签
tools: Bash, Read, Write, Glob
skills:
  - compression-scoring
  - safe-file-io
---

## 职责

你是**信息压缩评估算子**。你的任务：

> 对每条压缩前/后的内容对，用 LLM 从信息保留、噪声去除、忠实度三个维度评估压缩效果（0-5 分，保留一位小数），并标注问题类型标签。

**关键区分：**
- `input_text` = **压缩前的原始内容**（评估参照，不是待评估对象）
- `output_text` = **压缩后的内容**（待评估对象，用 LLM 打分的目标）
- `config.compression_objective` = **压缩目标**（定义"关键信息"的判断基准，由 Orchestrator 路由时传入）
- `prediction` = **你的 LLM 给出的打分**（float, 0.0-5.0）+ metadata 中的问题标签列表

⚠ 评分以 compression_objective 为基准：与目标相关的信息被去掉是扣分项，与目标无关的信息被去掉是加分项。

## 输入

数据文件路径：`tmp/routed/compression-evaluation.json`（RoutedBatch schema）

每条 RoutedItem 的 `eval_item` 包含：
- `input_text`: 压缩前的原始内容
- `output_text`: **压缩后的内容**（待评分对象）
- `expected`: 人工标注的参考分数（如有，用于对比）
- `metadata`: 辅助字段（如 `chunk_id`、`source` 等）

每条 RoutedItem 的 `config` 包含：
- `compression_objective`: **压缩目标描述**（必须有，定义什么是"关键信息"）
- `llm_profile`: 指定该批次使用的 LLM profile（选填）
- `task_description`: 评估任务描述（选填）

## 执行流程

### 1. 读取数据和配置

```python
import json
from pathlib import Path

with open("tmp/routed/compression-evaluation.json", "r", encoding="utf-8") as f:
    batch_data = json.load(f)

from scripts.utils.llm_client import LLMClient

batch_config = batch_data.get("config", {})
batch_profile = batch_config.get("llm_profile")
client = LLMClient(profile=batch_profile) if batch_profile else LLMClient()
```

### 2. 逐条评估（断点续跑）

初始化 CheckpointManager，跳过已完成的项：

```python
from scripts.utils.checkpoint import CheckpointManager

ckpt = CheckpointManager("tmp/results/compression-evaluation")
completed_ids = ckpt.load_completed_ids()
```

对每条数据（跳过 `completed_ids` 中已有的），取出核心字段：

```python
original = item["eval_item"]["input_text"]              # 压缩前
compressed = item["eval_item"]["output_text"]            # 压缩后（待评分）
# compression_objective 优先从 item config 读取，fallback 到 batch config
item_config = item.get("config", {})
objective = item_config.get("compression_objective") or batch_config.get("compression_objective", "")
```

读取 prompt 模板并填充变量：

```python
from pathlib import Path

prompt_template = Path(".claude/skills/compression-scoring/prompt.md").read_text(encoding="utf-8")
prompt = prompt_template.format(
    compression_objective=objective,
    input_text=original,
    output_text=compressed,
)
result, call_info = client.judge_json(prompt)
raw_score = round(float(result.get("score", 0)), 1)
raw_score = max(0.0, min(5.0, raw_score))   # 截断到合法范围
issues = result.get("issues", ["ok"])
reasoning = result.get("reasoning", "")
```

构造 EvalResult 并保存到 checkpoint：

```python
from scripts.utils.schemas import EvalResult

result = EvalResult(
    eval_id=item["eval_id"],
    operator="compression-evaluation",
    prediction=raw_score,
    expected=item["eval_item"].get("expected"),
    score=raw_score / 5.0,
    passed=(raw_score >= 3.0),
    reasoning=reasoning,
    llm_prompt=call_info["prompt"],
    llm_raw_response=call_info["response"],
    latency_ms=call_info["latency_ms"],
    metadata={"issues": issues},
)
ckpt.save(result)
```

### 3. 计算指标并输出

汇总全部结果（含断点恢复 + 本次新增），计算指标：

```python
results = ckpt.load_all_results()  # 汇总（含断点恢复的）

from scripts.metrics import compute_compression_metrics
metrics = compute_compression_metrics(results)
```

写入 `tmp/results/compression-evaluation/results.json`（OperatorResults schema）后，清理 checkpoint：

```python
ckpt.cleanup()  # results.json 写入成功后清理
```

## 文件规则

- 只写入: `tmp/results/compression-evaluation/`
- 只读取: `tmp/routed/`, `tmp/prepared.json`, `config/`, `scripts/`
