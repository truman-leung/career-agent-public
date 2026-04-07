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
import re
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from .contracts import utc_now_iso
from .curator_identity import build_identity, registry_key as canonical_registry_key


ALLOWED_DESCRIPTION_SOURCES = {
    "browser_dom",
    "employer_api",
    "aggregator_html",
    "manual_copy",
    "unknown",
    "model_generated",
}

SOURCE_EXTRACTED_DESCRIPTION_SOURCES = {
    "browser_dom",
    "employer_api",
    "aggregator_html",
    "manual_copy",
}

SUMMARY_MARKERS = [
    "based on the provided",
    "based on the description",
    "here is a summary",
    "here's a summary",
    "this role likely",
    "the description appears",
    "the job description appears",
    "i cannot access",
    "i can't access",
    "i do not have access",
    "the posting appears to be",
    "in summary,",
]

PLACEHOLDER_MARKERS = [
    "job description not available",
    "description unavailable",
    "see job posting",
    "refer to job posting",
    "lorem ipsum",
    "placeholder",
    "tbd",
]

VERIFIED_SHORT_NOTES = {
    "verified_short_posting",
    "verified short posting",
    "verified short employer posting",
    "employer short posting",
}

CURATOR_FIXABLE_QUARANTINE_REASONS = {
    "MODEL_GENERATED_DESCRIPTION",
    "UNKNOWN_DESCRIPTION_SOURCE",
    "RAW_DESCRIPTION_CHAR_MISMATCH",
    "SUSPECT_SUMMARIZED_DESCRIPTION",
    "PLACEHOLDER_OR_TRUNCATED_DESCRIPTION",
}


def _deep_copy(value: Any) -> Any:
    return json.loads(json.dumps(value))


def compute_raw_description_chars(text: str | None) -> int:
    return len(text or "")


def dedup_key_for_record(record: Dict[str, Any]) -> str | None:
    metadata = record.get("metadata", {})
    job = record.get("job_details", {})
    identity = record_identity(record)
    if identity:
        return identity.get("registry_key")
    source = metadata.get("source")
    external_id = job.get("external_id")
    if not source or not external_id:
        return None
    return f"{source}_{external_id}"


