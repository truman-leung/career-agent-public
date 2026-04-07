# ==============================================================================
# Copyright (c) 2026 Truman Chi Yau Leung. All rights reserved.
# PROPRIETARY COMPILATION & ARCHITECTURE NOTICE
#
# This file is part of a system governed by the PolyForm Noncommercial 1.0.0
# License and the project Terms of Service.
#
# While the raw syntax may be AI-generated, the architectural compilation,
# API integrations, and systems design are proprietary.
#
# Execution requires an active, authenticated API connection to the backend
# service. Commercial use (including enterprise integration, revenue
# generation, or SaaS deployment) is strictly prohibited without a paid
# commercial agreement.
#
# See TERMS_OF_SERVICE.md and LICENSE.md for details.
# ==============================================================================
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Iterable, Sequence


BLOCKED_PATH_PARTS = {"venv", ".venv", ".venv-curator", "__pycache__", ".pytest_cache"}
BLOCKED_PREFIXES = ("data/", "logs/")
BLOCKED_FILENAMES = {".DS_Store"}
BLOCKED_SUFFIXES = (".pyc", ".pyo", ".pyd")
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


def _path_has_blocked_name(path: str, blocked_filenames: Sequence[str], blocked_suffixes: Sequence[str]) -> bool:
    """Catch tracked local machine clutter even when it lives outside the larger blocked directories."""
    name = Path(path).name
    return name in blocked_filenames or any(name.endswith(suffix) for suffix in blocked_suffixes)


def tracked_path_violations(
    repo_root: Path,
    *,
    blocked_parts: Iterable[str] = BLOCKED_PATH_PARTS,
    blocked_prefixes: Iterable[str] = BLOCKED_PREFIXES,
    blocked_filenames: Iterable[str] = BLOCKED_FILENAMES,
    blocked_suffixes: Iterable[str] = BLOCKED_SUFFIXES,
    allowed_paths: Iterable[str] = ALLOWED_TRACKED_PATHS,
) -> list[str]:
    blocked = tuple(blocked_parts)
    prefixes = tuple(blocked_prefixes)
    filenames = tuple(blocked_filenames)
    suffixes = tuple(blocked_suffixes)
    allowed = set(allowed_paths)
    tracked_paths = _git_ls_files(repo_root)
    violations = []
    for path in tracked_paths:
        if path in allowed:
            continue
        if (
            _path_contains_blocked_segment(path, blocked)
            or _path_has_blocked_prefix(path, prefixes)
            or _path_has_blocked_name(path, filenames, suffixes)
        ):
            violations.append(path)
    return sorted(violations)
