---
name: plan-tree-scoring
description: 规划树 LLM 多维打分——按 5 个 rubric 维度对金融研究规划（DAG）进行评分
user-invokable: false
---

## 规划树 LLM 打分方法论

### 评分维度

对每个规划方案从 6 个维度打分，分值范围 0.0–5.0（保留一位小数）：

1. **意图完整性** (intent_completeness) — 是否覆盖用户的显性和隐性需求
2. **逻辑依赖性** (logical_dependency) — DAG 结构正确性（`dependencies` 字段）。仅评估逻辑错误或死锁，不在此扣串行化的分
3. **金融专业度** (financial_validity) — 步骤拆解的金融逻辑和指标选取
4. **事实正确性** (factual_accuracy) — 指令中硬编码的日期、实体名称、数值等参数是否与事实一致。时间错误直接 0 分
5. **并发效率** (parallelism_efficiency) — 是否最大化利用并行能力。串行化问题统一在此维度扣分
6. **指令可执行性** (instruction_executability) — 每条 instruction 是否清晰、原子化、可执行

及格标准：overall_score ≥ 3.0 且所有单项 ≥ 2.0。

### 评估模式：一次一条

每次 LLM 调用只评估**一个**方案。避免多方案注意力交叉污染（Attention Interference），确保裁判模型专注审视每棵规划树。

### 计算分工

- **LLM 负责**：输出 6 个维度的原始分数（score）和理由（reason）
- **代码负责**：计算 overall_score（算术平均）和 passed（及格判定）

LLM 不做数学计算，避免概率语言模型在小数运算上的不准确性。

### 执行 SOP

1. **读取 prompt 模板**：从 `.claude/skills/plan-tree-scoring/prompt.md` 读取
2. **遍历每条数据**：逐条处理 RoutedBatch.items
3. **运行环检测**：对当前方案调用 `scripts/dag_utils.py` 的 `check_plan(output_text)`
4. **构造 plan_block 和 cycle_hint**（见下方格式说明）
5. **填充 prompt 并调用 LLM**：`client.judge_json(prompt)`
6. **代码计算** overall_score 和 passed
7. **合并环检测结果**：若有环，强制覆盖 logical_dependency = 0.0 并重新计算
8. **构造 EvalResult**

### 构造 plan_block（单条方案）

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

### 构造 cycle_hint（单条方案）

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

### 代码计算 overall_score 和 passed

```python
# 环检测强制覆盖
if cycle_res["has_cycle"] and cycle_res.get("cycle_detectable", True):
    prediction["logical_dependency"] = 0.0

# 计算 overall_score（6 维度算术平均）
dim_vals = [prediction[d] for d in PLAN_TREE_DIMENSIONS]
overall_score = round(sum(dim_vals) / len(dim_vals), 1)

# 计算 passed（overall >= 3.0 且所有维度 >= 2.0）
passed = (overall_score >= 3.0) and all(v >= 2.0 for v in dim_vals)
```

### 解析 LLM 响应

LLM 直接返回扁平的 5 维度 JSON（不再有 evaluations 包装层）：

```python
dims = judge_json(prompt)  # 直接是 6 维度 + suggestion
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
suggestion = dims.get("suggestion", "")
```

### 可用脚本工具

- `scripts/dag_utils.py` → `check_plan(output_text)` — DAG 解析和环检测
- `scripts/dag_utils.py` → `parse_steps_multifmt(text)` — 多格式步骤解析
- `scripts/metrics.py` → `compute_plan_tree_metrics(results)` — 聚合指标计算
- `scripts/utils/llm_client.py` → `judge_json(prompt)` — LLM 调用
