---
name: eval-data-prep
description: 只执行数据准备阶段，探索和标准化输入数据，输出数据摘要
---

## 单独执行数据准备

对 `$ARGUMENTS` 只执行数据准备。`$ARGUMENTS` 可以是文件路径或目录路径。

### 执行步骤
1. 调用 `data-prep` agent，传入数据路径
2. data-prep agent 会自主探索数据格式、清洗转换、输出标准化数据
3. 检查 `tmp/prepared.json` 和 `tmp/summary.json`
4. 向用户展示：
   - 原始数据的格式和结构
   - data-prep agent 做了哪些映射和转换决策
   - 总条数 / 有效条数 / 无效条数
   - 类别分布
   - 前 5 条样本 ID
5. 如果有无效数据，展示 `tmp/data_prep/errors.log` 中的错误详情
6. 如果有不确定的字段映射，提请用户确认
