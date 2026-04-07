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

import atexit
import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict

from . import __version__ as APP_VERSION
from .config import resolve_path
from .contracts import utc_now_iso
from .curator_context import curator_context_path
from .curator_identity import build_identity, canonical_filename_stem
from .curator_registry import (
    candidate_from_payload,
    load_registry,
    precheck_candidate,
    registry_hash,
    save_registry,
    upsert_registry_entry,
)
from .manifest import update_manifest
from .local_curator_helpers import _current_app_git_sha
from .profiles import resolve_profile_output_dir, resolve_profile_output_file, with_profile_metadata
from .diversity_loop_versions import DiversityLoopSpec, get_version


def _run_scoped_filename(run_date: str, suffix: str, run_id: str | None = None) -> str:
    normalized_run_id = re.sub(r"[^A-Za-z0-9._-]+", "-", str(run_id or "").strip()).strip("-")
    if normalized_run_id:
        return f"{run_date}_{normalized_run_id}_{suffix}"
    return f"{run_date}_{suffix}"


def curator_jsonl_log_path(logs_dir: Path, run_date: str, run_id: str | None = None) -> Path:
    return logs_dir / _run_scoped_filename(run_date, "curator_run.jsonl", run_id)


def curator_text_log_path(logs_dir: Path, run_date: str, run_id: str | None = None) -> Path:
    return logs_dir / _run_scoped_filename(run_date, "curator_run.log", run_id)


def curator_manifest_path(manifests_dir: Path, run_date: str, run_id: str | None = None) -> Path:
    return manifests_dir / _run_scoped_filename(run_date, "curator_run_manifest.json", run_id)


def curator_profile_run_summary_path(logs_dir: Path, run_date: str, run_id: str) -> Path:
    return logs_dir / _run_scoped_filename(run_date, "curator_run_summary.json", run_id)


def curator_aggregate_run_summary_path(root_logs_dir: Path, run_date: str, run_id: str) -> Path:
    return root_logs_dir / _run_scoped_filename(run_date, "curator_profile_diversity_summary.json", run_id)


def curator_debug_snapshot_dir(logs_dir: Path) -> Path:
    return logs_dir / "debug" / "final_snapshots"


def curator_debug_evidence_dir(logs_dir: Path) -> Path:
    return logs_dir / "debug" / "final_evidence"


def _canonical_packet_result_class(packet: Dict[str, Any]) -> str:
    """Derive one stable packet result class [packet accounting class] from the final persisted packet metrics."""

    payload = dict(packet or {})
    metrics = dict(payload.get("metrics") or {})
    status = str(payload.get("status") or "").strip()
    records_written = int(metrics.get("records_written", 0) or 0)
    validated_captures = int(metrics.get("validated_captures", len(payload.get("captures") or [])) or 0)
    duplicate_skips = int(metrics.get("duplicate_skips", 0) or 0)
    blocked_reason = str(payload.get("reason") or metrics.get("listing_discovery_stop_reason") or "").strip()
    if records_written > 0:
        return "completed_with_records"
    if duplicate_skips > 0 and validated_captures == 0:
        return "duplicate_only"
    if status == "blocked":
        if blocked_reason == "duplicate_only_no_new_records":
            return "duplicate_only"
        return "blocked_runtime_or_logic"
    return "completed_no_new_records"


def curator_final_snapshot_ref_hash(
    run_date: str,
    *,
    packet_id: str,
    capture_reason: str,
    run_id: str | None = None,
) -> str:
    payload = "|".join(
        [
            str(run_date or "").strip(),
            str(run_id or "").strip(),
            str(packet_id or "").strip(),
            str(capture_reason or "").strip(),
        ]
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:10]


def curator_final_snapshot_path(
    logs_dir: Path,
    run_date: str,
    *,
    packet_id: str,
    capture_reason: str,
    image_format: str = "jpeg",
    run_id: str | None = None,
) -> Path:
    reason_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(capture_reason or "terminal").strip()).strip("-") or "terminal"
    reason_slug = reason_slug[:16].rstrip("._-") or "terminal"
    rendered_format = "png" if str(image_format or "").strip().casefold() == "png" else "jpg"
    ref_hash = curator_final_snapshot_ref_hash(
        run_date,
        packet_id=packet_id,
        capture_reason=capture_reason,
        run_id=run_id,
    )
    filename = f"{run_date}_fs_{reason_slug}_{ref_hash}.{rendered_format}"
    return curator_debug_snapshot_dir(logs_dir) / filename


def curator_final_evidence_paths(
    logs_dir: Path,
    run_date: str,
    *,
    packet_id: str,
    capture_reason: str,
    run_id: str | None = None,
) -> Dict[str, Path]:
    reason_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(capture_reason or "terminal").strip()).strip("-") or "terminal"
    reason_slug = reason_slug[:16].rstrip("._-") or "terminal"
    ref_hash = curator_final_snapshot_ref_hash(
        run_date,
        packet_id=packet_id,
        capture_reason=capture_reason,
        run_id=run_id,
    )
    base = f"{run_date}_fe_{reason_slug}_{ref_hash}"
    root = curator_debug_evidence_dir(logs_dir)
    return {
        "manifest": root / f"{base}.json",
        "html": root / f"{base}.html",
        "text": root / f"{base}.txt",
        "ref_hash": root / f"{base}.ref",
    }


def curator_active_lock_path(manifests_dir: Path) -> Path:
    return manifests_dir / "curator_active.lock.json"


class ActiveCuratorRunConflict(RuntimeError):
    def __init__(self, payload: Dict[str, Any]) -> None:
        self.payload = dict(payload)
        super().__init__(str(payload.get("message") or "another curator run is already active"))


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(text, encoding="utf-8")
    os.replace(temp_path, path)


