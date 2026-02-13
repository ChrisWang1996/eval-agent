"""
安全文件读写工具
强制写入路径必须在指定的 output/tmp 子目录内
"""
import json
import os
from pathlib import Path


class SafeFileIO:
    """带路径校验的文件 IO"""

    def __init__(self, allowed_write_dirs: str | list[str], allowed_read_dirs: list[str]):
        if isinstance(allowed_write_dirs, str):
            allowed_write_dirs = [allowed_write_dirs]
        self.allowed_write_dirs = [Path(d).resolve() for d in allowed_write_dirs]
        self.allowed_read_dirs = [Path(d).resolve() for d in allowed_read_dirs]

        # 确保写入目录存在
        for d in self.allowed_write_dirs:
            d.mkdir(parents=True, exist_ok=True)

    def _check_write_path(self, path: str) -> Path:
        resolved = Path(path).resolve()
        for allowed_dir in self.allowed_write_dirs:
            if str(resolved).startswith(str(allowed_dir)):
                return resolved
        raise PermissionError(
            f"写入被拒绝: {path} 不在允许的写入目录列表内"
        )

    def _check_read_path(self, path: str) -> Path:
        resolved = Path(path).resolve()
        for allowed_dir in self.allowed_read_dirs:
            if str(resolved).startswith(str(allowed_dir)):
                return resolved
        raise PermissionError(
            f"读取被拒绝: {path} 不在允许的读取目录列表内"
        )

    def write_json(self, path: str, data: dict | list) -> None:
        resolved = self._check_write_path(path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open(resolved, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def read_json(self, path: str) -> dict | list:
        resolved = self._check_read_path(path)
        with open(resolved, "r", encoding="utf-8") as f:
            return json.load(f)

    def write_text(self, path: str, text: str) -> None:
        resolved = self._check_write_path(path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(text)

    def append_text(self, path: str, text: str) -> None:
        resolved = self._check_write_path(path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open(resolved, "a", encoding="utf-8") as f:
            f.write(text + "\n")

    def read_text(self, path: str) -> str:
        resolved = self._check_read_path(path)
        with open(resolved, "r", encoding="utf-8") as f:
            return f.read()
