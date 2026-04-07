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

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

from pydantic import BaseModel, Field

from . import __version__ as APP_VERSION
from .local_curator_helpers import (
    _candidate_score,
    _current_app_git_sha,
    _normalize_text,
)


def _model_dump(model: BaseModel) -> Dict[str, Any]:
    """Serialize a Pydantic model [model dump] the same way across supported Pydantic versions."""

    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()  # type: ignore[no-any-return]

def _model_dump_with_exclude(model: BaseModel, *, exclude: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Serialize a Pydantic model [model dump] while leaving out named fields, regardless of Pydantic version."""

    if hasattr(model, "model_dump"):
        return model.model_dump(exclude=exclude)
    return model.dict(exclude=exclude)  # type: ignore[no-any-return]

def _model_validate(model_cls: Any, payload: Dict[str, Any]) -> Any:
    """Validate input data [payload] against a Pydantic model without making the rest of Curator know library details."""

    if hasattr(model_cls, "model_validate"):
        return model_cls.model_validate(payload)
    return model_cls(**payload)

class ScrapedJobCapture(BaseModel):
    """Store one scraped job record [capture] in the normalized shape shared by scraping, evaluation, and saving."""

    source: str
    external_id: Optional[str] = None
    title: str
    company: str
    location: str = ""
    posted_date: Optional[str] = None
    job_url: str
    raw_description: str
    raw_description_source: str = "browser_dom"
    raw_description_capture_notes: str
    location_type: str = "unspecified"
    country: str = "unspecified"
    hires_canadians_signal: str = "unknown"
    application_type: str = "unknown"
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    salary_currency: Optional[str] = None
    salary_source: Optional[str] = None
    comp_signals: Optional[str] = None
    seniority_signals: List[str] = Field(default_factory=list)
    security_clearance: Optional[str] = None
    is_promoted: bool = False
    recruiter_name: Optional[str] = None
    hiring_manager_name: Optional[str] = None
    priority: bool = False
    source_url: Optional[str] = None
    artifacts: Dict[str, Any] = Field(default_factory=dict)

class JobEvaluationSchema(BaseModel):
    """Define the evaluation result shape [schema] so later ranking code can trust the fields it receives."""

    role: str
    salary: Optional[str] = None
    fit_score: float = Field(ge=0.0, le=1.0)
    key_requirements: List[str] = Field(default_factory=list)
    recommendation: str
    validation_notes: List[str] = Field(default_factory=list)

class LocalCuratorResult(BaseModel):
    """Store the top-level run summary [result contract] returned by Curator CLI helpers."""

    app_version: str = APP_VERSION
    git_sha: str = Field(default_factory=_current_app_git_sha)
    context_path: str
    mode: str
    packet_count: int
    processed_packets: int
    captures_attempted: int
    records_written: int
    skipped: int
    blocked: int
    dry_run: bool = False
    packets: List[Dict[str, Any]] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)

@dataclass
class DescriptionCandidate:
    """Represent one possible description source [candidate] so Curator can rank which text to keep."""

    selector: str
    text: str
    score: int
    reason: str

@dataclass
class PlannerDecisionAttempt:
    """Store one attempt to parse a planner answer [decision], including why it failed if it failed."""

    decision: NavigationDecision | None
    failure_reason: str = ""
    llm_invoked: bool = False

@dataclass
class ListingCandidate:
    """Represent one clickable job target [listing candidate] during discovery or recovery."""

    href: str
    text: str = ""
    identity: str = ""

@dataclass
class ListingRelevanceDecision:
    """Store Curator's keep-or-skip judgment [relevance decision] for a discovered listing."""

    score: float = 0.0
    skip_reason: str = ""
    reasons: List[str] = None  # type: ignore[assignment]
    signal_counts: Dict[str, int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.reasons is None:
            self.reasons = []
        if self.signal_counts is None:
            self.signal_counts = {}

class PlannerVisualSnapshot(BaseModel):
    """Store planner image details [visual snapshot] and temporary bytes without treating screenshots as normal saved artifacts."""

    capture_role: str
    mime_type: str
    width: int = 0
    height: int = 0
    byte_count: int = 0
    summary: str = ""
    data_base64: str = ""

class NavigationDecision(BaseModel):
    """Define the small action format [navigation decision] the detail-page planner is allowed to return."""

    action: str
    target: str = ""
    reason: str = ""
    expected_outcome: str = ""
    done: bool = False
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

class NavigationContext(BaseModel):
    """Bundle the current detail-page state [context] so the planner can choose the next safe step."""

    packet_id: str
    packet_type: str
    target_url: str
    current_url: str
    page_title: str
    snapshot_text: str
    header_text: str
    body_excerpt: str
    known_title: str
    known_company: str
    known_location: str
    description_selector: str
    hostname: str = ""
    deterministic_failure_reasons: List[str] = Field(default_factory=list)
    search_recovery_attempts: int = 0
    browser_backend: str = ""
    fallback_retry: int = 0
    search_context: str = ""
    prior_actions: List[Dict[str, str]] = Field(default_factory=list)
    step_count: int = 0
    retry_count: int = 0
    notes: List[str] = Field(default_factory=list)
    surface_belief: str = ""
    visible_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    planner_mode: str = ""
    shadow_dom_hint: str = ""
    current_visual_snapshot: Optional[PlannerVisualSnapshot] = None
    previous_visual_snapshot: Optional[PlannerVisualSnapshot] = None
    previous_visual_summary: str = ""

class DiscoveryNavigationDecision(BaseModel):
    """Define the small action format [discovery decision] the discovery planner is allowed to return."""

    action: str
    target: str = ""
    reason: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

class DiscoveryNavigationContext(BaseModel):
    """Bundle the current search or board state [discovery context] so discovery planning stays small and auditable."""

    packet_id: str
    packet_type: str
    target_url: str
    current_url: str
    page_title: str
    snapshot_text: str
    surface_kind: str = "landing_page"
    candidate_surface_quality: str = "mixed"
    board_entry_controls: List[Dict[str, str]] = Field(default_factory=list)
    ats_targets: List[str] = Field(default_factory=list)
    visible_links: List[Dict[str, str]] = Field(default_factory=list)
    visible_buttons: List[str] = Field(default_factory=list)
    search_inputs: List[str] = Field(default_factory=list)
    visible_filter_groups: List[Dict[str, Any]] = Field(default_factory=list)
    visible_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    candidate_rejection_breakdown_pre_llm: Dict[str, int] = Field(default_factory=dict)
    filter_match_quality: List[Dict[str, str]] = Field(default_factory=list)
    profile_queries: List[str] = Field(default_factory=list)
    profile_include_terms: List[str] = Field(default_factory=list)
    profile_function_hints: List[str] = Field(default_factory=list)
    preferred_geography_summary: str = ""
    disallowed_onsite_geography_summary: str = ""
    remote_unknown_tolerance_summary: str = ""
    surface_belief: str = ""
    routing_category_regexes: List[str] = Field(default_factory=list)
    seen_candidate_urls: List[str] = Field(default_factory=list)
    seen_candidate_titles: List[str] = Field(default_factory=list)
    visited_routing_urls: List[str] = Field(default_factory=list)
    failed_routing_targets: List[str] = Field(default_factory=list)
    failed_discovery_actions: List[str] = Field(default_factory=list)
    routing_score_reasons: List[Dict[str, Any]] = Field(default_factory=list)
    routing_selected_candidate_reasons: List[str] = Field(default_factory=list)
    routing_scope_override_applied: bool = False
    routing_listing_surface_preference_applied: bool = False
    routing_preferred_surface_kind: str = ""
    routing_suppressed_detail_candidate_count: int = 0
    public_hub_visible_job_anchor_count: int = 0
    public_hub_scoped_listing_form_detected: bool = False
    public_hub_scoped_search_used: bool = False
    public_hub_global_search_suppressed: bool = False
    routing_handoff_result: str = ""
    routing_surface_changed: bool = False
    effective_surface_mode: str = ""
    effective_surface_frame_count: int = 0
    routed_surface_preflight_action: str = ""
    routed_surface_state: str = ""
    frontend_provider: str = ""
    frontend_provider_strategy: str = ""
    discovery_round: int = 0
    budget_target: int = 0
    action_budget_remaining: int = 0
    current_visual_snapshot: Optional[PlannerVisualSnapshot] = None
    previous_visual_snapshot: Optional[PlannerVisualSnapshot] = None
    previous_visual_summary: str = ""

class DiscoverySurfaceFingerprint(BaseModel):
    """Store a compact page signature [fingerprint] so Curator can tell whether the routed surface really changed."""

    current_url: str = ""
    page_title: str = ""
    candidate_titles: List[str] = Field(default_factory=list)
    candidate_hrefs: List[str] = Field(default_factory=list)
    visible_buttons: List[str] = Field(default_factory=list)
    search_inputs: List[str] = Field(default_factory=list)

class DiscoveryActionResult(BaseModel):
    """Store what happened after one discovery step [action result], including whether the page actually changed."""

    attempted: bool = False
    action: str = ""
    target: str = ""
    reason: str = ""
    outcome: str = ""
    surface_changed: bool = False
    candidate_title_overlap: float = 1.0
    submission_method: str = ""
    collection_mode: str = "global_fallback"
    preflight_used: bool = False
    preflight_replanned: bool = False

class ExtractionQualitySummary(BaseModel):
    """Summarize capture quality [quality check] so Curator can decide whether to keep, warn on, or downgrade a scrape."""

    valid: bool
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    description_chars: int = 0
    boilerplate_tail_detected: bool = False
    location_recoverable: bool = False
    company_inferred: bool = False
    detail_signal_present: bool = False
    detail_signals: List[str] = Field(default_factory=list)

class GemmaInvocationTrace(BaseModel):
    """Store detailed planner and runtime telemetry [trace] for one packet so debugging stays machine-readable."""

    app_version: str = APP_VERSION
    git_sha: str = Field(default_factory=_current_app_git_sha)
    run_date: str
    step_cap: int = 0
    packet_id: str
    packet_type: str
    target_url: str
    hostname: str
    deterministic_failure_reasons: List[str] = Field(default_factory=list)
    planner_attempted: bool = False
    gemma_invoked: bool = False
    planner_failure_reason: str = ""
    planner_steps: int = 0
    planner_stop_reason: str = ""
    planner_actions: List[Dict[str, str]] = Field(default_factory=list)
    planner_candidate_actions: List[Dict[str, Any]] = Field(default_factory=list)
    planner_action_rationale: str = ""
    planner_surface_belief: str = ""
    planner_missed_opportunity_flags: List[str] = Field(default_factory=list)
    planner_stop_reason_detail: str = ""
    planner_blocked_action_reason: str = ""
    planner_target_kind: str = ""
    planner_repeated_target_count: int = 0
    planner_visible_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    planner_phase_timings_ms: Dict[str, int] = Field(default_factory=dict)
    planner_llm_calls: List[Dict[str, Any]] = Field(default_factory=list)
    planner_multimodal_attempted: bool = False
    planner_multimodal_used: bool = False
    planner_multimodal_backend_supported: bool = False
    planner_visual_snapshot_count: int = 0
    planner_visual_fallback_reason: str = ""
    selected_targets: List[str] = Field(default_factory=list)
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    llm_usage_available: bool = False
    llm_usage_source: str = ""
    llm_usage_estimated: bool = False
    llm_prompt_eval_duration: int = 0
    llm_eval_duration: int = 0
    llm_load_duration: int = 0
    llm_total_duration: int = 0
    llm_debug_capture_enabled: bool = False
    llm_debug_capture_path: str = ""
    llm_debug_capture_recorded: bool = False
    wall_seconds: float = 0.0
    peak_memory_mb: float = 0.0
    final_status: str = ""
    result_class: str = ""
    blocked_reason: str = ""
    browser_backend_primary: str = ""
    browser_backend_final: str = ""
    browser_backend_fallback_used: bool = False
    browser_backend_fallback_attempts: int = 0
    browser_backend_fallback_reason: str = ""
    browser_backend_fallback_skipped_reason: str = ""
    mcp_contention_retry_attempted: bool = False
    mcp_contention_retry_count: int = 0
    mcp_cooldown_started: bool = False
    mcp_cooldown_bypassed_primary: bool = False
    browserless_promoted_early: bool = False
    bot_detection_detected: bool = False
    bot_detection_reason: str = ""
    bot_detection_signals: List[str] = Field(default_factory=list)
    provider_unavailable_detected: bool = False
    provider_unavailable_reason: str = ""
    provider_unavailable_url: str = ""
    provider_unavailable_recovery_attempted: bool = False
    provider_unavailable_recovery_outcome: str = ""
    provider_unavailable_recovery_selected_url: str = ""
    provider_unavailable_original_target_url: str = ""
    ats_tenant_capability_lookup_attempted: bool = False
    ats_tenant_capability_cache_hit: bool = False
    ats_tenant_capability_probe_attempted: bool = False
    ats_tenant_capability_probe_outcome: str = ""
    ats_tenant_vendor_version: str = ""
    ats_tenant_vendor_version_source: str = ""
    ats_tenant_capability_profile: str = ""
    ats_tenant_capability_source: str = ""
    ats_tenant_capability_selected_path: str = ""
    ats_tenant_exception_observed: bool = False
    ats_tenant_incompatibility_observed: bool = False
    ats_tenant_incompatibility_kind: str = ""
    ats_tenant_incompatibility_log_path: str = ""
    ats_tenant_incompatibility_log_line: int = 0
    ats_tenant_incompatibility_log_ref: str = ""
    ats_tenant_incompatibility_evidence_excerpt: str = ""
    auth_surface_detected: bool = False
    auth_surface_reason: str = ""
    surface_classification_confidence: float = 0.0
    surface_classification_reason: str = ""
    provider_frame_detected: bool = False
    provider_frame_switch_used: bool = False
    provider_landing_state: str = ""
    provider_candidate_mode: str = ""
    provider_open_search_used: bool = False
    provider_open_search_outcome: str = ""
    provider_open_results_attempted: bool = False
    provider_open_results_outcome: str = ""
    search_recovery_used: bool = False
    search_recovery_attempts: int = 0
    search_recovery_queries: List[str] = Field(default_factory=list)
    search_recovery_success: bool = False
    board_recovery_used: bool = False
    board_recovery_attempts: int = 0
    board_recovery_queries: List[str] = Field(default_factory=list)
    board_recovery_success: bool = False
    board_recovery_candidate_count: int = 0
    board_recovery_candidate_snippet_available_count: int = 0
    board_recovery_target_accepted: bool = False
    board_recovery_target_rejected_reason: str = ""
    board_recovery_target_kind: str = ""
    greenhouse_custom_frontend_detected: bool = False
    greenhouse_job_id_hint_detected: bool = False
    greenhouse_source_token_detected: bool = False
    greenhouse_board_token_detected: bool = False
    board_recovery_llm_attempted: bool = False
    board_recovery_llm_invoked: bool = False
    board_recovery_llm_decision: str = ""
    board_recovery_llm_reason: str = ""
    board_recovery_llm_selected_url: str = ""
    board_recovery_llm_candidate_count: int = 0
    board_recovery_prefer_current_surface: bool = False
    blocked_recovery_trigger: str = ""
    blocked_recovery_selected_url: str = ""
    recovery_override_applied: bool = False
    routing_target_selected: str = ""
    routing_target_kind: str = ""
    routing_same_surface_unlock: bool = False
    routing_scope_override_applied: bool = False
    routing_listing_surface_preference_applied: bool = False
    routing_preferred_surface_kind: str = ""
    routing_suppressed_detail_candidate_count: int = 0
    public_hub_visible_job_anchor_count: int = 0
    public_hub_scoped_listing_form_detected: bool = False
    public_hub_scoped_search_used: bool = False
    public_hub_global_search_suppressed: bool = False
    routing_handoff_result: str = ""
    routing_surface_changed: bool = False
    routing_origin_url: str = ""
    routing_post_navigation_url: str = ""
    routing_post_navigation_title: str = ""
    routing_selected_candidate_reasons: List[str] = Field(default_factory=list)
    effective_surface_mode: str = ""
    effective_surface_frame_count: int = 0
    routed_surface_preflight_action: str = ""
    routed_surface_restore_before_planner: bool = False
    routed_surface_restore_before_planner_reason: str = ""
    routed_surface_restore_before_planner_url: str = ""
    routing_loop_prevented_count: int = 0
    visited_routing_urls: List[str] = Field(default_factory=list)
    failed_routing_targets: List[str] = Field(default_factory=list)
    routing_score_reasons: List[Dict[str, Any]] = Field(default_factory=list)
    extraction_quality: Dict[str, Any] = Field(default_factory=dict)
    listing_urls_filtered: int = 0
    listing_filter_reason_counts: Dict[str, int] = Field(default_factory=dict)
    public_hub_dom_ats_scan_attempted: bool = False
    public_hub_dom_ats_scan_outcome: str = ""
    evidence_contradiction_planner_gate_triggered: bool = False
    listing_discovery_rounds: int = 0
    listing_candidate_budget_initial: int = 0
    listing_candidate_budget_final: int = 0
    listing_urls_discovered_total: int = 0
    listing_urls_seen_total: int = 0
    listing_discovery_expanded: bool = False
    listing_discovery_stop_reason: str = ""
    listing_collection_mode_last: str = ""
    ats_router_stage: str = ""
    ats_router_strategy: str = ""
    ats_router_platform: str = ""
    ats_router_match_reason: str = ""
    ats_router_target_url: str = ""
    ats_router_probe_failure_reason: str = ""
    frontend_provider: str = ""
    frontend_provider_match_stage: str = ""
    frontend_provider_confidence: float = 0.0
    frontend_provider_strategy: str = ""
    slug: str = ""
    slug_source: str = ""
    slug_normalized: str = ""
    direct_api_pivot_attempted: bool = False
    direct_api_pivot_used: bool = False
    direct_api_pivot_protocol: str = ""
    direct_job_link_ats_attempted: bool = False
    direct_job_link_ats_used: bool = False
    direct_job_link_ats_platform: str = ""
    network_detection_attempted: bool = False
    network_detection_used: bool = False
    career_page_early_planner_escalation: bool = False
    career_page_early_planner_reason: str = ""
    vanity_ats_inference_attempted: bool = False
    vanity_ats_inference_stage: str = ""
    vanity_ats_inference_platform: str = ""
    vanity_ats_inference_used: bool = False
    vanity_ats_inference_failure_reason: str = ""
    ats_cache_lookup_attempted: bool = False
    ats_cache_hit: bool = False
    ats_cache_platform: str = ""
    ats_cache_used_for_pivot: bool = False
    ats_cache_conflict_detected: bool = False
    ats_cache_refreshed: bool = False
    first_job_ats_pivot_attempted: bool = False
    first_job_ats_pivot_used: bool = False
    first_job_ats_pivot_platform: str = ""
    first_job_ats_pivot_source_url: str = ""
    first_job_ats_pivot_failure_reason: str = ""
    post_route_ats_pivot_reason: str = ""
    recovered_ats_target: str = ""
    recovered_ats_platform: str = ""
    workday_api_fetch_attempted: bool = False
    workday_api_fetch_succeeded: bool = False
    workday_api_fetch_failed: bool = False
    ats_api_session_bootstrap_succeeded: bool = False
    workday_api_block_reason: str = ""
    workday_api_jobs_found: int = 0
    workday_api_query: str = ""
    workday_api_pages_fetched: int = 0
    workday_api_fallback_to_browser: bool = False
    ats_api_response_snapshot_persisted: bool = False
    ats_api_response_snapshot_bytes: int = 0
    ats_api_response_snapshot_truncated: bool = False
    detail_fetch_attempted: int = 0
    detail_fetch_succeeded: int = 0
    detail_fetch_failed: int = 0
    detail_enrichment_budget_exhausted: bool = False
    detail_surface_provider: str = ""
    detail_fallback_mode: str = ""
    detail_fallback_guard_triggered: bool = False
    detail_fallback_terminal_reason: str = ""
    detail_fallback_content_seeded: bool = False
    detail_fallback_extraction_strategy: str = ""
    detail_planner_allowed: bool = False
    detail_planner_invoked: bool = False
    detail_planner_stop_reason: str = ""
    detail_planner_shadow_dom_checked: bool = False
    detail_planner_shadow_dom_detected: bool = False
    detail_salvage_attempted: bool = False
    detail_salvage_used: bool = False
    detail_salvage_source: str = ""
    detail_navigation_targets_exhausted: List[str] = Field(default_factory=list)
    detail_fallback_page_loaded_but_content_missing: bool = False
    routed_surface_unused_matched_actions: List[str] = Field(default_factory=list)
    zero_candidate_route_recovery_attempted: bool = False
    zero_candidate_route_recovery_used: bool = False
    zero_candidate_route_recovery_outcome: str = ""
    zero_candidate_route_recovery_strategy: str = ""
    browserless_runtime_unhealthy_count: int = 0
    playwright_mcp_runtime_unhealthy_count: int = 0
    validated_captures: int = 0
    duplicate_skips: int = 0
    duplicates_skipped_pre_detail: int = 0
    discovery_planner_attempted: bool = False
    discovery_planner_invoked: bool = False
    discovery_planner_steps: int = 0
    discovery_planner_actions: List[Dict[str, str]] = Field(default_factory=list)
    discovery_planner_candidate_actions: List[Dict[str, Any]] = Field(default_factory=list)
    discovery_planner_action_rationale: str = ""
    discovery_planner_surface_belief: str = ""
    discovery_planner_query_variants_tried: List[Dict[str, str]] = Field(default_factory=list)
    discovery_planner_missed_opportunity_flags: List[str] = Field(default_factory=list)
    discovery_visible_filter_groups: List[Dict[str, Any]] = Field(default_factory=list)
    discovery_visible_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    discovery_planner_stop_reason_detail: str = ""
    discovery_filter_match_quality: List[Dict[str, str]] = Field(default_factory=list)
    discovery_candidate_rejection_breakdown_pre_llm: Dict[str, int] = Field(default_factory=dict)
    discovery_phase_timings_ms: Dict[str, int] = Field(default_factory=dict)
    discovery_planner_llm_calls: List[Dict[str, Any]] = Field(default_factory=list)
    discovery_planner_multimodal_attempted: bool = False
    discovery_planner_multimodal_used: bool = False
    discovery_planner_multimodal_backend_supported: bool = False
    discovery_planner_visual_snapshot_count: int = 0
    discovery_planner_visual_fallback_reason: str = ""
    routed_surface_escalated_to_discovery_planner: bool = False
    routed_surface_escalation_reason: str = ""
    routed_surface_state: str = ""
    routed_surface_planner_eligible: bool = False
    routed_surface_planner_trigger: str = ""
    discovery_preflight_cycles: int = 0
    discovery_preflight_steps: int = 0
    discovery_preflight_replanned: bool = False
    discovery_preflight_reveal_clicks: int = 0
    discovery_preflight_scrolls: int = 0
    discovery_replan_attempted: bool = False
    discovery_replan_trigger_reason: str = ""
    discovery_replan_planner_bypassed: bool = False
    discovery_replan_selected_action: str = ""
    discovery_recovery_shortcut_used: bool = False
    discovery_recovery_shortcut_reason: str = ""
    discovery_recovery_shortcut_action: str = ""
    discovery_filter_actions_attempted: int = 0
    discovery_filter_actions_effective: int = 0
    discovery_last_filter_type: str = ""
    discovery_last_filter_value: str = ""
    discovery_actions_attempted: int = 0
    discovery_actions_effective: int = 0
    discovery_actions_ineffective: int = 0
    discovery_actions_invalid: int = 0
    discovery_action_outcome: str = ""
    discovery_last_invalid_reason: str = ""
    discovery_surface_changed: bool = False
    discovery_decision_overridden: bool = False
    discovery_override_reason: str = ""
    discovery_candidate_title_overlap: float = 1.0
    discovery_search_submission_method: str = ""
    discovery_search_queries: List[str] = Field(default_factory=list)
    discovery_last_search_query: str = ""
    failed_discovery_actions: List[str] = Field(default_factory=list)
    listing_urls_skipped_relevance: int = 0
    listing_urls_skipped_location: int = 0
    listing_location_reason_counts: Dict[str, int] = Field(default_factory=dict)
    listing_relevance_reason_counts: Dict[str, int] = Field(default_factory=dict)
    listing_relevance_decisions: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    manual_validation_query_observations: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_link_samples: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_action_samples: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_stagnation_samples: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_selected_listing: Dict[str, Any] = Field(default_factory=dict)
    manual_validation_detail_signals: Dict[str, Any] = Field(default_factory=dict)
    manual_validation_salvage_attempts: List[Dict[str, Any]] = Field(default_factory=list)
    final_evidence_persisted: bool = False
    final_evidence_manifest_path: str = ""
    final_evidence_html_path: str = ""
    final_evidence_text_path: str = ""
    final_evidence_ref_hash: str = ""
    final_evidence_capture_reason: str = ""
    final_evidence_url: str = ""
    final_evidence_title: str = ""
    final_evidence_log_path: str = ""
    final_evidence_log_line: int = 0
    final_evidence_log_ref: str = ""
    final_evidence_confirmation_attempted: bool = False
    final_evidence_confirmation_verdict: str = ""
    final_evidence_confirmation_agrees: bool = False
    final_evidence_confirmation_contradiction: bool = False
    final_evidence_confirmation_recommended_action: str = ""
    final_evidence_confirmation_reason: str = ""
    final_evidence_confirmation_confidence: float = 0.0
    final_evidence_confirmation_log_path: str = ""
    final_evidence_confirmation_log_line: int = 0
    final_evidence_confirmation_log_ref: str = ""
    final_snapshot_persisted: bool = False
    final_snapshot_path: str = ""
    final_snapshot_ref_hash: str = ""
    final_snapshot_capture_reason: str = ""
    final_snapshot_url: str = ""
    final_snapshot_title: str = ""
    final_snapshot_log_path: str = ""
    final_snapshot_log_line: int = 0
    final_snapshot_log_ref: str = ""

class PacketRunTrace(BaseModel):
    """Store the normal operator-facing packet trace [run trace] written during standard Curator runs."""

    app_version: str = APP_VERSION
    git_sha: str = Field(default_factory=_current_app_git_sha)
    run_date: str
    step_cap: int = 0
    packet_id: str
    packet_type: str
    target_url: str
    hostname: str
    final_status: str = ""
    result_class: str = ""
    blocked_reason: str = ""
    browser_backend: str = ""
    browser_backend_primary: str = ""
    browser_backend_final: str = ""
    browser_backend_fallback_used: bool = False
    browser_backend_fallback_attempts: int = 0
    browser_backend_fallback_reason: str = ""
    browser_backend_fallback_skipped_reason: str = ""
    mcp_contention_retry_attempted: bool = False
    mcp_contention_retry_count: int = 0
    mcp_cooldown_started: bool = False
    mcp_cooldown_bypassed_primary: bool = False
    browserless_promoted_early: bool = False
    auth_required: bool = False
    auth_detected: bool = False
    auth_blocked: bool = False
    auth_block_reason: str = ""
    bot_detection_detected: bool = False
    bot_detection_reason: str = ""
    bot_detection_signals: List[str] = Field(default_factory=list)
    provider_unavailable_detected: bool = False
    provider_unavailable_reason: str = ""
    provider_unavailable_url: str = ""
    provider_unavailable_recovery_attempted: bool = False
    provider_unavailable_recovery_outcome: str = ""
    provider_unavailable_recovery_selected_url: str = ""
    provider_unavailable_original_target_url: str = ""
    ats_tenant_capability_lookup_attempted: bool = False
    ats_tenant_capability_cache_hit: bool = False
    ats_tenant_capability_probe_attempted: bool = False
    ats_tenant_capability_probe_outcome: str = ""
    ats_tenant_vendor_version: str = ""
    ats_tenant_vendor_version_source: str = ""
    ats_tenant_capability_profile: str = ""
    ats_tenant_capability_source: str = ""
    ats_tenant_capability_selected_path: str = ""
    ats_tenant_exception_observed: bool = False
    ats_tenant_incompatibility_observed: bool = False
    ats_tenant_incompatibility_kind: str = ""
    ats_tenant_incompatibility_log_path: str = ""
    ats_tenant_incompatibility_log_line: int = 0
    ats_tenant_incompatibility_log_ref: str = ""
    ats_tenant_incompatibility_evidence_excerpt: str = ""
    auth_surface_detected: bool = False
    auth_surface_reason: str = ""
    surface_classification_confidence: float = 0.0
    surface_classification_reason: str = ""
    provider_frame_detected: bool = False
    provider_frame_switch_used: bool = False
    provider_landing_state: str = ""
    provider_candidate_mode: str = ""
    provider_open_search_used: bool = False
    provider_open_search_outcome: str = ""
    provider_open_results_attempted: bool = False
    provider_open_results_outcome: str = ""
    search_recovery_used: bool = False
    search_recovery_attempts: int = 0
    search_recovery_queries: List[str] = Field(default_factory=list)
    search_recovery_success: bool = False
    board_recovery_used: bool = False
    board_recovery_attempts: int = 0
    board_recovery_queries: List[str] = Field(default_factory=list)
    board_recovery_success: bool = False
    board_recovery_candidate_count: int = 0
    board_recovery_candidate_snippet_available_count: int = 0
    board_recovery_target_accepted: bool = False
    board_recovery_target_rejected_reason: str = ""
    board_recovery_target_kind: str = ""
    greenhouse_custom_frontend_detected: bool = False
    greenhouse_job_id_hint_detected: bool = False
    greenhouse_source_token_detected: bool = False
    greenhouse_board_token_detected: bool = False
    board_recovery_llm_attempted: bool = False
    board_recovery_llm_invoked: bool = False
    board_recovery_llm_decision: str = ""
    board_recovery_llm_reason: str = ""
    board_recovery_llm_selected_url: str = ""
    board_recovery_llm_candidate_count: int = 0
    board_recovery_prefer_current_surface: bool = False
    blocked_recovery_trigger: str = ""
    blocked_recovery_selected_url: str = ""
    recovery_override_applied: bool = False
    routing_target_selected: str = ""
    routing_target_kind: str = ""
    routing_same_surface_unlock: bool = False
    routing_scope_override_applied: bool = False
    routing_listing_surface_preference_applied: bool = False
    routing_preferred_surface_kind: str = ""
    routing_suppressed_detail_candidate_count: int = 0
    public_hub_visible_job_anchor_count: int = 0
    public_hub_scoped_listing_form_detected: bool = False
    public_hub_scoped_search_used: bool = False
    public_hub_global_search_suppressed: bool = False
    routing_handoff_result: str = ""
    routing_surface_changed: bool = False
    routing_origin_url: str = ""
    routing_post_navigation_url: str = ""
    routing_post_navigation_title: str = ""
    routing_selected_candidate_reasons: List[str] = Field(default_factory=list)
    effective_surface_mode: str = ""
    effective_surface_frame_count: int = 0
    routed_surface_preflight_action: str = ""
    routed_surface_restore_before_planner: bool = False
    routed_surface_restore_before_planner_reason: str = ""
    routed_surface_restore_before_planner_url: str = ""
    routing_loop_prevented_count: int = 0
    visited_routing_urls: List[str] = Field(default_factory=list)
    failed_routing_targets: List[str] = Field(default_factory=list)
    routing_score_reasons: List[Dict[str, Any]] = Field(default_factory=list)
    planner_attempted: bool = False
    gemma_invoked: bool = False
    planner_failure_reason: str = ""
    planner_steps: int = 0
    planner_stop_reason: str = ""
    planner_candidate_actions: List[Dict[str, Any]] = Field(default_factory=list)
    planner_action_rationale: str = ""
    planner_surface_belief: str = ""
    planner_missed_opportunity_flags: List[str] = Field(default_factory=list)
    planner_stop_reason_detail: str = ""
    planner_blocked_action_reason: str = ""
    planner_target_kind: str = ""
    planner_repeated_target_count: int = 0
    planner_visible_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    planner_phase_timings_ms: Dict[str, int] = Field(default_factory=dict)
    planner_llm_calls: List[Dict[str, Any]] = Field(default_factory=list)
    planner_multimodal_attempted: bool = False
    planner_multimodal_used: bool = False
    planner_multimodal_backend_supported: bool = False
    planner_visual_snapshot_count: int = 0
    planner_visual_fallback_reason: str = ""
    llm_debug_capture_enabled: bool = False
    llm_debug_capture_path: str = ""
    llm_debug_capture_recorded: bool = False
    llm_usage_available: bool = False
    llm_usage_source: str = ""
    llm_usage_estimated: bool = False
    wall_seconds: float = 0.0
    peak_memory_mb: float = 0.0
    extraction_quality: Dict[str, Any] = Field(default_factory=dict)
    listing_urls_discovered: int = 0
    listing_urls_filtered: int = 0
    listing_filter_reason_counts: Dict[str, int] = Field(default_factory=dict)
    public_hub_dom_ats_scan_attempted: bool = False
    public_hub_dom_ats_scan_outcome: str = ""
    evidence_contradiction_planner_gate_triggered: bool = False
    listing_discovery_rounds: int = 0
    listing_candidate_budget_initial: int = 0
    listing_candidate_budget_final: int = 0
    listing_urls_discovered_total: int = 0
    listing_urls_seen_total: int = 0
    listing_discovery_expanded: bool = False
    listing_discovery_stop_reason: str = ""
    listing_collection_mode_last: str = ""
    ats_router_stage: str = ""
    ats_router_strategy: str = ""
    ats_router_platform: str = ""
    ats_router_match_reason: str = ""
    ats_router_target_url: str = ""
    ats_router_probe_failure_reason: str = ""
    frontend_provider: str = ""
    frontend_provider_match_stage: str = ""
    frontend_provider_confidence: float = 0.0
    frontend_provider_strategy: str = ""
    slug: str = ""
    slug_source: str = ""
    slug_normalized: str = ""
    direct_api_pivot_attempted: bool = False
    direct_api_pivot_used: bool = False
    direct_api_pivot_protocol: str = ""
    direct_job_link_ats_attempted: bool = False
    direct_job_link_ats_used: bool = False
    direct_job_link_ats_platform: str = ""
    network_detection_attempted: bool = False
    network_detection_used: bool = False
    career_page_early_planner_escalation: bool = False
    career_page_early_planner_reason: str = ""
    vanity_ats_inference_attempted: bool = False
    vanity_ats_inference_stage: str = ""
    vanity_ats_inference_platform: str = ""
    vanity_ats_inference_used: bool = False
    vanity_ats_inference_failure_reason: str = ""
    ats_cache_lookup_attempted: bool = False
    ats_cache_hit: bool = False
    ats_cache_platform: str = ""
    ats_cache_used_for_pivot: bool = False
    ats_cache_conflict_detected: bool = False
    ats_cache_refreshed: bool = False
    first_job_ats_pivot_attempted: bool = False
    first_job_ats_pivot_used: bool = False
    first_job_ats_pivot_platform: str = ""
    first_job_ats_pivot_source_url: str = ""
    first_job_ats_pivot_failure_reason: str = ""
    post_route_ats_pivot_reason: str = ""
    recovered_ats_target: str = ""
    recovered_ats_platform: str = ""
    workday_api_fetch_attempted: bool = False
    workday_api_fetch_succeeded: bool = False
    workday_api_fetch_failed: bool = False
    ats_api_session_bootstrap_succeeded: bool = False
    workday_api_block_reason: str = ""
    workday_api_jobs_found: int = 0
    workday_api_query: str = ""
    workday_api_pages_fetched: int = 0
    workday_api_fallback_to_browser: bool = False
    ats_api_response_snapshot_persisted: bool = False
    ats_api_response_snapshot_bytes: int = 0
    ats_api_response_snapshot_truncated: bool = False
    detail_fetch_attempted: int = 0
    detail_fetch_succeeded: int = 0
    detail_fetch_failed: int = 0
    detail_enrichment_budget_exhausted: bool = False
    detail_surface_provider: str = ""
    detail_fallback_mode: str = ""
    detail_fallback_guard_triggered: bool = False
    detail_fallback_terminal_reason: str = ""
    detail_fallback_content_seeded: bool = False
    detail_fallback_extraction_strategy: str = ""
    detail_planner_allowed: bool = False
    detail_planner_invoked: bool = False
    detail_planner_stop_reason: str = ""
    detail_planner_shadow_dom_checked: bool = False
    detail_planner_shadow_dom_detected: bool = False
    detail_salvage_attempted: bool = False
    detail_salvage_used: bool = False
    detail_salvage_source: str = ""
    detail_navigation_targets_exhausted: List[str] = Field(default_factory=list)
    detail_fallback_description_ready: bool = False
    detail_fallback_degraded_reason: str = ""
    detail_fallback_page_loaded_but_content_missing: bool = False
    routed_surface_unused_matched_actions: List[str] = Field(default_factory=list)
    zero_candidate_route_recovery_attempted: bool = False
    zero_candidate_route_recovery_used: bool = False
    zero_candidate_route_recovery_outcome: str = ""
    zero_candidate_route_recovery_strategy: str = ""
    browserless_runtime_unhealthy_count: int = 0
    playwright_mcp_runtime_unhealthy_count: int = 0
    validated_captures: int = 0
    duplicate_skips: int = 0
    duplicates_skipped_pre_detail: int = 0
    discovery_planner_attempted: bool = False
    discovery_planner_invoked: bool = False
    discovery_planner_steps: int = 0
    discovery_planner_actions: List[Dict[str, str]] = Field(default_factory=list)
    discovery_planner_candidate_actions: List[Dict[str, Any]] = Field(default_factory=list)
    discovery_planner_action_rationale: str = ""
    discovery_planner_surface_belief: str = ""
    discovery_planner_query_variants_tried: List[Dict[str, str]] = Field(default_factory=list)
    discovery_planner_missed_opportunity_flags: List[str] = Field(default_factory=list)
    discovery_visible_filter_groups: List[Dict[str, Any]] = Field(default_factory=list)
    discovery_visible_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    discovery_planner_stop_reason_detail: str = ""
    discovery_filter_match_quality: List[Dict[str, str]] = Field(default_factory=list)
    discovery_candidate_rejection_breakdown_pre_llm: Dict[str, int] = Field(default_factory=dict)
    discovery_phase_timings_ms: Dict[str, int] = Field(default_factory=dict)
    discovery_planner_llm_calls: List[Dict[str, Any]] = Field(default_factory=list)
    discovery_planner_multimodal_attempted: bool = False
    discovery_planner_multimodal_used: bool = False
    discovery_planner_multimodal_backend_supported: bool = False
    discovery_planner_visual_snapshot_count: int = 0
    discovery_planner_visual_fallback_reason: str = ""
    routed_surface_escalated_to_discovery_planner: bool = False
    routed_surface_escalation_reason: str = ""
    routed_surface_state: str = ""
    routed_surface_planner_eligible: bool = False
    routed_surface_planner_trigger: str = ""
    discovery_preflight_cycles: int = 0
    discovery_preflight_steps: int = 0
    discovery_preflight_replanned: bool = False
    discovery_preflight_reveal_clicks: int = 0
    discovery_preflight_scrolls: int = 0
    discovery_replan_attempted: bool = False
    discovery_replan_trigger_reason: str = ""
    discovery_replan_planner_bypassed: bool = False
    discovery_replan_selected_action: str = ""
    discovery_recovery_shortcut_used: bool = False
    discovery_recovery_shortcut_reason: str = ""
    discovery_recovery_shortcut_action: str = ""
    discovery_filter_actions_attempted: int = 0
    discovery_filter_actions_effective: int = 0
    discovery_last_filter_type: str = ""
    discovery_last_filter_value: str = ""
    discovery_actions_attempted: int = 0
    discovery_actions_effective: int = 0
    discovery_actions_ineffective: int = 0
    discovery_actions_invalid: int = 0
    discovery_action_outcome: str = ""
    discovery_last_invalid_reason: str = ""
    discovery_surface_changed: bool = False
    discovery_decision_overridden: bool = False
    discovery_override_reason: str = ""
    discovery_candidate_title_overlap: float = 1.0
    discovery_search_submission_method: str = ""
    discovery_search_queries: List[str] = Field(default_factory=list)
    discovery_last_search_query: str = ""
    failed_discovery_actions: List[str] = Field(default_factory=list)
    listing_urls_skipped_relevance: int = 0
    listing_urls_skipped_location: int = 0
    listing_location_reason_counts: Dict[str, int] = Field(default_factory=dict)
    listing_relevance_reason_counts: Dict[str, int] = Field(default_factory=dict)
    listing_relevance_decisions: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    manual_validation_query_observations: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_link_samples: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_action_samples: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_stagnation_samples: List[Dict[str, Any]] = Field(default_factory=list)
    manual_validation_selected_listing: Dict[str, Any] = Field(default_factory=dict)
    manual_validation_detail_signals: Dict[str, Any] = Field(default_factory=dict)
    manual_validation_salvage_attempts: List[Dict[str, Any]] = Field(default_factory=list)
    final_evidence_persisted: bool = False
    final_evidence_manifest_path: str = ""
    final_evidence_html_path: str = ""
    final_evidence_text_path: str = ""
    final_evidence_ref_hash: str = ""
    final_evidence_capture_reason: str = ""
    final_evidence_url: str = ""
    final_evidence_title: str = ""
    final_evidence_log_path: str = ""
    final_evidence_log_line: int = 0
    final_evidence_log_ref: str = ""
    final_evidence_confirmation_attempted: bool = False
    final_evidence_confirmation_verdict: str = ""
    final_evidence_confirmation_agrees: bool = False
    final_evidence_confirmation_contradiction: bool = False
    final_evidence_confirmation_recommended_action: str = ""
    final_evidence_confirmation_reason: str = ""
    final_evidence_confirmation_confidence: float = 0.0
    final_evidence_confirmation_log_path: str = ""
    final_evidence_confirmation_log_line: int = 0
    final_evidence_confirmation_log_ref: str = ""
    final_snapshot_persisted: bool = False
    final_snapshot_path: str = ""
    final_snapshot_ref_hash: str = ""
    final_snapshot_capture_reason: str = ""
    final_snapshot_url: str = ""
    final_snapshot_title: str = ""
    final_snapshot_log_path: str = ""
    final_snapshot_log_line: int = 0
    final_snapshot_log_ref: str = ""

def choose_best_description_candidate(candidates: Iterable[Dict[str, str]]) -> Optional[DescriptionCandidate]:
    """Choose the strongest description source [candidate] from already-collected text without scraping again."""

    ranked: List[DescriptionCandidate] = []
    for candidate in candidates:
        text = _normalize_text(candidate.get("text"))
        if not text:
            continue
        score, reasons = _candidate_score(text)
        ranked.append(
            DescriptionCandidate(
                selector=str(candidate.get("selector") or "unknown"),
                text=text,
                score=score,
                reason=", ".join(reasons) or "length",
            )
        )
    if not ranked:
        return None
    ranked.sort(key=lambda item: (item.score, len(item.text), item.selector.count(" ")), reverse=True)
    return ranked[0]

def capture_to_payload(capture: ScrapedJobCapture) -> Dict[str, Any]:
    """Turn a typed capture model [model] into the plain dictionary [payload] used by persistence code."""

    payload = _model_dump(capture)
    payload["source_url"] = payload.get("source_url") or payload.get("job_url")
    return payload
