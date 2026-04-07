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

"""Share CLI helper behavior so command modules can stay focused by domain."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .browser_auth import is_linkedin_url
from .config import resolve_path
from .contracts import load_json
from .curator_persistence import acquire_curator_run_lock
from .profiles import resolve_profile_output_dir
from .runtime_preflight import check_curator_runtime


def repo_root() -> Path:
    """Resolve the repo root once for commands that need on-disk project context."""
    return Path(__file__).resolve().parent.parent


def canonical_paths(config: dict[str, Any], run_date: str) -> dict[str, Path]:
    """Centralize canonical batch locations so commands do not hand-roll them."""
    contracts_dir = resolve_profile_output_dir(config, "contracts_dir")
    return {
        "raw": resolve_path(config, "contracts_dir") / f"{run_date}_raw_batch_v2.json",
        "filtered": contracts_dir / f"{run_date}_filtered_batch_v2.json",
        "evaluated": contracts_dir / f"{run_date}_evaluated_batch_v2.json",
    }


def profile_aware_command(command: str) -> bool:
    """Declare which commands should activate a profile before dispatch."""
    return command in {
        "prepare-curator-run",
        "curate-local",
        "benchmark-curator-steps",
        "benchmark-curator-search-steps",
        "check-curator-runtime",
        "sync-career-logic",
        "curator-precheck",
        "persist-curated-job",
        "finalize-curator-run",
        "filter",
        "strategize",
        "strategize-next",
        "submit-strategist-job",
        "validate-strategist-output",
        "calibrate-evidence-budget",
        "render-report",
        "run",
        "recurate-quarantine",
    }


def print_json(payload: Any) -> None:
    """Render machine-readable CLI output consistently."""
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def load_json_payload(input_path: str | None = None, input_json: str | None = None) -> dict:
    """Support CLI JSON input from stdin, a file, or an inline argument."""
    if input_json is not None:
        return json.loads(input_json)
    if input_path == "-":
        return json.loads(sys.stdin.read())
    if input_path:
        return load_json(Path(input_path).resolve())
    raise ValueError("Expected either --input, --input -, or --input-json")


def needs_linkedin_session_check(args: argparse.Namespace) -> bool:
    """Only pay the LinkedIn session-check cost when a command truly needs it."""
    command = str(getattr(args, "command", "") or "")
    if command == "check-curator-runtime":
        return bool(getattr(args, "check_linkedin_session", False))
    if command == "curate-local":
        if is_linkedin_url(getattr(args, "url", None)):
            return True
        return str(getattr(args, "sources", "") or "") in {"all", "linkedin"}
    if command == "benchmark-curator-steps":
        return any(str(item).strip().casefold().startswith("linkedin=") for item in (getattr(args, "target", None) or []))
    if command == "benchmark-curator-search-steps":
        return any(
            str(item).strip().casefold().startswith("linkedin_search=")
            for item in (getattr(args, "target", None) or [])
        )
    return False


def maybe_fail_curator_preflight(args: argparse.Namespace, config: dict[str, Any]) -> int | None:
    """Block browser-backed commands early when runtime preflight is already fatal."""
    if bool(getattr(args, "skip_preflight", False)):
        return None
    payload = check_curator_runtime(
        config,
        check_linkedin_session=needs_linkedin_session_check(args),
        ignore_active_run_lock=bool(getattr(args, "force_run_lock_bypass", False)),
    )
    if payload["fatal_errors"]:
        print_json({"error": "curator_runtime_preflight_failed", "preflight": payload})
        return 1
    return None


def curator_command_summary(args: argparse.Namespace) -> str:
    """Summarize a curator command for lock metadata and operator debugging."""
    command = str(getattr(args, "command", "") or "")
    parts = [command] if command else ["curator"]
    for key in ("date", "mode", "profile", "sources", "timeframe", "url"):
        value = getattr(args, key, None)
        if value:
            parts.append(f"--{key.replace('_', '-')}")
            parts.append(str(value))
    return " ".join(parts)


def acquire_cli_curator_lock(args: argparse.Namespace, config: dict[str, Any]) -> dict | None:
    """Acquire the active curator lock unless the operator explicitly bypassed it."""
    if bool(getattr(args, "force_run_lock_bypass", False)):
        return None
    browser_cfg = dict(config.get("browser", {}))
    return acquire_curator_run_lock(
        config,
        run_date=str(getattr(args, "date", "") or ""),
        mode=str(getattr(args, "mode", "") or "scheduled"),
        command=curator_command_summary(args),
        target_url=str(getattr(args, "url", "") or ""),
        browser_backend=str(browser_cfg.get("backend") or ""),
        navigation_backend=str(browser_cfg.get("navigation_backend") or ""),
        shared_browser_context=bool(browser_cfg.get("shared_browser_context", False)),
    )
