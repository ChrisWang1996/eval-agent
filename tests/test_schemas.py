"""测试 Schema 定义"""
import pytest
from pydantic import ValidationError

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.utils.schemas import (
    EvalItem, PreparedData, DataSummary,
    RoutedItem, RoutedBatch,
    EvalResult, OperatorResults,
    OperatorReport, EvalReport,
    EvalStatus,
)


class TestEvalItem:
    def test_create_basic(self):
        item = EvalItem(
            eval_id="test_001",
            input_text="你好",
            output_text="你好！有什么可以帮助你的？",
        )
        assert item.eval_id == "test_001"
        assert item.expected is None
        assert item.metadata == {}

    def test_create_full(self):
        item = EvalItem(
            eval_id="test_002",
            input_text="1+1=?",
            output_text="2",
            expected="2",
            metadata={"category": "math", "difficulty": "easy"},
        )
        assert item.expected == "2"
        assert item.metadata["category"] == "math"

    def test_missing_required_field(self):
        with pytest.raises(ValidationError):
            EvalItem(eval_id="test_003", input_text="hello")

    def test_serialization(self):
        item = EvalItem(
            eval_id="test_004",
            input_text="问题",
            output_text="回答",
        )
        data = item.model_dump()
        assert data["eval_id"] == "test_004"
        restored = EvalItem(**data)
        assert restored == item


class TestPreparedData:
    def test_create(self):
        items = [
            EvalItem(eval_id="e1", input_text="q1", output_text="a1"),
            EvalItem(eval_id="e2", input_text="q2", output_text="a2"),
        ]
        prepared = PreparedData(total_count=2, items=items)
        assert prepared.total_count == 2
        assert len(prepared.items) == 2
        assert prepared.created_at is not None

    def test_empty_items(self):
        prepared = PreparedData(total_count=0, items=[])
        assert prepared.total_count == 0


class TestDataSummary:
    def test_create(self):
        summary = DataSummary(
            total_count=100,
            valid_count=95,
            invalid_count=5,
            category_distribution={"general": 50, "code": 30, "creative": 15},
            sample_ids=["e1", "e2", "e3"],
        )
        assert summary.total_count == 100
        assert summary.category_distribution["code"] == 30


class TestRoutedItem:
    def test_create(self):
        eval_item = EvalItem(eval_id="r1", input_text="q", output_text="a")
        routed = RoutedItem(
            eval_id="r1",
            operator="multiclass-classification",
            eval_item=eval_item,
        )
        assert routed.operator == "multiclass-classification"

    def test_with_config(self):
        eval_item = EvalItem(eval_id="r2", input_text="q", output_text="a")
        routed = RoutedItem(
            eval_id="r2",
            operator="quality-scoring",
            eval_item=eval_item,
            config={"rubric": "0=bad, 1=ok, 2=good", "scale": [0, 1, 2]},
        )
        assert routed.config["scale"] == [0, 1, 2]


class TestRoutedBatch:
    def test_create(self):
        eval_item = EvalItem(eval_id="b1", input_text="q", output_text="a")
        items = [
            RoutedItem(
                eval_id="b1",
                operator="multiclass-classification",
                eval_item=eval_item,
            )
        ]
        batch = RoutedBatch(
            operator="multiclass-classification",
            items=items,
            total_count=1,
        )
        assert batch.total_count == 1
        assert batch.operator == "multiclass-classification"


class TestEvalResult:
    def test_create_success(self):
        result = EvalResult(
            eval_id="res_001",
            operator="multiclass-classification",
            prediction=1,
            expected=1,
            score=1.0,
            passed=True,
            reasoning="正确判断",
        )
        assert result.score == 1.0
        assert result.status == EvalStatus.SUCCESS

    def test_create_with_label(self):
        result = EvalResult(
            eval_id="res_002",
            operator="quality-scoring",
            prediction=2,
            score=1.0,
            passed=True,
            reasoning="优秀",
        )
        assert result.prediction == 2

    def test_score_validation(self):
        with pytest.raises(ValidationError):
            EvalResult(
                eval_id="res_003",
                operator="test",
                score=1.5,
                passed=True,
            )

    def test_score_validation_negative(self):
        with pytest.raises(ValidationError):
            EvalResult(
                eval_id="res_004",
                operator="test",
                score=-0.1,
                passed=False,
            )

    def test_serialization_roundtrip(self):
        result = EvalResult(
            eval_id="res_005",
            operator="multiclass-classification",
            prediction=0,
            expected=1,
            score=0.0,
            passed=False,
            reasoning="误判",
            latency_ms=150.5,
        )
        data = result.model_dump()
        restored = EvalResult(**data)
        assert restored.score == result.score
        assert restored.latency_ms == result.latency_ms


class TestOperatorResults:
    def test_create(self):
        results = OperatorResults(
            operator="multiclass-classification",
            results=[],
            total_count=0,
            success_count=0,
            failed_count=0,
        )
        assert results.metrics == {}

    def test_with_metrics(self):
        results = OperatorResults(
            operator="multiclass-classification",
            results=[],
            total_count=100,
            success_count=95,
            failed_count=5,
            metrics={"accuracy": 0.85, "precision": 0.82, "recall": 0.90, "f1": 0.86},
        )
        assert results.metrics["accuracy"] == 0.85


class TestOperatorReport:
    def test_create(self):
        report = OperatorReport(
            operator="multiclass-classification",
            description="相关性二分类评估",
            total_count=100,
            metrics={"accuracy": 0.85},
        )
        assert report.operator == "multiclass-classification"


class TestEvalReport:
    def test_create(self):
        op_report = OperatorReport(
            operator="test",
            total_count=50,
            metrics={"accuracy": 0.8},
        )
        report = EvalReport(
            report_id="rpt_001",
            task_description="搜索相关性评估",
            total_evaluated=50,
            operators=[op_report],
            summary="整体表现良好",
            recommendations=["继续保持"],
        )
        assert report.total_evaluated == 50
        assert len(report.operators) == 1

    def test_serialization(self):
        op_report = OperatorReport(
            operator="quality-scoring",
            total_count=100,
            metrics={"avg_score": 0.72},
        )
        report = EvalReport(
            report_id="rpt_002",
            total_evaluated=100,
            operators=[op_report],
        )
        data = report.model_dump()
        restored = EvalReport(**data)
        assert restored.report_id == report.report_id
