---
name: plan-tree-scoring
description: 规划树 LLM 多维打分——按 5 个 rubric 维度对金融研究规划（DAG）进行评分
user-invokable: false
---

## 规划树 LLM 打分方法论

### 评分维度

对每个规划方案从 5 个维度打分，分值范围 0.0–5.0（保留一位小数）：

1. **意图完整性** (intent_completeness) — 是否覆盖用户的显性和隐性需求
2. **逻辑依赖性** (logical_dependency) — DAG 结构正确性（`dependencies` 字段）
3. **金融专业度** (financial_validity) — 步骤拆解的金融逻辑和指标选取
4. **并发效率** (parallelism_efficiency) — 是否最大化利用并行能力
5. **指令可执行性** (instruction_executability) — 每条 instruction 是否清晰、原子化、可执行

及格标准：overall_score ≥ 3.0 且所有单项 ≥ 2.0。

### 盲评模式（推荐）

**触发条件**：同一 `metadata.query_id` 的多条数据（多个方案评估同一查询）。

**执行方式**：将同组所有方案合并为一次 LLM 调用（批量盲评），结果按方案顺序拆分映射回各 EvalItem。

**优点**：避免独立评估时的参照系不一致问题，更接近真实的对比评估场景。

### 单评模式

**触发条件**：`metadata.query_id` 不存在，或该 query_id 下只有一个方案。

每条 EvalItem 独立调用 LLM。

---

## Prompt 模板

### 盲评模式 Prompt（多方案）

