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
"""Internal Curator trace and metric helpers."""

from __future__ import annotations

import json
import re
import resource
from pathlib import Path
from typing import Any, Dict, Iterable, List
from urllib.parse import urlparse

from ..local_curator_helpers import _current_app_git_sha, _hostname_for_url, _normalize_text, _sanitize_trace_label
from ..local_curator_models import GemmaInvocationTrace, PacketRunTrace, _model_dump
from ..profiles import resolve_profile_output_dir

def _empty_metrics() -> Dict[str, Any]:
    return {
        "git_sha": _current_app_git_sha(),
        "packet_result_class": "",
        "planner_attempted": False,
        "planner_invoked": False,
        "planner_failure_reason": "",
        "planner_steps": 0,
        "action_count": 0,
        "deterministic_failure_reasons": [],
        "planner_stop_reason": "",
        "planner_actions": [],
        "planner_candidate_actions": [],
        "planner_action_rationale": "",
        "planner_surface_belief": "",
        "planner_missed_opportunity_flags": [],
        "planner_stop_reason_detail": "",
        "planner_blocked_action_reason": "",
        "planner_target_kind": "",
        "planner_repeated_target_count": 0,
        "planner_visible_evidence_summary": {},
        "planner_phase_timings_ms": {},
        "planner_llm_calls": [],
        "planner_multimodal_attempted": False,
        "planner_multimodal_used": False,
        "planner_multimodal_backend_supported": False,
        "planner_visual_snapshot_count": 0,
        "planner_visual_fallback_reason": "",
        "selected_targets": [],
        "llm_input_tokens": 0,
        "llm_output_tokens": 0,
        "llm_usage_available": False,
        "llm_usage_source": "",
        "llm_usage_estimated": False,
        "llm_prompt_eval_duration": 0,
        "llm_eval_duration": 0,
        "llm_load_duration": 0,
        "llm_total_duration": 0,
        "llm_debug_capture_enabled": False,
        "llm_debug_capture_path": "",
        "llm_debug_capture_recorded": False,
        "wall_seconds": 0.0,
        "peak_memory_mb": 0.0,
        "extraction_quality": {},
        "listing_urls_discovered": 0,
        "listing_urls_filtered": 0,
        "listing_filter_reason_counts": {},
        "listing_discovery_rounds": 0,
        "listing_candidate_budget_initial": 0,
        "listing_candidate_budget_final": 0,
        "listing_urls_discovered_total": 0,
        "listing_urls_seen_total": 0,
        "listing_discovery_expanded": False,
        "listing_discovery_stop_reason": "",
        "listing_collection_mode_last": "",
        "ats_router_stage": "",
        "ats_router_strategy": "",
        "ats_router_platform": "",
        "ats_router_match_reason": "",
        "ats_router_target_url": "",
        "ats_router_probe_failure_reason": "",
        "frontend_provider": "",
        "frontend_provider_match_stage": "",
        "frontend_provider_confidence": 0.0,
        "frontend_provider_strategy": "",
        "slug": "",
        "slug_source": "",
        "slug_normalized": "",
        "direct_api_pivot_attempted": False,
        "direct_api_pivot_used": False,
        "direct_api_pivot_protocol": "",
        "direct_job_link_ats_attempted": False,
        "direct_job_link_ats_used": False,
        "direct_job_link_ats_platform": "",
        "network_detection_attempted": False,
        "network_detection_used": False,
        "career_page_early_planner_escalation": False,
        "career_page_early_planner_reason": "",
        "vanity_ats_inference_attempted": False,
        "vanity_ats_inference_stage": "",
        "vanity_ats_inference_platform": "",
        "vanity_ats_inference_used": False,
        "vanity_ats_inference_failure_reason": "",
        "ats_cache_lookup_attempted": False,
        "ats_cache_hit": False,
        "ats_cache_platform": "",
        "ats_cache_used_for_pivot": False,
        "ats_cache_conflict_detected": False,
        "ats_cache_refreshed": False,
        "first_job_ats_pivot_attempted": False,
        "first_job_ats_pivot_used": False,
        "first_job_ats_pivot_platform": "",
        "first_job_ats_pivot_source_url": "",
        "first_job_ats_pivot_failure_reason": "",
        "post_route_ats_pivot_reason": "",
        "recovered_ats_target": "",
        "recovered_ats_platform": "",
        "workday_api_fetch_attempted": False,
        "workday_api_fetch_succeeded": False,
        "workday_api_fetch_failed": False,
        "ats_api_session_bootstrap_succeeded": False,
        "workday_api_block_reason": "",
        "workday_api_jobs_found": 0,
        "workday_api_query": "",
        "workday_api_pages_fetched": 0,
        "workday_api_fallback_to_browser": False,
        "ats_api_response_snapshot_persisted": False,
        "ats_api_response_snapshot_bytes": 0,
        "ats_api_response_snapshot_truncated": False,
        "detail_fetch_attempted": 0,
        "detail_fetch_succeeded": 0,
        "detail_fetch_failed": 0,
        "detail_enrichment_budget_exhausted": False,
        "detail_surface_provider": "",
        "detail_fallback_mode": "",
        "detail_fallback_guard_triggered": False,
        "detail_fallback_terminal_reason": "",
        "detail_fallback_content_seeded": False,
        "detail_fallback_extraction_strategy": "",
        "detail_planner_allowed": False,
        "detail_planner_invoked": False,
        "detail_planner_stop_reason": "",
        "detail_planner_shadow_dom_checked": False,
        "detail_planner_shadow_dom_detected": False,
        "detail_salvage_attempted": False,
        "detail_salvage_used": False,
        "detail_salvage_source": "",
        "detail_navigation_targets_exhausted": [],
        "detail_fallback_description_ready": False,
        "detail_fallback_degraded_reason": "",
        "detail_fallback_page_loaded_but_content_missing": False,
        "workday_detail_browser_fallback_used": False,
        "workday_detail_planner_bypassed": False,
        "routed_surface_unused_matched_actions": [],
        "zero_candidate_route_recovery_attempted": False,
        "zero_candidate_route_recovery_used": False,
        "zero_candidate_route_recovery_outcome": "",
        "zero_candidate_route_recovery_strategy": "",
        "browserless_runtime_unhealthy_count": 0,
        "playwright_mcp_runtime_unhealthy_count": 0,
        "validated_captures": 0,
        "duplicate_skips": 0,
        "duplicates_skipped_pre_detail": 0,
        "discovery_planner_attempted": False,
        "discovery_planner_invoked": False,
        "discovery_planner_steps": 0,
        "discovery_planner_actions": [],
        "discovery_planner_candidate_actions": [],
        "discovery_planner_action_rationale": "",
        "discovery_planner_surface_belief": "",
        "discovery_planner_query_variants_tried": [],
        "discovery_planner_missed_opportunity_flags": [],
        "discovery_visible_filter_groups": [],
        "discovery_visible_evidence_summary": {},
        "discovery_planner_stop_reason_detail": "",
        "discovery_filter_match_quality": [],
        "discovery_candidate_rejection_breakdown_pre_llm": {},
        "discovery_phase_timings_ms": {},
        "discovery_planner_llm_calls": [],
        "discovery_planner_multimodal_attempted": False,
        "discovery_planner_multimodal_used": False,
        "discovery_planner_multimodal_backend_supported": False,
        "discovery_planner_visual_snapshot_count": 0,
        "discovery_planner_visual_fallback_reason": "",
        "routed_surface_escalated_to_discovery_planner": False,
        "routed_surface_escalation_reason": "",
        "routed_surface_state": "",
        "routed_surface_planner_eligible": False,
        "routed_surface_planner_trigger": "",
        "discovery_preflight_cycles": 0,
        "discovery_preflight_steps": 0,
        "discovery_preflight_replanned": False,
        "discovery_preflight_reveal_clicks": 0,
        "discovery_preflight_scrolls": 0,
        "discovery_replan_attempted": False,
        "discovery_replan_trigger_reason": "",
        "discovery_replan_planner_bypassed": False,
        "discovery_replan_selected_action": "",
        "discovery_recovery_shortcut_used": False,
        "discovery_recovery_shortcut_reason": "",
        "discovery_recovery_shortcut_action": "",
        "discovery_filter_actions_attempted": 0,
        "discovery_filter_actions_effective": 0,
        "discovery_last_filter_type": "",
        "discovery_last_filter_value": "",
        "discovery_actions_attempted": 0,
        "discovery_actions_effective": 0,
        "discovery_actions_ineffective": 0,
        "discovery_actions_invalid": 0,
        "discovery_action_outcome": "",
        "discovery_last_invalid_reason": "",
        "discovery_surface_changed": False,
        "discovery_decision_overridden": False,
        "discovery_override_reason": "",
        "discovery_candidate_title_overlap": 1.0,
        "discovery_search_submission_method": "",
        "discovery_search_queries": [],
        "discovery_last_search_query": "",
        "discovery_collection_mode": "global_fallback",
        "discovery_ineffective_searches": 0,
        "failed_discovery_actions": [],
        "listing_urls_skipped_relevance": 0,
        "listing_urls_skipped_location": 0,
        "listing_location_reason_counts": {},
        "listing_relevance_reason_counts": {},
        "listing_relevance_decisions": [],
        "manual_validation_evidence_summary": {},
        "manual_validation_query_observations": [],
        "manual_validation_link_samples": [],
        "manual_validation_action_samples": [],
        "manual_validation_stagnation_samples": [],
        "manual_validation_selected_listing": {},
        "manual_validation_detail_signals": {},
        "manual_validation_salvage_attempts": [],
        "final_evidence_persisted": False,
        "final_evidence_manifest_path": "",
        "final_evidence_html_path": "",
        "final_evidence_text_path": "",
        "final_evidence_ref_hash": "",
        "final_evidence_capture_reason": "",
        "final_evidence_url": "",
        "final_evidence_title": "",
        "final_evidence_log_path": "",
        "final_evidence_log_line": 0,
        "final_evidence_log_ref": "",
        "final_evidence_confirmation_attempted": False,
        "final_evidence_confirmation_verdict": "",
        "final_evidence_confirmation_agrees": False,
        "final_evidence_confirmation_contradiction": False,
        "final_evidence_confirmation_recommended_action": "",
        "final_evidence_confirmation_reason": "",
        "final_evidence_confirmation_confidence": 0.0,
        "final_evidence_confirmation_log_path": "",
        "final_evidence_confirmation_log_line": 0,
        "final_evidence_confirmation_log_ref": "",
        "final_snapshot_persisted": False,
        "final_snapshot_path": "",
        "final_snapshot_ref_hash": "",
        "final_snapshot_capture_reason": "",
        "final_snapshot_url": "",
        "final_snapshot_title": "",
        "final_snapshot_log_path": "",
        "final_snapshot_log_line": 0,
        "final_snapshot_log_ref": "",
        "listing_urls_attempted": 0,
        "first_valid_capture_index": 0,
        "search_to_detail_success": False,
        "search_packet_type": "",
        "browser_backend": "",
        "browser_backend_primary": "",
        "browser_backend_final": "",
        "browser_backend_fallback_used": False,
        "browser_backend_fallback_attempts": 0,
        "browser_backend_fallback_reason": "",
        "mcp_contention_retry_attempted": False,
        "mcp_contention_retry_count": 0,
        "mcp_cooldown_started": False,
        "mcp_cooldown_bypassed_primary": False,
        "browserless_promoted_early": False,
        "auth_required": False,
        "auth_detected": False,
        "auth_blocked": False,
        "auth_block_reason": "",
        "auth_surface_detected": False,
        "auth_surface_reason": "",
        "surface_classification_confidence": 0.0,
        "surface_classification_reason": "",
        "bot_detection_detected": False,
        "bot_detection_reason": "",
        "bot_detection_signals": [],
        "provider_unavailable_detected": False,
        "provider_unavailable_reason": "",
        "provider_unavailable_url": "",
        "provider_unavailable_recovery_attempted": False,
        "provider_unavailable_recovery_outcome": "",
        "provider_unavailable_recovery_selected_url": "",
        "provider_unavailable_original_target_url": "",
        "ats_tenant_capability_lookup_attempted": False,
        "ats_tenant_capability_cache_hit": False,
        "ats_tenant_capability_probe_attempted": False,
        "ats_tenant_capability_probe_outcome": "",
        "ats_tenant_vendor_version": "",
        "ats_tenant_vendor_version_source": "",
        "ats_tenant_capability_profile": "",
        "ats_tenant_capability_source": "",
        "ats_tenant_capability_selected_path": "",
        "ats_tenant_exception_observed": False,
        "ats_tenant_incompatibility_observed": False,
        "ats_tenant_incompatibility_kind": "",
        "ats_tenant_incompatibility_log_path": "",
        "ats_tenant_incompatibility_log_line": 0,
        "ats_tenant_incompatibility_log_ref": "",
        "ats_tenant_incompatibility_evidence_excerpt": "",
        "provider_frame_detected": False,
        "provider_frame_switch_used": False,
        "provider_landing_state": "",
        "provider_candidate_mode": "",
        "provider_open_search_used": False,
        "provider_open_search_outcome": "",
        "provider_open_results_attempted": False,
        "provider_open_results_outcome": "",
        "search_recovery_used": False,
        "search_recovery_attempts": 0,
        "search_recovery_queries": [],
        "search_recovery_success": False,
        "board_recovery_used": False,
        "board_recovery_attempts": 0,
        "board_recovery_queries": [],
        "board_recovery_success": False,
        "board_recovery_candidate_count": 0,
        "board_recovery_candidate_snippet_available_count": 0,
        "board_recovery_target_accepted": False,
        "board_recovery_target_rejected_reason": "",
        "board_recovery_target_kind": "",
        "greenhouse_custom_frontend_detected": False,
        "greenhouse_job_id_hint_detected": False,
        "greenhouse_source_token_detected": False,
        "greenhouse_board_token_detected": False,
        "board_recovery_llm_attempted": False,
        "board_recovery_llm_invoked": False,
        "board_recovery_llm_decision": "",
        "board_recovery_llm_reason": "",
        "board_recovery_llm_selected_url": "",
        "board_recovery_llm_candidate_count": 0,
        "board_recovery_prefer_current_surface": False,
        "blocked_recovery_trigger": "",
        "blocked_recovery_selected_url": "",
        "recovery_override_applied": False,
        "routing_target_selected": "",
        "routing_target_kind": "",
        "routing_same_surface_unlock": False,
        "routing_scope_override_applied": False,
        "routing_listing_surface_preference_applied": False,
        "routing_preferred_surface_kind": "",
        "routing_suppressed_detail_candidate_count": 0,
        "public_hub_visible_job_anchor_count": 0,
        "public_hub_scoped_listing_form_detected": False,
        "public_hub_scoped_search_used": False,
        "public_hub_global_search_suppressed": False,
        "routing_handoff_result": "",
        "routing_surface_changed": False,
        "routing_origin_url": "",
        "routing_post_navigation_url": "",
        "routing_post_navigation_title": "",
        "routing_selected_candidate_reasons": [],
        "effective_surface_mode": "",
        "effective_surface_frame_count": 0,
        "routed_surface_preflight_action": "",
        "routed_surface_restore_before_planner": False,
        "routed_surface_restore_before_planner_reason": "",
        "routed_surface_restore_before_planner_url": "",
        "routing_loop_prevented_count": 0,
        "visited_routing_urls": [],
        "failed_routing_targets": [],
        "routing_score_reasons": [],
        "ats_api_extraction_used": False,
        "public_hub_dom_ats_scan_attempted": False,
        "public_hub_dom_ats_scan_outcome": "",
        "evidence_contradiction_planner_gate_triggered": False,
        "ats_api_hybrid_attempted": 0,
        "ats_api_hybrid_succeeded": 0,
        "ats_api_hybrid_failed": 0,
        "ats_api_hybrid_salvaged_captures": 0,
        "career_page_hybrid_extraction_used": False,
    }

