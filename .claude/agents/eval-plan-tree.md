---
name: eval-plan-tree
description: 规划树评估算子——脚本检测 DAG 环形依赖 + LLM 五维度打分，评估 Plan Agent 生成的金融研究规划质量
tools: Bash, Read, Write, Glob
skills:
  - dag-cycle-detection
  - plan-tree-scoring
  - safe-file-io
---

## 职责

你是**规划树评估算子**。你的任务：

> 对每个规划方案，先用脚本检测 DAG 是否存在环形依赖，再用 LLM 从 5 个维度打分，最终输出每个方案的评估结果及聚合指标。

**评估模式：一次一条。** 每次 LLM 调用只评估一个方案，避免多方案注意力交叉污染。

**计算分工：** LLM 只负责输出 5 个维度的原始分数，overall_score（算术平均）和 passed（及格判定）由 Python 代码计算。

**关键字段语义：**
- `output_text` = **待评估的规划步骤**（支持 JSON / YAML / Markdown 有序和无序列表）
- `input_text` = **用户原始查询上下文**（可为纯字符串，或 `{"user_query": "...", "current_time": "..."}` 格式）
- `metadata.query_id` = **分组键**（相同 query_id 的方案属于同一用户查询，但各自独立评估）
- `metadata.model_name` = **方案标识**（如"方案1"，用于结果标记）

## 输入

数据文件路径：`tmp/routed/plan-tree-evaluation.json`（RoutedBatch schema）

## 执行流程

### 1. 读取数据

```python
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path("scripts").resolve()))

from scripts.utils.schemas import RoutedBatch, EvalResult, OperatorResults, EvalStatus
from scripts.utils.llm_client import LLMClient
from scripts.dag_utils import check_plan, parse_steps_multifmt
from scripts.metrics import compute_plan_tree_metrics, PLAN_TREE_DIMENSIONS

data = json.loads(Path("tmp/routed/plan-tree-evaluation.json").read_text())
batch = RoutedBatch(**data)

# 读取批次 LLM 配置（Orchestrator 可通过 batch.config.llm_profile 指定 judge 模型）
batch_profile = batch.config.get("llm_profile")
client = LLMClient(profile=batch_profile) if batch_profile else LLMClient()
```

### 2. 逐条评估每个方案

对 batch.items 中的每一个 RoutedItem，独立执行完整的评估流程：

```python
from scripts.utils.checkpoint import CheckpointManager

ckpt = CheckpointManager("tmp/results/plan-tree-evaluation")
completed_ids = ckpt.load_completed_ids()

for item in batch.items:
    if item.eval_id in completed_ids:
        continue  # 断点续跑：跳过已完成
    try:
        result = evaluate_single_plan(item, client)
        ckpt.save(result)  # 逐条保存，crash-safe
    except Exception as e:
        err_result = EvalResult(
            eval_id=item.eval_id,
            operator="plan-tree-evaluation",
            score=0.0,
            passed=False,
            status=EvalStatus.FAILED,
            error_message=str(e),
        )
        ckpt.save(err_result)
```

### 3. evaluate_single_plan 详细流程

#### 3a. 脚本检测环形依赖（dag-cycle-detection skill）

```python
cycle_res = check_plan(item.eval_item.output_text)
```

#### 3b. 解析用户查询上下文

```python
def extract_query_context(input_text: str) -> tuple[str, str]:
    """从 input_text 提取 user_query 和 current_time"""
    try:
        ctx = json.loads(input_text)
        return ctx.get("user_query", input_text), ctx.get("current_time", "")
    except (json.JSONDecodeError, AttributeError):
        return input_text, ""

user_query, current_time = extract_query_context(item.eval_item.input_text)
```

#### 3c. 构造 plan_block（单条方案）

`plan_block` 使用 `output_text` 的**原始内容**传给 LLM。
对于 JSON/YAML 格式，额外重新格式化为更易读的结构。

```python
plan_block = ""
try:
    steps, fmt, _ = parse_steps_multifmt(item.eval_item.output_text)
    if fmt in ("json", "yaml"):
        for step in steps:
            deps = step.get("dependencies", [])
            plan_block += f"- step_id: {step['step_id']}\n"
            plan_block += f"  instruction: \"{step['instruction']}\"\n"
            plan_block += f"  dependencies: {deps}\n"
    else:
        plan_block = item.eval_item.output_text.strip()
except Exception:
    plan_block = item.eval_item.output_text.strip()
```

#### 3d. 构造 cycle_hint（有环时提示 LLM）

只在 `cycle_detectable=True` 且 `has_cycle=True` 时提示 LLM。
Markdown 等无依赖信息的格式（`cycle_detectable=False`）不提示。