def _append_jsonl(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _append_text_log(path: Path, event: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = event.get("timestamp", utc_now_iso())
    level = str(event.get("level", "INFO")).upper()
    source = str(event.get("source", "CURATOR"))
    message = str(event.get("message", ""))
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{timestamp}] [{level}] [{source}] {message}\n")


def append_curator_progress_log(
    config: Dict[str, Any],
    run_date: str,
    *,
    run_id: str | None = None,
    message: str,
    packet: Dict[str, Any] | None = None,
    backend: str = "",
    step: int | None = None,
) -> Path:
    logs_dir = resolve_profile_output_dir(config, "logs_dir")
    path = curator_text_log_path(logs_dir, run_date, run_id)
    prefix_parts: list[str] = []
    if packet is not None:
        packet_id = str(packet.get("packet_id") or "").strip()
        packet_type = str(packet.get("packet_type") or "").strip()
        if packet_id:
            prefix_parts.append(f"packet={packet_id}")
        if packet_type:
            prefix_parts.append(f"type={packet_type}")
    if backend:
        prefix_parts.append(f"backend={backend}")
    if step is not None:
        prefix_parts.append(f"step={step}")
    prefix_parts.append(f"app_version={APP_VERSION}")
    git_sha = _current_app_git_sha()
    if git_sha:
        prefix_parts.append(f"git_sha={git_sha}")
    rendered = " ".join(prefix_parts)
    if rendered:
        rendered = f"{rendered} {message}"
    else:
        rendered = message
    _append_text_log(
        path,
        {
            "source": "CURATOR_PROGRESS",
            "message": rendered,
        },
    )
    return path


def _load_json_if_exists(path: Path) -> Dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False


def inspect_curator_run_lock(config: Dict[str, Any]) -> Dict[str, Any]:
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    path = curator_active_lock_path(manifests_dir)
    payload = _load_json_if_exists(path) or {}
    pid = int(payload.get("pid", 0) or 0)
    alive = _pid_is_alive(pid)
    stale = bool(payload) and not alive
    return {
        "active_curator_lock": bool(payload) and alive,
        "active_curator_lock_stale": stale,
        "active_curator_lock_path": str(path),
        "active_curator_pid": pid if pid else 0,
        "active_curator_command": str(payload.get("command") or ""),
        "active_curator_profile": str(payload.get("profile_slug") or ""),
        "active_curator_run_date": str(payload.get("run_date") or ""),
        "active_curator_mode": str(payload.get("mode") or ""),
        "active_curator_started_at": str(payload.get("started_at") or ""),
        "active_curator_target_url": str(payload.get("target_url") or ""),
        "active_curator_browser_backend": str(payload.get("browser_backend") or ""),
        "active_curator_navigation_backend": str(payload.get("navigation_backend") or ""),
        "active_curator_shared_browser_context": bool(payload.get("shared_browser_context")),
    }


def acquire_curator_run_lock(
    config: Dict[str, Any],
    *,
    run_date: str,
    mode: str,
    command: str,
    target_url: str = "",
    browser_backend: str = "",
    navigation_backend: str = "",
    shared_browser_context: bool = False,
) -> Dict[str, Any]:
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    path = curator_active_lock_path(manifests_dir)
    profile = with_profile_metadata(config)
    lock_payload = {
        "lock_id": str(uuid.uuid4()),
        "pid": os.getpid(),
        "profile_slug": str(profile.get("profile_slug") or ""),
        "profile_display_name": str(profile.get("profile_display_name") or ""),
        "run_date": run_date,
        "mode": mode,
        "command": command,
        "started_at": utc_now_iso(),
        "target_url": target_url,
        "browser_backend": browser_backend,
        "navigation_backend": navigation_backend,
        "shared_browser_context": bool(shared_browser_context),
    }

    for _ in range(2):
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            existing = inspect_curator_run_lock(config)
            if existing.get("active_curator_lock_stale"):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
                continue
            conflict = dict(existing)
            conflict["message"] = (
                f"Another browser-backed curator run is already active for profile "
                f"{existing.get('active_curator_profile') or 'unknown'} "
                f"(pid={existing.get('active_curator_pid') or 'unknown'})."
            )
            raise ActiveCuratorRunConflict(conflict)
        else:
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(json.dumps(lock_payload, ensure_ascii=False, indent=2))
            except Exception:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
                raise

            def _cleanup() -> None:
                release_curator_run_lock(config, lock_id=str(lock_payload.get("lock_id") or ""))

            atexit.register(_cleanup)
            lock_payload["lock_path"] = str(path)
            return lock_payload

    existing = inspect_curator_run_lock(config)
    existing["message"] = "Another browser-backed curator run is already active."
    raise ActiveCuratorRunConflict(existing)


def release_curator_run_lock(config: Dict[str, Any], *, lock_id: str = "") -> None:
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    path = curator_active_lock_path(manifests_dir)
    payload = _load_json_if_exists(path) or {}
    if not payload:
        return
    if int(payload.get("pid", 0) or 0) != os.getpid():
        return
    if lock_id and str(payload.get("lock_id") or "") != lock_id:
        return
    try:
        path.unlink()
    except FileNotFoundError:
        return


def _load_fresh_keys(path: Path) -> list[str]:
    payload = _load_json_if_exists(path)
    if not isinstance(payload, list):
        return []
    return [str(item) for item in payload if isinstance(item, str)]


def _load_run_context(config: Dict[str, Any], run_date: str) -> Dict[str, Any] | None:
    staging_dir = resolve_profile_output_dir(config, "staging_dir")
    return _load_json_if_exists(curator_context_path(staging_dir, run_date))


def _run_id_from_context_or_event(
    run_context: Dict[str, Any] | None = None,
    event: Dict[str, Any] | None = None,
) -> str:
    return str(
        (run_context or {}).get("run", {}).get("curator_run_id")
        or (event or {}).get("run_id")
        or uuid.uuid4()
    )


def _require_provenance(payload: Dict[str, Any]) -> list[str]:
    if "job_details" in payload:
        job = payload.get("job_details", {})
    else:
        job = payload
    errors = []
    if not str(job.get("raw_description") or job.get("description") or "").strip():
        errors.append("raw_description is required.")
    if not str(job.get("raw_description_source") or "").strip():
        errors.append("raw_description_source is required.")
    if not str(job.get("raw_description_capture_notes") or "").strip():
        errors.append("raw_description_capture_notes is required.")
    return errors


def _prepare_record(
    payload: Dict[str, Any],
    *,
    run_date: str,
    run_context: Dict[str, Any] | None,
    mode: str,
    packet_id: str | None,
) -> Dict[str, Any]:
    now_iso = utc_now_iso()
    if "job_details" in payload:
        metadata = dict(payload.get("metadata", {}))
        job = dict(payload.get("job_details", {}))
        artifacts = dict(payload.get("artifacts", {}))
    else:
        metadata = dict(payload.get("metadata", {}))
        job = {}
        artifacts = dict(payload.get("artifacts", {}))

    source = metadata.get("source", payload.get("source", "curator"))
    identity = build_identity(
        source=source,
        external_id=job.get("external_id", payload.get("external_id")),
        job_url=job.get("job_url", payload.get("job_url", payload.get("url"))),
        company=job.get("company", payload.get("company")),
        title=job.get("title", payload.get("title")),
        location=job.get("location", payload.get("location")),
        posted_date=job.get("posted_date", payload.get("posted_date", payload.get("posted"))),
    )
    raw_description = str(job.get("raw_description", payload.get("raw_description", payload.get("description", ""))) or "")
    raw_description_chars = len(raw_description)
    metadata.setdefault("source", identity["source_label"])
    metadata.setdefault("ingested_at", now_iso)
    metadata["curator_version"] = str(metadata.get("curator_version") or "1.4")
    metadata["session_id"] = metadata.get("session_id") or (run_context or {}).get("run", {}).get("curator_run_id") or str(uuid.uuid4())
    metadata["source_url"] = metadata.get("source_url") or job.get("job_url") or payload.get("job_url") or payload.get("url")
    metadata["ingestion_mode"] = metadata.get("ingestion_mode") or mode
    metadata.setdefault("tier", "unlisted")
    metadata.setdefault("discovery_source", "primary_search")
    metadata["priority"] = bool(metadata.get("priority", payload.get("priority", False)))

    job["id"] = str(job.get("id") or uuid.uuid4())
    job["external_id"] = identity.get("external_id_canonical")
    job["title"] = job.get("title", payload.get("title", "Unknown"))
    job["company"] = job.get("company", payload.get("company", "Unknown"))
    job["location"] = job.get("location", payload.get("location", ""))
    job["location_type"] = job.get("location_type", payload.get("location_type", "unspecified"))
    job["country"] = job.get("country", payload.get("country", "unspecified"))
    job["hires_canadians_signal"] = job.get("hires_canadians_signal", payload.get("hires_canadians_signal", "unknown"))
    job["posted_date"] = job.get("posted_date", payload.get("posted_date", payload.get("posted", "")))
    job["salary_min"] = job.get("salary_min", payload.get("salary_min"))
    job["salary_max"] = job.get("salary_max", payload.get("salary_max"))
    job["salary_currency"] = job.get("salary_currency", payload.get("salary_currency"))
    job["salary_source"] = job.get("salary_source", payload.get("salary_source"))
    job["comp_signals"] = job.get("comp_signals", payload.get("comp_signals"))
    job["seniority_signals"] = list(job.get("seniority_signals", payload.get("seniority_signals", [])) or [])
    job["security_clearance"] = job.get("security_clearance", payload.get("security_clearance"))
    job["application_type"] = job.get("application_type", payload.get("application_type", "unknown"))
    job["is_promoted"] = bool(job.get("is_promoted", payload.get("is_promoted", False)))
    job["recruiter_name"] = job.get("recruiter_name", payload.get("recruiter_name"))
    job["hiring_manager_name"] = job.get("hiring_manager_name", payload.get("hiring_manager_name"))
    job["job_url"] = job.get("job_url", payload.get("job_url", payload.get("url")))
    job["raw_description"] = raw_description
    job["raw_description_source"] = job.get("raw_description_source", payload.get("raw_description_source"))
    job["raw_description_chars"] = raw_description_chars
    job["raw_description_capture_notes"] = job.get(
        "raw_description_capture_notes",
        payload.get("raw_description_capture_notes"),
    )

    artifacts["identity"] = {
        "source_label": identity["source_label"],
        "source_slug": identity["source_slug"],
        "external_id_raw": identity["external_id_raw"],
        "external_id_canonical": identity["external_id_canonical"],
        "normalized_job_url": identity["normalized_job_url"],
        "identity_key": identity["identity_key"],
        "identity_aliases": identity["alias_keys"],
        "registry_key": identity["registry_key"],
    }
    artifacts["capture"] = {
        "capture_run_id": (run_context or {}).get("run", {}).get("curator_run_id") or metadata["session_id"],
        "capture_mode": mode,
        "source_packet_id": packet_id,
        "captured_at": now_iso,
    }
    return {"metadata": metadata, "job_details": job, "artifacts": artifacts}


def _load_curator_manifest(path: Path, run_date: str, run_id: str, mode: str) -> Dict[str, Any]:
    payload = _load_json_if_exists(path)
    if isinstance(payload, dict):
        return payload
    return {
        "schema_version": "2.0",
        "run_date": run_date,
        "curator_run_id": run_id,
        "mode": mode,
        "status": "in_progress",
        "updated_at": utc_now_iso(),
        "source_packets": [],
        "stats": {
            "files_written": 0,
            "freshness_skipped_pre_detail": 0,
            "duplicates_skipped_pre_detail": 0,
            "duplicates_skipped_write_time": 0,
            "reposts_written": 0,
            "errors": 0,
        },
        "files": [],
        "registry_hash_before": None,
        "registry_hash_after": None,
        "fresh_keys_hash": None,
    }


def _write_curator_manifest(path: Path, payload: Dict[str, Any]) -> None:
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False))


