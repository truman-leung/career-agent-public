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
import re
from datetime import datetime
from typing import Any, Dict, List
from urllib.parse import urlparse

from .contracts import blank_evaluation, blank_l0, make_batch


RECOMMENDATION_ORDER = ["SKIP", "HOLD", "CONDITIONAL", "APPLY"]
SEVERE_CAPS = {
    "missing_core_domain_production_experience",
    "weighted_hard_gap_count_gte_2",
    "missing_specific_years_requirement_with_zero_direct_evidence",
    "match_score_below_0_65",
}


def _safe_float(value: Any, default: float = 0.0) -> float:
    """Normalize mixed numeric inputs into floats so ranking math stays deterministic when evaluator fields are sparse or malformed."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _timestamp_value(value: Any) -> float:
    """Convert optional timestamps into sortable numeric values so recency tie-breaks remain stable across duplicate records."""
    if not value:
        return float("-inf")
    text = str(value).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return float("-inf")


def _normalize_string(value: Any) -> str:
    """Collapse freeform display text into a comparable token so fallback identity keys are resilient to whitespace and case drift."""
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def normalize_job_url(value: Any) -> str | None:
    """Reduce job URLs to a stable host/path fingerprint so duplicate postings survive tracking-parameter noise."""
    text = str(value or "").strip()
    if not text:
        return None
    parsed = urlparse(text)
    host = parsed.netloc.lower().replace("www.", "")
    path = parsed.path.rstrip("/")
    if not host and not path:
        return None
    return f"{host}{path}"


def normalize_external_id(value: Any) -> str | None:
    """Strip provider-specific prefixes from external ids so canonicalization can compare the durable record key only."""
    text = str(value or "").strip()
    if not text:
        return None
    if "_" in text:
        prefix, suffix = text.split("_", 1)
        if prefix.isalpha() and suffix:
            return suffix
    return text


def normalized_job_key(record: Dict[str, Any]) -> str:
    """Choose the strongest available job identity so canonical strategist work happens once per real opportunity."""
    job = record.get("job", {})
    url_key = normalize_job_url(job.get("job_url"))
    if url_key:
        return f"url:{url_key}"
    external_id = normalize_external_id(job.get("external_id"))
    if external_id:
        return f"external_id:{external_id}"
    return "fallback:{company}|{title}|{location}".format(
        company=_normalize_string(job.get("company")),
        title=_normalize_string(job.get("title")),
        location=_normalize_string(job.get("location")),
    )


def _select_canonical_record(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Pick the freshest representative record so duplicate groups preserve the best provenance without changing job identity."""
    return max(
        records,
        key=lambda record: (
            _timestamp_value(record.get("source_metadata", {}).get("ingested_at")),
            record.get("record_id", ""),
        ),
    )


def _merge_l0(records: List[Dict[str, Any]], canonical_record: Dict[str, Any]) -> Dict[str, Any]:
    """Merge duplicate-record L0 results so the canonical job keeps the strictest deterministic filter state and flags."""
    base = blank_l0()
    flags = sorted(
        {
            flag
            for record in records
            for flag in record.get("l0", {}).get("flags", [])
            if flag
        }
    )
    flag_details = [
        detail
        for detail in canonical_record.get("l0", {}).get("flag_details", [])
        if detail not in (None, "")
    ]
    results = {record.get("l0", {}).get("result") for record in records}
    if "FLAG" in results:
        result = "FLAG"
    elif "PASS" in results:
        result = "PASS"
    else:
        result = "FAIL"

    fail_reason = canonical_record.get("l0", {}).get("fail_reason")
    if result == "FAIL" and not fail_reason:
        fail_reason = next(
            (record.get("l0", {}).get("fail_reason") for record in records if record.get("l0", {}).get("fail_reason")),
            None,
        )

    merged = copy.deepcopy(base)
    merged.update(canonical_record.get("l0", {}))
    merged["result"] = result
    merged["flags"] = flags
    merged["flag_details"] = flag_details
    merged["fail_reason"] = fail_reason if result == "FAIL" else None
    return merged


