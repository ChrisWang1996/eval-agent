---
name: load-yaml-config
description: 加载和解析 YAML 配置文件（LLM 配置等）
user-invocable: false
---

## YAML 配置加载

项目中有 YAML 配置文件，加载时遵循统一规范。

### 配置文件清单

| 文件 | 用途 | 使用者 |
|------|------|--------|
| `config/llm_config.yaml` | LLM API 连接、模型参数、批量配置 | 算子 agents |

### 加载步骤
1. 使用 `yaml.safe_load()` 解析（禁止使用 `yaml.load()` 避免代码注入）
2. 校验必需字段是否存在
3. 如果文件不存在或解析失败，记录明确错误信息并终止当前 agent