def _merge_metrics(metrics_list: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    merged = _empty_metrics()
    packet_count = 0
    planner_packets = 0
    git_shas: List[str] = []
    for metrics in metrics_list:
        packet_count += 1
        git_sha = str(metrics.get("git_sha") or "").strip()
        if git_sha and git_sha not in git_shas:
            git_shas.append(git_sha)
        if metrics.get("packet_result_class"):
            merged["packet_result_class"] = str(metrics.get("packet_result_class"))
        merged["planner_attempted"] = merged["planner_attempted"] or bool(metrics.get("planner_attempted"))
        merged["planner_invoked"] = merged["planner_invoked"] or bool(metrics.get("planner_invoked"))
        if metrics.get("planner_invoked"):
            planner_packets += 1
        if not merged["planner_failure_reason"] and metrics.get("planner_failure_reason"):
            merged["planner_failure_reason"] = str(metrics.get("planner_failure_reason"))
        merged["planner_steps"] += int(metrics.get("planner_steps", 0) or 0)
        merged["planner_candidate_actions"] = _merge_list_of_dicts(
            merged.get("planner_candidate_actions", []),
            metrics.get("planner_candidate_actions", []),
            limit=12,
        )
        if metrics.get("planner_action_rationale"):
            merged["planner_action_rationale"] = str(metrics.get("planner_action_rationale"))
        if metrics.get("planner_surface_belief"):
            merged["planner_surface_belief"] = str(metrics.get("planner_surface_belief"))
        merged["planner_missed_opportunity_flags"] = _merge_unique_str_lists(
            merged.get("planner_missed_opportunity_flags", []),
            metrics.get("planner_missed_opportunity_flags", []),
            limit=24,
        )
        if metrics.get("planner_stop_reason_detail"):
            merged["planner_stop_reason_detail"] = str(metrics.get("planner_stop_reason_detail"))
        if metrics.get("planner_blocked_action_reason"):
            merged["planner_blocked_action_reason"] = str(metrics.get("planner_blocked_action_reason"))
        if metrics.get("planner_target_kind"):
            merged["planner_target_kind"] = str(metrics.get("planner_target_kind"))
        merged["planner_repeated_target_count"] += int(metrics.get("planner_repeated_target_count", 0) or 0)
        if metrics.get("planner_visible_evidence_summary"):
            merged["planner_visible_evidence_summary"] = dict(metrics.get("planner_visible_evidence_summary") or {})
        merged["planner_phase_timings_ms"] = _merge_int_dicts(
            merged.get("planner_phase_timings_ms", {}),
            metrics.get("planner_phase_timings_ms", {}),
        )
        merged["planner_llm_calls"] = _merge_list_of_dicts(
            merged.get("planner_llm_calls", []),
            metrics.get("planner_llm_calls", []),
            limit=24,
        )
        merged["planner_multimodal_attempted"] = merged["planner_multimodal_attempted"] or bool(
            metrics.get("planner_multimodal_attempted")
        )
        merged["planner_multimodal_used"] = merged["planner_multimodal_used"] or bool(metrics.get("planner_multimodal_used"))
        merged["planner_multimodal_backend_supported"] = merged["planner_multimodal_backend_supported"] or bool(
            metrics.get("planner_multimodal_backend_supported")
        )
        merged["planner_visual_snapshot_count"] = max(
            int(merged.get("planner_visual_snapshot_count", 0) or 0),
            int(metrics.get("planner_visual_snapshot_count", 0) or 0),
        )
        if metrics.get("planner_visual_fallback_reason"):
            merged["planner_visual_fallback_reason"] = str(metrics.get("planner_visual_fallback_reason"))
        merged["action_count"] += int(metrics.get("action_count", 0) or 0)
        merged["llm_input_tokens"] += int(metrics.get("llm_input_tokens", 0) or 0)
        merged["llm_output_tokens"] += int(metrics.get("llm_output_tokens", 0) or 0)
        merged["llm_usage_available"] = merged["llm_usage_available"] or bool(metrics.get("llm_usage_available"))
        merged["llm_usage_estimated"] = merged["llm_usage_estimated"] or bool(metrics.get("llm_usage_estimated"))
        usage_source = str(metrics.get("llm_usage_source") or "")
        if usage_source:
            if not merged["llm_usage_source"] or (
                merged["llm_usage_source"] == "unavailable" and bool(metrics.get("llm_usage_available"))
            ):
                merged["llm_usage_source"] = usage_source
            elif usage_source == "unavailable":
                pass
            elif merged["llm_usage_source"] != usage_source:
                merged["llm_usage_source"] = "mixed"
        merged["llm_prompt_eval_duration"] += int(metrics.get("llm_prompt_eval_duration", 0) or 0)
        merged["llm_eval_duration"] += int(metrics.get("llm_eval_duration", 0) or 0)
        merged["llm_load_duration"] += int(metrics.get("llm_load_duration", 0) or 0)
        merged["llm_total_duration"] += int(metrics.get("llm_total_duration", 0) or 0)
        merged["llm_debug_capture_enabled"] = merged["llm_debug_capture_enabled"] or bool(
            metrics.get("llm_debug_capture_enabled")
        )
        if metrics.get("llm_debug_capture_path"):
            merged["llm_debug_capture_path"] = str(metrics.get("llm_debug_capture_path") or "")
        merged["llm_debug_capture_recorded"] = merged["llm_debug_capture_recorded"] or bool(
            metrics.get("llm_debug_capture_recorded")
        )
        merged["wall_seconds"] += float(metrics.get("wall_seconds", 0.0) or 0.0)
        merged["peak_memory_mb"] = max(merged["peak_memory_mb"], float(metrics.get("peak_memory_mb", 0.0) or 0.0))
        merged["listing_urls_discovered"] += int(metrics.get("listing_urls_discovered", 0) or 0)
        merged["listing_urls_filtered"] += int(metrics.get("listing_urls_filtered", 0) or 0)
        for reason, count in dict(metrics.get("listing_filter_reason_counts") or {}).items():
            key = str(reason or "").strip()
            if not key:
                continue
            merged["listing_filter_reason_counts"][key] = (
                int(merged["listing_filter_reason_counts"].get(key, 0) or 0) + int(count or 0)
            )
        merged["listing_discovery_rounds"] += int(metrics.get("listing_discovery_rounds", 0) or 0)
        if not merged["listing_candidate_budget_initial"]:
            merged["listing_candidate_budget_initial"] = int(metrics.get("listing_candidate_budget_initial", 0) or 0)
        merged["listing_candidate_budget_final"] = max(
            int(merged.get("listing_candidate_budget_final", 0) or 0),
            int(metrics.get("listing_candidate_budget_final", 0) or 0),
        )
        merged["listing_urls_discovered_total"] += int(metrics.get("listing_urls_discovered_total", 0) or 0)
        merged["listing_urls_seen_total"] += int(metrics.get("listing_urls_seen_total", 0) or 0)
        merged["listing_discovery_expanded"] = merged["listing_discovery_expanded"] or bool(
            metrics.get("listing_discovery_expanded")
        )
        if not merged["listing_discovery_stop_reason"] and metrics.get("listing_discovery_stop_reason"):
            merged["listing_discovery_stop_reason"] = str(metrics.get("listing_discovery_stop_reason"))
        if metrics.get("listing_collection_mode_last"):
            merged["listing_collection_mode_last"] = str(metrics.get("listing_collection_mode_last"))
        if metrics.get("ats_router_stage"):
            merged["ats_router_stage"] = str(metrics.get("ats_router_stage"))
        if metrics.get("ats_router_strategy"):
            merged["ats_router_strategy"] = str(metrics.get("ats_router_strategy"))
        if metrics.get("ats_router_platform"):
            merged["ats_router_platform"] = str(metrics.get("ats_router_platform"))
        if metrics.get("ats_router_match_reason"):
            merged["ats_router_match_reason"] = str(metrics.get("ats_router_match_reason"))
        if metrics.get("ats_router_target_url"):
            merged["ats_router_target_url"] = str(metrics.get("ats_router_target_url"))
        if metrics.get("ats_router_probe_failure_reason"):
            merged["ats_router_probe_failure_reason"] = str(metrics.get("ats_router_probe_failure_reason"))
        if metrics.get("frontend_provider"):
            merged["frontend_provider"] = str(metrics.get("frontend_provider"))
        if metrics.get("frontend_provider_match_stage"):
            merged["frontend_provider_match_stage"] = str(metrics.get("frontend_provider_match_stage"))
        merged["frontend_provider_confidence"] = max(
            float(merged.get("frontend_provider_confidence", 0.0) or 0.0),
            float(metrics.get("frontend_provider_confidence", 0.0) or 0.0),
        )
        if metrics.get("frontend_provider_strategy"):
            merged["frontend_provider_strategy"] = str(metrics.get("frontend_provider_strategy"))
        if metrics.get("slug"):
            merged["slug"] = str(metrics.get("slug"))
        if metrics.get("slug_source"):
            merged["slug_source"] = str(metrics.get("slug_source"))
        if metrics.get("slug_normalized"):
            merged["slug_normalized"] = str(metrics.get("slug_normalized"))
        merged["direct_api_pivot_attempted"] = merged["direct_api_pivot_attempted"] or bool(
            metrics.get("direct_api_pivot_attempted")
        )
        merged["direct_api_pivot_used"] = merged["direct_api_pivot_used"] or bool(metrics.get("direct_api_pivot_used"))
        if metrics.get("direct_api_pivot_protocol"):
            merged["direct_api_pivot_protocol"] = str(metrics.get("direct_api_pivot_protocol"))
        merged["direct_job_link_ats_attempted"] = merged["direct_job_link_ats_attempted"] or bool(
            metrics.get("direct_job_link_ats_attempted")
        )
        merged["direct_job_link_ats_used"] = merged["direct_job_link_ats_used"] or bool(
            metrics.get("direct_job_link_ats_used")
        )
        if metrics.get("direct_job_link_ats_platform"):
            merged["direct_job_link_ats_platform"] = str(metrics.get("direct_job_link_ats_platform"))
        merged["network_detection_attempted"] = merged["network_detection_attempted"] or bool(
            metrics.get("network_detection_attempted")
        )
        merged["network_detection_used"] = merged["network_detection_used"] or bool(
            metrics.get("network_detection_used")
        )
        merged["career_page_early_planner_escalation"] = merged["career_page_early_planner_escalation"] or bool(
            metrics.get("career_page_early_planner_escalation")
        )
        if metrics.get("career_page_early_planner_reason"):
            merged["career_page_early_planner_reason"] = str(metrics.get("career_page_early_planner_reason"))
        merged["vanity_ats_inference_attempted"] = merged["vanity_ats_inference_attempted"] or bool(
            metrics.get("vanity_ats_inference_attempted")
        )
        if metrics.get("vanity_ats_inference_stage"):
            merged["vanity_ats_inference_stage"] = str(metrics.get("vanity_ats_inference_stage"))
        if metrics.get("vanity_ats_inference_platform"):
            merged["vanity_ats_inference_platform"] = str(metrics.get("vanity_ats_inference_platform"))
        merged["vanity_ats_inference_used"] = merged["vanity_ats_inference_used"] or bool(
            metrics.get("vanity_ats_inference_used")
        )
        if metrics.get("vanity_ats_inference_failure_reason"):
            merged["vanity_ats_inference_failure_reason"] = str(metrics.get("vanity_ats_inference_failure_reason"))
        merged["ats_cache_lookup_attempted"] = merged["ats_cache_lookup_attempted"] or bool(
            metrics.get("ats_cache_lookup_attempted")
        )
        merged["ats_cache_hit"] = merged["ats_cache_hit"] or bool(metrics.get("ats_cache_hit"))
        if metrics.get("ats_cache_platform"):
            merged["ats_cache_platform"] = str(metrics.get("ats_cache_platform"))
        merged["ats_cache_used_for_pivot"] = merged["ats_cache_used_for_pivot"] or bool(
            metrics.get("ats_cache_used_for_pivot")
        )
        merged["ats_cache_conflict_detected"] = merged["ats_cache_conflict_detected"] or bool(
            metrics.get("ats_cache_conflict_detected")
        )
        merged["ats_cache_refreshed"] = merged["ats_cache_refreshed"] or bool(metrics.get("ats_cache_refreshed"))
        merged["first_job_ats_pivot_attempted"] = merged["first_job_ats_pivot_attempted"] or bool(
            metrics.get("first_job_ats_pivot_attempted")
        )
        merged["first_job_ats_pivot_used"] = merged["first_job_ats_pivot_used"] or bool(
            metrics.get("first_job_ats_pivot_used")
        )
        if metrics.get("first_job_ats_pivot_platform"):
            merged["first_job_ats_pivot_platform"] = str(metrics.get("first_job_ats_pivot_platform"))
        if metrics.get("first_job_ats_pivot_source_url"):
            merged["first_job_ats_pivot_source_url"] = str(metrics.get("first_job_ats_pivot_source_url"))
        if metrics.get("first_job_ats_pivot_failure_reason"):
            merged["first_job_ats_pivot_failure_reason"] = str(metrics.get("first_job_ats_pivot_failure_reason"))
        if metrics.get("post_route_ats_pivot_reason"):
            merged["post_route_ats_pivot_reason"] = str(metrics.get("post_route_ats_pivot_reason"))
        if metrics.get("recovered_ats_target"):
            merged["recovered_ats_target"] = str(metrics.get("recovered_ats_target"))
        if metrics.get("recovered_ats_platform"):
            merged["recovered_ats_platform"] = str(metrics.get("recovered_ats_platform"))
        merged["workday_api_fetch_attempted"] = merged["workday_api_fetch_attempted"] or bool(metrics.get("workday_api_fetch_attempted"))
        merged["workday_api_fetch_succeeded"] = merged["workday_api_fetch_succeeded"] or bool(metrics.get("workday_api_fetch_succeeded"))
        merged["workday_api_fetch_failed"] = merged["workday_api_fetch_failed"] or bool(metrics.get("workday_api_fetch_failed"))
        merged["ats_api_session_bootstrap_succeeded"] = merged["ats_api_session_bootstrap_succeeded"] or bool(
            metrics.get("ats_api_session_bootstrap_succeeded")
        )
        if metrics.get("workday_api_block_reason"):
            merged["workday_api_block_reason"] = str(metrics.get("workday_api_block_reason"))
        merged["workday_api_jobs_found"] += int(metrics.get("workday_api_jobs_found", 0) or 0)
        if metrics.get("workday_api_query"):
            merged["workday_api_query"] = str(metrics.get("workday_api_query"))
        merged["workday_api_pages_fetched"] += int(metrics.get("workday_api_pages_fetched", 0) or 0)
        merged["workday_api_fallback_to_browser"] = merged["workday_api_fallback_to_browser"] or bool(
            metrics.get("workday_api_fallback_to_browser")
        )
        merged["detail_fetch_attempted"] += int(metrics.get("detail_fetch_attempted", 0) or 0)
        merged["detail_fetch_succeeded"] += int(metrics.get("detail_fetch_succeeded", 0) or 0)
        merged["detail_fetch_failed"] += int(metrics.get("detail_fetch_failed", 0) or 0)
        merged["detail_enrichment_budget_exhausted"] = merged["detail_enrichment_budget_exhausted"] or bool(
            metrics.get("detail_enrichment_budget_exhausted")
        )
        if metrics.get("detail_surface_provider"):
            merged["detail_surface_provider"] = str(metrics.get("detail_surface_provider"))
        if metrics.get("detail_fallback_mode"):
            merged["detail_fallback_mode"] = str(metrics.get("detail_fallback_mode"))
        merged["detail_fallback_guard_triggered"] = merged["detail_fallback_guard_triggered"] or bool(
            metrics.get("detail_fallback_guard_triggered")
        )
        if metrics.get("detail_fallback_terminal_reason"):
            merged["detail_fallback_terminal_reason"] = str(metrics.get("detail_fallback_terminal_reason"))
        merged["detail_fallback_content_seeded"] = merged["detail_fallback_content_seeded"] or bool(
            metrics.get("detail_fallback_content_seeded")
        )
        if metrics.get("detail_fallback_extraction_strategy"):
            merged["detail_fallback_extraction_strategy"] = str(metrics.get("detail_fallback_extraction_strategy"))
        merged["detail_planner_allowed"] = merged["detail_planner_allowed"] or bool(metrics.get("detail_planner_allowed"))
        merged["detail_planner_invoked"] = merged["detail_planner_invoked"] or bool(metrics.get("detail_planner_invoked"))
        if metrics.get("detail_planner_stop_reason"):
            merged["detail_planner_stop_reason"] = str(metrics.get("detail_planner_stop_reason"))
        merged["detail_planner_shadow_dom_checked"] = merged["detail_planner_shadow_dom_checked"] or bool(
            metrics.get("detail_planner_shadow_dom_checked")
        )
        merged["detail_planner_shadow_dom_detected"] = merged["detail_planner_shadow_dom_detected"] or bool(
            metrics.get("detail_planner_shadow_dom_detected")
        )
        merged["detail_salvage_attempted"] = merged["detail_salvage_attempted"] or bool(
            metrics.get("detail_salvage_attempted")
        )
        merged["detail_salvage_used"] = merged["detail_salvage_used"] or bool(metrics.get("detail_salvage_used"))
        if metrics.get("detail_salvage_source"):
            merged["detail_salvage_source"] = str(metrics.get("detail_salvage_source"))
        merged["detail_navigation_targets_exhausted"] = _merge_unique_str_lists(
            merged.get("detail_navigation_targets_exhausted", []),
            metrics.get("detail_navigation_targets_exhausted", []),
            limit=24,
        )
        merged["detail_fallback_description_ready"] = merged["detail_fallback_description_ready"] or bool(
            metrics.get("detail_fallback_description_ready")
        )
        if metrics.get("detail_fallback_degraded_reason"):
            merged["detail_fallback_degraded_reason"] = str(metrics.get("detail_fallback_degraded_reason"))
        merged["detail_fallback_page_loaded_but_content_missing"] = merged[
            "detail_fallback_page_loaded_but_content_missing"
        ] or bool(metrics.get("detail_fallback_page_loaded_but_content_missing"))
        merged["workday_detail_browser_fallback_used"] = merged["workday_detail_browser_fallback_used"] or bool(
            metrics.get("workday_detail_browser_fallback_used")
        )
        merged["workday_detail_planner_bypassed"] = merged["workday_detail_planner_bypassed"] or bool(
            metrics.get("workday_detail_planner_bypassed")
        )
        merged["ats_api_response_snapshot_persisted"] = merged["ats_api_response_snapshot_persisted"] or bool(
            metrics.get("ats_api_response_snapshot_persisted")
        )
        merged["ats_api_response_snapshot_bytes"] += int(metrics.get("ats_api_response_snapshot_bytes", 0) or 0)
        merged["ats_api_response_snapshot_truncated"] = merged["ats_api_response_snapshot_truncated"] or bool(
            metrics.get("ats_api_response_snapshot_truncated")
        )
        merged["routed_surface_unused_matched_actions"] = _merge_unique_str_lists(
            merged.get("routed_surface_unused_matched_actions", []),
            metrics.get("routed_surface_unused_matched_actions", []),
            limit=24,
        )
        merged["zero_candidate_route_recovery_attempted"] = merged["zero_candidate_route_recovery_attempted"] or bool(
            metrics.get("zero_candidate_route_recovery_attempted")
        )
        merged["zero_candidate_route_recovery_used"] = merged["zero_candidate_route_recovery_used"] or bool(
            metrics.get("zero_candidate_route_recovery_used")
        )
        if metrics.get("zero_candidate_route_recovery_outcome"):
            merged["zero_candidate_route_recovery_outcome"] = str(metrics.get("zero_candidate_route_recovery_outcome"))
        if metrics.get("zero_candidate_route_recovery_strategy"):
            merged["zero_candidate_route_recovery_strategy"] = str(metrics.get("zero_candidate_route_recovery_strategy"))
        merged["browserless_runtime_unhealthy_count"] += int(metrics.get("browserless_runtime_unhealthy_count", 0) or 0)
        merged["playwright_mcp_runtime_unhealthy_count"] += int(
            metrics.get("playwright_mcp_runtime_unhealthy_count", 0) or 0
        )
        merged["validated_captures"] += int(metrics.get("validated_captures", 0) or 0)
        merged["duplicate_skips"] += int(metrics.get("duplicate_skips", 0) or 0)
        merged["duplicates_skipped_pre_detail"] += int(metrics.get("duplicates_skipped_pre_detail", 0) or 0)
        merged["discovery_planner_attempted"] = merged["discovery_planner_attempted"] or bool(
            metrics.get("discovery_planner_attempted")
        )
        merged["discovery_planner_invoked"] = merged["discovery_planner_invoked"] or bool(
            metrics.get("discovery_planner_invoked")
        )
        merged["discovery_planner_steps"] += int(metrics.get("discovery_planner_steps", 0) or 0)
        merged["discovery_planner_actions"].extend(
            [dict(item) for item in metrics.get("discovery_planner_actions", []) if isinstance(item, dict)]
        )
        merged["discovery_planner_candidate_actions"] = _merge_list_of_dicts(
            merged.get("discovery_planner_candidate_actions", []),
            metrics.get("discovery_planner_candidate_actions", []),
            limit=12,
        )
        if metrics.get("discovery_planner_action_rationale"):
            merged["discovery_planner_action_rationale"] = str(metrics.get("discovery_planner_action_rationale"))
        if metrics.get("discovery_planner_surface_belief"):
            merged["discovery_planner_surface_belief"] = str(metrics.get("discovery_planner_surface_belief"))
        merged["discovery_planner_query_variants_tried"] = _merge_list_of_dicts(
            merged.get("discovery_planner_query_variants_tried", []),
            metrics.get("discovery_planner_query_variants_tried", []),
            limit=24,
        )
        merged["discovery_planner_missed_opportunity_flags"] = _merge_unique_str_lists(
            merged.get("discovery_planner_missed_opportunity_flags", []),
            metrics.get("discovery_planner_missed_opportunity_flags", []),
            limit=24,
        )
        if metrics.get("discovery_visible_filter_groups"):
            merged["discovery_visible_filter_groups"] = [
                dict(item) for item in metrics.get("discovery_visible_filter_groups", []) if isinstance(item, dict)
            ]
        if metrics.get("discovery_visible_evidence_summary"):
            merged["discovery_visible_evidence_summary"] = dict(metrics.get("discovery_visible_evidence_summary") or {})
        if metrics.get("discovery_planner_stop_reason_detail"):
            merged["discovery_planner_stop_reason_detail"] = str(metrics.get("discovery_planner_stop_reason_detail"))
        if metrics.get("discovery_filter_match_quality"):
            merged["discovery_filter_match_quality"] = _merge_list_of_dicts(
                [],
                metrics.get("discovery_filter_match_quality", []),
                limit=12,
            )
        merged["discovery_candidate_rejection_breakdown_pre_llm"] = _merge_int_dicts(
            merged.get("discovery_candidate_rejection_breakdown_pre_llm", {}),
            metrics.get("discovery_candidate_rejection_breakdown_pre_llm", {}),
        )
        merged["discovery_phase_timings_ms"] = _merge_int_dicts(
            merged.get("discovery_phase_timings_ms", {}),
            metrics.get("discovery_phase_timings_ms", {}),
        )
        merged["discovery_planner_llm_calls"] = _merge_list_of_dicts(
            merged.get("discovery_planner_llm_calls", []),
            metrics.get("discovery_planner_llm_calls", []),
            limit=24,
        )
        merged["discovery_planner_multimodal_attempted"] = merged["discovery_planner_multimodal_attempted"] or bool(
            metrics.get("discovery_planner_multimodal_attempted")
        )
        merged["discovery_planner_multimodal_used"] = merged["discovery_planner_multimodal_used"] or bool(
            metrics.get("discovery_planner_multimodal_used")
        )
        merged["discovery_planner_multimodal_backend_supported"] = merged[
            "discovery_planner_multimodal_backend_supported"
        ] or bool(metrics.get("discovery_planner_multimodal_backend_supported"))
        merged["discovery_planner_visual_snapshot_count"] = max(
            int(merged.get("discovery_planner_visual_snapshot_count", 0) or 0),
            int(metrics.get("discovery_planner_visual_snapshot_count", 0) or 0),
        )
        if metrics.get("discovery_planner_visual_fallback_reason"):
            merged["discovery_planner_visual_fallback_reason"] = str(
                metrics.get("discovery_planner_visual_fallback_reason")
            )
        merged["routed_surface_escalated_to_discovery_planner"] = merged[
            "routed_surface_escalated_to_discovery_planner"
        ] or bool(metrics.get("routed_surface_escalated_to_discovery_planner"))
        if metrics.get("routed_surface_escalation_reason"):
            merged["routed_surface_escalation_reason"] = str(metrics.get("routed_surface_escalation_reason"))
        if metrics.get("routed_surface_state"):
            merged["routed_surface_state"] = str(metrics.get("routed_surface_state"))
        merged["routed_surface_planner_eligible"] = merged["routed_surface_planner_eligible"] or bool(
            metrics.get("routed_surface_planner_eligible")
        )
        if metrics.get("routed_surface_planner_trigger"):
            merged["routed_surface_planner_trigger"] = str(metrics.get("routed_surface_planner_trigger"))
        merged["discovery_preflight_cycles"] += int(metrics.get("discovery_preflight_cycles", 0) or 0)
        merged["discovery_preflight_steps"] += int(metrics.get("discovery_preflight_steps", 0) or 0)
        merged["discovery_preflight_replanned"] = merged["discovery_preflight_replanned"] or bool(
            metrics.get("discovery_preflight_replanned")
        )
        merged["discovery_preflight_reveal_clicks"] += int(metrics.get("discovery_preflight_reveal_clicks", 0) or 0)
        merged["discovery_preflight_scrolls"] += int(metrics.get("discovery_preflight_scrolls", 0) or 0)
        merged["discovery_replan_attempted"] = merged["discovery_replan_attempted"] or bool(
            metrics.get("discovery_replan_attempted")
        )
        if metrics.get("discovery_replan_trigger_reason"):
            merged["discovery_replan_trigger_reason"] = str(metrics.get("discovery_replan_trigger_reason"))
        merged["discovery_replan_planner_bypassed"] = merged["discovery_replan_planner_bypassed"] or bool(
            metrics.get("discovery_replan_planner_bypassed")
        )
        if metrics.get("discovery_replan_selected_action"):
            merged["discovery_replan_selected_action"] = str(metrics.get("discovery_replan_selected_action"))
        merged["discovery_recovery_shortcut_used"] = merged["discovery_recovery_shortcut_used"] or bool(
            metrics.get("discovery_recovery_shortcut_used")
        )
        if metrics.get("discovery_recovery_shortcut_reason"):
            merged["discovery_recovery_shortcut_reason"] = str(metrics.get("discovery_recovery_shortcut_reason"))
        if metrics.get("discovery_recovery_shortcut_action"):
            merged["discovery_recovery_shortcut_action"] = str(metrics.get("discovery_recovery_shortcut_action"))
        merged["discovery_filter_actions_attempted"] += int(metrics.get("discovery_filter_actions_attempted", 0) or 0)
        merged["discovery_filter_actions_effective"] += int(metrics.get("discovery_filter_actions_effective", 0) or 0)
        if metrics.get("discovery_last_filter_type"):
            merged["discovery_last_filter_type"] = str(metrics.get("discovery_last_filter_type"))
        if metrics.get("discovery_last_filter_value"):
            merged["discovery_last_filter_value"] = str(metrics.get("discovery_last_filter_value"))
        merged["discovery_actions_attempted"] += int(metrics.get("discovery_actions_attempted", 0) or 0)
        merged["discovery_actions_effective"] += int(metrics.get("discovery_actions_effective", 0) or 0)
        merged["discovery_actions_ineffective"] += int(metrics.get("discovery_actions_ineffective", 0) or 0)
        merged["discovery_actions_invalid"] += int(metrics.get("discovery_actions_invalid", 0) or 0)
        if metrics.get("discovery_action_outcome"):
            merged["discovery_action_outcome"] = str(metrics.get("discovery_action_outcome"))
        if metrics.get("discovery_last_invalid_reason"):
            merged["discovery_last_invalid_reason"] = str(metrics.get("discovery_last_invalid_reason"))
        merged["discovery_surface_changed"] = merged["discovery_surface_changed"] or bool(
            metrics.get("discovery_surface_changed")
        )
        merged["discovery_decision_overridden"] = merged["discovery_decision_overridden"] or bool(
            metrics.get("discovery_decision_overridden")
        )
        if metrics.get("discovery_override_reason"):
            merged["discovery_override_reason"] = str(metrics.get("discovery_override_reason"))
        if metrics.get("discovery_candidate_title_overlap") is not None:
            merged["discovery_candidate_title_overlap"] = float(metrics.get("discovery_candidate_title_overlap") or 0.0)
        if metrics.get("discovery_search_submission_method"):
            merged["discovery_search_submission_method"] = str(metrics.get("discovery_search_submission_method"))
        merged["discovery_search_queries"] = list(
            dict.fromkeys([*merged.get("discovery_search_queries", []), *list(metrics.get("discovery_search_queries") or [])])
        )
        last_search_query = str(metrics.get("discovery_last_search_query") or "").strip()
        if last_search_query:
            merged["discovery_last_search_query"] = last_search_query
        merged["failed_discovery_actions"] = list(
            dict.fromkeys([*merged.get("failed_discovery_actions", []), *list(metrics.get("failed_discovery_actions") or [])])
        )
        merged["listing_urls_skipped_relevance"] += int(metrics.get("listing_urls_skipped_relevance", 0) or 0)
        merged["listing_urls_skipped_location"] += int(metrics.get("listing_urls_skipped_location", 0) or 0)
        for reason, count in dict(metrics.get("listing_location_reason_counts") or {}).items():
            key = str(reason or "").strip()
            if not key:
                continue
            merged["listing_location_reason_counts"][key] = (
                int(merged["listing_location_reason_counts"].get(key, 0) or 0) + int(count or 0)
            )
        for reason, count in dict(metrics.get("listing_relevance_reason_counts") or {}).items():
            key = str(reason or "").strip()
            if not key:
                continue
            merged["listing_relevance_reason_counts"][key] = (
                int(merged["listing_relevance_reason_counts"].get(key, 0) or 0) + int(count or 0)
            )
        merged["listing_relevance_decisions"].extend(
            [dict(item) for item in metrics.get("listing_relevance_decisions", []) if isinstance(item, dict)]
        )
        if metrics.get("manual_validation_evidence_summary"):
            merged["manual_validation_evidence_summary"] = dict(metrics.get("manual_validation_evidence_summary") or {})
        merged["manual_validation_query_observations"] = _merge_list_of_dicts(
            merged.get("manual_validation_query_observations", []),
            metrics.get("manual_validation_query_observations", []),
            limit=24,
        )
        merged["manual_validation_link_samples"] = _merge_list_of_dicts(
            merged.get("manual_validation_link_samples", []),
            metrics.get("manual_validation_link_samples", []),
            limit=12,
        )
        merged["manual_validation_action_samples"] = _merge_list_of_dicts(
            merged.get("manual_validation_action_samples", []),
            metrics.get("manual_validation_action_samples", []),
            limit=24,
        )
        merged["manual_validation_stagnation_samples"] = _merge_list_of_dicts(
            merged.get("manual_validation_stagnation_samples", []),
            metrics.get("manual_validation_stagnation_samples", []),
            limit=12,
        )
        if metrics.get("manual_validation_selected_listing"):
            merged["manual_validation_selected_listing"] = dict(metrics.get("manual_validation_selected_listing") or {})
        if metrics.get("manual_validation_detail_signals"):
            merged["manual_validation_detail_signals"] = dict(metrics.get("manual_validation_detail_signals") or {})
        merged["manual_validation_salvage_attempts"] = _merge_list_of_dicts(
            merged.get("manual_validation_salvage_attempts", []),
            metrics.get("manual_validation_salvage_attempts", []),
            limit=12,
        )
        merged["final_evidence_persisted"] = merged["final_evidence_persisted"] or bool(metrics.get("final_evidence_persisted"))
        if metrics.get("final_evidence_manifest_path"):
            merged["final_evidence_manifest_path"] = str(metrics.get("final_evidence_manifest_path") or "")
        if metrics.get("final_evidence_html_path"):
            merged["final_evidence_html_path"] = str(metrics.get("final_evidence_html_path") or "")
        if metrics.get("final_evidence_text_path"):
            merged["final_evidence_text_path"] = str(metrics.get("final_evidence_text_path") or "")
        if metrics.get("final_evidence_ref_hash"):
            merged["final_evidence_ref_hash"] = str(metrics.get("final_evidence_ref_hash") or "")
        if metrics.get("final_evidence_capture_reason"):
            merged["final_evidence_capture_reason"] = str(metrics.get("final_evidence_capture_reason") or "")
        if metrics.get("final_evidence_url"):
            merged["final_evidence_url"] = str(metrics.get("final_evidence_url") or "")
        if metrics.get("final_evidence_title"):
            merged["final_evidence_title"] = str(metrics.get("final_evidence_title") or "")
        if metrics.get("final_evidence_log_path"):
            merged["final_evidence_log_path"] = str(metrics.get("final_evidence_log_path") or "")
        merged["final_evidence_log_line"] = max(
            int(merged.get("final_evidence_log_line", 0) or 0),
            int(metrics.get("final_evidence_log_line", 0) or 0),
        )
        if metrics.get("final_evidence_log_ref"):
            merged["final_evidence_log_ref"] = str(metrics.get("final_evidence_log_ref") or "")
        merged["final_evidence_confirmation_attempted"] = (
            merged["final_evidence_confirmation_attempted"] or bool(metrics.get("final_evidence_confirmation_attempted"))
        )
        if metrics.get("final_evidence_confirmation_verdict"):
            merged["final_evidence_confirmation_verdict"] = str(metrics.get("final_evidence_confirmation_verdict") or "")
        merged["final_evidence_confirmation_agrees"] = (
            merged["final_evidence_confirmation_agrees"] or bool(metrics.get("final_evidence_confirmation_agrees"))
        )
        merged["final_evidence_confirmation_contradiction"] = (
            merged["final_evidence_confirmation_contradiction"] or bool(metrics.get("final_evidence_confirmation_contradiction"))
        )
        if metrics.get("final_evidence_confirmation_recommended_action"):
            merged["final_evidence_confirmation_recommended_action"] = str(
                metrics.get("final_evidence_confirmation_recommended_action") or ""
            )
        if metrics.get("final_evidence_confirmation_reason"):
            merged["final_evidence_confirmation_reason"] = str(metrics.get("final_evidence_confirmation_reason") or "")
        merged["final_evidence_confirmation_confidence"] = max(
            float(merged.get("final_evidence_confirmation_confidence", 0.0) or 0.0),
            float(metrics.get("final_evidence_confirmation_confidence", 0.0) or 0.0),
        )
        if metrics.get("final_evidence_confirmation_log_path"):
            merged["final_evidence_confirmation_log_path"] = str(metrics.get("final_evidence_confirmation_log_path") or "")
        merged["final_evidence_confirmation_log_line"] = max(
            int(merged.get("final_evidence_confirmation_log_line", 0) or 0),
            int(metrics.get("final_evidence_confirmation_log_line", 0) or 0),
        )
        if metrics.get("final_evidence_confirmation_log_ref"):
            merged["final_evidence_confirmation_log_ref"] = str(metrics.get("final_evidence_confirmation_log_ref") or "")
        merged["final_snapshot_persisted"] = merged["final_snapshot_persisted"] or bool(metrics.get("final_snapshot_persisted"))
        if metrics.get("final_snapshot_path"):
            merged["final_snapshot_path"] = str(metrics.get("final_snapshot_path") or "")
        if metrics.get("final_snapshot_ref_hash"):
            merged["final_snapshot_ref_hash"] = str(metrics.get("final_snapshot_ref_hash") or "")
        if metrics.get("final_snapshot_capture_reason"):
            merged["final_snapshot_capture_reason"] = str(metrics.get("final_snapshot_capture_reason") or "")
        if metrics.get("final_snapshot_url"):
            merged["final_snapshot_url"] = str(metrics.get("final_snapshot_url") or "")
        if metrics.get("final_snapshot_title"):
            merged["final_snapshot_title"] = str(metrics.get("final_snapshot_title") or "")
        if metrics.get("final_snapshot_log_path"):
            merged["final_snapshot_log_path"] = str(metrics.get("final_snapshot_log_path") or "")
        merged["final_snapshot_log_line"] = max(
            int(merged.get("final_snapshot_log_line", 0) or 0),
            int(metrics.get("final_snapshot_log_line", 0) or 0),
        )
        if metrics.get("final_snapshot_log_ref"):
            merged["final_snapshot_log_ref"] = str(metrics.get("final_snapshot_log_ref") or "")
        merged["listing_urls_attempted"] += int(metrics.get("listing_urls_attempted", 0) or 0)
        if not merged["first_valid_capture_index"]:
            merged["first_valid_capture_index"] = int(metrics.get("first_valid_capture_index", 0) or 0)
        merged["search_to_detail_success"] = merged["search_to_detail_success"] or bool(metrics.get("search_to_detail_success"))
        if not merged["search_packet_type"] and metrics.get("search_packet_type"):
            merged["search_packet_type"] = str(metrics.get("search_packet_type"))
        if not merged["browser_backend"] and metrics.get("browser_backend"):
            merged["browser_backend"] = str(metrics.get("browser_backend"))
        if not merged["browser_backend_primary"] and metrics.get("browser_backend_primary"):
            merged["browser_backend_primary"] = str(metrics.get("browser_backend_primary"))
        if metrics.get("browser_backend_final"):
            merged["browser_backend_final"] = str(metrics.get("browser_backend_final"))
        merged["browser_backend_fallback_used"] = merged["browser_backend_fallback_used"] or bool(
            metrics.get("browser_backend_fallback_used")
        )
        merged["browser_backend_fallback_attempts"] += int(metrics.get("browser_backend_fallback_attempts", 0) or 0)
        if not merged["browser_backend_fallback_reason"] and metrics.get("browser_backend_fallback_reason"):
            merged["browser_backend_fallback_reason"] = str(metrics.get("browser_backend_fallback_reason"))
        merged["mcp_contention_retry_attempted"] = merged["mcp_contention_retry_attempted"] or bool(
            metrics.get("mcp_contention_retry_attempted")
        )
        merged["mcp_contention_retry_count"] += int(metrics.get("mcp_contention_retry_count", 0) or 0)
        merged["mcp_cooldown_started"] = merged["mcp_cooldown_started"] or bool(metrics.get("mcp_cooldown_started"))
        merged["mcp_cooldown_bypassed_primary"] = merged["mcp_cooldown_bypassed_primary"] or bool(
            metrics.get("mcp_cooldown_bypassed_primary")
        )
        merged["browserless_promoted_early"] = merged["browserless_promoted_early"] or bool(
            metrics.get("browserless_promoted_early")
        )
        merged["auth_required"] = merged["auth_required"] or bool(metrics.get("auth_required"))
        merged["auth_detected"] = merged["auth_detected"] or bool(metrics.get("auth_detected"))
        merged["auth_blocked"] = merged["auth_blocked"] or bool(metrics.get("auth_blocked"))
        if not merged["auth_block_reason"] and metrics.get("auth_block_reason"):
            merged["auth_block_reason"] = str(metrics.get("auth_block_reason"))
        merged["auth_surface_detected"] = merged["auth_surface_detected"] or bool(metrics.get("auth_surface_detected"))
        if not merged["auth_surface_reason"] and metrics.get("auth_surface_reason"):
            merged["auth_surface_reason"] = str(metrics.get("auth_surface_reason"))
        if float(metrics.get("surface_classification_confidence", 0.0) or 0.0) >= float(
            merged.get("surface_classification_confidence", 0.0) or 0.0
        ):
            merged["surface_classification_confidence"] = float(metrics.get("surface_classification_confidence", 0.0) or 0.0)
            if metrics.get("surface_classification_reason"):
                merged["surface_classification_reason"] = str(metrics.get("surface_classification_reason"))
        merged["bot_detection_detected"] = merged["bot_detection_detected"] or bool(metrics.get("bot_detection_detected"))
        if not merged["bot_detection_reason"] and metrics.get("bot_detection_reason"):
            merged["bot_detection_reason"] = str(metrics.get("bot_detection_reason"))
        merged["bot_detection_signals"] = list(
            dict.fromkeys(
                [*merged.get("bot_detection_signals", []), *list(metrics.get("bot_detection_signals") or [])]
            )
        )
        merged["provider_unavailable_detected"] = merged["provider_unavailable_detected"] or bool(
            metrics.get("provider_unavailable_detected")
        )
        if metrics.get("provider_unavailable_reason"):
            merged["provider_unavailable_reason"] = str(metrics.get("provider_unavailable_reason"))
        if metrics.get("provider_unavailable_url"):
            merged["provider_unavailable_url"] = str(metrics.get("provider_unavailable_url"))
        merged["provider_unavailable_recovery_attempted"] = merged["provider_unavailable_recovery_attempted"] or bool(
            metrics.get("provider_unavailable_recovery_attempted")
        )
        if metrics.get("provider_unavailable_recovery_outcome"):
            merged["provider_unavailable_recovery_outcome"] = str(metrics.get("provider_unavailable_recovery_outcome"))
        if metrics.get("provider_unavailable_recovery_selected_url"):
            merged["provider_unavailable_recovery_selected_url"] = str(
                metrics.get("provider_unavailable_recovery_selected_url")
            )
        if metrics.get("provider_unavailable_original_target_url"):
            merged["provider_unavailable_original_target_url"] = str(
                metrics.get("provider_unavailable_original_target_url")
            )
        merged["ats_tenant_capability_lookup_attempted"] = merged["ats_tenant_capability_lookup_attempted"] or bool(
            metrics.get("ats_tenant_capability_lookup_attempted")
        )
        merged["ats_tenant_capability_cache_hit"] = merged["ats_tenant_capability_cache_hit"] or bool(
            metrics.get("ats_tenant_capability_cache_hit")
        )
        merged["ats_tenant_capability_probe_attempted"] = merged["ats_tenant_capability_probe_attempted"] or bool(
            metrics.get("ats_tenant_capability_probe_attempted")
        )
        if metrics.get("ats_tenant_capability_probe_outcome"):
            merged["ats_tenant_capability_probe_outcome"] = str(metrics.get("ats_tenant_capability_probe_outcome"))
        if metrics.get("ats_tenant_vendor_version"):
            merged["ats_tenant_vendor_version"] = str(metrics.get("ats_tenant_vendor_version"))
        if metrics.get("ats_tenant_vendor_version_source"):
            merged["ats_tenant_vendor_version_source"] = str(metrics.get("ats_tenant_vendor_version_source"))
        if metrics.get("ats_tenant_capability_profile"):
            merged["ats_tenant_capability_profile"] = str(metrics.get("ats_tenant_capability_profile"))
        if metrics.get("ats_tenant_capability_source"):
            merged["ats_tenant_capability_source"] = str(metrics.get("ats_tenant_capability_source"))
        if metrics.get("ats_tenant_capability_selected_path"):
            merged["ats_tenant_capability_selected_path"] = str(metrics.get("ats_tenant_capability_selected_path"))
        merged["ats_tenant_exception_observed"] = merged["ats_tenant_exception_observed"] or bool(
            metrics.get("ats_tenant_exception_observed")
        )
        merged["ats_tenant_incompatibility_observed"] = merged["ats_tenant_incompatibility_observed"] or bool(
            metrics.get("ats_tenant_incompatibility_observed")
        )
        if metrics.get("ats_tenant_incompatibility_kind"):
            merged["ats_tenant_incompatibility_kind"] = str(metrics.get("ats_tenant_incompatibility_kind"))
        if metrics.get("ats_tenant_incompatibility_log_path"):
            merged["ats_tenant_incompatibility_log_path"] = str(metrics.get("ats_tenant_incompatibility_log_path"))
        merged["ats_tenant_incompatibility_log_line"] = max(
            int(merged.get("ats_tenant_incompatibility_log_line", 0) or 0),
            int(metrics.get("ats_tenant_incompatibility_log_line", 0) or 0),
        )
        if metrics.get("ats_tenant_incompatibility_log_ref"):
            merged["ats_tenant_incompatibility_log_ref"] = str(metrics.get("ats_tenant_incompatibility_log_ref"))
        if metrics.get("ats_tenant_incompatibility_evidence_excerpt"):
            merged["ats_tenant_incompatibility_evidence_excerpt"] = str(
                metrics.get("ats_tenant_incompatibility_evidence_excerpt")
            )
        merged["provider_frame_detected"] = merged["provider_frame_detected"] or bool(
            metrics.get("provider_frame_detected")
        )
        merged["provider_frame_switch_used"] = merged["provider_frame_switch_used"] or bool(
            metrics.get("provider_frame_switch_used")
        )
        if metrics.get("provider_landing_state"):
            merged["provider_landing_state"] = str(metrics.get("provider_landing_state"))
        if metrics.get("provider_candidate_mode"):
            merged["provider_candidate_mode"] = str(metrics.get("provider_candidate_mode"))
        merged["provider_open_search_used"] = merged["provider_open_search_used"] or bool(
            metrics.get("provider_open_search_used")
        )
        if metrics.get("provider_open_search_outcome"):
            merged["provider_open_search_outcome"] = str(metrics.get("provider_open_search_outcome"))
        merged["provider_open_results_attempted"] = merged["provider_open_results_attempted"] or bool(
            metrics.get("provider_open_results_attempted")
        )
        if metrics.get("provider_open_results_outcome"):
            merged["provider_open_results_outcome"] = str(metrics.get("provider_open_results_outcome"))
        merged["search_recovery_used"] = merged["search_recovery_used"] or bool(metrics.get("search_recovery_used"))
        merged["search_recovery_attempts"] += int(metrics.get("search_recovery_attempts", 0) or 0)
        merged["search_recovery_queries"] = list(
            dict.fromkeys(
                [*merged.get("search_recovery_queries", []), *list(metrics.get("search_recovery_queries") or [])]
            )
        )
        merged["search_recovery_success"] = merged["search_recovery_success"] or bool(metrics.get("search_recovery_success"))
        merged["board_recovery_used"] = merged["board_recovery_used"] or bool(metrics.get("board_recovery_used"))
        merged["board_recovery_attempts"] += int(metrics.get("board_recovery_attempts", 0) or 0)
        merged["board_recovery_queries"] = list(
            dict.fromkeys([*merged.get("board_recovery_queries", []), *list(metrics.get("board_recovery_queries") or [])])
        )
        merged["board_recovery_success"] = merged["board_recovery_success"] or bool(metrics.get("board_recovery_success"))
        merged["board_recovery_candidate_count"] += int(metrics.get("board_recovery_candidate_count", 0) or 0)
        merged["board_recovery_candidate_snippet_available_count"] += int(
            metrics.get("board_recovery_candidate_snippet_available_count", 0) or 0
        )
        merged["board_recovery_target_accepted"] = merged["board_recovery_target_accepted"] or bool(
            metrics.get("board_recovery_target_accepted")
        )
        if metrics.get("board_recovery_target_rejected_reason"):
            merged["board_recovery_target_rejected_reason"] = str(metrics.get("board_recovery_target_rejected_reason"))
        if metrics.get("board_recovery_target_kind"):
            merged["board_recovery_target_kind"] = str(metrics.get("board_recovery_target_kind"))
        merged["greenhouse_custom_frontend_detected"] = merged["greenhouse_custom_frontend_detected"] or bool(
            metrics.get("greenhouse_custom_frontend_detected")
        )
        merged["greenhouse_job_id_hint_detected"] = merged["greenhouse_job_id_hint_detected"] or bool(
            metrics.get("greenhouse_job_id_hint_detected")
        )
        merged["greenhouse_source_token_detected"] = merged["greenhouse_source_token_detected"] or bool(
            metrics.get("greenhouse_source_token_detected")
        )
        merged["greenhouse_board_token_detected"] = merged["greenhouse_board_token_detected"] or bool(
            metrics.get("greenhouse_board_token_detected")
        )
        merged["board_recovery_llm_attempted"] = merged["board_recovery_llm_attempted"] or bool(
            metrics.get("board_recovery_llm_attempted")
        )
        merged["board_recovery_llm_invoked"] = merged["board_recovery_llm_invoked"] or bool(
            metrics.get("board_recovery_llm_invoked")
        )
        if metrics.get("board_recovery_llm_decision"):
            merged["board_recovery_llm_decision"] = str(metrics.get("board_recovery_llm_decision"))
        if metrics.get("board_recovery_llm_reason"):
            merged["board_recovery_llm_reason"] = str(metrics.get("board_recovery_llm_reason"))
        if metrics.get("board_recovery_llm_selected_url"):
            merged["board_recovery_llm_selected_url"] = str(metrics.get("board_recovery_llm_selected_url"))
        merged["board_recovery_llm_candidate_count"] += int(metrics.get("board_recovery_llm_candidate_count", 0) or 0)
        merged["board_recovery_prefer_current_surface"] = merged["board_recovery_prefer_current_surface"] or bool(
            metrics.get("board_recovery_prefer_current_surface")
        )
        if metrics.get("blocked_recovery_trigger"):
            merged["blocked_recovery_trigger"] = str(metrics.get("blocked_recovery_trigger"))
        if metrics.get("blocked_recovery_selected_url"):
            merged["blocked_recovery_selected_url"] = str(metrics.get("blocked_recovery_selected_url"))
        merged["recovery_override_applied"] = merged["recovery_override_applied"] or bool(
            metrics.get("recovery_override_applied")
        )
        if metrics.get("routing_target_selected"):
            merged["routing_target_selected"] = str(metrics.get("routing_target_selected"))
        if metrics.get("routing_target_kind"):
            merged["routing_target_kind"] = str(metrics.get("routing_target_kind"))
        merged["routing_same_surface_unlock"] = merged["routing_same_surface_unlock"] or bool(
            metrics.get("routing_same_surface_unlock")
        )
        merged["routing_scope_override_applied"] = merged["routing_scope_override_applied"] or bool(
            metrics.get("routing_scope_override_applied")
        )
        merged["routing_listing_surface_preference_applied"] = merged[
            "routing_listing_surface_preference_applied"
        ] or bool(metrics.get("routing_listing_surface_preference_applied"))
        if metrics.get("routing_preferred_surface_kind"):
            merged["routing_preferred_surface_kind"] = str(metrics.get("routing_preferred_surface_kind"))
        merged["routing_suppressed_detail_candidate_count"] = max(
            int(merged.get("routing_suppressed_detail_candidate_count", 0) or 0),
            int(metrics.get("routing_suppressed_detail_candidate_count", 0) or 0),
        )
        merged["public_hub_visible_job_anchor_count"] = max(
            int(merged.get("public_hub_visible_job_anchor_count", 0) or 0),
            int(metrics.get("public_hub_visible_job_anchor_count", 0) or 0),
        )
        merged["public_hub_scoped_listing_form_detected"] = merged["public_hub_scoped_listing_form_detected"] or bool(
            metrics.get("public_hub_scoped_listing_form_detected")
        )
        merged["public_hub_scoped_search_used"] = merged["public_hub_scoped_search_used"] or bool(
            metrics.get("public_hub_scoped_search_used")
        )
        merged["public_hub_global_search_suppressed"] = merged["public_hub_global_search_suppressed"] or bool(
            metrics.get("public_hub_global_search_suppressed")
        )
        if metrics.get("routing_handoff_result"):
            merged["routing_handoff_result"] = str(metrics.get("routing_handoff_result"))
        merged["routing_surface_changed"] = merged["routing_surface_changed"] or bool(
            metrics.get("routing_surface_changed")
        )
        if metrics.get("routing_origin_url"):
            merged["routing_origin_url"] = str(metrics.get("routing_origin_url"))
        if metrics.get("routing_post_navigation_url"):
            merged["routing_post_navigation_url"] = str(metrics.get("routing_post_navigation_url"))
        if metrics.get("routing_post_navigation_title"):
            merged["routing_post_navigation_title"] = str(metrics.get("routing_post_navigation_title"))
        merged["public_hub_dom_ats_scan_attempted"] = merged["public_hub_dom_ats_scan_attempted"] or bool(
            metrics.get("public_hub_dom_ats_scan_attempted")
        )
        if metrics.get("public_hub_dom_ats_scan_outcome"):
            merged["public_hub_dom_ats_scan_outcome"] = str(metrics.get("public_hub_dom_ats_scan_outcome"))
        merged["evidence_contradiction_planner_gate_triggered"] = merged[
            "evidence_contradiction_planner_gate_triggered"
        ] or bool(metrics.get("evidence_contradiction_planner_gate_triggered"))
        if metrics.get("routing_selected_candidate_reasons"):
            merged["routing_selected_candidate_reasons"] = [
                str(item) for item in metrics.get("routing_selected_candidate_reasons", []) if str(item)
            ]
        if metrics.get("effective_surface_mode"):
            merged["effective_surface_mode"] = str(metrics.get("effective_surface_mode"))
        merged["effective_surface_frame_count"] = max(
            int(merged.get("effective_surface_frame_count", 0) or 0),
            int(metrics.get("effective_surface_frame_count", 0) or 0),
        )
        if metrics.get("routed_surface_preflight_action"):
            merged["routed_surface_preflight_action"] = str(metrics.get("routed_surface_preflight_action"))
        merged["routed_surface_restore_before_planner"] = merged["routed_surface_restore_before_planner"] or bool(
            metrics.get("routed_surface_restore_before_planner")
        )
        if metrics.get("routed_surface_restore_before_planner_reason"):
            merged["routed_surface_restore_before_planner_reason"] = str(
                metrics.get("routed_surface_restore_before_planner_reason")
            )
        if metrics.get("routed_surface_restore_before_planner_url"):
            merged["routed_surface_restore_before_planner_url"] = str(
                metrics.get("routed_surface_restore_before_planner_url")
            )
        merged["routing_loop_prevented_count"] += int(metrics.get("routing_loop_prevented_count", 0) or 0)
        merged["visited_routing_urls"] = list(
            dict.fromkeys([*merged.get("visited_routing_urls", []), *list(metrics.get("visited_routing_urls") or [])])
        )
        merged["failed_routing_targets"] = list(
            dict.fromkeys([*merged.get("failed_routing_targets", []), *list(metrics.get("failed_routing_targets") or [])])
        )
        if metrics.get("routing_score_reasons"):
            merged["routing_score_reasons"] = [
                dict(item) for item in metrics.get("routing_score_reasons", []) if isinstance(item, dict)
            ]
        merged["ats_api_extraction_used"] = merged["ats_api_extraction_used"] or bool(metrics.get("ats_api_extraction_used"))
        merged["ats_api_hybrid_attempted"] += int(metrics.get("ats_api_hybrid_attempted", 0) or 0)
        merged["ats_api_hybrid_succeeded"] += int(metrics.get("ats_api_hybrid_succeeded", 0) or 0)
        merged["ats_api_hybrid_failed"] += int(metrics.get("ats_api_hybrid_failed", 0) or 0)
        merged["ats_api_hybrid_salvaged_captures"] += int(metrics.get("ats_api_hybrid_salvaged_captures", 0) or 0)
        merged["career_page_hybrid_extraction_used"] = merged["career_page_hybrid_extraction_used"] or bool(
            metrics.get("career_page_hybrid_extraction_used")
        )
    merged["packet_count"] = packet_count
    merged["planner_packet_count"] = planner_packets
    if len(git_shas) == 1:
        merged["git_sha"] = git_shas[0]
    elif len(git_shas) > 1:
        merged["git_sha"] = "multiple"
    return merged

def _current_peak_memory_mb() -> float:
    rss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if rss <= 0:
        return 0.0
    if rss > 10_000_000:
        return round(rss / (1024 * 1024), 2)
    return round(rss / 1024, 2)

def _record_llm_metrics(metrics: Dict[str, Any], metadata: Dict[str, Any] | None) -> None:
    payload = dict(metadata or {})
    usage_available = payload.get("usage_available")
    if usage_available is None:
        usage_available = "prompt_eval_count" in payload or "eval_count" in payload
    if usage_available or payload.get("usage_estimated"):
        metrics["llm_input_tokens"] += int(payload.get("prompt_eval_count", 0) or 0)
        metrics["llm_output_tokens"] += int(payload.get("eval_count", 0) or 0)
        if usage_available:
            metrics["llm_usage_available"] = True
    metrics["llm_usage_estimated"] = bool(metrics.get("llm_usage_estimated")) or bool(payload.get("usage_estimated"))
    usage_source = str(payload.get("usage_source") or "")
    if usage_source:
        existing_source = str(metrics.get("llm_usage_source") or "")
        if not existing_source or (existing_source == "unavailable" and usage_available):
            metrics["llm_usage_source"] = usage_source
        elif usage_source == "unavailable":
            pass
        elif existing_source != usage_source:
            metrics["llm_usage_source"] = "mixed"
    metrics["llm_prompt_eval_duration"] += int(payload.get("prompt_eval_duration", 0) or 0)
    metrics["llm_eval_duration"] += int(payload.get("eval_duration", 0) or 0)
    metrics["llm_load_duration"] += int(payload.get("load_duration", 0) or 0)
    metrics["llm_total_duration"] += int(payload.get("total_duration", 0) or 0)

def _llm_usage_snapshot(metadata: Dict[str, Any] | None, *, phase: str, step: int = 0) -> Dict[str, Any]:
    payload = dict(metadata or {})
    usage_available = payload.get("usage_available")
    if usage_available is None:
        usage_available = "prompt_eval_count" in payload or "eval_count" in payload
    return {
        "phase": phase[:64],
        "step": max(0, int(step or 0)),
        "prompt_tokens": int(payload.get("prompt_eval_count", 0) or 0),
        "output_tokens": int(payload.get("eval_count", 0) or 0),
        "usage_available": bool(usage_available),
        "usage_estimated": bool(payload.get("usage_estimated")),
        "usage_source": str(payload.get("usage_source") or ""),
        "prompt_eval_duration": int(payload.get("prompt_eval_duration", 0) or 0),
        "eval_duration": int(payload.get("eval_duration", 0) or 0),
        "load_duration": int(payload.get("load_duration", 0) or 0),
        "total_duration": int(payload.get("total_duration", 0) or 0),
    }

def _sanitize_base_url_for_telemetry(value: str) -> str:
    rendered = str(value or "").strip()
    if not rendered:
        return ""
    try:
        parsed = urlparse(rendered)
    except Exception:
        return ""
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}"

