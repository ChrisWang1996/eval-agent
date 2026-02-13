"""测试 LLM 客户端模块"""
import json
import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.utils.llm_client import parse_json_response


class TestParseJsonResponse:
    def test_parse_direct_json(self):
        response = '{"score": 0.8, "passed": true, "reasoning": "好的"}'
        result = parse_json_response(response)
        assert result["score"] == 0.8
        assert result["passed"] is True

    def test_parse_json_in_code_block(self):
        response = '一些文字\n```json\n{"score": 0.7, "passed": true, "reasoning": "不错"}\n```\n更多文字'
        result = parse_json_response(response)
        assert result["score"] == 0.7

    def test_parse_json_in_plain_code_block(self):
        response = '```\n{"score": 0.5, "passed": false, "reasoning": "一般"}\n```'
        result = parse_json_response(response)
        assert result["score"] == 0.5

    def test_parse_embedded_json(self):
        response = '评估结果如下：{"score": 0.9, "passed": true, "reasoning": "很好"} 以上。'
        result = parse_json_response(response)
        assert result["score"] == 0.9

    def test_parse_invalid_json(self):
        response = "这不是 JSON 格式的回复"
        with pytest.raises(ValueError):
            parse_json_response(response)

    def test_parse_label_response(self):
        response = '{"label": 1, "reasoning": "相关"}'
        result = parse_json_response(response)
        assert result["label"] == 1
