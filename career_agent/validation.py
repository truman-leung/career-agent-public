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

from typing import Any, Dict, List

from .contracts import SCHEMA_VERSION, blank_evaluation


ALLOWED_RECOMMENDATIONS = {"APPLY", "CONDITIONAL", "HOLD", "SKIP"}


def validate_canonical_batch(batch: Dict[str, Any], expected_type: str | None = None) -> List[str]:
    """Validate the shared batch contract [canonical batch] before downstream stages rely on it."""

    errors: List[str] = []
    if not isinstance(batch, dict):
        return ["Batch must be a JSON object."]
    if batch.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}.")
    if expected_type and batch.get("batch_type") != expected_type:
        errors.append(f"batch_type must be {expected_type}.")
    if not isinstance(batch.get("records"), list):
        errors.append("records must be an array.")
        return errors

    for index, record in enumerate(batch["records"]):
        if not isinstance(record, dict):
            errors.append(f"records[{index}] must be an object.")
            continue
        for key in ["record_id", "source_metadata", "job", "l0", "evaluation", "artifacts"]:
            if key not in record:
                errors.append(f"records[{index}] missing '{key}'.")
        artifacts = record.get("artifacts", {})
        if artifacts.get("identity") is not None and not isinstance(artifacts.get("identity"), dict):
            errors.append(f"records[{index}] artifacts.identity must be an object when present.")
        if artifacts.get("capture") is not None and not isinstance(artifacts.get("capture"), dict):
            errors.append(f"records[{index}] artifacts.capture must be an object when present.")
        if record.get("l0", {}).get("result") in {"PASS", "FLAG", "FAIL"} and record.get("evaluation", {}).get("status") == "evaluated":
            if record["evaluation"].get("match_score") is None:
                errors.append(f"records[{index}] evaluated record missing evaluation.match_score.")
            if record["evaluation"].get("rank") is not None and record["evaluation"].get("strategic_score") is None:
                errors.append(f"records[{index}] ranked candidate missing evaluation.strategic_score.")
    return errors


def validate_strategist_payload(payload: Dict[str, Any], expected_record_ids: List[str]) -> List[str]:
    """Validate legacy whole-batch Strategist responses before manual-import materialization."""

    errors: List[str] = []
    if not isinstance(payload, dict):
        return ["Strategist payload must be a JSON object."]
    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}.")
    if payload.get("batch_type") != "strategist_response_v2":
        errors.append("batch_type must be strategist_response_v2.")
    records = payload.get("records")
    if not isinstance(records, list):
        errors.append("records must be an array.")
        return errors

    seen_ids = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append(f"records[{index}] must be an object.")
            continue
        record_id = record.get("record_id")
        if not record_id:
            errors.append(f"records[{index}] missing record_id.")
            continue
        seen_ids.add(record_id)
        evaluation = record.get("evaluation")
        if not isinstance(evaluation, dict):
            errors.append(f"records[{index}] missing evaluation object.")
            continue
        merged = blank_evaluation()
        merged.update(evaluation)
        if merged.get("match_score") is None:
            errors.append(f"records[{index}] missing evaluation.match_score.")
        if merged.get("summary") is None:
            errors.append(f"records[{index}] missing evaluation.summary.")
        if merged.get("action_item") is None:
            errors.append(f"records[{index}] missing evaluation.action_item.")

    missing = sorted(set(expected_record_ids) - seen_ids)
    extra = sorted(seen_ids - set(expected_record_ids))
    if missing:
        errors.append(f"Strategist payload missing record_ids: {', '.join(missing)}")
    if extra:
        errors.append(f"Strategist payload contains unknown record_ids: {', '.join(extra)}")
    return errors


