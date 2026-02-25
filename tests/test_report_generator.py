"""report_generator 单元测试"""
import json
import pytest
from pathlib import Path

from scripts.report_generator import (
    load_operator_results,
    build_operator_reports,
    generate_recommendations,
    generate_markdown_report,
)
from scripts.utils.schemas import (
    EvalResult, EvalStatus, OperatorResults, OperatorReport, EvalReport,
)


@pytest.fixture
def sample_operator_results():
    """构造两个算子的结果"""
    binary_results = OperatorResults(
        operator="multiclass-classification",
        results=[
            EvalResult(eval_id="e001", operator="multiclass-classification", prediction=1, expected=1, score=1.0, passed=True),
            EvalResult(eval_id="e002", operator="multiclass-classification", prediction=0, expected=1, score=0.0, passed=False),
            EvalResult(eval_id="e003", operator="multiclass-classification", prediction=1, expected=0, score=0.0, passed=False),
        ],
        total_count=3,
        success_count=3,
        failed_count=0,
        metrics={"accuracy": 0.333, "precision": 0.5, "recall": 0.5, "f1": 0.5},
    )
    scoring_results = OperatorResults(
        operator="quality-scoring",
        results=[
            EvalResult(eval_id="e010", operator="quality-scoring", prediction=2, score=1.0, passed=True),
            EvalResult(eval_id="e011", operator="quality-scoring", prediction=1, score=0.5, passed=True),
        ],
        total_count=2,
        success_count=2,
        failed_count=0,
        metrics={"avg_score": 0.75, "median_score": 0.75},
    )
    return [binary_results, scoring_results]


class TestBuildOperatorReports:
    def test_builds_reports_for_each_operator(self, sample_operator_results):
        reports = build_operator_reports(sample_operator_results)
        assert len(reports) == 2
        assert reports[0].operator == "multiclass-classification"
        assert reports[1].operator == "quality-scoring"

    def test_captures_failed_examples(self, sample_operator_results):
        reports = build_operator_reports(sample_operator_results)
        binary_report = reports[0]
        assert len(binary_report.failed_examples) == 2
        assert binary_report.failed_examples[0]["eval_id"] == "e002"

    def test_propagates_metrics(self, sample_operator_results):
        reports = build_operator_reports(sample_operator_results)
        assert reports[0].metrics["accuracy"] == 0.333
        assert reports[1].metrics["avg_score"] == 0.75

    def test_limits_failed_examples_to_5(self):
        results = OperatorResults(
            operator="test-op",
            results=[
                EvalResult(eval_id=f"e{i:03d}", operator="test-op", score=0.0, passed=False)
                for i in range(10)
            ],
            total_count=10,
            success_count=0,
            failed_count=10,
            metrics={},
        )
        reports = build_operator_reports([results])
        assert len(reports[0].failed_examples) == 5


class TestGenerateRecommendations:
    def test_low_accuracy_recommendation(self):
        reports = [OperatorReport(operator="multiclass-clf", total_count=10, metrics={"accuracy": 0.5})]
        recs = generate_recommendations(reports)
        assert any("准确率" in r for r in recs)

    def test_low_f1_recommendation(self):
        reports = [OperatorReport(operator="multiclass-clf", total_count=10, metrics={"f1": 0.3})]
        recs = generate_recommendations(reports)
        assert any("F1" in r for r in recs)

    def test_low_avg_score_recommendation(self):
        reports = [OperatorReport(operator="scoring", total_count=10, metrics={"avg_score": 0.4})]
        recs = generate_recommendations(reports)
        assert any("平均分" in r for r in recs)

    def test_all_good(self):
        reports = [OperatorReport(operator="good-op", total_count=10, metrics={"accuracy": 0.9, "f1": 0.85})]
        recs = generate_recommendations(reports)
        assert any("良好" in r for r in recs)


class TestGenerateMarkdownReport:
    def test_contains_basic_info(self):
        report = EvalReport(
            report_id="test-001",
            total_evaluated=5,
            operators=[
                OperatorReport(operator="multiclass-clf", total_count=5, metrics={"accuracy": 0.8}),
            ],
            recommendations=["建议1"],
        )
        md = generate_markdown_report(report)
        assert "test-001" in md
        assert "multiclass-clf" in md
        assert "0.8000" in md
        assert "建议1" in md

    def test_contains_summary_when_present(self):
        report = EvalReport(
            report_id="test-002",
            total_evaluated=3,
            operators=[],
            summary="这是综合分析",
        )
        md = generate_markdown_report(report)
        assert "综合分析" in md
        assert "这是综合分析" in md


class TestLoadOperatorResults:
    def test_loads_from_directory(self, tmp_path):
        op_dir = tmp_path / "multiclass-clf"
        op_dir.mkdir()
        data = OperatorResults(
            operator="multiclass-clf",
            results=[],
            total_count=0,
            success_count=0,
            failed_count=0,
        )
        (op_dir / "results.json").write_text(json.dumps(data.model_dump()), encoding="utf-8")
        results = load_operator_results(str(tmp_path))
        assert len(results) == 1
        assert results[0].operator == "multiclass-clf"

    def test_empty_directory(self, tmp_path):
        results = load_operator_results(str(tmp_path))
        assert results == []

    def test_nonexistent_directory(self, tmp_path):
        results = load_operator_results(str(tmp_path / "nonexistent"))
        assert results == []
