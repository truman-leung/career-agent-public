from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any, Dict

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
from .profiles import resolve_profile_output_dir, resolve_profile_output_file, with_profile_metadata


def curator_jsonl_log_path(logs_dir: Path, run_date: str) -> Path:
    return logs_dir / f"{run_date}_curator_run.jsonl"


def curator_text_log_path(logs_dir: Path, run_date: str) -> Path:
    return logs_dir / f"{run_date}_curator_run.log"


def curator_manifest_path(manifests_dir: Path, run_date: str) -> Path:
    return manifests_dir / f"{run_date}_curator_run_manifest.json"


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


def _load_json_if_exists(path: Path) -> Dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _load_fresh_keys(path: Path) -> list[str]:
    payload = _load_json_if_exists(path)
    if not isinstance(payload, list):
        return []
    return [str(item) for item in payload if isinstance(item, str)]


def _load_run_context(config: Dict[str, Any], run_date: str) -> Dict[str, Any] | None:
    staging_dir = resolve_profile_output_dir(config, "staging_dir")
    return _load_json_if_exists(curator_context_path(staging_dir, run_date))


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
    run_id = (run_context or {}).get("run", {}).get("curator_run_id") or event.get("run_id") or str(uuid.uuid4())
    mode = (run_context or {}).get("run", {}).get("mode") or event.get("mode") or "scheduled"
    path = curator_manifest_path(manifests_dir, run_date)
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
    logs_dir = resolve_profile_output_dir(config, "logs_dir")
    jds_dir = resolve_path(config, "jds_dir")
    registry_path = resolve_profile_output_file(config, "processed_ids_path")
    fresh_keys_path = resolve_profile_output_file(config, "fresh_keys_path")
    registry = load_registry(registry_path)
    registry_hash_before = registry_hash(registry)
    fresh_keys = _load_fresh_keys(fresh_keys_path)
    precheck = precheck_candidate(candidate_from_payload(payload), registry, fresh_keys)
    fresh_keys_hash = registry_hash({"fresh_keys": sorted(fresh_keys)})
    jsonl_path = curator_jsonl_log_path(logs_dir, run_date)
    text_log_path = curator_text_log_path(logs_dir, run_date)

    retry_overwrite = bool(source_path and allow_retry_overwrite)

    if precheck["status"] == "skip" and not retry_overwrite:
        event = {
            "timestamp": utc_now_iso(),
            "level": "INFO",
            "source": "CURATOR",
            "run_id": (run_context or {}).get("run", {}).get("curator_run_id"),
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
            "run_id": (run_context or {}).get("run", {}).get("curator_run_id"),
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
            "run_id": (run_context or {}).get("run", {}).get("curator_run_id"),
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
        "run_id": (run_context or {}).get("run", {}).get("curator_run_id"),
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


def finalize_curator_run(config: Dict[str, Any], run_date: str, *, status: str) -> Dict[str, Any]:
    logs_dir = resolve_profile_output_dir(config, "logs_dir")
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    run_context = _load_run_context(config, run_date)
    sidecar_path = curator_manifest_path(manifests_dir, run_date)
    manifest = _load_curator_manifest(
        sidecar_path,
        run_date,
        (run_context or {}).get("run", {}).get("curator_run_id") or str(uuid.uuid4()),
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
        outputs=[sidecar_path, curator_jsonl_log_path(logs_dir, run_date)],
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
        "log_path": curator_jsonl_log_path(logs_dir, run_date),
        "status": status,
        "stats": manifest.get("stats", {}),
    }
