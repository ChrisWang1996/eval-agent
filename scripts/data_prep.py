"""
数据准备脚本
加载、校验和标准化评估输入数据
用法: python scripts/data_prep.py <input_file> <output_dir>
"""
import sys
import json
import uuid
import logging
from pathlib import Path

# 将项目根目录加入 sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.utils.schemas import EvalItem, PreparedData, DataSummary
from scripts.utils.file_io import SafeFileIO

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def load_input_data(input_file: str) -> list[dict]:
    """加载 .json 或 .jsonl 格式的输入数据"""
    path = Path(input_file)
    if not path.exists():
        raise FileNotFoundError(f"输入文件不存在: {input_file}")

    records = []
    if path.suffix == ".jsonl":
        with open(path, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as e:
                    logger.warning(f"第 {line_num} 行 JSON 解析失败: {e}")
    elif path.suffix == ".json":
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                records = data
            else:
                records = [data]
    else:
        raise ValueError(f"不支持的文件格式: {path.suffix}，仅支持 .json 和 .jsonl")

    return records


def normalize_record(record: dict, index: int) -> tuple[EvalItem | None, str | None]:
    """将原始记录标准化为 EvalItem，返回 (item, error_message)"""
    # 提取字段，支持多种字段名
    input_text = record.get("input_text") or record.get("input") or record.get("question")
    output_text = record.get("output_text") or record.get("output") or record.get("answer") or record.get("response")
    expected = record.get("expected_output") or record.get("expected") or record.get("reference") or record.get("ground_truth")
    eval_id = record.get("eval_id") or record.get("id") or f"eval_{index:04d}"
    metadata = record.get("metadata", {})

    if not input_text:
        return None, f"记录 {index}: 缺少 input_text/input 字段"
    if not output_text:
        return None, f"记录 {index}: 缺少 output_text/output 字段"

    item = EvalItem(
        eval_id=str(eval_id),
        input_text=str(input_text),
        output_text=str(output_text),
        expected=str(expected) if expected else None,
        metadata=metadata if isinstance(metadata, dict) else {},
    )
    return item, None


def run(input_file: str, output_dir: str) -> None:
    """主执行函数"""
    fio = SafeFileIO(
        allowed_write_dirs=output_dir,
        allowed_read_dirs=[str(Path(input_file).parent), str(PROJECT_ROOT / "config")],
    )

    logger.info(f"加载输入数据: {input_file}")
    raw_records = load_input_data(input_file)
    logger.info(f"共加载 {len(raw_records)} 条原始记录")

    items: list[EvalItem] = []
    errors: list[str] = []

    for i, record in enumerate(raw_records):
        item, error = normalize_record(record, i)
        if item:
            items.append(item)
        else:
            errors.append(error)

    # 统计类别分布
    category_dist: dict[str, int] = {}
    for item in items:
        cat = item.metadata.get("category", "unknown")
        category_dist[cat] = category_dist.get(cat, 0) + 1

    # 构建输出
    prepared = PreparedData(total_count=len(items), items=items)
    summary = DataSummary(
        total_count=len(raw_records),
        valid_count=len(items),
        invalid_count=len(errors),
        category_distribution=category_dist,
        sample_ids=[item.eval_id for item in items[:5]],
    )

    # 写入文件
    output_path = Path(output_dir)
    fio.write_json(str(output_path / "prepared.json"), prepared.model_dump())
    fio.write_json(str(output_path / "summary.json"), summary.model_dump())

    # 写入错误日志
    if errors:
        error_log = "\n".join(errors)
        fio.write_text(str(output_path / "errors.log"), error_log)
        logger.warning(f"有 {len(errors)} 条无效数据，详见 errors.log")

    logger.info(f"数据准备完成: {len(items)} 条有效数据, {len(errors)} 条无效数据")
    logger.info(f"类别分布: {category_dist}")


def main():
    if len(sys.argv) < 3:
        print("用法: python scripts/data_prep.py <input_file> <output_dir>")
        sys.exit(1)

    input_file = sys.argv[1]
    output_dir = sys.argv[2]
    run(input_file, output_dir)


if __name__ == "__main__":
    main()
