#!/usr/bin/env python3
"""
run_curator.py — Environment Validation for the Curator (Ingestion Agent)

Validates that all required directories, configuration files, and data files
are present and correctly structured before the Curator agent begins a run.

Does NOT perform any scraping. Read-only validation only.

Usage:
    python3 run_curator.py

Exit Codes:
    0 — All checks passed. Environment is ready.
    1 — One or more critical checks failed. See output for details.
"""

import json
import os
import re
import sys
from pathlib import Path

from career_agent.config import load_config, resolve_path

# ---------------------------------------------------------------------------
# Configuration — paths relative to project root
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent

REQUIRED_DIRS = [
    "Profiles",
    "data/raw",
    "data/raw/jds",
    "data/filtered",
    "data/staging",
    "data/contracts",
    "data/manifests",
    "data/reports",
    "logs",
]

REQUIRED_FILES = {
    "career-agent.yaml": {
        "label": "Career Agent Config",
        "critical": True,
    },
    "Curator Agent/curator_instructions.md": {
        "label": "Curator Instructions",
        "critical": True,
    },
    ".agent/workflows/run-curator.md": {
        "label": "Curator Workflow",
        "critical": True,
    },
    ".agent/workflows/recurate-quarantine.md": {
        "label": "Curator Retry Workflow",
        "critical": True,
    },
}

HELPER_COMMANDS = [
    "prepare-curator-run",
    "curator-precheck",
    "persist-curated-job",
    "finalize-curator-run",
]

LEGACY_INSTRUCTION_MARKERS = [
    "write_to_file",
    "<execution_ledger>",
    "IMMEDIATELY update `data/processed_ids.json`",
]

LEGACY_WORKFLOW_MARKERS = [
    "Persist each JD immediately to `data/raw/jds/`",
    "IMMEDIATELY update `data/processed_ids.json`",
    "write each record as an individual JSON file to `data/raw/jds/`",
]

# ---------------------------------------------------------------------------
# Check functions
# ---------------------------------------------------------------------------

def check_directories() -> list[dict]:
    """Verify all required directories exist."""
    results = []
    for dir_rel in REQUIRED_DIRS:
        dir_path = PROJECT_ROOT / dir_rel
        exists = dir_path.is_dir()
        results.append({
            "name": f"Directory: {dir_rel}/",
            "passed": exists,
            "detail": "exists" if exists else f"MISSING — run: mkdir -p '{dir_rel}'",
        })
    return results


def check_file_exists(rel_path: str, label: str) -> dict:
    """Check that a file exists and is non-empty."""
    file_path = PROJECT_ROOT / rel_path
    if not file_path.exists():
        return {
            "name": f"{label} ({rel_path})",
            "passed": False,
            "detail": f"MISSING — expected at: {rel_path}",
        }
    if file_path.stat().st_size == 0:
        return {
            "name": f"{label} ({rel_path})",
            "passed": False,
            "detail": "File exists but is EMPTY",
        }
    return {
        "name": f"{label} ({rel_path})",
        "passed": True,
        "detail": f"{file_path.stat().st_size:,} bytes",
    }


def load_runtime_config() -> dict:
    return load_config(PROJECT_ROOT)


def _profile_registry_path(config: dict, slug: str) -> Path:
    base = resolve_path(config, "processed_ids_path")
    return base.parent / slug / base.name


def _profile_fresh_keys_path(config: dict, slug: str) -> Path:
    base = resolve_path(config, "fresh_keys_path")
    return base.parent / slug / base.name


def _default_profile_slug(config: dict) -> str:
    return str(config.get("profiles", {}).get("default_profile") or "default")


def _default_profile_dir(config: dict) -> Path:
    return resolve_path(config, "profiles_dir") / _default_profile_slug(config)


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        return str(path)


def check_default_profile_bundle(config: dict) -> list[dict]:
    slug = _default_profile_slug(config)
    profile_dir = _default_profile_dir(config)
    results: list[dict] = [
        {
            "name": f"Default Profile Directory ({_display_path(profile_dir)})",
            "passed": profile_dir.is_dir(),
            "detail": "exists" if profile_dir.is_dir() else f"MISSING — expected configured default profile '{slug}' under Profiles/",
            "critical": True,
        }
    ]
    for filename, label in [
        ("profile.json", "Default Profile Metadata"),
        ("career_logic.md", "Default Profile Career Logic"),
        ("master_career_database.md", "Default Profile Master Career Database"),
        ("strategist_config.json", "Default Profile Strategist Config"),
    ]:
        path = profile_dir / filename
        results.append(
            {
                "name": f"{label} ({_display_path(path)})",
                "passed": path.exists() and path.stat().st_size > 0,
                "detail": f"{path.stat().st_size:,} bytes" if path.exists() and path.stat().st_size > 0 else f"MISSING — expected at: {_display_path(path)}",
                "critical": True,
            }
        )
    return results