def _normalise_whitespace(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _contains_any(text: str, patterns: Iterable[str]) -> bool:
    haystack = _normalise_whitespace(text).lower()
    return any(pattern in haystack for pattern in patterns)


def _capture_note_allows_short_description(note: str | None) -> bool:
    normalised = _normalise_whitespace(note).lower()
    return any(marker in normalised for marker in VERIFIED_SHORT_NOTES)


def _version_tuple(value: str | None) -> Tuple[int, ...]:
    text = str(value or "").strip()
    if not text:
        return (0,)
    parts = []
    for piece in re.split(r"[^\d]+", text):
        if piece:
            parts.append(int(piece))
    return tuple(parts or [0])


def record_identity(record: Dict[str, Any]) -> Dict[str, Any] | None:
    metadata = record.get("metadata", {})
    job = record.get("job_details", {})
    identity = dict(record.get("artifacts", {}).get("identity") or {})
    if identity.get("source_slug") and identity.get("identity_key") and identity.get("registry_key"):
        return identity
    if not metadata and not job:
        return None
    computed = build_identity(
        source=metadata.get("source"),
        external_id=job.get("external_id"),
        job_url=job.get("job_url"),
        company=job.get("company"),
        title=job.get("title"),
        location=job.get("location"),
        posted_date=job.get("posted_date"),
    )
    computed["registry_key"] = canonical_registry_key(
        computed["source_slug"],
        computed.get("external_id_canonical"),
        computed.get("normalized_job_url"),
        computed.get("posting_fingerprint"),
    )
    return computed


def duplicate_bucket_key_for_record(record: Dict[str, Any]) -> str:
    identity = record_identity(record) or {}
    return (
        f"url:{identity['normalized_job_url']}"
        if identity.get("normalized_job_url")
        else identity.get("identity_key")
        or dedup_key_for_record(record)
        or str(record.get("job_details", {}).get("id") or uuid.uuid4())
    )


def provenance_score_for_record(record: Dict[str, Any]) -> Tuple[int, int, int, str]:
    validation = dict(record.get("artifacts", {}).get("ingestion_validation") or {})
    job = record.get("job_details", {})
    explicit_provenance = int(bool(job.get("raw_description_source"))) + int(bool(job.get("raw_description_capture_notes")))
    description_chars = int(compute_raw_description_chars(job.get("raw_description")))
    quarantined_penalty = 0 if validation.get("quarantined") else 1
    ingested_at = str(record.get("metadata", {}).get("ingested_at") or "")
    return (quarantined_penalty, explicit_provenance, description_chars, ingested_at)


def select_best_duplicate_record(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    return max(records, key=provenance_score_for_record)


def duplicate_report_payload(run_date: str, source_files: List[str], groups: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "schema_version": "2.0",
        "batch_type": "raw_duplicates_v1",
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "source_files": source_files,
        },
        "records": groups,
    }


def normalize_job_payload(job: Dict[str, Any], file_path: str, now_iso: str, session_id: str) -> Dict[str, Any]:
    if "metadata" in job and "job_details" in job:
        record = _deep_copy(job)
        metadata = record.setdefault("metadata", {})
        job_details = record.setdefault("job_details", {})
        job_details["id"] = job_details.get("id") or str(uuid.uuid4())
        job_details["raw_description_source"] = job_details.get("raw_description_source")
        job_details["raw_description_chars"] = job_details.get("raw_description_chars")
        job_details["raw_description_capture_notes"] = job_details.get("raw_description_capture_notes")
        record.setdefault("artifacts", {})
        record["artifacts"].setdefault("identity", {})
        record["artifacts"].setdefault("capture", {})
        identity = build_identity(
            source=metadata.get("source"),
            external_id=job_details.get("external_id"),
            job_url=job_details.get("job_url"),
            company=job_details.get("company"),
            title=job_details.get("title"),
            location=job_details.get("location"),
            posted_date=job_details.get("posted_date"),
        )
        record["artifacts"]["identity"].setdefault("source_slug", identity["source_slug"])
        record["artifacts"]["identity"].setdefault("external_id_raw", identity["external_id_raw"])
        record["artifacts"]["identity"].setdefault("external_id_canonical", identity["external_id_canonical"])
        record["artifacts"]["identity"].setdefault("normalized_job_url", identity["normalized_job_url"])
        record["artifacts"]["identity"].setdefault("identity_key", identity["identity_key"])
        record["artifacts"]["identity"].setdefault("identity_aliases", identity["alias_keys"])
        record["artifacts"]["identity"].setdefault(
            "registry_key",
            canonical_registry_key(
                identity["source_slug"],
                identity["external_id_canonical"],
                identity["normalized_job_url"],
                identity["posting_fingerprint"],
            ),
        )
        return record

    job_url = job.get("job_url", job.get("url", ""))
    identity = build_identity(
        source=job.get("source", "curator"),
        external_id=job.get("external_id"),
        job_url=job_url,
        company=job.get("company", "Unknown"),
        title=job.get("title", "Unknown"),
        location=job.get("location", ""),
        posted_date=job.get("posted_date", job.get("posted", "")),
    )
    external_id = identity.get("external_id_canonical")
    if not external_id:
        external_id = Path(file_path).stem

    seniority_raw = job.get("seniority_signals", [])
    seniority = [seniority_raw] if isinstance(seniority_raw, str) else list(seniority_raw or [])
    raw_description = job.get("raw_description", job.get("description", ""))

    return {
        "metadata": {
            "source": job.get("source", "curator"),
            "ingested_at": job.get("ingested_at", now_iso),
            "curator_version": job.get("curator_version", "1.3"),
            "session_id": job.get("session_id", session_id),
            "source_url": job.get("source_url", job_url),
            "ingestion_mode": job.get("ingestion_mode", "scheduled"),
            "tier": job.get("tier", "unlisted"),
            "discovery_source": job.get("discovery_source", "primary_search"),
            "priority": job.get("priority", False),
        },
        "job_details": {
            "id": str(uuid.uuid4()),
            "external_id": external_id,
            "title": job.get("title", "Unknown"),
            "company": job.get("company", "Unknown"),
            "location": job.get("location", ""),
            "location_type": job.get("location_type", "unspecified"),
            "country": job.get("country", "unspecified"),
            "hires_canadians_signal": job.get("hires_canadians_signal", "unknown"),
            "posted_date": job.get("posted_date", ""),
            "salary_min": job.get("salary_min", None),
            "salary_max": job.get("salary_max", None),
            "salary_currency": job.get("salary_currency", None),
            "salary_source": job.get("salary_source", None),
            "comp_signals": job.get("salary", job.get("comp_signals", "")),
            "seniority_signals": seniority,
            "security_clearance": job.get("security_clearance", None),
            "application_type": job.get("application_type", "unknown"),
            "is_promoted": job.get("is_promoted", False),
            "recruiter_name": job.get("recruiter_name", None),
            "hiring_manager_name": job.get("hiring_manager_name", None),
            "job_url": job_url,
            "raw_description": raw_description,
            "raw_description_source": job.get("raw_description_source"),
            "raw_description_chars": job.get("raw_description_chars"),
            "raw_description_capture_notes": job.get("raw_description_capture_notes"),
        },
        "artifacts": {
            **dict(job.get("artifacts", {})),
            "identity": {
                "source_slug": identity["source_slug"],
                "external_id_raw": identity["external_id_raw"],
                "external_id_canonical": identity["external_id_canonical"],
                "normalized_job_url": identity["normalized_job_url"],
                "identity_key": identity["identity_key"],
                "identity_aliases": identity["alias_keys"],
                "registry_key": canonical_registry_key(
                    identity["source_slug"],
                    identity["external_id_canonical"],
                    identity["normalized_job_url"],
                    identity["posting_fingerprint"],
                ),
            },
            "capture": dict(job.get("artifacts", {}).get("capture", {})),
        },
    }


def evaluate_ingestion_quality(record: Dict[str, Any], source_path: str | None = None) -> Dict[str, Any]:
    job = record.get("job_details", {})
    metadata = record.get("metadata", {})
    supplied_chars = job.get("raw_description_chars")
    raw_description = job.get("raw_description") or ""
    raw_description_source = job.get("raw_description_source")
    capture_notes = job.get("raw_description_capture_notes")
    requires_explicit_provenance = _version_tuple(metadata.get("curator_version")) >= (1, 4)
    legacy_provenance = (
        not requires_explicit_provenance
        and
        raw_description_source is None
        and supplied_chars is None
        and capture_notes is None
    )
    actual_chars = compute_raw_description_chars(raw_description)
    reasons: List[str] = []

    if raw_description_source == "model_generated":
        reasons.append("MODEL_GENERATED_DESCRIPTION")

    if not legacy_provenance and (raw_description_source in {None, "", "unknown"}):
        reasons.append("UNKNOWN_DESCRIPTION_SOURCE")

    if raw_description_source and raw_description_source not in ALLOWED_DESCRIPTION_SOURCES:
        reasons.append("UNKNOWN_DESCRIPTION_SOURCE")

    if supplied_chars is not None:
        try:
            supplied_int = int(supplied_chars)
        except (TypeError, ValueError):
            supplied_int = None
            reasons.append("RAW_DESCRIPTION_CHAR_MISMATCH")
        else:
            if supplied_int != actual_chars:
                reasons.append("RAW_DESCRIPTION_CHAR_MISMATCH")

    if raw_description and _contains_any(raw_description, SUMMARY_MARKERS):
        reasons.append("SUSPECT_SUMMARIZED_DESCRIPTION")

    if not raw_description or _contains_any(raw_description, PLACEHOLDER_MARKERS):
        reasons.append("PLACEHOLDER_OR_TRUNCATED_DESCRIPTION")
    else:
        is_verified_short = _capture_note_allows_short_description(capture_notes)
        if raw_description_source in SOURCE_EXTRACTED_DESCRIPTION_SOURCES:
            if actual_chars < 1000 and not is_verified_short:
                reasons.append("PLACEHOLDER_OR_TRUNCATED_DESCRIPTION")
        elif legacy_provenance and actual_chars < 120:
            reasons.append("PLACEHOLDER_OR_TRUNCATED_DESCRIPTION")

    return {
        "quarantined": bool(reasons),
        "quarantine_reasons": sorted(set(reasons)),
        "legacy_provenance": legacy_provenance,
        "source_path": source_path,
        "dedup_key": dedup_key_for_record(record),
        "identity": record_identity(record),
        "raw_description_source": raw_description_source,
        "supplied_raw_description_chars": supplied_chars,
        "computed_raw_description_chars": actual_chars,
        "raw_description_preview": _normalise_whitespace(raw_description)[:240],
    }


def apply_ingestion_validation(record: Dict[str, Any], source_path: str | None = None) -> Dict[str, Any]:
    existing = dict(record.get("artifacts", {}).get("ingestion_validation") or {})
    if existing and existing.get("source_path") == source_path:
        validation = existing
    else:
        validation = evaluate_ingestion_quality(record, source_path)
    record.setdefault("artifacts", {})
    record["artifacts"]["ingestion_validation"] = validation
    record.setdefault("job_details", {})
    record["job_details"]["raw_description_chars"] = validation["computed_raw_description_chars"]
    return validation


def build_quarantine_entry(record: Dict[str, Any], validation: Dict[str, Any]) -> Dict[str, Any]:
    metadata = record.get("metadata", {})
    job = record.get("job_details", {})
    return {
        "record_id": job.get("id"),
        "dedup_key": validation.get("dedup_key"),
        "identity_key": (validation.get("identity") or {}).get("identity_key"),
        "source_slug": (validation.get("identity") or {}).get("source_slug"),
        "external_id_canonical": (validation.get("identity") or {}).get("external_id_canonical"),
        "normalized_job_url": (validation.get("identity") or {}).get("normalized_job_url"),
        "source_path": validation.get("source_path"),
        "source": metadata.get("source"),
        "company": job.get("company"),
        "title": job.get("title"),
        "job_url": job.get("job_url"),
        "quarantine_reasons": validation.get("quarantine_reasons", []),
        "raw_description_source": job.get("raw_description_source"),
        "raw_description_chars": validation.get("computed_raw_description_chars"),
        "raw_description_capture_notes": job.get("raw_description_capture_notes"),
        "raw_description_preview": validation.get("raw_description_preview"),
        "artifacts": {"ingestion_validation": validation},
    }


def queue_key_for_entry(entry: Dict[str, Any]) -> str:
    return (
        entry.get("dedup_key")
        or entry.get("source_path")
        or entry.get("record_id")
        or f"unknown:{entry.get('company')}:{entry.get('title')}"
    )


def build_retry_target(entry: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "dedup_key": entry.get("dedup_key"),
        "identity_key": entry.get("identity_key"),
        "source_slug": entry.get("source_slug"),
        "source": entry.get("source"),
        "job_url": entry.get("job_url"),
        "source_url": entry.get("job_url"),
        "external_id": entry.get("external_id_canonical"),
        "external_id_canonical": entry.get("external_id_canonical"),
        "normalized_job_url": entry.get("normalized_job_url"),
        "source_path": entry.get("source_path"),
        "company": entry.get("company"),
        "title": entry.get("title"),
    }


def _retry_target_usable(target: Dict[str, Any]) -> bool:
    return bool(target.get("source_path") and (target.get("job_url") or target.get("source_url")))


def _merge_retry_status(existing: Dict[str, Any] | None, eligible: bool, usable: bool) -> str:
    if not eligible:
        return "manual_review"
    if not usable:
        return "unretriable"
    if existing:
        if existing.get("retry_status") == "exhausted_auto_retry":
            return "exhausted_auto_retry"
        if int(existing.get("retry_attempt_count", 0) or 0) >= int(existing.get("retry_max_attempts", 1) or 1):
            return "exhausted_auto_retry"
        if existing.get("retry_status") == "succeeded":
            return "succeeded"
    return "pending"


def build_recuration_queue_payload(
    run_date: str,
    source_files: List[str],
    quarantined_entries: List[Dict[str, Any]],
    existing_payload: Dict[str, Any] | None = None,
    retry_max_attempts: int = 1,
) -> Dict[str, Any]:
    existing_index = {
        entry.get("queue_key"): entry
        for entry in (existing_payload or {}).get("records", [])
        if entry.get("queue_key")
    }
    queue_records: List[Dict[str, Any]] = []
    current_keys = set()

    for entry in quarantined_entries:
        queue_key = queue_key_for_entry(entry)
        current_keys.add(queue_key)
        existing = existing_index.get(queue_key)
        reasons = list(entry.get("quarantine_reasons", []))
        eligible = bool(reasons) and set(reasons).issubset(CURATOR_FIXABLE_QUARANTINE_REASONS)
        retry_target = build_retry_target(entry)
        usable = _retry_target_usable(retry_target)
        queue_records.append(
            {
                "queue_key": queue_key,
                "record_id": entry.get("record_id"),
                "quarantine_reasons": reasons,
                "auto_retry_eligible": eligible and usable,
                "retry_status": _merge_retry_status(existing, eligible, usable),
                "retry_attempt_count": int((existing or {}).get("retry_attempt_count", 0) or 0),
                "retry_max_attempts": int((existing or {}).get("retry_max_attempts", retry_max_attempts) or retry_max_attempts),
                "last_retry_at": (existing or {}).get("last_retry_at"),
                "last_retry_result": (existing or {}).get("last_retry_result"),
                "retry_target": retry_target,
                "company": entry.get("company"),
                "title": entry.get("title"),
                "source_path": entry.get("source_path"),
                "dedup_key": entry.get("dedup_key"),
                "identity_key": entry.get("identity_key"),
                "external_id_canonical": entry.get("external_id_canonical"),
            }
        )

    for queue_key, existing in existing_index.items():
        if queue_key in current_keys:
            continue
        if existing.get("retry_status") == "pending":
            continue
        carried = json.loads(json.dumps(existing))
        if carried.get("source_path") in source_files:
            carried["retry_status"] = "succeeded"
            carried["last_retry_result"] = carried.get("last_retry_result") or "cleared_quarantine_on_compile"
        queue_records.append(carried)

    return {
        "schema_version": "2.0",
        "batch_type": "recuration_queue_v1",
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "source_files": source_files,
        },
        "records": queue_records,
    }


def partition_records_for_ingestion(
    records_with_sources: Iterable[Tuple[Dict[str, Any], str | None]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    valid_records: List[Dict[str, Any]] = []
    quarantined_records: List[Dict[str, Any]] = []
    reason_counter: Counter[str] = Counter()

    for record, source_path in records_with_sources:
        validation = apply_ingestion_validation(record, source_path)
        if validation["quarantined"]:
            quarantined_records.append(build_quarantine_entry(record, validation))
            reason_counter.update(validation["quarantine_reasons"])
        else:
            valid_records.append(record)

    return valid_records, quarantined_records, {
        "quarantined_records": len(quarantined_records),
        "quarantine_reasons": dict(reason_counter),
        "valid_records": len(valid_records),
    }


def quarantine_payload(run_date: str, source_files: List[str], entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "schema_version": "2.0",
        "batch_type": "raw_quarantine_v1",
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "source_files": source_files,
        },
        "records": entries,
    }
