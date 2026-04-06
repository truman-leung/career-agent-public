from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "docs" / "script_catalog.md"


def _expected_catalog_paths() -> set[str]:
    paths = {
        "career_agent/cli.py",
        "Orchestrator/orchestrator.py",
        "run_curator.py",
        "strategist.py",
        "strategist_ag.py",
    }
    paths.update(
        str(path.relative_to(REPO_ROOT))
        for path in (REPO_ROOT / "scripts").glob("*.py")
        if path.name != "__init__.py"
    )
    paths.update(str(path.relative_to(REPO_ROOT)) for path in (REPO_ROOT / "scripts").glob("*.sh"))
    return paths


def _catalog_paths() -> list[str]:
    rows: list[str] = []
    for line in CATALOG_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if stripped.startswith("| ---"):
            continue
        columns = [column.strip() for column in stripped.strip("|").split("|")]
        if not columns or columns[0] == "Path":
            continue
        rows.append(columns[0].strip("`"))
    return rows


def test_script_catalog_covers_current_entrypoints() -> None:
    documented_paths = _catalog_paths()
    expected_paths = _expected_catalog_paths()

    assert set(documented_paths) == expected_paths
    assert len(documented_paths) == len(expected_paths)


def test_script_catalog_paths_exist() -> None:
    for relative_path in _catalog_paths():
        assert (REPO_ROOT / relative_path).exists(), relative_path
