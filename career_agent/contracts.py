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

import copy
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


SCHEMA_VERSION = "2.0"


def utc_now_iso() -> str:
    """Return the standard UTC timestamp [ISO timestamp] used in batches and manifests."""

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _hash_json(value: Any) -> str:
    """Hash a JSON-like value [fingerprint] so batches can carry deterministic IDs."""

    payload = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def blank_l0() -> Dict[str, Any]:
    """Return the default L0 review structure [L0 shape] for a normalized record."""

    return {
        "result": "PENDING",
        "flags": [],
        "flag_details": [],
        "fail_reason": None,
        "fail_detail": None,
        "filtered_at": None,
    }


def blank_evaluation() -> Dict[str, Any]:
    """Return the default Strategist evaluation structure [evaluation shape] for a canonical record."""

    return {
        "status": "pending",
        "evaluated_at": None,
        "strategist_model": None,
        "career_alignment": None,
        "summary": None,
        "match_score": None,
        "matched_competencies": [],
        "gap_analysis": [],
        "skill_bridge": None,
        "compensation_estimate": None,
        "strategic_score": None,
        "raw_strategic_score": None,
        "strategic_score_breakdown": {},
        "cap_signals": {
            "missing_core_domain_production_experience": False,
            "weighted_hard_gap_count": 0,
            "missing_specific_years_requirement_with_zero_direct_evidence": False,
        },
        "applied_caps": [],
        "rank": None,
        "action_item": None,
        "apply_recommendation": None,
        "executive_summary_option": None,
    }


def _base_record(record_id: str, legacy_format: str, source_path: str | None = None) -> Dict[str, Any]:
    """Build the empty canonical record shell [base record] before old fields are mapped into it."""

    return {
        "record_id": record_id,
        "source_metadata": {},
        "job": {},
        "l0": blank_l0(),
        "evaluation": blank_evaluation(),
        "artifacts": {
            "legacy_format": legacy_format,
            "source_path": source_path,
            "record_hash": None,
            "ingestion_validation": None,
            "identity": None,
            "capture": None,
        },
    }


def _normalize_job(record: Dict[str, Any]) -> Dict[str, Any]:
    """Map older job-detail fields into the canonical job shape [job contract]."""

    jd = record.get("job_details", {})
    return {
        "external_id": jd.get("external_id"),
        "title": jd.get("title"),
        "company": jd.get("company"),
        "location": jd.get("location"),
        "location_type": jd.get("location_type"),
        "country": jd.get("country"),
        "hires_canadians_signal": jd.get("hires_canadians_signal"),
        "posted_date": jd.get("posted_date"),
        "salary_min": jd.get("salary_min"),
        "salary_max": jd.get("salary_max"),
        "salary_currency": jd.get("salary_currency"),
        "salary_source": jd.get("salary_source"),
        "comp_signals": jd.get("comp_signals"),
        "seniority_signals": jd.get("seniority_signals", []),
        "security_clearance": jd.get("security_clearance"),
        "application_type": jd.get("application_type"),
        "is_promoted": jd.get("is_promoted", False),
        "recruiter_name": jd.get("recruiter_name"),
        "hiring_manager_name": jd.get("hiring_manager_name"),
        "job_url": jd.get("job_url"),
        "raw_description": jd.get("raw_description"),
        "raw_description_source": jd.get("raw_description_source"),
        "raw_description_chars": jd.get("raw_description_chars"),
        "raw_description_capture_notes": jd.get("raw_description_capture_notes"),
    }


def _normalize_source_metadata(record: Dict[str, Any]) -> Dict[str, Any]:
    """Map older ingestion fields into the canonical source metadata shape [source contract]."""

    meta = record.get("metadata", {})
    return {
        "source": meta.get("source"),
        "ingested_at": meta.get("ingested_at"),
        "curator_version": meta.get("curator_version"),
        "session_id": meta.get("session_id"),
        "source_url": meta.get("source_url"),
        "ingestion_mode": meta.get("ingestion_mode"),
        "tier": meta.get("tier", "unlisted"),
        "discovery_source": meta.get("discovery_source"),
        "priority": bool(meta.get("priority", False)),
    }


