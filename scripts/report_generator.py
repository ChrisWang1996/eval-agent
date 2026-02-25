"""
报告生成脚本
汇总所有算子的评估结果生成最终报告
用法: python scripts/report_generator.py <results_dir> <output_dir>
"""
import sys
import json
import uuid
import logging
from pathlib import Path
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.utils.schemas import (
    OperatorResults, OperatorReport, EvalReport, EvalStatus,
)
from scripts.utils.file_io import SafeFileIO

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def load_operator_results(results_dir: str) -> list[OperatorResults]:
    """加载所有算子的评估结果"""
    results = []
    results_path = Path(results_dir)

    if not results_path.exists():
        logger.error(f"结果目录不存在: {results_dir}")
        return results

    for operator_dir in sorted(results_path.iterdir()):
        if not operator_dir.is_dir():
            continue
        results_file = operator_dir / "results.json"
        if results_file.exists():
            try:
                with open(results_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                operator_result = OperatorResults(**data)
                results.append(operator_result)
                logger.info(f"加载算子 {operator_result.operator} 结果: {operator_result.total_count} 条")
            except Exception as e:
                logger.error(f"加载 {results_file} 失败: {e}")

    return results


def build_operator_reports(all_results: list[OperatorResults]) -> list[OperatorReport]:
    """为每个算子构建报告"""
    reports = []
    for op_result in all_results:
        # 收集失败/低分案例（最多 5 条）
        failed_examples = []
        for r in op_result.results:
            if (not r.passed or r.status == EvalStatus.FAILED) and len(failed_examples) < 5:
                failed_examples.append({
                    "eval_id": r.eval_id,
                    "score": r.score,
                    "prediction": r.prediction,
                    "expected": r.expected,
                    "reasoning": r.reasoning[:200] if r.reasoning else "",
                    "error": r.error_message or "",
                })

        report = OperatorReport(
            operator=op_result.operator,
            description=f"算子 {op_result.operator} 评估了 {op_result.total_count} 条数据",
            total_count=op_result.total_count,
            metrics=op_result.metrics,
            failed_examples=failed_examples,
        )
        reports.append(report)

    return reports


def generate_recommendations(op_reports: list[OperatorReport]) -> list[str]:
    """基于算子报告生成改进建议"""
    recommendations = []

    for report in op_reports:
        metrics = report.metrics
        # 全局准确率（二分类/多分类通用）
        if "accuracy" in metrics and metrics["accuracy"] < 0.7:
            recommendations.append(
                f"算子「{report.operator}」全局准确率仅 {metrics['accuracy']:.2%}，建议优化模型或调整评估标准。"
            )
        # 多分类：宏平均 F1
        if "macro_f1" in metrics and metrics["macro_f1"] < 0.5:
            recommendations.append(
                f"算子「{report.operator}」宏平均 F1 仅 {metrics['macro_f1']:.3f}，各类别表现差异可能较大，建议逐类分析。"
            )
        # 多分类：找出表现最差的类别
        if "per_class_metrics" in metrics:
            per_class = metrics["per_class_metrics"]
            worst_label = min(per_class, key=lambda l: per_class[l].get("f1", 1.0))
            worst_f1 = per_class[worst_label].get("f1", 0.0)
            if worst_f1 < 0.5:
                recommendations.append(
                    f"算子「{report.operator}」类别「{worst_label}」F1 仅 {worst_f1:.3f}"
                    f"（support={per_class[worst_label].get('support', '?')}，"
                    f"precision={per_class[worst_label].get('precision', 0):.3f}，"
                    f"recall={per_class[worst_label].get('recall', 0):.3f}），需重点关注。"
                )
        # 二分类：F1（无 macro_f1 时才判断）
        if "f1" in metrics and "macro_f1" not in metrics and metrics["f1"] < 0.5:
            recommendations.append(
                f"算子「{report.operator}」F1 分数仅 {metrics['f1']:.3f}，P/R 可能严重不平衡。"
            )
        # 评分指标
        if "avg_score" in metrics and metrics["avg_score"] < 0.5:
            recommendations.append(
                f"算子「{report.operator}」平均分仅 {metrics['avg_score']:.3f}，整体质量偏低。"
            )

    if not recommendations:
        recommendations.append("所有算子表现良好，建议持续监控和优化。")

    return recommendations


def generate_markdown_report(eval_report: EvalReport) -> str:
    """生成 Markdown 格式的评估报告"""
    lines = [
        "# 自动评估报告",
        "",
        f"**报告 ID**: {eval_report.report_id}",
        f"**生成时间**: {eval_report.created_at}",
        f"**评估任务**: {eval_report.task_description or '未指定'}",
        f"**总评估条数**: {eval_report.total_evaluated}",
        "",
        "---",
        "",
    ]

    # 各算子结果
    for op in eval_report.operators:
        lines.append(f"## 算子: {op.operator}")
        lines.append("")
        lines.append(f"**描述**: {op.description}")
        lines.append(f"**评估条数**: {op.total_count}")
        lines.append("")

        # 指标表
        if op.metrics:
            is_multiclass = "per_class_metrics" in op.metrics

            if is_multiclass:
                # 全局指标
                lines.append("### 全局指标")
                lines.append("")
                lines.append("| 指标 | 数值 |")
                lines.append("|------|------|")
                for k in ("accuracy", "macro_precision", "macro_recall", "macro_f1", "total"):
                    if k in op.metrics:
                        v = op.metrics[k]
                        lines.append(f"| {k} | {v:.4f} |" if isinstance(v, float) else f"| {k} | {v} |")
                lines.append("")

                # 各标签 P/R/F1 表
                per_class = op.metrics["per_class_metrics"]
                labels = op.metrics.get("labels", sorted(per_class.keys()))
                lines.append("### 各标签指标")
                lines.append("")
                lines.append("| 标签 | Precision | Recall | F1 | Support |")
                lines.append("|------|-----------|--------|----|---------|")
                for label in labels:
                    m = per_class.get(str(label), {})
                    lines.append(
                        f"| {label} | {m.get('precision', 0):.4f} | {m.get('recall', 0):.4f} | {m.get('f1', 0):.4f} | {m.get('support', 0)} |"
                    )
                lines.append("")

                # N×N 混淆矩阵
                cm = op.metrics.get("confusion_matrix", {})
                if cm:
                    lines.append("### 混淆矩阵（行=真实标签，列=预测标签）")
                    lines.append("")
                    header = "| 真实 \\ 预测 | " + " | ".join(str(l) for l in labels) + " |"
                    sep = "|---" * (len(labels) + 1) + "|"
                    lines.append(header)
                    lines.append(sep)
                    for actual in labels:
                        row_vals = " | ".join(str(cm.get(str(actual), {}).get(str(pred), 0)) for pred in labels)
                        lines.append(f"| **{actual}** | {row_vals} |")
                    lines.append("")
            else:
                # 非多分类：保持原有简单表格
                lines.append("| 指标 | 数值 |")
                lines.append("|------|------|")
                for k, v in op.metrics.items():
                    if isinstance(v, float):
                        lines.append(f"| {k} | {v:.4f} |")
                    elif isinstance(v, dict):
                        lines.append(f"| {k} | {json.dumps(v, ensure_ascii=False)} |")
                    else:
                        lines.append(f"| {k} | {v} |")
                lines.append("")

        # 失败案例
        if op.failed_examples:
            lines.append("### 典型问题案例")
            lines.append("")
            for ex in op.failed_examples[:3]:
                lines.append(f"- **{ex['eval_id']}** (分数: {ex['score']:.2f}, 预测: {ex.get('prediction', 'N/A')}, 真值: {ex.get('expected', 'N/A')})")
                if ex.get("reasoning"):
                    lines.append(f"  - 原因: {ex['reasoning'][:150]}")
            lines.append("")

        lines.append("---")
        lines.append("")

    # 改进建议
    lines.append("## 改进建议")
    lines.append("")
    for i, rec in enumerate(eval_report.recommendations, 1):
        lines.append(f"{i}. {rec}")

    # 综合分析
    if eval_report.summary:
        lines.extend(["", "---", "", "## 综合分析", "", eval_report.summary])

    lines.extend(["", "---", "", "*本报告由自动评估系统生成*"])

    return "\n".join(lines)


def run(results_dir: str, output_dir: str) -> None:
    """主执行函数"""
    fio = SafeFileIO(
        allowed_write_dirs=output_dir,
        allowed_read_dirs=[
            str(Path(results_dir).resolve()),
            str(PROJECT_ROOT / "config"),
        ],
    )

    # 加载所有算子结果
    all_results = load_operator_results(results_dir)
    if not all_results:
        logger.error("未找到任何评估结果")
        sys.exit(1)

    # 构建算子报告
    op_reports = build_operator_reports(all_results)

    # 统计总数
    total_evaluated = sum(op.total_count for op in all_results)

    # 生成建议
    recommendations = generate_recommendations(op_reports)

    # 构建最终报告
    eval_report = EvalReport(
        report_id=str(uuid.uuid4())[:8],
        total_evaluated=total_evaluated,
        operators=op_reports,
        recommendations=recommendations,
    )

    # 写入 JSON 报告
    output_path = Path(output_dir)
    fio.write_json(str(output_path / "results.json"), eval_report.model_dump())

    # 写入 Markdown 报告
    md_report = generate_markdown_report(eval_report)
    fio.write_text(str(output_path / "report.md"), md_report)

    logger.info(f"报告生成完成: {len(op_reports)} 个算子, 共 {total_evaluated} 条评估")


def main():
    if len(sys.argv) < 3:
        print("用法: python scripts/report_generator.py <results_dir> <output_dir>")
        sys.exit(1)

    run(sys.argv[1], sys.argv[2])


if __name__ == "__main__":
    main()
