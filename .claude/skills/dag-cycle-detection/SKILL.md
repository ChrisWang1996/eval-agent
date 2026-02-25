---
name: dag-cycle-detection
description: DAG 环形依赖检测——脚本解析规划树 steps，检测是否存在循环依赖
user-invokable: false
---

## DAG 环检测方法论

规划树的 `dependencies` 字段描述步骤间的有向依赖关系，整个规划必须构成**有向无环图（DAG）**。
任何循环依赖都是结构性致命缺陷，会导致 Executor 无法拓扑排序，完全无法执行。

### 输入格式

`output_text` 字段存放 JSON 序列化的 steps 列表：

```json
[
  {"step_id": 1, "instruction": "搜索Tesla股价数据", "dependencies": []},
  {"step_id": 2, "instruction": "撰写分析报告", "dependencies": [1]}
]
```

也支持包含 `"steps"` 键的对象格式：
```json
{"steps": [...]}
```

### 调用方式

直接在 Python 中调用 `scripts/dag_utils.py` 的 `check_plan()` 函数：

```python
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent.parent))
from scripts.dag_utils import check_plan

cycle_result = check_plan(item.eval_item.output_text)
```

或通过命令行：

```bash
python3 scripts/dag_utils.py '[{"step_id":1,"instruction":"A","dependencies":[]},...]'
```

### 支持的输入格式

| 格式 | 示例 | cycle_detectable |
|------|------|-----------------|
| JSON array | `[{"step_id":1,"dependencies":[]}]` | True |
| JSON object | `{"steps":[...]}` | True |
| YAML list | `- step_id: 1\n  dependencies: []` | True |
| Markdown 有序列表 | `1. 搜索信息\n2. 撰写报告` | False |
| Markdown 无序列表 | `- 搜索信息\n- 撰写报告` | False |

### 返回结果格式

```python
{
    "has_cycle": bool,           # True 表示存在环形依赖
    "cycle_detectable": bool,    # False = 格式无依赖信息，无法判断是否有环
    "cycle_path": list[str],     # 环中的 step_id 路径（如 ["1", "2", "3", "1"]）
    "step_count": int,           # 步骤总数
    "format": str,               # "json" | "yaml" | "markdown" | "unknown"
    "parse_error": bool,         # True 表示所有格式均解析失败
    "error_message": str,        # 仅 parse_error=True 时存在
}
```

### 处理规则

| 情况 | has_cycle | cycle_detectable | 后续处理 |
|------|-----------|-----------------|---------|
| 正常无环 DAG (JSON/YAML) | False | True | 继续 LLM 评分，logical_dependency 由 LLM 给分 |
| 存在循环依赖 (JSON/YAML) | True | True | logical_dependency **强制覆盖为 0.0**，其他维度继续正常评分 |
| Markdown 无依赖信息 | False | **False** | **不做强制覆盖**，logical_dependency 完全由 LLM 判断 |
| 所有格式解析失败 | True | False | logical_dependency 设为 0.0，reasoning 说明解析失败 |

### 注意事项

- `step_id` 字段可以是整数或字符串，内部统一转字符串比较，避免类型混用问题
- 自环（step 依赖自己）也会被检测为环形依赖
- 不连通的子图分别独立检测
- `cycle_detectable=False` 时，算子不强制覆盖 LLM 的打分结果
