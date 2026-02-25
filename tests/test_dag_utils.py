"""测试 DAG 工具：多格式解析 + 环检测"""
import sys
import json
import pytest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.dag_utils import (
    parse_steps, parse_steps_multifmt, detect_cycle, check_plan,
    _parse_yaml, _parse_markdown,
)


# ─── parse_steps（JSON only 兼容接口）───────────────────────────

def test_parse_steps_array():
    steps = [{"step_id": 1, "instruction": "A", "dependencies": []}]
    result = parse_steps(json.dumps(steps))
    assert len(result) == 1 and result[0]["step_id"] == 1


def test_parse_steps_object_with_steps_key():
    data = {"steps": [{"step_id": 1, "instruction": "A", "dependencies": []}]}
    result = parse_steps(json.dumps(data))
    assert len(result) == 1


def test_parse_steps_invalid_json():
    with pytest.raises(json.JSONDecodeError):
        parse_steps("not json")


def test_parse_steps_unsupported_format():
    with pytest.raises(ValueError):
        parse_steps(json.dumps({"foo": "bar"}))


# ─── YAML 格式解析 ───────────────────────────────────────────

YAML_SAMPLE = """\
- step_id: 1
  instruction: "搜索Tesla基本信息"
  dependencies: []
- step_id: 2
  instruction: "分析财务数据"
  dependencies: [1]
- step_id: 3
  instruction: "撰写报告"
  dependencies: [2]
"""

YAML_SAMPLE_WITH_CYCLE = """\
- step_id: 1
  instruction: "A"
  dependencies: [3]
- step_id: 2
  instruction: "B"
  dependencies: [1]
- step_id: 3
  instruction: "C"
  dependencies: [2]
"""

def test_parse_yaml_basic():
    steps = _parse_yaml(YAML_SAMPLE)
    assert len(steps) == 3
    assert steps[0]["step_id"] == 1
    assert steps[1]["dependencies"] == [1]


def test_parse_steps_multifmt_yaml():
    steps, fmt, cycle_detectable = parse_steps_multifmt(YAML_SAMPLE)
    assert fmt == "yaml"
    assert cycle_detectable is True
    assert len(steps) == 3


def test_yaml_no_cycle():
    result = check_plan(YAML_SAMPLE)
    assert result["format"] == "yaml"
    assert result["has_cycle"] is False
    assert result["cycle_detectable"] is True
    assert result["step_count"] == 3


def test_yaml_with_cycle():
    result = check_plan(YAML_SAMPLE_WITH_CYCLE)
    assert result["format"] == "yaml"
    assert result["has_cycle"] is True
    assert result["cycle_detectable"] is True


# ─── Markdown 格式解析 ──────────────────────────────────────

MD_ORDERED = """\
1. 搜索Tesla基本信息、主营业务
2. 分析财务数据：营收、利润
3. 撰写综合分析报告
"""

MD_UNORDERED = """\
- 搜索Tesla基本信息
- 分析财务数据
- 撰写报告
"""

MD_UNORDERED_STAR = """\
* 搜索Tesla股价数据
* 搜索Tesla财报数据
* 综合分析
"""

def test_parse_markdown_ordered():
    steps, cycle_detectable = _parse_markdown(MD_ORDERED)
    assert len(steps) == 3
    assert cycle_detectable is False
    assert steps[0]["step_id"] == "1"
    assert "搜索Tesla" in steps[0]["instruction"]


def test_parse_markdown_unordered():
    steps, cycle_detectable = _parse_markdown(MD_UNORDERED)
    assert len(steps) == 3
    assert cycle_detectable is False


def test_parse_markdown_unordered_star():
    steps, _ = _parse_markdown(MD_UNORDERED_STAR)
    assert len(steps) == 3


def test_parse_steps_multifmt_markdown_ordered():
    steps, fmt, cycle_detectable = parse_steps_multifmt(MD_ORDERED)
    assert fmt == "markdown"
    assert cycle_detectable is False
    assert len(steps) == 3


def test_check_plan_markdown_ordered():
    result = check_plan(MD_ORDERED)
    assert result["format"] == "markdown"
    assert result["has_cycle"] is False
    assert result["cycle_detectable"] is False  # 无依赖信息
    assert result["parse_error"] is False
    assert result["step_count"] == 3


def test_check_plan_markdown_unordered():
    result = check_plan(MD_UNORDERED)
    assert result["format"] == "markdown"
    assert result["cycle_detectable"] is False


# ─── JSON 格式（原有测试保留）──────────────────────────────────

def make_steps(edges: list[tuple]) -> list[dict]:
    return [{"step_id": sid, "instruction": f"step {sid}", "dependencies": deps}
            for sid, deps in edges]


def test_no_cycle_linear():
    steps = make_steps([(1, []), (2, [1]), (3, [2])])
    has_cycle, path = detect_cycle(steps)
    assert not has_cycle and path == []


def test_no_cycle_parallel():
    steps = make_steps([(1, []), (2, []), (3, []), (4, [1, 2, 3])])
    has_cycle, _ = detect_cycle(steps)
    assert not has_cycle


def test_no_cycle_diamond():
    steps = make_steps([(1, []), (2, [1]), (3, [1]), (4, [2, 3])])
    has_cycle, _ = detect_cycle(steps)
    assert not has_cycle


def test_cycle_simple():
    steps = make_steps([(1, [2]), (2, [1])])
    has_cycle, path = detect_cycle(steps)
    assert has_cycle and len(path) >= 2


def test_cycle_three_nodes():
    steps = make_steps([(1, [2]), (2, [3]), (3, [1])])
    has_cycle, _ = detect_cycle(steps)
    assert has_cycle


def test_cycle_self_loop():
    steps = make_steps([(1, [1])])
    has_cycle, _ = detect_cycle(steps)
    assert has_cycle


def test_empty_steps():
    has_cycle, path = detect_cycle([])
    assert not has_cycle and path == []


def test_int_and_str_step_ids():
    steps = [
        {"step_id": "1", "instruction": "A", "dependencies": []},
        {"step_id": 2, "instruction": "B", "dependencies": ["1"]},
    ]
    has_cycle, _ = detect_cycle(steps)
    assert not has_cycle


def test_check_plan_json_no_cycle():
    steps = [{"step_id": 1, "instruction": "A", "dependencies": []},
             {"step_id": 2, "instruction": "B", "dependencies": [1]}]
    result = check_plan(json.dumps(steps))
    assert result["has_cycle"] is False
    assert result["format"] == "json"
    assert result["cycle_detectable"] is True
    assert result["step_count"] == 2
    assert result["parse_error"] is False


def test_check_plan_json_with_cycle():
    steps = [{"step_id": 1, "instruction": "A", "dependencies": [2]},
             {"step_id": 2, "instruction": "B", "dependencies": [1]}]
    result = check_plan(json.dumps(steps))
    assert result["has_cycle"] is True
    assert result["format"] == "json"


def test_check_plan_parse_error():
    result = check_plan("completely unparseable @@@###")
    assert result["has_cycle"] is True
    assert result["parse_error"] is True
    assert "error_message" in result


# ─── 格式优先级：JSON 优先 ────────────────────────────────────

def test_format_priority_json_over_yaml():
    """合法 JSON 不应被 YAML 解析器截胡"""
    steps = [{"step_id": 1, "instruction": "A", "dependencies": []}]
    _, fmt, _ = parse_steps_multifmt(json.dumps(steps))
    assert fmt == "json"
