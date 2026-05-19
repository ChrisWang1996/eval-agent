---
name: eval-report
description: 基于已有的评估结果重新生成评估报告（跳过数据准备和评估执行阶段）
---

## 重新生成报告

跳过数据准备和评估执行，直接基于 `tmp/results/` 中已有的评估结果重新生成报告。

### 执行步骤
1. 扫描 `tmp/results/` 下的所有算子子目录，检查哪些 `results.json` 存在
2. 如果没有找到任何结果文件，提示用户需要先执行评估
3. 调用 `report-generator` agent（它会在基础聚合之上增加 LLM 分析洞察）
4. 检查 `output/report.md` 和 `output/results.json`
5. 向用户展示报告摘要