def _llm_runtime_snapshot(runtime: Dict[str, Any]) -> Dict[str, Any]:
    payload = dict(runtime or {})
    snapshot: Dict[str, Any] = {
        "backend": str(payload.get("backend") or ""),
        "model": str(payload.get("model") or ""),
        "timeout_seconds": int(payload.get("timeout_seconds", 0) or 0),
        "max_output_tokens": int(payload.get("max_output_tokens", 0) or 0),
        "temperature": float(payload.get("temperature", 0.0) or 0.0),
        "base_url_origin": _sanitize_base_url_for_telemetry(str(payload.get("base_url") or "")),
    }
    optional_int_fields = ("context_window_tokens", "top_k", "seed")
    optional_float_fields = ("top_p",)
    optional_bool_fields = ("flash_attention",)
    optional_str_fields = ("kv_cache_type", "structured_output_mode")
    for key in optional_int_fields:
        if payload.get(key) is not None:
            snapshot[key] = int(payload.get(key) or 0)
    for key in optional_float_fields:
        if payload.get(key) is not None:
            snapshot[key] = float(payload.get(key) or 0.0)
    for key in optional_bool_fields:
        if payload.get(key) is not None:
            snapshot[key] = bool(payload.get(key))
    for key in optional_str_fields:
        if payload.get(key):
            snapshot[key] = str(payload.get(key) or "")
    return snapshot


