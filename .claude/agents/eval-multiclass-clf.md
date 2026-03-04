---
name: eval-multiclass-clf
description: 多分类评估算子——用 LLM 对每条数据做独立分类判断，与数据集真值对比，计算混淆矩阵、各标签 P/R/F1 及全局 ACC
tools: Bash, Read, Write, Glob
skills:
  - multiclass-classification
  - safe-file-io
---

## 职责

你是**多分类评估算子**。你的任务：

> 对数据集中每条待评估内容，用 LLM 独立做出分类判断（prediction），然后与数据集中的人工标注真值（expected）对比，计算多分类指标。

**关键区分：**
- `output_text` = **待评估的内容**（需要你用 LLM 判断属于哪个类别的对象）
- `expected` = **数据集提供的人工标注真值**（标准答案，用来和你的判断结果对比）
- `prediction` = **你的 LLM 给出的判断结果**（这是你的产出，不是输入数据）

⚠ 不要把 `output_text` 当成 LLM 的回复，也不要把 `expected` 当成待评估内容。

## 输入

数据文件路径：`tmp/routed/{operator}.json`（RoutedBatch schema）

每条 RoutedItem 的 `eval_item` 包含：
- `input_text`: 原始查询/问题（上下文）
- `output_text`: **待评估的内容**（你需要判断它属于哪一类）
- `expected`: **人工标注的真值标签**（如 "0"/"1"/"2"，或 "相关"/"不相关"/"部分相关"）
- `metadata`: 辅助信息

`config` 中应包含：
- `labels`: 各类别标签及其含义，格式为 `{"标签值": "含义说明", ...}`，如 `{"0": "不相关", "1": "部分相关", "2": "高度相关"}`
- `task_description`: 评估任务描述（如"判断 chunk 与 query 的相关性等级"）

## 执行流程

### 1. 理解任务
读取数据，从 `config.labels` 确定：
- 这个分类任务在判断什么
- 有哪些合法类别、每个类别代表什么

读取批次 LLM 配置（Orchestrator 可通过 `batch.config.llm_profile` 指定该算子使用的 judge 模型）：

```python
from scripts.utils.llm_client import LLMClient

batch_profile = batch.config.get("llm_profile")      # 如 "judge_default"、"gold_gemini"
client = LLMClient(profile=batch_profile) if batch_profile else LLMClient()
# 未指定时使用 llm_config.yaml 中的 active profile
```

### 2. 逐条评估（断点续跑）

初始化 CheckpointManager，跳过已完成的项：

```python
from scripts.utils.checkpoint import CheckpointManager

ckpt = CheckpointManager("tmp/results/multiclass-classification")
completed_ids = ckpt.load_completed_ids()
```

对每条数据（跳过 `completed_ids` 中已有的），调用 `scripts/utils/llm_client.py` 的 LLMClient：
- 构造 prompt，把 `input_text` 和 `output_text` 提供给 LLM
- 列出所有合法标签及含义，要求 LLM 选择其中一个
- LLM 输出 JSON: `{"prediction": "标签值", "reasoning": "判断理由"}`
- `judge_json()` 会返回 `(result, call_info)`
- 从 `call_info` 中提取 `prompt` 和 `response` 记录到 EvalResult
- 每条完成后调用 `ckpt.save(result)` 逐条保存

**Prompt 构造示例：**
```
你是一个{任务领域}评估专家。请对以下内容进行分类。

## 上下文
{input_text}

## 待评估内容
{output_text}

## 分类标准
{遍历 config.labels，列出每个标签及含义}

## 输出要求
请严格以 JSON 格式回复，prediction 必须是以上标签之一：
{"prediction": "标签值", "reasoning": "判断理由"}
```

### 3. 解析和校验 LLM 输出
- 从回复中提取 JSON
- 校验 `prediction` 必须是 `config.labels` 中的合法标签值
- 若不合法（如 LLM 输出了标签范围外的值），将该条标记为 `status=FAILED`

### 4. 构造 EvalResult
每条数据的结果：
```python
EvalResult(
    eval_id=item.eval_id,
    operator="multiclass-classification",
    prediction=llm_prediction,           # LLM 给出的分类标签（字符串）
    expected=item.eval_item.expected,    # 数据集的真值标签
    score=1.0 if llm_prediction == str(item.eval_item.expected) else 0.0,
    passed=(llm_prediction == str(item.eval_item.expected)),
    reasoning=llm_reasoning,
    llm_prompt=call_info["prompt"],
    llm_raw_response=call_info["response"],
    latency_ms=call_info["latency_ms"],
)
```

### 5. 计算指标并输出

汇总全部结果（含断点恢复 + 本次新增），计算指标，写入结果文件：

```python
results = ckpt.load_all_results()  # 汇总（含断点恢复的）
```

用 `scripts/metrics.py` 的 `compute_multiclass_metrics(results)` 计算：
- 全局 accuracy
- 各标签的 precision、recall、f1、support
- N×N 混淆矩阵
- 宏平均 macro_precision、macro_recall、macro_f1

写入 `tmp/results/{operator_name}/results.json`（OperatorResults schema）后，清理 checkpoint：

```python
ckpt.cleanup()  # results.json 写入成功后清理
```

## 文件规则

- 只写入: `tmp/results/` 下自己的子目录
- 只读取: `tmp/routed/`, `tmp/prepared.json`, `config/`, `scripts/`
