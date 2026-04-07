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
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .curator_context import build_search_benchmark_context
from .local_curator import DEFAULT_GEMMA_STEP_BENCHMARK_CAPS, run_local_curator
from .profiles import resolve_profile_output_dir


REQUIRED_BENCHMARK_PLATFORMS = ("linkedin", "workday", "greenhouse", "lever", "ashby")
REQUIRED_SEARCH_BENCHMARK_PLATFORMS = ("linkedin_search", "indeed_search")


def parse_benchmark_targets(targets: Iterable[str]) -> List[Dict[str, str]]:
    """Check and normalize benchmark targets [target list] so each sweep covers the required direct-detail platforms."""

    parsed: List[Dict[str, str]] = []
    seen: set[str] = set()
    for raw in targets:
        platform, sep, url = str(raw).partition("=")
        platform = platform.strip().casefold()
        url = url.strip()
        if sep != "=" or not platform or not url:
            raise ValueError(f"Invalid --target value: {raw!r}. Use platform=url.")
        if platform not in REQUIRED_BENCHMARK_PLATFORMS:
            raise ValueError(f"Unsupported benchmark platform: {platform}. Expected one of {', '.join(REQUIRED_BENCHMARK_PLATFORMS)}.")
        if platform in seen:
            raise ValueError(f"Duplicate benchmark platform: {platform}.")
        seen.add(platform)
        parsed.append({"platform": platform, "url": url})
    missing = [platform for platform in REQUIRED_BENCHMARK_PLATFORMS if platform not in seen]
    if missing:
        raise ValueError(f"Missing benchmark targets for: {', '.join(missing)}.")
    parsed.sort(key=lambda item: REQUIRED_BENCHMARK_PLATFORMS.index(item["platform"]))
    return parsed


def parse_search_benchmark_targets(targets: Iterable[str]) -> List[Dict[str, str]]:
    """Check and normalize search benchmark targets [target list] while keeping the standard platform order."""

    parsed: List[Dict[str, str]] = []
    seen: set[str] = set()
    for raw in targets:
        platform, sep, url = str(raw).partition("=")
        platform = platform.strip().casefold()
        url = url.strip()
        if sep != "=" or not platform or not url:
            raise ValueError(f"Invalid --target value: {raw!r}. Use platform=url.")
        if platform not in REQUIRED_SEARCH_BENCHMARK_PLATFORMS:
            raise ValueError(
                f"Unsupported search benchmark platform: {platform}. Expected one of {', '.join(REQUIRED_SEARCH_BENCHMARK_PLATFORMS)}."
            )
        if platform in seen:
            raise ValueError(f"Duplicate search benchmark platform: {platform}.")
        seen.add(platform)
        parsed.append({"platform": platform, "url": url})
    if not parsed:
        raise ValueError(
            f"Missing search benchmark targets. Expected one or more of {', '.join(REQUIRED_SEARCH_BENCHMARK_PLATFORMS)}."
        )
    parsed.sort(key=lambda item: REQUIRED_SEARCH_BENCHMARK_PLATFORMS.index(item["platform"]))
    return parsed


def curator_step_benchmark_path(config: Dict[str, Any], run_date: str) -> Path:
    """Return the standard file path [summary path] for direct-detail benchmark results."""

    return resolve_profile_output_dir(config, "logs_dir") / f"{run_date}_curator_step_benchmark.json"


def curator_search_step_benchmark_path(config: Dict[str, Any], run_date: str) -> Path:
    """Return the standard file path [summary path] for search benchmark results."""

    return resolve_profile_output_dir(config, "logs_dir") / f"{run_date}_curator_search_step_benchmark.json"


def _step_caps(values: Iterable[int] | None) -> List[int]:
    """Clean the requested planner step limits [step caps] so comparisons stay ordered and deduplicated."""

    caps = [int(value) for value in (values or DEFAULT_GEMMA_STEP_BENCHMARK_CAPS)]
    return sorted({cap for cap in caps if cap > 0})