def check_career_logic(config: dict) -> dict:
    """Parse the configured default profile's career_logic.md and extract summary stats."""
    file_path = _default_profile_dir(config) / "career_logic.md"
    if not file_path.exists():
        return {
            "name": "Career Logic — Content Validation",
            "passed": False,
            "detail": "Default profile career_logic.md not found — cannot validate content",
            "critical": True,
        }

    content = file_path.read_text(encoding="utf-8")

    # Count tier sections (## headers or table rows with tier indicators)
    tier_matches = re.findall(r"Tier\s+\d[A-D]?", content, re.IGNORECASE)
    tier_set = set(t.strip() for t in tier_matches)

    # Count company entries (rows in the company tables)
    company_rows = re.findall(r"^\|\s*[A-Z][\w\s\-&/()]+\s*\|", content, re.MULTILINE)
    # Filter out header rows
    company_count = sum(
        1 for row in company_rows
        if not re.match(r"^\|\s*(Company|Factor|Rule|Condition|Contact|Attribute|Clearance|Parameter|Search|Location|Signal|Setting)", row)
    )

    return {
        "name": "Career Logic — Content Validation",
        "passed": True,
        "detail": f"default profile '{_default_profile_slug(config)}': {len(tier_set)} tiers detected, ~{company_count} company entries",
    }


def check_curator_instructions() -> dict:
    """Parse curator_instructions.md and extract summary stats."""
    rel_path = "Curator Agent/curator_instructions.md"
    file_path = PROJECT_ROOT / rel_path
    if not file_path.exists():
        return {
            "name": "Curator Instructions — Content Validation",
            "passed": False,
            "detail": "File not found — cannot validate content",
        }

    content = file_path.read_text(encoding="utf-8")

    # Count hard rules (numbered items under "Hard Rules" section)
    hard_rules_section = re.search(
        r"Hard Rules.*?(?=^## |\Z)", content, re.DOTALL | re.MULTILINE
    )
    hard_rules_count = 0
    if hard_rules_section:
        hard_rules_count = len(re.findall(r"^\d+\.", hard_rules_section.group(), re.MULTILINE))

    # Detect curator version from output format example
    version_match = re.search(r'curator_version["`\s]*:\s*"([^"]+)"', content)
    version = version_match.group(1) if version_match else "unknown"
    helper_hits = sum(1 for command in HELPER_COMMANDS if command in content)
    legacy_hits = [marker for marker in LEGACY_INSTRUCTION_MARKERS if marker in content]
    version_ok = False
    if version != "unknown":
        try:
            version_ok = tuple(int(part) for part in version.split(".")) >= (1, 4)
        except ValueError:
            version_ok = False
    passed = helper_hits == len(HELPER_COMMANDS) and not legacy_hits and version_ok

    return {
        "name": "Curator Instructions — Content Validation",
        "passed": passed,
        "detail": (
            f"Version: {version}, {hard_rules_count} hard rules, "
            f"helper commands: {helper_hits}/{len(HELPER_COMMANDS)}, "
            f"legacy markers: {len(legacy_hits)}"
        ),
    }


def check_curator_workflow() -> dict:
    """Validate the workflow doc points at the helper-driven path."""
    rel_path = ".agent/workflows/run-curator.md"
    file_path = PROJECT_ROOT / rel_path
    if not file_path.exists():
        return {
            "name": "Curator Workflow — Content Validation",
            "passed": False,
            "detail": "File not found — cannot validate content",
        }

    content = file_path.read_text(encoding="utf-8")
    helper_hits = sum(1 for command in HELPER_COMMANDS if command in content)
    legacy_hits = [marker for marker in LEGACY_WORKFLOW_MARKERS if marker in content]
    passed = helper_hits == len(HELPER_COMMANDS) and not legacy_hits
    return {
        "name": "Curator Workflow — Content Validation",
        "passed": passed,
        "detail": (
            f"helper commands: {helper_hits}/{len(HELPER_COMMANDS)}, "
            f"legacy markers: {len(legacy_hits)}"
        ),
    }


