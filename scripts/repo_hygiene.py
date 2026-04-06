from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Iterable, Sequence


BLOCKED_PATH_PARTS = {"venv", ".venv", ".venv-curator"}
BLOCKED_PREFIXES = ("data/", "logs/")
ALLOWED_TRACKED_PATHS = {"data/.gitkeep", "logs/.gitkeep"}


def _git_ls_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        capture_output=True,
        text=False,
        check=True,
    )
    if not result.stdout:
        return []
    return [item.decode("utf-8") for item in result.stdout.split(b"\x00") if item]


def _path_contains_blocked_segment(path: str, blocked_parts: Sequence[str]) -> bool:
    parts = Path(path).parts
    return any(part in blocked_parts for part in parts)


def _path_has_blocked_prefix(path: str, blocked_prefixes: Sequence[str]) -> bool:
    return any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in blocked_prefixes)


def tracked_path_violations(
    repo_root: Path,
    *,
    blocked_parts: Iterable[str] = BLOCKED_PATH_PARTS,
    blocked_prefixes: Iterable[str] = BLOCKED_PREFIXES,
    allowed_paths: Iterable[str] = ALLOWED_TRACKED_PATHS,
) -> list[str]:
    blocked = tuple(blocked_parts)
    prefixes = tuple(blocked_prefixes)
    allowed = set(allowed_paths)
    tracked_paths = _git_ls_files(repo_root)
    violations = []
    for path in tracked_paths:
        if path in allowed:
            continue
        if _path_contains_blocked_segment(path, blocked) or _path_has_blocked_prefix(path, prefixes):
            violations.append(path)
    return sorted(violations)