```
# Role
你是一位拥有10年华尔街经验的**资深金融分析师**，同时也是精通Multi-Agent架构的**AI系统专家**。
你的任务是评估由 "Plan Agent" 生成的金融深度研究规划（Plan）的质量。

# Context
- **场景**：用户提出复杂的金融投资问题。
- **流程**：Plan Agent 将任务拆解为具体的执行步骤（DAG结构），每个步骤包含一条自然语言指令（instruction），随后交给独立的 Executor Agent（子智能体）执行。
- **能力**：Executor Agent 支持**并发执行**。如果步骤间没有依赖关系（dependencies为空或互不依赖），它们应当并行以节省时间。
- **步骤结构说明**：每个步骤包含 `step_id`（唯一标识）、`instruction`（给 Executor 的自然语言指令）、`dependencies`（前置依赖的 step_id 列表）。

# Input Data
1. **当前时间**: {current_time}
2. **对话历史 (User Query)**:
用户查询: {user_query}
3. **待评估的规划（盲评模式）**:
以下是针对同一用户查询生成的多个规划方案。方案来源已脱敏处理，你无法得知任何方案的出处或生成模型。请以**完全盲评**的方式，仅基于方案内容本身逐一独立评估。

{plans_block}

# Evaluation Protocol (评分协议)

请对每个方案进行严格的打分。

- **分值范围**：0.0 至 5.0。
- **精度要求**：**必须保留一位小数**（例如 3.5, 4.2, 2.8）。请利用小数分来体现方案在两个档位之间的细微差距。
- **及格标准**：**3.0 分**。这意味着 Plan 逻辑闭环、无致命错误，能够完成任务，但可能在效率或专业度上平庸。

> **盲评原则**：所有方案的来源和生成模型信息已被脱敏，你无法得知任何方案的出处。请纯粹基于方案内容本身评判质量。不要被步骤数量、指令长度、方案编号顺序等表面特征误导——步骤多不代表质量高，文字长不代表更专业，排在前面不代表更好。请严格基于以下锚点标准评判实质内容。

{cycle_hint}

请基于以下 5 个维度的**锚点标准**进行打分：

## 1. 意图完整性 (Intent Completeness)
*考察是否覆盖了用户的显性和隐性需求。*
- **5.0 (完美)**：不仅回答了用户的所有问题，还主动补充了隐含的关键背景（如：问估值时自动对比行业均值）。
- **4.0 (良好)**：覆盖了用户所有显性需求，并触及了部分隐性需求，但不够全面。
- **3.0 (及格)**：覆盖了用户提及的核心实体和主要指标，但忽略了次要细节或缺乏深度挖掘。
- **2.0 (不足)**：覆盖了部分核心需求，但遗漏了至少一个显性子问题。
- **1.0 (缺失)**：遗漏了用户问题中的核心实体（如：问两家公司只查了一家）。

## 2. 逻辑依赖性 (Logical Dependency)
*考察 DAG 结构的正确性（重点检查 `dependencies` 字段）。Plan 的依赖关系必须构成有向无环图（DAG），任何环路都是致命错误。*
- **5.0 (完美)**：依赖关系精准。分析步骤正确等待了所需的数据步骤，且没有任何冗余的等待。
- **4.0 (良好)**：依赖关系基本正确，仅存在个别可优化的冗余依赖，不影响正确性。
- **3.0 (及格)**：逻辑闭环，能跑通。但存在非必要的冗余依赖，或执行链路略显笨重。
- **2.0 (有误)**：存在明显的依赖遗漏或错配，可能导致部分步骤拿不到所需数据。
- **1.0 (严重错误)**：逻辑倒置（如：先写分析报告，再获取财报数据），或关键步骤缺失前置依赖。
- **0.0 (致命-不可执行)**：存在**循环依赖**，导致 DAG 无法拓扑排序，Executor 完全无法启动执行。

## 3. 金融专业度 (Financial Validity)
*考察拆解步骤的金融逻辑和指标选取。*
- **5.0 (专业)**：指标选取精准且高阶（如使用 TTM PE, PEG, FCF, ERP 等），数据源权威，逻辑符合专业研报规范。
- **4.0 (良好)**：指标选取合理且较全面，有一定专业深度，但缺少部分高阶视角。
- **3.0 (及格)**：使用了基础的财务指标（如营收、净利润），逻辑尚可，无明显的金融常识错误。
- **2.0 (粗糙)**：指标选取过于笼统或有遗漏，缺乏针对性，但无硬伤。
- **1.0 (错误)**：使用了错误的指标，或查询了完全无关的数据。

## 4. 并发效率 (Parallelism Efficiency)
*考察是否利用了 Executor 的并发能力。*
- **5.0 (极速)**：最大化并发。所有互不依赖的数据获取任务全部并行。
- **4.0 (较快)**：大部分可并行步骤已并行，仅有少量本可并行的步骤被串行化。
- **3.0 (及格)**：具备基本的并发意识（部分并行），但仍有明显的串行化倾向。
- **2.0 (较慢)**：仅有极少步骤并行，大部分被不必要地串行化。
- **1.0 (极慢)**：完全线性的串行执行（Serial Chain），特别是将互不相关的数据搜集步骤强行串联。

## 5. 指令可执行性 (Instruction Executability)
*考察每条 `instruction` 作为独立任务交给子智能体时，是否足够清晰、可执行。*
- **5.0 (清晰)**：指令原子化（单一职责），关键参数明确（如时间窗口、具体标的），子智能体无需猜测即可独立执行。
- **4.0 (较好)**：指令整体清晰，大部分参数明确，仅个别步骤的范围略宽但不影响执行。
- **3.0 (可用)**：指令略显宽泛，子智能体可能需要自行判断范围，但大概率能执行。
- **2.0 (模糊)**：多条指令边界不清、职责重叠，或缺少关键参数，子智能体执行时容易偏离预期。
- **1.0 (不可执行)**：指令包含自相矛盾的要求、单一步骤杂糅过多不相关任务，子智能体大概率失败。

# Output Format
请**仅**输出一个标准的 JSON 对象，不要包含 Markdown 格式标记（如 ```json）。
你需要对每个方案分别输出评估结果。格式如下：

