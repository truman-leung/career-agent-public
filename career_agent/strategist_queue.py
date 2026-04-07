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

"""Own the public manual strategist queue lifecycle while lower-level queue state lives in a sibling store module."""

from pathlib import Path
from typing import Any, Callable, Dict

from .contracts import load_json, utc_now_iso, write_json
from .ranker import queue_counts
from .strategist_queue_store import (
    archive_strategist_run_dir,
    default_force_rerun_backup_stamp,
    find_queue_entry,
    load_record_payload,
    queue_entry_payload_errors,
    queue_path,
    shared_paths,
    strategist_run_dir,
    update_queue_manifest,
    write_prepared_run,
)


def export_manual_bundle(
    config: Dict[str, Any],
    run_date: str,
    *,
    prepare_fn: Callable[..., Dict[str, Any]],
    backend: str | None = None,
    model_name: str | None = None,
    force_rerun: bool = False,
    stamp_fn: Callable[[], str] = default_force_rerun_backup_stamp,
) -> Dict[str, Path]:
    """Prepare a fresh manual strategist bundle while preserving any archived rerun history."""
    run_dir = strategist_run_dir(config, run_date)
    archived_run_dir = archive_strategist_run_dir(run_dir, force_rerun, stamp_fn=stamp_fn)
    prepared = prepare_fn(config, run_date, backend=backend, model_name=model_name)
    payload = write_prepared_run(prepared)
    update_queue_manifest(
        config,
        run_date,
        payload,
        "manual_export",
        force_rerun=force_rerun,
        archived_run_dir=archived_run_dir,
    )
    results = {
        "run_dir": prepared["run_dir"],
        "queue": queue_path(prepared["run_dir"]),
        "system_prompt": shared_paths(prepared["run_dir"])["system_prompt"],
        "evidence_pack": shared_paths(prepared["run_dir"])["evidence_pack"],
        "rules_pack": shared_paths(prepared["run_dir"])["rules_pack"],
    }
    if archived_run_dir is not None:
        results["archived_run"] = archived_run_dir
    return results


def strategize_next(
    config: Dict[str, Any],
    run_date: str,
    *,
    prepare_fn: Callable[..., Dict[str, Any]],
    backend: str | None = None,
    model_name: str | None = None,
) -> Dict[str, Any]:
    """Advance the manual strategist queue by selecting exactly one pending job for evaluation."""
    prepared = prepare_fn(config, run_date, backend=backend, model_name=model_name)
    payload = write_prepared_run(prepared)
    payload_path = queue_path(prepared["run_dir"])
    in_progress = find_queue_entry(payload, "in_progress")
    already_in_progress = in_progress is not None
    if in_progress is None:
        for entry in payload.get("records", []):
            if entry.get("status") == "pending":
                entry["status"] = "in_progress"
                in_progress = entry
                break
        write_json(payload_path, payload)
    update_queue_manifest(config, run_date, payload, "manual_queue")
    counts = queue_counts(payload)
    return {
        "queue_path": payload_path,
        "queue_counts": counts,
        "entry": in_progress,
        "already_in_progress": already_in_progress,
        "ready_to_materialize": bool(payload.get("records")) and counts["pending"] == 0 and counts["invalid"] == 0 and in_progress is None,
    }


def submit_strategist_job(config: Dict[str, Any], run_date: str, input_path: Path) -> Dict[str, Any]:
    """Validate and persist one manual evaluator response against the current in-progress queue entry."""
    payload_path = queue_path(strategist_run_dir(config, run_date))
    if not payload_path.exists():
        raise FileNotFoundError(f"Strategist queue not found for {run_date}: {payload_path}")
    payload = load_json(payload_path)
    entry = find_queue_entry(payload, "in_progress")
    if not entry:
        raise ValueError("No strategist job is currently in_progress. Run strategize-next first.")

    now = utc_now_iso()
    entry["attempt_count"] = int(entry.get("attempt_count", 0) or 0) + 1
    submission = load_record_payload(input_path)
    errors = queue_entry_payload_errors(entry, submission)
    entry["last_validated_at"] = now
    errors_path = Path(entry["validation_errors_path"])
    output_path = Path(entry["output_path"])

    if errors:
        entry["status"] = "invalid"
        write_json(errors_path, {"validated_at": now, "errors": errors})
        write_json(payload_path, payload)
        update_queue_manifest(config, run_date, payload, "manual_queue")
        return {
            "status": "invalid",
            "queue_path": payload_path,
            "queue_counts": queue_counts(payload),
            "entry": entry,
            "errors": errors,
            "validation_errors_path": errors_path,
        }

    entry["status"] = "completed"
    write_json(output_path, submission)
    if errors_path.exists():
        errors_path.unlink()
    write_json(payload_path, payload)
    update_queue_manifest(config, run_date, payload, "manual_queue")
    return {
        "status": "completed",
        "queue_path": payload_path,
        "queue_counts": queue_counts(payload),
        "entry": entry,
        "output_path": output_path,
    }