def _update_curator_manifest(
    config: Dict[str, Any],
    run_date: str,
    *,
    run_context: Dict[str, Any] | None,
    event: Dict[str, Any],
    file_path: str | None = None,
    packet_id: str | None = None,
    registry_hash_before: str | None = None,
    registry_hash_after: str | None = None,
    fresh_keys_hash: str | None = None,
    final_status: str | None = None,
) -> Path:
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    run_id = _run_id_from_context_or_event(run_context, event)
    mode = (run_context or {}).get("run", {}).get("mode") or event.get("mode") or "scheduled"
    path = curator_manifest_path(manifests_dir, run_date, run_id)
    manifest = _load_curator_manifest(path, run_date, run_id, mode)
    manifest["updated_at"] = utc_now_iso()
    manifest["status"] = final_status or manifest.get("status", "in_progress")
    if packet_id and packet_id not in manifest["source_packets"]:
        manifest["source_packets"].append(packet_id)
    decision = event.get("decision")
    if decision == "freshness_skip":
        manifest["stats"]["freshness_skipped_pre_detail"] += 1
    elif decision == "duplicate_skip":
        manifest["stats"]["duplicates_skipped_pre_detail"] += 1
    elif decision == "duplicate_skip_write_time":
        manifest["stats"]["duplicates_skipped_write_time"] += 1
    elif decision == "repost_written":
        manifest["stats"]["reposts_written"] += 1
    elif decision == "written":
        manifest["stats"]["files_written"] += 1
    elif decision == "error":
        manifest["stats"]["errors"] += 1
    if file_path and file_path not in manifest["files"]:
        manifest["files"].append(file_path)
    if registry_hash_before:
        manifest["registry_hash_before"] = registry_hash_before
    if registry_hash_after:
        manifest["registry_hash_after"] = registry_hash_after
    if fresh_keys_hash:
        manifest["fresh_keys_hash"] = fresh_keys_hash
    _write_curator_manifest(path, manifest)
    return path


def prepare_persist_result(
    config: Dict[str, Any],
    run_date: str,
    payload: Dict[str, Any],
    *,
    mode: str,
    packet_id: str | None = None,
    source_path: str | None = None,
    allow_retry_overwrite: bool = False,
) -> Dict[str, Any]:
    run_context = _load_run_context(config, run_date)
    run_id = _run_id_from_context_or_event(run_context)
    logs_dir = resolve_profile_output_dir(config, "logs_dir")
    jds_dir = resolve_path(config, "jds_dir")
    registry_path = resolve_profile_output_file(config, "processed_ids_path")
    fresh_keys_path = resolve_profile_output_file(config, "fresh_keys_path")
    registry = load_registry(registry_path)
    registry_hash_before = registry_hash(registry)
    fresh_keys = _load_fresh_keys(fresh_keys_path)
    precheck = precheck_candidate(candidate_from_payload(payload), registry, fresh_keys)
    fresh_keys_hash = registry_hash({"fresh_keys": sorted(fresh_keys)})
    jsonl_path = curator_jsonl_log_path(logs_dir, run_date, run_id)
    text_log_path = curator_text_log_path(logs_dir, run_date, run_id)

    retry_overwrite = bool(source_path and allow_retry_overwrite)

    if precheck["status"] == "skip" and not retry_overwrite:
        event = {
            "timestamp": utc_now_iso(),
            "level": "INFO",
            "source": "CURATOR",
            "run_id": run_id,
            "mode": mode,
            "decision": precheck["decision"],
            "matched_key": precheck.get("matched_key"),
            "identity": precheck.get("identity"),
            "message": f"{precheck['decision']} for {payload.get('title') or payload.get('job_details', {}).get('title') or 'candidate'}",
        }
        _append_jsonl(jsonl_path, event)
        _append_text_log(text_log_path, event)
        manifest_path = _update_curator_manifest(
            config,
            run_date,
            run_context=run_context,
            event=event,
            packet_id=packet_id,
            registry_hash_before=registry_hash_before,
            registry_hash_after=registry_hash_before,
            fresh_keys_hash=fresh_keys_hash,
        )
        return {
            "status": "skipped",
            "decision": precheck["decision"],
            "manifest_path": manifest_path,
            "log_path": jsonl_path,
        }

    errors = _require_provenance(payload)
    if errors:
        event = {
            "timestamp": utc_now_iso(),
            "level": "ERROR",
            "source": "CURATOR",
            "run_id": run_id,
            "mode": mode,
            "decision": "error",
            "errors": errors,
            "message": "invalid curator payload",
        }
        _append_jsonl(jsonl_path, event)
        _append_text_log(text_log_path, event)
        manifest_path = _update_curator_manifest(
            config,
            run_date,
            run_context=run_context,
            event=event,
            packet_id=packet_id,
            registry_hash_before=registry_hash_before,
            registry_hash_after=registry_hash_before,
            fresh_keys_hash=fresh_keys_hash,
        )
        return {
            "status": "error",
            "decision": "error",
            "errors": errors,
            "manifest_path": manifest_path,
            "log_path": jsonl_path,
        }

    record = _prepare_record(payload, run_date=run_date, run_context=run_context, mode=mode, packet_id=packet_id)
    job = record["job_details"]
    identity = record["artifacts"]["identity"]
    if source_path:
        configured_path = Path(source_path).expanduser()
        if not configured_path.is_absolute():
            configured_path = Path(config["_repo_root"]) / configured_path
        record_path = configured_path.resolve()
    else:
        filename = canonical_filename_stem(
            run_date,
            job.get("company"),
            job.get("title"),
            identity["source_slug"],
            identity.get("external_id_canonical"),
            identity["identity_key"].split(":", 1)[-1],
        ) + ".json"
        record_path = jds_dir / filename

    # Safety re-check against the latest registry state just before writing.
    fresh_registry = load_registry(registry_path)
    fresh_precheck = precheck_candidate(candidate_from_payload(record), fresh_registry, fresh_keys)
    if fresh_precheck["status"] == "skip" and not retry_overwrite:
        decision = "duplicate_skip_write_time" if fresh_precheck["decision"] == "duplicate_skip" else fresh_precheck["decision"]
        event = {
            "timestamp": utc_now_iso(),
            "level": "INFO",
            "source": "CURATOR",
            "run_id": run_id,
            "mode": mode,
            "decision": decision,
            "matched_key": fresh_precheck.get("matched_key"),
            "identity": fresh_precheck.get("identity"),
            "message": f"{decision} before file write",
        }
        _append_jsonl(jsonl_path, event)
        _append_text_log(text_log_path, event)
        manifest_path = _update_curator_manifest(
            config,
            run_date,
            run_context=run_context,
            event=event,
            packet_id=packet_id,
            registry_hash_before=registry_hash_before,
            registry_hash_after=registry_hash(fresh_registry),
            fresh_keys_hash=fresh_keys_hash,
        )
        return {
            "status": "skipped",
            "decision": decision,
            "manifest_path": manifest_path,
            "log_path": jsonl_path,
        }

    _atomic_write_text(record_path, json.dumps(record, indent=2, ensure_ascii=False))
    persisted_at = record["metadata"]["ingested_at"]
    upsert_registry_entry(
        fresh_registry,
        identity,
        internal_id=job.get("id"),
        company=job.get("company", "Unknown"),
        title=job.get("title", "Unknown"),
        location=job.get("location"),
        posted_date=job.get("posted_date"),
        persisted_at=persisted_at,
        source_path=str(record_path),
        decision="written" if precheck["decision"] != "repost" else "repost_written",
    )
    save_registry(registry_path, fresh_registry)
    registry_hash_after = registry_hash(fresh_registry)

    decision = "written" if precheck["decision"] != "repost" or retry_overwrite else "repost_written"
    event = {
        "timestamp": utc_now_iso(),
        "level": "INFO",
        "source": "CURATOR",
        "run_id": run_id,
        "mode": mode,
        "decision": decision,
        "record_path": str(record_path),
        "packet_id": packet_id,
        "retry_overwrite": retry_overwrite,
        "identity": identity,
        "message": f"{decision}: {job.get('company')} | {job.get('title')}",
    }
    _append_jsonl(jsonl_path, event)
    _append_text_log(text_log_path, event)
    sidecar_manifest = _update_curator_manifest(
        config,
        run_date,
        run_context=run_context,
        event=event,
        file_path=str(record_path),
        packet_id=packet_id,
        registry_hash_before=registry_hash_before,
        registry_hash_after=registry_hash_after,
        fresh_keys_hash=fresh_keys_hash,
    )
    return {
        "status": "written",
        "decision": decision,
        "record_path": record_path,
        "manifest_path": sidecar_manifest,
        "log_path": jsonl_path,
    }


