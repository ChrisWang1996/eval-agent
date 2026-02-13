---
name: eval-run
description: 对指定数据执行完整的自动评估流程
---

## 完整评估流程

对 `$ARGUMENTS` 执行完整评估。`$ARGUMENTS` 可以是文件路径、目录路径、或包含数据路径和评估需求的自然语言描述。

请按照 CLAUDE.md 中定义的流程执行：

1. **Phase 1 — 理解需求与制定计划**:
   - 分析用户提供的数据和评估需求
   - 从算子库中选择合适的算子组合
   - 规划数据准备策略和执行顺序
   - 输出执行计划，等待用户确认

2. **Phase 2 — 数据准备**: 调用 `data-prep` agent 处理输入数据

3. **Phase 3 — 路由分发**: 将数据分发到各算子的 `tmp/routed/{operator}.json`

4. **Phase 4 — 执行评估**: 按依赖关系并行/串行启动算子 agent

5. **Phase 5 — 生成报告**: 调用 `report-generator` agent 生成最终报告

6. **Phase 6 — 异常处理**: 如有失败，按重试策略处理

完成后向用户展示报告摘要和关键发现。