def _result_summary(platform: str, step_cap: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten one detail benchmark run into the shared operator summary shape [summary row]."""

    packet = (payload.get("packets") or [{}])[0]
    metrics = dict(packet.get("metrics") or {})
    captures = list(packet.get("captures") or [])
    capture = captures[0] if captures else {}
    quality = dict(metrics.get("extraction_quality") or {})
    return {
        "platform": platform,
        "packet_type": str(packet.get("packet_type") or ""),
        "step_cap": step_cap,
        "status": packet.get("status"),
        "blocked_reason": packet.get("reason"),
        "browser_backend": str(metrics.get("browser_backend") or ""),
        "browser_backend_primary": str(metrics.get("browser_backend_primary") or ""),
        "browser_backend_final": str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
        "browser_backend_fallback_used": bool(metrics.get("browser_backend_fallback_used")),
        "browser_backend_fallback_attempts": int(metrics.get("browser_backend_fallback_attempts", 0) or 0),
        "browser_backend_fallback_reason": str(metrics.get("browser_backend_fallback_reason") or ""),
        "browser_backend_fallback_skipped_reason": str(metrics.get("browser_backend_fallback_skipped_reason") or ""),
        "mcp_contention_retry_attempted": bool(metrics.get("mcp_contention_retry_attempted")),
        "mcp_contention_retry_count": int(metrics.get("mcp_contention_retry_count", 0) or 0),
        "mcp_cooldown_started": bool(metrics.get("mcp_cooldown_started")),
        "mcp_cooldown_bypassed_primary": bool(metrics.get("mcp_cooldown_bypassed_primary")),
        "browserless_promoted_early": bool(metrics.get("browserless_promoted_early")),
        "auth_required": bool(metrics.get("auth_required")),
        "auth_detected": bool(metrics.get("auth_detected")),
        "auth_blocked": bool(metrics.get("auth_blocked")),
        "auth_block_reason": str(metrics.get("auth_block_reason") or ""),
        "bot_detection_detected": bool(metrics.get("bot_detection_detected")),
        "bot_detection_reason": str(metrics.get("bot_detection_reason") or ""),
        "bot_detection_signals": list(metrics.get("bot_detection_signals") or []),
        "search_recovery_used": bool(metrics.get("search_recovery_used")),
        "search_recovery_attempts": int(metrics.get("search_recovery_attempts", 0) or 0),
        "search_recovery_queries": list(metrics.get("search_recovery_queries") or []),
        "search_recovery_success": bool(metrics.get("search_recovery_success")),
        "planner_attempted": bool(metrics.get("planner_attempted")),
        "gemma_invoked": bool(metrics.get("planner_invoked")),
        "planner_failure_reason": str(metrics.get("planner_failure_reason") or ""),
        "planner_steps_used": int(metrics.get("planner_steps", 0) or 0),
        "planner_stop_reason": metrics.get("planner_stop_reason"),
        "llm_input_tokens": int(metrics.get("llm_input_tokens", 0) or 0),
        "llm_output_tokens": int(metrics.get("llm_output_tokens", 0) or 0),
        "llm_usage_available": bool(metrics.get("llm_usage_available")),
        "llm_usage_source": str(metrics.get("llm_usage_source") or ""),
        "llm_prompt_eval_duration": int(metrics.get("llm_prompt_eval_duration", 0) or 0),
        "llm_eval_duration": int(metrics.get("llm_eval_duration", 0) or 0),
        "llm_load_duration": int(metrics.get("llm_load_duration", 0) or 0),
        "llm_total_duration": int(metrics.get("llm_total_duration", 0) or 0),
        "llm_debug_capture_enabled": bool(metrics.get("llm_debug_capture_enabled")),
        "llm_debug_capture_path": str(metrics.get("llm_debug_capture_path") or ""),
        "llm_debug_capture_recorded": bool(metrics.get("llm_debug_capture_recorded")),
        "wall_seconds": float(metrics.get("wall_seconds", 0.0) or 0.0),
        "peak_memory_mb": float(metrics.get("peak_memory_mb", 0.0) or 0.0),
        "deterministic_failure_reasons": list(metrics.get("deterministic_failure_reasons") or []),
        "title": capture.get("title"),
        "company": capture.get("company"),
        "location": capture.get("location"),
        "description_chars": int(quality.get("description_chars", 0) or 0),
        "description_valid": bool(quality.get("valid")),
        "boilerplate_tail_detected": bool(quality.get("boilerplate_tail_detected")),
        "warnings": list(quality.get("warnings") or []),
        "errors": list(quality.get("errors") or []),
        "listing_urls_discovered": int(metrics.get("listing_urls_discovered", 0) or 0),
        "listing_urls_filtered": int(metrics.get("listing_urls_filtered", 0) or 0),
        "listing_collection_mode_last": str(metrics.get("listing_collection_mode_last") or ""),
        "listing_filter_reason_counts": dict(metrics.get("listing_filter_reason_counts") or {}),
        "listing_urls_skipped_relevance": int(metrics.get("listing_urls_skipped_relevance", 0) or 0),
        "listing_relevance_reason_counts": dict(metrics.get("listing_relevance_reason_counts") or {}),
        "listing_relevance_decisions": [dict(item) for item in metrics.get("listing_relevance_decisions", []) if isinstance(item, dict)],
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
        "ats_tenant_incompatibility_log_ref": str(metrics.get("ats_tenant_incompatibility_log_ref") or ""),
        "discovery_last_invalid_reason": str(metrics.get("discovery_last_invalid_reason") or ""),
        "trace_path": payload.get("trace_path"),
        "packet_trace_path": payload.get("packet_trace_path"),
    }


def _search_result_summaries(step_cap: int, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten search benchmark packets into the shared summary-row format [summary rows]."""

    rows: List[Dict[str, Any]] = []
    for packet in payload.get("packets") or []:
        metrics = dict(packet.get("metrics") or {})
        captures = list(packet.get("captures") or [])
        capture = captures[0] if captures else {}
        quality = dict(metrics.get("extraction_quality") or {})
        rows.append(
            {
                "platform": str(packet.get("packet_type") or ""),
                "packet_type": str(packet.get("packet_type") or ""),
                "step_cap": step_cap,
                "status": packet.get("status"),
                "blocked_reason": packet.get("reason"),
                "browser_backend": str(metrics.get("browser_backend") or ""),
                "browser_backend_primary": str(metrics.get("browser_backend_primary") or ""),
                "browser_backend_final": str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
                "browser_backend_fallback_used": bool(metrics.get("browser_backend_fallback_used")),
                "browser_backend_fallback_attempts": int(metrics.get("browser_backend_fallback_attempts", 0) or 0),
                "browser_backend_fallback_reason": str(metrics.get("browser_backend_fallback_reason") or ""),
                "browser_backend_fallback_skipped_reason": str(metrics.get("browser_backend_fallback_skipped_reason") or ""),
                "mcp_contention_retry_attempted": bool(metrics.get("mcp_contention_retry_attempted")),
                "mcp_contention_retry_count": int(metrics.get("mcp_contention_retry_count", 0) or 0),
                "mcp_cooldown_started": bool(metrics.get("mcp_cooldown_started")),
                "mcp_cooldown_bypassed_primary": bool(metrics.get("mcp_cooldown_bypassed_primary")),
                "browserless_promoted_early": bool(metrics.get("browserless_promoted_early")),
                "auth_required": bool(metrics.get("auth_required")),
                "auth_detected": bool(metrics.get("auth_detected")),
                "auth_blocked": bool(metrics.get("auth_blocked")),
                "auth_block_reason": str(metrics.get("auth_block_reason") or ""),
                "bot_detection_detected": bool(metrics.get("bot_detection_detected")),
                "bot_detection_reason": str(metrics.get("bot_detection_reason") or ""),
                "bot_detection_signals": list(metrics.get("bot_detection_signals") or []),
                "search_recovery_used": bool(metrics.get("search_recovery_used")),
                "search_recovery_attempts": int(metrics.get("search_recovery_attempts", 0) or 0),
                "search_recovery_queries": list(metrics.get("search_recovery_queries") or []),
                "search_recovery_success": bool(metrics.get("search_recovery_success")),
                "planner_attempted": bool(metrics.get("planner_attempted")),
                "gemma_invoked": bool(metrics.get("planner_invoked")),
                "planner_failure_reason": str(metrics.get("planner_failure_reason") or ""),
                "planner_steps_used": int(metrics.get("planner_steps", 0) or 0),
                "planner_stop_reason": metrics.get("planner_stop_reason"),
                "llm_input_tokens": int(metrics.get("llm_input_tokens", 0) or 0),
                "llm_output_tokens": int(metrics.get("llm_output_tokens", 0) or 0),
                "llm_usage_available": bool(metrics.get("llm_usage_available")),
                "llm_usage_source": str(metrics.get("llm_usage_source") or ""),
                "llm_prompt_eval_duration": int(metrics.get("llm_prompt_eval_duration", 0) or 0),
                "llm_eval_duration": int(metrics.get("llm_eval_duration", 0) or 0),
                "llm_load_duration": int(metrics.get("llm_load_duration", 0) or 0),
                "llm_total_duration": int(metrics.get("llm_total_duration", 0) or 0),
                "llm_debug_capture_enabled": bool(metrics.get("llm_debug_capture_enabled")),
                "llm_debug_capture_path": str(metrics.get("llm_debug_capture_path") or ""),
                "llm_debug_capture_recorded": bool(metrics.get("llm_debug_capture_recorded")),
                "wall_seconds": float(metrics.get("wall_seconds", 0.0) or 0.0),
                "peak_memory_mb": float(metrics.get("peak_memory_mb", 0.0) or 0.0),
                "deterministic_failure_reasons": list(metrics.get("deterministic_failure_reasons") or []),
                "title": capture.get("title"),
                "company": capture.get("company"),
                "location": capture.get("location"),
                "description_chars": int(quality.get("description_chars", 0) or 0),
                "description_valid": bool(quality.get("valid")),
                "boilerplate_tail_detected": bool(quality.get("boilerplate_tail_detected")),
                "warnings": list(quality.get("warnings") or []),
                "errors": list(quality.get("errors") or []),
                "trace_path": payload.get("trace_path"),
                "packet_trace_path": payload.get("packet_trace_path"),
                "listing_urls_discovered": int(metrics.get("listing_urls_discovered", 0) or 0),
                "listing_urls_filtered": int(metrics.get("listing_urls_filtered", 0) or 0),
                "listing_collection_mode_last": str(metrics.get("listing_collection_mode_last") or ""),
                "listing_filter_reason_counts": dict(metrics.get("listing_filter_reason_counts") or {}),
                "listing_urls_skipped_relevance": int(metrics.get("listing_urls_skipped_relevance", 0) or 0),
                "listing_relevance_reason_counts": dict(metrics.get("listing_relevance_reason_counts") or {}),
                "discovery_last_invalid_reason": str(metrics.get("discovery_last_invalid_reason") or ""),
                "listing_relevance_decisions": [
                    dict(item) for item in metrics.get("listing_relevance_decisions", []) if isinstance(item, dict)
                ],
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
                "ats_tenant_incompatibility_log_ref": str(metrics.get("ats_tenant_incompatibility_log_ref") or ""),
                "listing_urls_attempted": int(metrics.get("listing_urls_attempted", 0) or 0),
                "first_valid_capture_index": int(metrics.get("first_valid_capture_index", 0) or 0),
                "search_to_detail_success": bool(metrics.get("search_to_detail_success")),
                "search_packet_type": str(metrics.get("search_packet_type") or packet.get("packet_type") or ""),
            }
        )
    return rows


def _aggregates_by_cap(rows: List[Dict[str, Any]], step_caps: List[int]) -> Dict[int, Dict[str, Any]]:
    """Group benchmark rows by planner limit [step cap] so operators can compare success and cost."""

    aggregates: Dict[int, Dict[str, Any]] = {}
    for cap in step_caps:
        cap_rows = [row for row in rows if int(row.get("step_cap", 0) or 0) == cap]
        successes = [row for row in cap_rows if row.get("status") == "completed" and row.get("description_valid")]
        total_runtime = sum(float(row.get("wall_seconds", 0.0) or 0.0) for row in cap_rows)
        token_rows = [row for row in cap_rows if row.get("llm_usage_available")]
        total_tokens = sum(
            int(row.get("llm_input_tokens", 0) or 0) + int(row.get("llm_output_tokens", 0) or 0)
            for row in token_rows
        )
        aggregates[cap] = {
            "runs": len(cap_rows),
            "success_count": len(successes),
            "success_rate": round((len(successes) / len(cap_rows)), 3) if cap_rows else 0.0,
            "avg_runtime_seconds": round(total_runtime / len(cap_rows), 2) if cap_rows else 0.0,
            "avg_total_tokens": round(total_tokens / len(token_rows), 2) if token_rows else 0.0,
            "token_coverage_count": len(token_rows),
            "token_coverage_rate": round((len(token_rows) / len(cap_rows)), 3) if cap_rows else 0.0,
            "fallback_count": sum(1 for row in cap_rows if row.get("browser_backend_fallback_used")),
            "bot_detection_count": sum(1 for row in cap_rows if row.get("bot_detection_detected")),
            "search_recovery_count": sum(1 for row in cap_rows if row.get("search_recovery_used")),
        }
    return aggregates


def _recommended_cap(aggregates: Dict[int, Dict[str, Any]], step_caps: List[int]) -> int | None:
    """Pick the cheapest planner limit [recommended cap] that stays close to the best observed success."""

    if not aggregates:
        return None
    best_success = max(int(aggregates.get(cap, {}).get("success_count", 0) or 0) for cap in step_caps)
    success_threshold = max(0, best_success - 1)
    eligible_caps = [cap for cap in sorted(step_caps) if int(aggregates.get(cap, {}).get("success_count", 0) or 0) >= success_threshold]
    if not eligible_caps:
        eligible_caps = sorted(step_caps)
    return eligible_caps[0] if eligible_caps else None


def benchmark_curator_step_caps(
    config: Dict[str, Any],
    run_date: str,
    *,
    targets: Iterable[str],
    step_caps: Iterable[int] | None = None,
) -> Dict[str, Any]:
    """Run the direct-detail benchmark sweep [benchmark run] and save its comparison summary."""

    parsed_targets = parse_benchmark_targets(targets)
    caps = _step_caps(step_caps)
    rows: List[Dict[str, Any]] = []

    for cap in caps:
        benchmark_config = copy.deepcopy(config)
        benchmark_config.setdefault("scraper", {})
        benchmark_config.setdefault("browser", {})
        benchmark_config["browser"]["playwright_mcp_runtime_scope"] = "per_packet"
        benchmark_config["scraper"]["gemma_planner_max_steps"] = cap
        for target in parsed_targets:
            payload = run_local_curator(
                benchmark_config,
                run_date,
                mode="manual",
                sources="all",
                timeframe="day",
                url=target["url"],
                persist_results=False,
                trace_label="benchmark",
            )
            rows.append(_result_summary(target["platform"], cap, payload))

    aggregates = _aggregates_by_cap(rows, caps)
    summary = {
        "run_date": run_date,
        "step_caps": caps,
        "targets": parsed_targets,
        "results": rows,
        "aggregates_by_cap": aggregates,
        "recommended_step_cap": _recommended_cap(aggregates, caps),
    }
    path = curator_step_benchmark_path(config, run_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"summary_path": path, "recommended_step_cap": summary["recommended_step_cap"]}


def benchmark_curator_search_step_caps(
    config: Dict[str, Any],
    run_date: str,
    *,
    targets: Iterable[str],
    step_caps: Iterable[int] | None = None,
    max_listing_candidates: int = 3,
) -> Dict[str, Any]:
    """Run the search-to-detail benchmark sweep [benchmark run] and save its comparison summary."""

    parsed_targets = parse_search_benchmark_targets(targets)
    caps = _step_caps(step_caps)
    rows: List[Dict[str, Any]] = []

    for cap in caps:
        benchmark_config = copy.deepcopy(config)
        benchmark_config.setdefault("scraper", {})
        benchmark_config.setdefault("browser", {})
        benchmark_config["browser"]["playwright_mcp_runtime_scope"] = "per_packet"
        benchmark_config["scraper"]["gemma_planner_max_steps"] = cap
        context = build_search_benchmark_context(
            benchmark_config,
            run_date,
            targets=parsed_targets,
            max_listing_candidates=max_listing_candidates,
        )
        payload = run_local_curator(
            benchmark_config,
            run_date,
            mode="scheduled",
            sources="linkedin",
            timeframe="day",
            persist_results=False,
            trace_label="benchmark-search",
            context_override=context,
            context_label="benchmark-search",
        )
        rows.extend(_search_result_summaries(cap, payload))

    aggregates = _aggregates_by_cap(rows, caps)
    summary = {
        "run_date": run_date,
        "step_caps": caps,
        "targets": parsed_targets,
        "max_listing_candidates": max_listing_candidates,
        "results": rows,
        "aggregates_by_cap": aggregates,
        "recommended_step_cap": _recommended_cap(aggregates, caps),
    }
    path = curator_search_step_benchmark_path(config, run_date)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"summary_path": path, "recommended_step_cap": summary["recommended_step_cap"]}