def finalize_curator_run(config: Dict[str, Any], run_date: str, *, status: str, run_id: str | None = None) -> Dict[str, Any]:
    logs_dir = resolve_profile_output_dir(config, "logs_dir")
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    run_context = _load_run_context(config, run_date)
    sidecar_path: Path | None = None
    effective_run_id = str(run_id or (run_context or {}).get("run", {}).get("curator_run_id") or "")
    if not effective_run_id:
        matches = sorted(manifests_dir.glob(f"{run_date}_*_curator_run_manifest.json"))
        if len(matches) == 1:
            sidecar_path = matches[0]
            existing = _load_json_if_exists(sidecar_path) or {}
            effective_run_id = str(existing.get("curator_run_id") or "")
    if not effective_run_id:
        effective_run_id = str(uuid.uuid4())
    if sidecar_path is None:
        sidecar_path = curator_manifest_path(manifests_dir, run_date, effective_run_id)
    manifest = _load_curator_manifest(
        sidecar_path,
        run_date,
        effective_run_id,
        (run_context or {}).get("run", {}).get("mode") or "scheduled",
    )
    manifest["status"] = status
    manifest["updated_at"] = utc_now_iso()
    _write_curator_manifest(sidecar_path, manifest)
    update_manifest(
        manifests_dir,
        run_date,
        "curator",
        "prepared" if status == "completed" else "failed",
        inputs=[curator_context_path(resolve_profile_output_dir(config, "staging_dir"), run_date)]
        if curator_context_path(resolve_profile_output_dir(config, "staging_dir"), run_date).exists()
        else [],
        outputs=[sidecar_path, curator_jsonl_log_path(logs_dir, run_date, effective_run_id)],
        metadata=with_profile_metadata(
            config,
            {
                "curator_run_id": manifest.get("curator_run_id"),
                "mode": manifest.get("mode"),
                "status": status,
                "stats": manifest.get("stats", {}),
            },
        ),
    )
    return {
        "manifest_path": sidecar_path,
        "log_path": curator_jsonl_log_path(logs_dir, run_date, effective_run_id),
        "status": status,
        "stats": manifest.get("stats", {}),
    }


def _summarize_git_sha(git_shas: list[str]) -> str:
    if len(git_shas) == 1:
        return git_shas[0]
    if len(git_shas) > 1:
        return "multiple"
    return ""


