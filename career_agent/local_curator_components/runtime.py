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
"""Internal Curator runtime implementation."""

from __future__ import annotations

import json
import random
import re
import resource
import subprocess
import threading
import time
import unicodedata
import uuid
import http.cookiejar
import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, quote, unquote, urldefrag, urljoin, urlparse, urlencode, urlunparse
import urllib.request
from urllib import error as urllib_error

from pydantic import BaseModel, Field

from .. import __version__ as APP_VERSION
from ..browser_auth import bot_detection_probe, is_linkedin_url, linkedin_session_probe
from ..browser_browserless import BrowserlessBrowserRuntime
from ..browser_mcp import (
    BrowserBackendError,
    BrowserRuntime,
    BrowserSession,
    GENERIC_LINK_LABELS,
    PlaywrightMcpBrowserRuntime,
)
from ..ats_capabilities import (
    TenantAtsCapability,
    capability_active_probe_needed,
    capability_record_from_cache,
    capability_record_to_cache,
    capability_selected_path,
    default_tenant_capability,
    detect_capability_incompatibility,
    merge_capability_observation,
    observe_response_capability,
    observe_route_capability,
    raw_payload_excerpt,
    tenant_key_for_route,
)
from ..ats_router import AtsRouteResult, classify_ats_route, probe_ats_route
from ..ats_cache import (
    cached_route_for_source,
    lookup_ats_hint,
    lookup_same_day_tenant_capability,
    record_ats_incompatibility,
    refresh_ats_hint,
    refresh_tenant_capability,
)
from ..career_logic import load_machine_l0_rules
from ..curator_context import build_curator_context, write_curator_context, curator_context_path
from ..curator_identity import build_identity
from ..curator_persistence import (
    append_curator_progress_log,
    curator_final_evidence_paths,
    curator_final_snapshot_ref_hash,
    curator_text_log_path,
    curator_final_snapshot_path,
    finalize_curator_run,
    prepare_persist_result,
    write_curator_profile_run_summary,
)
from ..curator_registry import build_registry_indexes, has_identity_collision, is_repost, load_registry
from ..llm import (
    backend_supports_multimodal,
    invoke_backend_with_metadata,
    invoke_multimodal_backend_with_metadata,
    resolve_runtime_settings,
)
from ..profiles import resolve_profile_output_dir, resolve_profile_output_file
from ..contracts import utc_now_iso
from ..site_detection import (
    UnifiedDetectionResult,
    detect_site,
    direct_api_pivot_route,
    normalize_slug,
    route_supports_direct_api_pivot,
)

from .. import local_curator_helpers as _local_curator_helpers
from .. import local_curator_models as _local_curator_models
from .. import local_curator_traces as _local_curator_traces
from .facade import install_local_curator_exports, local_curator_facade_attr


install_local_curator_exports(
    globals(),
    _local_curator_models,
    _local_curator_helpers,
    _local_curator_traces,
)

FINAL_EVIDENCE_HTML_MAX_CHARS = 2_000_000
FINAL_EVIDENCE_TEXT_MAX_CHARS = 500_000
FINAL_EVIDENCE_SNAPSHOT_TEXT_MAX_CHARS = 12_000
FINAL_EVIDENCE_EMBEDDED_DATA_SAMPLE_LIMIT = 6
FINAL_EVIDENCE_EMBEDDED_DATA_SNIPPET_CHARS = 2_000
FINAL_EVIDENCE_NETWORK_EVENT_LIMIT = 12
FINAL_EVIDENCE_CONFIRMATION_ALLOWED_REASONS = {
    "no_jobs_visible_on_surface",
    "no_relevant_listing_candidates",
    "routed_search_exhausted_no_relevant_jobs",
}