def build_canonical_workset(filtered_batch: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Collapse filtered records into canonical jobs so Strategist, ranker, and reporting all operate on the same deduped workset."""
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for record in filtered_batch.get("records", []):
        key = normalized_job_key(record)
        grouped.setdefault(key, []).append(record)

    workset: List[Dict[str, Any]] = []
    for key, grouped_records in grouped.items():
        canonical_source = _select_canonical_record(grouped_records)
        canonical_record = copy.deepcopy(canonical_source)
        canonical_record["source_metadata"]["priority"] = any(
            grouped_record.get("source_metadata", {}).get("priority", False) for grouped_record in grouped_records
        )
        canonical_record["l0"] = _merge_l0(grouped_records, canonical_source)
        canonical_record["evaluation"] = blank_evaluation()

        alias_record_ids = sorted(
            [
                grouped_record.get("record_id")
                for grouped_record in grouped_records
                if grouped_record.get("record_id") != canonical_record.get("record_id")
            ]
        )
        workset.append(
            {
                "normalized_job_key": key,
                "canonical_record": canonical_record,
                "alias_record_ids": alias_record_ids,
                "member_record_ids": sorted([grouped_record.get("record_id") for grouped_record in grouped_records]),
            }
        )

    workset.sort(
        key=lambda item: (
            item["canonical_record"].get("source_metadata", {}).get("priority") is False,
            _timestamp_value(item["canonical_record"].get("source_metadata", {}).get("ingested_at")),
            item["canonical_record"].get("record_id", ""),
        )
    )
    return workset


def queue_counts(queue_payload: Dict[str, Any]) -> Dict[str, int]:
    """Summarize strategist queue progress once so CLI output and manifests report the same status counts."""
    counts = {"pending": 0, "in_progress": 0, "completed": 0, "invalid": 0}
    for entry in queue_payload.get("records", []):
        status = entry.get("status")
        if status in counts:
            counts[status] += 1
    return counts


def _compute_raw_score(evaluation: Dict[str, Any], rules_pack: Dict[str, Any]) -> float:
    """Apply the deterministic strategist weights so Python owns the final numeric score before any caps are applied."""
    weights = rules_pack["strategic_scoring"]["weights"]
    breakdown = evaluation.get("strategic_score_breakdown", {})
    raw_score = sum(_safe_float(breakdown.get(key)) * _safe_float(weight) for key, weight in weights.items())
    return round(raw_score, 4)


def _compute_caps(evaluation: Dict[str, Any], rules_pack: Dict[str, Any]) -> tuple[List[str], float]:
    """Translate structured cap signals into score ceilings so fatal gaps downgrade roles consistently across runs."""
    caps = rules_pack["strategic_scoring"]["hard_caps"]
    cap_signals = evaluation.get("cap_signals", {})
    applied: List[str] = []
    candidates: List[float] = []

    if cap_signals.get("missing_core_domain_production_experience"):
        applied.append("missing_core_domain_production_experience")
        candidates.append(_safe_float(caps["missing_core_domain_production_experience"], 1.0))
    if int(cap_signals.get("weighted_hard_gap_count", 0) or 0) >= 2:
        applied.append("weighted_hard_gap_count_gte_2")
        candidates.append(_safe_float(caps["weighted_hard_gap_count_gte_2"], 1.0))
    if cap_signals.get("missing_specific_years_requirement_with_zero_direct_evidence"):
        applied.append("missing_specific_years_requirement_with_zero_direct_evidence")
        candidates.append(_safe_float(caps["missing_specific_years_requirement_with_zero_direct_evidence"], 1.0))
    if _safe_float(evaluation.get("match_score")) < 0.65:
        applied.append("match_score_below_0_65")
        candidates.append(_safe_float(caps["match_score_below_0_65"], 1.0))

    return applied, min(candidates) if candidates else 1.0


def _downgrade_recommendation(value: Any) -> str | None:
    """Step a recommendation down one severity level so cap handling can conservatively soften evaluator optimism."""
    if value not in RECOMMENDATION_ORDER:
        return None
    index = RECOMMENDATION_ORDER.index(value)
    if index == 0:
        return value
    return RECOMMENDATION_ORDER[index - 1]


def _cap_recommendation(value: Any, maximum: str) -> str | None:
    """Clamp recommendations to a maximum severity so multiple deterministic guardrails can compose predictably."""
    if value not in RECOMMENDATION_ORDER or maximum not in RECOMMENDATION_ORDER:
        return value if value in RECOMMENDATION_ORDER else None
    value_index = RECOMMENDATION_ORDER.index(value)
    maximum_index = RECOMMENDATION_ORDER.index(maximum)
    return RECOMMENDATION_ORDER[min(value_index, maximum_index)]


def _apply_recommendation_guardrails(
    recommendation: Any,
    applied_caps: List[str],
    strategic_score: float,
    threshold: float,
) -> str | None:
    """Enforce deterministic post-evaluator recommendation rules so final apply guidance matches caps and shortlist policy."""
    normalized = recommendation if recommendation in RECOMMENDATION_ORDER else None
    if normalized is None:
        return recommendation if isinstance(recommendation, str) else None
    if applied_caps:
        normalized = _downgrade_recommendation(normalized)
    if any(cap in SEVERE_CAPS for cap in applied_caps):
        normalized = _cap_recommendation(normalized, "HOLD")
    if strategic_score < threshold:
        normalized = _cap_recommendation(normalized, "HOLD")
    return normalized


def materialize_evaluated_batch(
    filtered_batch: Dict[str, Any],
    evaluation_payloads: List[Dict[str, Any]],
    rules_pack: Dict[str, Any],
) -> Dict[str, Any]:
    """Merge validated evaluator payloads back into canonical jobs so ranking, caps, and reports share one evaluated truth."""
    workset = build_canonical_workset(filtered_batch)
    evaluation_index = {
        payload["canonical_record_id"]: payload.get("evaluation", {})
        for payload in evaluation_payloads
    }

    merged_records: List[Dict[str, Any]] = []
    rank_candidates: List[Dict[str, Any]] = []
    threshold = _safe_float(rules_pack["strategic_scoring"]["threshold_for_ranked_roles"])

    for item in workset:
        canonical_record = copy.deepcopy(item["canonical_record"])
        if canonical_record.get("l0", {}).get("result") in {"PASS", "FLAG"}:
            evaluation = blank_evaluation()
            evaluation.update(evaluation_index[canonical_record["record_id"]])
            evaluation["status"] = "evaluated"
            raw_score = _compute_raw_score(evaluation, rules_pack)
            applied_caps, cap_value = _compute_caps(evaluation, rules_pack)
            evaluation["raw_strategic_score"] = raw_score
            evaluation["applied_caps"] = applied_caps
            evaluation["strategic_score"] = round(min(raw_score, cap_value), 4)
            evaluation["apply_recommendation"] = _apply_recommendation_guardrails(
                evaluation.get("apply_recommendation"),
                applied_caps,
                evaluation["strategic_score"],
                threshold,
            )
            evaluation["rank"] = None
            canonical_record["evaluation"] = evaluation
            if evaluation["strategic_score"] >= threshold:
                rank_candidates.append(canonical_record)
        else:
            canonical_record["evaluation"] = blank_evaluation()
        merged_records.append(canonical_record)

    rank_candidates.sort(
        key=lambda record: (
            -_safe_float(record.get("evaluation", {}).get("strategic_score")),
            -_safe_float(record.get("evaluation", {}).get("match_score")),
            record.get("source_metadata", {}).get("priority") is False,
            -_timestamp_value(record.get("source_metadata", {}).get("ingested_at")),
            record.get("record_id", ""),
        )
    )
    rank_index = {record["record_id"]: position for position, record in enumerate(rank_candidates, start=1)}
    for record in merged_records:
        if record.get("record_id") in rank_index:
            record["evaluation"]["rank"] = rank_index[record["record_id"]]

    return make_batch(
        "evaluated_batch_v2",
        filtered_batch["run"]["date"],
        merged_records,
        filtered_batch["run"].get("source_files", []),
    )
