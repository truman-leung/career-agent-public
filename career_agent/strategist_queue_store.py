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

"""Own strategist queue state, artifact paths, and persistence helpers shared by multiple runtime modules."""

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List

from .contracts import load_json, utc_now_iso, write_json
from .manifest import update_manifest
from .profiles import resolve_profile_output_dir
from .prompting import strip_json_fences
from .ranker import queue_counts
from .validation import validate_strategist_record_payload


def strategist_run_dir(config: Dict[str, Any], run_date: str) -> Path:
    """Keep strategist staging rooted in one profile-scoped directory so manual and automated flows share the same state."""
    staging_dir = resolve_profile_output_dir(config, "staging_dir")
    return staging_dir / f"{run_date}_strategist"


def queue_path(run_dir: Path) -> Path:
    """Keep the canonical strategist queue filename stable across all callers."""
    return run_dir / "queue.json"


def shared_paths(run_dir: Path) -> Dict[str, Path]:
    """Name the shared strategist artifacts once so every flow writes the same files."""
    return {
        "system_prompt": run_dir / "system_prompt.md",
        "evidence_pack": run_dir / "evidence_pack.json",
        "rules_pack": run_dir / "rules_pack.json",
    }


def default_force_rerun_backup_stamp() -> str:
    """Generate deterministic UTC archive stamps for fresh strategist reruns."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def archive_strategist_run_dir(
    run_dir: Path,
    force_rerun: bool,
    *,
    stamp_fn: Callable[[], str] = default_force_rerun_backup_stamp,
) -> Path | None:
    """Archive an existing strategist run before a force-rerun rebuild so manual history is not lost."""
    if not force_rerun or not run_dir.exists():
        return None

    stamp = stamp_fn()
    candidate = run_dir.with_name(f"{run_dir.name}.bak.{stamp}")
    suffix = 2
    while candidate.exists():
        candidate = run_dir.with_name(f"{run_dir.name}.bak.{stamp}-{suffix}")
        suffix += 1
    run_dir.rename(candidate)
    return candidate


def load_json_if_exists(path: Path) -> Dict[str, Any] | None:
    """Avoid queue read errors when refreshing strategist runs that may not exist yet."""
    if not path.exists():
        return None
    return load_json(path)


def slugify(text: str, fallback: str) -> str:
    """Keep per-job staging directories readable while remaining filesystem-safe."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:80] or fallback


def job_paths(run_dir: Path, index: int, record: Dict[str, Any]) -> Dict[str, Path]:
    """Standardize per-job artifact paths so manual and automated strategist runs stay interchangeable."""
    company = slugify(str(record.get("job", {}).get("company") or ""), "company")
    title = slugify(str(record.get("job", {}).get("title") or ""), "role")
    job_dir = run_dir / "jobs" / f"{index:02d}_{company}_{title}_{record['record_id'][:8]}"
    return {
        "job_dir": job_dir,
        "input_record": job_dir / "input_record.json",
        "selected_evidence": job_dir / "selected_evidence.json",
        "prompt": job_dir / "prompt.md",
        "response_template": job_dir / "response_template.json",
        "evaluation": job_dir / "evaluation.json",
        "validation_errors": job_dir / "validation_errors.json",
    }