class LocalCuratorRuntimeMixin:
    def __init__(self, config: Dict[str, Any], *, run_date: str | None = None, trace_label: str | None = None) -> None:
        self.config = config
        self.scraper_config = dict(config.get("scraper", {}))
        self.browser_config = dict(config.get("browser", {}))
        self.curator_llm = resolve_runtime_settings(config, "curator")
        self.machine_l0_rules = local_curator_facade_attr("load_machine_l0_rules", load_machine_l0_rules)(config)
        self.curator_relevance_mode = str(
            self.machine_l0_rules.get("curator_relevance_mode") or "balanced"
        ).casefold()
        self._title_include_terms = [str(item) for item in self.machine_l0_rules.get("title_include", []) if str(item).strip()]
        self._title_exclude_terms = [str(item) for item in self.machine_l0_rules.get("title_exclude", []) if str(item).strip()]
        self._seniority_include_terms = [
            str(item) for item in self.machine_l0_rules.get("seniority_include", []) if str(item).strip()
        ]
        self._domain_exclude_terms = [
            str(item) for item in self.machine_l0_rules.get("domain_exclude_keywords", []) if str(item).strip()
        ]
        self._allowed_family_tokens = _role_family_tokens(self._title_include_terms)
        self._include_phrase_map = _normalized_phrase_map(self._title_include_terms)
        self._title_exclude_phrase_map = _normalized_phrase_map(self._title_exclude_terms)
        self._domain_exclude_phrase_map = _normalized_phrase_map(self._domain_exclude_terms)
        self._seniority_phrase_map = _normalized_phrase_map(self._seniority_include_terms)
        self._include_token_support = _token_support_set(self._title_include_terms)
        self._supported_profile_terms = {
            *self._include_token_support,
            *self._include_phrase_map.keys(),
        }
        self._routing_include_phrases = [
            str(item) for item in self.machine_l0_rules.get("routing_include_phrases", []) if str(item).strip()
        ]
        self._routing_category_regex_strings = [
            str(item) for item in self.machine_l0_rules.get("routing_category_regexes", []) if str(item).strip()
        ]
        self._routing_category_patterns: List[re.Pattern[str]] = []
        for pattern in self._routing_category_regex_strings:
            try:
                self._routing_category_patterns.append(re.compile(pattern, re.IGNORECASE))
            except re.error:
                continue
        self._routing_family_queries = [
            str(item) for item in self.machine_l0_rules.get("routing_family_queries", []) if str(item).strip()
        ]
        self._location_exclude_onsite_outside = str(
            self.machine_l0_rules.get("location_exclude_onsite_outside") or ""
        ).strip().upper()
        self.planner_max_steps = int(self.scraper_config.get("gemma_planner_max_steps", DEFAULT_PLANNER_MAX_STEPS))
        self.planner_multimodal_enabled = bool(self.scraper_config.get("planner_multimodal_enabled", True))
        self.discovery_planner_multimodal_enabled = bool(
            self.scraper_config.get("discovery_planner_multimodal_enabled", True)
        )
        self.planner_multimodal_include_previous = bool(
            self.scraper_config.get("planner_multimodal_include_previous", True)
        )
        self.planner_multimodal_max_images = max(1, int(self.scraper_config.get("planner_multimodal_max_images", 2) or 2))
        self.planner_multimodal_image_max_bytes = max(
            65536,
            int(self.scraper_config.get("planner_multimodal_image_max_bytes", 524288) or 524288),
        )
        self.planner_snapshot_format = str(self.browser_config.get("planner_snapshot_format") or "jpeg").strip().casefold()
        if self.planner_snapshot_format not in {"jpeg", "png"}:
            self.planner_snapshot_format = "jpeg"
        self.planner_snapshot_quality = max(
            1,
            min(int(self.browser_config.get("planner_snapshot_quality", 60) or 60), 100),
        )
        self.search_recovery_max_attempts = int(
            self.scraper_config.get(
                "search_recovery_max_attempts",
                self.scraper_config.get("google_fallback_max_attempts", DEFAULT_SEARCH_RECOVERY_MAX_ATTEMPTS),
            )
        )
        self.search_provider = str(self.scraper_config.get("search_provider") or "searxng").strip().casefold()
        self.searxng_base_url = str(self.scraper_config.get("searxng_base_url") or "").strip()
        self.searxng_timeout_seconds = max(
            1,
            int(self.scraper_config.get("searxng_timeout_seconds", 15) or 15),
        )
        self.searxng_max_attempts = max(
            1,
            int(self.scraper_config.get("searxng_max_attempts", 2) or 2),
        )
        self.searxng_rate_limit_enabled = bool(self.scraper_config.get("searxng_rate_limit_enabled", True))
        self.searxng_min_delay_seconds = float(self.scraper_config.get("searxng_min_delay_seconds", 2) or 2)
        self.searxng_max_delay_seconds = float(self.scraper_config.get("searxng_max_delay_seconds", 5) or 5)
        self.career_page_extended_discovery_enabled = bool(
            self.scraper_config.get("career_page_extended_discovery_enabled", True)
        )
        self.career_page_extended_discovery_rounds = max(
            1,
            int(
                self.scraper_config.get(
                    "career_page_extended_discovery_rounds",
                    DEFAULT_CAREER_PAGE_DISCOVERY_ROUNDS,
                )
                or DEFAULT_CAREER_PAGE_DISCOVERY_ROUNDS
            ),
        )
        self.career_page_extended_discovery_step = max(
            1,
            int(
                self.scraper_config.get(
                    "career_page_extended_discovery_step",
                    DEFAULT_CAREER_PAGE_DISCOVERY_STEP,
                )
                or DEFAULT_CAREER_PAGE_DISCOVERY_STEP
            ),
        )
        self.career_page_extended_discovery_navigation_step_cap = max(
            1,
            int(
                self.scraper_config.get(
                    "career_page_extended_discovery_navigation_step_cap",
                    DEFAULT_CAREER_PAGE_DISCOVERY_NAVIGATION_STEP_CAP,
                )
                or DEFAULT_CAREER_PAGE_DISCOVERY_NAVIGATION_STEP_CAP
            ),
        )
        self.career_page_extended_discovery_search_query_cap = max(
            1,
            int(
                self.scraper_config.get(
                    "career_page_extended_discovery_search_query_cap",
                    DEFAULT_CAREER_PAGE_DISCOVERY_SEARCH_QUERY_CAP,
                )
                or DEFAULT_CAREER_PAGE_DISCOVERY_SEARCH_QUERY_CAP
            ),
        )
        self.run_date = str(run_date or "").strip()
        self.trace_label = _sanitize_trace_label(trace_label)
        self._progress_stage_context = threading.local()
        self._progress_stage_lock = threading.Lock()
        self._active_stage_run_ids: set[str] = set()
        self._expired_stage_run_ids: set[str] = set()
        self._current_run_id = ""
        self._mcp_cooldown_packets_remaining = 0
        self._workday_session_openers: Dict[str, tuple[AtsRouteResult, Any]] = {}
        self.llm_debug_capture_enabled = bool(self.curator_llm.get("debug_capture_enabled"))
        self.llm_debug_capture_scope = str(self.curator_llm.get("debug_capture_scope") or "failures_only").strip().casefold()
        if self.llm_debug_capture_scope not in {"failures_only"}:
            self.llm_debug_capture_scope = "failures_only"
        self.llm_debug_capture_detail = str(self.curator_llm.get("debug_capture_detail") or "sanitized_raw").strip().casefold()
        if self.llm_debug_capture_detail not in {"sanitized_raw"}:
            self.llm_debug_capture_detail = "sanitized_raw"
        self.llm_debug_capture_max_chars = max(256, int(self.curator_llm.get("debug_capture_max_chars", 12000) or 12000))
        self.final_snapshot_debug_enabled = bool(config.get("curator", {}).get("final_snapshot_debug_enabled"))
        self.final_evidence_debug_enabled = bool(config.get("curator", {}).get("final_evidence_debug_enabled"))
        self.final_evidence_confirmation_enabled = bool(config.get("curator", {}).get("final_evidence_confirmation_enabled"))

    def _append_manual_validation_sample(
        self,
        metrics: Dict[str, Any],
        key: str,
        sample: Dict[str, Any],
        *,
        limit: int = 8,
    ) -> None:
        """Append a compact manual-validation sample while keeping packet traces bounded."""
        if not isinstance(sample, dict):
            return
        normalized = {str(k): v for k, v in sample.items() if v not in (None, "", [], {})}
        if not normalized:
            return
        values = [dict(item) for item in metrics.get(key, []) if isinstance(item, dict)]
        if normalized not in values:
            values.append(normalized)
        metrics[key] = values[-limit:]

    def _record_manual_validation_query_observation(
        self,
        metrics: Dict[str, Any],
        *,
        query: str,
        surface: DiscoverySurfaceFingerprint,
        surface_changed: bool,
    ) -> None:
        """Record one operator-visible search observation for later manual review."""
        rendered = _normalize_text(query)
        if not rendered:
            return
        self._append_manual_validation_sample(
            metrics,
            "manual_validation_query_observations",
            {
                "query": rendered[:160],
                "url": str(getattr(surface, "current_url", "") or "")[:240],
                "title": str(getattr(surface, "page_title", "") or "")[:160],
                "visible_job_cards": len([item for item in (getattr(surface, "candidate_titles", []) or []) if item]),
                "visible_job_links": len([item for item in (getattr(surface, "candidate_hrefs", []) or []) if item]),
                "result_state": "visible_results" if (getattr(surface, "candidate_hrefs", []) or []) else "no_visible_results",
                "surface_changed": bool(surface_changed),
            },
            limit=12,
        )

    def _record_manual_validation_action_sample(
        self,
        metrics: Dict[str, Any],
        *,
        action: str,
        target: str,
        outcome: str,
        reason: str,
        invalid_reason: str = "",
    ) -> None:
        """Record one discovery action outcome for operator-side replay/debugging."""
        self._append_manual_validation_sample(
            metrics,
            "manual_validation_action_samples",
            {
                "action": str(action or "")[:48],
                "target": _normalize_text(target)[:160],
                "outcome": str(outcome or "")[:48],
                "reason": str(reason or "")[:160],
                "invalid_reason": str(invalid_reason or "")[:160],
            },
            limit=16,
        )

    def _record_manual_validation_stagnation_sample(
        self,
        metrics: Dict[str, Any],
        *,
        before: DiscoverySurfaceFingerprint,
        after: DiscoverySurfaceFingerprint,
        surface_changed: bool,
        candidate_title_overlap: float,
    ) -> None:
        """Record a no-progress sample so a human can confirm the surface truly stagnated."""
        self._append_manual_validation_sample(
            metrics,
            "manual_validation_stagnation_samples",
            {
                "before_url": str(getattr(before, "current_url", "") or "")[:240],
                "after_url": str(getattr(after, "current_url", "") or "")[:240],
                "before_title": str(getattr(before, "page_title", "") or "")[:160],
                "after_title": str(getattr(after, "page_title", "") or "")[:160],
                "before_visible_job_cards": len([item for item in (getattr(before, "candidate_titles", []) or []) if item]),
                "after_visible_job_cards": len([item for item in (getattr(after, "candidate_titles", []) or []) if item]),
                "surface_changed": bool(surface_changed),
                "candidate_title_overlap": round(float(candidate_title_overlap or 0.0), 3),
            },
            limit=8,
        )

    def _record_manual_validation_selected_listing(
        self,
        metrics: Dict[str, Any],
        *,
        title: str,
        url: str,
        relevant_listing_count: int = 0,
        relevant_listings_existed: bool | None = None,
    ) -> None:
        """Record the selected detail candidate so operators can inspect the exact job Curator chose."""
        metrics["manual_validation_selected_listing"] = {
            "title": _normalize_text(title)[:160],
            "url": str(url or "")[:240],
            "relevant_listing_count": int(relevant_listing_count or 0),
            "relevant_listings_existed": (
                bool(relevant_listings_existed)
                if relevant_listings_existed is not None
                else bool(relevant_listing_count)
            ),
        }

    def _record_manual_validation_detail_signals(
        self,
        page: BrowserSession,
        metrics: Dict[str, Any],
        *,
        title: str,
        company: str,
        location: str,
        url: str,
        best_candidate_text: str,
        body_text: str,
    ) -> None:
        """Capture the visible detail-page signals used to justify a terminal extraction outcome."""
        combined = " ".join(part for part in (title, company, location, body_text[:2400]) if part).casefold()
        metrics["manual_validation_detail_signals"] = {
            "url": str(url or "")[:240],
            "title_present": bool(_normalize_text(title)),
            "company_present": bool(_normalize_text(company)),
            "location_present": bool(_normalize_text(location)),
            "apply_signal_present": any(token in combined for token in ("apply", "submit application", "continue application")),
            "description_candidate_present": bool(_normalize_text(best_candidate_text)),
            "description_candidate_chars": len(_normalize_text(best_candidate_text)),
            "body_chars": len(_normalize_text(body_text)),
        }

    def _record_manual_validation_salvage_attempt(
        self,
        metrics: Dict[str, Any],
        *,
        source: str,
        candidate_count: int,
        used: bool,
        description_chars: int,
        failure_reasons: Iterable[str],
    ) -> None:
        """Record the deterministic detail-salvage sources tried before planner fallback."""
        self._append_manual_validation_sample(
            metrics,
            "manual_validation_salvage_attempts",
            {
                "source": str(source or "")[:64],
                "candidate_count": int(candidate_count or 0),
                "used": bool(used),
                "description_chars": int(description_chars or 0),
                "failure_reasons": [str(item) for item in failure_reasons if str(item)][:6],
            },
            limit=12,
        )

    def _record_terminal_manual_validation_evidence(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        blocked_reason: str,
    ) -> None:
        """Capture a compact final surface summary for manual validation of terminal outcomes."""
        current_url = str(page.current_url() or packet.get("target_url") or "").strip()
        page_title = _clean_page_title(page.title()) if hasattr(page, "title") else ""
        try:
            controls = self._career_page_navigation_controls(page, metrics=metrics)
            visible_filter_groups = self._visible_filter_groups(page, packet, metrics=metrics)
            matched_filter_targets = self._ordered_profile_matched_filter_targets(visible_filter_groups, packet)
            visible_links = self._effective_surface_links(page, metrics=metrics, limit=24)
            visible_evidence_summary = self._discovery_visible_evidence_summary(
                page=page,
                packet=packet,
                controls=controls,
                visible_filter_groups=visible_filter_groups,
                matched_filter_targets=matched_filter_targets,
                ats_targets=[],
                visible_links=visible_links,
            )
        except Exception:
            controls = []
            visible_filter_groups = []
            visible_links = []
            visible_evidence_summary = {
                "visible_job_cards": 0,
                "search_inputs": 0,
                "pagination_controls": 0,
                "visible_links": 0,
            }
        metrics["manual_validation_evidence_summary"] = {
            "final_surface_url": current_url[:240],
            "final_surface_title": page_title[:160],
            "packet_type": str(packet.get("packet_type") or "")[:64],
            "blocked_reason": str(blocked_reason or "")[:160],
            "listing_discovery_stop_reason": str(metrics.get("listing_discovery_stop_reason") or "")[:160],
            "visible_job_cards": int(visible_evidence_summary.get("visible_job_cards", 0) or 0),
            "search_inputs": int(visible_evidence_summary.get("search_inputs", 0) or 0),
            "pagination_controls": int(visible_evidence_summary.get("pagination_controls", 0) or 0),
            "visible_links": int(visible_evidence_summary.get("visible_links", 0) or 0),
            "listing_urls_discovered": int(metrics.get("listing_urls_discovered", 0) or 0),
            "listing_urls_skipped_relevance": int(metrics.get("listing_urls_skipped_relevance", 0) or 0),
            "listing_urls_skipped_location": int(metrics.get("listing_urls_skipped_location", 0) or 0),
        }
        link_samples: List[Dict[str, Any]] = []
        for item in visible_links[:10]:
            href = str(item.get("href") or "")
            text = _normalize_text(item.get("text"))
            rejection_reason = self._listing_url_rejection_reason(current_url, href, text, packet)
            if not rejection_reason:
                continue
            link_samples.append(
                {
                    "text": text[:160],
                    "href": href[:240],
                    "rejection_reason": rejection_reason[:120],
                }
            )
        if link_samples:
            metrics["manual_validation_link_samples"] = link_samples[:6]

    def _final_snapshot_eligible(self, blocked_reason: str) -> bool:
        """Return whether a terminal packet outcome should persist an optional final visual snapshot."""
        return str(blocked_reason or "").strip() in {
            "no_jobs_visible_on_surface",
            "no_relevant_listing_candidates",
            "routed_search_exhausted_no_relevant_jobs",
            "detail_page_loaded_but_content_missing",
        }

    def _final_evidence_confirmation_eligible(self, blocked_reason: str) -> bool:
        """Return whether a terminal packet outcome should trigger the evidence-only LLM confirmation."""
        return str(blocked_reason or "").strip() in FINAL_EVIDENCE_CONFIRMATION_ALLOWED_REASONS

    def _final_evidence_confirmation_action_is_terminal(self, action: str) -> bool:
        """Return whether a confirmation recommendation is terminal rather than exploratory."""
        normalized = re.sub(r"[^a-z0-9_ -]+", "", str(action or "").strip().lower())
        if not normalized:
            return False
        exact_terminal_actions = {
            "stop",
            "end",
            "finish",
            "terminate",
            "noop",
            "no_op",
            "no-op",
            "no action",
            "no_action",
            "accept_terminal_conclusion",
            "accept_current_conclusion",
            "record_terminal_outcome",
            "end_packet",
        }
        if normalized in exact_terminal_actions:
            return True
        if normalized.startswith(
            (
                "stop_with_",
                "end_with_",
                "finish_with_",
                "terminate_with_",
                "accept_",
                "record_",
            )
        ):
            exploratory_tokens = (
                "search",
                "click",
                "scroll",
                "navigate",
                "retry",
                "replan",
                "load_more",
                "next_page",
                "pivot",
                "broaden",
            )
            return not any(token in normalized for token in exploratory_tokens)
        return False

    def _record_final_evidence_confirmation_result(
        self,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        backend_name: str = "",
        manifest_path: Path | None = None,
    ) -> None:
        """Persist the evidence-only confirmation outcome into logs and the optional manifest."""
        confirmation_log_path = append_curator_progress_log(
            self.config,
            self.run_date,
            run_id=self._current_run_id or None,
            message=(
                f"final_evidence_confirmation verdict={str(metrics.get('final_evidence_confirmation_verdict') or '')[:64]} "
                f"agrees={'true' if metrics.get('final_evidence_confirmation_agrees') else 'false'} "
                f"contradiction={'true' if metrics.get('final_evidence_confirmation_contradiction') else 'false'} "
                f"recommended_next_action={str(metrics.get('final_evidence_confirmation_recommended_action') or '')[:120]} "
                f"confidence={float(metrics.get('final_evidence_confirmation_confidence', 0.0) or 0.0):.2f} "
                f"reason={str(metrics.get('final_evidence_confirmation_reason') or '')[:160]}"
            ),
            packet=packet,
            backend=backend_name,
        )
        line_number = 0
        try:
            with confirmation_log_path.open("r", encoding="utf-8") as handle:
                line_number = sum(1 for _ in handle)
        except Exception:
            line_number = 0
        metrics["final_evidence_confirmation_log_path"] = str(confirmation_log_path)
        metrics["final_evidence_confirmation_log_line"] = int(line_number or 0)
        metrics["final_evidence_confirmation_log_ref"] = (
            f"{confirmation_log_path}:{line_number}" if line_number else str(confirmation_log_path)
        )
        if manifest_path is not None and manifest_path.exists():
            try:
                manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(manifest_payload, dict):
                    manifest_payload["evidence_only_llm_confirmation"] = {
                        "attempted": True,
                        "verdict": str(metrics.get("final_evidence_confirmation_verdict") or ""),
                        "agrees": bool(metrics.get("final_evidence_confirmation_agrees")),
                        "contradiction": bool(metrics.get("final_evidence_confirmation_contradiction")),
                        "recommended_next_action": str(metrics.get("final_evidence_confirmation_recommended_action") or ""),
                        "reason": str(metrics.get("final_evidence_confirmation_reason") or ""),
                        "confidence": float(metrics.get("final_evidence_confirmation_confidence", 0.0) or 0.0),
                        "log_path": str(metrics.get("final_evidence_confirmation_log_path") or ""),
                        "log_line": int(metrics.get("final_evidence_confirmation_log_line", 0) or 0),
                        "log_ref": str(metrics.get("final_evidence_confirmation_log_ref") or ""),
                    }
                    manifest_path.write_text(
                        json.dumps(manifest_payload, ensure_ascii=False, indent=2, default=str),
                        encoding="utf-8",
                    )
            except Exception:
                return

    def _final_evidence_embedded_data_samples(self, html_text: str) -> List[Dict[str, Any]]:
        """Extract compact embedded-data snippets from the final HTML for later manual inspection."""
        rendered_html = str(html_text or "")
        if not rendered_html:
            return []
        samples: List[Dict[str, Any]] = []
        for match in re.finditer(
            r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            rendered_html,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            payload = str(match.group(1) or "").strip()
            if not payload:
                continue
            samples.append(
                {
                    "source": "application_ld_json",
                    "chars": len(payload),
                    "snippet": payload[:FINAL_EVIDENCE_EMBEDDED_DATA_SNIPPET_CHARS],
                }
            )
            if len(samples) >= FINAL_EVIDENCE_EMBEDDED_DATA_SAMPLE_LIMIT:
                return samples
        for marker in (
            "__NEXT_DATA__",
            "__NUXT__",
            "__INITIAL_STATE__",
            "__PRELOADED_STATE__",
            "__APOLLO_STATE__",
            "__INITIAL_PROPS__",
            "window.__INITIAL_STATE__",
        ):
            index = rendered_html.find(marker)
            if index < 0:
                continue
            snippet = rendered_html[index : index + FINAL_EVIDENCE_EMBEDDED_DATA_SNIPPET_CHARS]
            samples.append(
                {
                    "source": marker,
                    "chars": len(snippet),
                    "snippet": snippet,
                }
            )
            if len(samples) >= FINAL_EVIDENCE_EMBEDDED_DATA_SAMPLE_LIMIT:
                break
        return samples[:FINAL_EVIDENCE_EMBEDDED_DATA_SAMPLE_LIMIT]

    def _capture_final_terminal_evidence_if_enabled(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        blocked_reason: str,
    ) -> Path | None:
        """Persist one opt-in final evidence bundle for terminal operator validation."""
        if not self.final_evidence_debug_enabled or not self.run_date or not self._final_snapshot_eligible(blocked_reason):
            return None
        current_url = str(page.current_url() or packet.get("target_url") or "").strip()
        page_title = _clean_page_title(page.title()) if hasattr(page, "title") else ""
        metrics["final_evidence_url"] = current_url[:240]
        metrics["final_evidence_title"] = page_title[:160]
        try:
            html_text = str(self._page_html_text(page) or "")
        except Exception:
            html_text = ""
        try:
            body_text = str(page.body_text() or "")
        except Exception:
            body_text = ""
        try:
            snapshot_text = str(page.snapshot_text(FINAL_EVIDENCE_SNAPSHOT_TEXT_MAX_CHARS) or "")
        except Exception:
            snapshot_text = ""
        try:
            frame_urls = [str(item) for item in self._page_frame_urls(page) if str(item)]
        except Exception:
            frame_urls = []
        try:
            network_events = [
                dict(item)
                for item in self._page_recent_network_activity(page)[:FINAL_EVIDENCE_NETWORK_EVENT_LIMIT]
                if isinstance(item, dict)
            ]
        except Exception:
            network_events = []
        html_truncated = len(html_text) > FINAL_EVIDENCE_HTML_MAX_CHARS
        text_truncated = len(body_text) > FINAL_EVIDENCE_TEXT_MAX_CHARS
        rendered_html = html_text[:FINAL_EVIDENCE_HTML_MAX_CHARS]
        rendered_text = body_text[:FINAL_EVIDENCE_TEXT_MAX_CHARS]
        embedded_data_samples = self._final_evidence_embedded_data_samples(rendered_html)
        logs_dir = resolve_profile_output_dir(self.config, "logs_dir")
        evidence_paths = curator_final_evidence_paths(
            logs_dir,
            self.run_date,
            packet_id=str(packet.get("packet_id") or "packet"),
            capture_reason=blocked_reason,
            run_id=self._current_run_id or None,
        )
        manifest_path = evidence_paths["manifest"]
        html_path = evidence_paths["html"]
        text_path = evidence_paths["text"]
        ref_hash = curator_final_snapshot_ref_hash(
            self.run_date,
            packet_id=str(packet.get("packet_id") or "packet"),
            capture_reason=blocked_reason,
            run_id=self._current_run_id or None,
        )
        manifest_payload: Dict[str, Any] = {
            "app_version": APP_VERSION,
            "git_sha": _current_app_git_sha(),
            "run_date": self.run_date,
            "run_id": self._current_run_id or "",
            "packet_id": str(packet.get("packet_id") or ""),
            "packet_type": str(packet.get("packet_type") or ""),
            "target_url": str(packet.get("target_url") or ""),
            "blocked_reason": str(blocked_reason or ""),
            "final_surface_url": current_url[:240],
            "final_surface_title": page_title[:160],
            "evidence_ref_hash": ref_hash,
            "html_chars": len(html_text),
            "html_truncated": bool(html_truncated),
            "body_text_chars": len(body_text),
            "body_text_truncated": bool(text_truncated),
            "snapshot_text_chars": len(snapshot_text),
            "frame_urls": frame_urls[:12],
            "recent_network_activity": network_events,
            "embedded_data_samples": embedded_data_samples,
            "manual_validation_evidence_summary": dict(metrics.get("manual_validation_evidence_summary") or {}),
            "manual_validation_query_observations": list(metrics.get("manual_validation_query_observations") or []),
            "manual_validation_link_samples": list(metrics.get("manual_validation_link_samples") or []),
            "manual_validation_action_samples": list(metrics.get("manual_validation_action_samples") or []),
            "manual_validation_stagnation_samples": list(metrics.get("manual_validation_stagnation_samples") or []),
            "manual_validation_selected_listing": dict(metrics.get("manual_validation_selected_listing") or {}),
            "manual_validation_detail_signals": dict(metrics.get("manual_validation_detail_signals") or {}),
            "manual_validation_salvage_attempts": list(metrics.get("manual_validation_salvage_attempts") or []),
            "snapshot_text_preview": snapshot_text,
            "html_path": str(html_path),
            "text_path": str(text_path),
        }
        try:
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            html_path.write_text(rendered_html, encoding="utf-8")
            text_path.write_text(rendered_text, encoding="utf-8")
            manifest_path.write_text(
                json.dumps(manifest_payload, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        except Exception:
            metrics["final_evidence_persisted"] = False
            metrics["final_evidence_capture_reason"] = "evidence_capture_unavailable"
            return None
        metrics["final_evidence_persisted"] = True
        metrics["final_evidence_manifest_path"] = str(manifest_path)
        metrics["final_evidence_html_path"] = str(html_path)
        metrics["final_evidence_text_path"] = str(text_path)
        metrics["final_evidence_ref_hash"] = ref_hash
        metrics["final_evidence_capture_reason"] = blocked_reason
        metrics["final_evidence_url"] = current_url[:240]
        metrics["final_evidence_title"] = page_title[:160]
        evidence_log_path = append_curator_progress_log(
            self.config,
            self.run_date,
            run_id=self._current_run_id or None,
            message=(
                f"final_evidence_saved file={manifest_path.name} "
                f"evidence_ref={ref_hash} "
                f"manifest_path={str(manifest_path)[:240]} "
                f"html_file={html_path.name} "
                f"text_file={text_path.name} "
                f"capture_reason={blocked_reason[:120]}"
            ),
            packet=packet,
        )
        line_number = 0
        try:
            with evidence_log_path.open("r", encoding="utf-8") as handle:
                line_number = sum(1 for _ in handle)
        except Exception:
            line_number = 0
        metrics["final_evidence_log_path"] = str(evidence_log_path)
        metrics["final_evidence_log_line"] = int(line_number or 0)
        metrics["final_evidence_log_ref"] = (
            f"{evidence_log_path}:{line_number}" if line_number else str(evidence_log_path)
        )
        return manifest_path

    def _run_final_evidence_confirmation_if_enabled(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        blocked_reason: str,
        manifest_path: Path | None = None,
    ) -> None:
        """Run one final evidence-only LLM confirmation check without navigating anywhere."""
        if not self.final_evidence_confirmation_enabled or not self._final_evidence_confirmation_eligible(blocked_reason):
            return
        metrics["final_evidence_confirmation_attempted"] = True
        evidence_payload = {
            "blocked_reason": str(blocked_reason or ""),
            "final_surface_url": str(metrics.get("final_evidence_url") or page.current_url() or packet.get("target_url") or "")[:240],
            "final_surface_title": str(metrics.get("final_evidence_title") or (page.title() if hasattr(page, "title") else "") or "")[:160],
            "manual_validation_evidence_summary": dict(metrics.get("manual_validation_evidence_summary") or {}),
            "manual_validation_query_observations": list(metrics.get("manual_validation_query_observations") or []),
            "manual_validation_link_samples": list(metrics.get("manual_validation_link_samples") or []),
            "manual_validation_action_samples": list(metrics.get("manual_validation_action_samples") or []),
            "manual_validation_stagnation_samples": list(metrics.get("manual_validation_stagnation_samples") or []),
            "manual_validation_selected_listing": dict(metrics.get("manual_validation_selected_listing") or {}),
            "manual_validation_detail_signals": dict(metrics.get("manual_validation_detail_signals") or {}),
            "manual_validation_salvage_attempts": list(metrics.get("manual_validation_salvage_attempts") or []),
        }
        expected_verdict = (
            "confirmed_no_jobs_visible"
            if blocked_reason == "no_jobs_visible_on_surface"
            else "confirmed_no_relevant_jobs"
        )
        system_prompt = (
            "You are validating a Career Agent no-jobs conclusion. "
            "Use only the provided evidence. Do not assume extra navigation, retries, or hidden data. "
            "Return strict JSON with keys verdict, agrees, recommended_next_action, confidence, and reason."
        )
        user_message = (
            "Decide whether the evidence-only record supports the terminal conclusion.\n"
            "Allowed verdicts: confirmed_no_jobs_visible, confirmed_no_relevant_jobs, inconclusive, contradicted_by_evidence.\n"
            f"Expected supported verdict: {expected_verdict}.\n"
            "Set agrees=true only when the evidence supports the expected verdict.\n"
            "Always provide recommended_next_action as a short planner-style next step, but do not assume it will be executed.\n"
            "If agrees=true, recommended_next_action should still be a terminal stop/end step rather than another navigation or retry.\n"
            "If the evidence only shows zero visible jobs but there may still be relevant listings hidden elsewhere, return inconclusive.\n"
            "Evidence JSON:\n"
            f"{json.dumps(evidence_payload, ensure_ascii=False, sort_keys=True, default=str)}"
        )
        runtime = dict(self.curator_llm)
        runtime["temperature"] = 0.0
        runtime["max_output_tokens"] = min(int(runtime.get("max_output_tokens", 4096) or 4096), 400)
        runtime["timeout_seconds"] = min(int(runtime.get("timeout_seconds", 120) or 120), 60)
        current_url = str(page.current_url() or packet.get("target_url") or "")
        try:
            response = self._invoke_curator_llm_with_debug(
                stage="final_evidence_confirmation",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                metrics=metrics,
                failure_reason_prefix="final_evidence_confirmation_backend_error",
                packet_id=str(packet.get("packet_id") or ""),
                packet_type=str(packet.get("packet_type") or ""),
                target_url=str(packet.get("target_url") or ""),
                current_url=current_url,
            )
        except Exception as exc:
            metrics["final_evidence_confirmation_verdict"] = "llm_unavailable"
            metrics["final_evidence_confirmation_reason"] = _llm_exception_reason(
                "final_evidence_confirmation_backend_error",
                exc,
                max_chars=200,
            )
            self._record_final_evidence_confirmation_result(
                packet,
                metrics,
                backend_name=str(runtime.get("backend") or ""),
                manifest_path=manifest_path,
            )
            return
        rendered_text = str(response.get("text") or "").strip()
        confirmation_payload = _parse_json_payload(rendered_text, fallback={})
        if not isinstance(confirmation_payload, dict) or not str(confirmation_payload.get("verdict") or "").strip():
            self._record_curator_llm_debug_capture(
                stage="final_evidence_confirmation",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                failure_reason="final_evidence_confirmation_invalid_output",
                metrics=metrics,
                packet_id=str(packet.get("packet_id") or ""),
                packet_type=str(packet.get("packet_type") or ""),
                target_url=str(packet.get("target_url") or ""),
                current_url=current_url,
                response_text=rendered_text,
                response_payload=response,
                metadata=dict(response.get("metadata") or {}),
            )
            metrics["final_evidence_confirmation_verdict"] = "invalid_output"
            metrics["final_evidence_confirmation_reason"] = "final_evidence_confirmation_invalid_output"
            self._record_final_evidence_confirmation_result(
                packet,
                metrics,
                backend_name=str(runtime.get("backend") or ""),
                manifest_path=manifest_path,
            )
            return
        metrics["final_evidence_confirmation_verdict"] = str(confirmation_payload.get("verdict") or "")[:64]
        metrics["final_evidence_confirmation_agrees"] = bool(confirmation_payload.get("agrees"))
        metrics["final_evidence_confirmation_recommended_action"] = str(
            confirmation_payload.get("recommended_next_action") or ""
        )[:160]
        metrics["final_evidence_confirmation_reason"] = str(confirmation_payload.get("reason") or "")[:240]
        recommended_action_is_terminal = self._final_evidence_confirmation_action_is_terminal(
            str(metrics.get("final_evidence_confirmation_recommended_action") or "")
        )
        metrics["final_evidence_confirmation_contradiction"] = (
            (
                bool(metrics.get("final_evidence_confirmation_verdict"))
                and not bool(metrics.get("final_evidence_confirmation_agrees"))
            )
            or (
                bool(metrics.get("final_evidence_confirmation_agrees"))
                and not recommended_action_is_terminal
            )
        )
        try:
            metrics["final_evidence_confirmation_confidence"] = float(confirmation_payload.get("confidence", 0.0) or 0.0)
        except Exception:
            metrics["final_evidence_confirmation_confidence"] = 0.0
        self._record_final_evidence_confirmation_result(
            packet,
            metrics,
            backend_name=str(runtime.get("backend") or ""),
            manifest_path=manifest_path,
        )

    def _capture_final_terminal_debug_artifacts_if_enabled(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        blocked_reason: str,
    ) -> None:
        """Persist any enabled terminal debug artifacts in a consistent order."""
        manifest_path = self._capture_final_terminal_evidence_if_enabled(
            page,
            packet,
            metrics,
            blocked_reason=blocked_reason,
        )
        self._run_final_evidence_confirmation_if_enabled(
            page,
            packet,
            metrics,
            blocked_reason=blocked_reason,
            manifest_path=manifest_path,
        )
        self._capture_final_terminal_snapshot_if_enabled(
            page,
            packet,
            metrics,
            blocked_reason=blocked_reason,
        )

    def _capture_final_terminal_snapshot_if_enabled(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        blocked_reason: str,
    ) -> None:
        """Persist one final viewport snapshot for eligible debug runs without affecting packet outcomes."""
        if not self.final_snapshot_debug_enabled or not self.run_date or not self._final_snapshot_eligible(blocked_reason):
            return
        current_url = str(page.current_url() or packet.get("target_url") or "").strip()
        page_title = _clean_page_title(page.title()) if hasattr(page, "title") else ""
        metrics["final_snapshot_url"] = current_url[:240]
        metrics["final_snapshot_title"] = page_title[:160]
        capture = getattr(page, "capture_visual_snapshot", None)
        if not callable(capture):
            metrics["final_snapshot_persisted"] = False
            metrics["final_snapshot_capture_reason"] = "snapshot_capture_unavailable"
            return
        try:
            payload = capture(
                capture_role="terminal",
                image_format=self.planner_snapshot_format,
                quality=self.planner_snapshot_quality,
                max_bytes=self.planner_multimodal_image_max_bytes,
            )
        except Exception:
            payload = None
        if not isinstance(payload, dict):
            metrics["final_snapshot_persisted"] = False
            metrics["final_snapshot_capture_reason"] = "snapshot_capture_unavailable"
            return
        data_base64 = str(payload.get("data_base64") or "").strip()
        if not data_base64:
            metrics["final_snapshot_persisted"] = False
            metrics["final_snapshot_capture_reason"] = "snapshot_capture_unavailable"
            return
        try:
            raw = base64.b64decode(data_base64)
        except Exception:
            metrics["final_snapshot_persisted"] = False
            metrics["final_snapshot_capture_reason"] = "snapshot_capture_unavailable"
            return
        logs_dir = resolve_profile_output_dir(self.config, "logs_dir")
        path = curator_final_snapshot_path(
            logs_dir,
            self.run_date,
            packet_id=str(packet.get("packet_id") or "packet"),
            capture_reason=blocked_reason,
            image_format=self.planner_snapshot_format,
            run_id=self._current_run_id or None,
        )
        snapshot_ref_hash = curator_final_snapshot_ref_hash(
            self.run_date,
            packet_id=str(packet.get("packet_id") or "packet"),
            capture_reason=blocked_reason,
            run_id=self._current_run_id or None,
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        metrics["final_snapshot_persisted"] = True
        metrics["final_snapshot_path"] = str(path)
        metrics["final_snapshot_ref_hash"] = snapshot_ref_hash
        metrics["final_snapshot_capture_reason"] = blocked_reason
        metrics["final_snapshot_url"] = current_url[:240]
        metrics["final_snapshot_title"] = page_title[:160]
        snapshot_log_path = append_curator_progress_log(
            self.config,
            self.run_date,
            run_id=self._current_run_id or None,
            message=(
                f"final_snapshot_saved file={path.name} "
                f"snapshot_ref={snapshot_ref_hash} "
                f"snapshot_path={str(path)[:240]} "
                f"capture_reason={blocked_reason[:120]}"
            ),
            packet=packet,
        )
        line_number = 0
        try:
            with snapshot_log_path.open("r", encoding="utf-8") as handle:
                line_number = sum(1 for _ in handle)
        except Exception:
            line_number = 0
        metrics["final_snapshot_log_path"] = str(snapshot_log_path)
        metrics["final_snapshot_log_line"] = int(line_number or 0)
        metrics["final_snapshot_log_ref"] = (
            f"{snapshot_log_path}:{line_number}" if line_number else str(snapshot_log_path)
        )

    def _progress_log_path(self) -> Path | None:
        if not self.run_date:
            return None
        return curator_text_log_path(
            resolve_profile_output_dir(self.config, "logs_dir"),
            self.run_date,
            self._current_run_id or None,
        )

    def _append_progress_log_with_ref(self, *, message: str, packet: Dict[str, Any]) -> tuple[str, int, str]:
        """Write one progress log line [log backlink] and return the path, line number, and clickable reference."""

        log_path = append_curator_progress_log(
            self.config,
            self.run_date,
            run_id=self._current_run_id or None,
            message=message,
            packet=packet,
        )
        line_number = 0
        try:
            with log_path.open("r", encoding="utf-8") as handle:
                line_number = sum(1 for _ in handle)
        except Exception:
            line_number = 0
        log_ref = f"{log_path}:{line_number}" if line_number else str(log_path)
        return str(log_path), int(line_number or 0), log_ref

    def _llm_debug_capture_path(self) -> Path | None:
        if not self.llm_debug_capture_enabled or not self.run_date:
            return None
        return curator_llm_debug_log_path(self.config, self.run_date, trace_label=self.trace_label or None)

    def _mark_llm_debug_capture_metrics(self, metrics: Dict[str, Any] | None) -> None:
        if not isinstance(metrics, dict):
            return
        metrics["llm_debug_capture_enabled"] = bool(self.llm_debug_capture_enabled)
        path = self._llm_debug_capture_path()
        if path is not None:
            metrics["llm_debug_capture_path"] = str(path)
        metrics.setdefault("llm_debug_capture_recorded", False)

    def _record_curator_llm_debug_capture(
        self,
        *,
        stage: str,
        runtime: Dict[str, Any],
        system_prompt: str,
        user_message: str,
        failure_reason: str,
        metrics: Dict[str, Any] | None,
        packet_id: str = "",
        packet_type: str = "",
        target_url: str = "",
        current_url: str = "",
        response_text: str = "",
        response_payload: Any = None,
        metadata: Dict[str, Any] | None = None,
        images: List[Dict[str, Any]] | None = None,
    ) -> Path | None:
        self._mark_llm_debug_capture_metrics(metrics)
        if not self.llm_debug_capture_enabled or self.llm_debug_capture_scope != "failures_only" or not self.run_date:
            return None
        system_payload = _sanitize_llm_debug_text(system_prompt, max_chars=self.llm_debug_capture_max_chars)
        user_payload = _sanitize_llm_debug_text(user_message, max_chars=self.llm_debug_capture_max_chars)
        response_text_payload = _sanitize_llm_debug_text(response_text, max_chars=self.llm_debug_capture_max_chars)
        raw_response_payload = _sanitize_llm_debug_text(
            json.dumps(response_payload if response_payload is not None else "", ensure_ascii=True, sort_keys=True, default=str),
            max_chars=self.llm_debug_capture_max_chars,
        )
        image_summary = _planner_image_debug_summary(images)
        effective_url = str(current_url or target_url or "").strip()
        payload: Dict[str, Any] = {
            "app_version": APP_VERSION,
            "git_sha": _current_app_git_sha(),
            "run_date": self.run_date,
            "run_id": self._current_run_id,
            "trace_label": self.trace_label,
            "packet_id": str(packet_id or ""),
            "packet_type": str(packet_type or ""),
            "target_url": str(target_url or ""),
            "current_url": effective_url,
            "hostname": _hostname_for_url(effective_url),
            "stage": str(stage or "")[:64],
            "failure_reason": str(failure_reason or "")[:200],
            **_llm_runtime_snapshot(runtime),
            "multimodal_used": bool(image_summary.get("image_count")),
            "visual_snapshot_count": int(image_summary.get("image_count", 0) or 0),
            "visual_snapshot_byte_counts": list(image_summary.get("image_byte_counts") or []),
            "visual_snapshots": list(image_summary.get("images") or []),
            "system_prompt": str(system_payload.get("text") or ""),
            "system_prompt_raw_chars": int(system_payload.get("raw_chars", 0) or 0),
            "system_prompt_sanitized_chars": int(system_payload.get("sanitized_chars", 0) or 0),
            "system_prompt_truncated": bool(system_payload.get("truncated")),
            "user_message": str(user_payload.get("text") or ""),
            "user_message_raw_chars": int(user_payload.get("raw_chars", 0) or 0),
            "user_message_sanitized_chars": int(user_payload.get("sanitized_chars", 0) or 0),
            "user_message_truncated": bool(user_payload.get("truncated")),
            "response_text": str(response_text_payload.get("text") or ""),
            "response_raw_chars": int(response_text_payload.get("raw_chars", 0) or 0),
            "response_sanitized_chars": int(response_text_payload.get("sanitized_chars", 0) or 0),
            "response_truncated": bool(response_text_payload.get("truncated")),
            "response_payload_json": str(raw_response_payload.get("text") or ""),
            "response_payload_raw_chars": int(raw_response_payload.get("raw_chars", 0) or 0),
            "response_payload_sanitized_chars": int(raw_response_payload.get("sanitized_chars", 0) or 0),
            "response_payload_truncated": bool(raw_response_payload.get("truncated")),
        }
        if isinstance(metadata, dict):
            payload["llm_metadata"] = _llm_usage_snapshot(metadata, phase=str(stage or "")[:64])
            payload["llm_metadata"].update(
                {
                    "multimodal_used": bool(metadata.get("multimodal_used")),
                    "visual_snapshot_count": int(metadata.get("visual_snapshot_count", image_summary.get("image_count", 0)) or 0),
                }
            )
        path = _append_curator_llm_debug_record(self.config, self.run_date, payload, trace_label=self.trace_label or None)
        if isinstance(metrics, dict):
            metrics["llm_debug_capture_path"] = str(path)
            metrics["llm_debug_capture_recorded"] = True
        return path

    def _invoke_curator_llm_with_debug(
        self,
        *,
        stage: str,
        runtime: Dict[str, Any],
        system_prompt: str,
        user_message: str,
        metrics: Dict[str, Any] | None,
        failure_reason_prefix: str,
        packet_id: str = "",
        packet_type: str = "",
        target_url: str = "",
        current_url: str = "",
        images: List[Dict[str, Any]] | None = None,
    ) -> Dict[str, Any]:
        self._mark_llm_debug_capture_metrics(metrics)
        backend = str(runtime.get("backend") or "")
        model_name = str(runtime.get("model") or runtime.get("model_name") or "")
        invoker = self._curator_multimodal_backend_invoker() if images else self._curator_text_backend_invoker()
        kwargs: Dict[str, Any] = {
            "base_url": str(runtime.get("base_url") or ""),
            "api_key": str(runtime.get("api_key") or ""),
            "extra_body": _ollama_runtime_options(runtime),
        }
        if images:
            kwargs["images"] = images
        try:
            return invoker(
                backend,
                model_name,
                system_prompt,
                user_message,
                int(runtime.get("timeout_seconds", 120)),
                int(runtime.get("max_output_tokens", 4096)),
                float(runtime.get("temperature", 0.1)),
                **kwargs,
            )
        except Exception as exc:
            self._record_curator_llm_debug_capture(
                stage=stage,
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                failure_reason=_llm_exception_reason(failure_reason_prefix, exc, max_chars=200),
                metrics=metrics,
                packet_id=packet_id,
                packet_type=packet_type,
                target_url=target_url,
                current_url=current_url,
                images=images,
            )
            raise

    def _register_stage_run(self) -> str:
        stage_run_id = uuid.uuid4().hex
        with self._progress_stage_lock:
            self._active_stage_run_ids.add(stage_run_id)
            self._expired_stage_run_ids.discard(stage_run_id)
        return stage_run_id

    def _expire_stage_run(self, stage_run_id: str) -> None:
        if not stage_run_id:
            return
        with self._progress_stage_lock:
            self._active_stage_run_ids.discard(stage_run_id)
            self._expired_stage_run_ids.add(stage_run_id)

    def _clear_stage_run(self, stage_run_id: str) -> None:
        if not stage_run_id:
            return
        with self._progress_stage_lock:
            self._active_stage_run_ids.discard(stage_run_id)
            self._expired_stage_run_ids.discard(stage_run_id)

    def _stage_run_expired(self, stage_run_id: str) -> bool:
        if not stage_run_id:
            return False
        with self._progress_stage_lock:
            return stage_run_id in self._expired_stage_run_ids

    def _log_progress(
        self,
        message: str,
        *,
        packet: Dict[str, Any] | None = None,
        backend: str = "",
        step: int | None = None,
        stage_run_id: str = "",
    ) -> None:
        path = self._progress_log_path()
        if path is None:
            return
        effective_stage_run_id = stage_run_id or str(getattr(self._progress_stage_context, "stage_run_id", "") or "")
        if effective_stage_run_id and self._stage_run_expired(effective_stage_run_id):
            return
        prefix_parts: List[str] = []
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
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{utc_now_iso()}] [INFO] [CURATOR_PROGRESS] {rendered}\n")

    def run_context(self, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        runtimes: Dict[str, BrowserRuntime] = {}
        self._current_run_id = str(context.get("run", {}).get("curator_run_id") or "")
        try:
            for packet in context.get("source_packets", []):
                normalized_packet = dict(packet)
                normalized_packet["target_url"] = _clean_url_target(packet.get("target_url"))
                self._log_progress(
                    f"packet_bootstrap_started target={str(normalized_packet.get('target_url') or '')[:200]}",
                    packet=normalized_packet,
                )
                results.append(self._finalize_packet_result(self._process_packet_with_fallback(normalized_packet, runtimes)))
        finally:
            for runtime in runtimes.values():
                runtime.close()
            self._current_run_id = ""
        return results

    def _primary_backend_for_packet(self, packet: Dict[str, Any]) -> str:
        target_url = _clean_url_target(packet.get("target_url"))
        packet_type = str(packet.get("packet_type") or "")
        if packet_type == "career_page":
            if _likely_job_detail_url(target_url):
                return str(self.browser_config.get("direct_detail_backend") or self.browser_config.get("backend") or "playwright_mcp")
            return str(self.browser_config.get("navigation_backend") or "browserless_v2")
        if is_linkedin_url(target_url) or _is_navigation_heavy_packet(packet):
            return str(self.browser_config.get("navigation_backend") or "browserless_v2")
        return str(self.browser_config.get("direct_detail_backend") or self.browser_config.get("backend") or "playwright_mcp")

    def _alternate_backend(self, backend: str) -> str:
        if backend == "browserless_v2":
            return "playwright_mcp"
        return "browserless_v2"

    def _runtime_scope_for_backend(self, backend: str) -> str:
        if backend != "playwright_mcp":
            return "shared"
        scope = str(self.browser_config.get("playwright_mcp_runtime_scope") or "shared").strip().casefold()
        return "per_packet" if scope == "per_packet" else "shared"

    def _acquire_runtime(
        self,
        runtimes: Dict[str, BrowserRuntime],
        backend: str,
        *,
        prefer_cached: bool,
    ) -> tuple[BrowserRuntime, bool]:
        cache_allowed = prefer_cached and self._runtime_scope_for_backend(backend) == "shared"
        if cache_allowed:
            return self._get_cached_runtime(runtimes, backend), False
        return self._load_browser_runtime(backend), True

    def _is_playwright_mcp_contention_failure(self, exc: Exception) -> bool:
        if self._is_playwright_mcp_stage_timeout(exc):
            return True
        lowered = str(exc or "").casefold()
        return any(pattern in lowered for pattern in MCP_CONTENTION_ERROR_PATTERNS)

    def _fallback_reason_for_result(
        self,
        packet: Dict[str, Any],
        result: Dict[str, Any],
        *,
        backend: str,
        primary_backend: str,
    ) -> str:
        if backend != primary_backend or backend != "playwright_mcp":
            return ""
        if str(packet.get("packet_type") or "") != "career_page":
            return ""
        if result.get("status") == "completed" and list(result.get("captures") or []):
            return ""
        metrics = dict(result.get("metrics") or {})
        if metrics.get("auth_blocked"):
            return str(metrics.get("auth_block_reason") or "auth_blocked")
        if metrics.get("bot_detection_detected"):
            return str(metrics.get("bot_detection_reason") or "bot_detection_blocked")
        stop_reason = str(metrics.get("planner_stop_reason") or "")
        if stop_reason in {"repeated_state", "repeated_action"}:
            return stop_reason
        if int(metrics.get("listing_urls_discovered", 0) or 0) == 0:
            return "no_listing_urls_discovered"
        if str(result.get("reason") or "") in {"no_valid_listing_capture", "missing_capture"}:
            return str(result.get("reason") or "")
        return ""

    def _ats_api_enabled(self) -> bool:
        return bool(self.browser_config.get("ats_api_extraction_enabled", False))

    def _career_page_hybrid_enabled(self) -> bool:
        return bool(self.browser_config.get("career_page_hybrid_extraction", False))

    def _profile_function_hints(self) -> List[str]:
        hints: List[str] = []
        for term in [*self._routing_include_phrases, *self._routing_family_queries, *self._title_include_terms]:
            cleaned = _normalize_text(term)
            if not cleaned or _contains_location_signal(cleaned):
                continue
            if cleaned in hints:
                continue
            hints.append(cleaned)
            if len(hints) >= 12:
                break
        return hints

    def _profile_location_guidance(self) -> tuple[str, str, str]:
        allowed_country = str(self._location_exclude_onsite_outside or "").strip().upper()
        if not allowed_country:
            return "", "", "remote_or_unknown_ok"
        return (
            f"Prefer {allowed_country} when a location filter is available.",
            f"Avoid onsite or hybrid roles outside {allowed_country}.",
            "Remote or unknown location is acceptable.",
        )

    def _filter_match_quality(
        self,
        visible_filter_groups: List[Dict[str, Any]],
        packet: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        quality: List[Dict[str, str]] = []
        for item in self._profile_matched_filter_targets(visible_filter_groups, packet):
            filter_type = str(item.get("type") or "filter")
            value = _normalize_text(item.get("value"))
            if not value:
                continue
            strength = "medium"
            if filter_type == "job_function":
                strength = "strong"
            elif filter_type == "location":
                strength = "strong" if self._location_filter_target_matches_profile(value) else "weak"
            quality.append({"type": filter_type, "value": value[:120], "quality": strength})
        return quality[:12]

    def _visible_filter_group_type(self, text: str, href: str) -> str:
        normalized_text = _normalize_text(text).casefold()
        normalized_href = str(href or "").casefold()
        if not normalized_text:
            return ""
        if any(segment in normalized_href for segment in ("/location", "/locations")) or _contains_location_signal(text):
            return "location"
        if any(
            segment in normalized_href
            for segment in (
                "/discipline",
                "/disciplines",
                "/department",
                "/departments",
                "/team",
                "/teams",
                "/function",
                "/functions",
                "/category",
                "/categories",
            )
        ):
            return "job_function"
        return ""

    def _visible_filter_groups(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> List[Dict[str, Any]]:
        groups: Dict[str, List[str]] = {"job_function": [], "location": []}
        for item in self._effective_surface_links(page, metrics=metrics, limit=80):
            text = _normalize_text(item.get("text"))
            href = str(item.get("href") or "")
            if not text or self._discovery_target_disallowed(text, href):
                continue
            group_type = self._visible_filter_group_type(text, href)
            if not group_type:
                continue
            if text not in groups[group_type]:
                groups[group_type].append(text)
        rendered: List[Dict[str, Any]] = []
        for group_type, values in groups.items():
            if not values:
                continue
            rendered.append({"type": group_type, "mode": "facet_link", "values": values[:8]})
        return rendered

    def _location_filter_target_matches_profile(self, target: str) -> bool:
        normalized_target = _normalize_text(target)
        if not normalized_target:
            return False
        work_mode = _coarse_work_mode_from_location_text(normalized_target)
        if work_mode == "remote":
            return True
        allowed_country = str(self._location_exclude_onsite_outside or "").strip().upper()
        if not allowed_country:
            return False
        country = _coarse_country_from_location_text(normalized_target)
        return bool(country and country == allowed_country)

    def _job_function_filter_target_matches_profile(self, target: str, packet: Dict[str, Any]) -> bool:
        normalized_target = _normalize_text(target)
        if not normalized_target:
            return False
        if (
            self._routing_category_score(
                normalized_target,
                normalized_target,
                career_context=True,
                board_hint=True,
                ats_hint=False,
            )
            >= 11.0
        ):
            return True
        return not self._listing_relevance_skip_reason(
            ListingCandidate(href="", text=normalized_target),
            packet,
        )

    def _profile_matched_filter_targets(
        self,
        filter_groups: Iterable[Dict[str, Any]],
        packet: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        matches: List[Dict[str, str]] = []
        for group in filter_groups:
            if not isinstance(group, dict):
                continue
            group_type = str(group.get("type") or "")
            for value in group.get("values") or []:
                rendered = _normalize_text(value)
                if not rendered:
                    continue
                if group_type == "location":
                    if not self._location_filter_target_matches_profile(rendered):
                        continue
                elif group_type == "job_function":
                    if not self._job_function_filter_target_matches_profile(rendered, packet):
                        continue
                else:
                    continue
                matches.append({"type": group_type, "value": rendered})
        return matches

    def _ordered_profile_matched_filter_targets(
        self,
        filter_groups: Iterable[Dict[str, Any]],
        packet: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        order = {"job_function": 0, "location": 1}
        matches = self._profile_matched_filter_targets(filter_groups, packet)
        return sorted(matches, key=lambda item: (order.get(str(item.get("type") or ""), 9), str(item.get("value") or "")))

    def _profile_search_queries(self, page: BrowserSession | None = None) -> List[str]:
        queries: List[str] = []
        for term in self._routing_include_phrases:
            cleaned = _normalize_text(term)
            if not cleaned:
                continue
            queries.append(cleaned)
            if len(queries) >= self.career_page_extended_discovery_search_query_cap:
                break
        for term in self._routing_family_queries:
            cleaned = _normalize_text(term)
            if not cleaned or cleaned in queries:
                continue
            queries.append(cleaned)
            if len(queries) >= self.career_page_extended_discovery_search_query_cap:
                break
        if not queries and self._include_token_support:
            queries.extend(sorted(self._include_token_support)[: self.career_page_extended_discovery_search_query_cap])
        if page is not None and list(self._career_page_navigation_controls(page).get("search_inputs") or []):
            allowed_country = str(self._location_exclude_onsite_outside or "").strip().upper()
            if allowed_country and queries:
                augmented = f"{queries[0]} {allowed_country}"
                if augmented not in queries and len(queries) < self.career_page_extended_discovery_search_query_cap:
                    queries.append(augmented)
        return list(dict.fromkeys(queries))

    def _discovery_visible_evidence_summary(
        self,
        *,
        page: BrowserSession,
        packet: Dict[str, Any],
        controls: Dict[str, Any],
        visible_filter_groups: List[Dict[str, Any]],
        matched_filter_targets: List[Dict[str, Any]],
        ats_targets: List[str],
        visible_links: List[Dict[str, str]],
    ) -> Dict[str, Any]:
        buttons = [str(item).casefold() for item in list(controls.get("buttons") or [])]
        return {
            "visible_job_cards": len(self._visible_listing_items(page, packet, max_urls=12)),
            "visible_filter_groups": len(visible_filter_groups),
            "profile_matched_filter_groups": len(matched_filter_targets),
            "search_inputs": len(list(controls.get("search_inputs") or [])),
            "pagination_controls": int(
                any("load more" in item or "show more" in item or "view more" in item for item in buttons)
            )
            + int(any("next" in item for item in buttons)),
            "ats_targets": len([target for target in ats_targets if target]),
            "visible_links": len(visible_links),
        }

    def _discovery_surface_belief(
        self,
        *,
        current_url: str,
        packet: Dict[str, Any],
        ats_targets: List[str],
        evidence_summary: Dict[str, Any],
    ) -> str:
        if ats_targets:
            return "ats_root"
        if _likely_job_detail_url(current_url):
            return "detail_like"
        if int(evidence_summary.get("visible_job_cards", 0) or 0) > 0:
            return "search_results"
        if _is_listing_board_url(current_url) or _career_surface_url(current_url):
            return "board_page"
        if int(evidence_summary.get("visible_links", 0) or 0) > 0:
            return "landing_page"
        return "mixed_or_unknown"

    def _discovery_candidate_rejection_breakdown_pre_llm(self, metrics: Dict[str, Any]) -> Dict[str, int]:
        breakdown: Dict[str, int] = {}
        for item in list(metrics.get("listing_relevance_decisions") or []):
            if not isinstance(item, dict):
                continue
            reason = str(item.get("skip_reason") or "").strip()
            if not reason:
                continue
            breakdown[reason] = int(breakdown.get(reason, 0) or 0) + 1
        return breakdown

    def _record_discovery_query_variant(self, metrics: Dict[str, Any], query: str, query_type: str) -> None:
        rendered = _normalize_text(query)
        if not rendered:
            return
        values = [dict(item) for item in metrics.get("discovery_planner_query_variants_tried", []) if isinstance(item, dict)]
        candidate = {"query": rendered[:160], "type": str(query_type or "fallback")[:32]}
        if candidate not in values:
            values.append(candidate)
        metrics["discovery_planner_query_variants_tried"] = values[-24:]

    def _record_phase_timing(self, metrics: Dict[str, Any], key: str, start: float) -> None:
        timings = dict(metrics.get("discovery_phase_timings_ms") or {})
        timings[key] = int(timings.get(key, 0) or 0) + _elapsed_ms(start)
        metrics["discovery_phase_timings_ms"] = timings

    def _record_planner_phase_timing(self, metrics: Dict[str, Any], key: str, start: float) -> None:
        timings = dict(metrics.get("planner_phase_timings_ms") or {})
        timings[key] = int(timings.get(key, 0) or 0) + _elapsed_ms(start)
        metrics["planner_phase_timings_ms"] = timings

    def _rank_discovery_candidate_actions(
        self,
        context: DiscoveryNavigationContext,
        packet: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        for target in context.ats_targets[:2]:
            candidates.append(
                {
                    "action": "stop",
                    "target": target[:160],
                    "source": "ats_target",
                    "reason": "ats_target_present_route_outside_discovery",
                    "score": 100,
                }
            )
        for item in self._ordered_profile_matched_filter_targets(context.visible_filter_groups, packet)[:2]:
            candidates.append(
                {
                    "action": "click_category_link",
                    "target": str(item.get("value") or "")[:160],
                    "source": "matched_filter",
                    "reason": f"profile_matched_{str(item.get('type') or 'filter')}_filter",
                    "score": 90 if str(item.get("type") or "") == "job_function" else 85,
                }
            )
        for item in context.board_entry_controls[:2]:
            text = _normalize_text(item.get("text"))
            if not text:
                continue
            candidates.append(
                {
                    "action": "click_category_link",
                    "target": text[:160],
                    "source": "board_entry",
                    "reason": "board_entry_control_visible",
                    "score": 80,
                }
            )
        for query in context.profile_queries[:2]:
            candidates.append(
                {
                    "action": "use_search_field",
                    "target": query[:160],
                    "source": "search",
                    "reason": "visible_search_field",
                    "score": 70,
                }
            )
        buttons = [item.casefold() for item in context.visible_buttons]
        if any("load more" in item or "show more" in item or "view more" in item for item in buttons):
            candidates.append(
                {"action": "click_load_more", "target": "", "source": "pagination", "reason": "visible_load_more_control", "score": 60}
            )
        if any("next" in item for item in buttons):
            candidates.append(
                {"action": "click_next_page", "target": "", "source": "pagination", "reason": "visible_next_page_control", "score": 55}
            )
        candidates.append({"action": "scroll", "target": "", "source": "fallback", "reason": "stalled_need_more_results", "score": 30})
        return candidates[:5]

    def _routed_surface_unused_matched_actions(
        self,
        context: DiscoveryNavigationContext,
        metrics: Dict[str, Any],
        packet: Dict[str, Any],
    ) -> List[str]:
        failed_actions = {str(item) for item in metrics.get("failed_discovery_actions", []) if str(item)}
        unused: List[str] = []
        for item in self._ordered_profile_matched_filter_targets(context.visible_filter_groups, packet):
            target = str(item.get("value") or "")
            if not target:
                continue
            failed_keys = {
                self._failed_discovery_action_key("click_category_link", target, target),
                self._failed_discovery_action_key("click_category_link", target, ""),
            }
            if any(key in failed_actions for key in failed_keys):
                continue
            unused.append(f"{str(item.get('type') or 'filter')}:{target}")
        tried_queries = {str(item) for item in metrics.get("discovery_search_queries", []) if str(item)}
        if list(context.search_inputs or []):
            for query in context.profile_queries:
                rendered = _normalize_text(query)
                if rendered and rendered not in tried_queries:
                    unused.append(f"search:{rendered}")
                    break
        buttons = [str(item).casefold() for item in context.visible_buttons]
        if any("load more" in item or "show more" in item or "view more" in item for item in buttons):
            if self._failed_discovery_action_key("click_load_more", "", "") not in failed_actions:
                unused.append("pagination:load_more")
        if any("next" in item for item in buttons):
            if self._failed_discovery_action_key("click_next_page", "", "") not in failed_actions:
                unused.append("pagination:next_page")
        return unused[:12]

    def _discovery_stop_disallowed_reason(
        self,
        context: DiscoveryNavigationContext,
        metrics: Dict[str, Any],
        packet: Dict[str, Any],
    ) -> str:
        if str(metrics.get("discovery_collection_mode") or "") != "routed_surface":
            return ""
        unused_actions = self._routed_surface_unused_matched_actions(context, metrics, packet)
        metrics["routed_surface_unused_matched_actions"] = list(unused_actions)
        if unused_actions:
            return "routed_surface_unused_matched_actions"
        return ""

    def _record_discovery_missed_opportunity_flags(
        self,
        metrics: Dict[str, Any],
        context: DiscoveryNavigationContext,
        decision: DiscoveryNavigationDecision | None,
    ) -> None:
        flags = [str(item) for item in metrics.get("discovery_planner_missed_opportunity_flags", []) if str(item)]
        action = str(decision.action if decision else "")
        evidence = dict(context.visible_evidence_summary or {})
        if int(evidence.get("profile_matched_filter_groups", 0) or 0) > 0:
            if action in {"scroll", "stop"}:
                flags.append("visible_profile_matched_filter_unused")
            elif action == "use_search_field":
                flags.append("profile_matched_filter_visible_but_search_used")
        if context.ats_targets and action != "stop":
            flags.append("ats_target_detected_but_not_pivoted")
        if int(evidence.get("visible_job_cards", 0) or 0) > 0 and action == "scroll":
            flags.append("job_cards_visible_but_scrolled")
        if int(evidence.get("search_inputs", 0) or 0) > 0 and action in {"scroll", "stop"}:
            flags.append("search_field_visible_but_unused")
        if int(evidence.get("pagination_controls", 0) or 0) > 0 and action == "scroll":
            buttons = [item.casefold() for item in context.visible_buttons]
            if any("load more" in item or "show more" in item or "view more" in item for item in buttons):
                flags.append("load_more_visible_but_unused")
            if any("next" in item for item in buttons):
                flags.append("next_page_visible_but_unused")
        if str(metrics.get("discovery_collection_mode") or "") == "routed_surface" and action == "stop":
            unused_actions = self._routed_surface_unused_matched_actions(context, metrics, {"packet_type": context.packet_type})
            if unused_actions:
                flags.append("routed_surface_stop_with_unused_actions")
        metrics["discovery_planner_missed_opportunity_flags"] = list(dict.fromkeys(flags))[-24:]

    def _planner_visible_evidence_summary(self, context: NavigationContext) -> Dict[str, Any]:
        text_blob = " ".join([context.page_title, context.header_text, context.body_excerpt]).casefold()
        return {
            "known_title": 1 if context.known_title else 0,
            "known_company": 1 if context.known_company else 0,
            "known_location": 1 if context.known_location else 0,
            "detail_like_url": 1 if _likely_job_detail_url(context.current_url) else 0,
            "apply_signals": 1 if any(token in text_blob for token in ("apply", "job id", "requisition", "responsibilities")) else 0,
            "search_recovery_attempts": int(context.search_recovery_attempts or 0),
        }

    def _planner_surface_belief(self, context: NavigationContext) -> str:
        evidence = self._planner_visible_evidence_summary(context)
        if int(evidence.get("detail_like_url", 0) or 0) > 0 or int(evidence.get("apply_signals", 0) or 0) > 0:
            return "detail_like"
        if "careers" in context.current_url.casefold() or "jobs" in context.current_url.casefold():
            return "board_page"
        return "mixed_or_unknown"

    def _planner_candidate_actions_snapshot(self, context: NavigationContext) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        if _likely_job_detail_url(context.current_url):
            candidates.append({"action": "snapshot", "target": "", "source": "detail_signal", "reason": "detail_like_surface", "score": 90})
        if context.description_selector:
            candidates.append(
                {
                    "action": "extract",
                    "target": context.description_selector[:160],
                    "source": "description_selector",
                    "reason": "visible_description_selector",
                    "score": 80,
                }
            )
        if context.search_recovery_attempts < self.search_recovery_max_attempts and _is_navigation_heavy_packet({"packet_type": context.packet_type}):
            query = _normalize_text(context.known_company or context.known_title or context.hostname)
            candidates.append(
                {
                    "action": "external_search",
                    "target": query[:160],
                    "source": "search_recovery",
                    "reason": "navigation_recovery_available",
                    "score": 50,
                }
            )
        candidates.append({"action": "mark_blocked", "target": "", "source": "fallback", "reason": "access_or_bot_block", "score": 20})
        return candidates[:5]

    def _record_planner_missed_opportunity_flags(
        self,
        metrics: Dict[str, Any],
        context: NavigationContext,
        decision: NavigationDecision | None,
    ) -> None:
        flags = [str(item) for item in metrics.get("planner_missed_opportunity_flags", []) if str(item)]
        action = str(decision.action if decision else "")
        if context.description_selector and action not in {"extract", "snapshot"}:
            flags.append("detail_signals_visible_but_not_extracted")
        if _likely_job_detail_url(context.current_url) and action not in {"snapshot", "extract"}:
            flags.append("detail_like_url_but_navigation_continued")
        if context.search_recovery_attempts < self.search_recovery_max_attempts and action == "mark_blocked":
            flags.append("search_recovery_available_but_blocked")
        metrics["planner_missed_opportunity_flags"] = list(dict.fromkeys(flags))[-24:]

    def _probe_html_fetch(self, url: str) -> str:
        rendered = _clean_url_target(url)
        if not rendered:
            return ""
        req = urllib.request.Request(
            rendered,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            charset = getattr(resp.headers, "get_content_charset", lambda *_: None)("utf-8") or "utf-8"
            return resp.read().decode(charset, errors="replace")

    def _record_vanity_ats_inference(
        self,
        metrics: Dict[str, Any] | None,
        *,
        stage: str,
        platform: str = "",
        used: bool = False,
        failure_reason: str = "",
    ) -> None:
        if metrics is None:
            return
        metrics["vanity_ats_inference_attempted"] = True
        metrics["vanity_ats_inference_stage"] = str(stage or "")
        if platform:
            metrics["vanity_ats_inference_platform"] = str(platform or "")
        if used:
            metrics["vanity_ats_inference_used"] = True
        if failure_reason:
            metrics["vanity_ats_inference_failure_reason"] = str(failure_reason or "")

    def _refresh_tenant_capability_cache(
        self,
        capability: TenantAtsCapability,
        *,
        route: AtsRouteResult | None = None,
        packet: Dict[str, Any] | None = None,
        metrics: Dict[str, Any] | None,
    ) -> None:
        """Persist one ATS tenant capability [tenant capability cache refresh] in the shared ATS cache."""

        if not capability.ats_platform or not capability.tenant_key:
            return
        now_iso = utc_now_iso()
        cache_result = refresh_tenant_capability(
            self.config,
            capability_record_to_cache(capability, now_iso=now_iso),
        )
        prior_entry = dict(cache_result.get("prior") or {})
        if not cache_result.get("conflict") or route is None or packet is None:
            return
        incompatibility = detect_capability_incompatibility(
            route,
            capability_record_from_cache(prior_entry) if prior_entry else None,
            capability,
            selected_path=capability_selected_path(route, capability),
            failure_reason="cached_capability_conflict",
            evidence_excerpt=(
                f"prior_profile={str(prior_entry.get('capability_profile') or '')[:80]} "
                f"prior_version={str(prior_entry.get('vendor_version') or '')[:40]}"
            )[:240],
        )
        if incompatibility:
            self._record_ats_tenant_incompatibility(route, incompatibility, packet=packet, metrics=metrics)

    def _record_tenant_capability_metrics(
        self,
        metrics: Dict[str, Any] | None,
        capability: TenantAtsCapability | None,
        *,
        selected_path: str,
        cache_hit: bool,
        probe_attempted: bool,
        probe_outcome: str,
    ) -> None:
        """Write ATS tenant-capability telemetry [capability metrics] onto the packet metrics bag."""

        if metrics is None or capability is None:
            return
        metrics["ats_tenant_capability_lookup_attempted"] = True
        metrics["ats_tenant_capability_cache_hit"] = bool(cache_hit)
        metrics["ats_tenant_capability_probe_attempted"] = bool(probe_attempted)
        metrics["ats_tenant_capability_probe_outcome"] = str(probe_outcome or "")
        metrics["ats_tenant_vendor_version"] = str(capability.vendor_version or "")
        metrics["ats_tenant_vendor_version_source"] = str(capability.vendor_version_source or "")
        metrics["ats_tenant_capability_profile"] = str(capability.capability_profile or "")
        metrics["ats_tenant_capability_source"] = str(capability.capability_source or "")
        metrics["ats_tenant_capability_selected_path"] = str(selected_path or "")
        metrics["ats_tenant_exception_observed"] = bool(capability.known_exception)

    def _record_ats_tenant_incompatibility(
        self,
        route: AtsRouteResult,
        incompatibility: Dict[str, Any],
        *,
        packet: Dict[str, Any],
        metrics: Dict[str, Any] | None,
    ) -> None:
        """Persist and log one ATS incompatibility [human review signal] so operators can inspect the mismatch later."""

        if not incompatibility:
            return
        record = dict(incompatibility)
        record["observed_at"] = utc_now_iso()
        record["observed_day"] = str(record["observed_at"]).split("T", 1)[0]
        write_result = record_ats_incompatibility(self.config, record)
        log_path, log_line, log_ref = self._append_progress_log_with_ref(
            message=(
                f"ats_tenant_incompatibility kind={str(record.get('kind') or '')[:80]} "
                f"platform={str(record.get('ats_platform') or route.ats_platform or '')[:40]} "
                f"tenant_key={str(record.get('tenant_key') or tenant_key_for_route(route))[:120]} "
                f"selected_path={str(record.get('selected_path') or '')[:80]}"
            ),
            packet=packet,
        )
        if metrics is None:
            return
        metrics["ats_tenant_incompatibility_observed"] = True
        metrics["ats_tenant_incompatibility_kind"] = str(record.get("kind") or "")
        metrics["ats_tenant_incompatibility_log_ref"] = str(log_ref or "")
        metrics["ats_tenant_incompatibility_log_path"] = str(log_path or "")
        metrics["ats_tenant_incompatibility_log_line"] = int(log_line or 0)
        if write_result.get("entry"):
            metrics["ats_tenant_incompatibility_evidence_excerpt"] = str(
                (write_result.get("entry") or {}).get("evidence_excerpt") or record.get("evidence_excerpt") or ""
            )

    def _probe_ats_tenant_capability(
        self,
        route: AtsRouteResult,
        *,
        packet: Dict[str, Any],
        metrics: Dict[str, Any] | None,
    ) -> TenantAtsCapability | None:
        """Perform one bounded ATS capability probe [active probe] only when passive routing evidence is insufficient."""

        if metrics is not None:
            metrics["ats_tenant_capability_probe_attempted"] = True
            metrics["ats_tenant_capability_probe_outcome"] = "not_needed"
        return None

    def _resolve_ats_tenant_capability(
        self,
        route: AtsRouteResult,
        *,
        packet: Dict[str, Any],
        metrics: Dict[str, Any] | None,
    ) -> TenantAtsCapability:
        """Resolve ATS tenant capability [capability selection] from same-day cache and passive route evidence first."""

        today_utc = utc_now_iso().split("T", 1)[0]
        tenant_key = tenant_key_for_route(route)
        default_capability = default_tenant_capability(route)
        cache_hit = False
        probe_attempted = False
        probe_outcome = "not_needed"
        capability = default_capability
        if metrics is not None:
            metrics["ats_tenant_capability_lookup_attempted"] = True
        if route.ats_platform and tenant_key:
            cached_entry = lookup_same_day_tenant_capability(
                self.config,
                route.ats_platform,
                tenant_key,
                today_utc=today_utc,
            )
            if cached_entry:
                cache_hit = True
                capability = capability_record_from_cache(cached_entry)
        if not cache_hit:
            observed = observe_route_capability(route)
            capability = merge_capability_observation(
                default_capability,
                observed,
                now_iso=utc_now_iso(),
                probe_outcome=probe_outcome,
            )
            if capability_active_probe_needed(route, capability):
                probe_attempted = True
                observed_probe = self._probe_ats_tenant_capability(route, packet=packet, metrics=metrics)
                capability = merge_capability_observation(
                    capability,
                    observed_probe,
                    now_iso=utc_now_iso(),
                    probe_outcome="observed" if observed_probe is not None else "not_needed",
                )
                probe_outcome = "observed" if observed_probe is not None else "not_needed"
            self._refresh_tenant_capability_cache(capability, route=route, packet=packet, metrics=metrics)
        selected_path = capability_selected_path(route, capability)
        self._record_tenant_capability_metrics(
            metrics,
            capability,
            selected_path=selected_path,
            cache_hit=cache_hit,
            probe_attempted=probe_attempted,
            probe_outcome=probe_outcome,
        )
        self._log_progress(
            f"ats_tenant_capability_selected platform={route.ats_platform} tenant_key={tenant_key[:120]} "
            f"profile={str(capability.capability_profile or '')[:80]} "
            f"vendor_version={str(capability.vendor_version or '')[:40]} "
            f"selected_path={selected_path[:80]} source={str(capability.capability_source or 'cache')[:80]}",
            packet=packet,
            backend="ats_router",
        )
        if (
            route.ats_platform == "Greenhouse"
            and str(capability.capability_profile or "") == "custom_frontend_greenhouse_v1"
            and not str(route.slug or "").strip()
            and packet is not None
        ):
            self._record_ats_tenant_incompatibility(
                route,
                {
                    "ats_platform": "Greenhouse",
                    "tenant_key": tenant_key,
                    "target_url": str(route.target_url or packet.get("target_url") or ""),
                    "kind": "greenhouse_board_token_unresolved",
                    "expected_vendor_version": "",
                    "observed_vendor_version": "",
                    "expected_capability_profile": "job_board_v1",
                    "observed_capability_profile": "custom_frontend_greenhouse_v1",
                    "observed_signal": str(route.match_reason or ""),
                    "selected_path": selected_path,
                    "failure_reason": "greenhouse_board_token_unresolved",
                    "evidence_excerpt": str(route.fallback_reason or route.match_reason or "")[:240],
                },
                packet=packet,
                metrics=metrics,
            )
        return capability

    def _refresh_ats_hint_cache(
        self,
        source_url: str,
        route: AtsRouteResult,
        *,
        evidence_stage: str,
        metrics: Dict[str, Any] | None,
        packet: Dict[str, Any] | None,
        provider_hint: str = "",
        slug_source: str = "",
        workday_protocol: str = "",
    ) -> None:
        if route.match_stage == "cache" or not route.matched or _ats_platform_from_url(source_url):
            return
        cache_result = refresh_ats_hint(
            self.config,
            source_url,
            route,
            evidence_stage=evidence_stage,
            provider_hint=provider_hint,
            normalized_slug=normalize_slug(str(route.slug or route.tenant or "")),
            slug_source=slug_source,
            workday_protocol=workday_protocol,
        )
        if not cache_result.get("written"):
            return
        if metrics is not None:
            metrics["ats_cache_refreshed"] = True
            if cache_result.get("conflict"):
                metrics["ats_cache_conflict_detected"] = True
        self._log_progress(
            f"ats_cache_refreshed source={str(source_url)[:180]} platform={route.ats_platform} evidence_stage={evidence_stage}",
            packet=packet,
            backend="ats_router",
        )

    def _cached_ats_route(
        self,
        source_url: str,
        *,
        packet: Dict[str, Any] | None,
        metrics: Dict[str, Any] | None,
    ) -> AtsRouteResult | None:
        if metrics is not None:
            metrics["ats_cache_lookup_attempted"] = True
        route = cached_route_for_source(self.config, source_url)
        if route is None:
            self._log_progress(
                f"ats_cache_miss target={str(source_url)[:220]}",
                packet=packet,
                backend="ats_router",
            )
            return None
        if metrics is not None:
            metrics["ats_cache_hit"] = True
            metrics["ats_cache_platform"] = str(route.ats_platform or "")
        self._record_vanity_ats_inference(metrics, stage="cache", platform=route.ats_platform)
        self._log_progress(
            f"ats_cache_hit platform={route.ats_platform} strategy={route.strategy} target={str(route.target_url or source_url)[:220]}",
            packet=packet,
            backend="ats_router",
        )
        return route

    def _resolve_ats_route(
        self,
        target_url: str,
        *,
        allow_probe: bool = False,
        allow_cache: bool = True,
        packet: Dict[str, Any] | None = None,
        metrics: Dict[str, Any] | None = None,
    ) -> AtsRouteResult:
        html = ""
        route = classify_ats_route(target_url)
        if route.matched:
            detection = self._detect_site_state(
                target_url,
                allow_probe=False,
                allow_cache=allow_cache,
                metrics=metrics,
            )
            if detection.route.matched:
                route = detection.route
            if metrics is not None:
                metrics["ats_router_stage"] = route.match_stage
                metrics["ats_router_strategy"] = route.strategy
                metrics["ats_router_platform"] = route.ats_platform
                metrics["ats_router_match_reason"] = route.match_reason
                metrics["ats_router_target_url"] = route.target_url or target_url
            self._log_progress(
                f"ats_router_match stage={route.match_stage} platform={route.ats_platform} strategy={route.strategy} reason={route.match_reason} target={str(route.target_url or target_url)[:220]}",
                packet=packet,
                backend="ats_router",
            )
            return route
        if allow_cache:
            cached_route = self._cached_ats_route(target_url, packet=packet, metrics=metrics)
            if cached_route is not None:
                detection = self._detect_site_state(
                    target_url,
                    allow_probe=False,
                    allow_cache=True,
                    metrics=metrics,
                )
                if detection.route.matched and detection.ats_match_stage != "cache":
                    cached_route = detection.route
                if metrics is not None:
                    metrics["ats_router_stage"] = cached_route.match_stage
                    metrics["ats_router_strategy"] = cached_route.strategy
                    metrics["ats_router_platform"] = cached_route.ats_platform
                    metrics["ats_router_match_reason"] = cached_route.match_reason
                    metrics["ats_router_target_url"] = cached_route.target_url or target_url
                return cached_route
        if not allow_probe:
            detection = self._detect_site_state(
                target_url,
                allow_probe=False,
                allow_cache=allow_cache,
                metrics=metrics,
            )
            if detection.route.matched and not route.matched:
                route = detection.route
            return route
        try:
            html = self._probe_html_fetch(target_url)
        except Exception as exc:
            if metrics is not None:
                metrics["ats_router_probe_failure_reason"] = str(exc)[:180]
            self._record_vanity_ats_inference(metrics, stage="probe", failure_reason="probe_fetch_failed")
            self._log_progress(
                f"ats_router_probe_failed reason={str(exc)[:180]} target={str(target_url)[:220]}",
                packet=packet,
                backend="ats_router",
            )
            detection = self._detect_site_state(
                target_url,
                allow_probe=False,
                allow_cache=allow_cache,
                metrics=metrics,
            )
            if detection.route.matched and not route.matched:
                route = detection.route
            return route
        route = probe_ats_route(target_url, html)
        detection = self._detect_site_state(
            target_url,
            html_override=html,
            allow_probe=False,
            allow_cache=allow_cache,
            discovered_urls=self._extract_ats_targets_from_html(html),
            metrics=metrics,
        )
        if detection.route.matched and (not route.matched or route.match_stage == "cache"):
            route = detection.route
        if route.matched:
            self._record_vanity_ats_inference(metrics, stage="probe", platform=route.ats_platform)
            if metrics is not None:
                metrics["ats_router_stage"] = route.match_stage
                metrics["ats_router_strategy"] = route.strategy
                metrics["ats_router_platform"] = route.ats_platform
                metrics["ats_router_match_reason"] = route.match_reason
                metrics["ats_router_target_url"] = route.target_url or target_url
            self._refresh_ats_hint_cache(
                target_url,
                route,
                evidence_stage="probe",
                metrics=metrics,
                packet=packet,
                provider_hint=str(detection.frontend_provider or ""),
                slug_source=str(detection.slug_source or ""),
                workday_protocol=str(detection.workday_protocol or ""),
            )
            self._log_progress(
                f"ats_router_probe_match platform={route.ats_platform} strategy={route.strategy} reason={route.match_reason} target={str(route.target_url or target_url)[:220]}",
                packet=packet,
                backend="ats_router",
            )
        else:
            self._record_vanity_ats_inference(metrics, stage="probe", failure_reason="probe_miss")
            self._log_progress(
                f"ats_router_probe_miss target={str(target_url)[:220]}",
                packet=packet,
                backend="ats_router",
            )
        return route

    def _should_early_stop_underperforming_routed_surface(
        self,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        action_result: DiscoveryActionResult,
    ) -> bool:
        if str(packet.get("packet_type") or "") != "career_page":
            return False
        if action_result.outcome not in {"ineffective", "invalid"}:
            return False
        if not bool(metrics.get("zero_candidate_route_recovery_attempted")):
            return False
        if self._has_recovered_ats_target(metrics):
            return False
        routed_or_provider_surface = any(
            (
                str(metrics.get("discovery_collection_mode") or "") == "routed_surface",
                bool(metrics.get("routing_surface_changed")),
                str(metrics.get("effective_surface_mode") or "") == "routed_surface",
                bool(metrics.get("frontend_provider")),
            )
        )
        if not routed_or_provider_surface:
            return False
        metrics["career_page_early_planner_escalation"] = True
        metrics["routed_surface_escalated_to_discovery_planner"] = True
        provider_strategy = str(metrics.get("frontend_provider_strategy") or "")
        frontend_provider = str(metrics.get("frontend_provider") or "")
        if provider_strategy == "peoplesoft_hcm_browser" or frontend_provider == "PeopleSoft":
            metrics["career_page_early_planner_reason"] = (
                "peoplesoft_hcm_underperforming_after_zero_candidate_recovery"
            )
        else:
            metrics["career_page_early_planner_reason"] = (
                "routed_surface_underperforming_after_zero_candidate_recovery"
            )
        metrics["routed_surface_escalation_reason"] = str(metrics.get("career_page_early_planner_reason") or "")
        metrics["routed_surface_planner_eligible"] = True
        metrics["routed_surface_planner_trigger"] = str(metrics.get("career_page_early_planner_reason") or "")
        if not bool(metrics.get("discovery_planner_attempted")):
            metrics["_force_discovery_planner"] = True
            return False
        return True

    def _profile_ats_api_queries(self) -> List[str]:
        return list(dict.fromkeys(["", *self._profile_search_queries()]))[: max(2, self.career_page_extended_discovery_search_query_cap)]

    def _workday_request_headers(self, route: AtsRouteResult) -> Dict[str, str]:
        frontend_url = str(route.frontend_url or route.target_url or "")
        parsed = urlparse(frontend_url)
        origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if origin:
            headers["Origin"] = origin
        if frontend_url:
            headers["Referer"] = frontend_url
        return headers

    def _packet_workday_session_key(self, packet: Dict[str, Any]) -> str:
        return str(packet.get("packet_id") or packet.get("target_url") or "")

    def _get_or_create_workday_session_opener(
        self,
        route: AtsRouteResult,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
    ):
        session_key = self._packet_workday_session_key(packet)
        cached = self._workday_session_openers.get(session_key)
        if cached and str(cached[0].api_url or "") == str(route.api_url or ""):
            return cached[1]
        cookie_jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
        bootstrap_headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}
        bootstrap_req = urllib.request.Request(str(route.frontend_url or route.target_url or ""), headers=bootstrap_headers)
        with opener.open(bootstrap_req, timeout=15) as _:
            pass
        if metrics is not None:
            metrics["ats_api_session_bootstrap_succeeded"] = True
        self._workday_session_openers[session_key] = (route, opener)
        return opener

    def _build_ats_candidate_for_precheck(self, job: Dict[str, Any], packet: Dict[str, Any]) -> Dict[str, Any]:
        route = self._resolve_ats_route(
            _clean_url_target(str(job.get("job_url") or "")) or str(packet.get("target_url") or ""),
            allow_probe=False,
            packet=packet,
            metrics=None,
        )
        return {
            "source": str(job.get("_ats_platform") or packet.get("ats_platform") or self._source_from_url(str(job.get("job_url") or ""), packet)),
            "external_id": job.get("external_id"),
            "job_url": job.get("job_url"),
            "company": _resolve_company_candidate(
                job.get("company"),
                packet.get("company"),
                _company_from_ats_route(route),
            ),
            "title": job.get("title"),
            "location": job.get("location"),
            "posted_date": job.get("posted_date"),
        }

    def _strong_duplicate_precheck(
        self,
        job: Dict[str, Any],
        packet: Dict[str, Any],
    ) -> Dict[str, Any]:
        registry_path = resolve_profile_output_file(self.config, "processed_ids_path")
        fresh_keys_path = resolve_profile_output_file(self.config, "fresh_keys_path")
        registry = load_registry(registry_path)
        fresh_keys = _load_fresh_keys_local(fresh_keys_path)
        candidate = self._build_ats_candidate_for_precheck(job, packet)
        identity = build_identity(
            source=candidate.get("source"),
            external_id=candidate.get("external_id"),
            job_url=candidate.get("job_url"),
            company=candidate.get("company"),
            title=candidate.get("title"),
            location=candidate.get("location"),
            posted_date=candidate.get("posted_date"),
        )
        has_strong_identity = bool(identity.get("external_id_canonical") or identity.get("normalized_job_url"))
        if not has_strong_identity:
            return {"status": "capture", "decision": "capture", "identity": identity, "matched_key": None}
        indexes = build_registry_indexes(registry)
        aliases = [identity["registry_key"], *identity["alias_keys"]]
        matched_key = None
        if identity.get("external_id_canonical"):
            for alias in aliases:
                matched_key = indexes["aliases"].get(alias)
                if matched_key:
                    break
            if not matched_key:
                matched_key = indexes["identity_keys"].get(identity["identity_key"])
        elif identity.get("normalized_job_url"):
            matched_key = indexes["urls"].get(identity["normalized_job_url"])
            if not matched_key:
                matched_key = indexes["aliases"].get(identity["registry_key"])
        if any(str(alias) in set(fresh_keys) for alias in aliases):
            return {"status": "skip", "decision": "freshness_skip", "identity": identity, "matched_key": matched_key or identity["registry_key"]}
        existing = registry.get(matched_key) if matched_key else None
        if existing:
            if has_identity_collision(existing, candidate):
                return {"status": "capture", "decision": "capture", "identity": identity, "matched_key": matched_key, "warning": "identity_collision"}
            if is_repost(existing, candidate):
                return {"status": "capture", "decision": "repost", "identity": identity, "matched_key": matched_key}
            return {"status": "skip", "decision": "duplicate_skip", "identity": identity, "matched_key": matched_key}
        return {"status": "capture", "decision": "new", "identity": identity, "matched_key": None}

    def _workday_detail_api_fetch(
        self,
        route: AtsRouteResult,
        job: Dict[str, Any],
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        capability: TenantAtsCapability | None = None,
    ) -> Dict[str, Any] | None:
        external_path = _normalize_workday_detail_external_path(job.get("_ats_detail_external_path") or "", route)
        if not external_path:
            return None
        capability = capability or self._resolve_ats_tenant_capability(route, packet=packet, metrics=metrics)
        metrics["detail_fetch_attempted"] += 1
        self._log_progress(
            f"ats_detail_fetch_started platform=Workday url={str(job.get('job_url') or '')[:200]}",
            packet=packet,
            backend="ats_api",
        )
        try:
            opener = self._get_or_create_workday_session_opener(route, packet, metrics=metrics)
            detail_url = route.detail_api_template.format(external_path=external_path) if route.detail_api_template else ""
            headers = self._workday_request_headers(route)
            req = urllib.request.Request(detail_url, headers=headers, method="GET")
            with opener.open(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            observed_capability = observe_response_capability(route, raw)
            merged_capability = merge_capability_observation(
                capability,
                observed_capability,
                now_iso=utc_now_iso(),
                probe_outcome=str(capability.probe_outcome or "not_needed"),
            )
            if observed_capability is not None:
                incompatibility = detect_capability_incompatibility(
                    route,
                    capability,
                    observed_capability,
                    selected_path=capability_selected_path(route, merged_capability),
                )
                if incompatibility:
                    self._record_ats_tenant_incompatibility(route, incompatibility, packet=packet, metrics=metrics)
                self._refresh_tenant_capability_cache(merged_capability, route=route, packet=packet, metrics=metrics)
                capability = merged_capability
            detail_payload = raw.get("jobPostingInfo") if isinstance(raw, dict) and isinstance(raw.get("jobPostingInfo"), dict) else raw
            detail_html = str(detail_payload.get("jobDescription") or detail_payload.get("description") or "")
            if not detail_html.strip():
                metrics["detail_fetch_failed"] += 1
                incompatibility = detect_capability_incompatibility(
                    route,
                    capability,
                    observed_capability,
                    selected_path=capability_selected_path(route, capability),
                    failure_reason="empty_workday_detail_payload",
                    evidence_excerpt=raw_payload_excerpt(raw),
                )
                if incompatibility:
                    self._record_ats_tenant_incompatibility(route, incompatibility, packet=packet, metrics=metrics)
                self._log_progress("ats_detail_fetch_failed platform=Workday reason=empty_detail_payload", packet=packet, backend="ats_api")
                return None
            enriched = dict(job)
            resolved_company = _resolve_company_candidate(
                job.get("company"),
                _company_from_ats_payload_fragment(detail_payload),
                _company_from_ats_payload_fragment(raw),
                _company_from_ats_route(route),
            )
            if resolved_company:
                enriched["company"] = resolved_company
            enriched["raw_description"] = _html_to_text(detail_html)
            enriched["raw_description_source"] = "employer_api"
            enriched.setdefault("_raw_detail_api_fragment", dict(raw))
            enriched["_ats_detail_source"] = "workday_session_detail"
            enriched["_ats_detail_endpoint"] = detail_url
            enriched["_ats_tenant_capability_profile"] = str(capability.capability_profile or "")
            enriched["_ats_tenant_vendor_version"] = str(capability.vendor_version or "")
            metrics["detail_fetch_succeeded"] += 1
            self._log_progress(
                f"ats_detail_fetch_succeeded platform=Workday description_chars={len(str(enriched.get('raw_description') or ''))}",
                packet=packet,
                backend="ats_api",
            )
            return enriched
        except Exception as exc:
            metrics["detail_fetch_failed"] += 1
            self._log_progress(
                f"ats_detail_fetch_failed platform=Workday reason={str(exc)[:180]}",
                packet=packet,
                backend="ats_api",
            )
            return None

    def _extract_ats_detail_html(self, platform: str, raw: Any) -> str:
        if not isinstance(raw, dict):
            return ""
        if platform == "Ashby":
            for key in ("descriptionHtml", "description", "html"):
                value = raw.get(key)
                if str(value or "").strip():
                    return str(value)
            for child_key in ("job", "posting", "jobPosting"):
                child = raw.get(child_key)
                if isinstance(child, dict):
                    for key in ("descriptionHtml", "description", "html"):
                        value = child.get(key)
                        if str(value or "").strip():
                            return str(value)
            return ""
        if platform == "SmartRecruiters":
            job_ad = raw.get("jobAd")
            if isinstance(job_ad, dict):
                for key in ("description", "html"):
                    value = job_ad.get(key)
                    if str(value or "").strip():
                        return str(value)
                sections = job_ad.get("sections")
                if isinstance(sections, list):
                    rendered_sections = []
                    for item in sections:
                        if not isinstance(item, dict):
                            continue
                        title = str(item.get("title") or "").strip()
                        text = str(item.get("text") or item.get("content") or "").strip()
                        if title or text:
                            rendered_sections.append(" ".join(part for part in (title, text) if part))
                    if rendered_sections:
                        return "\n\n".join(rendered_sections)
            for key in ("description", "jobDescription", "html"):
                value = raw.get(key)
                if str(value or "").strip():
                    return str(value)
            return ""
        for key in ("jobDescription", "descriptionHtml", "description", "content", "html"):
            value = raw.get(key)
            if str(value or "").strip():
                return str(value)
        return ""

    def _detail_seed_texts_from_payload(self, payload: Any) -> List[str]:
        texts: List[str] = []
        seen: set[str] = set()

        def append_text(value: str) -> None:
            normalized = _trim_description_text(str(value or ""))
            if len(normalized) < SHORT_DESCRIPTION_CHARS:
                return
            key = normalized[:240]
            if key in seen:
                return
            seen.add(key)
            texts.append(normalized)

        def visit(node: Any, depth: int = 0) -> None:
            if depth > 5:
                return
            if isinstance(node, dict):
                for key, value in node.items():
                    lowered = str(key or "").casefold()
                    if lowered in {
                        "description",
                        "descriptionhtml",
                        "jobdescription",
                        "summary",
                        "content",
                        "html",
                        "text",
                    } and isinstance(value, str):
                        append_text(_html_to_text(value) if "<" in value and ">" in value else value)
                    elif isinstance(value, (dict, list)):
                        visit(value, depth + 1)
            elif isinstance(node, list):
                for item in node[:20]:
                    visit(item, depth + 1)

        visit(payload)
        return texts

    def _build_detail_fallback_seed_candidates(
        self,
        job: Dict[str, Any],
        route: AtsRouteResult,
        *,
        metrics: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        seeds: List[Dict[str, str]] = []
        for source_name, payload in (
            ("detail_payload", job.get("_raw_detail_api_fragment")),
            ("list_payload", job.get("_raw_api_fragment")),
        ):
            for index, text in enumerate(self._detail_seed_texts_from_payload(payload), start=1):
                seeds.append({"selector": f"__{source_name}_{index}__", "text": text})
        title = _normalize_text(job.get("title"))
        location = _normalize_text(job.get("location"))
        bullet_fields = [str(item).strip() for item in list((job.get("_raw_api_fragment") or {}).get("bulletFields") or []) if str(item).strip()]
        summary_parts = [part for part in [title, location, *bullet_fields[:3]] if part]
        if route.ats_platform == "Workday" and summary_parts:
            summary_text = " | ".join(summary_parts)
            if len(summary_text) >= 40:
                seeds.append({"selector": "__workday_summary__", "text": summary_text})
        metrics["detail_fallback_content_seeded"] = bool(seeds)
        if seeds:
            metrics["detail_fallback_extraction_strategy"] = "seeded_browser_detail"
        return seeds

    def _ats_detail_api_fetch(
        self,
        route: AtsRouteResult,
        job: Dict[str, Any],
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        capability: TenantAtsCapability | None = None,
    ) -> Dict[str, Any] | None:
        if route.ats_platform == "Workday":
            return self._workday_detail_api_fetch(route, job, packet, metrics=metrics, capability=capability)
        if route.detail_mode != "api_detail" or not route.detail_api_template:
            return None
        job_id = str(job.get("_ats_detail_id") or "").strip()
        if not job_id:
            return None
        metrics["detail_fetch_attempted"] += 1
        self._log_progress(
            f"ats_detail_fetch_started platform={route.ats_platform} url={str(job.get('job_url') or '')[:200]}",
            packet=packet,
            backend="ats_api",
        )
        detail_url = route.detail_api_template.format(job_id=job_id)
        try:
            req = urllib.request.Request(
                detail_url,
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "Accept": "application/json",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            detail_html = self._extract_ats_detail_html(route.ats_platform, raw)
            if not detail_html.strip():
                metrics["detail_fetch_failed"] += 1
                self._log_progress(
                    f"ats_detail_fetch_failed platform={route.ats_platform} reason=empty_detail_payload",
                    packet=packet,
                    backend="ats_api",
                )
                return None
            enriched = dict(job)
            enriched["raw_description"] = _html_to_text(detail_html)
            enriched["raw_description_source"] = "employer_api"
            enriched.setdefault("_raw_detail_api_fragment", dict(raw))
            enriched["_ats_detail_source"] = route.detail_mode
            enriched["_ats_detail_endpoint"] = detail_url
            metrics["detail_fetch_succeeded"] += 1
            self._log_progress(
                f"ats_detail_fetch_succeeded platform={route.ats_platform} description_chars={len(str(enriched.get('raw_description') or ''))}",
                packet=packet,
                backend="ats_api",
            )
            return enriched
        except Exception as exc:
            metrics["detail_fetch_failed"] += 1
            self._log_progress(
                f"ats_detail_fetch_failed platform={route.ats_platform} reason={str(exc)[:180]}",
                packet=packet,
                backend="ats_api",
            )
            return None

    def _workday_api_fetch(
        self,
        route: AtsRouteResult,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
        capability: TenantAtsCapability | None = None,
    ) -> List[Dict[str, Any]] | None:
        if not route.api_url or not route.frontend_url:
            if metrics is not None:
                metrics["workday_api_fetch_failed"] = True
                metrics["workday_api_block_reason"] = route.fallback_reason or "workday_route_unresolved"
            return None
        if metrics is not None:
            metrics["workday_api_fetch_attempted"] = True
            metrics["workday_api_query"] = ""
        self._log_progress(
            f"workday_api_resolved frontend={route.frontend_url[:220]} api={route.api_url[:220]}",
            packet=packet,
            backend="ats_api",
        )
        cookie_jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
        bootstrap_headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}
        try:
            bootstrap_req = urllib.request.Request(route.frontend_url, headers=bootstrap_headers)
            with opener.open(bootstrap_req, timeout=15) as _:
                pass
            if metrics is not None:
                metrics["ats_api_session_bootstrap_succeeded"] = True
            self._log_progress("workday_api_session_bootstrap_ok", packet=packet, backend="ats_api")
        except Exception as exc:
            if metrics is not None:
                metrics["workday_api_fetch_failed"] = True
                metrics["workday_api_block_reason"] = f"bootstrap_failed:{str(exc)[:120]}"
            self._log_progress(
                f"workday_api_session_bootstrap_failed reason={str(exc)[:180]}",
                packet=packet,
                backend="ats_api",
            )
            return None

        capability = capability or self._resolve_ats_tenant_capability(route, packet=packet, metrics=metrics)
        queries = self._profile_ats_api_queries()
        seen_ids: set[str] = set()
        normalized_jobs: List[Dict[str, Any]] = []
        pages_fetched = 0
        for query in queries:
            offset = 0
            while True:
                payload = {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": query}
                headers = self._workday_request_headers(route)
                api_req = urllib.request.Request(
                    route.api_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                try:
                    with opener.open(api_req, timeout=15) as resp:
                        raw = json.loads(resp.read().decode("utf-8"))
                except urllib_error.HTTPError as exc:
                    if metrics is not None:
                        metrics["workday_api_fetch_failed"] = True
                        metrics["workday_api_block_reason"] = f"http_{exc.code}"
                        metrics["workday_api_fallback_to_browser"] = True
                    self._log_progress(
                        f"workday_api_fetch_failed status={exc.code} query={query[:120]} offset={offset}",
                        packet=packet,
                        backend="ats_api",
                    )
                    return None
                except Exception as exc:
                    if metrics is not None:
                        metrics["workday_api_fetch_failed"] = True
                        metrics["workday_api_block_reason"] = str(exc)[:180]
                        metrics["workday_api_fallback_to_browser"] = True
                    self._log_progress(
                        f"workday_api_fetch_failed reason={str(exc)[:180]} query={query[:120]} offset={offset}",
                        packet=packet,
                        backend="ats_api",
                    )
                    return None
                pages_fetched += 1
                observed_capability = observe_response_capability(route, raw)
                merged_capability = merge_capability_observation(
                    capability,
                    observed_capability,
                    now_iso=utc_now_iso(),
                    probe_outcome=str(capability.probe_outcome or "not_needed"),
                )
                if observed_capability is not None:
                    incompatibility = detect_capability_incompatibility(
                        route,
                        capability,
                        observed_capability,
                        selected_path=capability_selected_path(route, merged_capability),
                    )
                    if incompatibility:
                        self._record_ats_tenant_incompatibility(route, incompatibility, packet=packet, metrics=metrics)
                    self._refresh_tenant_capability_cache(merged_capability, route=route, packet=packet, metrics=metrics)
                    self._record_tenant_capability_metrics(
                        metrics,
                        merged_capability,
                        selected_path=capability_selected_path(route, merged_capability),
                        cache_hit=bool(metrics.get("ats_tenant_capability_cache_hit")) if metrics is not None else False,
                        probe_attempted=bool(metrics.get("ats_tenant_capability_probe_attempted")) if metrics is not None else False,
                        probe_outcome=str(metrics.get("ats_tenant_capability_probe_outcome") or merged_capability.probe_outcome or "")
                        if metrics is not None
                        else str(merged_capability.probe_outcome or ""),
                    )
                    capability = merged_capability
                jobs = _parse_ats_api_response(raw, "Workday", route)
                if metrics is not None:
                    metrics["workday_api_query"] = query
                if not jobs and raw:
                    incompatibility = detect_capability_incompatibility(
                        route,
                        capability,
                        observed_capability,
                        selected_path=capability_selected_path(route, capability),
                        failure_reason="empty_parse_nonempty_payload",
                        evidence_excerpt=raw_payload_excerpt(raw),
                    )
                    if incompatibility:
                        self._record_ats_tenant_incompatibility(route, incompatibility, packet=packet, metrics=metrics)
                if not jobs:
                    break
                page_added = 0
                for job in jobs:
                    identity = str(job.get("external_id") or job.get("job_url") or "")
                    if not identity or identity in seen_ids:
                        continue
                    seen_ids.add(identity)
                    job["_ats_platform"] = "Workday"
                    job["_ats_strategy"] = route.strategy
                    job["_ats_target_url"] = route.target_url or route.frontend_url
                    job["_ats_router_stage"] = route.match_stage
                    job["_ats_router_match_reason"] = route.match_reason
                    job["_ats_api_endpoint"] = route.api_url
                    job["_ats_api_query"] = query
                    job["_ats_api_offset"] = offset
                    job["_ats_api_limit"] = 20
                    job["_ats_api_snapshot_mode"] = "workday_session_api"
                    job["_ats_detail_mode"] = route.detail_mode
                    job["_ats_detail_api_template"] = route.detail_api_template
                    job["_ats_tenant_capability_profile"] = str(capability.capability_profile or "")
                    job["_ats_tenant_vendor_version"] = str(capability.vendor_version or "")
                    normalized_jobs.append(job)
                    page_added += 1
                self._log_progress(
                    f"workday_api_fetch_ok jobs_found={len(jobs)} added={page_added} query={query[:120]} offset={offset}",
                    packet=packet,
                    backend="ats_api",
                )
                if len(jobs) < 20 or len(normalized_jobs) >= int(packet.get("max_listing_candidates", self.scraper_config.get("max_jobs_per_source", 10)) or 0) * 5:
                    break
                offset += 20
        if metrics is not None:
            metrics["workday_api_pages_fetched"] = pages_fetched
            metrics["workday_api_jobs_found"] = len(normalized_jobs)
            metrics["workday_api_fetch_succeeded"] = bool(normalized_jobs)
            metrics["workday_api_fetch_failed"] = not bool(normalized_jobs)
        return normalized_jobs or None

    def _ats_api_snapshot_for_job(self, job: Dict[str, Any]) -> tuple[Dict[str, Any], int, bool]:
        raw_fragment = dict(job.get("_raw_api_fragment") or {})
        snapshot = {
            "ats_platform": str(job.get("_ats_platform") or ""),
            "ats_strategy": str(job.get("_ats_strategy") or ""),
            "ats_router_stage": str(job.get("_ats_router_stage") or ""),
            "ats_router_match_reason": str(job.get("_ats_router_match_reason") or ""),
            "ats_tenant_capability_profile": str(job.get("_ats_tenant_capability_profile") or ""),
            "ats_tenant_vendor_version": str(job.get("_ats_tenant_vendor_version") or ""),
            "ats_api_endpoint": str(job.get("_ats_api_endpoint") or ""),
            "ats_detail_mode": str(job.get("_ats_detail_mode") or ""),
            "ats_detail_source": str(job.get("_ats_detail_source") or ""),
            "ats_detail_endpoint": str(job.get("_ats_detail_endpoint") or ""),
            "query": str(job.get("_ats_api_query") or ""),
            "offset": int(job.get("_ats_api_offset", 0) or 0),
            "limit": int(job.get("_ats_api_limit", 0) or 0),
            "session_mode": str(job.get("_ats_api_snapshot_mode") or ""),
            "job_fragment": raw_fragment,
        }
        encoded = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
        byte_size = len(encoded.encode("utf-8"))
        truncated = False
        if byte_size > 6000:
            compact_fragment = {
                key: raw_fragment.get(key)
                for key in ("title", "externalPath", "externalUrl", "jobUrl", "url", "locationsText", "id", "jobReqId", "ref", "name")
                if raw_fragment.get(key) is not None
            }
            snapshot["job_fragment"] = compact_fragment
            encoded = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
            byte_size = len(encoded.encode("utf-8"))
            truncated = True
        return snapshot, byte_size, truncated

    def _record_ats_api_snapshot_metrics(self, metrics: Dict[str, Any], byte_size: int, truncated: bool) -> None:
        metrics["ats_api_response_snapshot_persisted"] = True
        metrics["ats_api_response_snapshot_bytes"] += int(byte_size or 0)
        metrics["ats_api_response_snapshot_truncated"] = bool(metrics.get("ats_api_response_snapshot_truncated")) or truncated

    def _attach_ats_api_snapshot_to_payload(
        self,
        payload: Dict[str, Any],
        job: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        packet: Dict[str, Any],
        backend_name: str,
    ) -> Dict[str, Any]:
        api_snapshot, snapshot_bytes, snapshot_truncated = self._ats_api_snapshot_for_job(job)
        payload.setdefault("artifacts", {})
        payload["artifacts"]["ats_api_response"] = api_snapshot
        if str(job.get("_ats_detail_source") or "").strip():
            payload["artifacts"]["ats_detail_fetch"] = {
                "detail_source": str(job.get("_ats_detail_source") or ""),
                "detail_endpoint": str(job.get("_ats_detail_endpoint") or ""),
                "html_cleaner": "beautifulsoup4" if BeautifulSoup is not None else "strip_html_fallback",
            }
        self._record_ats_api_snapshot_metrics(metrics, snapshot_bytes, snapshot_truncated)
        self._log_progress(
            f"ats_api_response_snapshot_persisted bytes={snapshot_bytes} truncated={int(snapshot_truncated)}",
            packet=packet,
            backend=backend_name,
        )
        return payload

    def _try_ats_api_fetch(
        self,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> List[Dict[str, Any]] | None:
        """Attempt to retrieve job listings via the ATS platform's public JSON API.

        Returns a normalised list of job dicts on success, or None if the platform
        is unsupported, the slug cannot be resolved, or the request fails.
        Callers must fall back to the browser-based path on None.
        """
        return self._try_ats_api_fetch_for_target(
            _clean_url_target(packet.get("target_url")),
            str(packet.get("ats_platform") or ""),
            packet,
            metrics=metrics,
        )

    def _try_ats_api_fetch_for_target(
        self,
        target_url: str,
        ats_platform: str,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> List[Dict[str, Any]] | None:
        if not target_url:
            return None
        route = self._resolve_ats_route(target_url, allow_probe=True, allow_cache=True, packet=packet, metrics=metrics)
        detection = self._detect_site_state(
            target_url,
            allow_probe=True,
            allow_cache=True,
            metrics=metrics,
        )
        if detection.route.matched:
            route = detection.route
            if metrics is not None:
                metrics["ats_router_stage"] = route.match_stage
                metrics["ats_router_strategy"] = route.strategy
                metrics["ats_router_platform"] = route.ats_platform
                metrics["ats_router_match_reason"] = route.match_reason
                metrics["ats_router_target_url"] = route.target_url or target_url
        if ats_platform and route.ats_platform and route.ats_platform != ats_platform:
            if metrics is not None:
                metrics["ats_router_platform"] = route.ats_platform
        if metrics is not None:
            metrics["direct_api_pivot_attempted"] = True
            if detection.workday_protocol:
                metrics["direct_api_pivot_protocol"] = str(detection.workday_protocol)
        if not route.matched:
            return None
        if route.match_stage != "cache":
            self._refresh_ats_hint_cache(
                str(packet.get("target_url") or target_url),
                route,
                evidence_stage=route.match_stage or "resolved",
                metrics=metrics,
                packet=packet,
                provider_hint=str(detection.frontend_provider or ""),
                slug_source=str(detection.slug_source or ""),
                workday_protocol=str(detection.workday_protocol or ""),
            )
        capability = self._resolve_ats_tenant_capability(route, packet=packet, metrics=metrics)
        jobs = self._try_ats_api_fetch_for_route(route, target_url, packet, metrics=metrics, capability=capability)
        if jobs is not None:
            if metrics is not None:
                metrics["direct_api_pivot_used"] = True
            return jobs
        if route.match_stage != "cache":
            return None
        if metrics is not None:
            metrics["ats_cache_used_for_pivot"] = True
        self._record_vanity_ats_inference(
            metrics,
            stage="cache",
            platform=route.ats_platform,
            failure_reason="cache_fetch_failed",
        )
        live_route = self._resolve_ats_route(target_url, allow_probe=True, allow_cache=False, packet=packet, metrics=metrics)
        if not live_route.matched:
            return None
        if route.ats_platform and live_route.ats_platform and route.ats_platform != live_route.ats_platform:
            if metrics is not None:
                metrics["ats_cache_conflict_detected"] = True
            self._log_progress(
                f"ats_cache_conflict cached={route.ats_platform} live={live_route.ats_platform} target={str(target_url)[:220]}",
                packet=packet,
                backend="ats_router",
            )
        self._refresh_ats_hint_cache(
            str(packet.get("target_url") or target_url),
            live_route,
            evidence_stage=live_route.match_stage or "resolved",
            metrics=metrics,
            packet=packet,
            provider_hint=str(detection.frontend_provider or ""),
            slug_source=str(detection.slug_source or ""),
            workday_protocol=str(detection.workday_protocol or ""),
        )
        capability = self._resolve_ats_tenant_capability(live_route, packet=packet, metrics=metrics)
        return self._try_ats_api_fetch_for_route(live_route, target_url, packet, metrics=metrics, capability=capability)

    def _try_ats_api_fetch_for_route(
        self,
        route: AtsRouteResult,
        target_url: str,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
        capability: TenantAtsCapability | None = None,
    ) -> List[Dict[str, Any]] | None:
        route = direct_api_pivot_route(route)
        capability = capability or self._resolve_ats_tenant_capability(route, packet=packet, metrics=metrics)
        if route.ats_platform == "Workday":
            jobs = self._workday_api_fetch(route, packet, metrics=metrics, capability=capability)
            if not jobs:
                if metrics is not None:
                    metrics["workday_api_fallback_to_browser"] = True
                self._log_progress(
                    f"workday_api_fallback_to_browser reason={str((metrics or {}).get('workday_api_block_reason') or route.fallback_reason or 'unavailable')[:180]}",
                    packet=packet,
                    backend="ats_api",
                )
            return jobs
        api_url = route.api_url or (((_ATS_API_TEMPLATES.get(route.ats_platform) or "").format(slug=route.slug)) if route.slug else "")
        if not route_supports_direct_api_pivot(route) or not api_url:
            return None
        self._log_progress(
            f"ats_api_fetch platform={route.ats_platform} stage={route.match_stage} url={api_url}",
            packet=packet,
            backend="ats_api",
        )
        try:
            req = urllib.request.Request(
                api_url,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Accept-Language": "en-US,en;q=0.9"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            observed_capability = observe_response_capability(route, raw)
            merged_capability = merge_capability_observation(
                capability,
                observed_capability,
                now_iso=utc_now_iso(),
                probe_outcome=str(capability.probe_outcome or "not_needed"),
            )
            if observed_capability is not None:
                incompatibility = detect_capability_incompatibility(
                    route,
                    capability,
                    observed_capability,
                    selected_path=capability_selected_path(route, merged_capability),
                )
                if incompatibility:
                    self._record_ats_tenant_incompatibility(route, incompatibility, packet=packet, metrics=metrics)
                self._refresh_tenant_capability_cache(merged_capability, route=route, packet=packet, metrics=metrics)
                self._record_tenant_capability_metrics(
                    metrics,
                    merged_capability,
                    selected_path=capability_selected_path(route, merged_capability),
                    cache_hit=bool(metrics.get("ats_tenant_capability_cache_hit")) if metrics is not None else False,
                    probe_attempted=bool(metrics.get("ats_tenant_capability_probe_attempted")) if metrics is not None else False,
                    probe_outcome=str(metrics.get("ats_tenant_capability_probe_outcome") or merged_capability.probe_outcome or "")
                    if metrics is not None
                    else str(merged_capability.probe_outcome or ""),
                )
                capability = merged_capability
            jobs = _parse_ats_api_response(raw, route.ats_platform, route)
            if not jobs and raw:
                incompatibility = detect_capability_incompatibility(
                    route,
                    capability,
                    observed_capability,
                    selected_path=capability_selected_path(route, capability),
                    failure_reason="empty_parse_nonempty_payload",
                    evidence_excerpt=raw_payload_excerpt(raw),
                )
                if incompatibility:
                    self._record_ats_tenant_incompatibility(route, incompatibility, packet=packet, metrics=metrics)
            for job in jobs:
                job["_ats_platform"] = route.ats_platform
                job["_ats_strategy"] = route.strategy
                job["_ats_target_url"] = route.target_url or target_url
                job["_ats_router_stage"] = route.match_stage
                job["_ats_router_match_reason"] = route.match_reason
                job["_ats_api_endpoint"] = api_url
                job["_ats_api_query"] = ""
                job["_ats_api_offset"] = 0
                job["_ats_api_limit"] = 0
                job["_ats_api_snapshot_mode"] = "ats_api"
                job["_ats_detail_mode"] = route.detail_mode
                job["_ats_detail_api_template"] = route.detail_api_template
                job["_ats_tenant_capability_profile"] = str(capability.capability_profile or "")
                job["_ats_tenant_vendor_version"] = str(capability.vendor_version or "")
                job.setdefault("_raw_api_fragment", {})
            self._log_progress(
                f"ats_api_fetch_ok platform={route.ats_platform} jobs_found={len(jobs)}",
                packet=packet,
                backend="ats_api",
            )
            return jobs
        except Exception as exc:
            self._log_progress(
                f"ats_api_fetch_failed platform={route.ats_platform} stage={route.match_stage} reason={str(exc)[:180]}",
                packet=packet,
                backend="ats_api",
            )
            return None

    def _resolve_routing_target_url(self, page: BrowserSession, href: str) -> str:
        raw = str(href or "").strip()
        if not raw:
            return ""
        current = str(page.current_url() or "")
        try:
            return urljoin(current, raw)
        except Exception:
            return raw

    def _routing_target_is_same_surface(self, current_url: str, target_url: str) -> bool:
        if not current_url or not target_url:
            return False
        current = urlparse(current_url)
        target = urlparse(target_url)
        if target_url.startswith("#"):
            return True
        return (
            current.scheme == target.scheme
            and current.netloc == target.netloc
            and current.path == target.path
        )

    def _routing_target_key(self, page: BrowserSession, candidate: Dict[str, Any]) -> str:
        explicit = str(candidate.get("target_key") or "").strip()
        if explicit:
            return explicit
        href = str(candidate.get("href") or "").strip()
        resolved = self._resolve_routing_target_url(page, href)
        if href.startswith("#"):
            return resolved or f"{page.current_url()}{href}"
        if resolved:
            return resolved
        action_signature = str(candidate.get("action_signature") or "").strip()
        if action_signature:
            return action_signature
        text = _normalize_text(candidate.get("text"))
        if text:
            return text.casefold()
        return resolved

    def _visited_routing_urls(self, metrics: Dict[str, Any]) -> set[str]:
        return {str(item) for item in metrics.get("visited_routing_urls", []) if str(item)}

    def _record_visited_routing_target(self, metrics: Dict[str, Any], target_key: str) -> None:
        if not target_key:
            return
        visited = list(metrics.get("visited_routing_urls") or [])
        if target_key not in visited:
            visited.append(target_key)
        metrics["visited_routing_urls"] = visited

    def _failed_routing_targets(self, metrics: Dict[str, Any]) -> set[str]:
        return {str(item) for item in metrics.get("failed_routing_targets", []) if str(item)}

    def _record_failed_routing_target(self, metrics: Dict[str, Any], target_key: str) -> None:
        if not target_key:
            return
        failed = list(metrics.get("failed_routing_targets") or [])
        if target_key not in failed:
            failed.append(target_key)
        metrics["failed_routing_targets"] = failed

    def _routing_surface_materially_changed(self, before_url: str, after_url: str) -> bool:
        if not before_url or not after_url:
            return False
        if not _same_url_without_fragment(before_url, after_url):
            return True
        return _normalized_hostname_for_compare(before_url) != _normalized_hostname_for_compare(after_url)

    def _current_surface_detail_like(self, page: BrowserSession, packet: Dict[str, Any]) -> bool:
        current_url = page.current_url() or str(packet.get("target_url") or "")
        if _likely_job_detail_url(current_url):
            return True
        body_text = page.body_text()
        title = self._extract_title(page)
        notes: List[str] = []
        company = self._extract_company(page, current_url, notes)
        candidates = self._extract_description_candidates(page)
        candidates.extend(self._extract_section_description_candidates(page))
        best = choose_best_description_candidate(candidates)
        return _detail_like_page(
            current_url,
            title,
            company,
            best.text if best else "",
            body_text,
        )

    def _board_recovery_queries(
        self,
        company_name: str,
        company_domain: str,
        *,
        prefer_employer_queries: bool = False,
    ) -> List[str]:
        company = _normalize_text(company_name) or company_domain or "employer"
        canonical_site = company_domain or ""
        employer_queries = [
            f'"{company}" (intitle:careers OR intitle:jobs)',
            (
                f'"{company}" (site:boards.greenhouse.io OR site:jobs.lever.co OR '
                "site:jobs.ashbyhq.com OR site:myworkdayjobs.com OR site:workdayjobs.com)"
            ),
            f'"{company}" ("open positions" OR "view jobs") -site:indeed.com -site:glassdoor.com -site:linkedin.com',
        ]
        canonical_query = (
            [f"site:{canonical_site} (intitle:careers OR intitle:jobs)"]
            if canonical_site
            else []
        )
        queries = (
            [*employer_queries, *canonical_query]
            if prefer_employer_queries
            else [*canonical_query, *employer_queries]
        )
        return [query for query in queries if query][: max(self.searxng_max_attempts, 3)]

    def _browser_cfg_for_backend(self, backend: str) -> Dict[str, Any]:
        payload = dict(self.browser_config)
        payload["backend"] = backend
        return payload

    def _final_packet_status(self, captures: List[Dict[str, Any]], final_blocked_reason: str) -> str:
        if captures:
            return "completed"
        if str(final_blocked_reason or "").strip() == "duplicate_only_no_new_records":
            return "completed"
        return "blocked"

    def _load_browser_runtime(self, backend: str | None = None) -> BrowserRuntime:
        backend = str(backend or self.browser_config.get("backend") or "playwright_mcp")
        backend_config = dict(self.config)
        backend_config["browser"] = self._browser_cfg_for_backend(backend)
        if backend == "playwright_mcp":
            return PlaywrightMcpBrowserRuntime(backend_config)
        if backend == "browserless_v2":
            return BrowserlessBrowserRuntime(backend_config)
        raise RuntimeError(
            f"Unsupported browser backend: {backend}. See docs/public_placeholders/local_browser_runtime_notice.md for the public-safe setup note."
        )

    def _get_cached_runtime(self, runtimes: Dict[str, BrowserRuntime], backend: str) -> BrowserRuntime:
        if backend not in runtimes:
            runtimes[backend] = self._load_browser_runtime(backend)
        return runtimes[backend]

    def _is_browser_backend_failure(self, exc: Exception) -> bool:
        if isinstance(exc, BrowserBackendError):
            return True
        lowered = str(exc).casefold()
        return any(
            token in lowered
            for token in (
                "browser",
                "page",
                "navigation",
                "timed out",
                "timeout",
                "connection",
                "closed",
                "target closed",
                "socket",
                "session",
            )
        )

    def _is_playwright_mcp_poisoned_surface(self, current_url: str, page_title: str) -> bool:
        haystacks = [str(current_url or "").casefold(), str(page_title or "").casefold()]
        return any(
            marker in haystack
            for haystack in haystacks
            for marker in ("### error", "browser is already in use")
        )

    def _synthesize_blocked_reason(self, packet: Dict[str, Any], metrics: Dict[str, Any], blocked_reason: str) -> str:
        reason = str(blocked_reason or "").strip()
        if reason in {
            "workday_detail_page_loaded_but_content_missing",
            "ats_detail_page_loaded_but_content_missing",
            "detail_page_loaded_but_planner_exhausted",
        }:
            return "detail_page_loaded_but_content_missing"
        if reason:
            return reason
        duplicate_skips = int(metrics.get("duplicate_skips", 0) or 0)
        records_written = int(metrics.get("records_written", 0) or 0)
        validated_captures = int(metrics.get("validated_captures", 0) or 0)
        if duplicate_skips and not records_written and not validated_captures:
            return "duplicate_only_no_new_records"
        if bool(metrics.get("auth_surface_detected")) or bool(metrics.get("auth_blocked")):
            return str(metrics.get("auth_block_reason") or "source_auth_required")
        if bool(metrics.get("provider_unavailable_detected")) and str(
            metrics.get("provider_unavailable_recovery_outcome") or ""
        ).strip() != "recovered_target":
            return "source_temporarily_unavailable"
        if str(metrics.get("post_route_ats_pivot_reason") or "").strip():
            return "ats_target_recovery_failed"
        stop_reason = str(metrics.get("listing_discovery_stop_reason") or "").strip()
        discovered_total = int(metrics.get("listing_urls_discovered_total", 0) or metrics.get("listing_urls_discovered", 0) or 0)
        search_attempted = bool(metrics.get("discovery_search_queries"))
        if int(metrics.get("listing_urls_skipped_relevance", 0) or 0) and stop_reason in {
            "budget_exhausted",
            "source_exhausted",
            "relevance_stagnation_navigation",
            "underperforming_surface_stagnated",
        }:
            return "no_relevant_listing_candidates"
        if search_attempted and stop_reason in {
            "budget_exhausted",
            "source_exhausted",
            "relevance_stagnation_navigation",
            "underperforming_surface_stagnated",
        } and not discovered_total:
            return "routed_search_exhausted_no_relevant_jobs"
        if stop_reason in {
            "budget_exhausted",
            "source_exhausted",
            "relevance_stagnation_navigation",
            "underperforming_surface_stagnated",
        } and not discovered_total:
            return "no_jobs_visible_on_surface"
        if str(metrics.get("routing_handoff_result") or "").strip() in {"navigated", "same_surface_unlock"}:
            return "routed_surface_no_usable_targets"
        if stop_reason in {"budget_exhausted", "source_exhausted", "relevance_stagnation_navigation"}:
            return "source_exhausted_no_candidates"
        planner_stop_reason = str(metrics.get("planner_stop_reason") or "").strip()
        if planner_stop_reason:
            return planner_stop_reason
        if str(packet.get("packet_type") or "") == "career_page":
            return "missing_capture"
        return "source_exhausted_no_candidates"

    def _packet_result_class(self, packet: Dict[str, Any]) -> str:
        metrics = dict(packet.get("metrics") or {})
        status = str(packet.get("status") or "").strip()
        records_written = int(metrics.get("records_written", 0) or 0)
        validated_captures = int(metrics.get("validated_captures", len(packet.get("captures") or [])) or 0)
        duplicate_skips = int(metrics.get("duplicate_skips", 0) or 0)
        blocked_reason = str(packet.get("reason") or "").strip()
        if records_written > 0:
            return "completed_with_records"
        if duplicate_skips > 0 and validated_captures == 0:
            return "duplicate_only"
        if status == "blocked":
            if blocked_reason == "duplicate_only_no_new_records":
                return "duplicate_only"
            return "blocked_runtime_or_logic"
        return "completed_no_new_records"

    def _finalize_packet_result(self, packet_result: Dict[str, Any]) -> Dict[str, Any]:
        metrics = packet_result.setdefault("metrics", {})
        if not isinstance(metrics, dict):
            metrics = {}
            packet_result["metrics"] = metrics
        if str(packet_result.get("status") or "") == "blocked" and not str(packet_result.get("reason") or "").strip():
            packet_result["reason"] = self._synthesize_blocked_reason(packet_result, metrics, "")
        if str(packet_result.get("reason") or "").strip() == "duplicate_only_no_new_records":
            packet_result["status"] = "completed"
        git_sha = str(metrics.get("git_sha") or _current_app_git_sha())
        result_class = self._packet_result_class(packet_result)
        metrics["git_sha"] = git_sha
        metrics["packet_result_class"] = result_class
        packet_result["app_version"] = APP_VERSION
        packet_result["git_sha"] = git_sha
        packet_result["result_class"] = result_class
        return packet_result

    def _classify_filter_action(
        self,
        decision: DiscoveryNavigationDecision,
        target: str,
        metrics: Dict[str, Any],
    ) -> tuple[str, str]:
        rendered_target = _normalize_text(target)
        if not rendered_target:
            return "", ""
        normalized_target = rendered_target.casefold()
        if decision.action == "click_category_link":
            for group in metrics.get("discovery_visible_filter_groups", []) or []:
                if not isinstance(group, dict):
                    continue
                values = [_normalize_text(item).casefold() for item in group.get("values") or [] if _normalize_text(item)]
                if normalized_target in values:
                    return str(group.get("type") or ""), rendered_target
        if decision.action == "use_search_field":
            location_country = str(self._location_exclude_onsite_outside or "").strip().upper()
            query_type = ""
            if location_country and location_country.casefold() in normalized_target:
                query_type = "location"
            elif self._location_filter_target_matches_profile(rendered_target):
                query_type = "location"
            elif any(_normalize_text(hint).casefold() in normalized_target for hint in self._profile_function_hints()):
                query_type = "job_function"
            if query_type:
                return query_type, rendered_target
        return "", ""

    def _blocked_backend_failure_result(
        self,
        packet: Dict[str, Any],
        primary_backend: str,
        final_backend: str,
        attempts: int,
        reason: str,
        fallback_skipped_reason: str = "",
        *,
        mcp_contention_retry_count: int = 0,
        mcp_cooldown_started: bool = False,
        mcp_cooldown_bypassed_primary: bool = False,
        browserless_promoted_early: bool = False,
        browserless_runtime_unhealthy_count: int = 0,
        playwright_mcp_runtime_unhealthy_count: int = 0,
    ) -> Dict[str, Any]:
        metrics = _empty_metrics()
        metrics["browser_backend"] = final_backend
        metrics["browser_backend_primary"] = primary_backend
        metrics["browser_backend_final"] = final_backend
        metrics["browser_backend_fallback_used"] = final_backend != primary_backend
        metrics["browser_backend_fallback_attempts"] = max(0, attempts - 1)
        metrics["browser_backend_fallback_reason"] = reason
        metrics["browser_backend_fallback_skipped_reason"] = fallback_skipped_reason
        metrics["mcp_contention_retry_attempted"] = mcp_contention_retry_count > 0
        metrics["mcp_contention_retry_count"] = mcp_contention_retry_count
        metrics["mcp_cooldown_started"] = mcp_cooldown_started
        metrics["mcp_cooldown_bypassed_primary"] = mcp_cooldown_bypassed_primary
        metrics["browserless_promoted_early"] = browserless_promoted_early
        metrics["browserless_runtime_unhealthy_count"] = browserless_runtime_unhealthy_count
        metrics["playwright_mcp_runtime_unhealthy_count"] = playwright_mcp_runtime_unhealthy_count
        return {
            "packet_id": packet.get("packet_id"),
            "packet_type": packet.get("packet_type"),
            "target_url": packet.get("target_url"),
            "status": "blocked",
            "reason": reason,
            "captures": [],
            "metrics": metrics,
        }

    def _packet_runtime_quarantine_enabled(self, packet: Dict[str, Any]) -> bool:
        return str(packet.get("packet_type") or "") == "career_page"

    def _process_packet_with_fallback(self, packet: Dict[str, Any], runtimes: Dict[str, BrowserRuntime]) -> Dict[str, Any]:
        primary_backend = self._primary_backend_for_packet(packet)
        fallback_backend = self._alternate_backend(primary_backend)
        max_fallback_attempts = int(self.browser_config.get("max_backend_fallback_attempts", 2) or 0)
        use_fallback = bool(
            self.browser_config.get("browserless_fallback_enabled", False) or self.browser_config.get("mcp_fallback_enabled", False)
        )
        mcp_cooldown_bypassed_primary = False
        if primary_backend == "playwright_mcp" and self._mcp_cooldown_packets_remaining > 0:
            self._mcp_cooldown_packets_remaining = max(0, self._mcp_cooldown_packets_remaining - 1)
            mcp_cooldown_bypassed_primary = True
            primary_backend = "browserless_v2"
            fallback_backend = "playwright_mcp"
            self._log_progress(
                f"mcp_cooldown_bypassed_primary remaining_packets={self._mcp_cooldown_packets_remaining}",
                packet=packet,
                backend=primary_backend,
            )
        # Search packets (linkedin_query, indeed_query) require the authenticated
        # Browserless session; MCP cannot replicate session state for these types.
        fallback_skipped_reason = ""
        if _is_search_packet(packet) and fallback_backend == "playwright_mcp":
            use_fallback = False
            fallback_skipped_reason = "search_packet_browserless_only"
            self._log_progress(
                "linkedin_auth_fallback_skipped reason=search_packet_browserless_only",
                packet=packet,
                backend=primary_backend,
            )
        attempts: List[str] = [primary_backend]
        if use_fallback and fallback_backend != primary_backend:
            attempts.extend([fallback_backend] * max_fallback_attempts)
        failure_reason = ""
        browserless_refresh_pending = False
        mcp_stage_timeout_seen = False
        mcp_contention_retry_count = 0
        mcp_cooldown_started = False
        browserless_promoted_early = False
        browserless_runtime_unhealthy_count = 0
        playwright_mcp_runtime_unhealthy_count = 0
        browserless_quarantined = False
        playwright_mcp_quarantined = False
        quarantine_enabled = self._packet_runtime_quarantine_enabled(packet)
        self._log_progress(
            f"starting packet target={str(packet.get('target_url') or '')[:200]} primary={primary_backend} fallback={fallback_backend if use_fallback else 'disabled'}",
            packet=packet,
            backend=primary_backend,
        )
        index = 0
        while index < len(attempts):
            if quarantine_enabled and browserless_quarantined and playwright_mcp_quarantined:
                return self._blocked_backend_failure_result(
                    packet,
                    primary_backend,
                    primary_backend,
                    index + 1,
                    "browser_runtime_exhausted",
                    fallback_skipped_reason,
                    mcp_contention_retry_count=mcp_contention_retry_count,
                    mcp_cooldown_started=mcp_cooldown_started,
                    mcp_cooldown_bypassed_primary=mcp_cooldown_bypassed_primary,
                    browserless_promoted_early=browserless_promoted_early,
                    browserless_runtime_unhealthy_count=browserless_runtime_unhealthy_count,
                    playwright_mcp_runtime_unhealthy_count=playwright_mcp_runtime_unhealthy_count,
                )
            backend = attempts[index]
            if quarantine_enabled and backend == "browserless_v2" and browserless_quarantined:
                self._log_progress("browserless_runtime_quarantined_skip", packet=packet, backend=backend)
                index += 1
                continue
            if quarantine_enabled and backend == "playwright_mcp" and playwright_mcp_quarantined:
                self._log_progress("playwright_mcp_runtime_quarantined_skip", packet=packet, backend=backend)
                index += 1
                continue
            fallback_retry = index if backend != primary_backend else 0
            is_browserless_refresh = browserless_refresh_pending and backend == "browserless_v2"
            if is_browserless_refresh:
                browserless_refresh_pending = False
            runtime: BrowserRuntime | None = None
            should_close_runtime = False
            extra_runtimes_to_close: List[BrowserRuntime] = []
            try:
                if is_browserless_refresh:
                    self._log_progress(
                        f"browserless_refresh_retry_started attempt={index + 1}",
                        packet=packet,
                        backend=backend,
                    )
                self._log_progress(
                    f"attempt={index + 1} runtime_start fallback_retry={fallback_retry}",
                    packet=packet,
                    backend=backend,
                )
                runtime, should_close_runtime = self._acquire_runtime(runtimes, backend, prefer_cached=index == 0)
                # For career_page packets on first attempt, pre-resolve the MCP
                # runtime for hybrid detail extraction (Browserless searches,
                # MCP extracts individual job URLs).
                detail_runtime: BrowserRuntime | None = None
                detail_backend_name_resolved = ""
                if (
                    backend == "browserless_v2"
                    and str(packet.get("packet_type") or "") == "career_page"
                    and self._career_page_hybrid_enabled()
                ):
                    if mcp_stage_timeout_seen:
                        self._log_progress(
                            "career_page_hybrid_mcp_skipped reason=stage_timeout_evicted",
                            packet=packet,
                            backend=backend,
                        )
                    else:
                        try:
                            detail_runtime, detail_should_close = self._acquire_runtime(
                                runtimes,
                                "playwright_mcp",
                                prefer_cached=True,
                            )
                            if detail_should_close:
                                extra_runtimes_to_close.append(detail_runtime)
                            detail_backend_name_resolved = "playwright_mcp"
                        except Exception as exc:
                            self._log_progress(
                                f"career_page_hybrid_mcp_unavailable reason={str(exc)[:180]} falling_back_to_browserless_only",
                                packet=packet, backend=backend,
                            )
                result = self.process_packet(
                    runtime, packet,
                    backend_name=backend,
                    primary_backend=primary_backend,
                    fallback_retry=fallback_retry,
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name_resolved,
                )
                result_metrics = dict(result.get("metrics") or {})
                result_metrics["browser_backend_primary"] = primary_backend
                result_metrics["browser_backend_final"] = backend
                result_metrics["browser_backend_fallback_used"] = backend != primary_backend
                result_metrics["browser_backend_fallback_attempts"] = max(0, index)
                result_metrics["browser_backend_fallback_skipped_reason"] = fallback_skipped_reason
                result_metrics["mcp_contention_retry_attempted"] = mcp_contention_retry_count > 0
                result_metrics["mcp_contention_retry_count"] = mcp_contention_retry_count
                result_metrics["mcp_cooldown_started"] = mcp_cooldown_started
                result_metrics["mcp_cooldown_bypassed_primary"] = mcp_cooldown_bypassed_primary
                result_metrics["browserless_promoted_early"] = browserless_promoted_early
                result_metrics["browserless_runtime_unhealthy_count"] = browserless_runtime_unhealthy_count
                result_metrics["playwright_mcp_runtime_unhealthy_count"] = playwright_mcp_runtime_unhealthy_count
                if failure_reason and not result_metrics.get("browser_backend_fallback_reason"):
                    result_metrics["browser_backend_fallback_reason"] = failure_reason
                result["metrics"] = result_metrics
                fallback_reason_from_result = ""
                if use_fallback and index < len(attempts) - 1:
                    fallback_reason_from_result = self._fallback_reason_for_result(
                        packet,
                        result,
                        backend=backend,
                        primary_backend=primary_backend,
                    )
                if fallback_reason_from_result:
                    failure_reason = fallback_reason_from_result
                    result_metrics["browser_backend_fallback_reason"] = fallback_reason_from_result
                    self._log_progress(
                        f"attempt={index + 1} escalating_to_fallback reason={fallback_reason_from_result[:180]}",
                        packet=packet,
                        backend=backend,
                    )
                    index += 1
                    continue
                if is_browserless_refresh:
                    self._log_progress(
                        f"browserless_refresh_retry_succeeded status={result.get('status')}",
                        packet=packet,
                        backend=backend,
                    )
                self._log_progress(
                    f"attempt={index + 1} completed status={result.get('status')} captures={len(result.get('captures') or [])} reason={str(result.get('reason') or '')[:180]}",
                    packet=packet,
                    backend=backend,
                )
                return result
            except Exception as exc:
                self._log_progress(
                    f"attempt={index + 1} backend_failure={str(exc)[:220]}",
                    packet=packet,
                    backend=backend,
                )
                contention_failure = backend == "playwright_mcp" and self._is_playwright_mcp_contention_failure(exc)
                browserless_runtime_closed = backend == "browserless_v2" and _is_browserless_runtime_closed(exc)
                if browserless_runtime_closed:
                    browserless_runtime_unhealthy_count += 1
                if contention_failure:
                    playwright_mcp_runtime_unhealthy_count += 1
                if self._is_playwright_mcp_stage_timeout(exc):
                    mcp_stage_timeout_seen = True
                    cached_mcp_runtime = runtimes.get("playwright_mcp")
                    reboot_succeeded = False
                    if backend == "playwright_mcp" and runtime is not None and cached_mcp_runtime is runtime:
                        reboot = getattr(runtime, "reboot", None)
                        if callable(reboot):
                            try:
                                reboot()
                                reboot_succeeded = True
                                self._log_progress(
                                    "playwright_mcp_runtime_rebooted reason=stage_timeout",
                                    packet=packet,
                                    backend=backend,
                                )
                            except Exception as reboot_exc:
                                self._log_progress(
                                    f"playwright_mcp_runtime_reboot_failed reason={str(reboot_exc)[:180]}",
                                    packet=packet,
                                    backend=backend,
                                )
                    if not reboot_succeeded and runtime is not None and backend == "playwright_mcp":
                        if cached_mcp_runtime is runtime:
                            runtimes.pop("playwright_mcp", None)
                        self._log_progress(
                            "playwright_mcp_runtime_closing_detached reason=stage_timeout",
                            packet=packet,
                            backend=backend,
                        )
                        self._close_runtime_detached(runtime, label="playwright_mcp-stage-timeout-current")
                        should_close_runtime = False
                    if not reboot_succeeded and "playwright_mcp" in runtimes:
                        self._evict_cached_runtime(
                            runtimes,
                            "playwright_mcp",
                            packet=packet,
                            reason=str(exc),
                        )
                if contention_failure and mcp_contention_retry_count == 0:
                    mcp_contention_retry_count = 1
                    reboot = getattr(runtime, "reboot", None) if runtime is not None else None
                    if callable(reboot):
                        try:
                            reboot()
                            self._log_progress(
                                "playwright_mcp_runtime_rebooted reason=contention_retry",
                                packet=packet,
                                backend=backend,
                            )
                        except Exception as reboot_exc:
                            self._log_progress(
                                f"playwright_mcp_runtime_reboot_failed reason={str(reboot_exc)[:180]}",
                                packet=packet,
                                backend=backend,
                            )
                    attempts = attempts[: index + 1] + ["playwright_mcp"] + attempts[index + 1 :]
                    failure_reason = "mcp_contention_retry"
                    self._log_progress(
                        f"mcp_contention_retry reason={str(exc)[:180]}",
                        packet=packet,
                        backend=backend,
                    )
                    index += 1
                    continue
                if contention_failure and not mcp_cooldown_started:
                    self._mcp_cooldown_packets_remaining = max(self._mcp_cooldown_packets_remaining, MCP_COOLDOWN_PACKET_COUNT)
                    mcp_cooldown_started = True
                    browserless_promoted_early = True
                    self._log_progress(
                        f"mcp_cooldown_started packets={MCP_COOLDOWN_PACKET_COUNT} reason={str(exc)[:180]}",
                        packet=packet,
                        backend=backend,
                    )
                    self._log_progress(
                        f"browserless_promoted_early reason={str(exc)[:180]}",
                        packet=packet,
                        backend=backend,
                    )
                if quarantine_enabled and contention_failure and playwright_mcp_runtime_unhealthy_count >= 2:
                    playwright_mcp_quarantined = True
                    self._log_progress(
                        f"playwright_mcp_runtime_quarantined reason={str(exc)[:180]} count={playwright_mcp_runtime_unhealthy_count}",
                        packet=packet,
                        backend=backend,
                    )
                # If the Browserless cached runtime was closed externally on the
                # first attempt, evict it and insert a fresh-Browserless retry
                # before any other fallback.
                if backend == "browserless_v2" and index == 0 and browserless_runtime_closed:
                    old_rt = runtimes.pop("browserless_v2", None)
                    if old_rt is not None:
                        try:
                            old_rt.close()
                        except Exception:
                            pass
                    # Insert a fresh Browserless attempt after the current slot
                    attempts = attempts[:index + 1] + ["browserless_v2"] + attempts[index + 1:]
                    browserless_refresh_pending = True
                    self._log_progress(
                        "browserless_cached_runtime_evicted refresh_retry_inserted",
                        packet=packet,
                        backend=backend,
                    )
                    failure_reason = str(exc)
                    index += 1
                    continue
                if backend == "browserless_v2" and index > 0 and attempts[index - 1] == "browserless_v2":
                    # This was the refresh retry — log outcome
                    self._log_progress(
                        f"browserless_refresh_retry_failed reason={str(exc)[:180]}",
                        packet=packet,
                        backend=backend,
                    )
                if quarantine_enabled and browserless_runtime_closed and browserless_runtime_unhealthy_count >= 2:
                    browserless_quarantined = True
                    self._log_progress(
                        f"browserless_runtime_quarantined reason={str(exc)[:180]} count={browserless_runtime_unhealthy_count}",
                        packet=packet,
                        backend=backend,
                    )
                if quarantine_enabled and browserless_quarantined and playwright_mcp_quarantined:
                    failure_reason = "browser_runtime_exhausted"
                    return self._blocked_backend_failure_result(
                        packet,
                        primary_backend,
                        backend,
                        index + 1,
                        failure_reason,
                        fallback_skipped_reason,
                        mcp_contention_retry_count=mcp_contention_retry_count,
                        mcp_cooldown_started=mcp_cooldown_started,
                        mcp_cooldown_bypassed_primary=mcp_cooldown_bypassed_primary,
                        browserless_promoted_early=browserless_promoted_early,
                        browserless_runtime_unhealthy_count=browserless_runtime_unhealthy_count,
                        playwright_mcp_runtime_unhealthy_count=playwright_mcp_runtime_unhealthy_count,
                    )
                if not self._is_browser_backend_failure(exc) or index == len(attempts) - 1:
                    failure_reason = str(exc)
                    return self._blocked_backend_failure_result(
                        packet,
                        primary_backend,
                        backend,
                        index + 1,
                        failure_reason,
                        fallback_skipped_reason,
                        mcp_contention_retry_count=mcp_contention_retry_count,
                        mcp_cooldown_started=mcp_cooldown_started,
                        mcp_cooldown_bypassed_primary=mcp_cooldown_bypassed_primary,
                        browserless_promoted_early=browserless_promoted_early,
                        browserless_runtime_unhealthy_count=browserless_runtime_unhealthy_count,
                        playwright_mcp_runtime_unhealthy_count=playwright_mcp_runtime_unhealthy_count,
                    )
                failure_reason = str(exc)
                index += 1
                continue
            finally:
                if should_close_runtime and runtime is not None:
                    try:
                        runtime.close()
                    except Exception:
                        pass
                for extra_runtime in extra_runtimes_to_close:
                    try:
                        extra_runtime.close()
                    except Exception:
                        pass
            index += 1

    def _linkedin_session_required(self, packet: Dict[str, Any], url: str) -> bool:
        if not is_linkedin_url(url):
            return False
        if str(self.browser_config.get("auth_mode") or "") != "persistent_profile":
            return False
        return bool(self.browser_config.get("linkedin_session_required", False))

    def _record_auth_metrics(self, metrics: Dict[str, Any], auth_status: Dict[str, Any]) -> None:
        if not auth_status:
            return
        metrics["auth_required"] = bool(auth_status.get("auth_required"))
        metrics["auth_detected"] = bool(auth_status.get("auth_detected"))
        metrics["auth_blocked"] = bool(auth_status.get("auth_blocked"))
        metrics["auth_block_reason"] = str(auth_status.get("auth_block_reason") or "")

    def _record_bot_detection_metrics(self, metrics: Dict[str, Any], detection: Dict[str, Any]) -> None:
        if not detection:
            return
        metrics["bot_detection_detected"] = bool(detection.get("detected"))
        metrics["bot_detection_reason"] = str(detection.get("reason") or "")
        metrics["bot_detection_signals"] = list(detection.get("signals") or [])

    def _run_backend_stage_with_timeout(
        self,
        func: Any,
        *,
        backend_name: str,
        stage_name: str,
        timeout_seconds: int,
        packet: Dict[str, Any],
    ) -> Any:
        if backend_name != "playwright_mcp":
            return func()

        result: Dict[str, Any] = {}
        error: Dict[str, BaseException] = {}
        done = threading.Event()
        stage_run_id = self._register_stage_run()

        def target() -> None:
            self._progress_stage_context.stage_run_id = stage_run_id
            try:
                result["value"] = func()
            except BaseException as exc:
                error["value"] = exc
            finally:
                self._clear_stage_run(stage_run_id)
                self._progress_stage_context.stage_run_id = ""
                done.set()

        worker = threading.Thread(
            target=target,
            name=f"curator-stage-{stage_name}",
            daemon=True,
        )
        worker.start()
        if not done.wait(timeout_seconds):
            self._expire_stage_run(stage_run_id)
            raise BrowserBackendError(
                f"playwright_mcp_stage_timeout stage={stage_name} timeout_seconds={timeout_seconds}"
            )
        if "value" in error:
            raise error["value"]
        return result.get("value")

    def _is_playwright_mcp_stage_timeout(self, exc: Exception) -> bool:
        return "playwright_mcp_stage_timeout" in str(exc or "")

    def _close_runtime_detached(self, runtime: BrowserRuntime, *, label: str) -> None:
        def target() -> None:
            try:
                runtime.close()
            except Exception:
                return None

        threading.Thread(
            target=target,
            name=f"curator-close-{label}",
            daemon=True,
        ).start()

    def _evict_cached_runtime(
        self,
        runtimes: Dict[str, BrowserRuntime],
        backend: str,
        *,
        packet: Dict[str, Any],
        reason: str,
    ) -> None:
        runtime = runtimes.pop(backend, None)
        if runtime is None:
            return
        self._log_progress(
            f"{backend}_runtime_evicted reason={reason[:180]} manual_cleanup_hint=kill_local_playwright_mcp_client_if_visible",
            packet=packet,
            backend=backend,
        )
        self._close_runtime_detached(runtime, label=f"{backend}-evicted")

    def _check_bot_detection(self, page: BrowserSession) -> Dict[str, Any]:
        return bot_detection_probe(page)

    def _check_linkedin_session(self, page: BrowserSession, packet: Dict[str, Any], url: str) -> Dict[str, Any]:
        auth_required = self._linkedin_session_required(packet, url)
        if not auth_required:
            return {
                "auth_required": False,
                "auth_detected": False,
                "auth_blocked": False,
                "auth_block_reason": "",
            }
        probe = linkedin_session_probe(page)
        return {
            "auth_required": True,
            "auth_detected": bool(probe.get("auth_detected")),
            "auth_blocked": bool(probe.get("auth_blocked")),
                "auth_block_reason": str(probe.get("auth_block_reason") or ""),
        }

    def _recover_public_careers_outbound_ats_target(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        """Run one bounded public-hub ATS recovery [outbound ATS scan] when visible jobs exist but no usable ATS path is exposed."""

        evidence = self._public_hub_visible_listing_evidence(page, packet, metrics=metrics)
        visible_candidates = self._visible_listing_items(page, packet, metrics=metrics, max_urls=12)
        signature = self._effective_surface_signature(page, metrics=metrics)
        has_job_container = bool(signature.get("has_job_container"))
        meaningful_link_count = int(signature.get("meaningful_link_count", 0) or 0)
        visible_link_count = int(signature.get("visible_link_count", 0) or 0)
        if not has_job_container and meaningful_link_count < 5 and visible_link_count < 8:
            return None
        metrics["public_hub_dom_ats_scan_attempted"] = True
        dom_targets = self._surface_outbound_ats_targets(page, metrics=metrics, scoped=True, limit=200)
        if not dom_targets:
            dom_targets = self._surface_outbound_ats_targets(page, metrics=metrics, scoped=False, limit=200)
        if dom_targets:
            recovered_url = str(dom_targets[0] or "")
            metrics["public_hub_dom_ats_scan_outcome"] = "direct_visible_ats_target"
            self._log_progress(
                f"public_hub_dom_ats_scan url={recovered_url[:220]} visible_links={visible_link_count} has_job_container={'true' if has_job_container else 'false'}",
                packet=packet,
                backend=backend_name,
            )
            return self._apply_recovered_board_target(
                page,
                packet,
                recovered_url,
                metrics=metrics,
                backend_name=backend_name,
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
            )
        metrics["public_hub_dom_ats_scan_outcome"] = "no_target"
        if self._discovered_ats_targets(page):
            return None
        metrics["visible_job_cards_without_urls"] = max(
            int(metrics.get("visible_job_cards_without_urls", 0) or 0),
            max(visible_link_count, int(evidence.get("visible_job_anchor_count", 0) or 0)),
        )
        if visible_candidates or bool(evidence.get("strong_visible_listing_evidence")):
            return None
        metrics["public_careers_outbound_ats_scan_attempted"] = True
        recovered_url = self._recover_board_target_via_search(
            page,
            packet,
            metrics=metrics,
            backend_name=backend_name,
            prefer_employer_queries=True,
        )
        if not recovered_url:
            metrics["public_careers_outbound_ats_scan_outcome"] = "no_trusted_target"
            return None
        metrics["public_careers_outbound_ats_scan_outcome"] = "recovered_target"
        self._log_progress(
            f"public_careers_outbound_ats_scan url={recovered_url[:220]} visible_links={visible_link_count} has_job_container={'true' if has_job_container else 'false'}",
            packet=packet,
            backend=backend_name,
        )
        return self._apply_recovered_board_target(
            page,
            packet,
            recovered_url,
            metrics=metrics,
            backend_name=backend_name,
            detail_runtime=detail_runtime,
            detail_backend_name=detail_backend_name,
        )

    def _maybe_trigger_evidence_contradiction_planner_gate(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
    ) -> bool:
        """Escalate once to the discovery planner [contradiction gate] only when visible job evidence strongly contradicts zero-hit results."""

        if str(packet.get("packet_type") or "") != "career_page":
            return False
        if bool(metrics.get("discovery_planner_attempted")) or bool(metrics.get("_force_discovery_planner")):
            return False
        if self._has_recovered_ats_target(metrics):
            return False
        visible_job_anchor_count = int(metrics.get("public_hub_visible_job_anchor_count", 0) or 0)
        discovered_total = int(metrics.get("listing_urls_discovered_total", 0) or metrics.get("listing_urls_discovered", 0) or 0)
        deterministic_attempt_made = any(
            (
                bool(metrics.get("public_hub_dom_ats_scan_attempted")),
                bool(metrics.get("public_hub_scoped_search_used")),
                bool(metrics.get("routed_surface_preflight_action")),
                bool(metrics.get("zero_candidate_route_recovery_attempted")),
            )
        )
        if visible_job_anchor_count < 5 or discovered_total > 1 or not deterministic_attempt_made:
            return False
        evidence = self._public_hub_visible_listing_evidence(page, packet, metrics=metrics)
        if not bool(evidence.get("strong_visible_listing_evidence")):
            return False
        metrics["evidence_contradiction_planner_gate_triggered"] = True
        metrics["career_page_early_planner_escalation"] = True
        metrics["career_page_early_planner_reason"] = "visible_listing_evidence_contradicts_zero_hit_result"
        metrics["routed_surface_escalated_to_discovery_planner"] = True
        metrics["routed_surface_escalation_reason"] = str(metrics.get("career_page_early_planner_reason") or "")
        metrics["routed_surface_planner_eligible"] = True
        metrics["routed_surface_planner_trigger"] = str(metrics.get("career_page_early_planner_reason") or "")
        metrics["_force_discovery_planner"] = True
        self._log_progress(
            (
                "evidence_contradiction_planner_gate "
                f"visible_job_anchors={visible_job_anchor_count} "
                f"listing_urls_discovered={discovered_total}"
            ),
            packet=packet,
            backend="discovery_planner",
        )
        return True

    def _prepare_career_page_surface(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        self._log_progress("prepare_surface_stage=waf_probe", packet=packet, backend=backend_name)
        waf_status = self._career_page_waf_status(page)
        self._record_bot_detection_metrics(metrics, waf_status)
        if waf_status.get("detected"):
            metrics["blocked_recovery_trigger"] = "early_waf_detection"
            recovered_url = self._recover_board_target_via_search(page, packet, metrics=metrics, backend_name=backend_name)
            if not recovered_url:
                self._log_progress("career_page_prepare_surface_done outcome=blocked_waf", packet=packet, backend=backend_name)
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet.get("packet_type"),
                    "target_url": str(packet.get("target_url") or ""),
                    "status": "blocked",
                    "reason": str(waf_status.get("reason") or "blocked_waf_unrecoverable"),
                    "captures": [],
                    "metrics": metrics,
                }
            self._log_progress(
                f"board_recovery_selected url={recovered_url[:220]} trigger=early_waf_detection",
                packet=packet,
                backend=backend_name,
            )
            applied = self._apply_recovered_board_target(
                page,
                packet,
                recovered_url,
                metrics=metrics,
                backend_name=backend_name,
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
            )
            if applied is not None:
                self._log_progress("career_page_prepare_surface_done outcome=recovered_waf_target", packet=packet, backend=backend_name)
                return applied

        self._log_progress("prepare_surface_stage=ats_discovery", packet=packet, backend=backend_name)
        detected_surface_result = self._try_detected_surface_api_pivot(
            page,
            packet,
            metrics=metrics,
            detail_runtime=detail_runtime,
            detail_backend_name=detail_backend_name,
        )
        if detected_surface_result is not None:
            self._log_progress("career_page_prepare_surface_done outcome=detected_surface_api_target", packet=packet, backend=backend_name)
            return detected_surface_result
        ats_result = self._try_discovered_ats_target(
            page,
            packet,
            metrics=metrics,
            backend_name=backend_name,
            detail_runtime=detail_runtime,
            detail_backend_name=detail_backend_name,
            recovery_stage="post_route",
        )
        if ats_result is not None:
            self._log_progress("career_page_prepare_surface_done outcome=discovered_ats_target", packet=packet, backend=backend_name)
            return ats_result
        if self._has_recovered_ats_target(metrics):
            self._log_progress("career_page_prepare_surface_done outcome=recovered_ats_target", packet=packet, backend=backend_name)
            return None

        self._log_progress("prepare_surface_stage=landing_surface_check", packet=packet, backend=backend_name)
        if self._looks_like_landing_page_surface(page, packet):
            self._log_progress("prepare_surface_stage=board_entry_routing", packet=packet, backend=backend_name)
            routed = self._route_board_entry_target(page, packet, metrics=metrics, backend_name=backend_name)
            if routed:
                waf_status = self._career_page_waf_status(page)
                self._record_bot_detection_metrics(metrics, waf_status)
                if waf_status.get("detected"):
                    metrics["blocked_recovery_trigger"] = "post_route_waf_detection"
                    recovered_url = self._recover_board_target_via_search(page, packet, metrics=metrics, backend_name=backend_name)
                    if recovered_url:
                        self._log_progress(
                            f"board_recovery_selected url={recovered_url[:220]} trigger=post_route_waf_detection",
                            packet=packet,
                            backend=backend_name,
                        )
                        applied = self._apply_recovered_board_target(
                            page,
                            packet,
                            recovered_url,
                            metrics=metrics,
                            backend_name=backend_name,
                            detail_runtime=detail_runtime,
                            detail_backend_name=detail_backend_name,
                        )
                        if applied is not None:
                            self._log_progress("career_page_prepare_surface_done outcome=post_route_recovery", packet=packet, backend=backend_name)
                            return applied
                post_route_result = self._post_routing_surface_recovery(
                    page,
                    packet,
                    metrics=metrics,
                    backend_name=backend_name,
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name,
                )
                if post_route_result is not None:
                    self._log_progress("career_page_prepare_surface_done outcome=post_route_ats_target", packet=packet, backend=backend_name)
                    return post_route_result
                if self._has_recovered_ats_target(metrics):
                    self._log_progress("career_page_prepare_surface_done outcome=post_route_ats_target", packet=packet, backend=backend_name)
                    return None
                auth_surface = self._auth_surface_status(page)
                self._record_auth_surface_metrics(metrics, auth_surface)
                if auth_surface:
                    self._log_progress(
                        f"auth_surface_detected reason={str(auth_surface.get('reason') or 'source_auth_required')[:180]} url={str(auth_surface.get('url') or '')[:180]}",
                        packet=packet,
                        backend=backend_name,
                    )
                    return {
                        "packet_id": packet.get("packet_id"),
                        "packet_type": packet.get("packet_type"),
                        "target_url": str(page.current_url() or packet.get("target_url") or ""),
                        "status": "blocked",
                        "reason": "source_auth_required",
                        "captures": [],
                        "metrics": metrics,
                    }
                if bool(metrics.get("routing_surface_changed")):
                    self._log_progress(
                        "career_page_prepare_surface_done outcome=routed_surface_ready",
                        packet=packet,
                        backend=backend_name,
                    )
                    return None

        self._log_progress("prepare_surface_stage=html_ats_scan", packet=packet, backend=backend_name)
        for target in self._extract_ats_targets_from_html(self._page_html_text(page)):
            platform = _ats_platform_from_url(target)
            if not platform:
                continue
            api_jobs = self._try_ats_api_fetch_for_target(target, platform, packet, metrics=metrics)
            if api_jobs is not None:
                pivot_reason = "workday_session_api_target" if platform == "Workday" else f"{platform.casefold()}_api_target"
                result = self._process_api_job_results(
                    api_jobs,
                    dict(
                        packet,
                        target_url=target,
                        ats_platform=platform,
                        recovered_ats_target=target,
                        recovered_ats_platform=platform,
                        post_route_ats_pivot_reason=pivot_reason,
                    ),
                    backend_name="ats_api",
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name,
                    seed_metrics=metrics,
                )
                self._log_progress("career_page_prepare_surface_done outcome=html_ats_target", packet=packet, backend=backend_name)
                return result
            if platform == "Workday":
                page.navigate(target)
                reason = self._workday_recovery_guard(page, packet, metrics=metrics, backend_name=backend_name)
                if reason:
                    self._log_progress("career_page_prepare_surface_done outcome=workday_guard_blocked", packet=packet, backend=backend_name)
                    return {
                        "packet_id": packet.get("packet_id"),
                        "packet_type": packet.get("packet_type"),
                        "target_url": target,
                        "status": "blocked",
                        "reason": reason,
                        "captures": [],
                        "metrics": metrics,
                    }
                self._set_recovered_ats_target(
                    metrics,
                    target=target,
                    platform="Workday",
                    pivot_reason="workday_target",
                )
                metrics["discovery_collection_mode"] = "routed_surface"
                return None
        public_outbound_result = self._recover_public_careers_outbound_ats_target(
            page,
            packet,
            metrics=metrics,
            backend_name=backend_name,
            detail_runtime=detail_runtime,
            detail_backend_name=detail_backend_name,
        )
        if public_outbound_result is not None:
            self._log_progress(
                "career_page_prepare_surface_done outcome=public_careers_outbound_ats_target",
                packet=packet,
                backend=backend_name,
            )
            return public_outbound_result
        if self._has_recovered_ats_target(metrics):
            self._log_progress(
                "career_page_prepare_surface_done outcome=public_careers_outbound_ats_target",
                packet=packet,
                backend=backend_name,
            )
            return None
        self._log_progress("career_page_prepare_surface_done outcome=noop", packet=packet, backend=backend_name)
        return None

    def process_packet(
        self,
        browser: BrowserRuntime,
        packet: Dict[str, Any],
        *,
        backend_name: str = "",
        primary_backend: str = "",
        fallback_retry: int = 0,
        detail_runtime: "BrowserRuntime | None" = None,
        detail_backend_name: str = "",
    ) -> Dict[str, Any]:
        packet_started = time.monotonic()
        packet_metrics = _empty_metrics()
        packet_metrics["browser_backend"] = backend_name
        packet_metrics["browser_backend_primary"] = primary_backend or backend_name
        packet_metrics["browser_backend_final"] = backend_name
        packet_metrics["browser_backend_fallback_used"] = fallback_retry > 0
        packet_metrics["browser_backend_fallback_attempts"] = fallback_retry
        packet_type = str(packet.get("packet_type") or "")
        target_url = _clean_url_target(packet.get("target_url"))
        packet = dict(packet, target_url=target_url)
        if not target_url:
            packet_metrics["wall_seconds"] = round(time.monotonic() - packet_started, 2)
            packet_metrics["peak_memory_mb"] = _current_peak_memory_mb()
            return {
                "packet_id": packet.get("packet_id"),
                "packet_type": packet_type,
                "target_url": target_url,
                "status": "blocked",
                "reason": "missing_target_url",
                "captures": [],
                "metrics": packet_metrics,
            }

        packet_ats_platform = str(packet.get("ats_platform") or packet.get("_ats_platform") or "").strip()

        # --- API-first path for explicitly identified ATS packets only ---
        if packet_type == "career_page" and self._ats_api_enabled() and packet_ats_platform in {"Greenhouse", "Lever", "Ashby", "Workday"}:
            api_jobs = self._try_ats_api_fetch(packet, metrics=packet_metrics)
            if api_jobs is not None:
                return self._process_api_job_results(
                    api_jobs, packet,
                    backend_name="ats_api",
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name,
                    seed_metrics=packet_metrics,
                )
            self._log_progress(
                "ats_api_unavailable falling_back_to_browser",
                packet=packet, backend=backend_name,
            )

        page = browser.new_page()
        try:
            self._log_progress(
                f"navigate target={target_url[:200]} fallback_retry={fallback_retry}",
                packet=packet,
                backend=backend_name,
            )
            page.navigate(target_url)
            page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            current_url = page.current_url()
            page_title = _clean_page_title(page.title())
            self._log_progress(
                f"page_loaded current={current_url[:200]} title={page_title[:120]}",
                packet=packet,
                backend=backend_name,
            )
            if backend_name == "playwright_mcp" and self._is_playwright_mcp_poisoned_surface(current_url, page_title):
                self._log_progress(
                    f"backend_poisoned_detected current={current_url[:120]} title={page_title[:120]} action=reboot_runtime",
                    packet=packet,
                    backend=backend_name,
                )
                reboot = getattr(browser, "reboot", None)
                if callable(reboot):
                    try:
                        reboot()
                        self._log_progress(
                            "playwright_mcp_runtime_rebooted reason=poisoned_page",
                            packet=packet,
                            backend=backend_name,
                        )
                    except Exception as reboot_exc:
                        self._log_progress(
                            f"playwright_mcp_runtime_reboot_failed reason={str(reboot_exc)[:180]}",
                            packet=packet,
                            backend=backend_name,
                        )
                raise BrowserBackendError("playwright_mcp_poisoned_state")
            auth_status = self._check_linkedin_session(page, packet, target_url)
            self._record_auth_metrics(packet_metrics, auth_status)
            if auth_status.get("auth_blocked"):
                self._log_progress(
                    f"auth_blocked reason={str(auth_status.get('auth_block_reason') or 'linkedin_session_missing')[:180]}",
                    packet=packet,
                    backend=backend_name,
                )
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet_type,
                    "target_url": target_url,
                    "status": "blocked",
                    "reason": str(auth_status.get("auth_block_reason") or "linkedin_session_missing"),
                    "captures": [],
                    "metrics": packet_metrics,
                }
            bot_status = self._check_bot_detection(page)
            self._record_bot_detection_metrics(packet_metrics, bot_status)
            if bot_status.get("detected") and packet_type != "career_page":
                self._log_progress(
                    f"bot_detection reason={str(bot_status.get('reason') or 'bot_detection_blocked')[:180]} signals={','.join(bot_status.get('signals') or [])[:180]}",
                    packet=packet,
                    backend=backend_name,
                )
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet_type,
                    "target_url": target_url,
                    "status": "blocked",
                    "reason": str(bot_status.get("reason") or "bot_detection_blocked"),
                    "captures": [],
                    "metrics": packet_metrics,
                }
            provider_unavailable = self._provider_unavailable_status(page)
            self._record_provider_unavailable_metrics(packet_metrics, provider_unavailable)
            if packet_type == "career_page" and provider_unavailable:
                self._log_progress(
                    f"provider_unavailable reason={str(provider_unavailable.get('reason') or 'source_temporarily_unavailable')[:180]} url={str(provider_unavailable.get('url') or '')[:180]}",
                    packet=packet,
                    backend=backend_name,
                )
                recovery_result = self._recover_provider_unavailable_career_page(
                    page,
                    packet,
                    metrics=packet_metrics,
                    backend_name=backend_name,
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name,
                )
                if str(packet_metrics.get("provider_unavailable_recovery_outcome") or "") == "recovered_target":
                    if recovery_result is not None:
                        return recovery_result
                else:
                    return {
                        "packet_id": packet.get("packet_id"),
                        "packet_type": packet_type,
                        "target_url": target_url,
                        "status": "blocked",
                        "reason": "source_temporarily_unavailable",
                        "captures": [],
                        "metrics": packet_metrics,
                    }
            auth_surface = self._auth_surface_status(page)
            self._record_auth_surface_metrics(packet_metrics, auth_surface)
            if packet_type == "career_page" and auth_surface:
                self._log_progress(
                    f"auth_surface_detected reason={str(auth_surface.get('reason') or 'source_auth_required')[:180]} url={str(auth_surface.get('url') or '')[:180]}",
                    packet=packet,
                    backend=backend_name,
                )
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet_type,
                    "target_url": target_url,
                    "status": "blocked",
                    "reason": "source_auth_required",
                    "captures": [],
                    "metrics": packet_metrics,
                }
            if packet_type == "career_page":
                self._log_progress("career_page_prepare_surface_start", packet=packet, backend=backend_name)
                prepared_result = self._run_backend_stage_with_timeout(
                    lambda: self._prepare_career_page_surface(
                        page,
                        packet,
                        metrics=packet_metrics,
                        backend_name=backend_name,
                        detail_runtime=detail_runtime,
                        detail_backend_name=detail_backend_name,
                    ),
                    backend_name=backend_name,
                    stage_name="career_page_prepare_surface",
                    timeout_seconds=local_curator_facade_attr(
                        "MCP_CAREER_PAGE_PREP_STAGE_TIMEOUT_SECONDS",
                        MCP_CAREER_PAGE_PREP_STAGE_TIMEOUT_SECONDS,
                    ),
                    packet=packet,
                )
                if prepared_result is not None:
                    return prepared_result
            listing_limit = int(packet.get("max_listing_candidates", self.scraper_config.get("max_jobs_per_source", 10)) or 0)
            stop_after_first_valid_capture = bool(packet.get("stop_after_first_valid_capture", False))
            if packet_type == "manual_url":
                self._log_progress("extract_current_page", packet=packet, backend=backend_name)
                capture, blocked_reason = self._extract_from_current_page(
                    page,
                    packet,
                    metrics=packet_metrics,
                    backend_name=backend_name,
                    fallback_retry=fallback_retry,
                )
                captures = [capture_to_payload(capture)] if capture else []
                final_blocked_reason = "" if captures else self._synthesize_blocked_reason(packet, packet_metrics, str(blocked_reason or ""))
                if final_blocked_reason:
                    self._record_terminal_manual_validation_evidence(
                        page,
                        packet,
                        packet_metrics,
                        blocked_reason=final_blocked_reason,
                    )
                    self._capture_final_terminal_debug_artifacts_if_enabled(
                        page,
                        packet,
                        packet_metrics,
                        blocked_reason=final_blocked_reason,
                    )
                status = self._final_packet_status(captures, final_blocked_reason)
                result = {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet_type,
                    "target_url": target_url,
                    "status": status,
                    "captures": captures,
                    "metrics": packet_metrics,
                }
                if final_blocked_reason:
                    result["reason"] = final_blocked_reason
                self._log_progress(
                    f"manual_url_result status={status} title={str((captures[0] if captures else {}).get('title') or '')[:120]} blocked_reason={final_blocked_reason[:180]}",
                    packet=packet,
                    backend=backend_name,
                )
                return result
            if (
                packet_type == "career_page"
                and not self._routed_surface_should_use_listing_discovery(page, packet, packet_metrics)
                and not _is_listing_board_url(page.current_url())
                and self._current_surface_detail_like(page, packet)
            ):
                self._log_progress("career_page_extract_current_page", packet=packet, backend=backend_name)
                current_capture, current_blocked_reason = self._run_backend_stage_with_timeout(
                    lambda: self._extract_from_current_page(
                        page,
                        packet,
                        metrics=packet_metrics,
                        backend_name=backend_name,
                        fallback_retry=fallback_retry,
                    ),
                    backend_name=backend_name,
                    stage_name="career_page_extract_current_page",
                    timeout_seconds=local_curator_facade_attr(
                        "MCP_CAREER_PAGE_EXTRACT_STAGE_TIMEOUT_SECONDS",
                        MCP_CAREER_PAGE_EXTRACT_STAGE_TIMEOUT_SECONDS,
                    ),
                    packet=packet,
                )
                if current_capture:
                    result = {
                        "packet_id": packet.get("packet_id"),
                        "packet_type": packet_type,
                        "target_url": target_url,
                        "status": "completed",
                        "captures": [capture_to_payload(current_capture)],
                        "metrics": packet_metrics,
                    }
                    self._log_progress(
                        f"career_page_current_page_result status=completed title={current_capture.title[:120]}",
                        packet=packet,
                        backend=backend_name,
                    )
                    return result
                if current_blocked_reason:
                    self._log_progress(
                        f"career_page_current_page_blocked reason={current_blocked_reason[:180]}",
                        packet=packet,
                        backend=backend_name,
                    )
                    planner_blocked_result = self._resume_planner_blocked_career_page(
                        page,
                        browser,
                        packet,
                        blocked_reason=current_blocked_reason,
                        metrics=packet_metrics,
                        backend_name=backend_name,
                        detail_runtime=detail_runtime,
                        detail_backend_name=detail_backend_name,
                        fallback_retry=fallback_retry,
                        listing_limit=listing_limit,
                        stop_after_first_valid_capture=stop_after_first_valid_capture,
                    )
                    if planner_blocked_result is not None:
                        return planner_blocked_result

            if packet_type in {"linkedin_query", "indeed_query"}:
                packet_metrics["search_packet_type"] = packet_type
            if packet_type == "career_page":
                listing_rounds_result = self._process_career_page_listing_rounds(
                    page,
                    browser,
                    packet,
                    packet_metrics,
                    backend_name=backend_name,
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name,
                    fallback_retry=fallback_retry,
                    listing_limit=listing_limit,
                    stop_after_first_valid_capture=stop_after_first_valid_capture,
                )
                if len(listing_rounds_result) >= 3:
                    captures, blocked_reason, ats_result = listing_rounds_result
                else:
                    captures, blocked_reason = listing_rounds_result
                    ats_result = None
                if ats_result is not None:
                    return ats_result
                if not captures:
                    planner_blocked_result = self._resume_planner_blocked_career_page(
                        page,
                        browser,
                        packet,
                        blocked_reason=blocked_reason,
                        metrics=packet_metrics,
                        backend_name=backend_name,
                        detail_runtime=detail_runtime,
                        detail_backend_name=detail_backend_name,
                        fallback_retry=fallback_retry,
                        listing_limit=listing_limit,
                        stop_after_first_valid_capture=stop_after_first_valid_capture,
                    )
                    if planner_blocked_result is not None:
                        return planner_blocked_result
            else:
                listing_candidates = self._collect_listing_candidates(
                    page,
                    packet,
                    backend_name=backend_name,
                    metrics=packet_metrics,
                )
                packet_metrics["listing_urls_discovered"] = len(listing_candidates)
                packet_metrics["listing_urls_discovered_total"] = len(listing_candidates)
                self._log_progress(
                    f"listing_urls_discovered={len(listing_candidates)}",
                    packet=packet,
                    backend=backend_name,
                )
                captures, blocked_reason, _, ats_result = self._process_listing_candidates(
                    listing_candidates[:listing_limit],
                    browser=browser,
                    packet=packet,
                    metrics=packet_metrics,
                    backend_name=backend_name,
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name,
                    fallback_retry=fallback_retry,
                    stop_after_first_valid_capture=stop_after_first_valid_capture,
                    start_index=1,
                )
                if ats_result is not None:
                    return ats_result
            final_blocked_reason = "" if captures else self._synthesize_blocked_reason(packet, packet_metrics, blocked_reason)
            if final_blocked_reason:
                self._record_terminal_manual_validation_evidence(
                    page,
                    packet,
                    packet_metrics,
                    blocked_reason=final_blocked_reason,
                )
                self._capture_final_terminal_debug_artifacts_if_enabled(
                    page,
                    packet,
                    packet_metrics,
                    blocked_reason=final_blocked_reason,
                )
            status = self._final_packet_status(captures, final_blocked_reason)
            result = {
                "packet_id": packet.get("packet_id"),
                "packet_type": packet_type,
                "target_url": target_url,
                "status": status,
                "captures": captures,
                "metrics": packet_metrics,
            }
            if final_blocked_reason:
                result["reason"] = final_blocked_reason
            self._log_progress(
                f"search_result status={status} captures={len(captures)} blocked_reason={final_blocked_reason[:180]}",
                packet=packet,
                backend=backend_name,
            )
            return result
        finally:
            packet_metrics["wall_seconds"] = round(time.monotonic() - packet_started, 2)
            packet_metrics["peak_memory_mb"] = _current_peak_memory_mb()
            page.close()

    def _collect_listing_urls(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> List[str]:
        return [candidate.href for candidate in self._collect_listing_candidates(page, packet, metrics=metrics)]

    def _process_career_page_listing_rounds(
        self,
        page: BrowserSession,
        browser: BrowserRuntime,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
        fallback_retry: int,
        listing_limit: int,
        stop_after_first_valid_capture: bool,
    ) -> tuple[List[Dict[str, Any]], str, Dict[str, Any] | None]:
        captures: List[Dict[str, Any]] = []
        blocked_reason = ""
        initial_budget = max(1, listing_limit or int(self.scraper_config.get("max_jobs_per_source", 10) or 10))
        max_rounds = (
            self.career_page_extended_discovery_rounds if self.career_page_extended_discovery_enabled else 1
        )
        step = max(self.career_page_extended_discovery_step, initial_budget)
        metrics["listing_candidate_budget_initial"] = initial_budget
        metrics["listing_candidate_budget_final"] = initial_budget
        raw_seen_urls: set[str] = set()
        seen_listing_identities: set[str] = set()
        discovered_total = 0
        next_index = 1
        stop_reason = "source_exhausted"

        for round_index in range(1, max_rounds + 1):
            round_budget = initial_budget + ((round_index - 1) * step)
            metrics["listing_discovery_rounds"] = round_index
            metrics["listing_candidate_budget_final"] = round_budget
            if round_index > 1:
                metrics["listing_discovery_expanded"] = True
                self._log_progress(
                    f"listing_discovery_expand round={round_index} budget={round_budget} seen={len(raw_seen_urls)} kept={len(captures)}",
                    packet=packet,
                    backend=backend_name,
                )
            new_candidates, round_stop_reason, round_collection_mode = self._collect_career_page_listing_candidates(
                page,
                packet,
                metrics=metrics,
                target_total=round_budget,
                raw_seen_urls=raw_seen_urls,
                seen_listing_identities=seen_listing_identities,
                backend_name=backend_name,
            )
            discovered_total = self._record_listing_discovery_totals(
                discovered_total,
                raw_seen_urls=raw_seen_urls,
                metrics=metrics,
                packet=packet,
                backend_name=backend_name,
                newly_discovered=len(new_candidates),
            )
            if new_candidates:
                self._log_progress(
                    f"listing_discovery_collect mode={round_collection_mode} new_candidates={len(new_candidates)}",
                    packet=packet,
                    backend=backend_name,
                )
            if not new_candidates and round_index == 1 and round_stop_reason == "source_exhausted":
                navigation_context = self._build_discovery_navigation_context(
                    page,
                    packet,
                    metrics=metrics,
                    raw_seen_urls=raw_seen_urls,
                    discovery_round=round_index,
                    budget_target=round_budget,
                    action_budget_remaining=max(
                        0,
                        self.career_page_extended_discovery_navigation_step_cap
                        - int(metrics.get("discovery_planner_steps", 0) or 0),
                    ),
                )
                if not (
                    navigation_context.search_inputs
                    or navigation_context.visible_links
                    or navigation_context.visible_buttons
                ):
                    stop_reason = "source_exhausted"
                    break
            direct_link_ats_result = self._try_direct_job_link_ats_pivot(
                new_candidates,
                packet,
                metrics=metrics,
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
            )
            if direct_link_ats_result is not None:
                return captures, blocked_reason, direct_link_ats_result
            round_captures, round_blocked_reason, relevant_kept, ats_result = self._process_listing_candidates(
                new_candidates,
                browser=browser,
                packet=packet,
                metrics=metrics,
                backend_name=backend_name,
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
                fallback_retry=fallback_retry,
                stop_after_first_valid_capture=stop_after_first_valid_capture,
                start_index=next_index,
            )
            if ats_result is not None:
                return captures + round_captures, blocked_reason or round_blocked_reason, ats_result
            next_index += len(new_candidates)
            captures.extend(round_captures)
            if round_blocked_reason and not blocked_reason:
                blocked_reason = round_blocked_reason
            if captures or relevant_kept > 0:
                stop_reason = "relevant_candidates_found"
                break
            self._maybe_trigger_evidence_contradiction_planner_gate(
                page,
                packet,
                metrics=metrics,
            )
            navigation_attempted = False
            if round_index < max_rounds and not blocked_reason:
                while True:
                    action_result = self._perform_underperforming_discovery_action(
                        page,
                        packet,
                        metrics=metrics,
                        raw_seen_urls=raw_seen_urls,
                        backend_name=backend_name,
                        discovery_round=round_index,
                        budget_target=round_budget,
                    )
                    if not action_result.attempted:
                        break
                    navigation_attempted = True
                    if action_result.outcome == "stop":
                        stop_reason = "source_exhausted"
                        break
                    if action_result.outcome != "effective":
                        if self._underperforming_surface_stagnated(
                            page,
                            packet,
                            metrics=metrics,
                            raw_seen_urls=raw_seen_urls,
                            discovery_round=round_index,
                            budget_target=round_budget,
                        ):
                            stop_reason = "underperforming_surface_stagnated"
                            self._log_progress(
                                "listing_discovery_stop reason=underperforming_surface_stagnated",
                                packet=packet,
                                backend=backend_name,
                            )
                            break
                        if self._should_early_stop_underperforming_routed_surface(
                            packet,
                            metrics=metrics,
                            action_result=action_result,
                        ):
                            stop_reason = "relevance_stagnation_navigation"
                            break
                        if max(
                            0,
                            self.career_page_extended_discovery_navigation_step_cap
                            - int(metrics.get("discovery_planner_steps", 0) or 0),
                        ) <= 0:
                            stop_reason = "relevance_stagnation_navigation"
                            break
                        continue
                    followup_target_total = max(round_budget, discovered_total + step)
                    followup_candidates, followup_stop_reason, followup_collection_mode = self._collect_career_page_listing_candidates(
                        page,
                        packet,
                        metrics=metrics,
                        target_total=followup_target_total,
                        raw_seen_urls=raw_seen_urls,
                        seen_listing_identities=seen_listing_identities,
                        backend_name=backend_name,
                    )
                    discovered_total = self._record_listing_discovery_totals(
                        discovered_total,
                        raw_seen_urls=raw_seen_urls,
                        metrics=metrics,
                        packet=packet,
                        backend_name=backend_name,
                        newly_discovered=len(followup_candidates),
                    )
                    if followup_candidates:
                        self._log_progress(
                            f"listing_discovery_collect mode={followup_collection_mode} new_candidates={len(followup_candidates)}",
                            packet=packet,
                            backend=backend_name,
                        )
                    if followup_candidates:
                        followup_captures, followup_blocked_reason, followup_relevant_kept, followup_ats_result = self._process_listing_candidates(
                            followup_candidates,
                            browser=browser,
                            packet=packet,
                            metrics=metrics,
                            backend_name=backend_name,
                            detail_runtime=detail_runtime,
                            detail_backend_name=detail_backend_name,
                            fallback_retry=fallback_retry,
                            stop_after_first_valid_capture=stop_after_first_valid_capture,
                            start_index=next_index,
                        )
                        if followup_ats_result is not None:
                            return captures + followup_captures, blocked_reason or followup_blocked_reason, followup_ats_result
                        next_index += len(followup_candidates)
                        captures.extend(followup_captures)
                        if followup_blocked_reason and not blocked_reason:
                            blocked_reason = followup_blocked_reason
                        if captures or followup_relevant_kept > 0:
                            stop_reason = "relevant_candidates_found"
                            break
                    if followup_stop_reason == "source_exhausted":
                        break
                if captures:
                    break
                if navigation_attempted and stop_reason in {"source_exhausted", "relevance_stagnation_navigation"}:
                    break
                if navigation_attempted and not stop_reason:
                    stop_reason = "relevance_stagnation_navigation"
            if round_index >= max_rounds:
                stop_reason = "budget_exhausted"
                break
            if round_stop_reason == "source_exhausted" and not navigation_attempted:
                stop_reason = "source_exhausted"
                break

        metrics["listing_discovery_stop_reason"] = stop_reason
        if (
            not captures
            and not blocked_reason
            and int(metrics.get("listing_urls_skipped_relevance", 0) or 0)
            and stop_reason in {"budget_exhausted", "source_exhausted", "relevance_stagnation_navigation"}
        ):
            blocked_reason = "no_relevant_listing_candidates"
        return captures, blocked_reason, None

    def _record_listing_discovery_totals(
        self,
        discovered_total: int,
        *,
        raw_seen_urls: set[str],
        metrics: Dict[str, Any],
        packet: Dict[str, Any],
        backend_name: str,
        newly_discovered: int,
    ) -> int:
        discovered_total += newly_discovered
        metrics["listing_urls_discovered"] = discovered_total
        metrics["listing_urls_discovered_total"] = discovered_total
        metrics["listing_urls_seen_total"] = len(raw_seen_urls)
        self._log_progress(
            f"listing_urls_discovered={discovered_total}",
            packet=packet,
            backend=backend_name,
        )
        return discovered_total

    def _visible_listing_items(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
        max_urls: int = 12,
    ) -> List[ListingCandidate]:
        return self._filter_listing_items(
            self._current_surface_listing_link_items(
                page,
                packet,
                metrics=metrics,
                scoped=True,
                limit=max(max_urls * 5, 60),
            ),
            packet,
            metrics=metrics,
            max_urls=max_urls,
            seen_urls=None,
            seen_identities=None,
        )

    def _listing_candidate_identity(self, item: Dict[str, Any]) -> str:
        href = str(item.get("href") or "").strip()
        text = _normalize_text(item.get("title") or item.get("text"))
        location = _normalize_text(item.get("location"))
        req_id = _normalize_text(item.get("req_id") or item.get("external_id"))
        department = _normalize_text(item.get("department") or item.get("team"))
        metadata = "::".join(part for part in (text, location, req_id, department) if part)
        if href and metadata:
            return f"{href}::{metadata}"
        if href:
            return href
        return metadata

    def _filter_listing_items(
        self,
        items: Iterable[Dict[str, Any]],
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None,
        max_urls: int,
        seen_urls: set[str] | None,
        seen_identities: set[str] | None = None,
    ) -> List[ListingCandidate]:
        target_url = str(packet.get("target_url") or "")
        filtered: List[ListingCandidate] = []
        raw_seen = seen_urls if seen_urls is not None else set()
        identity_seen = seen_identities if seen_identities is not None else set()
        for item in items:
            href = str(item.get("href") or "")
            text = str(item.get("text") or "")
            if not href:
                continue
            identity = self._listing_candidate_identity(item)
            if identity in identity_seen:
                continue
            identity_seen.add(identity)
            raw_seen.add(href)
            rejection_reason = self._listing_url_rejection_reason(target_url, href, text, packet)
            if rejection_reason:
                if metrics is not None:
                    metrics["listing_urls_filtered"] = int(metrics.get("listing_urls_filtered", 0) or 0) + 1
                    reason_counts = dict(metrics.get("listing_filter_reason_counts") or {})
                    reason_counts[rejection_reason] = int(reason_counts.get(rejection_reason, 0) or 0) + 1
                    metrics["listing_filter_reason_counts"] = reason_counts
                continue
            filtered.append(ListingCandidate(href=href, text=text, identity=identity))
            if len(filtered) >= max_urls:
                break
        return filtered

    def _capture_discovery_surface_fingerprint(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
    ) -> DiscoverySurfaceFingerprint:
        controls = self._career_page_navigation_controls(page)
        visible_candidates = self._visible_listing_items(page, packet, max_urls=12)
        return DiscoverySurfaceFingerprint(
            current_url=page.current_url(),
            page_title=_clean_page_title(page.title()),
            candidate_titles=[_normalize_text(item.text)[:160] for item in visible_candidates if _normalize_text(item.text)],
            candidate_hrefs=[str(item.href)[:240] for item in visible_candidates if str(item.href)],
            visible_buttons=[str(item)[:120] for item in list(controls.get("buttons") or [])],
            search_inputs=[str(item)[:120] for item in list(controls.get("search_inputs") or [])],
        )

    def _discovery_surface_change(
        self,
        before: DiscoverySurfaceFingerprint,
        after: DiscoverySurfaceFingerprint,
    ) -> tuple[bool, float]:
        before_titles = [item for item in before.candidate_titles if item]
        after_titles = [item for item in after.candidate_titles if item]
        before_set = set(before_titles)
        after_set = set(after_titles)
        if not before_set and not after_set:
            title_overlap = 1.0
        else:
            denom = max(len(before_set), len(after_set), 1)
            title_overlap = len(before_set & after_set) / denom
        changed = (
            before.current_url != after.current_url
            or before.page_title != after.page_title
            or before.candidate_hrefs != after.candidate_hrefs
            or title_overlap < DISCOVERY_SURFACE_OVERLAP_THRESHOLD
            or before.visible_buttons != after.visible_buttons
            or before.search_inputs != after.search_inputs
        )
        return changed, title_overlap

    def _run_discovery_preflight(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
    ) -> DiscoveryNavigationContext:
        metrics["discovery_preflight_cycles"] = int(metrics.get("discovery_preflight_cycles", 0) or 0) + 1
        prior_context = self._build_discovery_navigation_context(
            page,
            packet,
            metrics=metrics,
            raw_seen_urls=set(),
            discovery_round=int(metrics.get("listing_discovery_rounds", 0) or 0),
            budget_target=int(metrics.get("listing_candidate_budget_final", 0) or 0),
            action_budget_remaining=max(
                0,
                self.career_page_extended_discovery_navigation_step_cap
                - int(metrics.get("discovery_planner_steps", 0) or 0),
            ),
        )
        reveal_clicks = 0
        scrolls = 0
        current_context = prior_context
        for _ in range(DEFAULT_DISCOVERY_PREFLIGHT_STEP_CAP):
            metrics["discovery_preflight_steps"] = int(metrics.get("discovery_preflight_steps", 0) or 0) + 1
            clicked = page.click_first_visible(
                CAREER_PAGE_PREFLIGHT_REVEAL_SELECTORS,
                int(self.scraper_config.get("dom_stability_timeout_ms", 1500)),
            )
            if clicked:
                reveal_clicks += 1
                metrics["discovery_preflight_reveal_clicks"] = int(metrics.get("discovery_preflight_reveal_clicks", 0) or 0) + 1
            else:
                scrolls += 1
                metrics["discovery_preflight_scrolls"] = int(metrics.get("discovery_preflight_scrolls", 0) or 0) + 1
                page.run_code_text(
                    f"""async (page) => {{
                        await page.evaluate(() => {{
                            window.scrollBy(0, Math.floor(window.innerHeight * {DEFAULT_DISCOVERY_PREFLIGHT_SCROLL_RATIO}));
                        }});
                        return "scrolled";
                    }}"""
                )
            page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            current_context = self._build_discovery_navigation_context(
                page,
                packet,
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=int(metrics.get("listing_discovery_rounds", 0) or 0),
                budget_target=int(metrics.get("listing_candidate_budget_final", 0) or 0),
                action_budget_remaining=max(
                    0,
                    self.career_page_extended_discovery_navigation_step_cap
                    - int(metrics.get("discovery_planner_steps", 0) or 0),
                ),
            )
            if (
                current_context.visible_buttons != prior_context.visible_buttons
                or current_context.search_inputs != prior_context.search_inputs
                or current_context.visible_links != prior_context.visible_links
            ):
                metrics["discovery_preflight_replanned"] = True
                break
        self._log_progress(
            f"listing_discovery_preflight steps={int(metrics.get('discovery_preflight_steps', 0) or 0)} reveal_clicks={reveal_clicks} scrolls={scrolls} replanned={bool(metrics.get('discovery_preflight_replanned'))}",
            packet=packet,
            backend=backend_name,
        )
        return current_context

    def _process_listing_candidates(
        self,
        listing_candidates: List[ListingCandidate],
        *,
        browser: BrowserRuntime,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
        fallback_retry: int,
        stop_after_first_valid_capture: bool,
        start_index: int,
    ) -> tuple[List[Dict[str, Any]], str, int, Dict[str, Any] | None]:
        captures: List[Dict[str, Any]] = []
        blocked_reason = ""
        relevant_kept = 0
        for offset, listing_candidate in enumerate(listing_candidates, start=0):
            index = start_index + offset
            relevance_decision = self._record_listing_relevance_decision(
                index,
                listing_candidate,
                packet,
                metrics,
                backend_name=backend_name,
            )
            if relevance_decision.skip_reason:
                continue
            relevant_kept += 1
            ats_result = self._try_first_listing_ats_pivot(
                listing_candidate,
                packet,
                metrics=metrics,
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
            )
            if ats_result is not None:
                return captures, blocked_reason, relevant_kept, ats_result
            capture, detail_blocked_reason = self._attempt_listing_capture(
                listing_candidate,
                index=index,
                browser=browser,
                packet=packet,
                metrics=metrics,
                backend_name=backend_name,
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
                fallback_retry=fallback_retry,
            )
            if capture:
                captures.append(capture_to_payload(capture))
                self._log_progress(
                    f"listing_capture_success index={index} title={capture.title[:120]} company={capture.company[:120]}",
                    packet=packet,
                    backend=backend_name,
                )
                if not metrics["first_valid_capture_index"]:
                    metrics["first_valid_capture_index"] = index
                if str(packet.get("packet_type") or "") in {"linkedin_query", "indeed_query"}:
                    metrics["search_to_detail_success"] = True
                if stop_after_first_valid_capture:
                    break
            elif detail_blocked_reason and not blocked_reason:
                blocked_reason = detail_blocked_reason
                self._log_progress(
                    f"listing_capture_blocked index={index} reason={detail_blocked_reason[:180]}",
                    packet=packet,
                    backend=backend_name,
                )
        return captures, blocked_reason, relevant_kept, None

    def _try_direct_job_link_ats_pivot(
        self,
        listing_candidates: List[ListingCandidate],
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        if str(packet.get("packet_type") or "") != "career_page":
            return None
        if metrics.get("direct_job_link_ats_attempted") or self._has_recovered_ats_target(metrics):
            return None
        metrics["direct_job_link_ats_attempted"] = True
        source_url = _clean_url_target(packet.get("target_url"))
        for listing_candidate in listing_candidates[:5]:
            listing_url = _clean_url_target(listing_candidate.href)
            if not listing_url or listing_url == source_url:
                continue
            detection = self._detect_site_state(
                listing_url,
                allow_probe=False,
                allow_cache=False,
                discovered_urls=[listing_url],
                metrics=metrics,
            )
            route = detection.route
            if not route.matched:
                continue
            metrics["direct_job_link_ats_platform"] = str(route.ats_platform or "")
            if not detection.direct_api_candidate:
                self._refresh_ats_hint_cache(
                    source_url or listing_url,
                    route,
                    evidence_stage="direct_job_link",
                    metrics=metrics,
                    packet=packet,
                    provider_hint=str(detection.frontend_provider or ""),
                    slug_source=str(detection.slug_source or ""),
                    workday_protocol=str(detection.workday_protocol or ""),
                )
                continue
            jobs = self._try_ats_api_fetch_for_route(route, listing_url, packet, metrics=metrics)
            if jobs is None:
                continue
            pivot_reason = (
                "direct_job_link_workday_session_api_target"
                if route.ats_platform == "Workday"
                else f"direct_job_link_{route.ats_platform.casefold()}_api_target"
            )
            metrics["direct_job_link_ats_used"] = True
            self._record_vanity_ats_inference(
                metrics,
                stage="direct_job_link",
                platform=route.ats_platform,
                used=True,
            )
            self._set_recovered_ats_target(
                metrics,
                target=str(route.target_url or listing_url),
                platform=str(route.ats_platform or ""),
                pivot_reason=pivot_reason,
            )
            self._refresh_ats_hint_cache(
                source_url or listing_url,
                route,
                evidence_stage="direct_job_link",
                metrics=metrics,
                packet=packet,
                provider_hint=str(detection.frontend_provider or ""),
                slug_source=str(detection.slug_source or ""),
                workday_protocol=str(detection.workday_protocol or ""),
            )
            self._log_progress(
                f"direct_job_link_ats_pivot_success platform={route.ats_platform} source={listing_url[:220]}",
                packet=packet,
                backend="ats_api",
            )
            return self._process_api_job_results(
                jobs,
                dict(
                    packet,
                    target_url=str(route.target_url or listing_url),
                    ats_platform=str(route.ats_platform or ""),
                    recovered_ats_target=str(route.target_url or listing_url),
                    recovered_ats_platform=str(route.ats_platform or ""),
                    post_route_ats_pivot_reason=pivot_reason,
                ),
                backend_name="ats_api",
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
                seed_metrics=metrics,
            )
        return None