def _validate_json_object(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {
                "passed": False,
                "detail": f"Expected JSON object, got {type(data).__name__}",
            }
        return {
            "passed": True,
            "detail": f"{len(data)} tracked record(s)",
        }
    except json.JSONDecodeError as e:
        return {
            "passed": False,
            "detail": f"CORRUPT JSON — {e}",
        }


def _validate_json_list(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return {
                "passed": False,
                "detail": f"Expected JSON array, got {type(data).__name__}",
            }
        return {
            "passed": True,
            "detail": f"{len(data)} key(s)",
        }
    except json.JSONDecodeError as e:
        return {
            "passed": False,
            "detail": f"CORRUPT JSON — {e}",
        }


def check_processed_ids(config: dict) -> dict:
    """Validate processed-ids registry, preferring the configured default profile path."""
    slug = _default_profile_slug(config)
    profile_path = _profile_registry_path(config, slug)
    legacy_path = resolve_path(config, "processed_ids_path")
    target = profile_path if profile_path.exists() else legacy_path
    if not target.exists():
        return {
            "name": "Dedup Registry — JSON Validation",
            "passed": False,
            "detail": (
                f"Missing both profile-scoped registry ({_display_path(profile_path)}) "
                f"and legacy fallback ({_display_path(legacy_path)})"
            ),
            "critical": True,
        }
    validated = _validate_json_object(target)
    detail = validated["detail"]
    if target == profile_path:
        detail = f"profile-scoped: {detail}"
    else:
        detail = f"legacy fallback {_display_path(legacy_path)}: {detail}"
    return {
        "name": "Dedup Registry — JSON Validation",
        "passed": validated["passed"],
        "detail": detail,
        "critical": True,
    }


def check_fresh_keys(config: dict) -> dict:
    """Validate fresh-keys state, preferring the configured default profile path."""
    slug = _default_profile_slug(config)
    profile_path = _profile_fresh_keys_path(config, slug)
    legacy_path = resolve_path(config, "fresh_keys_path")
    target = profile_path if profile_path.exists() else legacy_path
    if not target.exists():
        return {
            "name": "Fresh Keys — JSON Validation",
            "passed": True,
            "detail": (
                f"No fresh-keys file present at {_display_path(profile_path)} "
                f"or legacy fallback {_display_path(legacy_path)}; continuing without freshness state."
            ),
            "critical": False,
        }
    validated = _validate_json_list(target)
    detail = validated["detail"]
    if target == profile_path:
        detail = f"profile-scoped: {detail}"
    else:
        detail = f"legacy fallback {_display_path(legacy_path)}: {detail}"
    return {
        "name": "Fresh Keys — JSON Validation",
        "passed": validated["passed"],
        "detail": detail,
        "critical": False,
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    config = load_runtime_config()
    print()
    print("=" * 64)
    print("  CURATOR ENVIRONMENT VALIDATION")
    print("  Career Agent v2 — Curator Environment Validation")
    print("=" * 64)
    print(f"\n  Project Root: {PROJECT_ROOT}\n")

    all_results: list[dict] = []

    # 1. Directory checks
    all_results.extend(check_directories())

    # 2. File existence checks
    for rel_path, meta in REQUIRED_FILES.items():
        all_results.append(check_file_exists(rel_path, meta["label"]))
    all_results.extend(check_default_profile_bundle(config))

    # 3. Content validation checks
    all_results.append(check_career_logic(config))
    all_results.append(check_curator_instructions())
    all_results.append(check_curator_workflow())
    all_results.append(check_processed_ids(config))
    all_results.append(check_fresh_keys(config))

    # Render results
    print("-" * 64)
    critical_failures = 0
    warnings = 0

    for r in all_results:
        icon = "✅" if r["passed"] else "❌"
        print(f"  {icon}  {r['name']}")
        print(f"      {r['detail']}")

        if not r["passed"]:
            if r.get("critical") is True:
                critical_failures += 1
                continue
            if r.get("critical") is False:
                warnings += 1
                continue
            # Check if this is a critical file
            is_critical = any(
                rel_path in r["name"] and meta.get("critical", True)
                for rel_path, meta in REQUIRED_FILES.items()
            )
            # Directories are always critical
            if "Directory:" in r["name"] or is_critical:
                critical_failures += 1
            else:
                warnings += 1

    print("-" * 64)

    total = len(all_results)
    passed = sum(1 for r in all_results if r["passed"])
    failed = total - passed

    if critical_failures == 0:
        print(f"\n  ✅ ENVIRONMENT READY — {passed}/{total} checks passed.")
        if warnings > 0:
            print(f"     ⚠️  {warnings} non-critical warning(s). Review above.")
        print("     The Curator agent can proceed.\n")
        return 0
    else:
        print(f"\n  ❌ ENVIRONMENT NOT READY — {critical_failures} critical failure(s).")
        print(f"     {passed}/{total} checks passed, {failed} failed.")
        print("     Fix the issues above before running the Curator.\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
