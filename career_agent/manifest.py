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

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable

from .contracts import utc_now_iso


def file_hash(path: Path) -> str | None:
    """Hash a tracked file [file fingerprint] so stage outputs can be compared across reruns."""

    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _default_manifest(run_date: str) -> Dict[str, Any]:
    """Create the starting manifest payload [default manifest] before any pipeline stages run."""

    return {
        "schema_version": "2.0",
        "run_date": run_date,
        "profile_slug": None,
        "profile_display_name": None,
        "updated_at": utc_now_iso(),
        "overall_status": "prepared",
        "stages": {},
        "files": {},
    }


def manifest_path(manifests_dir: Path, run_date: str) -> Path:
    """Return the standard manifest file path [manifest path] for one pipeline date."""

    return manifests_dir / f"{run_date}_pipeline_manifest.json"


def load_manifest(manifests_dir: Path, run_date: str) -> Dict[str, Any]:
    """Load the current manifest [manifest] or create a fresh one if none exists yet."""

    path = manifest_path(manifests_dir, run_date)
    if not path.exists():
        return _default_manifest(run_date)
    return json.loads(path.read_text(encoding="utf-8"))


def update_manifest(
    manifests_dir: Path,
    run_date: str,
    stage: str,
    status: str,
    inputs: Iterable[Path] | None = None,
    outputs: Iterable[Path] | None = None,
    metadata: Dict[str, Any] | None = None,
) -> Path:
    """Record one pipeline step [stage transition] and the files it used or produced."""

    manifests_dir.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(manifests_dir, run_date)
    manifest["updated_at"] = utc_now_iso()
    if metadata:
        if metadata.get("profile_slug") is not None:
            manifest["profile_slug"] = metadata.get("profile_slug")
        if metadata.get("profile_display_name") is not None:
            manifest["profile_display_name"] = metadata.get("profile_display_name")
    manifest["stages"][stage] = {
        "status": status,
        "updated_at": manifest["updated_at"],
        "metadata": metadata or {},
    }

    for kind, paths in [("inputs", inputs or []), ("outputs", outputs or [])]:
        for path in paths:
            manifest["files"][str(path)] = {
                "kind": kind,
                "hash": file_hash(path),
            }

    stage_statuses = [stage_info["status"] for stage_info in manifest["stages"].values()]
    if any(value == "failed" for value in stage_statuses):
        manifest["overall_status"] = "failed"
    elif stage == "render" and status == "rendered":
        manifest["overall_status"] = "rendered"
    elif stage == "strategist" and status == "awaiting_strategist":
        manifest["overall_status"] = "awaiting_strategist"
    elif stage == "strategist" and status == "validated":
        manifest["overall_status"] = "validated"
    else:
        manifest["overall_status"] = "prepared"

    path = manifest_path(manifests_dir, run_date)
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
