"""测试数据准备模块"""
import json
import pytest
import tempfile
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.data_prep import load_input_data, normalize_record, run
from scripts.utils.schemas import EvalItem


class TestLoadInputData:
    def test_load_jsonl(self, tmp_path):
        data_file = tmp_path / "test.jsonl"
        lines = [
            json.dumps({"input": "q1", "output": "a1"}),
            json.dumps({"input": "q2", "output": "a2"}),
        ]
        data_file.write_text("\n".join(lines))
        records = load_input_data(str(data_file))
        assert len(records) == 2
        assert records[0]["input"] == "q1"

    def test_load_json_array(self, tmp_path):
        data_file = tmp_path / "test.json"
        data = [{"input": "q1", "output": "a1"}, {"input": "q2", "output": "a2"}]
        data_file.write_text(json.dumps(data))
        records = load_input_data(str(data_file))
        assert len(records) == 2

    def test_load_json_single(self, tmp_path):
        data_file = tmp_path / "test.json"
        data = {"input": "q1", "output": "a1"}
        data_file.write_text(json.dumps(data))
        records = load_input_data(str(data_file))
        assert len(records) == 1

    def test_load_nonexistent(self):
        with pytest.raises(FileNotFoundError):
            load_input_data("/nonexistent/file.jsonl")

    def test_load_unsupported_format(self, tmp_path):
        data_file = tmp_path / "test.csv"
        data_file.write_text("a,b,c")
        with pytest.raises(ValueError):
            load_input_data(str(data_file))

    def test_load_jsonl_with_invalid_lines(self, tmp_path):
        data_file = tmp_path / "test.jsonl"
        lines = [
            json.dumps({"input": "q1", "output": "a1"}),
            "invalid json line",
            json.dumps({"input": "q3", "output": "a3"}),
        ]
        data_file.write_text("\n".join(lines))
        records = load_input_data(str(data_file))
        assert len(records) == 2

    def test_load_jsonl_empty_lines(self, tmp_path):
        data_file = tmp_path / "test.jsonl"
        lines = [
            json.dumps({"input": "q1", "output": "a1"}),
            "",
            "",
            json.dumps({"input": "q2", "output": "a2"}),
        ]
        data_file.write_text("\n".join(lines))
        records = load_input_data(str(data_file))
        assert len(records) == 2


class TestNormalizeRecord:
    def test_standard_fields(self):
        record = {"input": "hello", "output": "world"}
        item, error = normalize_record(record, 0)
        assert item is not None
        assert error is None
        assert item.input_text == "hello"
        assert item.output_text == "world"

    def test_alternative_field_names(self):
        record = {"input_text": "hello", "output_text": "world"}
        item, error = normalize_record(record, 0)
        assert item is not None
        assert item.input_text == "hello"

    def test_question_answer_fields(self):
        record = {"question": "hello", "answer": "world"}
        item, error = normalize_record(record, 0)
        assert item is not None

    def test_missing_input(self):
        record = {"output": "world"}
        item, error = normalize_record(record, 0)
        assert item is None
        assert error is not None

    def test_missing_output(self):
        record = {"input": "hello"}
        item, error = normalize_record(record, 0)
        assert item is None
        assert error is not None

    def test_auto_generate_eval_id(self):
        record = {"input": "hello", "output": "world"}
        item, error = normalize_record(record, 5)
        assert item.eval_id == "eval_0005"

    def test_preserve_eval_id(self):
        record = {"input": "hello", "output": "world", "eval_id": "my_id"}
        item, error = normalize_record(record, 0)
        assert item.eval_id == "my_id"

    def test_with_metadata(self):
        record = {
            "input": "hello",
            "output": "world",
            "metadata": {"category": "general"},
        }
        item, error = normalize_record(record, 0)
        assert item.metadata["category"] == "general"

    def test_with_expected(self):
        record = {"input": "1+1", "output": "2", "expected": "2"}
        item, error = normalize_record(record, 0)
        assert item.expected == "2"


class TestRun:
    def test_full_pipeline(self, tmp_path):
        # 创建输入文件
        data_file = tmp_path / "input.jsonl"
        lines = [
            json.dumps({"input": "q1", "output": "a1", "metadata": {"category": "general"}}),
            json.dumps({"input": "q2", "output": "a2", "metadata": {"category": "code"}}),
            json.dumps({"output_only": "no_input"}),  # 无效数据
        ]
        data_file.write_text("\n".join(lines))

        output_dir = tmp_path / "output"
        output_dir.mkdir()

        run(str(data_file), str(output_dir))

        # 检查输出文件
        prepared = json.loads((output_dir / "prepared.json").read_text())
        assert prepared["total_count"] == 2

        summary = json.loads((output_dir / "summary.json").read_text())
        assert summary["valid_count"] == 2
        assert summary["invalid_count"] == 1
        assert summary["category_distribution"]["general"] == 1
        assert summary["category_distribution"]["code"] == 1

        # 检查错误日志
        assert (output_dir / "errors.log").exists()