def _normalize_l0_from_metadata(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Recover older L0 review fields [legacy L0] from metadata into the canonical shape."""

    return {
        "result": meta.get("l0_result", "PENDING"),
        "flags": list(meta.get("l0_flags", [])),
        "flag_details": list(meta.get("l0_flag_details", [])),
        "fail_reason": meta.get("l0_fail_reason"),
        "fail_detail": meta.get("l0_fail_detail"),
        "filtered_at": meta.get("l0_filtered_at"),
    }


def _normalize_evaluation_from_legacy(record: Dict[str, Any]) -> Dict[str, Any]:
    """Recover older Strategist output [legacy evaluation] into the canonical evaluation shape."""

    legacy = record.get("strategist_evaluation", {})
    if not legacy:
        return blank_evaluation()
    substantive_fields = [
        legacy.get("career_alignment"),
        legacy.get("summary"),
        legacy.get("match_score"),
        legacy.get("matched_competencies"),
        legacy.get("gap_analysis"),
        legacy.get("skill_bridge"),
        legacy.get("strategic_score"),
        legacy.get("ranking"),
        legacy.get("action_item"),
        legacy.get("apply_recommendation"),
        legacy.get("executive_summary_option"),
    ]
    if not any(value not in (None, [], {}, "") for value in substantive_fields):
        return blank_evaluation()

    return {
        "status": "evaluated",
        "evaluated_at": record.get("metadata", {}).get("evaluated_at"),
        "strategist_model": record.get("metadata", {}).get("strategist_model"),
        "career_alignment": legacy.get("career_alignment"),
        "summary": legacy.get("summary") or _derive_summary(legacy),
        "match_score": legacy.get("match_score"),
        "matched_competencies": list(legacy.get("matched_competencies", [])),
        "gap_analysis": list(legacy.get("gap_analysis", [])),
        "skill_bridge": legacy.get("skill_bridge"),
        "compensation_estimate": record.get("job_details", {}).get("salary_estimate"),
        "strategic_score": legacy.get("strategic_score"),
        "raw_strategic_score": legacy.get("strategic_score"),
        "strategic_score_breakdown": dict(legacy.get("strategic_score_breakdown") or {}),
        "cap_signals": {
            "missing_core_domain_production_experience": False,
            "weighted_hard_gap_count": 0,
            "missing_specific_years_requirement_with_zero_direct_evidence": False,
        },
        "applied_caps": [],
        "rank": legacy.get("ranking"),
        "action_item": legacy.get("action_item"),
        "apply_recommendation": legacy.get("apply_recommendation"),
        "executive_summary_option": legacy.get("executive_summary_option"),
    }


def _derive_summary(legacy: Dict[str, Any]) -> Optional[str]:
    """Create a short fallback summary [derived summary] when older data did not store one directly."""

    if legacy.get("action_item"):
        return legacy["action_item"]
    if legacy.get("gap_analysis"):
        return legacy["gap_analysis"][0]
    return None


def make_batch(batch_type: str, run_date: str, records: List[Dict[str, Any]], source_files: Iterable[str] | None = None) -> Dict[str, Any]:
    """Wrap canonical records in the standard batch envelope [batch contract]."""

    batch = {
        "schema_version": SCHEMA_VERSION,
        "batch_type": batch_type,
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "source_files": list(source_files or []),
        },
        "records": records,
    }
    batch["run"]["batch_hash"] = _hash_json(batch["records"])
    return batch


def normalize_legacy_raw_batch(data: Dict[str, Any], run_date: str, source_path: str | None = None) -> Dict[str, Any]:
    """Upgrade an older raw batch [legacy raw batch] into the canonical raw-batch format."""

    records: List[Dict[str, Any]] = []
    for legacy_record in data.get("records", []):
        meta = legacy_record.get("metadata", {})
        jd = legacy_record.get("job_details", {})
        record_id = jd.get("id") or jd.get("external_id") or _hash_json(legacy_record)
        record = _base_record(record_id, "legacy_raw", source_path)
        record["source_metadata"] = _normalize_source_metadata(legacy_record)
        record["job"] = _normalize_job(legacy_record)
        record["artifacts"]["record_hash"] = _hash_json(legacy_record)
        record["artifacts"]["ingestion_validation"] = copy.deepcopy(
            legacy_record.get("artifacts", {}).get("ingestion_validation")
        )
        record["artifacts"]["identity"] = copy.deepcopy(legacy_record.get("artifacts", {}).get("identity"))
        record["artifacts"]["capture"] = copy.deepcopy(legacy_record.get("artifacts", {}).get("capture"))
        records.append(record)
    return make_batch("raw_batch_v2", run_date, records, [source_path] if source_path else [])


def normalize_legacy_filtered_batches(
    survivors_data: Dict[str, Any],
    discarded_data: Dict[str, Any] | None,
    run_date: str,
    source_files: Iterable[str] | None = None,
) -> Dict[str, Any]:
    """Merge old survivor and discard files [legacy filtered batches] into the canonical filtered-batch format."""

    combined: List[Dict[str, Any]] = []
    for bucket in [survivors_data, discarded_data or {}]:
        for legacy_record in bucket.get("records", []):
            meta = legacy_record.get("metadata", {})
            jd = legacy_record.get("job_details", {})
            record_id = jd.get("id") or jd.get("external_id") or _hash_json(legacy_record)
            record = _base_record(record_id, "legacy_filtered", None)
            record["source_metadata"] = _normalize_source_metadata(legacy_record)
            record["job"] = _normalize_job(legacy_record)
            record["l0"] = _normalize_l0_from_metadata(meta)
            record["artifacts"]["record_hash"] = _hash_json(legacy_record)
            record["artifacts"]["ingestion_validation"] = copy.deepcopy(
                legacy_record.get("artifacts", {}).get("ingestion_validation")
            )
            record["artifacts"]["identity"] = copy.deepcopy(legacy_record.get("artifacts", {}).get("identity"))
            record["artifacts"]["capture"] = copy.deepcopy(legacy_record.get("artifacts", {}).get("capture"))
            combined.append(record)
    return make_batch("filtered_batch_v2", run_date, combined, source_files)


def normalize_legacy_evaluated_records(
    evaluated_records: List[Dict[str, Any]],
    run_date: str,
    filtered_batch: Dict[str, Any] | None = None,
    source_path: str | None = None,
) -> Dict[str, Any]:
    """Upgrade old evaluated job records [legacy evaluated records] into the canonical evaluated-batch format."""

    filtered_index = {}
    if filtered_batch:
        filtered_index = {record["record_id"]: copy.deepcopy(record) for record in filtered_batch.get("records", [])}

    normalized: List[Dict[str, Any]] = []
    for legacy_record in evaluated_records:
        legacy_meta = legacy_record.get("metadata", {})
        legacy_job = legacy_record.get("job_details", {})
        record_id = legacy_job.get("id") or legacy_meta.get("curator_record_id") or _hash_json(legacy_record)

        record = filtered_index.get(record_id, _base_record(record_id, "legacy_evaluated", source_path))
        if not filtered_index.get(record_id):
            record["source_metadata"] = {
                "source": legacy_meta.get("source"),
                "ingested_at": legacy_meta.get("ingested_at"),
                "curator_version": None,
                "session_id": None,
                "source_url": None,
                "ingestion_mode": None,
                "tier": legacy_job.get("tier", "unlisted"),
                "discovery_source": None,
                "priority": False,
            }
            record["job"] = {
                "external_id": legacy_job.get("id"),
                "title": legacy_job.get("title"),
                "company": legacy_job.get("company"),
                "location": legacy_job.get("location"),
                "location_type": legacy_job.get("location_type"),
                "country": legacy_job.get("country"),
                "hires_canadians_signal": legacy_job.get("hires_canadians_signal"),
                "posted_date": legacy_job.get("posted_date"),
                "salary_min": None,
                "salary_max": None,
                "salary_currency": None,
                "salary_source": None,
                "comp_signals": None,
                "seniority_signals": [],
                "security_clearance": None,
                "application_type": None,
                "is_promoted": False,
                "recruiter_name": None,
                "hiring_manager_name": None,
                "job_url": None,
                "raw_description": None,
                "raw_description_source": None,
                "raw_description_chars": None,
                "raw_description_capture_notes": None,
            }

        record["l0"] = {
            "result": legacy_record.get("strategist_evaluation", {}).get("l0_result", record["l0"].get("result", "PENDING")),
            "flags": list(legacy_record.get("strategist_evaluation", {}).get("l0_flags", record["l0"].get("flags", []))),
            "flag_details": list(record["l0"].get("flag_details", [])),
            "fail_reason": legacy_record.get("strategist_evaluation", {}).get("l0_fail_reason", record["l0"].get("fail_reason")),
            "fail_detail": record["l0"].get("fail_detail"),
            "filtered_at": record["l0"].get("filtered_at"),
        }
        record["evaluation"] = _normalize_evaluation_from_legacy(legacy_record)
        record["artifacts"]["record_hash"] = _hash_json(legacy_record)
        normalized.append(record)

    return make_batch("evaluated_batch_v2", run_date, normalized, [source_path] if source_path else [])


def to_legacy_evaluated_records(batch: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Turn a canonical evaluated batch back into the older report format [legacy projection]."""

    legacy: List[Dict[str, Any]] = []
    for record in batch.get("records", []):
        source_metadata = record.get("source_metadata", {})
        evaluation = record.get("evaluation", {})
        l0 = record.get("l0", {})
        job = record.get("job", {})
        legacy.append(
            {
                "metadata": {
                    "source": source_metadata.get("source"),
                    "ingested_at": source_metadata.get("ingested_at"),
                    "evaluated_at": evaluation.get("evaluated_at"),
                    "strategist_model": evaluation.get("strategist_model"),
                    "curator_record_id": record.get("record_id"),
                },
                "job_details": {
                    "id": record.get("record_id"),
                    "title": job.get("title"),
                    "company": job.get("company"),
                    "salary_estimate": evaluation.get("compensation_estimate"),
                    "tier": source_metadata.get("tier", "unlisted"),
                },
                "strategist_evaluation": {
                    "l0_result": l0.get("result"),
                    "l0_flags": l0.get("flags", []),
                    "l0_fail_reason": l0.get("fail_reason"),
                    "match_score": evaluation.get("match_score"),
                    "career_alignment": evaluation.get("career_alignment"),
                    "matched_competencies": evaluation.get("matched_competencies", []),
                    "gap_analysis": evaluation.get("gap_analysis", []),
                    "skill_bridge": evaluation.get("skill_bridge"),
                    "strategic_score": evaluation.get("strategic_score"),
                    "strategic_score_breakdown": evaluation.get("strategic_score_breakdown", {}),
                    "ranking": evaluation.get("rank"),
                    "summary": evaluation.get("summary"),
                    "action_item": evaluation.get("action_item"),
                    "apply_recommendation": evaluation.get("apply_recommendation"),
                    "executive_summary_option": evaluation.get("executive_summary_option"),
                },
            }
        )
    return legacy


def load_json(path: Path) -> Any:
    """Load a small JSON file [payload] for repo utilities and compatibility helpers."""

    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    """Write a JSON file [payload] in the repo's standard readable format."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def is_canonical_batch(payload: Any, batch_type: str | None = None) -> bool:
    """Quickly check whether a payload already matches the standard batch envelope [canonical batch]."""

    if not isinstance(payload, dict):
        return False
    if payload.get("schema_version") != SCHEMA_VERSION:
        return False
    if batch_type and payload.get("batch_type") != batch_type:
        return False
    return isinstance(payload.get("records"), list)
