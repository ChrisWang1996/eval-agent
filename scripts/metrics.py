"""
评估指标计算工具
用法:
  python scripts/metrics.py multiclass <results_file>   计算多分类指标（含二分类）
  python scripts/metrics.py scoring <results_file>      计算评分指标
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


def compute_multiclass_metrics(results: list[EvalResult]) -> dict:
    """计算多分类指标: 混淆矩阵、各标签 P/R/F1、全局 ACC、宏平均"""
    valid = [
        r for r in results
        if r.status == EvalStatus.SUCCESS
        and r.prediction is not None
        and r.expected is not None
    ]
    if not valid:
        return {"accuracy": 0.0, "total": 0}

    predictions = [str(r.prediction) for r in valid]
    actuals = [str(r.expected) for r in valid]
    labels = sorted(set(actuals) | set(predictions))

    # 混淆矩阵: confusion[actual][predicted]
    confusion = {l: {ll: 0 for ll in labels} for l in labels}
    correct = 0
    for pred, actual in zip(predictions, actuals):
        confusion[actual][pred] += 1
        if pred == actual:
            correct += 1

    total = len(valid)
    accuracy = correct / total

    # 各类别 P / R / F1
    per_class = {}
    for label in labels:
        tp = confusion[label][label]
        fp = sum(confusion[other][label] for other in labels if other != label)
        fn = sum(confusion[label][other] for other in labels if other != label)
        support = sum(confusion[label].values())

        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

        per_class[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }

    # 宏平均
    n_cls = len(labels)
    macro_precision = sum(v["precision"] for v in per_class.values()) / n_cls
    macro_recall = sum(v["recall"] for v in per_class.values()) / n_cls
    macro_f1 = sum(v["f1"] for v in per_class.values()) / n_cls

    return {
        "accuracy": round(accuracy, 4),
        "macro_precision": round(macro_precision, 4),
        "macro_recall": round(macro_recall, 4),
        "macro_f1": round(macro_f1, 4),
        "per_class_metrics": per_class,
        "confusion_matrix": confusion,
        "labels": labels,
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


PLAN_TREE_DIMENSIONS = [
    "intent_completeness",
    "logical_dependency",
    "financial_validity",
    "factual_accuracy",
    "parallelism_efficiency",
    "instruction_executability",
]


def compute_plan_tree_metrics(results: list[EvalResult]) -> dict:
    """计算规划树评估指标：各维度均值、通过率、环检测统计。

    prediction 字段应为 dict，包含 6 个维度分数（0-5）和 has_cycle 标志。
    score 字段应为归一化后的 overall_score（overall/5.0）。
    passed 字段：overall_score >= 3.0 且所有维度 >= 2.0。
    """
    valid = [
        r for r in results
        if r.status == EvalStatus.SUCCESS
        and isinstance(r.prediction, dict)
    ]
    if not valid:
        return {"total": 0}

    overall_scores = []
    dim_scores: dict[str, list[float]] = {d: [] for d in PLAN_TREE_DIMENSIONS}
    pass_count = 0
    cycle_count = 0

    for r in valid:
        pred = r.prediction
        overall_scores.append(r.score * 5.0)  # 反归一化到 0-5
        if r.passed:
            pass_count += 1
        if pred.get("has_cycle", False):
            cycle_count += 1
        for d in PLAN_TREE_DIMENSIONS:
            if d in pred and isinstance(pred[d], (int, float)):
                dim_scores[d].append(float(pred[d]))

    n = len(valid)
    avg_overall = sum(overall_scores) / n

    dimension_averages = {}
    for d in PLAN_TREE_DIMENSIONS:
        scores = dim_scores[d]
        dimension_averages[d] = round(sum(scores) / len(scores), 4) if scores else 0.0

    return {
        "avg_overall_score": round(avg_overall, 4),
        "dimension_averages": dimension_averages,
        "pass_rate": round(pass_count / n, 4),
        "cycle_detected_count": cycle_count,
        "score_distribution": {
            "below_2": sum(1 for s in overall_scores if s < 2.0),
            "2_to_3": sum(1 for s in overall_scores if 2.0 <= s < 3.0),
            "3_to_4": sum(1 for s in overall_scores if 3.0 <= s < 4.0),
            "above_4": sum(1 for s in overall_scores if s >= 4.0),
        },
        "total": n,
    }


def compute_citation_check_metrics(results: list[EvalResult]) -> dict:
    """计算溯源核查指标：URL 有效率、内容忠实度、各类别分布。

    prediction 字段应为 "supported"/"contradicted"/"fabricated"/"url_invalid" 之一。
    score 字段：supported=1.0，其余=0.0。
    """
    valid = [r for r in results if r.status == EvalStatus.SUCCESS]
    if not valid:
        return {"total": 0}

    total = len(valid)

    # URL 有效性统计
    url_invalid = [r for r in valid if r.prediction == "url_invalid"]
    url_valid_items = [r for r in valid if r.prediction != "url_invalid"]

    url_valid_rate = len(url_valid_items) / total

    # 内容忠实度统计（仅 url_valid 的项）
    verdict_counts = Counter(r.prediction for r in url_valid_items)
    supported = verdict_counts.get("supported", 0)
    contradicted = verdict_counts.get("contradicted", 0)
    fabricated = verdict_counts.get("fabricated", 0)
    judged_total = supported + contradicted + fabricated

    faithfulness_rate = supported / judged_total if judged_total else 0.0

    return {
        "total": total,
        "url_valid_count": len(url_valid_items),
        "url_invalid_count": len(url_invalid),
        "url_valid_rate": round(url_valid_rate, 4),
        "verdict_distribution": {
            "supported": supported,
            "contradicted": contradicted,
            "fabricated": fabricated,
        },
        "faithfulness_rate": round(faithfulness_rate, 4),
        "hallucination_rate": round(1 - faithfulness_rate, 4),
    }


def compute_compression_metrics(results: list[EvalResult]) -> dict:
    """计算信息压缩评估指标：分数分布、问题标签分布、通过率。

    prediction 字段应为 float（0.0-5.0）。
    score 字段应为归一化后的分数（prediction / 5.0）。
    passed 字段：raw_score >= 3.0。
    metadata["issues"] 中存放问题标签列表。
    """
    valid = [r for r in results if r.status == EvalStatus.SUCCESS]
    if not valid:
        return {"total": 0}

    n = len(valid)
    raw_scores = [r.prediction for r in valid if isinstance(r.prediction, (int, float))]
    pass_count = sum(1 for r in valid if r.passed)

    sorted_scores = sorted(raw_scores)
    mid = len(sorted_scores) // 2
    median = (
        sorted_scores[mid]
        if len(sorted_scores) % 2
        else (sorted_scores[mid - 1] + sorted_scores[mid]) / 2
    )

    score_distribution = {
        "0_to_1": sum(1 for s in raw_scores if 0 <= s < 1),
        "1_to_2": sum(1 for s in raw_scores if 1 <= s < 2),
        "2_to_3": sum(1 for s in raw_scores if 2 <= s < 3),
        "3_to_4": sum(1 for s in raw_scores if 3 <= s < 4),
        "4_to_5": sum(1 for s in raw_scores if 4 <= s <= 5),
    }

    all_issues: list[str] = []
    for r in valid:
        issues = (r.metadata or {}).get("issues", [])
        all_issues.extend(issues)
    issue_distribution = dict(Counter(all_issues))

    return {
        "avg_score": round(sum(raw_scores) / len(raw_scores), 4) if raw_scores else 0.0,
        "median_score": round(median, 4),
        "min_score": round(min(raw_scores), 4) if raw_scores else 0.0,
        "max_score": round(max(raw_scores), 4) if raw_scores else 0.0,
        "pass_rate": round(pass_count / n, 4),
        "score_distribution": score_distribution,
        "issue_distribution": issue_distribution,
        "total": n,
    }


def main():
    if len(sys.argv) < 3:
        print("用法:")
        print("  python scripts/metrics.py multiclass <results_file>")
        print("  python scripts/metrics.py scoring <results_file>")
        print("  python scripts/metrics.py plan-tree <results_file>")
        print("  python scripts/metrics.py citation-check <results_file>")
        print("  python scripts/metrics.py compression <results_file>")
        sys.exit(1)

    mode = sys.argv[1]
    results_file = sys.argv[2]

    with open(results_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    operator_results = OperatorResults(**data)
    results = operator_results.results

    if mode == "multiclass":
        metrics = compute_multiclass_metrics(results)
    elif mode == "scoring":
        metrics = compute_scoring_metrics(results)
    elif mode == "plan-tree":
        metrics = compute_plan_tree_metrics(results)
    elif mode == "citation-check":
        metrics = compute_citation_check_metrics(results)
    elif mode == "compression":
        metrics = compute_compression_metrics(results)
    else:
        print(f"未知模式: {mode}")
        sys.exit(1)

    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