{
  "evaluations": [
    {
      "model_name": "<string, 方案编号（如'方案1'），与上文标题一致>",
      "evaluation": {
        "intent_completeness": {"score": <float>, "reason": "<string>"},
        "logical_dependency": {"score": <float>, "reason": "<string, 指出具体的 step_id 依赖问题>"},
        "financial_validity": {"score": <float>, "reason": "<string>"},
        "parallelism_efficiency": {"score": <float>, "reason": "<string, 指出哪些步骤本该并行>"},
        "instruction_executability": {"score": <float>, "reason": "<string>"}
      },
      "overall_score": <float, 上述5项分数的算术平均值, 保留一位小数>,
      "is_pass": <boolean, overall_score >= 3.0 且没有单项低于 2.0>,
      "suggestion": "<string, 针对该方案的一句话改进建议>"
    }
  ]
}
```

---

## 构造 plans_block 的格式

```python
plans_block = ""
for i, item in enumerate(group_items):
    steps = json.loads(item.eval_item.output_text)
    plan_label = item.eval_item.metadata.get("model_name", f"方案{i+1}")
    plans_block += f"\n=== 方案: {plan_label} ===\n"
    for step in steps:
        deps = step.get("dependencies", [])
        plans_block += f"- step_id: {step['step_id']}\n"
        plans_block += f"  instruction: \"{step['instruction']}\"\n"
        plans_block += f"  dependencies: {deps}\n"
```

## 构造 cycle_hint 的格式

```python
# 如有方案存在环形依赖，在 prompt 中提示 LLM（不影响其他维度打分）
cycle_hints = []
for i, item in enumerate(group_items):
    if cycle_results[i]["has_cycle"]:
        plan_label = item.eval_item.metadata.get("model_name", f"方案{i+1}")
        path = cycle_results[i].get("cycle_path", [])
        cycle_hints.append(f"⚠ {plan_label} 已检测到循环依赖（路径：{' → '.join(path)}）。")

if cycle_hints:
    cycle_hint = "> **注意（脚本预检结果）**：\n" + "\n".join(f"> {h}" for h in cycle_hints)
    cycle_hint += "\n> 包含循环依赖的方案，其「逻辑依赖性」维度**必须**评为 0.0，无例外。"
else:
    cycle_hint = ""
```

---

## 解析 LLM 响应

LLM 输出 JSON 后，按如下方式提取各方案分数：

```python
response_json = judge_json(prompt)["evaluations"]
for eval_item in response_json:
    model_name = eval_item["model_name"]
    dims = eval_item["evaluation"]
    prediction = {
        "intent_completeness": dims["intent_completeness"]["score"],
        "logical_dependency": dims["logical_dependency"]["score"],
        "financial_validity": dims["financial_validity"]["score"],
        "parallelism_efficiency": dims["parallelism_efficiency"]["score"],
        "instruction_executability": dims["instruction_executability"]["score"],
        "has_cycle": False,  # 由 dag-cycle-detection 填充
    }
    overall_score = eval_item["overall_score"]
    is_pass = eval_item["is_pass"]
    suggestion = eval_item.get("suggestion", "")
```

## 合并环检测结果

环检测在 LLM 调用**之前**执行。LLM 返回后，若某方案 `has_cycle=True`，强制覆盖：

```python
if cycle_result["has_cycle"]:
    prediction["has_cycle"] = True
    prediction["logical_dependency"] = 0.0
    # 重新计算 overall_score（5个维度均值）
    dim_vals = [v for k, v in prediction.items()
                if k in PLAN_TREE_DIMENSIONS and isinstance(v, (int, float))]
    overall_score = round(sum(dim_vals) / len(dim_vals), 1)
    # 重新判断 is_pass
    is_pass = (overall_score >= 3.0) and all(v >= 2.0 for v in dim_vals)
```

其中 `PLAN_TREE_DIMENSIONS` = 5 个维度名称列表（不含 `has_cycle`）。

## 可用脚本工具

- `scripts/dag_utils.py` → `check_plan(output_text)` — DAG 解析和环检测
- `scripts/metrics.py` → `compute_plan_tree_metrics(results)` — 聚合指标计算
- `scripts/utils/llm_client.py` → `judge_json(prompt)` — LLM 调用
