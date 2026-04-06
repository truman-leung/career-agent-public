from __future__ import annotations

import ast
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCSTRING_GUARD_FILES = [
    "career_agent/__init__.py",
    "career_agent/ats_cache.py",
    "career_agent/local_curator.py",
    "career_agent/local_curator_models.py",
    "career_agent/ats_router.py",
    "career_agent/browser_auth.py",
    "career_agent/career_logic.py",
    "career_agent/config.py",
    "career_agent/contracts.py",
    "career_agent/site_detection.py",
    "career_agent/runtime_preflight.py",
    "career_agent/curator_identity.py",
    "career_agent/diversity_loop_versions.py",
    "career_agent/curator_registry.py",
    "career_agent/curator_context.py",
    "career_agent/curator_benchmark.py",
    "career_agent/manifest.py",
    "career_agent/profiles.py",
    "career_agent/recuration.py",
    "career_agent/reporting.py",
    "career_agent/validation.py",
]


def _top_level_missing_docstrings(path: Path) -> list[str]:
    """Report top-level functions and classes that still need intent docstrings."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    missing: list[str] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if ast.get_docstring(node) is not None:
            continue
        missing.append(f"{node.__class__.__name__}:{node.name}@{node.lineno}")
    return missing


class IntentDocstringAuditTest(unittest.TestCase):
    def test_guarded_modules_have_top_level_intent_docstrings(self) -> None:
        failures: dict[str, list[str]] = {}
        for relative_path in DOCSTRING_GUARD_FILES:
            path = REPO_ROOT / relative_path
            missing = _top_level_missing_docstrings(path)
            if missing:
                failures[relative_path] = missing
        self.assertEqual(failures, {})


if __name__ == "__main__":
    unittest.main()