_DEBUG_CAPTURE_REDACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer|basic)\s+)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)([?&](?:api[_-]?key|token|access_token|refresh_token|session_token)=)[^&\s]+"), r"\1[REDACTED]"),
    (
        re.compile(
            r'(?i)("?(?:api[_-]?key|token|access_token|refresh_token|session_token|cookie|authorization)"?\s*:\s*")[^"]*(")'
        ),
        r"\1[REDACTED]\2",
    ),
    (re.compile(r"(?i)(cookie\s*[:=]\s*)[^\r\n]+"), r"\1[REDACTED]"),
    (re.compile(r'(?i)("?data_base64"?\s*:\s*")[^"]*(")'), r'\1[REDACTED_IMAGE_BYTES]\2'),
    (re.compile(r"(?i)data:[^;]{1,80};base64,[A-Za-z0-9+/=]+"), "[REDACTED_DATA_URL]"),
    (re.compile(r"\b[A-Za-z0-9+/]{256,}={0,2}\b"), "[REDACTED_LONG_BASE64]"),
)


def _sanitize_llm_debug_text(value: str | None, *, max_chars: int) -> Dict[str, Any]:
    raw = str(value or "")
    sanitized = raw
    for pattern, replacement in _DEBUG_CAPTURE_REDACTIONS:
        sanitized = pattern.sub(replacement, sanitized)
    normalized = _normalize_text(sanitized)
    truncated = False
    if max_chars > 0 and len(normalized) > max_chars:
        normalized = normalized[:max_chars].rstrip() + " [TRUNCATED]"
        truncated = True
    return {
        "text": normalized,
        "raw_chars": len(raw),
        "sanitized_chars": len(normalized),
        "truncated": truncated,
    }


