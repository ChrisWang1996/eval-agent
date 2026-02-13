"""测试指标计算模块"""
import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.metrics import compute_binary_metrics, compute_scoring_metrics
from scripts.utils.schemas import EvalResult, EvalStatus


def make_binary_result(eval_id, prediction, expected):
    return EvalResult(
        eval_id=eval_id,
        operator="binary-classification",
        prediction=prediction,
        expected=expected,
        score=1.0 if prediction == expected else 0.0,
        passed=prediction == expected,
    )


def make_scoring_result(eval_id, prediction, score):
    return EvalResult(
        eval_id=eval_id,
        operator="quality-scoring",
        prediction=prediction,
        score=score,
        passed=score >= 0.5,
    )


class TestBinaryMetrics:
    def test_perfect_classification(self):
        results = [
            make_binary_result("1", 1, 1),
            make_binary_result("2", 0, 0),
            make_binary_result("3", 1, 1),
            make_binary_result("4", 0, 0),
        ]
        metrics = compute_binary_metrics(results)
        assert metrics["accuracy"] == 1.0
        assert metrics["precision"] == 1.0
        assert metrics["recall"] == 1.0
        assert metrics["f1"] == 1.0

    def test_all_wrong(self):
        results = [
            make_binary_result("1", 1, 0),
            make_binary_result("2", 0, 1),
        ]
        metrics = compute_binary_metrics(results)
        assert metrics["accuracy"] == 0.0
        assert metrics["precision"] == 0.0
        assert metrics["recall"] == 0.0

    def test_mixed_results(self):
        results = [
            make_binary_result("1", 1, 1),  # TP
            make_binary_result("2", 1, 0),  # FP
            make_binary_result("3", 0, 1),  # FN
            make_binary_result("4", 0, 0),  # TN
        ]
        metrics = compute_binary_metrics(results)
        assert metrics["accuracy"] == 0.5
        assert metrics["precision"] == 0.5
        assert metrics["recall"] == 0.5
        assert metrics["confusion_matrix"] == {"tp": 1, "fp": 1, "fn": 1, "tn": 1}

    def test_empty_results(self):
        metrics = compute_binary_metrics([])
        assert metrics["accuracy"] == 0.0
        assert metrics["total"] == 0

    def test_skips_failed_results(self):
        results = [
            make_binary_result("1", 1, 1),
            EvalResult(
                eval_id="2",
                operator="binary-classification",
                prediction=None,
                score=0.0,
                passed=False,
                status=EvalStatus.FAILED,
                error_message="API error",
            ),
        ]
        metrics = compute_binary_metrics(results)
        assert metrics["total"] == 1

    def test_all_positive_predictions(self):
        results = [
            make_binary_result("1", 1, 1),  # TP
            make_binary_result("2", 1, 1),  # TP
            make_binary_result("3", 1, 0),  # FP
        ]
        metrics = compute_binary_metrics(results)
        assert metrics["recall"] == 1.0
        assert metrics["precision"] == pytest.approx(2/3, abs=0.01)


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
