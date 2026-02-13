"""
评估指标计算工具
用法:
  python scripts/metrics.py binary <results_file>    计算二分类指标
  python scripts/metrics.py scoring <results_file>   计算评分指标
"""
import sys
import json
import logging
from pathlib import Path
from collections import Counter

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.utils.schemas import EvalResult, OperatorResults, EvalStatus

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def compute_binary_metrics(results: list[EvalResult]) -> dict:
    """计算二分类指标: accuracy, precision, recall, f1"""
    tp = fp = fn = tn = 0
    for r in results:
        if r.status != EvalStatus.SUCCESS:
            continue
        predicted = int(r.prediction) if r.prediction is not None else 0
        actual = int(r.expected) if r.expected is not None else 0
        if predicted == 1 and actual == 1:
            tp += 1
        elif predicted == 1 and actual == 0:
            fp += 1
        elif predicted == 0 and actual == 1:
            fn += 1
        else:
            tn += 1

    total = tp + fp + fn + tn
    accuracy = (tp + tn) / total if total else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    return {
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "total": total,
    }


def compute_scoring_metrics(results: list[EvalResult], scale: list[int] = None) -> dict:
    """计算评分指标: 分布、均值、中位数"""
    scores = []
    labels = []
    for r in results:
        if r.status != EvalStatus.SUCCESS:
            continue
        scores.append(r.score)
        if r.prediction is not None:
            labels.append(r.prediction)

    if not scores:
        return {"avg_score": 0.0, "total": 0}

    sorted_scores = sorted(scores)
    n = len(sorted_scores)
    median = sorted_scores[n // 2] if n % 2 else (sorted_scores[n // 2 - 1] + sorted_scores[n // 2]) / 2

    result = {
        "avg_score": round(sum(scores) / n, 4),
        "median_score": round(median, 4),
        "min_score": round(min(scores), 4),
        "max_score": round(max(scores), 4),
        "total": n,
    }

    # 如果有离散标签（如 0/1/2），计算分布
    if labels:
        dist = Counter(labels)
        result["label_distribution"] = dict(sorted(dist.items(), key=lambda x: str(x[0])))

    return result


def main():
    if len(sys.argv) < 3:
        print("用法:")
        print("  python scripts/metrics.py binary <results_file>")
        print("  python scripts/metrics.py scoring <results_file>")
        sys.exit(1)

    mode = sys.argv[1]
    results_file = sys.argv[2]

    with open(results_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    operator_results = OperatorResults(**data)
    results = operator_results.results

    if mode == "binary":
        metrics = compute_binary_metrics(results)
    elif mode == "scoring":
        metrics = compute_scoring_metrics(results)
    else:
        print(f"未知模式: {mode}")
        sys.exit(1)

    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
