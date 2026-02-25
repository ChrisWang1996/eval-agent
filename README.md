# eval-agent — 自动评估 Agent 框架

对模型输出数据进行多维度自动评估。基于算子化架构，每个评估能力封装为独立算子（agent + skills），由 Orchestrator 智能编排执行。

## 架构

```
Orchestrator (CLAUDE.md)
  ├── data-prep agent            智能数据准备（理解任意格式）
  ├── gold-gen agent             Gold Answer 生成（高质量 LLM 生成参考答案）
  ├── [路由分发]                  Orchestrator 自己完成
  ├── eval-multiclass-clf agent  多分类评估算子（并行）
  ├── eval-quality-score agent   质量评分算子（并行）
  ├── eval-plan-tree agent       规划树评估算子（DAG + LLM 5维打分）
  └── report-generator agent     智能报告生成
```

### 核心理念

- **算子是评估能力的封装**：每个算子 = agent + skill(s)，代表一种可复用的评估能力
- **Agent 不是脚本的 wrapper**：脚本是工具之一，agent 可以用脚本、写脚本、或直接用 LLM 能力
- **用户只需提供数据和需求**：Orchestrator 自主选择算子组合、规划执行方案

### 数据流

```
input/（任意格式）
  → [data-prep]        → tmp/prepared.json（标准化数据）
  → [gold-gen]         → tmp/enriched/（按需：生成参考答案）
  → [路由分发]          → tmp/routed/{operator}.json
  → [算子 agents]      → tmp/results/{operator}/results.json
  → [report-generator] → output/report.md + output/results.json
```

## 算子库

**数据准备层**（产出数据，不产出评估结果）：

| 算子 | Agent | 能力 | 适用场景 |
|------|-------|------|---------|
| Gold Answer 生成 | `gold-gen` | 调用高质量 LLM 批量生成参考答案 | 无 gold answer 时用强模型生成；可并行多版本生成再选优 |

**评估层**（产出 OperatorResults）：

| 算子 | Agent | 能力 | 适用场景 |
|------|-------|------|---------|
| 多分类评估 | `eval-multiclass-clf` | LLM 逐条 N 类判断 + 混淆矩阵 + 各标签 P/R/F1 + 全局 ACC | 相关性等级、意图识别、情感分析、质量分级 |
| 质量评分 | `eval-quality-score` | LLM 按 rubric 打分 + 分布统计 | 摘要质量、压缩质量、翻译质量 |
| 规划树评估 | `eval-plan-tree` | DAG 环检测 + LLM 5维度打分 | 金融研究规划质量评估 |

添加新算子 = 新增一个 agent md + 对应的 skill 目录。

## 快速开始

### 1. 安装依赖

```bash
cd eval-agent
pip install -r requirements.txt
```

### 2. 配置 LLM API Key

在 `.env` 中填入对应 provider 的 API Key：

```bash
SILICONFLOW_API_KEY=your-key-here
OPENROUTER_API_KEY=your-key-here
```

LLM 配置见 `config/llm_config.yaml`，支持多 provider 多 profile。每个 profile = 一种具体的调用配置（平台 × 模型 × 参数）。

### 3. 运行评估

在 Claude Code 中进入 `eval-agent/` 目录，输入：

```
请对 input/ 中的数据执行评估，评估搜索相关性是否准确
```

Orchestrator 会自动分析数据、选择算子、执行评估、生成报告。

### 4. 运行测试

```bash
pytest tests/ -v
```

## 目录结构

| 目录/文件 | 类型 | 说明 |
|----------|------|------|
| `CLAUDE.md` | 系统 | Orchestrator 主控指令 |
| `.claude/agents/` | 系统 | Agent 定义（data-prep, 算子, report-generator） |
| `.claude/skills/` | 系统 | Skill 定义（算子能力、通用能力） |
| `scripts/` | 系统 | 脚本工具（LLM 客户端、指标计算等） |
| `config/` | 系统 | LLM 配置、Prompt 模板 |
| `rules/` | 系统 | 规则文件、自定义测试脚本 |
| `tests/` | 系统 | 单元测试 |
| `input/` | 用户 | 用户输入数据（固定入口，任意格式） |
| `output/` | 用户 | 最终交付物（report.md, results.json, llm_logs/） |
| `tmp/` | 临时 | 流水线中间产物（prepared.json, routed/, results/, enriched/），可清理 |

## Claude Code 使用方式

1. 进入 `eval-agent/` 目录
2. 启动 Claude Code
3. 描述你的评估需求，例如：
   - `请对 input/ 中的搜索数据评估相关性准确率`
   - `请评估 input/ 中的压缩效果`
4. Orchestrator 会自动协调算子执行评估流程
