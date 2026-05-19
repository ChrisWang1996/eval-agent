# eval-agent — 自动评估 Agents 插件

一套面向 Codex 的自动评估 agents 插件。它把数据准备、Gold Answer 生成、LLM 评判、指标计算和报告生成拆成可复用的 agents/skills，由 Orchestrator 按用户的数据结构和评估目标动态编排。

## 插件内容

```
AGENTS.md
  ├── data-prep agent            智能数据准备
  ├── gold-gen agent             Gold Answer 生成
  ├── eval-multiclass-clf agent  多分类评估算子
  ├── eval-quality-score agent   质量评分算子
  ├── eval-plan-tree agent       规划树评估算子
  ├── eval-compression agent     信息压缩评估算子
  ├── eval-citation-check agent  溯源核查算子
  └── report-generator agent     评估报告生成
```

核心目录：

| 目录/文件 | 说明 |
|----------|------|
| `.codex-plugin/plugin.json` | Codex 插件 manifest |
| `AGENTS.md` | Orchestrator 主控指令 |
| `.codex/agents/` | 子 agent 定义 |
| `.agents/skills/` | 可复用评估 skills |
| `scripts/` | LLM 客户端、schema、指标、报告等工具 |
| `config/llm_config.yaml` | 多 provider / 多 profile LLM 配置 |
| `input/` | 用户本地输入数据入口，默认不提交数据文件 |
| `tmp/` | 流水线中间产物，已忽略 |
| `output/` | 最终报告与结果，已忽略 |

## 快速开始

```bash
pip install -r requirements.txt
cp .env.example .env
```

然后在 `.env` 中填入你自己的 provider key：

```bash
SILICONFLOW_API_KEY=your-key-here
OPENROUTER_API_KEY=your-key-here
```

不要提交 `.env`。仓库只保留 `.env.example` 和 `config/llm_config.yaml` 中的环境变量名，真实 API key 必须只放在本地环境变量或本地 `.env` 文件里。

## 使用方式

把待评估数据放到本地 `input/` 目录，然后在 Codex 中打开本项目，描述评估需求，例如：

```
请对 input/ 中的数据执行评估，评估搜索相关性是否准确
```

Orchestrator 会先探查数据并展示执行计划。用户确认字段角色、评估目标、算子和 LLM profile 后，才会开始执行评估。

## 算子库

| 算子 | Agent | 能力 |
|------|-------|------|
| Gold Answer 生成 | `gold-gen` | 调用高质量 LLM 批量生成参考答案 |
| 多分类评估 | `eval-multiclass-clf` | LLM N 类判断、混淆矩阵、P/R/F1/ACC |
| 质量评分 | `eval-quality-score` | 按 rubric 逐条打分并统计分布 |
| 规划树评估 | `eval-plan-tree` | DAG 环检测和规划质量多维评分 |
| 信息压缩评估 | `eval-compression` | 信息保留、噪声去除、忠实度评分 |
| 溯源核查 | `eval-citation-check` | URL 有效性和引用忠实度核查 |

## 安全发布检查

发布前执行：

```bash
python scripts/secret_scan.py --history
pytest tests/ -v
```

`scripts/secret_scan.py` 只扫描会被发布的文件，输出路径、行号和规则名，不输出命中的密钥值。需要检查被 `.gitignore` 排除的本地文件时，可以额外运行：

```bash
python scripts/secret_scan.py --all-working-tree
```

## 运行测试

```bash
pytest tests/ -v
```
