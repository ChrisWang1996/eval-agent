---
name: safe-file-io
description: 安全文件读写，强制校验写入路径必须在指定的 output/tmp 子目录内，防止越权写入
user-invokable: false
---

## 安全文件读写规则

所有 agent 的文件操作必须遵循路径隔离约束。

### 权限矩阵

| Agent | 写 output/ | 写 tmp/ | 可读 |
|-------|-----------|---------|------|
| data-prep | — | `tmp/prepared.json`, `tmp/summary.json`, `tmp/data_prep/` | `input/`, `config/` |
| 算子 agents | — | `tmp/results/{name}/` | `tmp/routed/`, `tmp/prepared.json`, `config/` |
| report-generator | `output/` | `tmp/report/` | `tmp/results/*/`, `config/` |

### 路径校验规则
1. 写入前：将目标路径 `resolve()` 为绝对路径
2. 检查是否以 `allowed_write_dirs` 开头
3. 不在允许范围内 → 抛出 `PermissionError` 拒绝写入
4. 读取同理，检查是否在 `allowed_read_dirs` 列表内

### 禁止行为
- 禁止写入其他 agent 的 output/tmp 目录
- 禁止修改 `config/`、`input/` 等共享目录
- 禁止使用 `..` 路径穿越绕过限制

### 对应脚本工具
`scripts/utils/file_io.py` 中的 `SafeFileIO` 类实现了路径校验。
