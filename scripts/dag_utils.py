"""
DAG 工具：多格式解析规划树 steps，检测环形依赖。

支持的输入格式:
  - JSON array / {"steps": [...]}
  - YAML list（含 prompt 里 "- step_id: N / instruction: / dependencies:" 格式）
  - Markdown 有序列表（"1. text"）或无序列表（"- text"）
    注：Markdown 格式无显式 dependencies，cycle_detectable=False

用法:
  python scripts/dag_utils.py <steps_json_string_or_file>
  输出: {"has_cycle": false, "cycle_detectable": true, "cycle_path": [], "step_count": 5, ...}
"""
import sys
import re
import json
from pathlib import Path


# ─── 格式解析 ────────────────────────────────────────────────

def _parse_json(text: str) -> list[dict]:
    """尝试 JSON 解析（array 或含 steps 键的 object）"""
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "steps" in data:
        return data["steps"]
    raise ValueError(f"JSON 格式无法识别: {type(data)}")


def _parse_yaml(text: str) -> list[dict]:
    """尝试 YAML 解析，要求解析结果是列表且每项含 step_id 字段"""
    import yaml  # pyyaml
    data = yaml.safe_load(text)
    if not isinstance(data, list):
        raise ValueError("YAML 根节点不是列表")
    # 至少一项含 step_id 才认为是规划步骤
    if not any("step_id" in item for item in data if isinstance(item, dict)):
        raise ValueError("YAML 列表项不含 step_id 字段")
    return data


def _parse_markdown(text: str) -> tuple[list[dict], bool]:
    """
    解析 Markdown 有序/无序列表为步骤列表。
    返回 (steps, cycle_detectable)。
    cycle_detectable=False 因为 Markdown 无显式 dependencies。
    """
    steps = []
    # 匹配有序列表项: "1. text" 或 "1) text"
    ordered = re.findall(r'^\s*(\d+)[.)]\s+(.+)', text, re.MULTILINE)
    if ordered:
        for num, instruction in ordered:
            steps.append({
                "step_id": str(num),
                "instruction": instruction.strip(),
                "dependencies": [],
            })
        return steps, False

    # 匹配无序列表项: "- text" 或 "* text" 或 "+ text"
    unordered = re.findall(r'^\s*[-*+]\s+(.+)', text, re.MULTILINE)
    if unordered:
        for i, instruction in enumerate(unordered, 1):
            steps.append({
                "step_id": str(i),
                "instruction": instruction.strip(),
                "dependencies": [],
            })
        return steps, False

    raise ValueError("未找到有序或无序列表项")


def parse_steps(output_text: str) -> list[dict]:
    """解析 output_text（JSON 字符串）为 steps 列表（仅 JSON 兼容接口）。"""
    return _parse_json(output_text)


def parse_steps_multifmt(output_text: str) -> tuple[list[dict], str, bool]:
    """
    多格式解析 output_text，依次尝试: JSON → YAML → Markdown。

    Returns:
        (steps, format_name, cycle_detectable)
        - format_name: "json" | "yaml" | "markdown"
        - cycle_detectable: False 表示 steps 不含可靠的 dependencies 信息
    """
    text = output_text.strip()

    # 1. JSON
    try:
        steps = _parse_json(text)
        return steps, "json", True
    except (json.JSONDecodeError, ValueError):
        pass

    # 2. YAML
    try:
        steps = _parse_yaml(text)
        return steps, "yaml", True
    except Exception:
        pass

    # 3. Markdown
    try:
        steps, cycle_detectable = _parse_markdown(text)
        return steps, "markdown", cycle_detectable
    except ValueError:
        pass

    raise ValueError("无法识别 output_text 格式（尝试了 JSON / YAML / Markdown）")


# ─── DAG 环检测 ──────────────────────────────────────────────

def detect_cycle(steps: list[dict]) -> tuple[bool, list]:
    """DFS 检测 DAG 中是否存在环形依赖。

    Args:
        steps: 步骤列表，每条含 step_id 和 dependencies 字段

    Returns:
        (has_cycle, cycle_path)
        - has_cycle: 是否存在环
        - cycle_path: 环中的 step_id 列表（无环时为空）
    """
    # 统一转字符串，避免 int/str 混用问题
    graph: dict[str, list[str]] = {}
    for step in steps:
        sid = str(step["step_id"])
        deps = [str(d) for d in step.get("dependencies", [])]
        graph[sid] = deps

    visited: set[str] = set()
    rec_stack: set[str] = set()
    found_cycle: list[str] = []

    def dfs(node: str, path: list[str]) -> bool:
        visited.add(node)
        rec_stack.add(node)
        path.append(node)

        for neighbor in graph.get(node, []):
            if neighbor not in visited:
                if dfs(neighbor, path):
                    return True
            elif neighbor in rec_stack:
                cycle_start = path.index(neighbor)
                found_cycle.extend(path[cycle_start:] + [neighbor])
                return True

        path.pop()
        rec_stack.discard(node)
        return False

    for node in list(graph.keys()):
        if node not in visited:
            if dfs(node, []):
                return True, found_cycle

    return False, []


# ─── 完整检测入口 ─────────────────────────────────────────────

def check_plan(output_text: str) -> dict:
    """多格式解析 + 环检测。

    Returns:
        {
            "has_cycle": bool,
            "cycle_detectable": bool,  # False = 格式不含 dependencies，无法确定
            "cycle_path": list[str],
            "step_count": int,
            "format": str,             # "json" | "yaml" | "markdown" | "unknown"
            "parse_error": bool,
            "error_message": str       # 仅 parse_error=True 时
        }
    """
    try:
        steps, fmt, cycle_detectable = parse_steps_multifmt(output_text)
    except ValueError as e:
        return {
            "has_cycle": True,   # 解析失败视为不可执行
            "cycle_detectable": False,
            "cycle_path": [],
            "step_count": 0,
            "format": "unknown",
            "parse_error": True,
            "error_message": str(e),
        }

    if not cycle_detectable:
        # Markdown 等无依赖信息格式：跳过环检测
        return {
            "has_cycle": False,
            "cycle_detectable": False,
            "cycle_path": [],
            "step_count": len(steps),
            "format": fmt,
            "parse_error": False,
        }

    has_cycle, cycle_path = detect_cycle(steps)
    return {
        "has_cycle": has_cycle,
        "cycle_detectable": True,
        "cycle_path": cycle_path,
        "step_count": len(steps),
        "format": fmt,
        "parse_error": False,
    }


def main():
    if len(sys.argv) < 2:
        print("用法: python scripts/dag_utils.py '<json_or_yaml_or_md_string>'")
        print("  或: python scripts/dag_utils.py <file>")
        sys.exit(1)

    arg = sys.argv[1]
    path = Path(arg)
    if path.exists() and path.is_file():
        output_text = path.read_text(encoding="utf-8")
    else:
        output_text = arg

    result = check_plan(output_text)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