def write_curator_profile_run_summary(
    config: Dict[str, Any],
    run_date: str,
    run_id: str,
    payload: Dict[str, Any],
) -> Path:
    profile = with_profile_metadata(config)
    logs_dir = resolve_profile_output_dir(config, "logs_dir")

    def summarize_packet(packet: Dict[str, Any]) -> dict[str, Any]:
        if not isinstance(packet, dict):
            return {}
        metrics = dict(packet.get("metrics") or {})
        blocked_reason = str(packet.get("reason") or metrics.get("listing_discovery_stop_reason") or "")
        result_class = _canonical_packet_result_class(packet)
        return {
            "packet_id": str(packet.get("packet_id") or ""),
            "packet_type": str(packet.get("packet_type") or ""),
            "target_url": str(packet.get("target_url") or ""),
            "app_version": str(packet.get("app_version") or payload.get("app_version") or ""),
            "git_sha": str(packet.get("git_sha") or metrics.get("git_sha") or payload.get("git_sha") or ""),
            "result_class": result_class,
            "status": str(packet.get("status") or ""),
            "blocked_reason": blocked_reason,
            "capture_count": len(packet.get("captures") or []),
            "captures_attempted": int(metrics.get("captures_attempted", len(packet.get("captures") or [])) or 0),
            "validated_captures": int(metrics.get("validated_captures", len(packet.get("captures") or [])) or 0),
            "records_written": int(metrics.get("records_written", 0) or 0),
            "skipped": int(metrics.get("skipped", 0) or 0),
            "duplicate_skips": int(metrics.get("duplicate_skips", 0) or 0),
            "duplicates_skipped_pre_detail": int(metrics.get("duplicates_skipped_pre_detail", 0) or 0),
            "wrapper_timeout_after_bootstrap": bool(metrics.get("wrapper_timeout_after_bootstrap")),
            "wrapper_timeout_after_bootstrap_seconds": int(metrics.get("wrapper_timeout_after_bootstrap_seconds", 0) or 0),
            "wrapper_timeout_after_bootstrap_reason": str(metrics.get("wrapper_timeout_after_bootstrap_reason") or ""),
            "wrapper_timeout_after_bootstrap_label": str(metrics.get("wrapper_timeout_after_bootstrap_label") or ""),
            "browser_backend_final": str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
            "browser_backend_fallback_reason": str(metrics.get("browser_backend_fallback_reason") or ""),
            "routing_handoff_result": str(metrics.get("routing_handoff_result") or ""),
            "listing_discovery_stop_reason": str(metrics.get("listing_discovery_stop_reason") or ""),
            "detail_surface_provider": str(metrics.get("detail_surface_provider") or ""),
            "detail_fallback_mode": str(metrics.get("detail_fallback_mode") or ""),
            "detail_fallback_guard_triggered": bool(metrics.get("detail_fallback_guard_triggered")),
            "detail_fallback_terminal_reason": str(metrics.get("detail_fallback_terminal_reason") or ""),
            "detail_fallback_content_seeded": bool(metrics.get("detail_fallback_content_seeded")),
            "detail_fallback_extraction_strategy": str(metrics.get("detail_fallback_extraction_strategy") or ""),
            "detail_fallback_page_loaded_but_content_missing": bool(
                metrics.get("detail_fallback_page_loaded_but_content_missing")
            ),
            "detail_salvage_attempted": bool(metrics.get("detail_salvage_attempted")),
            "detail_salvage_used": bool(metrics.get("detail_salvage_used")),
            "detail_salvage_source": str(metrics.get("detail_salvage_source") or ""),
            "detail_navigation_targets_exhausted": [str(item) for item in metrics.get("detail_navigation_targets_exhausted", []) if str(item)],
            "manual_validation_evidence_summary": dict(metrics.get("manual_validation_evidence_summary") or {}),
            "manual_validation_query_observations": [
                dict(item) for item in metrics.get("manual_validation_query_observations", []) if isinstance(item, dict)
            ],
            "manual_validation_link_samples": [
                dict(item) for item in metrics.get("manual_validation_link_samples", []) if isinstance(item, dict)
            ],
            "manual_validation_action_samples": [
                dict(item) for item in metrics.get("manual_validation_action_samples", []) if isinstance(item, dict)
            ],
            "manual_validation_stagnation_samples": [
                dict(item) for item in metrics.get("manual_validation_stagnation_samples", []) if isinstance(item, dict)
            ],
            "manual_validation_selected_listing": dict(metrics.get("manual_validation_selected_listing") or {}),
            "manual_validation_detail_signals": dict(metrics.get("manual_validation_detail_signals") or {}),
            "manual_validation_salvage_attempts": [
                dict(item) for item in metrics.get("manual_validation_salvage_attempts", []) if isinstance(item, dict)
            ],
            "final_evidence_persisted": bool(metrics.get("final_evidence_persisted")),
            "final_evidence_manifest_path": str(metrics.get("final_evidence_manifest_path") or ""),
            "final_evidence_html_path": str(metrics.get("final_evidence_html_path") or ""),
            "final_evidence_text_path": str(metrics.get("final_evidence_text_path") or ""),
            "final_evidence_ref_hash": str(metrics.get("final_evidence_ref_hash") or ""),
            "final_evidence_capture_reason": str(metrics.get("final_evidence_capture_reason") or ""),
            "final_evidence_url": str(metrics.get("final_evidence_url") or ""),
            "final_evidence_title": str(metrics.get("final_evidence_title") or ""),
            "final_evidence_log_path": str(metrics.get("final_evidence_log_path") or ""),
            "final_evidence_log_line": int(metrics.get("final_evidence_log_line", 0) or 0),
            "final_evidence_log_ref": str(metrics.get("final_evidence_log_ref") or ""),
            "final_evidence_confirmation_attempted": bool(metrics.get("final_evidence_confirmation_attempted")),
            "final_evidence_confirmation_verdict": str(metrics.get("final_evidence_confirmation_verdict") or ""),
            "final_evidence_confirmation_agrees": bool(metrics.get("final_evidence_confirmation_agrees")),
            "final_evidence_confirmation_contradiction": bool(metrics.get("final_evidence_confirmation_contradiction")),
            "final_evidence_confirmation_recommended_action": str(metrics.get("final_evidence_confirmation_recommended_action") or ""),
            "final_evidence_confirmation_reason": str(metrics.get("final_evidence_confirmation_reason") or ""),
            "final_evidence_confirmation_confidence": float(metrics.get("final_evidence_confirmation_confidence", 0.0) or 0.0),
            "final_evidence_confirmation_log_path": str(metrics.get("final_evidence_confirmation_log_path") or ""),
            "final_evidence_confirmation_log_line": int(metrics.get("final_evidence_confirmation_log_line", 0) or 0),
            "final_evidence_confirmation_log_ref": str(metrics.get("final_evidence_confirmation_log_ref") or ""),
            "final_snapshot_persisted": bool(metrics.get("final_snapshot_persisted")),
            "final_snapshot_path": str(metrics.get("final_snapshot_path") or ""),
            "final_snapshot_ref_hash": str(metrics.get("final_snapshot_ref_hash") or ""),
            "final_snapshot_capture_reason": str(metrics.get("final_snapshot_capture_reason") or ""),
            "final_snapshot_url": str(metrics.get("final_snapshot_url") or ""),
            "final_snapshot_title": str(metrics.get("final_snapshot_title") or ""),
            "final_snapshot_log_path": str(metrics.get("final_snapshot_log_path") or ""),
            "final_snapshot_log_line": int(metrics.get("final_snapshot_log_line", 0) or 0),
            "final_snapshot_log_ref": str(metrics.get("final_snapshot_log_ref") or ""),
            "board_recovery_candidate_count": int(metrics.get("board_recovery_candidate_count", 0) or 0),
            "board_recovery_target_accepted": bool(metrics.get("board_recovery_target_accepted")),
            "board_recovery_target_rejected_reason": str(metrics.get("board_recovery_target_rejected_reason") or ""),
            "board_recovery_target_kind": str(metrics.get("board_recovery_target_kind") or ""),
            "greenhouse_custom_frontend_detected": bool(metrics.get("greenhouse_custom_frontend_detected")),
            "greenhouse_job_id_hint_detected": bool(metrics.get("greenhouse_job_id_hint_detected")),
            "greenhouse_source_token_detected": bool(metrics.get("greenhouse_source_token_detected")),
            "greenhouse_board_token_detected": bool(metrics.get("greenhouse_board_token_detected")),
            "provider_unavailable_detected": bool(metrics.get("provider_unavailable_detected")),
            "provider_unavailable_reason": str(metrics.get("provider_unavailable_reason") or ""),
            "provider_unavailable_url": str(metrics.get("provider_unavailable_url") or ""),
            "provider_unavailable_recovery_attempted": bool(metrics.get("provider_unavailable_recovery_attempted")),
            "provider_unavailable_recovery_cache_hit": bool(metrics.get("provider_unavailable_recovery_cache_hit")),
            "provider_unavailable_recovery_outcome": str(metrics.get("provider_unavailable_recovery_outcome") or ""),
            "provider_unavailable_recovery_hint_source": str(metrics.get("provider_unavailable_recovery_hint_source") or ""),
            "provider_unavailable_recovery_canonical_url": str(metrics.get("provider_unavailable_recovery_canonical_url") or ""),
            "provider_unavailable_recovery_selected_url": str(metrics.get("provider_unavailable_recovery_selected_url") or ""),
            "provider_unavailable_original_target_url": str(metrics.get("provider_unavailable_original_target_url") or ""),
            "visible_job_cards_without_urls": int(metrics.get("visible_job_cards_without_urls", 0) or 0),
            "public_careers_outbound_ats_scan_attempted": bool(metrics.get("public_careers_outbound_ats_scan_attempted")),
            "public_careers_outbound_ats_scan_outcome": str(metrics.get("public_careers_outbound_ats_scan_outcome") or ""),
            "routing_listing_surface_preference_applied": bool(metrics.get("routing_listing_surface_preference_applied")),
            "routing_preferred_surface_kind": str(metrics.get("routing_preferred_surface_kind") or ""),
            "routing_suppressed_detail_candidate_count": int(metrics.get("routing_suppressed_detail_candidate_count", 0) or 0),
            "public_hub_visible_job_anchor_count": int(metrics.get("public_hub_visible_job_anchor_count", 0) or 0),
            "public_hub_scoped_listing_form_detected": bool(metrics.get("public_hub_scoped_listing_form_detected")),
            "public_hub_scoped_search_used": bool(metrics.get("public_hub_scoped_search_used")),
            "public_hub_global_search_suppressed": bool(metrics.get("public_hub_global_search_suppressed")),
            "public_hub_dom_ats_scan_attempted": bool(metrics.get("public_hub_dom_ats_scan_attempted")),
            "public_hub_dom_ats_scan_outcome": str(metrics.get("public_hub_dom_ats_scan_outcome") or ""),
            "evidence_contradiction_planner_gate_triggered": bool(
                metrics.get("evidence_contradiction_planner_gate_triggered")
            ),
            "ats_tenant_capability_lookup_attempted": bool(metrics.get("ats_tenant_capability_lookup_attempted")),
            "ats_tenant_capability_cache_hit": bool(metrics.get("ats_tenant_capability_cache_hit")),
            "ats_tenant_capability_probe_attempted": bool(metrics.get("ats_tenant_capability_probe_attempted")),
            "ats_tenant_capability_probe_outcome": str(metrics.get("ats_tenant_capability_probe_outcome") or ""),
            "ats_tenant_vendor_version": str(metrics.get("ats_tenant_vendor_version") or ""),
            "ats_tenant_vendor_version_source": str(metrics.get("ats_tenant_vendor_version_source") or ""),
            "ats_tenant_capability_profile": str(metrics.get("ats_tenant_capability_profile") or ""),
            "ats_tenant_capability_source": str(metrics.get("ats_tenant_capability_source") or ""),
            "ats_tenant_capability_selected_path": str(metrics.get("ats_tenant_capability_selected_path") or ""),
            "ats_tenant_exception_observed": bool(metrics.get("ats_tenant_exception_observed")),
            "ats_tenant_incompatibility_observed": bool(metrics.get("ats_tenant_incompatibility_observed")),
            "ats_tenant_incompatibility_kind": str(metrics.get("ats_tenant_incompatibility_kind") or ""),
            "ats_tenant_incompatibility_log_path": str(metrics.get("ats_tenant_incompatibility_log_path") or ""),
            "ats_tenant_incompatibility_log_line": int(metrics.get("ats_tenant_incompatibility_log_line", 0) or 0),
            "ats_tenant_incompatibility_log_ref": str(metrics.get("ats_tenant_incompatibility_log_ref") or ""),
            "ats_tenant_incompatibility_evidence_excerpt": str(metrics.get("ats_tenant_incompatibility_evidence_excerpt") or ""),
            "surface_classification_confidence": float(metrics.get("surface_classification_confidence", 0.0) or 0.0),
            "surface_classification_reason": str(metrics.get("surface_classification_reason") or ""),
            "provider_frame_detected": bool(metrics.get("provider_frame_detected")),
            "provider_frame_switch_used": bool(metrics.get("provider_frame_switch_used")),
            "provider_landing_state": str(metrics.get("provider_landing_state") or ""),
            "provider_candidate_mode": str(metrics.get("provider_candidate_mode") or ""),
            "provider_open_search_used": bool(metrics.get("provider_open_search_used")),
            "provider_open_search_outcome": str(metrics.get("provider_open_search_outcome") or ""),
            "detail_planner_allowed": bool(metrics.get("detail_planner_allowed")),
            "detail_planner_invoked": bool(metrics.get("detail_planner_invoked")),
            "detail_planner_stop_reason": str(metrics.get("detail_planner_stop_reason") or ""),
            "detail_planner_shadow_dom_checked": bool(metrics.get("detail_planner_shadow_dom_checked")),
            "detail_planner_shadow_dom_detected": bool(metrics.get("detail_planner_shadow_dom_detected")),
            "routed_surface_escalated_to_discovery_planner": bool(
                metrics.get("routed_surface_escalated_to_discovery_planner")
            ),
            "routed_surface_escalation_reason": str(metrics.get("routed_surface_escalation_reason") or ""),
            "routed_surface_state": str(metrics.get("routed_surface_state") or ""),
            "routed_surface_planner_eligible": bool(metrics.get("routed_surface_planner_eligible")),
            "routed_surface_planner_trigger": str(metrics.get("routed_surface_planner_trigger") or ""),
            "discovery_recovery_shortcut_used": bool(metrics.get("discovery_recovery_shortcut_used")),
            "discovery_recovery_shortcut_reason": str(metrics.get("discovery_recovery_shortcut_reason") or ""),
            "discovery_recovery_shortcut_action": str(metrics.get("discovery_recovery_shortcut_action") or ""),
        }

    packets_by_key: dict[str, dict[str, Any]] = {}
    path = curator_profile_run_summary_path(logs_dir, run_date, run_id)
    existing = _load_json_if_exists(path)
    if isinstance(existing, dict):
        for packet in existing.get("packets") or []:
            if not isinstance(packet, dict):
                continue
            packet_id = str(packet.get("packet_id") or "").strip()
            target_url = str(packet.get("target_url") or "").strip()
            key = packet_id or target_url
            if not key:
                continue
            packets_by_key[key] = dict(packet)

    for packet in payload.get("packets") or []:
        summarized = summarize_packet(packet)
        if not summarized:
            continue
        key = str(summarized.get("packet_id") or "").strip() or str(summarized.get("target_url") or "").strip()
        if not key:
            continue
        packets_by_key[key] = summarized

    packets = list(packets_by_key.values())
    packets.sort(key=lambda item: (str(item.get("packet_id") or ""), str(item.get("target_url") or "")))
    packet_count = len(packets)
    processed_packets = sum(1 for packet in packets if str(packet.get("status") or "").strip())
    captures_attempted = sum(int(packet.get("captures_attempted", packet.get("capture_count", 0)) or 0) for packet in packets)
    validated_captures = sum(int(packet.get("validated_captures", packet.get("capture_count", 0)) or 0) for packet in packets)
    records_written = sum(int(packet.get("records_written", 0) or 0) for packet in packets)
    skipped = sum(int(packet.get("skipped", 0) or 0) for packet in packets)
    duplicate_skips = sum(int(packet.get("duplicate_skips", 0) or 0) for packet in packets)
    duplicates_skipped_pre_detail = sum(int(packet.get("duplicates_skipped_pre_detail", 0) or 0) for packet in packets)
    blocked = sum(1 for packet in packets if str(packet.get("status") or "") == "blocked")
    completed_with_records_packets = sum(1 for packet in packets if str(packet.get("result_class") or "") == "completed_with_records")
    completed_no_new_records_packets = sum(
        1 for packet in packets if str(packet.get("result_class") or "") == "completed_no_new_records"
    )
    duplicate_only_packets = sum(1 for packet in packets if str(packet.get("result_class") or "") == "duplicate_only")
    blocked_runtime_or_logic_packets = sum(
        1 for packet in packets if str(packet.get("result_class") or "") == "blocked_runtime_or_logic"
    )
    wrapper_target_timeouts_after_bootstrap = sum(
        1
        for packet in packets
        if bool(packet.get("wrapper_timeout_after_bootstrap"))
        or str(packet.get("blocked_reason") or "").strip() == "curator_target_timeout_after_bootstrap"
    )
    git_shas = sorted({str(packet.get("git_sha") or "").strip() for packet in packets if str(packet.get("git_sha") or "").strip()})
    summary = {
        "schema_version": "1.0",
        "run_date": run_date,
        "curator_run_id": run_id,
        "app_version": str(payload.get("app_version") or ""),
        "git_sha": _summarize_git_sha(git_shas),
        "git_shas": git_shas,
        "profile_slug": str(profile.get("profile_slug") or ""),
        "profile_display_name": str(profile.get("profile_display_name") or ""),
        "mode": str(payload.get("mode") or ""),
        "packet_count": packet_count,
        "processed_packets": processed_packets,
        "captures_attempted": captures_attempted,
        "validated_captures": validated_captures,
        "records_written": records_written,
        "skipped": skipped,
        "duplicate_skips": duplicate_skips,
        "duplicates_skipped_pre_detail": duplicates_skipped_pre_detail,
        "blocked": blocked,
        "completed_with_records_packets": completed_with_records_packets,
        "completed_no_new_records_packets": completed_no_new_records_packets,
        "duplicate_only_packets": duplicate_only_packets,
        "blocked_runtime_or_logic_packets": blocked_runtime_or_logic_packets,
        "wrapper_target_timeouts_after_bootstrap": wrapper_target_timeouts_after_bootstrap,
        "packets": packets,
    }
    _atomic_write_text(path, json.dumps(summary, indent=2, ensure_ascii=False))
    return path


