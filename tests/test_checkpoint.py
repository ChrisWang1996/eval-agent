"""测试 CheckpointManager 断点续跑"""
import json
import pytest

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.utils.checkpoint import CheckpointManager, CHECKPOINT_FILENAME
from scripts.utils.schemas import EvalResult, EvalStatus


def _make_result(eval_id: str, score: float = 1.0, operator: str = "test-op") -> EvalResult:
    return EvalResult(
        eval_id=eval_id,
        operator=operator,
        prediction="yes",
        expected="yes",
        score=score,
        passed=True,
        reasoning="ok",
    )


class TestCleanStart:
    """干净启动（无 checkpoint 文件）"""

    def test_load_completed_ids_empty(self, tmp_path):
        ckpt = CheckpointManager(str(tmp_path / "results"))
        ids = ckpt.load_completed_ids()
        assert ids == set()

    def test_load_all_results_empty(self, tmp_path):
        ckpt = CheckpointManager(str(tmp_path / "results"))
        results = ckpt.load_all_results()
        assert results == []


class TestSaveAndLoad:
    """保存和加载"""

    def test_save_single(self, tmp_path):
        d = tmp_path / "results"
        ckpt = CheckpointManager(str(d))
        r = _make_result("e1")
        ckpt.save(r)

        results = ckpt.load_all_results()
        assert len(results) == 1
        assert results[0].eval_id == "e1"

    def test_save_multiple(self, tmp_path):
        d = tmp_path / "results"
        ckpt = CheckpointManager(str(d))
        for i in range(5):
            ckpt.save(_make_result(f"e{i}"))

        results = ckpt.load_all_results()
        assert len(results) == 5
        assert {r.eval_id for r in results} == {f"e{i}" for i in range(5)}

    def test_file_is_jsonl(self, tmp_path):
        d = tmp_path / "results"
        ckpt = CheckpointManager(str(d))
        ckpt.save(_make_result("e1"))
        ckpt.save(_make_result("e2"))

        ckpt_file = d / CHECKPOINT_FILENAME
        lines = ckpt_file.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 2
        for line in lines:
            data = json.loads(line)
            assert "eval_id" in data


class TestResume:
    """断点续跑：模拟进程崩溃后重新启动"""

    def test_resume_skips_completed(self, tmp_path):
        d = tmp_path / "results"

        # 第一轮：保存 3 条后"崩溃"
        ckpt1 = CheckpointManager(str(d))
        for i in range(3):
            ckpt1.save(_make_result(f"e{i}"))
        # 模拟崩溃：不调用 cleanup，直接丢弃 ckpt1

        # 第二轮：重新启动
        ckpt2 = CheckpointManager(str(d))
        completed = ckpt2.load_completed_ids()
        assert completed == {"e0", "e1", "e2"}

        # 只处理未完成的
        all_ids = [f"e{i}" for i in range(5)]
        for eid in all_ids:
            if eid not in completed:
                ckpt2.save(_make_result(eid))

        results = ckpt2.load_all_results()
        assert len(results) == 5

    def test_resume_preserves_original_data(self, tmp_path):
        d = tmp_path / "results"

        ckpt1 = CheckpointManager(str(d))
        ckpt1.save(_make_result("e1", score=0.8))

        ckpt2 = CheckpointManager(str(d))
        results = ckpt2.load_all_results()
        assert results[0].score == 0.8


class TestCorruptLines:
    """损坏行容错"""

    def test_skip_corrupt_lines(self, tmp_path):
        d = tmp_path / "results"
        d.mkdir(parents=True)
        ckpt_file = d / CHECKPOINT_FILENAME

        r1 = _make_result("e1")
        r3 = _make_result("e3")

        lines = [
            r1.model_dump_json(),
            "THIS IS NOT JSON",
            r3.model_dump_json(),
        ]
        ckpt_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        ckpt = CheckpointManager(str(d))
        ids = ckpt.load_completed_ids()
        assert ids == {"e1", "e3"}

        results = ckpt.load_all_results()
        assert len(results) == 2

    def test_skip_empty_lines(self, tmp_path):
        d = tmp_path / "results"
        d.mkdir(parents=True)
        ckpt_file = d / CHECKPOINT_FILENAME

        r = _make_result("e1")
        content = "\n" + r.model_dump_json() + "\n\n"
        ckpt_file.write_text(content, encoding="utf-8")

        ckpt = CheckpointManager(str(d))
        results = ckpt.load_all_results()
        assert len(results) == 1


class TestDedup:
    """去重：按 eval_id last-write-wins"""

    def test_last_write_wins(self, tmp_path):
        d = tmp_path / "results"
        ckpt = CheckpointManager(str(d))

        ckpt.save(_make_result("e1", score=0.3))
        ckpt.save(_make_result("e1", score=0.9))

        results = ckpt.load_all_results()
        assert len(results) == 1
        assert results[0].score == 0.9

    def test_completed_ids_dedup(self, tmp_path):
        d = tmp_path / "results"
        ckpt = CheckpointManager(str(d))

        ckpt.save(_make_result("e1"))
        ckpt.save(_make_result("e1"))
        ckpt.save(_make_result("e2"))

        ids = ckpt.load_completed_ids()
        assert ids == {"e1", "e2"}


class TestCleanup:
    """清理"""

    def test_cleanup_removes_file(self, tmp_path):
        d = tmp_path / "results"
        ckpt = CheckpointManager(str(d))
        ckpt.save(_make_result("e1"))
        assert (d / CHECKPOINT_FILENAME).exists()

        ckpt.cleanup()
        assert not (d / CHECKPOINT_FILENAME).exists()

    def test_cleanup_no_file_is_noop(self, tmp_path):
        d = tmp_path / "results"
        ckpt = CheckpointManager(str(d))
        ckpt.cleanup()  # should not raise

    def test_creates_results_dir(self, tmp_path):
        d = tmp_path / "nested" / "results"
        ckpt = CheckpointManager(str(d))
        assert d.exists()
