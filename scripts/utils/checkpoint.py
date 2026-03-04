"""
断点续跑管理器
逐条增量保存 EvalResult，支持进程崩溃后自动续跑。

用法：
    from scripts.utils.checkpoint import CheckpointManager

    ckpt = CheckpointManager("tmp/results/plan-tree-evaluation")
    completed_ids = ckpt.load_completed_ids()

    for item in batch.items:
        if item.eval_id in completed_ids:
            continue
        result = evaluate(item)
        ckpt.save(result)

    results = ckpt.load_all_results()
    # ... 写 results.json ...
    ckpt.cleanup()
"""
import json
import logging
from pathlib import Path

from scripts.utils.schemas import EvalResult

logger = logging.getLogger(__name__)

CHECKPOINT_FILENAME = "checkpoint.jsonl"


class CheckpointManager:
    """管理评估结果的增量保存与断点续跑。

    Checkpoint 文件为 JSONL 格式，每行一条 EvalResult。
    每次 save 后立即 flush，保证 crash-safe。
    加载时自动跳过损坏行，按 eval_id 去重（last-write-wins）。
    """

    def __init__(self, results_dir: str) -> None:
        self._dir = Path(results_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._ckpt_path = self._dir / CHECKPOINT_FILENAME
        self._file = None

    def load_completed_ids(self) -> set[str]:
        """启动时加载已完成的 eval_id 集合。"""
        ids: set[str] = set()
        if not self._ckpt_path.exists():
            return ids
        for result in self._iter_valid_lines():
            ids.add(result.eval_id)
        count = len(ids)
        if count > 0:
            logger.info(f"Checkpoint 恢复: 发现 {count} 条已完成的结果，将跳过这些项")
        return ids

    def save(self, result: EvalResult) -> None:
        """追加写入一条 EvalResult 到 checkpoint 文件，立即 flush。"""
        if self._file is None:
            self._file = open(self._ckpt_path, "a", encoding="utf-8")
        line = result.model_dump_json()
        self._file.write(line + "\n")
        self._file.flush()

    def load_all_results(self) -> list[EvalResult]:
        """加载全部结果，按 eval_id 去重（last-write-wins）。"""
        self._close_file()
        seen: dict[str, EvalResult] = {}
        for result in self._iter_valid_lines():
            seen[result.eval_id] = result
        return list(seen.values())

    def cleanup(self) -> None:
        """results.json 写入成功后，删除 checkpoint 文件。"""
        self._close_file()
        if self._ckpt_path.exists():
            self._ckpt_path.unlink()
            logger.info("Checkpoint 文件已清理")

    def _close_file(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None

    def _iter_valid_lines(self):
        """逐行读取 checkpoint，跳过损坏行。"""
        if not self._ckpt_path.exists():
            return
        with open(self._ckpt_path, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    yield EvalResult(**data)
                except (json.JSONDecodeError, Exception) as e:
                    logger.warning(f"Checkpoint 第 {line_num} 行损坏，已跳过: {e}")