def record_curator_profile_timeout_packet(
    config: Dict[str, Any],
    run_date: str,
    run_id: str,
    *,
    packet_type: str,
    target_url: str,
    blocked_reason: str,
    timeout_seconds: int,
    mode: str = "manual",
    packet_id: str = "",
    label: str = "",
) -> Path:
    normalized_target_url = str(target_url or "").strip()
    normalized_packet_type = str(packet_type or "career_page").strip() or "career_page"
    normalized_reason = str(blocked_reason or "curator_startup_timeout_before_first_packet").strip()
    git_sha = _current_app_git_sha()
    metrics = {
        "captures_attempted": 0,
        "validated_captures": 0,
        "records_written": 0,
        "skipped": 0,
        "duplicate_skips": 0,
        "duplicates_skipped_pre_detail": 0,
        "packet_result_class": "blocked_runtime_or_logic",
        "startup_timeout_before_first_packet": True,
        "startup_timeout_seconds": int(timeout_seconds or 0),
        "startup_timeout_label": str(label or ""),
        "git_sha": git_sha,
    }
    append_curator_progress_log(
        config,
        run_date,
        run_id=run_id,
        message=(
            f"startup_timeout_recorded target={normalized_target_url[:200]} "
            f"reason={normalized_reason[:180]} timeout_seconds={int(timeout_seconds or 0)} "
            f"label={str(label or '')[:120]}"
        ).strip(),
        packet={
            "packet_id": packet_id,
            "packet_type": normalized_packet_type,
        },
        backend="wrapper",
    )
    return write_curator_profile_run_summary(
        config,
        run_date,
        run_id,
        {
            "mode": mode,
            "app_version": APP_VERSION,
            "git_sha": git_sha,
            "packets": [
                {
                    "packet_id": packet_id,
                    "packet_type": normalized_packet_type,
                    "target_url": normalized_target_url,
                    "status": "blocked",
                    "reason": normalized_reason,
                    "captures": [],
                    "metrics": metrics,
                    "app_version": APP_VERSION,
                    "git_sha": git_sha,
                    "result_class": "blocked_runtime_or_logic",
                }
            ],
        },
    )