def _planner_image_debug_summary(images: Iterable[Dict[str, Any]] | None) -> Dict[str, Any]:
    summaries: List[Dict[str, Any]] = []
    for item in images or []:
        if not isinstance(item, dict):
            continue
        data_base64 = str(item.get("data_base64") or "")
        byte_count = int(item.get("byte_count", 0) or 0)
        if byte_count <= 0 and data_base64:
            byte_count = max(0, (len(data_base64.rstrip("=")) * 3) // 4)
        summaries.append(
            {
                "capture_role": str(item.get("capture_role") or "")[:32],
                "mime_type": str(item.get("mime_type") or "")[:64],
                "byte_count": byte_count,
                "width": int(item.get("width", 0) or 0),
                "height": int(item.get("height", 0) or 0),
            }
        )
    return {
        "image_count": len(summaries),
        "image_byte_counts": [int(item.get("byte_count", 0) or 0) for item in summaries],
        "images": summaries,
    }

def _append_llm_usage_snapshot(metrics: Dict[str, Any], key: str, snapshot: Dict[str, Any], *, limit: int = 24) -> None:
    values = [dict(item) for item in metrics.get(key, []) if isinstance(item, dict)]
    values.append(dict(snapshot))
    metrics[key] = values[-limit:]

def _merge_int_dicts(target: Dict[str, int], source: Dict[str, Any]) -> Dict[str, int]:
    merged = dict(target)
    for key, value in dict(source or {}).items():
        name = str(key or "").strip()
        if not name:
            continue
        merged[name] = int(merged.get(name, 0) or 0) + int(value or 0)
    return merged

def _merge_unique_str_lists(existing: Iterable[Any], incoming: Iterable[Any], *, limit: int = 24) -> List[str]:
    values = [str(item) for item in existing if str(item)]
    for item in incoming:
        text = str(item)
        if text and text not in values:
            values.append(text)
    if limit > 0:
        return values[-limit:]
    return values

def _merge_list_of_dicts(
    existing: Iterable[Any],
    incoming: Iterable[Any],
    *,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    values = [dict(item) for item in existing if isinstance(item, dict)]
    values.extend(dict(item) for item in incoming if isinstance(item, dict))
    if limit > 0:
        return values[-limit:]
    return values

def curator_trace_log_path(config: Dict[str, Any], run_date: str, *, trace_label: str | None = None) -> Path:
    suffix = _sanitize_trace_label(trace_label)
    filename = f"{run_date}_curator_gemma_trace"
    if suffix:
        filename = f"{filename}_{suffix}"
    return resolve_profile_output_dir(config, "logs_dir") / f"{filename}.jsonl"

def curator_packet_trace_log_path(config: Dict[str, Any], run_date: str, *, trace_label: str | None = None) -> Path:
    suffix = _sanitize_trace_label(trace_label)
    filename = f"{run_date}_curator_packet_trace"
    if suffix:
        filename = f"{filename}_{suffix}"
    return resolve_profile_output_dir(config, "logs_dir") / f"{filename}.jsonl"


def curator_llm_debug_log_path(config: Dict[str, Any], run_date: str, *, trace_label: str | None = None) -> Path:
    suffix = _sanitize_trace_label(trace_label)
    filename = f"{run_date}_curator_llm_debug"
    if suffix:
        filename = f"{filename}_{suffix}"
    return resolve_profile_output_dir(config, "logs_dir") / f"{filename}.jsonl"

def _append_jsonl(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _append_curator_llm_debug_record(
    config: Dict[str, Any],
    run_date: str,
    payload: Dict[str, Any],
    *,
    trace_label: str | None = None,
) -> Path:
    path = curator_llm_debug_log_path(config, run_date, trace_label=trace_label)
    _append_jsonl(path, payload)
    return path

def _trace_from_packet_result(run_date: str, packet: Dict[str, Any]) -> GemmaInvocationTrace | None:
    metrics = dict(packet.get("metrics") or {})
    if (
        not metrics.get("planner_attempted")
        and not metrics.get("planner_invoked")
        and not metrics.get("discovery_planner_attempted")
        and not metrics.get("discovery_planner_invoked")
    ):
        return None
    captures = list(packet.get("captures") or [])
    capture = captures[0] if captures else {}
    target_url = str(capture.get("job_url") or packet.get("target_url") or "")
    return GemmaInvocationTrace(
        git_sha=str(packet.get("git_sha") or metrics.get("git_sha") or _current_app_git_sha()),
        run_date=run_date,
        step_cap=int(metrics.get("step_cap", 0) or 0),
        packet_id=str(packet.get("packet_id") or ""),
        packet_type=str(packet.get("packet_type") or ""),
        target_url=target_url,
        hostname=_hostname_for_url(target_url),
        deterministic_failure_reasons=list(metrics.get("deterministic_failure_reasons") or []),
        planner_attempted=bool(metrics.get("planner_attempted")),
        gemma_invoked=bool(metrics.get("planner_invoked")),
        planner_failure_reason=str(metrics.get("planner_failure_reason") or ""),
        planner_steps=int(metrics.get("planner_steps", 0) or 0),
        planner_stop_reason=str(metrics.get("planner_stop_reason") or ""),
        planner_actions=[dict(item) for item in metrics.get("planner_actions", []) if isinstance(item, dict)],
        planner_candidate_actions=[dict(item) for item in metrics.get("planner_candidate_actions", []) if isinstance(item, dict)],
        planner_action_rationale=str(metrics.get("planner_action_rationale") or ""),
        planner_surface_belief=str(metrics.get("planner_surface_belief") or ""),
        planner_missed_opportunity_flags=[str(item) for item in metrics.get("planner_missed_opportunity_flags", []) if str(item)],
        planner_stop_reason_detail=str(metrics.get("planner_stop_reason_detail") or ""),
        planner_blocked_action_reason=str(metrics.get("planner_blocked_action_reason") or ""),
        planner_target_kind=str(metrics.get("planner_target_kind") or ""),
        planner_repeated_target_count=int(metrics.get("planner_repeated_target_count", 0) or 0),
        planner_visible_evidence_summary=dict(metrics.get("planner_visible_evidence_summary") or {}),
        planner_phase_timings_ms={str(key): int(value or 0) for key, value in dict(metrics.get("planner_phase_timings_ms") or {}).items()},
        planner_llm_calls=[dict(item) for item in metrics.get("planner_llm_calls", []) if isinstance(item, dict)],
        planner_multimodal_attempted=bool(metrics.get("planner_multimodal_attempted")),
        planner_multimodal_used=bool(metrics.get("planner_multimodal_used")),
        planner_multimodal_backend_supported=bool(metrics.get("planner_multimodal_backend_supported")),
        planner_visual_snapshot_count=int(metrics.get("planner_visual_snapshot_count", 0) or 0),
        planner_visual_fallback_reason=str(metrics.get("planner_visual_fallback_reason") or ""),
        selected_targets=[str(item) for item in metrics.get("selected_targets", []) if str(item)],
        llm_input_tokens=int(metrics.get("llm_input_tokens", 0) or 0),
        llm_output_tokens=int(metrics.get("llm_output_tokens", 0) or 0),
        llm_usage_available=bool(metrics.get("llm_usage_available")),
        llm_usage_source=str(metrics.get("llm_usage_source") or ""),
        llm_usage_estimated=bool(metrics.get("llm_usage_estimated")),
        llm_prompt_eval_duration=int(metrics.get("llm_prompt_eval_duration", 0) or 0),
        llm_eval_duration=int(metrics.get("llm_eval_duration", 0) or 0),
        llm_load_duration=int(metrics.get("llm_load_duration", 0) or 0),
        llm_total_duration=int(metrics.get("llm_total_duration", 0) or 0),
        llm_debug_capture_enabled=bool(metrics.get("llm_debug_capture_enabled")),
        llm_debug_capture_path=str(metrics.get("llm_debug_capture_path") or ""),
        llm_debug_capture_recorded=bool(metrics.get("llm_debug_capture_recorded")),
        wall_seconds=float(metrics.get("wall_seconds", 0.0) or 0.0),
        peak_memory_mb=float(metrics.get("peak_memory_mb", 0.0) or 0.0),
        final_status=str(packet.get("status") or ""),
        result_class=str(packet.get("result_class") or metrics.get("packet_result_class") or ""),
        blocked_reason=str(packet.get("reason") or ""),
        browser_backend_primary=str(metrics.get("browser_backend_primary") or ""),
        browser_backend_final=str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
        browser_backend_fallback_used=bool(metrics.get("browser_backend_fallback_used")),
        browser_backend_fallback_attempts=int(metrics.get("browser_backend_fallback_attempts", 0) or 0),
        browser_backend_fallback_reason=str(metrics.get("browser_backend_fallback_reason") or ""),
        browser_backend_fallback_skipped_reason=str(metrics.get("browser_backend_fallback_skipped_reason") or ""),
        mcp_contention_retry_attempted=bool(metrics.get("mcp_contention_retry_attempted")),
        mcp_contention_retry_count=int(metrics.get("mcp_contention_retry_count", 0) or 0),
        mcp_cooldown_started=bool(metrics.get("mcp_cooldown_started")),
        mcp_cooldown_bypassed_primary=bool(metrics.get("mcp_cooldown_bypassed_primary")),
        browserless_promoted_early=bool(metrics.get("browserless_promoted_early")),
        bot_detection_detected=bool(metrics.get("bot_detection_detected")),
        bot_detection_reason=str(metrics.get("bot_detection_reason") or ""),
        bot_detection_signals=[str(item) for item in metrics.get("bot_detection_signals", []) if str(item)],
        provider_unavailable_detected=bool(metrics.get("provider_unavailable_detected")),
        provider_unavailable_reason=str(metrics.get("provider_unavailable_reason") or ""),
        provider_unavailable_url=str(metrics.get("provider_unavailable_url") or ""),
        provider_unavailable_recovery_attempted=bool(metrics.get("provider_unavailable_recovery_attempted")),
        provider_unavailable_recovery_outcome=str(metrics.get("provider_unavailable_recovery_outcome") or ""),
        provider_unavailable_recovery_selected_url=str(metrics.get("provider_unavailable_recovery_selected_url") or ""),
        provider_unavailable_original_target_url=str(metrics.get("provider_unavailable_original_target_url") or ""),
        ats_tenant_capability_lookup_attempted=bool(metrics.get("ats_tenant_capability_lookup_attempted")),
        ats_tenant_capability_cache_hit=bool(metrics.get("ats_tenant_capability_cache_hit")),
        ats_tenant_capability_probe_attempted=bool(metrics.get("ats_tenant_capability_probe_attempted")),
        ats_tenant_capability_probe_outcome=str(metrics.get("ats_tenant_capability_probe_outcome") or ""),
        ats_tenant_vendor_version=str(metrics.get("ats_tenant_vendor_version") or ""),
        ats_tenant_vendor_version_source=str(metrics.get("ats_tenant_vendor_version_source") or ""),
        ats_tenant_capability_profile=str(metrics.get("ats_tenant_capability_profile") or ""),
        ats_tenant_capability_source=str(metrics.get("ats_tenant_capability_source") or ""),
        ats_tenant_capability_selected_path=str(metrics.get("ats_tenant_capability_selected_path") or ""),
        ats_tenant_exception_observed=bool(metrics.get("ats_tenant_exception_observed")),
        ats_tenant_incompatibility_observed=bool(metrics.get("ats_tenant_incompatibility_observed")),
        ats_tenant_incompatibility_kind=str(metrics.get("ats_tenant_incompatibility_kind") or ""),
        ats_tenant_incompatibility_log_path=str(metrics.get("ats_tenant_incompatibility_log_path") or ""),
        ats_tenant_incompatibility_log_line=int(metrics.get("ats_tenant_incompatibility_log_line", 0) or 0),
        ats_tenant_incompatibility_log_ref=str(metrics.get("ats_tenant_incompatibility_log_ref") or ""),
        ats_tenant_incompatibility_evidence_excerpt=str(metrics.get("ats_tenant_incompatibility_evidence_excerpt") or ""),
        auth_surface_detected=bool(metrics.get("auth_surface_detected")),
        auth_surface_reason=str(metrics.get("auth_surface_reason") or ""),
        surface_classification_confidence=float(metrics.get("surface_classification_confidence", 0.0) or 0.0),
        surface_classification_reason=str(metrics.get("surface_classification_reason") or ""),
        provider_frame_detected=bool(metrics.get("provider_frame_detected")),
        provider_frame_switch_used=bool(metrics.get("provider_frame_switch_used")),
        provider_landing_state=str(metrics.get("provider_landing_state") or ""),
        provider_candidate_mode=str(metrics.get("provider_candidate_mode") or ""),
        provider_open_search_used=bool(metrics.get("provider_open_search_used")),
        provider_open_search_outcome=str(metrics.get("provider_open_search_outcome") or ""),
        provider_open_results_attempted=bool(metrics.get("provider_open_results_attempted")),
        provider_open_results_outcome=str(metrics.get("provider_open_results_outcome") or ""),
        search_recovery_used=bool(metrics.get("search_recovery_used")),
        search_recovery_attempts=int(metrics.get("search_recovery_attempts", 0) or 0),
        search_recovery_queries=[str(item) for item in metrics.get("search_recovery_queries", []) if str(item)],
        search_recovery_success=bool(metrics.get("search_recovery_success")),
        board_recovery_used=bool(metrics.get("board_recovery_used")),
        board_recovery_attempts=int(metrics.get("board_recovery_attempts", 0) or 0),
        board_recovery_queries=[str(item) for item in metrics.get("board_recovery_queries", []) if str(item)],
        board_recovery_success=bool(metrics.get("board_recovery_success")),
        board_recovery_candidate_count=int(metrics.get("board_recovery_candidate_count", 0) or 0),
        board_recovery_candidate_snippet_available_count=int(
            metrics.get("board_recovery_candidate_snippet_available_count", 0) or 0
        ),
        board_recovery_target_accepted=bool(metrics.get("board_recovery_target_accepted")),
        board_recovery_target_rejected_reason=str(metrics.get("board_recovery_target_rejected_reason") or ""),
        board_recovery_target_kind=str(metrics.get("board_recovery_target_kind") or ""),
        greenhouse_custom_frontend_detected=bool(metrics.get("greenhouse_custom_frontend_detected")),
        greenhouse_job_id_hint_detected=bool(metrics.get("greenhouse_job_id_hint_detected")),
        greenhouse_source_token_detected=bool(metrics.get("greenhouse_source_token_detected")),
        greenhouse_board_token_detected=bool(metrics.get("greenhouse_board_token_detected")),
        board_recovery_llm_attempted=bool(metrics.get("board_recovery_llm_attempted")),
        board_recovery_llm_invoked=bool(metrics.get("board_recovery_llm_invoked")),
        board_recovery_llm_decision=str(metrics.get("board_recovery_llm_decision") or ""),
        board_recovery_llm_reason=str(metrics.get("board_recovery_llm_reason") or ""),
        board_recovery_llm_selected_url=str(metrics.get("board_recovery_llm_selected_url") or ""),
        board_recovery_llm_candidate_count=int(metrics.get("board_recovery_llm_candidate_count", 0) or 0),
        board_recovery_prefer_current_surface=bool(metrics.get("board_recovery_prefer_current_surface")),
        blocked_recovery_trigger=str(metrics.get("blocked_recovery_trigger") or ""),
        blocked_recovery_selected_url=str(metrics.get("blocked_recovery_selected_url") or ""),
        recovery_override_applied=bool(metrics.get("recovery_override_applied")),
        routing_target_selected=str(metrics.get("routing_target_selected") or ""),
        routing_target_kind=str(metrics.get("routing_target_kind") or ""),
        routing_same_surface_unlock=bool(metrics.get("routing_same_surface_unlock")),
        routing_scope_override_applied=bool(metrics.get("routing_scope_override_applied")),
        routing_listing_surface_preference_applied=bool(metrics.get("routing_listing_surface_preference_applied")),
        routing_preferred_surface_kind=str(metrics.get("routing_preferred_surface_kind") or ""),
        routing_suppressed_detail_candidate_count=int(metrics.get("routing_suppressed_detail_candidate_count", 0) or 0),
        public_hub_visible_job_anchor_count=int(metrics.get("public_hub_visible_job_anchor_count", 0) or 0),
        public_hub_scoped_listing_form_detected=bool(metrics.get("public_hub_scoped_listing_form_detected")),
        public_hub_scoped_search_used=bool(metrics.get("public_hub_scoped_search_used")),
        public_hub_global_search_suppressed=bool(metrics.get("public_hub_global_search_suppressed")),
        routing_handoff_result=str(metrics.get("routing_handoff_result") or ""),
        routing_surface_changed=bool(metrics.get("routing_surface_changed")),
        routing_origin_url=str(metrics.get("routing_origin_url") or ""),
        routing_post_navigation_url=str(metrics.get("routing_post_navigation_url") or ""),
        routing_post_navigation_title=str(metrics.get("routing_post_navigation_title") or ""),
        routing_selected_candidate_reasons=[
            str(item) for item in metrics.get("routing_selected_candidate_reasons", []) if str(item)
        ],
        effective_surface_mode=str(metrics.get("effective_surface_mode") or ""),
        effective_surface_frame_count=int(metrics.get("effective_surface_frame_count", 0) or 0),
        routed_surface_preflight_action=str(metrics.get("routed_surface_preflight_action") or ""),
        routed_surface_restore_before_planner=bool(metrics.get("routed_surface_restore_before_planner")),
        routed_surface_restore_before_planner_reason=str(
            metrics.get("routed_surface_restore_before_planner_reason") or ""
        ),
        routed_surface_restore_before_planner_url=str(
            metrics.get("routed_surface_restore_before_planner_url") or ""
        ),
        routing_loop_prevented_count=int(metrics.get("routing_loop_prevented_count", 0) or 0),
        visited_routing_urls=[str(item) for item in metrics.get("visited_routing_urls", []) if str(item)],
        failed_routing_targets=[str(item) for item in metrics.get("failed_routing_targets", []) if str(item)],
        routing_score_reasons=[dict(item) for item in metrics.get("routing_score_reasons", []) if isinstance(item, dict)],
        extraction_quality=dict(metrics.get("extraction_quality") or {}),
        listing_urls_filtered=int(metrics.get("listing_urls_filtered", 0) or 0),
        listing_filter_reason_counts={
            str(key): int(value or 0) for key, value in dict(metrics.get("listing_filter_reason_counts") or {}).items()
        },
        public_hub_dom_ats_scan_attempted=bool(metrics.get("public_hub_dom_ats_scan_attempted")),
        public_hub_dom_ats_scan_outcome=str(metrics.get("public_hub_dom_ats_scan_outcome") or ""),
        evidence_contradiction_planner_gate_triggered=bool(metrics.get("evidence_contradiction_planner_gate_triggered")),
        listing_discovery_rounds=int(metrics.get("listing_discovery_rounds", 0) or 0),
        listing_candidate_budget_initial=int(metrics.get("listing_candidate_budget_initial", 0) or 0),
        listing_candidate_budget_final=int(metrics.get("listing_candidate_budget_final", 0) or 0),
        listing_urls_discovered_total=int(metrics.get("listing_urls_discovered_total", 0) or 0),
        listing_urls_seen_total=int(metrics.get("listing_urls_seen_total", 0) or 0),
        listing_discovery_expanded=bool(metrics.get("listing_discovery_expanded")),
        listing_discovery_stop_reason=str(metrics.get("listing_discovery_stop_reason") or ""),
        listing_collection_mode_last=str(metrics.get("listing_collection_mode_last") or ""),
        ats_router_stage=str(metrics.get("ats_router_stage") or ""),
        ats_router_strategy=str(metrics.get("ats_router_strategy") or ""),
        ats_router_platform=str(metrics.get("ats_router_platform") or ""),
        ats_router_match_reason=str(metrics.get("ats_router_match_reason") or ""),
        ats_router_target_url=str(metrics.get("ats_router_target_url") or ""),
        ats_router_probe_failure_reason=str(metrics.get("ats_router_probe_failure_reason") or ""),
        frontend_provider=str(metrics.get("frontend_provider") or ""),
        frontend_provider_match_stage=str(metrics.get("frontend_provider_match_stage") or ""),
        frontend_provider_confidence=float(metrics.get("frontend_provider_confidence", 0.0) or 0.0),
        frontend_provider_strategy=str(metrics.get("frontend_provider_strategy") or ""),
        slug=str(metrics.get("slug") or ""),
        slug_source=str(metrics.get("slug_source") or ""),
        slug_normalized=str(metrics.get("slug_normalized") or ""),
        direct_api_pivot_attempted=bool(metrics.get("direct_api_pivot_attempted")),
        direct_api_pivot_used=bool(metrics.get("direct_api_pivot_used")),
        direct_api_pivot_protocol=str(metrics.get("direct_api_pivot_protocol") or ""),
        direct_job_link_ats_attempted=bool(metrics.get("direct_job_link_ats_attempted")),
        direct_job_link_ats_used=bool(metrics.get("direct_job_link_ats_used")),
        direct_job_link_ats_platform=str(metrics.get("direct_job_link_ats_platform") or ""),
        network_detection_attempted=bool(metrics.get("network_detection_attempted")),
        network_detection_used=bool(metrics.get("network_detection_used")),
        career_page_early_planner_escalation=bool(metrics.get("career_page_early_planner_escalation")),
        career_page_early_planner_reason=str(metrics.get("career_page_early_planner_reason") or ""),
        vanity_ats_inference_attempted=bool(metrics.get("vanity_ats_inference_attempted")),
        vanity_ats_inference_stage=str(metrics.get("vanity_ats_inference_stage") or ""),
        vanity_ats_inference_platform=str(metrics.get("vanity_ats_inference_platform") or ""),
        vanity_ats_inference_used=bool(metrics.get("vanity_ats_inference_used")),
        vanity_ats_inference_failure_reason=str(metrics.get("vanity_ats_inference_failure_reason") or ""),
        ats_cache_lookup_attempted=bool(metrics.get("ats_cache_lookup_attempted")),
        ats_cache_hit=bool(metrics.get("ats_cache_hit")),
        ats_cache_platform=str(metrics.get("ats_cache_platform") or ""),
        ats_cache_used_for_pivot=bool(metrics.get("ats_cache_used_for_pivot")),
        ats_cache_conflict_detected=bool(metrics.get("ats_cache_conflict_detected")),
        ats_cache_refreshed=bool(metrics.get("ats_cache_refreshed")),
        first_job_ats_pivot_attempted=bool(metrics.get("first_job_ats_pivot_attempted")),
        first_job_ats_pivot_used=bool(metrics.get("first_job_ats_pivot_used")),
        first_job_ats_pivot_platform=str(metrics.get("first_job_ats_pivot_platform") or ""),
        first_job_ats_pivot_source_url=str(metrics.get("first_job_ats_pivot_source_url") or ""),
        first_job_ats_pivot_failure_reason=str(metrics.get("first_job_ats_pivot_failure_reason") or ""),
        post_route_ats_pivot_reason=str(metrics.get("post_route_ats_pivot_reason") or ""),
        recovered_ats_target=str(metrics.get("recovered_ats_target") or ""),
        recovered_ats_platform=str(metrics.get("recovered_ats_platform") or ""),
        workday_api_fetch_attempted=bool(metrics.get("workday_api_fetch_attempted")),
        workday_api_fetch_succeeded=bool(metrics.get("workday_api_fetch_succeeded")),
        workday_api_fetch_failed=bool(metrics.get("workday_api_fetch_failed")),
        ats_api_session_bootstrap_succeeded=bool(metrics.get("ats_api_session_bootstrap_succeeded")),
        workday_api_block_reason=str(metrics.get("workday_api_block_reason") or ""),
        workday_api_jobs_found=int(metrics.get("workday_api_jobs_found", 0) or 0),
        workday_api_query=str(metrics.get("workday_api_query") or ""),
        workday_api_pages_fetched=int(metrics.get("workday_api_pages_fetched", 0) or 0),
        workday_api_fallback_to_browser=bool(metrics.get("workday_api_fallback_to_browser")),
        ats_api_response_snapshot_persisted=bool(metrics.get("ats_api_response_snapshot_persisted")),
        ats_api_response_snapshot_bytes=int(metrics.get("ats_api_response_snapshot_bytes", 0) or 0),
        ats_api_response_snapshot_truncated=bool(metrics.get("ats_api_response_snapshot_truncated")),
        detail_fetch_attempted=int(metrics.get("detail_fetch_attempted", 0) or 0),
        detail_fetch_succeeded=int(metrics.get("detail_fetch_succeeded", 0) or 0),
        detail_fetch_failed=int(metrics.get("detail_fetch_failed", 0) or 0),
        detail_enrichment_budget_exhausted=bool(metrics.get("detail_enrichment_budget_exhausted")),
        detail_surface_provider=str(metrics.get("detail_surface_provider") or ""),
        detail_fallback_mode=str(metrics.get("detail_fallback_mode") or ""),
        detail_fallback_guard_triggered=bool(metrics.get("detail_fallback_guard_triggered")),
        detail_fallback_terminal_reason=str(metrics.get("detail_fallback_terminal_reason") or ""),
        detail_fallback_content_seeded=bool(metrics.get("detail_fallback_content_seeded")),
        detail_fallback_extraction_strategy=str(metrics.get("detail_fallback_extraction_strategy") or ""),
        detail_planner_allowed=bool(metrics.get("detail_planner_allowed")),
        detail_planner_invoked=bool(metrics.get("detail_planner_invoked")),
        detail_planner_stop_reason=str(metrics.get("detail_planner_stop_reason") or ""),
        detail_planner_shadow_dom_checked=bool(metrics.get("detail_planner_shadow_dom_checked")),
        detail_planner_shadow_dom_detected=bool(metrics.get("detail_planner_shadow_dom_detected")),
        detail_salvage_attempted=bool(metrics.get("detail_salvage_attempted")),
        detail_salvage_used=bool(metrics.get("detail_salvage_used")),
        detail_salvage_source=str(metrics.get("detail_salvage_source") or ""),
        detail_navigation_targets_exhausted=[
            str(item) for item in metrics.get("detail_navigation_targets_exhausted", []) if str(item)
        ],
        detail_fallback_description_ready=bool(metrics.get("detail_fallback_description_ready")),
        detail_fallback_degraded_reason=str(metrics.get("detail_fallback_degraded_reason") or ""),
        detail_fallback_page_loaded_but_content_missing=bool(
            metrics.get("detail_fallback_page_loaded_but_content_missing")
        ),
        routed_surface_unused_matched_actions=[
            str(item) for item in metrics.get("routed_surface_unused_matched_actions", []) if str(item)
        ],
        zero_candidate_route_recovery_attempted=bool(metrics.get("zero_candidate_route_recovery_attempted")),
        zero_candidate_route_recovery_used=bool(metrics.get("zero_candidate_route_recovery_used")),
        zero_candidate_route_recovery_outcome=str(metrics.get("zero_candidate_route_recovery_outcome") or ""),
        zero_candidate_route_recovery_strategy=str(metrics.get("zero_candidate_route_recovery_strategy") or ""),
        browserless_runtime_unhealthy_count=int(metrics.get("browserless_runtime_unhealthy_count", 0) or 0),
        playwright_mcp_runtime_unhealthy_count=int(
            metrics.get("playwright_mcp_runtime_unhealthy_count", 0) or 0
        ),
        validated_captures=int(metrics.get("validated_captures", 0) or 0),
        duplicate_skips=int(metrics.get("duplicate_skips", 0) or 0),
        duplicates_skipped_pre_detail=int(metrics.get("duplicates_skipped_pre_detail", 0) or 0),
        discovery_planner_attempted=bool(metrics.get("discovery_planner_attempted")),
        discovery_planner_invoked=bool(metrics.get("discovery_planner_invoked")),
        discovery_planner_steps=int(metrics.get("discovery_planner_steps", 0) or 0),
        discovery_planner_actions=[
            dict(item) for item in metrics.get("discovery_planner_actions", []) if isinstance(item, dict)
        ],
        discovery_planner_candidate_actions=[
            dict(item) for item in metrics.get("discovery_planner_candidate_actions", []) if isinstance(item, dict)
        ],
        discovery_planner_action_rationale=str(metrics.get("discovery_planner_action_rationale") or ""),
        discovery_planner_surface_belief=str(metrics.get("discovery_planner_surface_belief") or ""),
        discovery_planner_query_variants_tried=[
            dict(item) for item in metrics.get("discovery_planner_query_variants_tried", []) if isinstance(item, dict)
        ],
        discovery_planner_missed_opportunity_flags=[
            str(item) for item in metrics.get("discovery_planner_missed_opportunity_flags", []) if str(item)
        ],
        discovery_visible_filter_groups=[
            dict(item) for item in metrics.get("discovery_visible_filter_groups", []) if isinstance(item, dict)
        ],
        discovery_visible_evidence_summary=dict(metrics.get("discovery_visible_evidence_summary") or {}),
        discovery_planner_stop_reason_detail=str(metrics.get("discovery_planner_stop_reason_detail") or ""),
        discovery_filter_match_quality=[
            dict(item) for item in metrics.get("discovery_filter_match_quality", []) if isinstance(item, dict)
        ],
        discovery_candidate_rejection_breakdown_pre_llm={
            str(key): int(value or 0)
            for key, value in dict(metrics.get("discovery_candidate_rejection_breakdown_pre_llm") or {}).items()
        },
        discovery_phase_timings_ms={
            str(key): int(value or 0) for key, value in dict(metrics.get("discovery_phase_timings_ms") or {}).items()
        },
        discovery_planner_llm_calls=[
            dict(item) for item in metrics.get("discovery_planner_llm_calls", []) if isinstance(item, dict)
        ],
        discovery_planner_multimodal_attempted=bool(metrics.get("discovery_planner_multimodal_attempted")),
        discovery_planner_multimodal_used=bool(metrics.get("discovery_planner_multimodal_used")),
        discovery_planner_multimodal_backend_supported=bool(metrics.get("discovery_planner_multimodal_backend_supported")),
        discovery_planner_visual_snapshot_count=int(metrics.get("discovery_planner_visual_snapshot_count", 0) or 0),
        discovery_planner_visual_fallback_reason=str(metrics.get("discovery_planner_visual_fallback_reason") or ""),
        routed_surface_escalated_to_discovery_planner=bool(
            metrics.get("routed_surface_escalated_to_discovery_planner")
        ),
        routed_surface_escalation_reason=str(metrics.get("routed_surface_escalation_reason") or ""),
        routed_surface_state=str(metrics.get("routed_surface_state") or ""),
        routed_surface_planner_eligible=bool(metrics.get("routed_surface_planner_eligible")),
        routed_surface_planner_trigger=str(metrics.get("routed_surface_planner_trigger") or ""),
        discovery_preflight_cycles=int(metrics.get("discovery_preflight_cycles", 0) or 0),
        discovery_preflight_steps=int(metrics.get("discovery_preflight_steps", 0) or 0),
        discovery_preflight_replanned=bool(metrics.get("discovery_preflight_replanned")),
        discovery_preflight_reveal_clicks=int(metrics.get("discovery_preflight_reveal_clicks", 0) or 0),
        discovery_preflight_scrolls=int(metrics.get("discovery_preflight_scrolls", 0) or 0),
        discovery_replan_attempted=bool(metrics.get("discovery_replan_attempted")),
        discovery_replan_trigger_reason=str(metrics.get("discovery_replan_trigger_reason") or ""),
        discovery_replan_planner_bypassed=bool(metrics.get("discovery_replan_planner_bypassed")),
        discovery_replan_selected_action=str(metrics.get("discovery_replan_selected_action") or ""),
        discovery_recovery_shortcut_used=bool(metrics.get("discovery_recovery_shortcut_used")),
        discovery_recovery_shortcut_reason=str(metrics.get("discovery_recovery_shortcut_reason") or ""),
        discovery_recovery_shortcut_action=str(metrics.get("discovery_recovery_shortcut_action") or ""),
        discovery_filter_actions_attempted=int(metrics.get("discovery_filter_actions_attempted", 0) or 0),
        discovery_filter_actions_effective=int(metrics.get("discovery_filter_actions_effective", 0) or 0),
        discovery_last_filter_type=str(metrics.get("discovery_last_filter_type") or ""),
        discovery_last_filter_value=str(metrics.get("discovery_last_filter_value") or ""),
        discovery_actions_attempted=int(metrics.get("discovery_actions_attempted", 0) or 0),
        discovery_actions_effective=int(metrics.get("discovery_actions_effective", 0) or 0),
        discovery_actions_ineffective=int(metrics.get("discovery_actions_ineffective", 0) or 0),
        discovery_actions_invalid=int(metrics.get("discovery_actions_invalid", 0) or 0),
        discovery_action_outcome=str(metrics.get("discovery_action_outcome") or ""),
        discovery_last_invalid_reason=str(metrics.get("discovery_last_invalid_reason") or ""),
        discovery_surface_changed=bool(metrics.get("discovery_surface_changed")),
        discovery_decision_overridden=bool(metrics.get("discovery_decision_overridden")),
        discovery_override_reason=str(metrics.get("discovery_override_reason") or ""),
        discovery_candidate_title_overlap=float(metrics.get("discovery_candidate_title_overlap", 1.0) or 1.0),
        discovery_search_submission_method=str(metrics.get("discovery_search_submission_method") or ""),
        discovery_search_queries=[str(item) for item in metrics.get("discovery_search_queries", []) if str(item)],
        discovery_last_search_query=str(metrics.get("discovery_last_search_query") or ""),
        failed_discovery_actions=[str(item) for item in metrics.get("failed_discovery_actions", []) if str(item)],
        listing_urls_skipped_relevance=int(metrics.get("listing_urls_skipped_relevance", 0) or 0),
        listing_urls_skipped_location=int(metrics.get("listing_urls_skipped_location", 0) or 0),
        listing_location_reason_counts={
            str(key): int(value or 0) for key, value in dict(metrics.get("listing_location_reason_counts") or {}).items()
        },
        listing_relevance_reason_counts={
            str(key): int(value or 0) for key, value in dict(metrics.get("listing_relevance_reason_counts") or {}).items()
        },
        listing_relevance_decisions=[
            dict(item) for item in metrics.get("listing_relevance_decisions", []) if isinstance(item, dict)
        ],
        manual_validation_evidence_summary=dict(metrics.get("manual_validation_evidence_summary") or {}),
        manual_validation_query_observations=[
            dict(item) for item in metrics.get("manual_validation_query_observations", []) if isinstance(item, dict)
        ],
        manual_validation_link_samples=[
            dict(item) for item in metrics.get("manual_validation_link_samples", []) if isinstance(item, dict)
        ],
        manual_validation_action_samples=[
            dict(item) for item in metrics.get("manual_validation_action_samples", []) if isinstance(item, dict)
        ],
        manual_validation_stagnation_samples=[
            dict(item) for item in metrics.get("manual_validation_stagnation_samples", []) if isinstance(item, dict)
        ],
        manual_validation_selected_listing=dict(metrics.get("manual_validation_selected_listing") or {}),
        manual_validation_detail_signals=dict(metrics.get("manual_validation_detail_signals") or {}),
        manual_validation_salvage_attempts=[
            dict(item) for item in metrics.get("manual_validation_salvage_attempts", []) if isinstance(item, dict)
        ],
        final_evidence_persisted=bool(metrics.get("final_evidence_persisted")),
        final_evidence_manifest_path=str(metrics.get("final_evidence_manifest_path") or ""),
        final_evidence_html_path=str(metrics.get("final_evidence_html_path") or ""),
        final_evidence_text_path=str(metrics.get("final_evidence_text_path") or ""),
        final_evidence_ref_hash=str(metrics.get("final_evidence_ref_hash") or ""),
        final_evidence_capture_reason=str(metrics.get("final_evidence_capture_reason") or ""),
        final_evidence_url=str(metrics.get("final_evidence_url") or ""),
        final_evidence_title=str(metrics.get("final_evidence_title") or ""),
        final_evidence_log_path=str(metrics.get("final_evidence_log_path") or ""),
        final_evidence_log_line=int(metrics.get("final_evidence_log_line", 0) or 0),
        final_evidence_log_ref=str(metrics.get("final_evidence_log_ref") or ""),
        final_evidence_confirmation_attempted=bool(metrics.get("final_evidence_confirmation_attempted")),
        final_evidence_confirmation_verdict=str(metrics.get("final_evidence_confirmation_verdict") or ""),
        final_evidence_confirmation_agrees=bool(metrics.get("final_evidence_confirmation_agrees")),
        final_evidence_confirmation_contradiction=bool(metrics.get("final_evidence_confirmation_contradiction")),
        final_evidence_confirmation_recommended_action=str(metrics.get("final_evidence_confirmation_recommended_action") or ""),
        final_evidence_confirmation_reason=str(metrics.get("final_evidence_confirmation_reason") or ""),
        final_evidence_confirmation_confidence=float(metrics.get("final_evidence_confirmation_confidence", 0.0) or 0.0),
        final_evidence_confirmation_log_path=str(metrics.get("final_evidence_confirmation_log_path") or ""),
        final_evidence_confirmation_log_line=int(metrics.get("final_evidence_confirmation_log_line", 0) or 0),
        final_evidence_confirmation_log_ref=str(metrics.get("final_evidence_confirmation_log_ref") or ""),
        final_snapshot_persisted=bool(metrics.get("final_snapshot_persisted")),
        final_snapshot_path=str(metrics.get("final_snapshot_path") or ""),
        final_snapshot_ref_hash=str(metrics.get("final_snapshot_ref_hash") or ""),
        final_snapshot_capture_reason=str(metrics.get("final_snapshot_capture_reason") or ""),
        final_snapshot_url=str(metrics.get("final_snapshot_url") or ""),
        final_snapshot_title=str(metrics.get("final_snapshot_title") or ""),
        final_snapshot_log_path=str(metrics.get("final_snapshot_log_path") or ""),
        final_snapshot_log_line=int(metrics.get("final_snapshot_log_line", 0) or 0),
        final_snapshot_log_ref=str(metrics.get("final_snapshot_log_ref") or ""),
    )

def _packet_trace_from_packet_result(run_date: str, packet: Dict[str, Any]) -> PacketRunTrace:
    metrics = dict(packet.get("metrics") or {})
    captures = list(packet.get("captures") or [])
    capture = captures[0] if captures else {}
    target_url = str(capture.get("job_url") or packet.get("target_url") or "")
    return PacketRunTrace(
        git_sha=str(packet.get("git_sha") or metrics.get("git_sha") or _current_app_git_sha()),
        run_date=run_date,
        step_cap=int(metrics.get("step_cap", 0) or 0),
        packet_id=str(packet.get("packet_id") or ""),
        packet_type=str(packet.get("packet_type") or ""),
        target_url=target_url,
        hostname=_hostname_for_url(target_url),
        final_status=str(packet.get("status") or ""),
        result_class=str(packet.get("result_class") or metrics.get("packet_result_class") or ""),
        blocked_reason=str(packet.get("reason") or ""),
        browser_backend=str(metrics.get("browser_backend") or ""),
        browser_backend_primary=str(metrics.get("browser_backend_primary") or ""),
        browser_backend_final=str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
        browser_backend_fallback_used=bool(metrics.get("browser_backend_fallback_used")),
        browser_backend_fallback_attempts=int(metrics.get("browser_backend_fallback_attempts", 0) or 0),
        browser_backend_fallback_reason=str(metrics.get("browser_backend_fallback_reason") or ""),
        browser_backend_fallback_skipped_reason=str(metrics.get("browser_backend_fallback_skipped_reason") or ""),
        mcp_contention_retry_attempted=bool(metrics.get("mcp_contention_retry_attempted")),
        mcp_contention_retry_count=int(metrics.get("mcp_contention_retry_count", 0) or 0),
        mcp_cooldown_started=bool(metrics.get("mcp_cooldown_started")),
        mcp_cooldown_bypassed_primary=bool(metrics.get("mcp_cooldown_bypassed_primary")),
        browserless_promoted_early=bool(metrics.get("browserless_promoted_early")),
        auth_required=bool(metrics.get("auth_required")),
        auth_detected=bool(metrics.get("auth_detected")),
        auth_blocked=bool(metrics.get("auth_blocked")),
        auth_block_reason=str(metrics.get("auth_block_reason") or ""),
        auth_surface_detected=bool(metrics.get("auth_surface_detected")),
        auth_surface_reason=str(metrics.get("auth_surface_reason") or ""),
        surface_classification_confidence=float(metrics.get("surface_classification_confidence", 0.0) or 0.0),
        surface_classification_reason=str(metrics.get("surface_classification_reason") or ""),
        bot_detection_detected=bool(metrics.get("bot_detection_detected")),
        bot_detection_reason=str(metrics.get("bot_detection_reason") or ""),
        bot_detection_signals=[str(item) for item in metrics.get("bot_detection_signals", []) if str(item)],
        provider_unavailable_detected=bool(metrics.get("provider_unavailable_detected")),
        provider_unavailable_reason=str(metrics.get("provider_unavailable_reason") or ""),
        provider_unavailable_url=str(metrics.get("provider_unavailable_url") or ""),
        provider_unavailable_recovery_attempted=bool(metrics.get("provider_unavailable_recovery_attempted")),
        provider_unavailable_recovery_outcome=str(metrics.get("provider_unavailable_recovery_outcome") or ""),
        provider_unavailable_recovery_selected_url=str(metrics.get("provider_unavailable_recovery_selected_url") or ""),
        provider_unavailable_original_target_url=str(metrics.get("provider_unavailable_original_target_url") or ""),
        ats_tenant_capability_lookup_attempted=bool(metrics.get("ats_tenant_capability_lookup_attempted")),
        ats_tenant_capability_cache_hit=bool(metrics.get("ats_tenant_capability_cache_hit")),
        ats_tenant_capability_probe_attempted=bool(metrics.get("ats_tenant_capability_probe_attempted")),
        ats_tenant_capability_probe_outcome=str(metrics.get("ats_tenant_capability_probe_outcome") or ""),
        ats_tenant_vendor_version=str(metrics.get("ats_tenant_vendor_version") or ""),
        ats_tenant_vendor_version_source=str(metrics.get("ats_tenant_vendor_version_source") or ""),
        ats_tenant_capability_profile=str(metrics.get("ats_tenant_capability_profile") or ""),
        ats_tenant_capability_source=str(metrics.get("ats_tenant_capability_source") or ""),
        ats_tenant_capability_selected_path=str(metrics.get("ats_tenant_capability_selected_path") or ""),
        ats_tenant_exception_observed=bool(metrics.get("ats_tenant_exception_observed")),
        ats_tenant_incompatibility_observed=bool(metrics.get("ats_tenant_incompatibility_observed")),
        ats_tenant_incompatibility_kind=str(metrics.get("ats_tenant_incompatibility_kind") or ""),
        ats_tenant_incompatibility_log_path=str(metrics.get("ats_tenant_incompatibility_log_path") or ""),
        ats_tenant_incompatibility_log_line=int(metrics.get("ats_tenant_incompatibility_log_line", 0) or 0),
        ats_tenant_incompatibility_log_ref=str(metrics.get("ats_tenant_incompatibility_log_ref") or ""),
        ats_tenant_incompatibility_evidence_excerpt=str(metrics.get("ats_tenant_incompatibility_evidence_excerpt") or ""),
        provider_frame_detected=bool(metrics.get("provider_frame_detected")),
        provider_frame_switch_used=bool(metrics.get("provider_frame_switch_used")),
        provider_landing_state=str(metrics.get("provider_landing_state") or ""),
        provider_candidate_mode=str(metrics.get("provider_candidate_mode") or ""),
        provider_open_search_used=bool(metrics.get("provider_open_search_used")),
        provider_open_search_outcome=str(metrics.get("provider_open_search_outcome") or ""),
        provider_open_results_attempted=bool(metrics.get("provider_open_results_attempted")),
        provider_open_results_outcome=str(metrics.get("provider_open_results_outcome") or ""),
        search_recovery_used=bool(metrics.get("search_recovery_used")),
        search_recovery_attempts=int(metrics.get("search_recovery_attempts", 0) or 0),
        search_recovery_queries=[str(item) for item in metrics.get("search_recovery_queries", []) if str(item)],
        search_recovery_success=bool(metrics.get("search_recovery_success")),
        board_recovery_used=bool(metrics.get("board_recovery_used")),
        board_recovery_attempts=int(metrics.get("board_recovery_attempts", 0) or 0),
        board_recovery_queries=[str(item) for item in metrics.get("board_recovery_queries", []) if str(item)],
        board_recovery_success=bool(metrics.get("board_recovery_success")),
        board_recovery_candidate_count=int(metrics.get("board_recovery_candidate_count", 0) or 0),
        board_recovery_candidate_snippet_available_count=int(
            metrics.get("board_recovery_candidate_snippet_available_count", 0) or 0
        ),
        board_recovery_target_accepted=bool(metrics.get("board_recovery_target_accepted")),
        board_recovery_target_rejected_reason=str(metrics.get("board_recovery_target_rejected_reason") or ""),
        board_recovery_target_kind=str(metrics.get("board_recovery_target_kind") or ""),
        greenhouse_custom_frontend_detected=bool(metrics.get("greenhouse_custom_frontend_detected")),
        greenhouse_job_id_hint_detected=bool(metrics.get("greenhouse_job_id_hint_detected")),
        greenhouse_source_token_detected=bool(metrics.get("greenhouse_source_token_detected")),
        greenhouse_board_token_detected=bool(metrics.get("greenhouse_board_token_detected")),
        board_recovery_llm_attempted=bool(metrics.get("board_recovery_llm_attempted")),
        board_recovery_llm_invoked=bool(metrics.get("board_recovery_llm_invoked")),
        board_recovery_llm_decision=str(metrics.get("board_recovery_llm_decision") or ""),
        board_recovery_llm_reason=str(metrics.get("board_recovery_llm_reason") or ""),
        board_recovery_llm_selected_url=str(metrics.get("board_recovery_llm_selected_url") or ""),
        board_recovery_llm_candidate_count=int(metrics.get("board_recovery_llm_candidate_count", 0) or 0),
        board_recovery_prefer_current_surface=bool(metrics.get("board_recovery_prefer_current_surface")),
        blocked_recovery_trigger=str(metrics.get("blocked_recovery_trigger") or ""),
        blocked_recovery_selected_url=str(metrics.get("blocked_recovery_selected_url") or ""),
        recovery_override_applied=bool(metrics.get("recovery_override_applied")),
        routing_target_selected=str(metrics.get("routing_target_selected") or ""),
        routing_target_kind=str(metrics.get("routing_target_kind") or ""),
        routing_same_surface_unlock=bool(metrics.get("routing_same_surface_unlock")),
        routing_scope_override_applied=bool(metrics.get("routing_scope_override_applied")),
        routing_listing_surface_preference_applied=bool(metrics.get("routing_listing_surface_preference_applied")),
        routing_preferred_surface_kind=str(metrics.get("routing_preferred_surface_kind") or ""),
        routing_suppressed_detail_candidate_count=int(metrics.get("routing_suppressed_detail_candidate_count", 0) or 0),
        public_hub_visible_job_anchor_count=int(metrics.get("public_hub_visible_job_anchor_count", 0) or 0),
        public_hub_scoped_listing_form_detected=bool(metrics.get("public_hub_scoped_listing_form_detected")),
        public_hub_scoped_search_used=bool(metrics.get("public_hub_scoped_search_used")),
        public_hub_global_search_suppressed=bool(metrics.get("public_hub_global_search_suppressed")),
        routing_handoff_result=str(metrics.get("routing_handoff_result") or ""),
        routing_surface_changed=bool(metrics.get("routing_surface_changed")),
        routing_origin_url=str(metrics.get("routing_origin_url") or ""),
        routing_post_navigation_url=str(metrics.get("routing_post_navigation_url") or ""),
        routing_post_navigation_title=str(metrics.get("routing_post_navigation_title") or ""),
        routing_selected_candidate_reasons=[
            str(item) for item in metrics.get("routing_selected_candidate_reasons", []) if str(item)
        ],
        effective_surface_mode=str(metrics.get("effective_surface_mode") or ""),
        effective_surface_frame_count=int(metrics.get("effective_surface_frame_count", 0) or 0),
        routed_surface_preflight_action=str(metrics.get("routed_surface_preflight_action") or ""),
        routed_surface_restore_before_planner=bool(metrics.get("routed_surface_restore_before_planner")),
        routed_surface_restore_before_planner_reason=str(
            metrics.get("routed_surface_restore_before_planner_reason") or ""
        ),
        routed_surface_restore_before_planner_url=str(
            metrics.get("routed_surface_restore_before_planner_url") or ""
        ),
        routing_loop_prevented_count=int(metrics.get("routing_loop_prevented_count", 0) or 0),
        visited_routing_urls=[str(item) for item in metrics.get("visited_routing_urls", []) if str(item)],
        failed_routing_targets=[str(item) for item in metrics.get("failed_routing_targets", []) if str(item)],
        routing_score_reasons=[dict(item) for item in metrics.get("routing_score_reasons", []) if isinstance(item, dict)],
        planner_attempted=bool(metrics.get("planner_attempted")),
        gemma_invoked=bool(metrics.get("planner_invoked")),
        planner_failure_reason=str(metrics.get("planner_failure_reason") or ""),
        planner_steps=int(metrics.get("planner_steps", 0) or 0),
        planner_stop_reason=str(metrics.get("planner_stop_reason") or ""),
        planner_candidate_actions=[dict(item) for item in metrics.get("planner_candidate_actions", []) if isinstance(item, dict)],
        planner_action_rationale=str(metrics.get("planner_action_rationale") or ""),
        planner_surface_belief=str(metrics.get("planner_surface_belief") or ""),
        planner_missed_opportunity_flags=[str(item) for item in metrics.get("planner_missed_opportunity_flags", []) if str(item)],
        planner_stop_reason_detail=str(metrics.get("planner_stop_reason_detail") or ""),
        planner_blocked_action_reason=str(metrics.get("planner_blocked_action_reason") or ""),
        planner_target_kind=str(metrics.get("planner_target_kind") or ""),
        planner_repeated_target_count=int(metrics.get("planner_repeated_target_count", 0) or 0),
        planner_visible_evidence_summary=dict(metrics.get("planner_visible_evidence_summary") or {}),
        planner_phase_timings_ms={str(key): int(value or 0) for key, value in dict(metrics.get("planner_phase_timings_ms") or {}).items()},
        planner_llm_calls=[dict(item) for item in metrics.get("planner_llm_calls", []) if isinstance(item, dict)],
        planner_multimodal_attempted=bool(metrics.get("planner_multimodal_attempted")),
        planner_multimodal_used=bool(metrics.get("planner_multimodal_used")),
        planner_multimodal_backend_supported=bool(metrics.get("planner_multimodal_backend_supported")),
        planner_visual_snapshot_count=int(metrics.get("planner_visual_snapshot_count", 0) or 0),
        planner_visual_fallback_reason=str(metrics.get("planner_visual_fallback_reason") or ""),
        llm_debug_capture_enabled=bool(metrics.get("llm_debug_capture_enabled")),
        llm_debug_capture_path=str(metrics.get("llm_debug_capture_path") or ""),
        llm_debug_capture_recorded=bool(metrics.get("llm_debug_capture_recorded")),
        llm_usage_available=bool(metrics.get("llm_usage_available")),
        llm_usage_source=str(metrics.get("llm_usage_source") or ""),
        llm_usage_estimated=bool(metrics.get("llm_usage_estimated")),
        wall_seconds=float(metrics.get("wall_seconds", 0.0) or 0.0),
        peak_memory_mb=float(metrics.get("peak_memory_mb", 0.0) or 0.0),
        extraction_quality=dict(metrics.get("extraction_quality") or {}),
        listing_urls_discovered=int(metrics.get("listing_urls_discovered", 0) or 0),
        listing_urls_filtered=int(metrics.get("listing_urls_filtered", 0) or 0),
        listing_filter_reason_counts={
            str(key): int(value or 0) for key, value in dict(metrics.get("listing_filter_reason_counts") or {}).items()
        },
        public_hub_dom_ats_scan_attempted=bool(metrics.get("public_hub_dom_ats_scan_attempted")),
        public_hub_dom_ats_scan_outcome=str(metrics.get("public_hub_dom_ats_scan_outcome") or ""),
        evidence_contradiction_planner_gate_triggered=bool(metrics.get("evidence_contradiction_planner_gate_triggered")),
        listing_discovery_rounds=int(metrics.get("listing_discovery_rounds", 0) or 0),
        listing_candidate_budget_initial=int(metrics.get("listing_candidate_budget_initial", 0) or 0),
        listing_candidate_budget_final=int(metrics.get("listing_candidate_budget_final", 0) or 0),
        listing_urls_discovered_total=int(metrics.get("listing_urls_discovered_total", 0) or 0),
        listing_urls_seen_total=int(metrics.get("listing_urls_seen_total", 0) or 0),
        listing_discovery_expanded=bool(metrics.get("listing_discovery_expanded")),
        listing_discovery_stop_reason=str(metrics.get("listing_discovery_stop_reason") or ""),
        listing_collection_mode_last=str(metrics.get("listing_collection_mode_last") or ""),
        ats_router_stage=str(metrics.get("ats_router_stage") or ""),
        ats_router_strategy=str(metrics.get("ats_router_strategy") or ""),
        ats_router_platform=str(metrics.get("ats_router_platform") or ""),
        ats_router_match_reason=str(metrics.get("ats_router_match_reason") or ""),
        ats_router_target_url=str(metrics.get("ats_router_target_url") or ""),
        ats_router_probe_failure_reason=str(metrics.get("ats_router_probe_failure_reason") or ""),
        frontend_provider=str(metrics.get("frontend_provider") or ""),
        frontend_provider_match_stage=str(metrics.get("frontend_provider_match_stage") or ""),
        frontend_provider_confidence=float(metrics.get("frontend_provider_confidence", 0.0) or 0.0),
        frontend_provider_strategy=str(metrics.get("frontend_provider_strategy") or ""),
        slug=str(metrics.get("slug") or ""),
        slug_source=str(metrics.get("slug_source") or ""),
        slug_normalized=str(metrics.get("slug_normalized") or ""),
        direct_api_pivot_attempted=bool(metrics.get("direct_api_pivot_attempted")),
        direct_api_pivot_used=bool(metrics.get("direct_api_pivot_used")),
        direct_api_pivot_protocol=str(metrics.get("direct_api_pivot_protocol") or ""),
        direct_job_link_ats_attempted=bool(metrics.get("direct_job_link_ats_attempted")),
        direct_job_link_ats_used=bool(metrics.get("direct_job_link_ats_used")),
        direct_job_link_ats_platform=str(metrics.get("direct_job_link_ats_platform") or ""),
        network_detection_attempted=bool(metrics.get("network_detection_attempted")),
        network_detection_used=bool(metrics.get("network_detection_used")),
        career_page_early_planner_escalation=bool(metrics.get("career_page_early_planner_escalation")),
        career_page_early_planner_reason=str(metrics.get("career_page_early_planner_reason") or ""),
        vanity_ats_inference_attempted=bool(metrics.get("vanity_ats_inference_attempted")),
        vanity_ats_inference_stage=str(metrics.get("vanity_ats_inference_stage") or ""),
        vanity_ats_inference_platform=str(metrics.get("vanity_ats_inference_platform") or ""),
        vanity_ats_inference_used=bool(metrics.get("vanity_ats_inference_used")),
        vanity_ats_inference_failure_reason=str(metrics.get("vanity_ats_inference_failure_reason") or ""),
        ats_cache_lookup_attempted=bool(metrics.get("ats_cache_lookup_attempted")),
        ats_cache_hit=bool(metrics.get("ats_cache_hit")),
        ats_cache_platform=str(metrics.get("ats_cache_platform") or ""),
        ats_cache_used_for_pivot=bool(metrics.get("ats_cache_used_for_pivot")),
        ats_cache_conflict_detected=bool(metrics.get("ats_cache_conflict_detected")),
        ats_cache_refreshed=bool(metrics.get("ats_cache_refreshed")),
        first_job_ats_pivot_attempted=bool(metrics.get("first_job_ats_pivot_attempted")),
        first_job_ats_pivot_used=bool(metrics.get("first_job_ats_pivot_used")),
        first_job_ats_pivot_platform=str(metrics.get("first_job_ats_pivot_platform") or ""),
        first_job_ats_pivot_source_url=str(metrics.get("first_job_ats_pivot_source_url") or ""),
        first_job_ats_pivot_failure_reason=str(metrics.get("first_job_ats_pivot_failure_reason") or ""),
        post_route_ats_pivot_reason=str(metrics.get("post_route_ats_pivot_reason") or ""),
        recovered_ats_target=str(metrics.get("recovered_ats_target") or ""),
        recovered_ats_platform=str(metrics.get("recovered_ats_platform") or ""),
        workday_api_fetch_attempted=bool(metrics.get("workday_api_fetch_attempted")),
        workday_api_fetch_succeeded=bool(metrics.get("workday_api_fetch_succeeded")),
        workday_api_fetch_failed=bool(metrics.get("workday_api_fetch_failed")),
        ats_api_session_bootstrap_succeeded=bool(metrics.get("ats_api_session_bootstrap_succeeded")),
        workday_api_block_reason=str(metrics.get("workday_api_block_reason") or ""),
        workday_api_jobs_found=int(metrics.get("workday_api_jobs_found", 0) or 0),
        workday_api_query=str(metrics.get("workday_api_query") or ""),
        workday_api_pages_fetched=int(metrics.get("workday_api_pages_fetched", 0) or 0),
        workday_api_fallback_to_browser=bool(metrics.get("workday_api_fallback_to_browser")),
        ats_api_response_snapshot_persisted=bool(metrics.get("ats_api_response_snapshot_persisted")),
        ats_api_response_snapshot_bytes=int(metrics.get("ats_api_response_snapshot_bytes", 0) or 0),
        ats_api_response_snapshot_truncated=bool(metrics.get("ats_api_response_snapshot_truncated")),
        detail_fetch_attempted=int(metrics.get("detail_fetch_attempted", 0) or 0),
        detail_fetch_succeeded=int(metrics.get("detail_fetch_succeeded", 0) or 0),
        detail_fetch_failed=int(metrics.get("detail_fetch_failed", 0) or 0),
        detail_enrichment_budget_exhausted=bool(metrics.get("detail_enrichment_budget_exhausted")),
        detail_surface_provider=str(metrics.get("detail_surface_provider") or ""),
        detail_fallback_mode=str(metrics.get("detail_fallback_mode") or ""),
        detail_fallback_guard_triggered=bool(metrics.get("detail_fallback_guard_triggered")),
        detail_fallback_terminal_reason=str(metrics.get("detail_fallback_terminal_reason") or ""),
        detail_fallback_content_seeded=bool(metrics.get("detail_fallback_content_seeded")),
        detail_fallback_extraction_strategy=str(metrics.get("detail_fallback_extraction_strategy") or ""),
        detail_planner_allowed=bool(metrics.get("detail_planner_allowed")),
        detail_planner_invoked=bool(metrics.get("detail_planner_invoked")),
        detail_planner_stop_reason=str(metrics.get("detail_planner_stop_reason") or ""),
        detail_planner_shadow_dom_checked=bool(metrics.get("detail_planner_shadow_dom_checked")),
        detail_planner_shadow_dom_detected=bool(metrics.get("detail_planner_shadow_dom_detected")),
        detail_salvage_attempted=bool(metrics.get("detail_salvage_attempted")),
        detail_salvage_used=bool(metrics.get("detail_salvage_used")),
        detail_salvage_source=str(metrics.get("detail_salvage_source") or ""),
        detail_navigation_targets_exhausted=[
            str(item) for item in metrics.get("detail_navigation_targets_exhausted", []) if str(item)
        ],
        detail_fallback_description_ready=bool(metrics.get("detail_fallback_description_ready")),
        detail_fallback_degraded_reason=str(metrics.get("detail_fallback_degraded_reason") or ""),
        detail_fallback_page_loaded_but_content_missing=bool(
            metrics.get("detail_fallback_page_loaded_but_content_missing")
        ),
        routed_surface_unused_matched_actions=[
            str(item) for item in metrics.get("routed_surface_unused_matched_actions", []) if str(item)
        ],
        zero_candidate_route_recovery_attempted=bool(metrics.get("zero_candidate_route_recovery_attempted")),
        zero_candidate_route_recovery_used=bool(metrics.get("zero_candidate_route_recovery_used")),
        zero_candidate_route_recovery_outcome=str(metrics.get("zero_candidate_route_recovery_outcome") or ""),
        zero_candidate_route_recovery_strategy=str(metrics.get("zero_candidate_route_recovery_strategy") or ""),
        browserless_runtime_unhealthy_count=int(metrics.get("browserless_runtime_unhealthy_count", 0) or 0),
        playwright_mcp_runtime_unhealthy_count=int(
            metrics.get("playwright_mcp_runtime_unhealthy_count", 0) or 0
        ),
        validated_captures=int(metrics.get("validated_captures", 0) or 0),
        duplicate_skips=int(metrics.get("duplicate_skips", 0) or 0),
        duplicates_skipped_pre_detail=int(metrics.get("duplicates_skipped_pre_detail", 0) or 0),
        discovery_planner_attempted=bool(metrics.get("discovery_planner_attempted")),
        discovery_planner_invoked=bool(metrics.get("discovery_planner_invoked")),
        discovery_planner_steps=int(metrics.get("discovery_planner_steps", 0) or 0),
        discovery_planner_actions=[
            dict(item) for item in metrics.get("discovery_planner_actions", []) if isinstance(item, dict)
        ],
        discovery_planner_candidate_actions=[
            dict(item) for item in metrics.get("discovery_planner_candidate_actions", []) if isinstance(item, dict)
        ],
        discovery_planner_action_rationale=str(metrics.get("discovery_planner_action_rationale") or ""),
        discovery_planner_surface_belief=str(metrics.get("discovery_planner_surface_belief") or ""),
        discovery_planner_query_variants_tried=[
            dict(item) for item in metrics.get("discovery_planner_query_variants_tried", []) if isinstance(item, dict)
        ],
        discovery_planner_missed_opportunity_flags=[
            str(item) for item in metrics.get("discovery_planner_missed_opportunity_flags", []) if str(item)
        ],
        discovery_visible_filter_groups=[
            dict(item) for item in metrics.get("discovery_visible_filter_groups", []) if isinstance(item, dict)
        ],
        discovery_visible_evidence_summary=dict(metrics.get("discovery_visible_evidence_summary") or {}),
        discovery_planner_stop_reason_detail=str(metrics.get("discovery_planner_stop_reason_detail") or ""),
        discovery_filter_match_quality=[
            dict(item) for item in metrics.get("discovery_filter_match_quality", []) if isinstance(item, dict)
        ],
        discovery_candidate_rejection_breakdown_pre_llm={
            str(key): int(value or 0)
            for key, value in dict(metrics.get("discovery_candidate_rejection_breakdown_pre_llm") or {}).items()
        },
        discovery_phase_timings_ms={
            str(key): int(value or 0) for key, value in dict(metrics.get("discovery_phase_timings_ms") or {}).items()
        },
        discovery_planner_llm_calls=[
            dict(item) for item in metrics.get("discovery_planner_llm_calls", []) if isinstance(item, dict)
        ],
        discovery_planner_multimodal_attempted=bool(metrics.get("discovery_planner_multimodal_attempted")),
        discovery_planner_multimodal_used=bool(metrics.get("discovery_planner_multimodal_used")),
        discovery_planner_multimodal_backend_supported=bool(metrics.get("discovery_planner_multimodal_backend_supported")),
        discovery_planner_visual_snapshot_count=int(metrics.get("discovery_planner_visual_snapshot_count", 0) or 0),
        discovery_planner_visual_fallback_reason=str(metrics.get("discovery_planner_visual_fallback_reason") or ""),
        routed_surface_escalated_to_discovery_planner=bool(
            metrics.get("routed_surface_escalated_to_discovery_planner")
        ),
        routed_surface_escalation_reason=str(metrics.get("routed_surface_escalation_reason") or ""),
        routed_surface_state=str(metrics.get("routed_surface_state") or ""),
        routed_surface_planner_eligible=bool(metrics.get("routed_surface_planner_eligible")),
        routed_surface_planner_trigger=str(metrics.get("routed_surface_planner_trigger") or ""),
        discovery_preflight_cycles=int(metrics.get("discovery_preflight_cycles", 0) or 0),
        discovery_preflight_steps=int(metrics.get("discovery_preflight_steps", 0) or 0),
        discovery_preflight_replanned=bool(metrics.get("discovery_preflight_replanned")),
        discovery_preflight_reveal_clicks=int(metrics.get("discovery_preflight_reveal_clicks", 0) or 0),
        discovery_preflight_scrolls=int(metrics.get("discovery_preflight_scrolls", 0) or 0),
        discovery_replan_attempted=bool(metrics.get("discovery_replan_attempted")),
        discovery_replan_trigger_reason=str(metrics.get("discovery_replan_trigger_reason") or ""),
        discovery_replan_planner_bypassed=bool(metrics.get("discovery_replan_planner_bypassed")),
        discovery_replan_selected_action=str(metrics.get("discovery_replan_selected_action") or ""),
        discovery_recovery_shortcut_used=bool(metrics.get("discovery_recovery_shortcut_used")),
        discovery_recovery_shortcut_reason=str(metrics.get("discovery_recovery_shortcut_reason") or ""),
        discovery_recovery_shortcut_action=str(metrics.get("discovery_recovery_shortcut_action") or ""),
        discovery_filter_actions_attempted=int(metrics.get("discovery_filter_actions_attempted", 0) or 0),
        discovery_filter_actions_effective=int(metrics.get("discovery_filter_actions_effective", 0) or 0),
        discovery_last_filter_type=str(metrics.get("discovery_last_filter_type") or ""),
        discovery_last_filter_value=str(metrics.get("discovery_last_filter_value") or ""),
        discovery_actions_attempted=int(metrics.get("discovery_actions_attempted", 0) or 0),
        discovery_actions_effective=int(metrics.get("discovery_actions_effective", 0) or 0),
        discovery_actions_ineffective=int(metrics.get("discovery_actions_ineffective", 0) or 0),
        discovery_actions_invalid=int(metrics.get("discovery_actions_invalid", 0) or 0),
        discovery_action_outcome=str(metrics.get("discovery_action_outcome") or ""),
        discovery_last_invalid_reason=str(metrics.get("discovery_last_invalid_reason") or ""),
        discovery_surface_changed=bool(metrics.get("discovery_surface_changed")),
        discovery_decision_overridden=bool(metrics.get("discovery_decision_overridden")),
        discovery_override_reason=str(metrics.get("discovery_override_reason") or ""),
        discovery_candidate_title_overlap=float(metrics.get("discovery_candidate_title_overlap", 1.0) or 1.0),
        discovery_search_submission_method=str(metrics.get("discovery_search_submission_method") or ""),
        discovery_search_queries=[str(item) for item in metrics.get("discovery_search_queries", []) if str(item)],
        discovery_last_search_query=str(metrics.get("discovery_last_search_query") or ""),
        failed_discovery_actions=[str(item) for item in metrics.get("failed_discovery_actions", []) if str(item)],
        listing_urls_skipped_relevance=int(metrics.get("listing_urls_skipped_relevance", 0) or 0),
        listing_urls_skipped_location=int(metrics.get("listing_urls_skipped_location", 0) or 0),
        listing_location_reason_counts={
            str(key): int(value or 0) for key, value in dict(metrics.get("listing_location_reason_counts") or {}).items()
        },
        listing_relevance_reason_counts={
            str(key): int(value or 0) for key, value in dict(metrics.get("listing_relevance_reason_counts") or {}).items()
        },
        listing_relevance_decisions=[
            dict(item) for item in metrics.get("listing_relevance_decisions", []) if isinstance(item, dict)
        ],
        manual_validation_evidence_summary=dict(metrics.get("manual_validation_evidence_summary") or {}),
        manual_validation_query_observations=[
            dict(item) for item in metrics.get("manual_validation_query_observations", []) if isinstance(item, dict)
        ],
        manual_validation_link_samples=[
            dict(item) for item in metrics.get("manual_validation_link_samples", []) if isinstance(item, dict)
        ],
        manual_validation_action_samples=[
            dict(item) for item in metrics.get("manual_validation_action_samples", []) if isinstance(item, dict)
        ],
        manual_validation_stagnation_samples=[
            dict(item) for item in metrics.get("manual_validation_stagnation_samples", []) if isinstance(item, dict)
        ],
        manual_validation_selected_listing=dict(metrics.get("manual_validation_selected_listing") or {}),
        manual_validation_detail_signals=dict(metrics.get("manual_validation_detail_signals") or {}),
        manual_validation_salvage_attempts=[
            dict(item) for item in metrics.get("manual_validation_salvage_attempts", []) if isinstance(item, dict)
        ],
        final_evidence_persisted=bool(metrics.get("final_evidence_persisted")),
        final_evidence_manifest_path=str(metrics.get("final_evidence_manifest_path") or ""),
        final_evidence_html_path=str(metrics.get("final_evidence_html_path") or ""),
        final_evidence_text_path=str(metrics.get("final_evidence_text_path") or ""),
        final_evidence_ref_hash=str(metrics.get("final_evidence_ref_hash") or ""),
        final_evidence_capture_reason=str(metrics.get("final_evidence_capture_reason") or ""),
        final_evidence_url=str(metrics.get("final_evidence_url") or ""),
        final_evidence_title=str(metrics.get("final_evidence_title") or ""),
        final_evidence_log_path=str(metrics.get("final_evidence_log_path") or ""),
        final_evidence_log_line=int(metrics.get("final_evidence_log_line", 0) or 0),
        final_evidence_log_ref=str(metrics.get("final_evidence_log_ref") or ""),
        final_evidence_confirmation_attempted=bool(metrics.get("final_evidence_confirmation_attempted")),
        final_evidence_confirmation_verdict=str(metrics.get("final_evidence_confirmation_verdict") or ""),
        final_evidence_confirmation_agrees=bool(metrics.get("final_evidence_confirmation_agrees")),
        final_evidence_confirmation_contradiction=bool(metrics.get("final_evidence_confirmation_contradiction")),
        final_evidence_confirmation_recommended_action=str(metrics.get("final_evidence_confirmation_recommended_action") or ""),
        final_evidence_confirmation_reason=str(metrics.get("final_evidence_confirmation_reason") or ""),
        final_evidence_confirmation_confidence=float(metrics.get("final_evidence_confirmation_confidence", 0.0) or 0.0),
        final_evidence_confirmation_log_path=str(metrics.get("final_evidence_confirmation_log_path") or ""),
        final_evidence_confirmation_log_line=int(metrics.get("final_evidence_confirmation_log_line", 0) or 0),
        final_evidence_confirmation_log_ref=str(metrics.get("final_evidence_confirmation_log_ref") or ""),
        final_snapshot_persisted=bool(metrics.get("final_snapshot_persisted")),
        final_snapshot_path=str(metrics.get("final_snapshot_path") or ""),
        final_snapshot_ref_hash=str(metrics.get("final_snapshot_ref_hash") or ""),
        final_snapshot_capture_reason=str(metrics.get("final_snapshot_capture_reason") or ""),
        final_snapshot_url=str(metrics.get("final_snapshot_url") or ""),
        final_snapshot_title=str(metrics.get("final_snapshot_title") or ""),
        final_snapshot_log_path=str(metrics.get("final_snapshot_log_path") or ""),
        final_snapshot_log_line=int(metrics.get("final_snapshot_log_line", 0) or 0),
        final_snapshot_log_ref=str(metrics.get("final_snapshot_log_ref") or ""),
    )

def _write_gemma_traces(
    config: Dict[str, Any],
    run_date: str,
    packet_results: Iterable[Dict[str, Any]],
    *,
    trace_label: str | None = None,
) -> Path | None:
    path = curator_trace_log_path(config, run_date, trace_label=trace_label)
    wrote = False
    for packet in packet_results:
        trace = _trace_from_packet_result(run_date, packet)
        if trace is None:
            continue
        _append_jsonl(path, _model_dump(trace))
        wrote = True
    return path if wrote else None

def _write_packet_traces(
    config: Dict[str, Any],
    run_date: str,
    packet_results: Iterable[Dict[str, Any]],
    *,
    trace_label: str | None = None,
) -> Path | None:
    path = curator_packet_trace_log_path(config, run_date, trace_label=trace_label)
    wrote = False
    for packet in packet_results:
        _append_jsonl(path, _model_dump(_packet_trace_from_packet_result(run_date, packet)))
        wrote = True
    return path if wrote else None
