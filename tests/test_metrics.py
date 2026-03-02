"""测试指标计算模块"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.metrics import compute_multiclass_metrics, compute_scoring_metrics, compute_citation_check_metrics
from scripts.utils.schemas import EvalResult, EvalStatus


def make_scoring_result(eval_id, prediction, score):
    return EvalResult(
        eval_id=eval_id,
        operator="quality-scoring",
        prediction=prediction,
        score=score,
        passed=score >= 0.5,
    )


def make_multiclass_result(eval_id, prediction, expected):
    return EvalResult(
        eval_id=eval_id,
        operator="multiclass-classification",
        prediction=prediction,
        expected=expected,
        score=1.0 if str(prediction) == str(expected) else 0.0,
        passed=str(prediction) == str(expected),
    )


class TestMulticlassMetrics:
    def test_perfect_three_class(self):
        results = [
            make_multiclass_result("1", "A", "A"),
            make_multiclass_result("2", "B", "B"),
            make_multiclass_result("3", "C", "C"),
        ]
        metrics = compute_multiclass_metrics(results)
        assert metrics["accuracy"] == 1.0
        assert metrics["macro_precision"] == 1.0
        assert metrics["macro_recall"] == 1.0
        assert metrics["macro_f1"] == 1.0

    def test_global_accuracy(self):
        # 4 条，2 条正确
        results = [
            make_multiclass_result("1", "A", "A"),
            make_multiclass_result("2", "B", "A"),
            make_multiclass_result("3", "C", "C"),
            make_multiclass_result("4", "A", "B"),
        ]
        metrics = compute_multiclass_metrics(results)
        assert metrics["accuracy"] == 0.5
        assert metrics["total"] == 4

    def test_per_class_metrics(self):
        # 标签 0/1/2，模拟相关性三分类
        results = [
            make_multiclass_result("1", "0", "0"),
            make_multiclass_result("2", "0", "0"),
            make_multiclass_result("3", "1", "1"),
            make_multiclass_result("4", "2", "1"),  # 误判
            make_multiclass_result("5", "2", "2"),
        ]
        metrics = compute_multiclass_metrics(results)
        assert "per_class_metrics" in metrics
        # 标签 "1": TP=1, FP=0, FN=1 → precision=1.0, recall=0.5
        assert metrics["per_class_metrics"]["1"]["precision"] == 1.0
        assert metrics["per_class_metrics"]["1"]["recall"] == 0.5

    def test_confusion_matrix_structure(self):
        results = [
            make_multiclass_result("1", "A", "A"),
            make_multiclass_result("2", "B", "A"),
        ]
        metrics = compute_multiclass_metrics(results)
        cm = metrics["confusion_matrix"]
        assert cm["A"]["A"] == 1  # 正确预测 A
        assert cm["A"]["B"] == 1  # A 被误判为 B

    def test_labels_auto_detected(self):
        results = [
            make_multiclass_result("1", "X", "X"),
            make_multiclass_result("2", "Y", "Z"),
        ]
        metrics = compute_multiclass_metrics(results)
        assert set(metrics["labels"]) == {"X", "Y", "Z"}

    def test_empty_results(self):
        metrics = compute_multiclass_metrics([])
        assert metrics["accuracy"] == 0.0
        assert metrics["total"] == 0

    def test_skips_failed_results(self):
        results = [
            make_multiclass_result("1", "A", "A"),
            EvalResult(
                eval_id="2",
                operator="multiclass-classification",
                prediction=None,
                score=0.0,
                passed=False,
                status=EvalStatus.FAILED,
                error_message="API error",
            ),
        ]
        metrics = compute_multiclass_metrics(results)
        assert metrics["total"] == 1


class TestScoringMetrics:
    def test_basic_scoring(self):
        results = [
            make_scoring_result("1", 2, 1.0),
            make_scoring_result("2", 1, 0.5),
            make_scoring_result("3", 0, 0.0),
        ]
        metrics = compute_scoring_metrics(results)
        assert metrics["avg_score"] == 0.5
        assert metrics["median_score"] == 0.5
        assert metrics["min_score"] == 0.0
        assert metrics["max_score"] == 1.0
        assert metrics["total"] == 3

    def test_label_distribution(self):
        results = [
            make_scoring_result("1", 2, 1.0),
            make_scoring_result("2", 2, 1.0),
            make_scoring_result("3", 1, 0.5),
            make_scoring_result("4", 0, 0.0),
        ]
        metrics = compute_scoring_metrics(results)
        assert metrics["label_distribution"] == {0: 1, 1: 1, 2: 2}

    def test_empty_results(self):
        metrics = compute_scoring_metrics([])
        assert metrics["avg_score"] == 0.0
        assert metrics["total"] == 0

    def test_all_same_score(self):
        results = [make_scoring_result(str(i), 1, 0.5) for i in range(5)]
        metrics = compute_scoring_metrics(results)
        assert metrics["avg_score"] == 0.5
        assert metrics["median_score"] == 0.5


def make_citation_result(eval_id, prediction, status=EvalStatus.SUCCESS):
    return EvalResult(
        eval_id=eval_id,
        operator="citation-check",
        prediction=prediction,
        score=1.0 if prediction == "supported" else 0.0,
        passed=(prediction == "supported"),
        status=status,
        reasoning="test reasoning",
    )


class TestCitationCheckMetrics:
    def test_basic_metrics(self):
        results = [
            make_citation_result("1", "supported"),
            make_citation_result("2", "supported"),
            make_citation_result("3", "contradicted"),
            make_citation_result("4", "fabricated"),
            make_citation_result("5", "url_invalid"),
        ]
        metrics = compute_citation_check_metrics(results)
        assert metrics["total"] == 5
        assert metrics["url_valid_count"] == 4
        assert metrics["url_invalid_count"] == 1
        assert metrics["url_valid_rate"] == 0.8
        assert metrics["verdict_distribution"]["supported"] == 2
        assert metrics["verdict_distribution"]["contradicted"] == 1
        assert metrics["verdict_distribution"]["fabricated"] == 1
        # faithfulness = 2 / (2+1+1) = 0.5
        assert metrics["faithfulness_rate"] == 0.5
        assert metrics["hallucination_rate"] == 0.5

    def test_all_supported(self):
        results = [make_citation_result(str(i), "supported") for i in range(10)]
        metrics = compute_citation_check_metrics(results)
        assert metrics["url_valid_rate"] == 1.0
        assert metrics["faithfulness_rate"] == 1.0
        assert metrics["hallucination_rate"] == 0.0

    def test_all_url_invalid(self):
        results = [make_citation_result(str(i), "url_invalid") for i in range(3)]
        metrics = compute_citation_check_metrics(results)
        assert metrics["url_valid_count"] == 0
        assert metrics["url_invalid_count"] == 3
        assert metrics["url_valid_rate"] == 0.0
        # No judged items, faithfulness should be 0
        assert metrics["faithfulness_rate"] == 0.0

    def test_empty_results(self):
        metrics = compute_citation_check_metrics([])
        assert metrics["total"] == 0

    def test_skips_failed_results(self):
        results = [
            make_citation_result("1", "supported"),
            make_citation_result("2", "contradicted", status=EvalStatus.FAILED),
        ]
        metrics = compute_citation_check_metrics(results)
        assert metrics["total"] == 1
        assert metrics["faithfulness_rate"] == 1.0

    def test_mixed_verdicts(self):
        results = [
            make_citation_result("1", "supported"),
            make_citation_result("2", "supported"),
            make_citation_result("3", "supported"),
            make_citation_result("4", "contradicted"),
        ]
        metrics = compute_citation_check_metrics(results)
        # faithfulness = 3/4 = 0.75
        assert metrics["faithfulness_rate"] == 0.75
        assert metrics["hallucination_rate"] == 0.25