def record_curator_profile_wrapper_timeout(
    config: Dict[str, Any],
    run_date: str,
    run_id: str,
    *,
    packet_type: str,
    target_url: str,
    blocked_reason: str,
    timeout_seconds: int,
    mode: str = "manual",
    packet_id: str = "",
    label: str = "",
    preserve_existing_packet: bool = False,
) -> Path:
    """Record a wrapper-observed target timeout without discarding an existing packet result."""
    normalized_target_url = str(target_url or "").strip()
    normalized_packet_type = str(packet_type or "career_page").strip() or "career_page"
    normalized_reason = str(blocked_reason or "curator_target_timeout_after_bootstrap").strip()
    git_sha = _current_app_git_sha()
    append_curator_progress_log(
        config,
        run_date,
        run_id=run_id,
        message=(
            f"wrapper_timeout_recorded target={normalized_target_url[:200]} "
            f"reason={normalized_reason[:180]} timeout_seconds={int(timeout_seconds or 0)} "
            f"label={str(label or '')[:120]} preserve_existing_packet={'true' if preserve_existing_packet else 'false'}"
        ).strip(),
        packet={
            "packet_id": packet_id,
            "packet_type": normalized_packet_type,
        },
        backend="wrapper",
    )
    logs_dir = resolve_profile_output_dir(config, "logs_dir")
    summary_path = curator_profile_run_summary_path(logs_dir, run_date, run_id)
    summary = _load_json_if_exists(summary_path)
    if preserve_existing_packet and isinstance(summary, dict):
        packets = [dict(item) for item in summary.get("packets") or [] if isinstance(item, dict)]
        updated = False
        for packet in packets:
            packet_key = str(packet.get("packet_id") or "").strip() or str(packet.get("target_url") or "").strip()
            packet_target_url = str(packet.get("target_url") or "").strip()
            if packet_key not in {str(packet_id or "").strip(), normalized_target_url} and packet_target_url != normalized_target_url:
                continue
            packet["wrapper_timeout_after_bootstrap"] = True
            packet["wrapper_timeout_after_bootstrap_seconds"] = int(timeout_seconds or 0)
            packet["wrapper_timeout_after_bootstrap_reason"] = normalized_reason
            packet["wrapper_timeout_after_bootstrap_label"] = str(label or "")
            updated = True
            break
        if updated:
            summary["packets"] = packets
            summary["wrapper_target_timeouts_after_bootstrap"] = sum(
                1 for packet in packets if bool(packet.get("wrapper_timeout_after_bootstrap"))
            )
            _atomic_write_text(summary_path, json.dumps(summary, indent=2, ensure_ascii=False))
            return summary_path
    metrics = {
        "captures_attempted": 0,
        "validated_captures": 0,
        "records_written": 0,
        "skipped": 0,
        "duplicate_skips": 0,
        "duplicates_skipped_pre_detail": 0,
        "packet_result_class": "blocked_runtime_or_logic",
        "wrapper_timeout_after_bootstrap": True,
        "wrapper_timeout_after_bootstrap_seconds": int(timeout_seconds or 0),
        "wrapper_timeout_after_bootstrap_reason": normalized_reason,
        "wrapper_timeout_after_bootstrap_label": str(label or ""),
        "git_sha": git_sha,
    }
    return write_curator_profile_run_summary(
        config,
        run_date,
        run_id,
        {
            "mode": mode,
            "app_version": APP_VERSION,
            "git_sha": git_sha,
            "packets": [
                {
                    "packet_id": packet_id,
                    "packet_type": normalized_packet_type,
                    "target_url": normalized_target_url,
                    "status": "blocked",
                    "reason": normalized_reason,
                    "captures": [],
                    "metrics": metrics,
                    "app_version": APP_VERSION,
                    "git_sha": git_sha,
                    "result_class": "blocked_runtime_or_logic",
                }
            ],
        },
    )


def summarize_curator_run(config: Dict[str, Any], run_date: str, run_id: str) -> Dict[str, Any]:
    root_logs_dir = resolve_profile_output_dir(config, "logs_dir").parent
    pattern = _run_scoped_filename(run_date, "curator_run_summary.json", run_id)
    profile_summaries: list[dict[str, Any]] = []
    for path in sorted(root_logs_dir.glob(f"*/{pattern}")):
        payload = _load_json_if_exists(path)
        if not isinstance(payload, dict):
            continue
        payload["summary_path"] = str(path)
        profile_summaries.append(payload)
    wrapper_target_timeouts_after_bootstrap = sum(
        1
        for profile_summary in profile_summaries
        for packet in (profile_summary.get("packets") or [])
        if isinstance(packet, dict)
        and (
            bool(packet.get("wrapper_timeout_after_bootstrap"))
            or str(packet.get("blocked_reason") or "").strip() == "curator_target_timeout_after_bootstrap"
        )
    )
    aggregate = {
        "schema_version": "1.0",
        "run_date": run_date,
        "curator_run_id": run_id,
        "profile_count": len(profile_summaries),
        "app_version": str(next((item.get("app_version") for item in profile_summaries if item.get("app_version")), "") or ""),
        "git_sha": "",
        "git_shas": sorted(
            {
                str(item).strip()
                for payload in profile_summaries
                for item in ([payload.get("git_sha")] + list(payload.get("git_shas") or []))
                if str(item or "").strip() and str(item).strip() != "multiple"
            }
        ),
        "profiles": profile_summaries,
        "totals": {
            "packet_count": sum(int(item.get("packet_count", 0) or 0) for item in profile_summaries),
            "processed_packets": sum(int(item.get("processed_packets", 0) or 0) for item in profile_summaries),
            "captures_attempted": sum(int(item.get("captures_attempted", 0) or 0) for item in profile_summaries),
            "validated_captures": sum(int(item.get("validated_captures", 0) or 0) for item in profile_summaries),
            "records_written": sum(int(item.get("records_written", 0) or 0) for item in profile_summaries),
            "skipped": sum(int(item.get("skipped", 0) or 0) for item in profile_summaries),
            "duplicate_skips": sum(int(item.get("duplicate_skips", 0) or 0) for item in profile_summaries),
            "duplicates_skipped_pre_detail": sum(int(item.get("duplicates_skipped_pre_detail", 0) or 0) for item in profile_summaries),
            "blocked": sum(int(item.get("blocked", 0) or 0) for item in profile_summaries),
            "completed_with_records_packets": sum(int(item.get("completed_with_records_packets", 0) or 0) for item in profile_summaries),
            "completed_no_new_records_packets": sum(
                int(item.get("completed_no_new_records_packets", 0) or 0) for item in profile_summaries
            ),
            "duplicate_only_packets": sum(int(item.get("duplicate_only_packets", 0) or 0) for item in profile_summaries),
            "blocked_runtime_or_logic_packets": sum(
                int(item.get("blocked_runtime_or_logic_packets", 0) or 0) for item in profile_summaries
            ),
            "wrapper_target_timeouts_after_bootstrap": wrapper_target_timeouts_after_bootstrap,
        },
    }
    aggregate["git_sha"] = _summarize_git_sha(list(aggregate["git_shas"]))
    output_path = curator_aggregate_run_summary_path(root_logs_dir, run_date, run_id)
    _atomic_write_text(output_path, json.dumps(aggregate, indent=2, ensure_ascii=False))
    return {"summary_path": output_path, "summary": aggregate}


