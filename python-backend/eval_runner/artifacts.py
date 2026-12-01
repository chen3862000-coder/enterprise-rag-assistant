"""Write local evaluation artifacts with restrictive permissions and no overwrite."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def write_jsonl_private(path: Path, rows: list[dict[str, Any]]) -> None:
    """Create a new mode-0600 JSONL artifact beneath a mode-0700 directory."""

    _require_outside_repository(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def write_json_private(path: Path, report: dict[str, Any]) -> None:
    """Create a new mode-0600 JSON report without replacing an earlier run."""

    _require_outside_repository(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def _require_outside_repository(path: Path) -> None:
    """Prevent raw source captures and judge reports from entering the repository."""

    repository_root = Path(__file__).resolve().parents[2]
    resolved = path.resolve()
    if resolved == repository_root or resolved.is_relative_to(repository_root):
        raise ValueError("Evaluation artifacts must be written outside the repository")
