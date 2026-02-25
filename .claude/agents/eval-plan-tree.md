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

**关键字段语义：**
- `output_text` = **待评估的规划步骤**（支持 JSON / YAML / Markdown 有序和无序列表）
- `input_text` = **用户原始查询上下文**（可为纯字符串，或 `{"user_query": "...", "current_time": "..."}` 格式）
- `metadata.query_id` = **盲评分组键**（相同 query_id 的方案合并为一次 LLM 调用）
- `metadata.model_name` = **方案标识**（如"方案1"，用于 LLM 输出对应）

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

### 2. 按 query_id 分组（盲评）

```python
from collections import defaultdict

groups = defaultdict(list)
for item in batch.items:
    qid = item.eval_item.metadata.get("query_id", item.eval_id)  # 无 query_id 则单独一组
    groups[qid].append(item)
```

### 3. 对每组执行评估

对每个分组（1 个或多个方案）：

#### 3a. 脚本检测环形依赖（dag-cycle-detection skill）

```python
cycle_results = []
for item in group_items:
    result = check_plan(item.eval_item.output_text)
    cycle_results.append(result)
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

# 用第一条的 input_text 作为查询上下文（同组内相同）
user_query, current_time = extract_query_context(group_items[0].eval_item.input_text)
```

#### 3c. 构造 plans_block

`plans_block` 始终使用 `output_text` 的**原始内容**传给 LLM，LLM 能直接读懂各种格式。
对于 JSON/YAML 格式，额外重新格式化为更易读的 YAML-like 结构（可选增强可读性）。

```python
plans_block = ""
for i, item in enumerate(group_items):
    plan_label = item.eval_item.metadata.get("model_name", f"方案{i+1}")
    plans_block += f"\n=== 方案: {plan_label} ===\n"

    # 尝试结构化展示；失败则直接用原始文本
    try:
        steps, fmt, _ = parse_steps_multifmt(item.eval_item.output_text)
        if fmt in ("json", "yaml"):
            for step in steps:
                deps = step.get("dependencies", [])
                plans_block += f"- step_id: {step['step_id']}\n"
                plans_block += f"  instruction: \"{step['instruction']}\"\n"
                plans_block += f"  dependencies: {deps}\n"
        else:
            # Markdown 等格式直接原文展示
            plans_block += item.eval_item.output_text.strip() + "\n"
    except Exception:
        # 彻底无法解析则原文传入，让 LLM 自己理解
        plans_block += item.eval_item.output_text.strip() + "\n"
```

#### 3d. 构造 cycle_hint（有环时提示 LLM）

只在 `cycle_detectable=True` 且 `has_cycle=True` 时提示 LLM。
Markdown 等无依赖信息的格式（`cycle_detectable=False`）不提示。

```python
cycle_hints = []
for i, item in enumerate(group_items):
    cr = cycle_results[i]
    if cr.get("cycle_detectable", False) and cr["has_cycle"] and not cr.get("parse_error"):
        plan_label = item.eval_item.metadata.get("model_name", f"方案{i+1}")
        path = cr.get("cycle_path", [])
        path_str = " → ".join(str(p) for p in path) if path else "未知"
        cycle_hints.append(f"⚠ {plan_label} 已检测到循环依赖（路径：{path_str}）。")

if cycle_hints:
    cycle_hint = "> **注意（脚本预检结果）**：\n" + "\n".join(f"> {h}" for h in cycle_hints)
    cycle_hint += "\n> 包含循环依赖的方案，其「逻辑依赖性」维度**必须**评为 0.0，无例外。"
else:
    cycle_hint = ""
```

#### 3e. 调用 LLM 打分（plan-tree-scoring skill）

从 `plan-tree-scoring` SKILL.md 中获取完整 prompt 模板，填入以下变量：
- `{current_time}` ← `current_time`（空时填"未知"）
- `{user_query}` ← `user_query`
- `{plans_block}` ← 构造的 plans_block
- `{cycle_hint}` ← 构造的 cycle_hint（无环时为空字符串）

```python
# 调用 LLM
llm_response, call_info = client.judge_json(prompt)
evaluations = llm_response.get("evaluations", [])
```

#### 3f. 合并结果，构造 EvalResult

将 LLM 返回的每个方案评估结果，按 `model_name` 匹配回对应的 RoutedItem：

```python
# 建立 model_name → item 的映射
name_to_item = {
    item.eval_item.metadata.get("model_name", f"方案{i+1}"): (item, cycle_results[i])
    for i, item in enumerate(group_items)
}

for eval_entry in evaluations:
    model_name = eval_entry["model_name"]
    item, cycle_res = name_to_item.get(model_name, (None, None))
    if item is None:
        continue

    dims = eval_entry["evaluation"]
    prediction = {
        "intent_completeness": dims["intent_completeness"]["score"],
        "logical_dependency": dims["logical_dependency"]["score"],
        "financial_validity": dims["financial_validity"]["score"],
        "parallelism_efficiency": dims["parallelism_efficiency"]["score"],
        "instruction_executability": dims["instruction_executability"]["score"],
        "has_cycle": cycle_res["has_cycle"],
        "cycle_path": cycle_res.get("cycle_path", []),
    }
    overall_score = eval_entry["overall_score"]
    reasoning = eval_entry.get("suggestion", "")

    # 仅在 cycle_detectable=True 且 has_cycle=True 时强制覆盖 logical_dependency = 0.0
    # Markdown 等无依赖信息格式（cycle_detectable=False）不覆盖，由 LLM 自行判断
    if cycle_res["has_cycle"] and cycle_res.get("cycle_detectable", True):
        prediction["logical_dependency"] = 0.0
        dim_vals = [prediction[d] for d in PLAN_TREE_DIMENSIONS]
        overall_score = round(sum(dim_vals) / len(dim_vals), 1)

    # passed 判定：overall >= 3.0 且所有维度 >= 2.0
    dim_vals = [prediction[d] for d in PLAN_TREE_DIMENSIONS]
    passed = (overall_score >= 3.0) and all(v >= 2.0 for v in dim_vals)

    results.append(EvalResult(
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
    ))
```

### 4. 处理 LLM 失败的情况

若 `judge_json` 抛出异常或返回格式错误，对该组所有方案创建 FAILED 状态的 EvalResult：

```python
results.append(EvalResult(
    eval_id=item.eval_id,
    operator="plan-tree-evaluation",
    score=0.0,
    passed=False,
    status=EvalStatus.FAILED,
    error_message=str(e),
))
```

### 5. 计算指标并输出

```python
from scripts.metrics import compute_plan_tree_metrics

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
