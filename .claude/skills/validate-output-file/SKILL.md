---
name: validate-output-file
description: 校验 agent 输出文件是否存在、格式是否正确、内容是否符合 schema
user-invocable: false
---

## 输出文件校验

每个 agent 执行完毕后，必须校验输出文件的完整性。

### 校验步骤
1. **文件存在性** — 检查目标文件是否已生成
2. **JSON 可解析** — 尝试 `json.load()` 解析，确保格式正确
3. **Schema 一致性** — 用对应的 Pydantic model 验证数据结构
4. **数据完整性** — 检查 `total_count` 与实际 `items/results` 数量是否一致

### 输出文件与对应 Schema

| Agent | 输出文件 | Schema |
|-------|---------|--------|
| data-prep | `tmp/prepared.json` | `PreparedData` |
| data-prep | `tmp/summary.json` | `DataSummary` |
| 算子 agents | `tmp/results/{operator}/results.json` | `OperatorResults` |
| report-generator | `output/results.json` | `EvalReport` |

### 校验失败处理
- 文件不存在: 报告 agent 执行失败，触发重试
- JSON 解析失败: 读取文件原始内容前 500 字符用于排查
- Schema 校验失败: 列出具体的字段校验错误