def _packet_health_classification(packet: Dict[str, Any] | None) -> str:
    if not isinstance(packet, dict):
        return "missing_packet"
    if str(packet.get("status") or "") == "blocked":
        return "blocked"
    if int(packet.get("records_written", 0) or 0) > 0:
        return "fresh_success"
    if int(packet.get("duplicate_skips", 0) or 0) > 0:
        return "duplicate_only_success"
    return "completed_no_output"


def _packet_expectation_result(spec: DiversityLoopSpec, packet_classification: str) -> str:
    if packet_classification == "missing_packet":
        return "missing"
    if packet_classification == "blocked":
        return "blocked"
    if spec.case_kind == "match":
        if packet_classification in {"fresh_success", "duplicate_only_success"}:
            return "match_satisfied"
        return "match_underperformed"
    if spec.case_kind == "mixed":
        if packet_classification in {"fresh_success", "duplicate_only_success"}:
            return "mixed_ok"
        return "mixed_underperformed"
    if packet_classification == "fresh_success":
        return "mismatch_false_positive"
    return "mismatch_ok"


def evaluate_curator_run_health(config: Dict[str, Any], run_date: str, run_id: str, version_id: str) -> Dict[str, Any]:
    summary_result = summarize_curator_run(config, run_date, run_id)
    summary = dict(summary_result.get("summary") or {})
    version = get_version(version_id)
    profiles = [dict(item) for item in summary.get("profiles") or [] if isinstance(item, dict)]
    profile_packets: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for profile_summary in profiles:
        profile_slug = str(profile_summary.get("profile_slug") or "").strip()
        packets = {}
        for packet in profile_summary.get("packets") or []:
            if not isinstance(packet, dict):
                continue
            target_url = str(packet.get("target_url") or "").strip()
            if target_url:
                packets[target_url] = dict(packet)
        if profile_slug:
            profile_packets[profile_slug] = packets

    packet_results: list[dict[str, Any]] = []
    blocked_packets = 0
    missing_packets = 0
    productive_match_packets = 0
    fresh_write_match_packets = 0
    duplicate_only_success_count = 0
    match_completed_no_output_count = 0
    match_blocked_packets = 0
    mismatch_false_positive_packets = 0
    match_profiles = {spec.profile for spec in version.specs if spec.case_kind == "match"}
    productive_match_by_profile = {profile: 0 for profile in match_profiles}

    for spec in version.specs:
        packet = profile_packets.get(spec.profile, {}).get(spec.url)
        classification = _packet_health_classification(packet)
        expectation_result = _packet_expectation_result(spec, classification)
        if classification == "blocked":
            blocked_packets += 1
        if classification == "missing_packet":
            missing_packets += 1
        if classification == "duplicate_only_success":
            duplicate_only_success_count += 1
        if spec.case_kind == "match":
            if classification in {"fresh_success", "duplicate_only_success"}:
                productive_match_packets += 1
                productive_match_by_profile[spec.profile] = productive_match_by_profile.get(spec.profile, 0) + 1
            if classification == "fresh_success":
                fresh_write_match_packets += 1
            if classification == "completed_no_output":
                match_completed_no_output_count += 1
            if classification == "blocked":
                match_blocked_packets += 1
        if spec.case_kind == "mismatch" and classification == "fresh_success":
            mismatch_false_positive_packets += 1
        packet_results.append(
            {
                "profile": spec.profile,
                "label": spec.label,
                "target_url": spec.url,
                "company_slug": spec.company_slug,
                "ats_family": spec.ats_family,
                "case_kind": spec.case_kind,
                "classification": classification,
                "expectation_result": expectation_result,
                "status": str((packet or {}).get("status") or ""),
                "blocked_reason": str((packet or {}).get("blocked_reason") or ""),
                "captures_attempted": int((packet or {}).get("captures_attempted", 0) or 0),
                "validated_captures": int((packet or {}).get("validated_captures", 0) or 0),
                "records_written": int((packet or {}).get("records_written", 0) or 0),
                "duplicate_skips": int((packet or {}).get("duplicate_skips", 0) or 0),
                "duplicates_skipped_pre_detail": int((packet or {}).get("duplicates_skipped_pre_detail", 0) or 0),
            }
        )

    wrapper_target_timeouts_after_bootstrap = sum(
        1
        for packet in packet_results
        if str(packet.get("blocked_reason") or "").strip() == "curator_target_timeout_after_bootstrap"
    )

    total_packets = len(version.specs)
    match_packet_count = len([spec for spec in version.specs if spec.case_kind == "match"])
    blocked_rate = float(blocked_packets) / float(total_packets or 1)
    productive_match_rate = float(productive_match_packets) / float(match_packet_count or 1)
    fresh_write_match_rate = float(fresh_write_match_packets) / float(match_packet_count or 1)
    profiles_zero_productive_match = sorted(
        profile for profile, productive_count in productive_match_by_profile.items() if productive_count == 0
    )

    failure_reasons: list[str] = []
    if blocked_rate > 0.20:
        failure_reasons.append("blocked_rate_exceeded")
    if profiles_zero_productive_match:
        failure_reasons.append("match_profile_zero_productive")
    if match_blocked_packets > 0:
        failure_reasons.append("match_packet_blocked")
    if match_completed_no_output_count > 1:
        failure_reasons.append("match_completed_no_output_exceeded")
    if missing_packets > 0:
        failure_reasons.append("missing_packet")
    if mismatch_false_positive_packets > 0:
        failure_reasons.append("mismatch_false_positive")
    if wrapper_target_timeouts_after_bootstrap > 0:
        failure_reasons.append("wrapper_target_timeout_after_bootstrap")

    healthy = not failure_reasons
    primary_reason = failure_reasons[0] if failure_reasons else "healthy"
    return {
        "run_date": run_date,
        "run_id": run_id,
        "version_id": version_id,
        "healthy": healthy,
        "verdict": "HEALTHY" if healthy else "UNHEALTHY",
        "primary_reason": primary_reason,
        "failure_reasons": failure_reasons,
        "metrics": {
            "packet_count": total_packets,
            "blocked_packets": blocked_packets,
            "blocked_rate": blocked_rate,
            "productive_match_packets": productive_match_packets,
            "fresh_write_match_packets": fresh_write_match_packets,
            "duplicate_only_success_count": duplicate_only_success_count,
            "productive_match_rate": productive_match_rate,
            "fresh_write_match_rate": fresh_write_match_rate,
            "match_completed_no_output_count": match_completed_no_output_count,
            "mismatch_false_positive_packets": mismatch_false_positive_packets,
            "missing_packets": missing_packets,
            "wrapper_target_timeouts_after_bootstrap": wrapper_target_timeouts_after_bootstrap,
            "profiles_zero_productive_match": profiles_zero_productive_match,
        },
        "packet_results": packet_results,
        "summary_path": str(summary_result.get("summary_path") or ""),
    }
