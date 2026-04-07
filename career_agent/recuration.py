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

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence

from .raw_ingestion import build_recuration_queue_payload


RETRY_WORKFLOW = "docs/public_placeholders/recuration_workflow.md"


def load_json_if_exists(path: Path) -> Dict[str, Any] | None:
    """Load retry-state JSON [queue state] only if it exists so recuration can resume cleanly."""

    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    """Save recuration state [queue state] in readable JSON."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def recuration_queue_path(quarantine_dir: Path, run_date: str) -> Path:
    """Return the standard file path [queue path] for one day's retry queue."""

    return quarantine_dir / f"{run_date}_recuration_queue.json"


def retry_bundle_path(staging_dir: Path, run_date: str) -> Path:
    """Return the staging file path [retry bundle path] used to hand retry work to Antigravity."""

    return staging_dir / f"{run_date}_recuration_targets.json"


def update_queue_attempts(
    queue_payload: Dict[str, Any],
    selected_keys: Sequence[str],
    result_label: str,
    force_manual: bool = False,
) -> Dict[str, Any]:
    """Advance retry bookkeeping [attempt tracking] after one recuration attempt finishes."""

    selected = set(selected_keys)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    updated = json.loads(json.dumps(queue_payload))
    for entry in updated.get("records", []):
        if entry.get("queue_key") not in selected:
            continue
        entry["retry_attempt_count"] = int(entry.get("retry_attempt_count", 0) or 0) + 1
        entry["last_retry_at"] = now
        entry["last_retry_result"] = result_label
        if force_manual:
            entry["retry_status"] = "manual_review"
        else:
            entry["retry_status"] = "pending"
    return updated


def merge_retry_results(
    current_queue: Dict[str, Any],
    selected_keys: Sequence[str],
    prior_queue: Dict[str, Any],
) -> Dict[str, Any]:
    """Merge fresh retry outcomes [retry merge] back into the durable queue state."""

    selected = set(selected_keys)
    current_index = {
        entry.get("queue_key"): entry
        for entry in current_queue.get("records", [])
        if entry.get("queue_key")
    }
    prior_index = {
        entry.get("queue_key"): entry
        for entry in prior_queue.get("records", [])
        if entry.get("queue_key")
    }

    for key in selected:
        prior = prior_index.get(key)
        if not prior:
            continue
        current = current_index.get(key)
        if current is None:
            succeeded = json.loads(json.dumps(prior))
            succeeded["retry_status"] = "succeeded"
            succeeded["last_retry_result"] = "cleared_quarantine_after_retry"
            current_index[key] = succeeded
        else:
            attempts = int(prior.get("retry_attempt_count", 0) or 0)
            max_attempts = int(prior.get("retry_max_attempts", 1) or 1)
            current["retry_attempt_count"] = max(attempts, int(current.get("retry_attempt_count", 0) or 0))
            current["retry_max_attempts"] = max_attempts
            current["last_retry_at"] = prior.get("last_retry_at")
            current["last_retry_result"] = prior.get("last_retry_result")
            if current["retry_attempt_count"] >= max_attempts:
                current["retry_status"] = "exhausted_auto_retry"
            else:
                current["retry_status"] = "pending"

    for key, entry in prior_index.items():
        if key not in current_index:
            current_index[key] = entry

    merged = json.loads(json.dumps(current_queue))
    merged["records"] = list(current_index.values())
    merged["run"]["generated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return merged


def select_queue_entries(
    queue_payload: Dict[str, Any],
    include_exhausted: bool = False,
    explicit_targets: Iterable[str] | None = None,
) -> List[Dict[str, Any]]:
    """Choose which quarantined records [queue entries] should enter the next retry bundle."""

    explicit = {target for target in (explicit_targets or []) if target}
    selected: List[Dict[str, Any]] = []
    for entry in queue_payload.get("records", []):
        queue_key = entry.get("queue_key")
        dedup_key = entry.get("dedup_key")
        identity_key = entry.get("identity_key")
        source_path = entry.get("source_path")
        if explicit:
            retry_target = entry.get("retry_target", {})
            if (
                queue_key in explicit
                or dedup_key in explicit
                or identity_key in explicit
                or source_path in explicit
                or retry_target.get("external_id_canonical") in explicit
            ):
                selected.append(entry)
            continue
        if entry.get("retry_status") == "pending":
            selected.append(entry)
        elif include_exhausted and entry.get("retry_status") == "exhausted_auto_retry":
            selected.append(entry)
    return selected


def export_retry_bundle(staging_dir: Path, run_date: str, records: Sequence[Dict[str, Any]]) -> Path:
    """Write the retry handoff file [retry bundle] consumed by the external recuration workflow."""

    payload = {
        "schema_version": "2.0",
        "batch_type": "recuration_targets_v1",
        "run": {
            "date": run_date,
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        },
        "records": records,
    }
    path = retry_bundle_path(staging_dir, run_date)
    write_json(path, payload)
    return path


def invoke_antigravity_retry(repo_root: Path, bundle_path: Path, run_date: str) -> None:
    """Start the external recuration workflow [Antigravity retry] with the prepared retry bundle."""

    antigravity_bin = shutil.which("antigravity")
    if not antigravity_bin:
        raise RuntimeError("antigravity binary not found on PATH")
    workflow_path = repo_root / RETRY_WORKFLOW
    if not workflow_path.exists():
        raise RuntimeError(f"retry workflow not found: {workflow_path}")
    cmd = [
        antigravity_bin,
        "run",
        "--skill",
        str(workflow_path),
        "--arg",
        f"retry_bundle={bundle_path}",
        "--arg",
        f"run_date={run_date}",
    ]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=str(repo_root),
        timeout=1200,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "antigravity retry failed")