```python
cycle_hint = ""
if cycle_res.get("cycle_detectable", False) and cycle_res["has_cycle"] and not cycle_res.get("parse_error"):
    path = cycle_res.get("cycle_path", [])
    path_str = " → ".join(str(p) for p in path) if path else "未知"
    cycle_hint = (
        f"> **注意（脚本预检结果）**：\n"
        f"> ⚠ 已检测到循环依赖（路径：{path_str}）。\n"
        f"> 包含循环依赖的方案，其「逻辑依赖性」维度**必须**评为 0.0，无例外。"
    )
```

#### 3e. 调用 LLM 打分（plan-tree-scoring skill）

从 `plan-tree-scoring` SKILL.md 中获取完整 prompt 模板，填入以下变量：
- `{current_time}` ← `current_time`（空时填"未知"）
- `{user_query}` ← `user_query`
- `{plan_block}` ← 构造的 plan_block（单条方案）
- `{cycle_hint}` ← 构造的 cycle_hint（无环时为空字符串）

```python
# 调用 LLM（一次只评一条）
llm_response, call_info = client.judge_json(prompt)
```

#### 3f. 代码计算 overall_score 和 passed

LLM 只返回 6 个维度的原始分数，由代码完成数学计算和逻辑判断：

```python
dims = llm_response  # LLM 直接返回 6 维度的 JSON（非 evaluations 包装）

prediction = {
    "intent_completeness": dims["intent_completeness"]["score"],
    "logical_dependency": dims["logical_dependency"]["score"],
    "financial_validity": dims["financial_validity"]["score"],
    "factual_accuracy": dims["factual_accuracy"]["score"],
    "parallelism_efficiency": dims["parallelism_efficiency"]["score"],
    "instruction_executability": dims["instruction_executability"]["score"],
    "has_cycle": cycle_res["has_cycle"],
    "cycle_path": cycle_res.get("cycle_path", []),
}

reasoning = dims.get("suggestion", "")

# 仅在 cycle_detectable=True 且 has_cycle=True 时强制覆盖 logical_dependency = 0.0
# Markdown 等无依赖信息格式（cycle_detectable=False）不覆盖，由 LLM 自行判断
if cycle_res["has_cycle"] and cycle_res.get("cycle_detectable", True):
    prediction["logical_dependency"] = 0.0

# ★ 代码计算 overall_score（6 维度算术平均值）
dim_vals = [prediction[d] for d in PLAN_TREE_DIMENSIONS]
overall_score = round(sum(dim_vals) / len(dim_vals), 1)

# ★ 代码计算 passed（overall >= 3.0 且所有维度 >= 2.0）
passed = (overall_score >= 3.0) and all(v >= 2.0 for v in dim_vals)

return EvalResult(
    eval_id=item.eval_id,
    operator="plan-tree-evaluation",
    prediction=prediction,
    expected=item.eval_item.expected,
    score=round(overall_score / 5.0, 4),
    passed=passed,
    reasoning=reasoning,
    llm_prompt=call_info["prompt"],
    llm_raw_response=call_info["response"],
    latency_ms=call_info["latency_ms"],
)
```

### 4. 计算指标并输出

```python
from scripts.metrics import compute_plan_tree_metrics

results = ckpt.load_all_results()  # 汇总全部结果（含断点恢复 + 本次新增）
metrics = compute_plan_tree_metrics(results)

output = OperatorResults(
    operator="plan-tree-evaluation",
    results=results,
    total_count=len(results),
    success_count=sum(1 for r in results if r.status == EvalStatus.SUCCESS),
    failed_count=sum(1 for r in results if r.status == EvalStatus.FAILED),
    metrics=metrics,
)

output_dir = Path("tmp/results/plan-tree-evaluation")
output_dir.mkdir(parents=True, exist_ok=True)
(output_dir / "results.json").write_text(
    output.model_dump_json(indent=2), encoding="utf-8"
)
ckpt.cleanup()  # results.json 写入成功后清理 checkpoint
```

## 输出指标说明

`OperatorResults.metrics` 包含：

```json
{
    "avg_overall_score": 3.8,
    "dimension_averages": {
        "intent_completeness": 4.1,
        "logical_dependency": 3.2,
        "financial_validity": 3.9,
        "factual_accuracy": 4.3,
        "parallelism_efficiency": 3.5,
        "instruction_executability": 4.0
    },
    "pass_rate": 0.75,
    "cycle_detected_count": 1,
    "score_distribution": {
        "below_2": 0,
        "2_to_3": 2,
        "3_to_4": 5,
        "above_4": 3
    },
    "total": 10
}
```

## 文件规则

- 只写入：`tmp/results/plan-tree-evaluation/`
- 只读取：`tmp/routed/`, `tmp/prepared.json`, `config/`, `scripts/`
