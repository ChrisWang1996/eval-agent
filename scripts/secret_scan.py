"""Redacted secret scanner for release checks.

The scanner reports only file paths, line numbers, and rule names. It never
prints matched values.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent

STRICT_PATTERNS = {
    "openai-style-key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "github-token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z_]{36,}\b"),
    "github-pat": re.compile(r"\bgithub_pat_[0-9A-Za-z_]{20,}\b"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}

ASSIGNMENT_PATTERN = re.compile(
    r"(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password)\b"
    r"\s*[:=]\s*[\"']?([^\"'\s#]+)"
)

PLACEHOLDER_VALUES = {
    "",
    "changeme",
    "example",
    "example-key",
    "placeholder",
    "todo",
    "your-key",
    "your-key-here",
    "your_api_key",
    "your-api-key",
}

SKIP_PARTS = {".git", "__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pyc", ".DS_Store"}


def is_binary(data: bytes) -> bool:
    return b"\0" in data[:4096]


def assignment_is_secret(value: str) -> bool:
    normalized = value.strip().strip('"\'').lower()
    if normalized in PLACEHOLDER_VALUES:
        return False
    if normalized.startswith(("your-", "your_", "<")):
        return False
    if any(token in normalized for token in ("(", ")", "[", "]", "{", "}", "os.environ", "getenv")):
        return False
    return len(normalized) >= 16


def scan_text(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for name, pattern in STRICT_PATTERNS.items():
            if pattern.search(line):
                hits.append((line_no, name))

        assignment = ASSIGNMENT_PATTERN.search(line)
        if assignment and assignment_is_secret(assignment.group(2)):
            hits.append((line_no, "secret-assignment"))
    return hits


def should_scan(path: Path) -> bool:
    rel = path.relative_to(PROJECT_ROOT)
    if any(part in SKIP_PARTS for part in rel.parts):
        return False
    return path.suffix not in SKIP_SUFFIXES and path.name not in SKIP_SUFFIXES


def git_candidate_files() -> list[Path]:
    tracked = subprocess.check_output(["git", "ls-files"], cwd=PROJECT_ROOT, text=True)
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=PROJECT_ROOT,
        text=True,
    )
    files = sorted({line for line in (tracked + untracked).splitlines() if line})
    return [PROJECT_ROOT / file for file in files]


def all_working_tree_files() -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(PROJECT_ROOT):
        current = Path(dirpath)
        rel_parts = set(current.relative_to(PROJECT_ROOT).parts)
        if rel_parts & SKIP_PARTS:
            dirnames[:] = []
            continue
        dirnames[:] = [name for name in dirnames if name not in SKIP_PARTS]
        files.extend(current / name for name in filenames)
    return files


def scan_files(files: list[Path]) -> list[str]:
    findings: list[str] = []
    for path in files:
        if not path.exists() or not path.is_file() or not should_scan(path):
            continue
        data = path.read_bytes()
        if is_binary(data):
            continue
        rel = path.relative_to(PROJECT_ROOT)
        for line_no, rule in scan_text(data.decode("utf-8", "replace")):
            findings.append(f"{rel}:{line_no}: {rule}")
    return findings


def scan_history() -> list[str]:
    findings: list[str] = []
    commits = subprocess.check_output(["git", "rev-list", "--all"], cwd=PROJECT_ROOT, text=True)
    for commit in commits.splitlines():
        files = subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", commit],
            cwd=PROJECT_ROOT,
            text=True,
        )
        for rel in files.splitlines():
            path = PROJECT_ROOT / rel
            if not should_scan(path):
                continue
            try:
                data = subprocess.check_output(
                    ["git", "show", f"{commit}:{rel}"],
                    cwd=PROJECT_ROOT,
                    stderr=subprocess.DEVNULL,
                )
            except subprocess.CalledProcessError:
                continue
            if is_binary(data):
                continue
            for line_no, rule in scan_text(data.decode("utf-8", "replace")):
                findings.append(f"{commit[:12]}:{rel}:{line_no}: {rule}")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan publishable files for secrets.")
    parser.add_argument("--all-working-tree", action="store_true", help="include ignored local files")
    parser.add_argument("--history", action="store_true", help="scan git history as well")
    args = parser.parse_args()

    files = all_working_tree_files() if args.all_working_tree else git_candidate_files()
    findings = scan_files(files)
    if args.history:
        findings.extend(scan_history())

    if findings:
        print("Potential secrets found. Matched values are redacted:")
        for finding in findings:
            print(f"  {finding}")
        return 1

    print("No secrets found in scanned files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