def validate_strategist_record_payload(
    payload: Dict[str, Any],
    canonical_record_id: str,
    normalized_job_key: str,
    alias_record_ids: List[str],
) -> List[str]:
    """Validate single-record Strategist responses [record payload] against their queued identity contract."""

    errors: List[str] = []
    if not isinstance(payload, dict):
        return ["Strategist record payload must be a JSON object."]
    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}.")
    if payload.get("batch_type") != "strategist_record_evaluation_v2":
        errors.append("batch_type must be strategist_record_evaluation_v2.")
    if payload.get("canonical_record_id") != canonical_record_id:
        errors.append("canonical_record_id does not match the expected queue entry.")
    if payload.get("normalized_job_key") != normalized_job_key:
        errors.append("normalized_job_key does not match the expected queue entry.")
    if list(payload.get("alias_record_ids") or []) != list(alias_record_ids):
        errors.append("alias_record_ids does not match the expected queue entry.")

    evaluation = payload.get("evaluation")
    if not isinstance(evaluation, dict):
        errors.append("evaluation must be an object.")
        return errors

    merged = blank_evaluation()
    merged.update(evaluation)
    for field in ["summary", "match_score", "action_item", "strategist_model", "evaluated_at"]:
        if merged.get(field) in (None, ""):
            errors.append(f"evaluation.{field} is required.")
    if evaluation.get("status") in (None, ""):
        errors.append("evaluation.status is required.")
    if merged.get("status") != "evaluated":
        errors.append("evaluation.status must be evaluated.")
    if merged.get("apply_recommendation") not in ALLOWED_RECOMMENDATIONS:
        errors.append("evaluation.apply_recommendation must be one of APPLY|CONDITIONAL|HOLD|SKIP.")

    if merged.get("rank") is not None:
        errors.append("evaluation.rank must not be supplied by the evaluator.")
    if merged.get("strategic_score") is not None:
        errors.append("evaluation.strategic_score must not be supplied by the evaluator.")
    if merged.get("raw_strategic_score") is not None:
        errors.append("evaluation.raw_strategic_score must not be supplied by the evaluator.")
    if merged.get("applied_caps"):
        errors.append("evaluation.applied_caps must not be supplied by the evaluator.")

    matched_competencies = merged.get("matched_competencies")
    if not isinstance(matched_competencies, list):
        errors.append("evaluation.matched_competencies must be an array.")
    else:
        if float(merged.get("match_score") or 0.0) > 0.0 and not matched_competencies:
            errors.append("evaluation.matched_competencies must include explicit evidence for any non-zero match_score.")
        for index, competency in enumerate(matched_competencies):
            if not isinstance(competency, dict):
                errors.append(f"evaluation.matched_competencies[{index}] must be an object.")
                continue
            if not competency.get("requirement"):
                errors.append(f"evaluation.matched_competencies[{index}].requirement is required.")
            if not competency.get("evidence"):
                errors.append(f"evaluation.matched_competencies[{index}].evidence is required.")
            score = competency.get("score")
            if not isinstance(score, (int, float)):
                errors.append(f"evaluation.matched_competencies[{index}].score must be numeric.")
                continue
            numeric = float(score)
            if numeric < 0.0 or numeric > 1.0:
                errors.append(f"evaluation.matched_competencies[{index}].score must be between 0.0 and 1.0.")
            if numeric > 0.0 and not competency.get("evidence"):
                errors.append(f"evaluation.matched_competencies[{index}] missing evidence for a positive claim.")
            if numeric < 1.0 and not competency.get("gap"):
                errors.append(f"evaluation.matched_competencies[{index}].gap is required for partial transfer claims.")

    breakdown = merged.get("strategic_score_breakdown")
    required_breakdowns = ["domain_fit", "comp_alignment", "career_trajectory", "win_probability"]
    if not isinstance(breakdown, dict):
        errors.append("evaluation.strategic_score_breakdown must be an object.")
    else:
        for key in required_breakdowns:
            value = breakdown.get(key)
            if not isinstance(value, (int, float)):
                errors.append(f"evaluation.strategic_score_breakdown.{key} must be numeric.")
                continue
            numeric = float(value)
            if numeric < 0.0 or numeric > 1.0:
                errors.append(f"evaluation.strategic_score_breakdown.{key} must be between 0.0 and 1.0.")
            if round(numeric, 2) != numeric:
                errors.append(f"evaluation.strategic_score_breakdown.{key} must use at most 2 decimals.")
        win_probability = breakdown.get("win_probability")
        if isinstance(win_probability, (int, float)):
            if float(win_probability) > float(merged.get("match_score") or 0.0) + 0.15:
                errors.append("evaluation.strategic_score_breakdown.win_probability is too optimistic relative to match_score.")

    if evaluation.get("cap_signals") is None:
        errors.append("evaluation.cap_signals is required.")
    cap_signals = merged.get("cap_signals")
    if not isinstance(cap_signals, dict):
        errors.append("evaluation.cap_signals must be an object.")
    else:
        bool_fields = [
            "missing_core_domain_production_experience",
            "missing_specific_years_requirement_with_zero_direct_evidence",
        ]
        for key in bool_fields:
            if not isinstance(cap_signals.get(key), bool):
                errors.append(f"evaluation.cap_signals.{key} must be a boolean.")
        hard_gap_count = cap_signals.get("weighted_hard_gap_count")
        if not isinstance(hard_gap_count, int) or hard_gap_count < 0:
            errors.append("evaluation.cap_signals.weighted_hard_gap_count must be a non-negative integer.")
        has_cap_signal = bool(
            cap_signals.get("missing_core_domain_production_experience")
            or cap_signals.get("missing_specific_years_requirement_with_zero_direct_evidence")
            or (isinstance(hard_gap_count, int) and hard_gap_count >= 2)
        )
        if has_cap_signal and merged.get("apply_recommendation") == "APPLY":
            errors.append("evaluation.apply_recommendation must not be APPLY when cap_signals indicate fatal gaps.")
        win_probability = None
        if isinstance(breakdown, dict):
            win_probability = breakdown.get("win_probability")
        if isinstance(win_probability, (int, float)):
            if cap_signals.get("missing_core_domain_production_experience") and float(win_probability) > 0.35:
                errors.append("evaluation.strategic_score_breakdown.win_probability must stay low when core production domain evidence is missing.")
            if isinstance(hard_gap_count, int) and hard_gap_count >= 2 and float(win_probability) > 0.35:
                errors.append("evaluation.strategic_score_breakdown.win_probability must stay low when two or more weighted hard gaps are present.")
            if cap_signals.get("missing_specific_years_requirement_with_zero_direct_evidence") and float(win_probability) > 0.30:
                errors.append("evaluation.strategic_score_breakdown.win_probability must stay very low when a specific years requirement is unmet with zero direct evidence.")
    return errors