def queue_payload(run_date: str, filtered_batch: Dict[str, Any], records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Keep queue manifests canonical so downstream validation can treat manual and automated runs identically."""
    return {
        "schema_version": "2.0",
        "batch_type": "strategist_queue_v1",
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "source_files": list(filtered_batch.get("run", {}).get("source_files", [])),
            "profile_slug": filtered_batch.get("run", {}).get("profile_slug"),
            "profile_display_name": filtered_batch.get("run", {}).get("profile_display_name"),
        },
        "records": records,
    }


def load_record_payload(path: Path) -> Dict[str, Any]:
    """Parse strategist evaluator payloads consistently across manual submission and automated runs."""
    text = path.read_text(encoding="utf-8")
    return json.loads(strip_json_fences(text))


def queue_entry_payload_errors(entry: Dict[str, Any], payload: Dict[str, Any]) -> List[str]:
    """Validate one per-job evaluator payload against the queue entry that requested it."""
    return validate_strategist_record_payload(
        payload,
        entry["canonical_record_id"],
        entry["normalized_job_key"],
        list(entry.get("alias_record_ids", [])),
    )


def existing_valid_payload(entry: Dict[str, Any]) -> Dict[str, Any] | None:
    """Reuse already-validated evaluator outputs so reruns do not redo complete work unnecessarily."""
    output_path = Path(entry["output_path"])
    if not output_path.exists():
        return None
    try:
        payload = load_record_payload(output_path)
    except Exception:
        return None
    if queue_entry_payload_errors(entry, payload):
        return None
    return payload


def merge_queue_records(prepared_records: List[Dict[str, Any]], existing_queue: Dict[str, Any] | None) -> List[Dict[str, Any]]:
    """Carry forward valid per-job progress while rebuilding queue metadata from fresh prepared inputs."""
    existing_index = {
        entry.get("canonical_record_id"): entry
        for entry in (existing_queue or {}).get("records", [])
        if entry.get("canonical_record_id")
    }
    merged: List[Dict[str, Any]] = []
    for record in prepared_records:
        current = copy.deepcopy(record)
        existing = existing_index.get(record["canonical_record_id"])
        if existing:
            current["attempt_count"] = int(existing.get("attempt_count", 0) or 0)
            current["last_validated_at"] = existing.get("last_validated_at")
        if existing_valid_payload(current):
            current["status"] = "completed"
        elif existing and existing.get("status") == "in_progress":
            current["status"] = "in_progress"
        elif existing and existing.get("status") == "invalid":
            current["status"] = "invalid"
        else:
            current["status"] = "pending"
        merged.append(current)
    return merged


def write_prepared_run(prepared: Dict[str, Any]) -> Dict[str, Any]:
    """Persist a freshly prepared strategist run so manual and automated flows operate on the same artifacts."""
    run_dir = prepared["run_dir"]
    run_dir.mkdir(parents=True, exist_ok=True)
    run_shared_paths = shared_paths(run_dir)
    run_shared_paths["system_prompt"].write_text(prepared["system_prompt"], encoding="utf-8")
    write_json(run_shared_paths["evidence_pack"], prepared["evidence_pack"])
    write_json(run_shared_paths["rules_pack"], prepared["rules_pack"])

    existing_queue = load_json_if_exists(queue_path(run_dir))
    queue_records = merge_queue_records(prepared["queue_records"], existing_queue)

    for job in prepared["jobs"]:
        paths = job["paths"]
        paths["job_dir"].mkdir(parents=True, exist_ok=True)
        write_json(paths["input_record"], job["input_record"])
        write_json(paths["selected_evidence"], job["selected_evidence"])
        write_json(paths["response_template"], job["response_template"])
        paths["prompt"].write_text(job["manual_prompt"], encoding="utf-8")

    payload = queue_payload(prepared["run_date"], prepared["filtered_batch"], queue_records)
    write_json(queue_path(run_dir), payload)
    return payload


def queue_metadata(
    payload: Dict[str, Any],
    mode: str,
    payload_path: Path,
    *,
    force_rerun: bool = False,
    archived_run_dir: Path | None = None,
) -> Dict[str, Any]:
    """Keep strategist manifest metadata consistent across export, execution, and materialization paths."""
    metadata = {
        "mode": mode,
        "queue_path": str(payload_path),
        "queue_counts": queue_counts(payload),
        "force_rerun": bool(force_rerun),
        "profile_slug": payload.get("run", {}).get("profile_slug"),
        "profile_display_name": payload.get("run", {}).get("profile_display_name"),
    }
    if archived_run_dir is not None:
        metadata["archived_run_dir"] = str(archived_run_dir)
    return metadata


def update_queue_manifest(
    config: Dict[str, Any],
    run_date: str,
    payload: Dict[str, Any],
    mode: str,
    *,
    force_rerun: bool = False,
    archived_run_dir: Path | None = None,
) -> None:
    """Emit one manifest view of strategist queue state so operators can inspect any handoff consistently."""
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    run_dir = strategist_run_dir(config, run_date)
    payload_path = queue_path(run_dir)
    run_shared_paths = shared_paths(run_dir)
    outputs = [payload_path, run_shared_paths["system_prompt"], run_shared_paths["rules_pack"], run_shared_paths["evidence_pack"]]
    update_manifest(
        manifests_dir,
        run_date,
        "strategist",
        "awaiting_strategist",
        inputs=[],
        outputs=outputs,
        metadata=queue_metadata(
            payload,
            mode,
            payload_path,
            force_rerun=force_rerun,
            archived_run_dir=archived_run_dir,
        ),
    )


def find_queue_entry(payload: Dict[str, Any], status: str) -> Dict[str, Any] | None:
    """Provide a single queue-status lookup so manual orchestration does not duplicate search rules."""
    return next((entry for entry in payload.get("records", []) if entry.get("status") == status), None)


def load_queue_from_input(input_path: Path) -> Dict[str, Any]:
    """Accept either a strategist run directory or its canonical queue file during validation."""
    candidate = input_path
    if candidate.is_dir():
        candidate = candidate / "queue.json"
    payload = load_json(candidate)
    if payload.get("batch_type") != "strategist_queue_v1":
        raise ValueError(f"Expected strategist_queue_v1 at {candidate}")
    return payload
