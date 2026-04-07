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
"""Internal Curator discovery implementation."""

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
from ..ats_router import AtsRouteResult, classify_ats_route, probe_ats_route
from ..ats_cache import cached_route_for_source, lookup_ats_hint, refresh_ats_hint
from ..career_logic import load_machine_l0_rules
from ..curator_context import build_curator_context, write_curator_context, curator_context_path
from ..curator_identity import build_identity
from ..curator_persistence import (
    curator_text_log_path,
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
from ..local_curator_traces import (
    _append_llm_usage_snapshot,
    _llm_runtime_snapshot,
    _llm_usage_snapshot,
    _record_llm_metrics,
)
from .facade import install_local_curator_exports, local_curator_facade_attr


install_local_curator_exports(
    globals(),
    _local_curator_models,
    _local_curator_helpers,
    _local_curator_traces,
)

DISCOVERY_REPLAN_PLANNER_BYPASS_REASONS = {
    "target_rejected_by_policy",
    "known_failed_routing_target",
    "known_visited_routing_target",
}


class LocalCuratorDiscoveryMixin:
    def _curator_text_backend_invoker(self):
        return local_curator_facade_attr("invoke_backend_with_metadata", invoke_backend_with_metadata)

    def _curator_multimodal_backend_invoker(self):
        return local_curator_facade_attr("invoke_multimodal_backend_with_metadata", invoke_multimodal_backend_with_metadata)

    def _routed_surface_restore_reason_before_planner(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
    ) -> str:
        if str(metrics.get("discovery_collection_mode") or "") != "routed_surface":
            return ""
        origin_url = str(metrics.get("routing_origin_url") or packet.get("target_url") or "").strip()
        current_url = str(page.current_url() or "").strip()
        if not origin_url or not current_url or _same_url_without_fragment(origin_url, current_url):
            return ""
        if _likely_job_detail_url(current_url):
            return ""
        title = _clean_page_title(page.title()) if hasattr(page, "title") else ""
        reason = self._listing_url_rejection_reason(origin_url, current_url, title, packet)
        if reason in {
            "disallowed_meta_target",
            "marketing_editorial_page",
            "career_taxonomy_page",
            "external_non_employer_link",
        }:
            return reason
        return ""

    def _try_first_listing_ats_pivot(
        self,
        listing_candidate: ListingCandidate,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        if str(packet.get("packet_type") or "") != "career_page":
            return None
        if metrics.get("first_job_ats_pivot_attempted") or self._has_recovered_ats_target(metrics):
            return None
        listing_url = _clean_url_target(listing_candidate.href)
        source_url = _clean_url_target(packet.get("target_url"))
        if not listing_url or listing_url == source_url:
            return None
        metrics["first_job_ats_pivot_attempted"] = True
        metrics["first_job_ats_pivot_source_url"] = listing_url
        route = self._resolve_ats_route(
            listing_url,
            allow_probe=True,
            allow_cache=False,
            packet=packet,
            metrics=metrics,
        )
        if not route.matched:
            metrics["first_job_ats_pivot_failure_reason"] = "route_unresolved"
            self._record_vanity_ats_inference(
                metrics,
                stage="first_listing_candidate",
                failure_reason="route_unresolved",
            )
            return None
        jobs = self._try_ats_api_fetch_for_target(listing_url, route.ats_platform, packet, metrics=metrics)
        if jobs is None:
            metrics["first_job_ats_pivot_failure_reason"] = "ats_fetch_failed"
            metrics["first_job_ats_pivot_platform"] = str(route.ats_platform or "")
            self._record_vanity_ats_inference(
                metrics,
                stage="first_listing_candidate",
                platform=route.ats_platform,
                failure_reason="ats_fetch_failed",
            )
            return None
        pivot_reason = (
            "first_listing_candidate_workday_session_api_target"
            if route.ats_platform == "Workday"
            else f"first_listing_candidate_{route.ats_platform.casefold()}_api_target"
        )
        metrics["first_job_ats_pivot_used"] = True
        metrics["first_job_ats_pivot_platform"] = str(route.ats_platform or "")
        metrics["post_route_ats_pivot_reason"] = pivot_reason
        self._record_vanity_ats_inference(
            metrics,
            stage="first_listing_candidate",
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
            evidence_stage="first_listing_candidate",
            metrics=metrics,
            packet=packet,
            slug_source="route",
        )
        self._log_progress(
            f"first_job_ats_pivot_success platform={route.ats_platform} source={listing_url[:220]}",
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

    def _record_listing_relevance_decision(
        self,
        index: int,
        listing_candidate: ListingCandidate,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        backend_name: str,
    ) -> ListingRelevanceDecision:
        listing_url = listing_candidate.href
        relevance_decision = self._listing_relevance_decision(listing_candidate, packet)
        provenance_entry = {
            "index": index,
            "title": str(listing_candidate.text or ""),
            "url": listing_url,
            "score": float(relevance_decision.score),
            "skip_reason": str(relevance_decision.skip_reason or ""),
            "relevance_reasons": list(relevance_decision.reasons),
            "signal_counts": {str(key): int(value or 0) for key, value in relevance_decision.signal_counts.items()},
            "action": "skip" if relevance_decision.skip_reason else "keep",
        }
        metrics.setdefault("listing_relevance_decisions", [])
        metrics["listing_relevance_decisions"].append(provenance_entry)
        if relevance_decision.skip_reason == "title_excluded_by_profile":
            self._log_progress(
                (
                    f"listing_relevance_profile_exclude index={index} "
                    f"hard_excludes={int(relevance_decision.signal_counts.get('hard_exclude_matches', 0) or 0)} "
                    f"title={listing_candidate.text[:160]}"
                ),
                packet=packet,
                backend=backend_name,
            )
        if "title_seniority_ignored_without_include_support" in relevance_decision.reasons:
            self._log_progress(
                (
                    f"listing_relevance_seniority_ignored index={index} "
                    f"ignored_matches={int(relevance_decision.signal_counts.get('ignored_seniority_matches', 0) or 0)} "
                    f"title={listing_candidate.text[:160]}"
                ),
                packet=packet,
                backend=backend_name,
            )
        if int(relevance_decision.signal_counts.get("ambiguous_token_matches_ignored", 0) or 0) > 0:
            self._log_progress(
                (
                    f"listing_relevance_ambiguous_support_ignored index={index} "
                    f"ignored_tokens={int(relevance_decision.signal_counts.get('ambiguous_token_matches_ignored', 0) or 0)} "
                    f"title={listing_candidate.text[:160]}"
                ),
                packet=packet,
                backend=backend_name,
            )
        if relevance_decision.skip_reason:
            metrics["listing_urls_skipped_relevance"] = int(metrics.get("listing_urls_skipped_relevance", 0) or 0) + 1
            relevance_counts = dict(metrics.get("listing_relevance_reason_counts") or {})
            relevance_counts[relevance_decision.skip_reason] = int(relevance_counts.get(relevance_decision.skip_reason, 0) or 0) + 1
            metrics["listing_relevance_reason_counts"] = relevance_counts
            self._log_progress(
                (
                    f"listing_relevance_skip index={index} reason={relevance_decision.skip_reason} "
                    f"score={relevance_decision.score:.1f} reasons={','.join(relevance_decision.reasons)[:200]} "
                    f"title={listing_candidate.text[:160]}"
                ),
                packet=packet,
                backend=backend_name,
            )
            return relevance_decision
        self._log_progress(
            (
                f"listing_relevance_keep index={index} score={relevance_decision.score:.1f} "
                f"reasons={','.join(relevance_decision.reasons)[:200]} title={listing_candidate.text[:160]}"
            ),
            packet=packet,
            backend=backend_name,
        )
        return relevance_decision

    def _attempt_listing_capture(
        self,
        listing_candidate: ListingCandidate,
        *,
        index: int,
        browser: BrowserRuntime,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
        fallback_retry: int,
    ) -> tuple[ScrapedJobCapture | None, str | None]:
        listing_url = listing_candidate.href
        metrics["listing_urls_attempted"] = int(metrics.get("listing_urls_attempted", 0) or 0) + 1
        self._log_progress(
            f"listing_attempt index={index} url={listing_url[:200]} title={listing_candidate.text[:120]}",
            packet=packet,
            backend=backend_name,
        )
        capture: ScrapedJobCapture | None = None
        detail_blocked_reason: str | None = None
        is_hybrid = detail_runtime is not None and str(packet.get("packet_type") or "") == "career_page"

        if listing_url.startswith("peoplesoft-action://"):
            action_runtime = detail_runtime if detail_runtime is not None else browser
            return self._capture_peoplesoft_listing_action(
                listing_candidate,
                packet=packet,
                metrics=metrics,
                backend_name=detail_backend_name or backend_name,
                runtime=action_runtime,
                fallback_retry=fallback_retry,
            )

        if is_hybrid:
            mcp_page = detail_runtime.new_page()  # type: ignore[union-attr]
            try:
                mcp_page.navigate(listing_url)
                mcp_page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                capture, detail_blocked_reason = self._extract_from_current_page(
                    mcp_page,
                    packet,
                    fallback_url=listing_url,
                    metrics=metrics,
                    backend_name=detail_backend_name or "playwright_mcp",
                    fallback_retry=fallback_retry,
                )
                if capture:
                    metrics["career_page_hybrid_extraction_used"] = True
            except Exception as mcp_exc:
                self._log_progress(
                    f"hybrid_mcp_failed index={index} reason={str(mcp_exc)[:180]} falling_back_to_browserless",
                    packet=packet,
                    backend=backend_name,
                )
                capture = None
                detail_blocked_reason = None
            finally:
                mcp_page.close()

        if capture is None:
            detail_page = browser.new_page()
            try:
                detail_page.navigate(listing_url)
                detail_page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                detail_auth_status = self._check_linkedin_session(detail_page, packet, listing_url)
                self._record_auth_metrics(metrics, detail_auth_status)
                if detail_auth_status.get("auth_blocked"):
                    reason = str(detail_auth_status.get("auth_block_reason") or "linkedin_session_missing")
                    self._log_progress(
                        f"listing_auth_blocked index={index} reason={reason[:180]}",
                        packet=packet,
                        backend=backend_name,
                    )
                    return None, reason
                detail_bot_status = self._check_bot_detection(detail_page)
                self._record_bot_detection_metrics(metrics, detail_bot_status)
                if detail_bot_status.get("detected"):
                    reason = str(detail_bot_status.get("reason") or "bot_detection_blocked")
                    self._log_progress(
                        f"listing_bot_blocked index={index} reason={reason[:180]}",
                        packet=packet,
                        backend=backend_name,
                    )
                    return None, reason
                capture, detail_blocked_reason = self._extract_from_current_page(
                    detail_page,
                    packet,
                    fallback_url=listing_url,
                    metrics=metrics,
                    backend_name=backend_name,
                    fallback_retry=fallback_retry,
                )
            finally:
                detail_page.close()
        if "linkedin.com" in listing_url:
            self._linkedin_sleep()
        return capture, detail_blocked_reason

    def _collect_listing_candidates(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        backend_name: str = "",
        metrics: Dict[str, Any] | None = None,
        max_urls_override: int | None = None,
        seen_urls: set[str] | None = None,
        seen_identities: set[str] | None = None,
    ) -> List[ListingCandidate]:
        packet_type = str(packet.get("packet_type") or "")
        target_url = str(packet.get("target_url") or "")
        max_urls = int(
            max_urls_override
            or packet.get("max_listing_candidates", self.scraper_config.get("max_jobs_per_source", 10))
            or 0
        )
        if packet_type in {"linkedin_query", "indeed_query"}:
            return [ListingCandidate(href=url, text="") for url in self._collect_search_listing_urls(page, packet, max_urls)]
        _ = target_url
        if metrics is not None:
            self._ensure_peoplesoft_hcm_provider_metrics(page, metrics=metrics)
            if self._looks_like_peoplesoft_hcm_surface(page, metrics=metrics):
                people_soft_batch = self._collect_peoplesoft_listing_candidates(
                    page,
                    packet,
                    metrics=metrics,
                    max_urls=max_urls,
                    seen_urls=seen_urls,
                    seen_identities=seen_identities,
                )
                if people_soft_batch:
                    return people_soft_batch
        html_fallback_used_before = bool(metrics.get("public_hub_html_listing_fallback_used")) if metrics is not None else False
        items = self._current_surface_listing_link_items(
            page,
            packet,
            metrics=metrics,
            scoped=False,
            limit=max(max_urls * 5, 50),
        )
        if backend_name and metrics is not None:
            self._log_progress(
                (
                    f"smart_link_collection total={len(items)} "
                    f"meaningful={int(metrics.get('effective_surface_meaningful_link_count_last', 0) or 0)} "
                    f"enriched={int(metrics.get('effective_surface_context_enriched_count_last', 0) or 0)} "
                    f"generic={int(metrics.get('effective_surface_generic_label_count_last', 0) or 0)}"
                ),
                packet=packet,
                backend=backend_name,
            )
            if bool(metrics.get("public_hub_html_listing_fallback_used")) and not html_fallback_used_before:
                self._log_progress(
                    (
                        "public_hub_html_listing_fallback "
                        f"candidate_count={int(metrics.get('public_hub_html_job_anchor_count', 0) or 0)}"
                    ),
                    packet=packet,
                    backend=backend_name,
                )
        return self._filter_listing_items(
            items,
            packet,
            metrics=metrics,
            max_urls=max_urls,
            seen_urls=seen_urls,
            seen_identities=seen_identities,
        )

    def _collect_search_scoped_listing_candidates(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
        max_urls_override: int | None = None,
        seen_urls: set[str] | None = None,
        seen_identities: set[str] | None = None,
    ) -> List[ListingCandidate]:
        max_urls = int(
            max_urls_override
            or packet.get("max_listing_candidates", self.scraper_config.get("max_jobs_per_source", 10))
            or 0
        )
        payload = _parse_json_payload(
            page.run_code_text(
                """async (page) => {
                    return JSON.stringify(await page.evaluate(() => {
                        const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                        const isVisible = (node) => {
                            if (!node) return false;
                            const style = window.getComputedStyle(node);
                            if (!style || style.visibility === 'hidden' || style.display === 'none') return false;
                            const rect = node.getBoundingClientRect();
                            return rect.width > 0 && rect.height > 0;
                        };
                        const findSearchInputs = () => Array.from(document.querySelectorAll('input,textarea,[role="searchbox"],[role="combobox"]'))
                            .filter(node => {
                                if (!isVisible(node)) return false;
                                const meta = [
                                    node.getAttribute('type') || '',
                                    node.getAttribute('placeholder') || '',
                                    node.getAttribute('aria-label') || '',
                                    node.getAttribute('name') || '',
                                    node.getAttribute('id') || '',
                                    node.getAttribute('role') || '',
                                ].join(' ').toLowerCase();
                                return meta.includes('search') || meta.includes('keyword') || meta.includes('filter');
                            });
                        const roots = [];
                        const addRoot = (node) => {
                            if (!node || roots.includes(node) || !isVisible(node)) return;
                            roots.push(node);
                        };
                        for (const input of findSearchInputs()) {
                            addRoot(input.form);
                            let node = input.parentElement;
                            let depth = 0;
                            while (node && depth < 5) {
                                addRoot(node);
                                node = node.parentElement;
                                depth += 1;
                            }
                        }
                        for (const selector of ['main', '[role="main"]', '[role="list"]', '[role="grid"]', 'section']) {
                            for (const node of Array.from(document.querySelectorAll(selector)).slice(0, 5)) {
                                addRoot(node);
                            }
                        }
                        const links = [];
                        const seen = new Set();
                        for (const root of roots) {
                            for (const node of Array.from(root.querySelectorAll('a[href]'))) {
                                if (!isVisible(node)) continue;
                                const href = node.href || node.getAttribute('href') || '';
                                const text = normalize(node.innerText || node.textContent || node.getAttribute('aria-label') || '');
                                if (!href || !text) continue;
                                const key = `${href}::${text}`;
                                if (seen.has(key)) continue;
                                seen.add(key);
                                links.push({ href, text });
                                if (links.length >= 50) break;
                            }
                            if (links.length >= 50) break;
                        }
                        return links;
                    }));
                }"""
            ),
            fallback=[],
        )
        items = payload if isinstance(payload, list) else []
        return self._filter_listing_items(
            items,
            packet,
            metrics=metrics,
            max_urls=max_urls,
            seen_urls=seen_urls,
            seen_identities=seen_identities,
        )

    def _collect_main_scoped_listing_candidates(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None,
        max_urls_override: int,
        seen_urls: set[str],
        seen_identities: set[str],
    ) -> List[ListingCandidate]:
        return self._filter_listing_items(
            self._current_surface_listing_link_items(
                page,
                packet,
                metrics=metrics,
                scoped=True,
                limit=max(max_urls_override * 5, 50),
            ),
            packet,
            metrics=metrics,
            max_urls=max_urls_override,
            seen_urls=seen_urls,
            seen_identities=seen_identities,
        )

    def _collect_routed_surface_listing_candidates(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        max_urls_override: int,
        seen_urls: set[str],
        seen_identities: set[str],
    ) -> tuple[List[ListingCandidate], str]:
        self._ensure_peoplesoft_hcm_provider_metrics(page, metrics=metrics)
        prefer_visible_listing_evidence = self._public_hub_should_prefer_visible_listing_evidence(
            page,
            packet,
            metrics=metrics,
        )
        html_fallback_used_before = bool(metrics.get("public_hub_html_listing_fallback_used"))
        if self._looks_like_peoplesoft_hcm_surface(page, metrics=metrics):
            peoplesoft_batch = self._collect_peoplesoft_listing_candidates(
                page,
                packet,
                metrics=metrics,
                max_urls=max_urls_override,
                seen_urls=seen_urls,
                seen_identities=seen_identities,
            )
            if peoplesoft_batch:
                return peoplesoft_batch, "routed_surface_peoplesoft"
        main_batch = self._collect_main_scoped_listing_candidates(
            page,
            packet,
            metrics=metrics,
            max_urls_override=max_urls_override,
            seen_urls=seen_urls,
            seen_identities=seen_identities,
        )
        if backend_name and bool(metrics.get("public_hub_html_listing_fallback_used")) and not html_fallback_used_before:
            self._log_progress(
                (
                    "public_hub_html_listing_fallback "
                    f"candidate_count={int(metrics.get('public_hub_html_job_anchor_count', 0) or 0)}"
                ),
                packet=packet,
                backend=backend_name,
            )
        if main_batch:
            return main_batch, "routed_surface"
        if not prefer_visible_listing_evidence and list(self._career_page_navigation_controls(page, metrics=metrics).get("search_inputs") or []):
            scoped_search_batch = self._collect_search_scoped_listing_candidates(
                page,
                packet,
                metrics=metrics,
                max_urls_override=max_urls_override,
                seen_urls=seen_urls,
                seen_identities=seen_identities,
            )
            if scoped_search_batch:
                return scoped_search_batch, "routed_surface_search"
        if self._routed_surface_preflight(page, packet, metrics=metrics, backend_name=backend_name):
            if not prefer_visible_listing_evidence and list(self._career_page_navigation_controls(page, metrics=metrics).get("search_inputs") or []):
                scoped_search_batch = self._collect_search_scoped_listing_candidates(
                    page,
                    packet,
                    metrics=metrics,
                    max_urls_override=max_urls_override,
                    seen_urls=seen_urls,
                    seen_identities=seen_identities,
                )
                if scoped_search_batch:
                    return scoped_search_batch, "routed_surface_search"
            main_batch = self._collect_main_scoped_listing_candidates(
                page,
                packet,
                metrics=metrics,
                max_urls_override=max_urls_override,
                seen_urls=seen_urls,
                seen_identities=seen_identities,
            )
            if main_batch:
                return main_batch, "routed_surface"
        if self._listing_surface_like(page, packet):
            fallback_batch = self._collect_listing_candidates(
                page,
                packet,
                backend_name=backend_name,
                metrics=metrics,
                max_urls_override=max_urls_override,
                seen_urls=seen_urls,
                seen_identities=seen_identities,
            )
            if fallback_batch:
                return fallback_batch, "global_fallback"
        return [], "routed_surface"

    def _attempt_zero_candidate_route_recovery(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
    ) -> bool:
        if bool(metrics.get("_zero_candidate_route_recovery_done")):
            return False
        metrics["_zero_candidate_route_recovery_done"] = True
        metrics["zero_candidate_route_recovery_attempted"] = True
        self._ensure_peoplesoft_hcm_provider_metrics(page, metrics=metrics)
        if self._looks_like_peoplesoft_hcm_surface(page, metrics=metrics):
            landing_state = self._peoplesoft_landing_state(page, metrics=metrics)
            self._record_provider_open_results_outcome(metrics, attempted=True, outcome="")
            opened = self._effective_surface_click_text(page, "Search Jobs", metrics=metrics)
            if bool(opened.get("clicked")):
                self._record_provider_open_search_outcome(metrics, used=True, outcome="click_text")
                self._record_provider_open_results_outcome(metrics, attempted=True, outcome="click_text")
                metrics["zero_candidate_route_recovery_used"] = True
                metrics["zero_candidate_route_recovery_outcome"] = "provider_routed_surface"
                metrics["zero_candidate_route_recovery_strategy"] = "provider_open_search_jobs"
                self._log_progress(
                    "zero_candidate_route_recovery action=provider_click target=Search Jobs",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                return True
            opened = self._effective_surface_open_provider_search(page, metrics=metrics)
            if bool(opened.get("clicked")):
                method = str(opened.get("method") or "provider_open_search")
                self._record_provider_open_search_outcome(metrics, used=True, outcome=method)
                self._record_provider_open_results_outcome(metrics, attempted=True, outcome=method)
                metrics["zero_candidate_route_recovery_used"] = True
                metrics["zero_candidate_route_recovery_outcome"] = "provider_routed_surface"
                metrics["zero_candidate_route_recovery_strategy"] = "provider_open_search_jobs"
                self._log_progress(
                    f"zero_candidate_route_recovery action=provider_open_search method={method}",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                return True
            if landing_state:
                self._record_provider_open_search_outcome(metrics, used=False, outcome="landing_state_requires_open_results")
                self._record_provider_open_results_outcome(
                    metrics,
                    attempted=True,
                    outcome="landing_state_requires_open_results",
                )
                return False
            submitted = self._effective_surface_search_submit(page, "", metrics=metrics)
            if bool(submitted.get("submitted")):
                method = str(submitted.get("method") or "submitted")
                self._record_provider_open_search_outcome(metrics, used=True, outcome=method)
                self._record_provider_open_results_outcome(metrics, attempted=True, outcome=method)
                metrics["zero_candidate_route_recovery_used"] = True
                metrics["zero_candidate_route_recovery_outcome"] = "provider_routed_surface"
                metrics["zero_candidate_route_recovery_strategy"] = "provider_search_submit"
                self._log_progress(
                    f"zero_candidate_route_recovery action=provider_search_submit method={method}",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                return True
            self._record_provider_open_search_outcome(metrics, used=False, outcome="not_found")
            self._record_provider_open_results_outcome(metrics, attempted=True, outcome="not_found")
        controls = self._career_page_navigation_controls(page, metrics=metrics)
        candidate_targets: List[str] = []
        visible_buttons = [_normalize_text(item) for item in list(controls.get("buttons") or []) if _normalize_text(item)]
        for phrase in ROUTED_SURFACE_PREFLIGHT_PHRASES:
            match = next((text for text in visible_buttons if phrase in text.casefold()), "")
            if match and match not in candidate_targets:
                candidate_targets.append(match)
        for target in candidate_targets[:3]:
            execution = self._execute_discovery_action(
                page,
                DiscoveryNavigationDecision(
                    action="click_category_link",
                    target=target,
                    reason="zero_candidate_route_recovery",
                    confidence=0.82,
                ),
                packet,
            )
            if execution.get("outcome") == "ok":
                metrics["zero_candidate_route_recovery_used"] = True
                metrics["zero_candidate_route_recovery_outcome"] = "alternate_route"
                metrics["zero_candidate_route_recovery_strategy"] = "click_category_link"
                self._log_progress(
                    f"zero_candidate_route_recovery action=click_category_link target={target[:120]}",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                return True
        if list(controls.get("search_inputs") or []):
            query = next((item for item in self._profile_search_queries(page) if item), "")
            if query:
                execution = self._execute_discovery_action(
                    page,
                    DiscoveryNavigationDecision(
                        action="use_search_field",
                        target=query,
                        reason="zero_candidate_route_recovery",
                        confidence=0.76,
                    ),
                    packet,
                )
                if execution.get("outcome") == "ok":
                    metrics["zero_candidate_route_recovery_used"] = True
                    metrics["zero_candidate_route_recovery_outcome"] = "search_results"
                    metrics["zero_candidate_route_recovery_strategy"] = "use_search_field"
                    self._log_progress(
                        f"zero_candidate_route_recovery action=use_search_field query={query[:120]}",
                        packet=packet,
                        backend=backend_name,
                    )
                    page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                    return True
        recovered_url = self._recover_board_target_via_search(
            page,
            packet,
            metrics=metrics,
            backend_name=backend_name,
        )
        if recovered_url:
            metrics["zero_candidate_route_recovery_used"] = True
            metrics["zero_candidate_route_recovery_outcome"] = "board_recovery"
            metrics["zero_candidate_route_recovery_strategy"] = "search_provider"
            self._log_progress(
                f"zero_candidate_route_recovery action=board_recovery url={recovered_url[:220]}",
                packet=packet,
                backend=backend_name,
            )
            page.navigate(recovered_url)
            page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            return True
        metrics["zero_candidate_route_recovery_outcome"] = "no_recovery"
        return False

    def _collect_career_page_listing_candidates(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        target_total: int,
        raw_seen_urls: set[str],
        seen_listing_identities: set[str],
        backend_name: str,
    ) -> tuple[List[ListingCandidate], str, str]:
        discovered_before = int(metrics.get("listing_urls_discovered_total", 0) or 0)
        collection_mode_used = "global_fallback"
        remaining = max(0, target_total - discovered_before)
        if remaining <= 0:
            metrics["listing_collection_mode_last"] = collection_mode_used
            return [], "budget_reached", collection_mode_used
        collection_mode = str(metrics.get("discovery_collection_mode") or "global_fallback")
        if collection_mode == "scoped_results":
            batch = self._collect_search_scoped_listing_candidates(
                page,
                packet,
                metrics=metrics,
                max_urls_override=remaining,
                seen_urls=raw_seen_urls,
                seen_identities=seen_listing_identities,
            )
            collection_mode_used = "scoped_results" if batch else "global_fallback"
            if not batch:
                if self._listing_surface_like(page, packet):
                    batch = self._collect_listing_candidates(
                        page,
                        packet,
                        backend_name=backend_name,
                        metrics=metrics,
                        max_urls_override=remaining,
                        seen_urls=raw_seen_urls,
                        seen_identities=seen_listing_identities,
                    )
                else:
                    collection_mode_used = "scoped_results"
        elif collection_mode == "routed_surface":
            batch, collection_mode_used = self._collect_routed_surface_listing_candidates(
                page,
                packet,
                metrics=metrics,
                backend_name=backend_name,
                max_urls_override=remaining,
                seen_urls=raw_seen_urls,
                seen_identities=seen_listing_identities,
            )
            if not batch and self._attempt_zero_candidate_route_recovery(
                page,
                packet,
                metrics=metrics,
                backend_name=backend_name,
            ):
                batch, collection_mode_used = self._collect_routed_surface_listing_candidates(
                    page,
                    packet,
                    metrics=metrics,
                    backend_name=backend_name,
                    max_urls_override=remaining,
                    seen_urls=raw_seen_urls,
                    seen_identities=seen_listing_identities,
                )
        else:
            collection_mode_used = "global_fallback"
            if self._listing_surface_like(page, packet):
                batch = self._collect_listing_candidates(
                    page,
                    packet,
                    backend_name=backend_name,
                    metrics=metrics,
                    max_urls_override=remaining,
                    seen_urls=raw_seen_urls,
                    seen_identities=seen_listing_identities,
                )
            else:
                batch = []
        if not batch:
            metrics["listing_collection_mode_last"] = collection_mode_used
            return [], "source_exhausted", collection_mode_used
        metrics["listing_collection_mode_last"] = collection_mode_used
        stop_reason = "budget_reached" if discovered_before + len(batch) >= target_total else "collected"
        return batch, stop_reason, collection_mode_used

    def _perform_underperforming_discovery_action(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        raw_seen_urls: set[str],
        backend_name: str,
        discovery_round: int,
        budget_target: int,
    ) -> DiscoveryActionResult:
        action_budget_remaining = max(
            0,
            self.career_page_extended_discovery_navigation_step_cap
            - int(metrics.get("discovery_planner_steps", 0) or 0),
        )
        if action_budget_remaining <= 0:
            return DiscoveryActionResult()
        decision = self._choose_career_page_discovery_action(
            page,
            packet,
            metrics=metrics,
            raw_seen_urls=raw_seen_urls,
            discovery_round=discovery_round,
            budget_target=budget_target,
            action_budget_remaining=action_budget_remaining - 1,
            underperforming=True,
        )
        if decision is None:
            return DiscoveryActionResult(attempted=False, outcome="stop")
        if decision.action == "use_search_field":
            tried_queries = [str(item) for item in metrics.get("discovery_search_queries", []) if str(item)]
            candidate_target = _normalize_text(decision.target)
            if candidate_target in tried_queries or not candidate_target:
                next_query = next((item for item in self._profile_search_queries(page) if item not in tried_queries), "")
                if next_query:
                    decision = DiscoveryNavigationDecision(
                        action=decision.action,
                        target=next_query,
                        reason=decision.reason or "next_unused_profile_query",
                        confidence=decision.confidence,
                    )

        preflight_used = False
        preflight_replanned = False
        decision = self._override_failed_discovery_decision(page, packet, metrics=metrics, decision=decision)
        pre_surface = self._capture_discovery_surface_fingerprint(page, packet)
        execute_start = time.time()
        execution = self._execute_discovery_action(page, decision, packet)
        self._record_phase_timing(metrics, "action_execute", execute_start)
        if execution["outcome"] == "invalid":
            invalid_reason = str(execution.get("reason") or "")
            replan_trigger_reason = self._discovery_replan_trigger_reason(metrics, invalid_reason=invalid_reason)
            planner_bypassed = self._discovery_replan_should_bypass_planner(
                metrics,
                decision=decision,
                trigger_reason=replan_trigger_reason,
            )
            if planner_bypassed:
                self._record_discovery_action_result(
                    packet,
                    metrics=metrics,
                    backend_name=backend_name,
                    decision=decision,
                    outcome="invalid",
                    surface_changed=False,
                    candidate_title_overlap=1.0,
                    submission_method=str(execution.get("submission_method") or ""),
                    target=str(execution.get("target") or decision.target),
                    collection_mode="global_fallback",
                    preflight_used=False,
                    preflight_replanned=False,
                    invalid_reason=invalid_reason,
                )
            preflight_used = True
            metrics["discovery_replan_attempted"] = True
            metrics["discovery_replan_trigger_reason"] = replan_trigger_reason
            metrics["discovery_replan_planner_bypassed"] = planner_bypassed
            metrics["discovery_replan_selected_action"] = ""
            self._log_progress(
                (
                    f"listing_discovery_replan trigger={replan_trigger_reason or 'unknown'} "
                    f"planner_bypassed={'true' if planner_bypassed else 'false'} "
                    f"prior_action={decision.action} prior_target={str(execution.get('target') or decision.target)[:120]}"
                ),
                packet=packet,
                backend=backend_name,
            )
            self._run_discovery_preflight(page, packet, metrics=metrics, backend_name=backend_name)
            replanned_decision = self._choose_career_page_discovery_action(
                page,
                packet,
                metrics=metrics,
                raw_seen_urls=raw_seen_urls,
                discovery_round=discovery_round,
                budget_target=budget_target,
                action_budget_remaining=action_budget_remaining - 1,
                underperforming=True,
                planner_bypass_reason=replan_trigger_reason if planner_bypassed else "",
            )
            if replanned_decision is not None:
                preflight_replanned = (
                    replanned_decision.action != decision.action or replanned_decision.target != decision.target
                )
                metrics["discovery_replan_selected_action"] = replanned_decision.action
                decision = replanned_decision
                decision = self._override_failed_discovery_decision(page, packet, metrics=metrics, decision=decision)
                metrics["discovery_replan_selected_action"] = decision.action
                pre_surface = self._capture_discovery_surface_fingerprint(page, packet)
                execute_start = time.time()
                execution = self._execute_discovery_action(page, decision, packet)
                self._record_phase_timing(metrics, "action_execute", execute_start)

        if execution["outcome"] == "stop":
            post_eval_start = time.time()
            self._record_phase_timing(metrics, "post_action_evaluate", post_eval_start)
            return self._record_discovery_action_result(
                packet,
                metrics=metrics,
                backend_name=backend_name,
                decision=decision,
                outcome="stop",
                surface_changed=False,
                candidate_title_overlap=1.0,
                submission_method="",
                target=str(execution.get("target") or decision.target),
                collection_mode="global_fallback",
                preflight_used=preflight_used,
                preflight_replanned=preflight_replanned,
                invalid_reason=str(execution.get("reason") or ""),
            )

        post_surface = self._capture_discovery_surface_fingerprint(page, packet)
        post_eval_start = time.time()
        surface_changed, title_overlap = self._discovery_surface_change(pre_surface, post_surface)
        if execution["outcome"] == "ok":
            final_outcome = "effective" if surface_changed else "ineffective"
        else:
            final_outcome = "invalid"
        self._record_phase_timing(metrics, "post_action_evaluate", post_eval_start)
        if decision.action == "use_search_field":
            self._record_manual_validation_query_observation(
                metrics,
                query=str(execution.get("target") or decision.target),
                surface=post_surface,
                surface_changed=surface_changed,
            )
        self._record_manual_validation_stagnation_sample(
            metrics,
            before=pre_surface,
            after=post_surface,
            surface_changed=surface_changed,
            candidate_title_overlap=title_overlap,
        )
        if final_outcome == "effective" and str(metrics.get("discovery_collection_mode") or "") == "routed_surface":
            collection_mode = "routed_surface"
        elif decision.action == "use_search_field" and final_outcome == "effective":
            collection_mode = "scoped_results"
        else:
            collection_mode = "global_fallback"
        return self._record_discovery_action_result(
            packet,
            metrics=metrics,
            backend_name=backend_name,
            decision=decision,
            outcome=final_outcome,
            surface_changed=surface_changed,
            candidate_title_overlap=title_overlap,
            submission_method=str(execution.get("submission_method") or ""),
            target=str(execution.get("target") or decision.target),
            collection_mode=collection_mode,
            preflight_used=preflight_used,
            preflight_replanned=preflight_replanned,
            invalid_reason=str(execution.get("reason") or ""),
        )

    def _failed_discovery_action_key(self, action: str, target: str, current_url: str = "") -> str:
        normalized_action = str(action or "").strip().casefold()
        normalized_target = _normalize_text(target).casefold()
        normalized_url = _url_without_fragment_for_compare(current_url) if str(current_url or "").startswith(("http://", "https://")) else ""
        return "::".join(part for part in (normalized_action, normalized_target, normalized_url) if part)

    def _record_discovery_action_result(
        self,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        decision: DiscoveryNavigationDecision,
        outcome: str,
        surface_changed: bool,
        candidate_title_overlap: float,
        submission_method: str,
        target: str,
        collection_mode: str,
        preflight_used: bool,
        preflight_replanned: bool,
        invalid_reason: str = "",
    ) -> DiscoveryActionResult:
        filter_type, filter_value = self._classify_filter_action(decision, target, metrics)
        if filter_type:
            metrics["discovery_filter_actions_attempted"] = int(metrics.get("discovery_filter_actions_attempted", 0) or 0) + 1
            metrics["discovery_last_filter_type"] = filter_type
            metrics["discovery_last_filter_value"] = filter_value
        metrics["discovery_actions_attempted"] = int(metrics.get("discovery_actions_attempted", 0) or 0) + 1
        if outcome == "effective":
            metrics["discovery_actions_effective"] = int(metrics.get("discovery_actions_effective", 0) or 0) + 1
            if filter_type:
                metrics["discovery_filter_actions_effective"] = int(
                    metrics.get("discovery_filter_actions_effective", 0) or 0
                ) + 1
            metrics["discovery_collection_mode"] = collection_mode
        elif outcome == "ineffective":
            metrics["discovery_actions_ineffective"] = int(metrics.get("discovery_actions_ineffective", 0) or 0) + 1
            metrics["discovery_collection_mode"] = "global_fallback"
            if decision.action == "use_search_field":
                metrics["discovery_ineffective_searches"] = int(metrics.get("discovery_ineffective_searches", 0) or 0) + 1
        elif outcome == "invalid":
            metrics["discovery_actions_invalid"] = int(metrics.get("discovery_actions_invalid", 0) or 0) + 1
            metrics["discovery_collection_mode"] = "global_fallback"
        metrics["discovery_action_outcome"] = outcome
        if invalid_reason:
            metrics["discovery_last_invalid_reason"] = invalid_reason
        metrics["discovery_surface_changed"] = surface_changed
        metrics["discovery_candidate_title_overlap"] = candidate_title_overlap
        if submission_method:
            metrics["discovery_search_submission_method"] = submission_method
        if decision.action == "use_search_field" and target:
            queries = list(metrics.get("discovery_search_queries") or [])
            metrics["discovery_search_queries"] = list(dict.fromkeys([*queries, target]))
            metrics["discovery_last_search_query"] = target
            query_type = "fallback"
            if target in self._profile_function_hints():
                query_type = "function"
            elif self._location_exclude_onsite_outside and target.endswith(str(self._location_exclude_onsite_outside)):
                query_type = "location_augmented"
            elif target in self._profile_search_queries():
                query_type = "role"
            self._record_discovery_query_variant(metrics, target, query_type)
        if outcome == "stop":
            metrics["discovery_planner_stop_reason_detail"] = decision.reason[:160] or "stop"
        metrics["discovery_planner_steps"] = int(metrics.get("discovery_planner_steps", 0) or 0) + (0 if outcome == "stop" else 1)
        metrics["discovery_planner_actions"].append(
            {
                "action": decision.action,
                "target": target[:160],
                "reason": decision.reason[:160],
                "outcome": outcome[:32],
            }
        )
        if outcome in {"invalid", "ineffective"}:
            failed_actions = list(metrics.get("failed_discovery_actions") or [])
            failed_key = self._failed_discovery_action_key(decision.action, target, target)
            if failed_key and failed_key not in failed_actions:
                failed_actions.append(failed_key)
            metrics["failed_discovery_actions"] = failed_actions
        self._record_manual_validation_action_sample(
            metrics,
            action=decision.action,
            target=target,
            outcome=outcome,
            reason=decision.reason,
            invalid_reason=invalid_reason,
        )
        self._log_progress(
            (
                f"listing_discovery_underperforming action={decision.action} target={target[:120]} "
                f"outcome={outcome} changed={'true' if surface_changed else 'false'} "
                f"submission={submission_method or 'n/a'} preflight={'true' if preflight_used else 'false'} "
                f"replanned={'true' if preflight_replanned else 'false'} "
                f"invalid_reason={invalid_reason or 'n/a'}"
            ),
            packet=packet,
            backend=backend_name,
        )
        return DiscoveryActionResult(
            attempted=True,
            action=decision.action,
            target=target,
            reason=decision.reason,
            outcome=outcome,
            surface_changed=surface_changed,
            candidate_title_overlap=candidate_title_overlap,
            submission_method=submission_method,
            collection_mode=collection_mode,
            preflight_used=preflight_used,
            preflight_replanned=preflight_replanned,
        )

    def _underperforming_surface_stagnated(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        raw_seen_urls: set[str],
        discovery_round: int,
        budget_target: int,
    ) -> bool:
        """Return whether bounded discovery has exhausted all admissible same-surface actions."""
        context = self._build_discovery_navigation_context(
            page,
            packet,
            metrics=metrics,
            raw_seen_urls=raw_seen_urls,
            discovery_round=discovery_round,
            budget_target=budget_target,
            action_budget_remaining=0,
        )
        if context.ats_targets:
            return False
        if int(context.visible_evidence_summary.get("visible_job_cards", 0) or 0) > 0:
            return False
        failed_actions = {str(item) for item in metrics.get("failed_discovery_actions", []) if str(item)}
        for match in self._ordered_profile_matched_filter_targets(context.visible_filter_groups, packet):
            candidate_target = str(match.get("value") or "")
            failed_keys = {
                self._failed_discovery_action_key("click_category_link", candidate_target, candidate_target),
                self._failed_discovery_action_key("click_category_link", candidate_target, ""),
            }
            if (
                candidate_target
                and not any(key in failed_actions for key in failed_keys)
                and self._discovery_click_target_allowed(page, packet, candidate_target)
                and not self._discovery_target_maps_to_exhausted_route(
                    page,
                    packet,
                    metrics=metrics,
                    target=candidate_target,
                )
            ):
                return False
        ineffective_searches = int(metrics.get("discovery_ineffective_searches", 0) or 0)
        tried_queries = [str(item) for item in metrics.get("discovery_search_queries", []) if str(item)]
        if context.search_inputs and ineffective_searches < DEFAULT_INEFFECTIVE_SEARCH_CAP:
            for query in context.profile_queries:
                failed_key = self._failed_discovery_action_key("use_search_field", query, query)
                if query and query not in tried_queries and failed_key not in failed_actions:
                    return False
        buttons = [str(item).casefold() for item in context.visible_buttons]
        if any("load more" in item or "show more" in item or "view more" in item for item in buttons):
            if self._failed_discovery_action_key("click_load_more", "", "") not in failed_actions:
                return False
        if any("next" in item for item in buttons):
            if self._failed_discovery_action_key("click_next_page", "", "") not in failed_actions:
                return False
        return True

    def _choose_career_page_discovery_action(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        raw_seen_urls: set[str],
        discovery_round: int,
        budget_target: int,
        action_budget_remaining: int,
        underperforming: bool,
        planner_bypass_reason: str = "",
    ) -> DiscoveryNavigationDecision | None:
        if not underperforming:
            return DiscoveryNavigationDecision(action="scroll", reason="continue_discovery", confidence=0.5)
        force_planner = bool(metrics.pop("_force_discovery_planner", False))
        planner_bypassed = bool(planner_bypass_reason)
        metrics.setdefault("routed_surface_restore_before_planner", False)
        metrics.setdefault("routed_surface_restore_before_planner_reason", "")
        metrics.setdefault("routed_surface_restore_before_planner_url", "")
        if force_planner:
            restore_reason = self._routed_surface_restore_reason_before_planner(page, packet, metrics)
            if restore_reason:
                origin_url = str(metrics.get("routing_origin_url") or packet.get("target_url") or "").strip()
                if origin_url:
                    page.navigate(origin_url)
                    page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                    metrics["routed_surface_restore_before_planner"] = True
                    metrics["routed_surface_restore_before_planner_reason"] = restore_reason
                    metrics["routed_surface_restore_before_planner_url"] = origin_url
        previous_visual_payload = metrics.get("_discovery_previous_visual_snapshot")
        previous_visual_snapshot = None
        if isinstance(previous_visual_payload, dict):
            try:
                previous_visual_snapshot = _model_validate(PlannerVisualSnapshot, previous_visual_payload)
            except Exception:
                previous_visual_snapshot = None
        context = self._build_discovery_navigation_context(
            page,
            packet,
            metrics=metrics,
            raw_seen_urls=raw_seen_urls,
            discovery_round=discovery_round,
            budget_target=budget_target,
            action_budget_remaining=action_budget_remaining,
            previous_visual_snapshot=previous_visual_snapshot,
            previous_visual_summary=str(metrics.get("_discovery_previous_visual_summary") or ""),
        )
        if context.current_visual_snapshot is not None:
            metrics["_discovery_previous_visual_snapshot"] = _model_dump(context.current_visual_snapshot)
            metrics["_discovery_previous_visual_summary"] = self._planner_visual_summary(
                step_count=int(metrics.get("discovery_planner_steps", 0) or 0) + 1,
                current_url=context.current_url,
                page_title=context.page_title,
            )
        metrics["discovery_planner_surface_belief"] = context.surface_belief
        metrics["discovery_visible_evidence_summary"] = dict(context.visible_evidence_summary or {})
        metrics["discovery_filter_match_quality"] = [dict(item) for item in context.filter_match_quality]
        metrics["discovery_candidate_rejection_breakdown_pre_llm"] = dict(
            context.candidate_rejection_breakdown_pre_llm or {}
        )
        metrics["routed_surface_unused_matched_actions"] = self._routed_surface_unused_matched_actions(context, metrics, packet)
        filtered_candidates: List[Dict[str, Any]] = []
        for candidate in self._rank_discovery_candidate_actions(context, packet):
            if (
                str(candidate.get("action") or "") == "click_category_link"
                and self._discovery_target_maps_to_exhausted_route(
                    page,
                    packet,
                    metrics=metrics,
                    target=str(candidate.get("target") or ""),
                )
            ):
                self._append_manual_validation_sample(
                    metrics,
                    "manual_validation_action_samples",
                    {
                        "action": str(candidate.get("action") or "")[:48],
                        "target": _normalize_text(candidate.get("target"))[:160],
                        "outcome": "rejected_pre_llm",
                        "reason": "exhausted_routed_category",
                    },
                    limit=16,
                )
                continue
            filtered_candidates.append(candidate)
        metrics["discovery_planner_candidate_actions"] = filtered_candidates
        metrics["routed_surface_state"] = str(context.routed_surface_state or "")
        if context.visited_routing_urls and not metrics.get("visited_routing_urls"):
            metrics["visited_routing_urls"] = [str(item) for item in context.visited_routing_urls if str(item)]
        if context.failed_routing_targets and not metrics.get("failed_routing_targets"):
            metrics["failed_routing_targets"] = [str(item) for item in context.failed_routing_targets if str(item)]
        buttons = [item.casefold() for item in context.visible_buttons]
        llm_decision: DiscoveryNavigationDecision | None = None
        planner_eligible = bool(
            force_planner
            or context.routed_surface_state
            or context.search_inputs
            or context.visible_links
            or context.visible_buttons
        )
        metrics["routed_surface_planner_eligible"] = bool(metrics.get("routed_surface_planner_eligible")) or planner_eligible
        if force_planner and not str(metrics.get("routed_surface_planner_trigger") or "").strip():
            metrics["routed_surface_planner_trigger"] = "forced_after_zero_yield_routed_surface"
        failed_actions = {str(item) for item in metrics.get("failed_discovery_actions", []) if str(item)}
        ineffective_searches = int(metrics.get("discovery_ineffective_searches", 0) or 0)
        shortcut_decision = self._recovered_hub_search_shortcut(
            page,
            packet,
            context=context,
            metrics=metrics,
            failed_actions=failed_actions,
            ineffective_searches=ineffective_searches,
            planner_bypassed=planner_bypassed,
        )
        if shortcut_decision is not None:
            return shortcut_decision
        if not force_planner and self._underperforming_surface_stagnated(
            page,
            packet,
            metrics=metrics,
            raw_seen_urls=raw_seen_urls,
            discovery_round=discovery_round,
            budget_target=budget_target,
        ):
            decision = DiscoveryNavigationDecision(
                action="stop",
                reason="underperforming_surface_stagnated",
                confidence=0.9,
            )
            metrics["discovery_planner_action_rationale"] = decision.reason[:200]
            metrics["discovery_planner_stop_reason_detail"] = decision.reason
            self._record_discovery_missed_opportunity_flags(metrics, context, decision)
            return decision
        if planner_eligible and not planner_bypassed:
            llm_decision = self._plan_discovery_navigation_with_llm(context, metrics)
        if llm_decision is not None and llm_decision.action == "use_search_field" and ineffective_searches >= DEFAULT_INEFFECTIVE_SEARCH_CAP:
            llm_decision = None
        if llm_decision is not None:
            failed_keys = {
                self._failed_discovery_action_key(llm_decision.action, llm_decision.target, llm_decision.target),
                self._failed_discovery_action_key(llm_decision.action, llm_decision.target, ""),
            }
            if any(key in failed_actions for key in failed_keys):
                llm_decision = None
            elif llm_decision.action == "click_category_link" and not self._discovery_click_target_allowed(
                page,
                packet,
                llm_decision.target,
            ):
                llm_decision = None
            elif llm_decision.action == "click_category_link" and self._discovery_target_maps_to_exhausted_route(
                page,
                packet,
                metrics=metrics,
                target=llm_decision.target,
            ):
                llm_decision = None
        if llm_decision is not None and llm_decision.action == "stop":
            stop_disallowed_reason = self._discovery_stop_disallowed_reason(context, metrics, packet)
            if stop_disallowed_reason:
                metrics["discovery_decision_overridden"] = True
                metrics["discovery_override_reason"] = stop_disallowed_reason
                llm_decision = None
        if llm_decision is not None:
            if llm_decision.action == "use_search_field" and llm_decision.target:
                query_type = "fallback"
                if any(llm_decision.target == item for item in context.profile_function_hints):
                    query_type = "function"
                elif any(
                    str(item.get("quality") or "") == "strong"
                    and str(item.get("type") or "") == "location"
                    and str(item.get("value") or "") in llm_decision.target
                    for item in context.filter_match_quality
                ):
                    query_type = "location_augmented"
                else:
                    query_type = "role"
                self._record_discovery_query_variant(metrics, llm_decision.target, query_type)
            self._record_discovery_missed_opportunity_flags(metrics, context, llm_decision)
            return llm_decision
        distinct_ats_targets = [
            target
            for target in context.ats_targets
            if target and not _same_url_without_fragment(target, context.current_url)
        ]
        if distinct_ats_targets:
            decision = DiscoveryNavigationDecision(action="stop", reason="ats_target_present_route_outside_discovery", confidence=0.95)
            metrics["discovery_planner_action_rationale"] = decision.reason[:200]
            metrics["discovery_planner_stop_reason_detail"] = decision.reason
            self._record_discovery_missed_opportunity_flags(metrics, context, decision)
            return decision
        matched_filter_targets = self._ordered_profile_matched_filter_targets(context.visible_filter_groups, packet)
        if (
            not planner_bypassed
            and
            context.frontend_provider_strategy == "peoplesoft_hcm_browser"
            and "search jobs" in {item.casefold() for item in context.visible_buttons}
            and not any(
                key in failed_actions
                for key in {
                    self._failed_discovery_action_key("click_category_link", "Search Jobs", "Search Jobs"),
                    self._failed_discovery_action_key("click_category_link", "Search Jobs", ""),
                }
            )
        ):
            decision = DiscoveryNavigationDecision(
                action="click_category_link",
                target="Search Jobs",
                reason="peoplesoft_hcm_search_jobs_visible",
                confidence=0.9,
            )
            metrics["discovery_planner_action_rationale"] = decision.reason[:200]
            self._record_discovery_missed_opportunity_flags(metrics, context, decision)
            return decision
        if not planner_bypassed:
            for match in matched_filter_targets:
                candidate_target = str(match.get("value") or "")
                failed_keys = {
                    self._failed_discovery_action_key("click_category_link", candidate_target, candidate_target),
                    self._failed_discovery_action_key("click_category_link", candidate_target, ""),
                }
                if (
                    not candidate_target
                    or any(key in failed_actions for key in failed_keys)
                    or not self._discovery_click_target_allowed(page, packet, candidate_target)
                    or self._discovery_target_maps_to_exhausted_route(
                        page,
                        packet,
                        metrics=metrics,
                        target=candidate_target,
                    )
                ):
                    continue
                decision = DiscoveryNavigationDecision(
                    action="click_category_link",
                    target=candidate_target,
                    reason=f"profile_matched_{str(match.get('type') or 'filter')}_filter",
                    confidence=0.84,
                )
                metrics["discovery_planner_action_rationale"] = decision.reason[:200]
                self._record_discovery_missed_opportunity_flags(metrics, context, decision)
                return decision
        if not planner_bypassed and context.surface_kind == "landing_page" and context.board_entry_controls:
            top = context.board_entry_controls[0]
            target = _normalize_text(top.get("text"))
            board_entry_failed_keys = {
                self._failed_discovery_action_key("click_category_link", target, str(top.get("href") or "")),
                self._failed_discovery_action_key("click_category_link", target, ""),
            }
            if (
                target
                and not any(key in failed_actions for key in board_entry_failed_keys)
                and self._discovery_click_target_allowed(page, packet, target)
                and not self._discovery_target_maps_to_exhausted_route(
                    page,
                    packet,
                    metrics=metrics,
                    target=target,
                )
            ):
                decision = DiscoveryNavigationDecision(
                    action="click_category_link",
                    target=target,
                    reason="board_entry_control_visible",
                    confidence=0.88,
                )
                metrics["discovery_planner_action_rationale"] = decision.reason[:200]
                self._record_discovery_missed_opportunity_flags(metrics, context, decision)
                return decision
        if (
            context.surface_kind != "landing_page"
            and context.search_inputs
            and context.profile_queries
            and ineffective_searches < DEFAULT_INEFFECTIVE_SEARCH_CAP
        ):
            tried_queries = [str(item) for item in metrics.get("discovery_search_queries", []) if str(item)]
            next_query = next((item for item in context.profile_queries if item not in tried_queries), context.profile_queries[0])
            if self._failed_discovery_action_key("use_search_field", next_query, next_query) not in failed_actions:
                query_type = "location_augmented" if self._location_exclude_onsite_outside and next_query.endswith(str(self._location_exclude_onsite_outside)) else ("function" if next_query in context.profile_function_hints else "role")
                self._record_discovery_query_variant(metrics, next_query, query_type)
                decision = DiscoveryNavigationDecision(
                    action="use_search_field",
                    target=next_query,
                    reason="visible_search_field",
                    confidence=0.8,
                )
                metrics["discovery_planner_action_rationale"] = decision.reason[:200]
                self._record_discovery_missed_opportunity_flags(metrics, context, decision)
                return decision
        if any("load more" in item or "show more" in item or "view more" in item for item in buttons):
            if self._failed_discovery_action_key("click_load_more", "", "") not in failed_actions:
                decision = DiscoveryNavigationDecision(action="click_load_more", reason="visible_load_more_control", confidence=0.85)
                metrics["discovery_planner_action_rationale"] = decision.reason[:200]
                self._record_discovery_missed_opportunity_flags(metrics, context, decision)
                return decision
        if any("next" in item for item in buttons):
            if self._failed_discovery_action_key("click_next_page", "", "") not in failed_actions:
                decision = DiscoveryNavigationDecision(action="click_next_page", reason="visible_next_page_control", confidence=0.7)
                metrics["discovery_planner_action_rationale"] = decision.reason[:200]
                self._record_discovery_missed_opportunity_flags(metrics, context, decision)
                return decision
        stop_disallowed_reason = self._discovery_stop_disallowed_reason(context, metrics, packet)
        if stop_disallowed_reason:
            metrics["discovery_decision_overridden"] = True
            metrics["discovery_override_reason"] = stop_disallowed_reason
            if self._failed_discovery_action_key("scroll", "", "") not in failed_actions:
                decision = DiscoveryNavigationDecision(
                    action="scroll",
                    reason=f"override:{stop_disallowed_reason}",
                    confidence=0.72,
                )
                metrics["discovery_planner_action_rationale"] = decision.reason[:200]
                self._record_discovery_missed_opportunity_flags(metrics, context, decision)
                return decision
        if self._failed_discovery_action_key("scroll", "", "") in failed_actions:
            decision = DiscoveryNavigationDecision(action="stop", reason="stalled_actions_exhausted", confidence=0.75)
            metrics["discovery_planner_action_rationale"] = decision.reason[:200]
            metrics["discovery_planner_stop_reason_detail"] = decision.reason
            self._record_discovery_missed_opportunity_flags(metrics, context, decision)
            return decision
        decision = DiscoveryNavigationDecision(action="scroll", reason="stalled_need_more_results", confidence=0.6)
        metrics["discovery_planner_action_rationale"] = decision.reason[:200]
        self._record_discovery_missed_opportunity_flags(metrics, context, decision)
        return decision

    def _discovery_replan_trigger_reason(self, metrics: Dict[str, Any], *, invalid_reason: str) -> str:
        normalized_invalid_reason = str(invalid_reason or "").strip()
        if normalized_invalid_reason in DISCOVERY_REPLAN_PLANNER_BYPASS_REASONS:
            return normalized_invalid_reason
        override_reason = str(metrics.get("discovery_override_reason") or "").strip()
        if override_reason in DISCOVERY_REPLAN_PLANNER_BYPASS_REASONS:
            return override_reason
        return normalized_invalid_reason or override_reason

    def _discovery_replan_should_bypass_planner(
        self,
        metrics: Dict[str, Any],
        *,
        decision: DiscoveryNavigationDecision,
        trigger_reason: str,
    ) -> bool:
        if trigger_reason not in DISCOVERY_REPLAN_PLANNER_BYPASS_REASONS:
            return False
        if decision.action != "click_category_link":
            return False
        escalation_reason = str(
            metrics.get("routed_surface_escalation_reason")
            or metrics.get("career_page_early_planner_reason")
            or ""
        ).strip()
        return bool(metrics.get("zero_candidate_route_recovery_used")) or "zero_candidate_recovery" in escalation_reason

    def _override_failed_discovery_decision(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        decision: DiscoveryNavigationDecision,
    ) -> DiscoveryNavigationDecision:
        failed_actions = {str(item) for item in metrics.get("failed_discovery_actions", []) if str(item)}
        failed_routing_targets = self._failed_routing_targets(metrics)
        failed_keys = {
            self._failed_discovery_action_key(decision.action, decision.target, decision.target),
            self._failed_discovery_action_key(decision.action, decision.target, ""),
        }
        override_reason = ""
        if any(key in failed_actions for key in failed_keys):
            override_reason = "known_failed_discovery_action"
        elif decision.action == "click_category_link":
            decision_text = _normalize_text(decision.target).casefold()
            if decision_text:
                for candidate in self._board_entry_candidates(
                    page,
                    packet,
                    visited_routing_urls=self._visited_routing_urls(metrics),
                    failed_routing_targets=None,
                ):
                    if _normalize_text(candidate.get("text")).casefold() != decision_text:
                        continue
                    if self._routing_target_key(page, candidate) in failed_routing_targets:
                        override_reason = "known_failed_routing_target"
                        break
            if not override_reason and self._discovery_target_maps_to_exhausted_route(
                page,
                packet,
                metrics=metrics,
                target=decision.target,
            ):
                override_reason = "known_visited_routing_target"
        if not override_reason:
            return decision
        metrics["discovery_decision_overridden"] = True
        metrics["discovery_override_reason"] = override_reason
        scroll_failed = self._failed_discovery_action_key("scroll", "", "") in failed_actions
        if not scroll_failed:
            self._log_progress(
                f"discovery_decision_overridden reason={override_reason} replacement=scroll",
                packet=packet,
                backend=str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
            )
            return DiscoveryNavigationDecision(
                action="scroll",
                reason=f"override:{override_reason}",
                confidence=max(decision.confidence, 0.75),
            )
        self._log_progress(
            f"discovery_decision_overridden reason={override_reason} replacement=stop",
            packet=packet,
            backend=str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
        )
        return DiscoveryNavigationDecision(
            action="stop",
            reason=f"override:{override_reason}",
            confidence=max(decision.confidence, 0.8),
        )

    def _discovery_target_maps_to_exhausted_route(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        target: str,
    ) -> bool:
        normalized_target = _normalize_text(target).casefold()
        if not normalized_target:
            return False
        exhausted_route_targets = {
            *self._visited_routing_urls(metrics),
            *self._failed_routing_targets(metrics),
        }
        if not exhausted_route_targets:
            return False
        for candidate in self._board_entry_candidates(
            page,
            packet,
            visited_routing_urls=None,
            failed_routing_targets=None,
        ):
            candidate_text = _normalize_text(candidate.get("text")).casefold()
            if candidate_text != normalized_target:
                continue
            target_key = self._routing_target_key(page, candidate)
            resolved_href = _clean_url_target(str(candidate.get("resolved_href") or candidate.get("href") or ""))
            if target_key in exhausted_route_targets or (resolved_href and resolved_href in exhausted_route_targets):
                return True
        return False

    def _recovered_hub_search_shortcut(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        context: DiscoveryNavigationContext,
        metrics: Dict[str, Any],
        failed_actions: set[str],
        ineffective_searches: int,
        planner_bypassed: bool,
    ) -> DiscoveryNavigationDecision | None:
        if planner_bypassed:
            return None
        if not bool(metrics.get("zero_candidate_route_recovery_used")):
            return None
        if int(context.visible_evidence_summary.get("visible_job_cards", 0) or 0) > 0:
            return None
        if not context.search_inputs or not context.profile_queries:
            return None
        if ineffective_searches >= DEFAULT_INEFFECTIVE_SEARCH_CAP:
            return None
        if context.ats_targets:
            return None
        origin_url = str(metrics.get("routing_origin_url") or packet.get("target_url") or "").strip()
        current_url = str(context.current_url or "").strip()
        on_recovered_origin = bool(origin_url and current_url and _same_url_without_fragment(origin_url, current_url))
        routed_search_surface = str(context.routed_surface_state or "") in {
            "generic_routed_search_page",
            "provider_search_results",
            "peoplesoft_hcm_search_results",
        }
        if not on_recovered_origin and not routed_search_surface and str(context.surface_belief or "") != "search_results":
            return None
        matched_category_targets = [
            str(item.get("value") or "")
            for item in self._ordered_profile_matched_filter_targets(context.visible_filter_groups, packet)
            if str(item.get("type") or "") == "job_function" and str(item.get("value") or "").strip()
        ]
        if not matched_category_targets:
            return None
        if any(
            not self._discovery_target_maps_to_exhausted_route(
                page,
                packet,
                metrics=metrics,
                target=target,
            )
            for target in matched_category_targets
        ):
            return None
        tried_queries = [str(item) for item in metrics.get("discovery_search_queries", []) if str(item)]
        next_query = next((item for item in context.profile_queries if item not in tried_queries), "")
        if not next_query:
            next_query = str(context.profile_queries[0] or "").strip()
        if not next_query:
            return None
        if self._failed_discovery_action_key("use_search_field", next_query, next_query) in failed_actions:
            return None
        metrics["discovery_recovery_shortcut_used"] = True
        metrics["discovery_recovery_shortcut_reason"] = "recovered_hub_search_visible_and_exhausted_categories"
        metrics["discovery_recovery_shortcut_action"] = "use_search_field"
        query_type = (
            "location_augmented"
            if self._location_exclude_onsite_outside and next_query.endswith(str(self._location_exclude_onsite_outside))
            else ("function" if next_query in context.profile_function_hints else "role")
        )
        self._record_discovery_query_variant(metrics, next_query, query_type)
        decision = DiscoveryNavigationDecision(
            action="use_search_field",
            target=next_query,
            reason="recovered_hub_search_visible_and_exhausted_categories",
            confidence=0.92,
        )
        metrics["discovery_planner_action_rationale"] = decision.reason[:200]
        self._record_discovery_missed_opportunity_flags(metrics, context, decision)
        self._log_progress(
            (
                "discovery_recovery_shortcut "
                f"reason={metrics['discovery_recovery_shortcut_reason']} "
                f"action=use_search_field query={next_query[:120]}"
            ),
            packet=packet,
            backend=str(metrics.get("browser_backend_final") or metrics.get("browser_backend") or ""),
        )
        return decision

    def _apply_workday_detail_salvage(
        self,
        page: BrowserSession,
        *,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        candidates: List[Dict[str, str]],
        best: DescriptionCandidate | None,
        title: str,
        company: str,
        location: str,
        body_text: str,
        url: str,
        notes: List[str],
    ) -> tuple[List[Dict[str, str]], DescriptionCandidate | None, List[str]]:
        """Recover Workday detail text from visible DOM or embedded data before planner navigation."""
        failure_reasons = self._deterministic_failure_reasons(packet, url, best, title, company, location, body_text)
        if _is_listing_board_url(url):
            failure_reasons = list(failure_reasons) + ["listing_board_url"]
        metrics["deterministic_failure_reasons"] = failure_reasons
        self._record_manual_validation_detail_signals(
            page,
            metrics,
            title=title,
            company=company,
            location=location,
            url=url,
            best_candidate_text=best.text if best else "",
            body_text=body_text,
        )
        if not self._should_attempt_workday_detail_salvage(metrics, failure_reasons):
            return candidates, best, failure_reasons
        metrics["detail_salvage_attempted"] = True
        salvage_candidates = self._workday_detail_salvage_candidates(page)
        if not salvage_candidates:
            self._record_manual_validation_salvage_attempt(
                metrics,
                source="no_candidates",
                candidate_count=0,
                used=False,
                description_chars=len(best.text if best else ""),
                failure_reasons=failure_reasons,
            )
            return candidates, best, failure_reasons
        source_counts: Dict[str, int] = {}
        for candidate in salvage_candidates:
            source = self._detail_salvage_source_for_selector(str(candidate.get("selector") or "")) or "unknown"
            source_counts[source] = int(source_counts.get(source, 0) or 0) + 1
        candidates.extend(salvage_candidates)
        best = choose_best_description_candidate(candidates)
        salvage_source = self._detail_salvage_source_for_selector(best.selector if best else "")
        if best and salvage_source and len(best.text) >= SHORT_DESCRIPTION_CHARS:
            metrics["detail_salvage_used"] = True
            metrics["detail_salvage_source"] = salvage_source
            metrics["detail_fallback_extraction_strategy"] = f"detail_salvage:{salvage_source}"
            metrics["workday_detail_planner_bypassed"] = True
            notes.append(f"detail_salvage={salvage_source}")
            self._update_detail_fallback_description_state(
                page,
                metrics=metrics,
                best_candidate_text=best.text,
            )
            failure_reasons = self._deterministic_failure_reasons(
                packet,
                url,
                best,
                title,
                company,
                location,
                body_text,
            )
            if _is_listing_board_url(url):
                failure_reasons = list(failure_reasons) + ["listing_board_url"]
            metrics["deterministic_failure_reasons"] = failure_reasons
        for source, candidate_count in source_counts.items():
            self._record_manual_validation_salvage_attempt(
                metrics,
                source=source,
                candidate_count=candidate_count,
                used=bool(metrics.get("detail_salvage_used")) and source == salvage_source,
                description_chars=len(best.text if best and source == salvage_source else ""),
                failure_reasons=failure_reasons,
            )
        self._record_manual_validation_detail_signals(
            page,
            metrics,
            title=title,
            company=company,
            location=location,
            url=url,
            best_candidate_text=best.text if best else "",
            body_text=body_text,
        )
        return candidates, best, failure_reasons

    def _build_discovery_navigation_context(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        raw_seen_urls: set[str],
        discovery_round: int,
        budget_target: int,
        action_budget_remaining: int,
        previous_visual_snapshot: PlannerVisualSnapshot | None = None,
        previous_visual_summary: str = "",
    ) -> DiscoveryNavigationContext:
        context_start = time.time()
        controls = self._career_page_navigation_controls(page, metrics=metrics)
        visible_links: List[Dict[str, str]] = []
        for item in self._effective_surface_links(page, metrics=metrics, limit=40):
            href = str(item.get("href") or "")
            text = _normalize_text(item.get("text"))
            if not href or href in raw_seen_urls or not text:
                continue
            visible_links.append({"href": href[:240], "text": text[:120]})
            rejection_reason = self._listing_url_rejection_reason(
                str(page.current_url() or packet.get("target_url") or ""),
                href,
                text,
                packet,
            )
            if rejection_reason:
                self._append_manual_validation_sample(
                    metrics,
                    "manual_validation_link_samples",
                    {
                        "text": text[:160],
                        "href": href[:240],
                        "rejection_reason": rejection_reason[:120],
                    },
                    limit=8,
                )
            if len(visible_links) >= 20:
                break
        decisions = list(metrics.get("listing_relevance_decisions") or [])
        seen_candidate_titles = [str(item.get("title") or "")[:120] for item in decisions if str(item.get("title") or "").strip()]
        seen_candidate_urls = [str(item.get("url") or "")[:240] for item in decisions if str(item.get("url") or "").strip()]
        surface_quality = self._candidate_surface_quality(self._visible_listing_items(page, packet, max_urls=10), packet)
        visible_filter_groups = self._visible_filter_groups(page, packet, metrics=metrics)
        metrics["discovery_visible_filter_groups"] = [dict(item) for item in visible_filter_groups]
        matched_filter_targets = self._profile_matched_filter_targets(visible_filter_groups, packet)
        filter_match_quality = self._filter_match_quality(visible_filter_groups, packet)
        preferred_geography_summary, disallowed_onsite_geography_summary, remote_unknown_tolerance_summary = (
            self._profile_location_guidance()
        )
        ats_targets = self._discovered_ats_targets(page)[:8]
        visible_evidence_summary = self._discovery_visible_evidence_summary(
            page=page,
            packet=packet,
            controls=controls,
            visible_filter_groups=visible_filter_groups,
            matched_filter_targets=matched_filter_targets,
            ats_targets=ats_targets,
            visible_links=visible_links,
        )
        candidate_rejection_breakdown = self._discovery_candidate_rejection_breakdown_pre_llm(metrics)
        surface_belief = self._discovery_surface_belief(
            current_url=page.current_url(),
            packet=packet,
            ats_targets=ats_targets,
            evidence_summary=visible_evidence_summary,
        )
        routed_surface_state = self._routed_surface_state(page, metrics=metrics)
        board_entry_controls = [
            {"text": str(item.get("text") or "")[:120], "href": str(item.get("resolved_href") or item.get("href") or "")[:240]}
            for item in self._board_entry_candidates(
                page,
                packet,
                visited_routing_urls=self._visited_routing_urls(metrics),
                failed_routing_targets=self._failed_routing_targets(metrics),
            )[:8]
        ]
        context = DiscoveryNavigationContext(
            packet_id=str(packet.get("packet_id") or ""),
            packet_type=str(packet.get("packet_type") or ""),
            target_url=str(packet.get("target_url") or ""),
            current_url=page.current_url(),
            page_title=_clean_page_title(page.title()),
            snapshot_text=page.snapshot_text(4000),
            surface_kind="board_page" if self._listing_surface_like(page, packet) else "landing_page",
            candidate_surface_quality=surface_quality,
            board_entry_controls=board_entry_controls,
            ats_targets=ats_targets,
            visible_links=visible_links,
            visible_buttons=list(controls.get("buttons") or []),
            search_inputs=list(controls.get("search_inputs") or []),
            visible_filter_groups=visible_filter_groups,
            visible_evidence_summary=visible_evidence_summary,
            candidate_rejection_breakdown_pre_llm=candidate_rejection_breakdown,
            filter_match_quality=filter_match_quality,
            profile_queries=self._profile_search_queries(page),
            profile_include_terms=self._title_include_terms[:8],
            profile_function_hints=self._profile_function_hints(),
            preferred_geography_summary=preferred_geography_summary,
            disallowed_onsite_geography_summary=disallowed_onsite_geography_summary,
            remote_unknown_tolerance_summary=remote_unknown_tolerance_summary,
            surface_belief=surface_belief,
            routing_category_regexes=self._routing_category_regex_strings[:8],
            seen_candidate_urls=seen_candidate_urls[-12:],
            seen_candidate_titles=seen_candidate_titles[-12:],
            visited_routing_urls=list(metrics.get("visited_routing_urls") or [])[-12:],
            failed_routing_targets=[str(item) for item in metrics.get("failed_routing_targets", []) if str(item)][-12:],
            failed_discovery_actions=[str(item) for item in metrics.get("failed_discovery_actions", []) if str(item)][-12:],
            routing_score_reasons=[dict(item) for item in metrics.get("routing_score_reasons", []) if isinstance(item, dict)][-12:],
            routing_selected_candidate_reasons=[
                str(item) for item in metrics.get("routing_selected_candidate_reasons", []) if str(item)
            ][-12:],
            routing_scope_override_applied=bool(metrics.get("routing_scope_override_applied")),
            routing_handoff_result=str(metrics.get("routing_handoff_result") or ""),
            routing_surface_changed=bool(metrics.get("routing_surface_changed")),
            effective_surface_mode=str(metrics.get("effective_surface_mode") or ""),
            effective_surface_frame_count=int(metrics.get("effective_surface_frame_count", 0) or 0),
            routed_surface_preflight_action=str(metrics.get("routed_surface_preflight_action") or ""),
            routed_surface_state=routed_surface_state,
            frontend_provider=str(metrics.get("frontend_provider") or ""),
            frontend_provider_strategy=str(metrics.get("frontend_provider_strategy") or ""),
            discovery_round=discovery_round,
            budget_target=budget_target,
            action_budget_remaining=action_budget_remaining,
            current_visual_snapshot=self._capture_planner_visual_snapshot(
                page,
                capture_role="current",
                summary=f"current_discovery_state url={page.current_url()[:180]} title={_clean_page_title(page.title())[:120]}",
            ),
            previous_visual_snapshot=previous_visual_snapshot,
            previous_visual_summary=previous_visual_summary[:200],
        )
        metrics["discovery_visible_evidence_summary"] = dict(visible_evidence_summary)
        metrics["discovery_filter_match_quality"] = [dict(item) for item in filter_match_quality]
        metrics["discovery_candidate_rejection_breakdown_pre_llm"] = dict(candidate_rejection_breakdown)
        metrics["discovery_planner_surface_belief"] = surface_belief
        metrics["routed_surface_state"] = routed_surface_state
        self._record_phase_timing(metrics, "context_build", context_start)
        return context

    def _plan_discovery_navigation_with_llm(
        self,
        context: DiscoveryNavigationContext,
        metrics: Dict[str, Any],
    ) -> DiscoveryNavigationDecision | None:
        llm_start = time.time()
        runtime = self.curator_llm
        backend = str(runtime.get("backend") or "")
        model_name = str(runtime.get("model") or "")
        metrics["discovery_planner_attempted"] = True
        metrics["discovery_planner_surface_belief"] = context.surface_belief
        if backend in {"", "manual_chat"} or not model_name:
            self._record_phase_timing(metrics, "llm_invoke", llm_start)
            return None
        system_prompt = "\n".join(
            [
                "You are the Curator discovery navigator for Career Agent.",
                "Choose one JSON action only with keys: action, target, reason, confidence.",
                "Allowed actions: scroll, click_category_link, click_load_more, click_next_page, use_search_field, stop.",
                "Use navigation only to expose more plausible job listing links on the current employer careers site.",
                "Do not judge job fit, do not summarize roles, and do not open application flows.",
                "The page is underperforming only because deterministic discovery found no new relevant candidates.",
                "ATS targets outrank every other navigation option.",
                "If the surface looks like a landing page, prefer board-entry controls over scrolling.",
                "CRITICAL: Do not choose any target already present in failed_routing_targets, visited_routing_urls, or failed_discovery_actions.",
                "Never choose privacy, legal, cookie, help, support, or footer-style links as click_category_link targets.",
                "When visible location or function filters match the active profile, prefer those filters over generic navigation.",
                "Use location filters conservatively: prioritize the preferred geography and avoid onsite or hybrid filters outside it.",
                "Use department, team, discipline, function, or category filters only when they clearly match the profile function hints.",
                "After successful zero-candidate board recovery, do not re-enter a routed category whose URL is already in visited_routing_urls.",
                "After zero-candidate recovery back to an employer careers hub, prefer search, pagination, load-more, or scroll over revisiting an exhausted routed category.",
                "Prefer load-more or next-page controls when they are visibly available.",
                "If already on a careers hub, de-prioritize generic navigation links like Careers, About, or Home.",
                "Prefer conversion-style CTAs and employer recruiting portals such as Join, Apply, Team, Work with us, and View open positions.",
                "Use click_category_link only when the visible link text clearly looks closer to the active profile than the current page and is not a known failed route.",
                "Use use_search_field only when a visible search field exists and the current surface is already a board page or search-results page.",
                "Treat same-URL but distinct-title listing surfaces as possible SPA or modal job boards.",
                "When deterministic routing evidence exists, prefer the higher-scored route evidence over generic navigation links.",
                "Return stop when the page looks exhausted or no navigation action is likely to help.",
            ]
        )
        user_message = "\n".join(
            [
                "Discovery context:",
                json.dumps(self._discovery_context_payload(context), ensure_ascii=False, separators=(",", ":")),
                "",
                "Respond with JSON only.",
            ]
        )
        images = self._planner_llm_context_images(
            context,
            metrics=metrics,
            planner_prefix="discovery_planner",
            multimodal_enabled=self.discovery_planner_multimodal_enabled,
        )
        try:
            response = self._invoke_curator_llm_with_debug(
                stage="discovery_planner",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                metrics=metrics,
                failure_reason_prefix="discovery_planner_backend_error",
                packet_id=context.packet_id,
                packet_type=context.packet_type,
                target_url=context.target_url,
                current_url=context.current_url,
                images=images,
            )
            metrics["discovery_planner_invoked"] = True
            metadata = response.get("metadata")
            _record_llm_metrics(metrics, metadata)
            _append_llm_usage_snapshot(
                metrics,
                "discovery_planner_llm_calls",
                {
                    **_llm_usage_snapshot(
                        metadata,
                        phase="discovery_planner",
                        step=int(metrics.get("discovery_planner_steps", 0) or 0) + 1,
                    ),
                    "multimodal_used": bool(metadata.get("multimodal_used")),
                    "visual_snapshot_count": int(metadata.get("visual_snapshot_count", len(images)) or 0),
                    **_llm_runtime_snapshot(runtime),
                },
            )
            raw_text = str(response.get("text") or "").strip()
            if raw_text.startswith("```"):
                raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL).strip()
        except Exception as exc:
            metrics["discovery_planner_stop_reason_detail"] = _llm_exception_reason(
                "discovery_planner_backend_error",
                exc,
                max_chars=200,
            )
            self._record_phase_timing(metrics, "llm_invoke", llm_start)
            return None
        try:
            payload = json.loads(raw_text)
        except Exception:
            self._record_curator_llm_debug_capture(
                stage="discovery_planner",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                failure_reason="discovery_planner_invalid_json",
                metrics=metrics,
                packet_id=context.packet_id,
                packet_type=context.packet_type,
                target_url=context.target_url,
                current_url=context.current_url,
                response_text=raw_text,
                metadata=metadata if isinstance(metadata, dict) else None,
                images=images,
            )
            metrics["discovery_planner_stop_reason_detail"] = "discovery_planner_invalid_json"
            self._record_phase_timing(metrics, "llm_invoke", llm_start)
            return None
        try:
            decision = _model_validate(DiscoveryNavigationDecision, payload)
        except Exception:
            self._record_curator_llm_debug_capture(
                stage="discovery_planner",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                failure_reason="discovery_planner_invalid_schema",
                metrics=metrics,
                packet_id=context.packet_id,
                packet_type=context.packet_type,
                target_url=context.target_url,
                current_url=context.current_url,
                response_text=raw_text,
                metadata=metadata if isinstance(metadata, dict) else None,
                images=images,
            )
            metrics["discovery_planner_stop_reason_detail"] = "discovery_planner_invalid_schema"
            self._record_phase_timing(metrics, "llm_invoke", llm_start)
            return None
        self._record_phase_timing(metrics, "llm_invoke", llm_start)
        if decision.action not in DISCOVERY_ACTIONS:
            return None
        metrics["discovery_planner_action_rationale"] = decision.reason[:200]
        return decision

    def _career_page_navigation_controls(
        self,
        page: BrowserSession,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        payload = self._effective_surface_controls(page, metrics=metrics)
        if not isinstance(payload, dict):
            return {"buttons": [], "search_inputs": []}
        return payload

    def _execute_discovery_action(
        self,
        page: BrowserSession,
        decision: DiscoveryNavigationDecision,
        packet: Dict[str, Any] | None = None,
    ) -> Dict[str, str]:
        action = decision.action
        if action == "stop":
            return {"outcome": "stop", "target": decision.target}
        if action == "scroll":
            self._advance_career_page_results(page, "scroll_only", metrics=None)
            return {"outcome": "ok", "target": "scroll"}
        if action == "click_load_more":
            selector = self._advance_career_page_results(page, "load_more")
            return {"outcome": "ok" if selector else "invalid", "target": selector or decision.target, "reason": "" if selector else "load_more_control_missing"}
        if action == "click_next_page":
            selector = self._advance_career_page_results(page, "next_page")
            return {"outcome": "ok" if selector else "invalid", "target": selector or decision.target, "reason": "" if selector else "next_page_control_missing"}
        if action == "click_category_link":
            target = _normalize_text(decision.target)
            if not target:
                return {"outcome": "invalid", "target": "", "reason": "empty_click_target"}
            if packet is not None and not self._discovery_click_target_allowed(page, packet, target):
                return {"outcome": "invalid", "target": target, "reason": "target_rejected_by_policy"}
            selectors = self._text_target_selectors(target, tags=("a", "button", "[role='link']", "[role='button']"))
            clicked = page.click_first_visible(selectors, int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            return {"outcome": "ok" if clicked else "invalid", "target": target, "reason": "" if clicked else "click_target_not_found"}
        if action == "use_search_field":
            queries = self._profile_search_queries(page)
            target = _normalize_text(decision.target)
            tried_queries = set()
            if target and target not in queries:
                target = ""
            query = target or next((item for item in queries if item not in tried_queries), "")
            if not query:
                return {"outcome": "invalid", "target": "", "reason": "no_search_query_available"}
            submitted, submission_method = self._submit_career_page_search_query(page, query)
            if submitted:
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                return {"outcome": "ok", "target": query, "submission_method": submission_method}
            return {"outcome": "invalid", "target": query, "reason": "search_submit_failed"}
        return {"outcome": "invalid", "target": decision.target, "reason": "unsupported_discovery_action"}

    def _advance_career_page_results(
        self,
        page: BrowserSession,
        mode: str = "auto",
        metrics: Dict[str, Any] | None = None,
    ) -> str:
        if mode in {"auto", "load_more"}:
            selector = page.click_first_visible(CAREER_PAGE_LOAD_MORE_SELECTORS, int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            if selector:
                return selector
        if mode in {"auto", "next_page"}:
            selector = page.click_first_visible(CAREER_PAGE_NEXT_PAGE_SELECTORS, int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            if selector:
                return selector
        if mode in {"auto", "scroll_only"}:
            payload = self._effective_surface_scroll(page, metrics=metrics)
            if not bool(payload.get("scrolled")):
                page.run_code_text(
                    """async (page) => {
                        await page.evaluate(() => {
                            const delta = Math.max(window.innerHeight * 1.15, 1800);
                            window.scrollBy(0, delta);
                            const interactive = Array.from(document.querySelectorAll('a,button,[role="button"],[role="link"]'))
                                .filter(node => {
                                    const style = window.getComputedStyle(node);
                                    if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
                                    const rect = node.getBoundingClientRect();
                                    return rect.width > 0 && rect.height > 0;
                                })
                                .slice(0, 40);
                            interactive.forEach(node => {
                                void (node.innerText || node.getAttribute('aria-label') || node.getAttribute('href') || '');
                            });
                        });
                        return "scrolled";
                    }"""
                )
            page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            return "scroll"
        return ""

    def _submit_career_page_search_query(self, page: BrowserSession, query: str) -> tuple[bool, str]:
        payload = self._effective_surface_search_submit(page, query)
        result = _normalize_text(payload.get("method")) if isinstance(payload, dict) else ""
        if not result:
            rendered_query = json.dumps(query)
            result = _normalize_text(
                page.run_code_text(
                    f"""async (page) => {{
                        const query = {rendered_query};
                        return await page.evaluate((queryText) => {{
                            const isVisible = (node) => {{
                                if (!node) return false;
                                const style = window.getComputedStyle(node);
                                if (!style || style.visibility === 'hidden' || style.display === 'none') return false;
                                const rect = node.getBoundingClientRect();
                                return rect.width > 0 && rect.height > 0;
                            }};
                            const inputs = Array.from(document.querySelectorAll('input,textarea')).filter((node) => {{
                                if (!isVisible(node)) return false;
                                const meta = [
                                    node.getAttribute('type') || '',
                                    node.getAttribute('placeholder') || '',
                                    node.getAttribute('aria-label') || '',
                                    node.getAttribute('name') || '',
                                    node.getAttribute('id') || '',
                                ].join(' ').toLowerCase();
                                return meta.includes('search') || meta.includes('keyword') || meta.includes('filter');
                            }});
                            if (!inputs.length) return 'no_search_input';
                            const input = inputs[0];
                            input.focus();
                            input.value = '';
                            input.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            input.value = queryText;
                            input.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            input.dispatchEvent(new Event('change', {{ bubbles: true }}));
                            const submitCandidate = Array.from(document.querySelectorAll('button,input[type="submit"],[role="button"]')).find((node) => {{
                                if (!isVisible(node)) return false;
                                const text = (node.innerText || node.getAttribute('aria-label') || '').toLowerCase();
                                return text.includes('search') || text.includes('find') || text.includes('apply filters');
                            }});
                            if (submitCandidate) {{
                                submitCandidate.click();
                                return 'submitted_button';
                            }}
                            if (input.form && typeof input.form.requestSubmit === 'function') {{
                                input.form.requestSubmit();
                                return 'submitted_form';
                            }}
                            input.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', code: 'Enter', bubbles: true }}));
                            input.dispatchEvent(new KeyboardEvent('keyup', {{ key: 'Enter', code: 'Enter', bubbles: true }}));
                            return 'submitted_enter';
                        }}, query);
                    }}"""
                )
            )
        if not result.startswith("submitted"):
            return False, ""
        return True, result

    def _routed_surface_preflight(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
    ) -> bool:
        if str(metrics.get("discovery_collection_mode") or "") != "routed_surface":
            return False
        if str(metrics.get("routed_surface_preflight_action") or "").strip():
            return False
        if self._public_hub_should_prefer_visible_listing_evidence(page, packet, metrics=metrics):
            metrics["public_hub_global_search_suppressed"] = True
            return False
        self._ensure_peoplesoft_hcm_provider_metrics(page, metrics=metrics)
        before = self._effective_surface_signature(page, metrics=metrics)
        if self._looks_like_peoplesoft_hcm_surface(page, metrics=metrics):
            landing_state = self._peoplesoft_landing_state(page, metrics=metrics)
            self._record_provider_open_results_outcome(metrics, attempted=True, outcome="")
            clicked = self._effective_surface_click_text(page, "Search Jobs", metrics=metrics)
            if bool(clicked.get("clicked")):
                self._record_provider_open_search_outcome(metrics, used=True, outcome="click_text")
                self._record_provider_open_results_outcome(metrics, attempted=True, outcome="click_text")
                metrics["routed_surface_preflight_action"] = "provider:click:Search Jobs"
                self._log_progress(
                    "routed_surface_preflight action=provider_click target=Search Jobs",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                self._wait_for_same_surface_unlock(page, before, packet=packet, backend_name=backend_name)
                return True
            opened = self._effective_surface_open_provider_search(page, metrics=metrics)
            if bool(opened.get("clicked")):
                method = str(opened.get("method") or "provider_open_search")
                self._record_provider_open_search_outcome(metrics, used=True, outcome=method)
                self._record_provider_open_results_outcome(metrics, attempted=True, outcome=method)
                metrics["routed_surface_preflight_action"] = f"provider:{method}"
                self._log_progress(
                    f"routed_surface_preflight action=provider_open_search method={method}",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                self._wait_for_same_surface_unlock(page, before, packet=packet, backend_name=backend_name)
                return True
            if landing_state:
                self._record_provider_open_search_outcome(metrics, used=False, outcome="landing_state_requires_open_results")
                self._record_provider_open_results_outcome(
                    metrics,
                    attempted=True,
                    outcome="landing_state_requires_open_results",
                )
                return False
            submitted = self._effective_surface_search_submit(page, "", metrics=metrics)
            if bool(submitted.get("submitted")):
                method = str(submitted.get("method") or "submitted")
                self._record_provider_open_search_outcome(metrics, used=True, outcome=method)
                self._record_provider_open_results_outcome(metrics, attempted=True, outcome=method)
                metrics["routed_surface_preflight_action"] = f"provider_search:{method}"
                self._log_progress(
                    f"routed_surface_preflight action=provider_search method={method}",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                self._wait_for_same_surface_unlock(page, before, packet=packet, backend_name=backend_name)
                return True
            self._record_provider_open_search_outcome(metrics, used=False, outcome="not_found")
            self._record_provider_open_results_outcome(metrics, attempted=True, outcome="not_found")
        controls = self._career_page_navigation_controls(page, metrics=metrics)
        links = self._effective_surface_links(page, metrics=metrics, limit=40)
        button_texts = [_normalize_text(item) for item in list(controls.get("buttons") or []) if _normalize_text(item)]
        link_texts = [_normalize_text(str(item.get("text") or "")) for item in links if _normalize_text(str(item.get("text") or ""))]
        for phrase in ROUTED_SURFACE_PREFLIGHT_PHRASES:
            candidate = next((text for text in [*button_texts, *link_texts] if phrase in text.casefold()), "")
            if not candidate:
                continue
            clicked = self._effective_surface_click_text(page, candidate, metrics=metrics)
            if not bool(clicked.get("clicked")):
                continue
            metrics["routed_surface_preflight_action"] = f"click:{candidate[:120]}"
            self._log_progress(
                f"routed_surface_preflight action=click target={candidate[:120]}",
                packet=packet,
                backend=backend_name,
            )
            page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            self._wait_for_same_surface_unlock(page, before, packet=packet, backend_name=backend_name)
            return True
        if list(controls.get("search_inputs") or []):
            submitted, method = self._submit_career_page_search_query(page, "")
            if submitted:
                metrics["routed_surface_preflight_action"] = f"search:{method}"
                self._log_progress(
                    f"routed_surface_preflight action=search method={method}",
                    packet=packet,
                    backend=backend_name,
                )
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                self._wait_for_same_surface_unlock(page, before, packet=packet, backend_name=backend_name)
                return True
        return False

    def _text_target_selectors(self, target: str, *, tags: Iterable[str]) -> List[str]:
        rendered = json.dumps(target)
        return [f"{tag}:has-text({rendered})" for tag in tags]

    def _listing_relevance_skip_reason(self, candidate: ListingCandidate, packet: Dict[str, Any]) -> str:
        return self._listing_relevance_decision(candidate, packet).skip_reason

    def _listing_relevance_decision(self, candidate: ListingCandidate, packet: Dict[str, Any]) -> ListingRelevanceDecision:
        if str(packet.get("packet_type") or "") != "career_page":
            return ListingRelevanceDecision()
        title_text = str(candidate.text or "").strip()
        if not title_text:
            return ListingRelevanceDecision()

        title_normalized = _normalize_rule_text(title_text)
        title_exclude_matches = _matched_phrases(title_normalized, self._title_exclude_terms)
        if title_exclude_matches:
            return ListingRelevanceDecision(
                score=HARD_SKIP_RELEVANCE_SCORE,
                skip_reason="title_excluded_by_profile",
                reasons=["title_excluded_by_profile"],
                signal_counts={"hard_exclude_matches": len(title_exclude_matches)},
            )
        domain_exclude_matches = _matched_phrases(title_normalized, self._domain_exclude_terms)
        if domain_exclude_matches:
            return ListingRelevanceDecision(
                score=HARD_SKIP_RELEVANCE_SCORE,
                skip_reason="listing_domain_excluded_by_profile",
                reasons=["listing_domain_excluded_by_profile"],
                signal_counts={"hard_domain_exclude_matches": len(domain_exclude_matches)},
            )
        if self.curator_relevance_mode == "conservative":
            return ListingRelevanceDecision()

        normalized_include_phrases = list(self._include_phrase_map.keys())
        for phrase in UNSUPPORTED_COMPOUND_HARD_EXCLUDES:
            normalized_phrase = _normalize_rule_text(phrase)
            if f" {normalized_phrase} " not in f" {title_normalized} ":
                continue
            if any(
                normalized_phrase in include_phrase or include_phrase in normalized_phrase
                for include_phrase in normalized_include_phrases
            ):
                continue
            return ListingRelevanceDecision(
                score=HARD_SKIP_RELEVANCE_SCORE,
                skip_reason="title_hard_excluded_unsupported_compound_family",
                reasons=["title_hard_excluded_unsupported_compound_family"],
                signal_counts={"hard_compound_exclude_matches": 1},
            )

        score = 0.0
        reasons: List[str] = []
        signal_counts: Dict[str, int] = {}

        include_phrase_matches, residual_text = _extract_exact_phrase_matches(title_normalized, self._title_include_terms)
        if include_phrase_matches:
            score += EXACT_INCLUDE_WEIGHT * len(include_phrase_matches)
            reasons.append("title_exact_include_match")
            signal_counts["exact_include_matches"] = len(include_phrase_matches)

        residual_tokens = {
            token
            for token in _normalized_rule_tokens(residual_text)
            if token and token not in GENERIC_ROLE_FAMILY_STOPWORDS and len(token) > 1
        }
        include_token_matches = sorted(residual_tokens & self._include_token_support)
        ambiguous_token_matches = [token for token in include_token_matches if token in AMBIGUOUS_ROLE_FAMILY_TOKENS]
        if ambiguous_token_matches and not (
            _title_has_role_shape(title_text)
            or _likely_job_detail_url(str(candidate.href or ""))
            or _looks_like_structured_job_tail(urlparse(str(candidate.href or "")).path.rstrip("/").split("/")[-1])
        ):
            include_token_matches = [token for token in include_token_matches if token not in AMBIGUOUS_ROLE_FAMILY_TOKENS]
            signal_counts["ambiguous_token_matches_ignored"] = len(ambiguous_token_matches)
        if include_token_matches:
            score += TOKEN_INCLUDE_WEIGHT * len(include_token_matches)
            reasons.append("title_token_include_match")
            signal_counts["token_include_matches"] = len(include_token_matches)

        seniority_matches = _matched_phrases(title_normalized, self._seniority_include_terms)
        has_include_support = bool(include_phrase_matches or include_token_matches)
        if seniority_matches and has_include_support:
            score += SENIORITY_WEIGHT
            reasons.append("title_seniority_match")
            signal_counts["seniority_matches"] = 1
        elif seniority_matches and not has_include_support:
            reasons.append("title_seniority_ignored_without_include_support")
            signal_counts["ignored_seniority_matches"] = len(seniority_matches)

        penalty_phrases = {
            family: sorted(set(_matched_phrases(title_normalized, phrases)))
            for family, phrases in OFF_FAMILY_PENALTY_LEXICON.items()
        }
        for family, matches in penalty_phrases.items():
            unsupported_matches = [
                match
                for match in matches
                if _normalize_rule_text(match) not in self._supported_profile_terms
            ]
            if not unsupported_matches:
                continue
            score -= OFF_FAMILY_PENALTY_WEIGHT * len(unsupported_matches)
            if family == "marketing_family":
                reasons.append("title_negative_weight_marketing_family")
            elif family == "finance_family":
                reasons.append("title_negative_weight_finance_family")
            elif family == "editorial_family":
                reasons.append("title_negative_weight_editorial_family")
            elif family == "strategic_family":
                reasons.append("title_negative_weight_strategic_family")
            elif family == "operations_family":
                reasons.append("title_negative_weight_operations_family")
            elif family == "social_family":
                reasons.append("title_negative_weight_social_family")
            else:
                reasons.append("title_negative_weight_infra_family")
            signal_counts[f"{family}_penalties"] = len(unsupported_matches)

        reasons = list(dict.fromkeys(reasons))
        skip_reason = ""
        if self.curator_relevance_mode == "strict":
            if score < EXACT_INCLUDE_WEIGHT:
                if not include_phrase_matches:
                    skip_reason = "title_missing_profile_include"
                elif self._seniority_include_terms and not seniority_matches:
                    skip_reason = "title_missing_profile_seniority"
                else:
                    skip_reason = "title_missing_profile_include"
        elif score <= 0:
            negative_reasons = [reason for reason in reasons if reason.startswith("title_negative_weight_")]
            if negative_reasons:
                skip_reason = negative_reasons[0]
            else:
                skip_reason = "title_missing_profile_include"

        return ListingRelevanceDecision(
            score=round(score, 2),
            skip_reason=skip_reason,
            reasons=reasons,
            signal_counts=signal_counts,
        )

    def _listing_url_rejection_reason(self, target_url: str, href: str, text: str, packet: Dict[str, Any]) -> str:
        target_url = _clean_url_target(target_url)
        href = _clean_url_target(href)
        if not href:
            return "missing_href"
        if href.startswith("peoplesoft-action://"):
            return ""
        if href == target_url:
            return "same_page_link"
        if _same_url_without_fragment(href, target_url):
            fragment = urlparse(href).fragment
            if not fragment or not _looks_like_structured_job_tail(fragment):
                return "fragment_link"
        if _looks_like_social_host(href):
            return "external_non_employer_link"
        if not _hostname_in_employer_scope(target_url, href):
            return "external_non_employer_link"
        normalized_text = _normalize_text(text).casefold()
        normalized_href = href.casefold()
        if self._discovery_target_disallowed(text, href):
            return "disallowed_meta_target"
        if _same_domain_business_route(href, text):
            return "marketing_editorial_page"
        if "equity diversity and inclusion" in _normalize_rule_text(text) and not _title_has_role_shape(text):
            return "marketing_editorial_page"
        if _is_career_taxonomy_url(href):
            return "career_taxonomy_page"
        if _is_marketing_editorial_url(href):
            return "marketing_editorial_page"
        if len([word for word in re.split(r"[^a-z0-9]+", normalized_text) if word]) >= 7 and ":" in normalized_text:
            return "missing_detail_signals"
        if _likely_job_detail_url(href):
            return ""
        if _looks_like_structured_job_tail(urlparse(href).path.rstrip("/").split("/")[-1]):
            return ""
        if _looks_like_job_link_text(text):
            return ""
        target_host = _normalized_hostname_for_compare(target_url)
        if _is_known_ats_host(target_host) or _is_known_ats_host(_normalized_hostname_for_compare(normalized_href)):
            return "missing_detail_signals"
        return "missing_detail_signals"

    def _collect_search_listing_urls(self, page: BrowserSession, packet: Dict[str, Any], max_urls: int) -> List[str]:
        packet_type = str(packet.get("packet_type") or "")
        benchmark_mode = bool(packet.get("benchmark_mode"))
        # For Indeed, track organic vs referral vs ad links separately so we
        # always prefer /viewjob > /rc/clk > pagead/clk (excluded in benchmark).
        indeed_organic: List[str] = []
        indeed_referral: List[str] = []
        indeed_ads: List[str] = []
        filtered: List[str] = []
        seen: set = set()
        stagnant_rounds = 0
        max_rounds = 5

        for _ in range(max_rounds):
            links = page.collect_links()
            before_organic = len(indeed_organic)
            before_referral = len(indeed_referral)
            before_filtered = len(filtered)
            for item in links:
                href = str(item.get("href") or "")
                if not href or href in seen:
                    continue
                parsed_href = href.casefold()
                if packet_type == "linkedin_query":
                    if "/jobs/view/" not in parsed_href:
                        continue
                    seen.add(href)
                    filtered.append(href)
                    if len(filtered) >= max_urls:
                        return filtered[:max_urls]
                elif packet_type == "indeed_query":
                    if "indeed." not in parsed_href:
                        continue
                    seen.add(href)
                    if "/viewjob" in parsed_href:
                        indeed_organic.append(href)
                    elif "/rc/clk" in parsed_href:
                        indeed_referral.append(href)
                    elif "/pagead/clk" in parsed_href:
                        if not benchmark_mode:
                            indeed_ads.append(href)
                else:
                    seen.add(href)
                    filtered.append(href)
                    if len(filtered) >= max_urls:
                        return filtered[:max_urls]
            grew = (
                len(filtered) > before_filtered
                or len(indeed_organic) > before_organic
                or len(indeed_referral) > before_referral
            )
            if grew:
                stagnant_rounds = 0
            else:
                stagnant_rounds += 1
            if stagnant_rounds >= 2:
                break
            self._advance_search_results(page, packet_type)

        if packet_type == "indeed_query":
            combined = indeed_organic + indeed_referral + indeed_ads
            return combined[:max_urls]
        return filtered[:max_urls]

    def _advance_search_results(self, page: BrowserSession, packet_type: str) -> None:
        selectors: List[str] = []
        if packet_type == "linkedin_query":
            selectors = [
                "button:has-text('See more jobs')",
                "button:has-text('Show more jobs')",
            ]
        elif packet_type == "indeed_query":
            selectors = [
                "a[data-testid='pagination-page-next']",
                "a[aria-label='Next Page']",
                "a[aria-label='Next']",
            ]
        page.run_code_text(
            """async (page) => {
                await page.evaluate(() => {
                    window.scrollBy(0, Math.max(window.innerHeight, 1200));
                });
                return "scrolled";
            }"""
        )
        page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
        if selectors:
            page.click_first_visible(selectors, int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))

    def _extract_from_current_page(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        fallback_url: str | None = None,
        metrics: Dict[str, Any],
        backend_name: str,
        fallback_retry: int,
    ) -> tuple[ScrapedJobCapture | None, str | None]:
        notes: List[str] = []
        self._log_progress("extract_stage=dismiss_modals", packet=packet, backend=backend_name)
        self._dismiss_common_modals(page, notes)
        self._log_progress("extract_stage=expand_description", packet=packet, backend=backend_name)
        self._expand_description(page, notes)
        self._wait_for_workday_detail_hydration(page, metrics=metrics, notes=notes)

        self._log_progress("extract_stage=extract_description_candidates", packet=packet, backend=backend_name)
        candidates = self._extract_description_candidates(page)
        self._log_progress("extract_stage=extract_section_candidates", packet=packet, backend=backend_name)
        candidates.extend(self._extract_section_description_candidates(page))
        candidates.extend(self._extract_provider_description_candidates(page, metrics=metrics))
        candidates.extend(self._detail_fallback_seed_candidates(metrics))
        candidates.extend(self._detail_like_body_fallback_candidate(page, metrics=metrics))
        best = choose_best_description_candidate(candidates)
        self._update_detail_fallback_description_state(page, metrics=metrics, best_candidate_text=best.text if best else "")
        body_text = page.body_text()
        url = page.current_url() or fallback_url or str(packet.get("target_url") or "")
        self._log_progress("extract_stage=title_company_location", packet=packet, backend=backend_name)
        title = self._extract_title(page)
        company = self._extract_company(page, url, notes, known_title=title)
        location = self._extract_location(page, title, company, notes)
        if not metrics.get("manual_validation_selected_listing"):
            self._record_manual_validation_selected_listing(
                metrics,
                title=title,
                url=url,
            )
        candidates, best, failure_reasons = self._apply_workday_detail_salvage(
            page,
            packet=packet,
            metrics=metrics,
            candidates=candidates,
            best=best,
            title=title,
            company=company,
            location=location,
            body_text=body_text,
            url=url,
            notes=notes,
        )
        if self._should_bypass_workday_detail_planner(
            metrics,
            failure_reasons,
            packet=packet,
            current_url=url,
        ):
            metrics["workday_detail_planner_bypassed"] = True
            self._log_progress(
                "detail_planner_skipped_after_workday_deterministic_failure",
                packet=packet,
                backend=backend_name,
            )
            failure_reasons = []

        if failure_reasons:
            detail_only_planner = bool(metrics.get("workday_detail_force_deterministic_only"))
            if detail_only_planner:
                metrics["detail_planner_allowed"] = True
                metrics["planner_detail_mode"] = str(metrics.get("planner_detail_mode") or "workday_detail_only")
            self._log_progress(
                f"planner_needed reasons={','.join(failure_reasons)[:220]}",
                packet=packet,
                backend=backend_name,
            )
            planner_result = self._run_navigation_planner(
                page,
                packet,
                notes=notes,
                known_title=title,
                known_company=company,
                known_location=location,
                description_selector=(best.selector if best else ""),
                metrics=metrics,
                backend_name=backend_name,
                fallback_retry=fallback_retry,
                failure_reasons=failure_reasons,
            )
            if detail_only_planner:
                metrics["detail_planner_invoked"] = bool(metrics.get("planner_attempted") or metrics.get("planner_invoked"))
                metrics["detail_planner_stop_reason"] = str(
                    metrics.get("planner_stop_reason_detail") or planner_result.get("stop_reason") or ""
                )
            if planner_result.get("blocked_reason"):
                metrics["planner_stop_reason"] = str(planner_result.get("stop_reason") or "blocked")
                metrics["extraction_quality"] = _model_dump(
                    self._validate_capture(
                        None,
                        current_url=page.current_url() or fallback_url or str(packet.get("target_url") or ""),
                        notes=notes,
                        body_text=page.body_text(),
                        packet=packet,
                    )
                )
                return None, str(planner_result["blocked_reason"])
            candidates.extend(planner_result.get("candidates", []))
            best = choose_best_description_candidate(candidates)
            body_text = page.body_text()
            url = page.current_url() or fallback_url or str(packet.get("target_url") or "")
            title = self._extract_title(page)
            company = self._extract_company(page, url, notes, known_title=title)
            location = self._extract_location(page, title, company, notes)
            candidates, best, failure_reasons = self._apply_workday_detail_salvage(
                page,
                packet=packet,
                metrics=metrics,
                candidates=candidates,
                best=best,
                title=title,
                company=company,
                location=location,
                body_text=body_text,
                url=url,
                notes=notes,
            )

        if best is None or len(best.text) < SHORT_DESCRIPTION_CHARS:
            recovered = self._recover_selectors_with_llm(page, packet, notes, metrics=metrics)
            if recovered:
                candidates.extend(recovered)
                best = choose_best_description_candidate(candidates)
                self._update_detail_fallback_description_state(page, metrics=metrics, best_candidate_text=best.text if best else "")
        if best is None:
            if bool(metrics.get("detail_planner_allowed")) and bool(metrics.get("detail_planner_invoked")):
                metrics["detail_fallback_terminal_reason"] = "detail_page_loaded_but_planner_exhausted"
                metrics["detail_fallback_page_loaded_but_content_missing"] = True
                metrics["detail_fallback_degraded_reason"] = (
                    str(metrics.get("detail_fallback_degraded_reason") or "planner_exhausted_without_description")
                )
                metrics["extraction_quality"] = _model_dump(
                    self._validate_capture(
                        None,
                        current_url=url,
                        notes=notes,
                        body_text=body_text,
                        packet=packet,
                    )
                )
                self._log_progress(
                    "extract_failed detail_planner_exhausted_missing_description_candidate",
                    packet=packet,
                    backend=backend_name,
                )
                self._record_terminal_manual_validation_evidence(
                    page,
                    packet,
                    metrics,
                    blocked_reason="detail_page_loaded_but_content_missing",
                )
                self._capture_final_terminal_debug_artifacts_if_enabled(
                    page,
                    packet,
                    metrics,
                    blocked_reason="detail_page_loaded_but_content_missing",
                )
                return None, "detail_page_loaded_but_content_missing"
            metrics["detail_fallback_degraded_reason"] = (
                str(metrics.get("detail_fallback_degraded_reason") or "missing_description_candidate")
            )
            metrics["extraction_quality"] = _model_dump(
                self._validate_capture(
                    None,
                    current_url=url,
                    notes=notes,
                    body_text=body_text,
                    packet=packet,
                )
            )
            self._log_progress("extract_failed missing_description_candidate", packet=packet, backend=backend_name)
            self._record_terminal_manual_validation_evidence(
                page,
                packet,
                metrics,
                blocked_reason="detail_page_loaded_but_content_missing",
            )
            self._capture_final_terminal_debug_artifacts_if_enabled(
                page,
                packet,
                metrics,
                blocked_reason="detail_page_loaded_but_content_missing",
            )
            return None, "detail_page_loaded_but_content_missing"
        if len(best.text) < SHORT_DESCRIPTION_CHARS:
            notes.append("short_description_retry")
            self._expand_description(page, notes, force=True)
            candidates = self._extract_description_candidates(page)
            candidates.extend(self._extract_section_description_candidates(page))
            candidates.extend(self._extract_provider_description_candidates(page, metrics=metrics))
            best = choose_best_description_candidate(candidates)
            self._update_detail_fallback_description_state(page, metrics=metrics, best_candidate_text=best.text if best else "")
            if best is None:
                if bool(metrics.get("detail_planner_allowed")) and bool(metrics.get("detail_planner_invoked")):
                    metrics["detail_fallback_terminal_reason"] = "detail_page_loaded_but_planner_exhausted"
                    metrics["detail_fallback_page_loaded_but_content_missing"] = True
                    metrics["detail_fallback_degraded_reason"] = (
                        str(metrics.get("detail_fallback_degraded_reason") or "planner_exhausted_without_description")
                    )
                    metrics["extraction_quality"] = _model_dump(
                        self._validate_capture(
                            None,
                            current_url=url,
                            notes=notes,
                            body_text=body_text,
                            packet=packet,
                        )
                    )
                    self._log_progress(
                        "extract_failed detail_planner_exhausted_retry_missing_description_candidate",
                        packet=packet,
                        backend=backend_name,
                    )
                    self._record_terminal_manual_validation_evidence(
                        page,
                        packet,
                        metrics,
                        blocked_reason="detail_page_loaded_but_content_missing",
                    )
                    self._capture_final_terminal_debug_artifacts_if_enabled(
                        page,
                        packet,
                        metrics,
                        blocked_reason="detail_page_loaded_but_content_missing",
                    )
                    return None, "detail_page_loaded_but_content_missing"
                metrics["detail_fallback_degraded_reason"] = (
                    str(metrics.get("detail_fallback_degraded_reason") or "retry_missing_description_candidate")
                )
                metrics["extraction_quality"] = _model_dump(
                    self._validate_capture(
                        None,
                        current_url=url,
                        notes=notes,
                        body_text=body_text,
                        packet=packet,
                    )
                )
                self._log_progress("extract_failed retry_missing_description_candidate", packet=packet, backend=backend_name)
                self._record_terminal_manual_validation_evidence(
                    page,
                    packet,
                    metrics,
                    blocked_reason="detail_page_loaded_but_content_missing",
                )
                self._capture_final_terminal_debug_artifacts_if_enabled(
                    page,
                    packet,
                    metrics,
                    blocked_reason="detail_page_loaded_but_content_missing",
                )
                return None, "detail_page_loaded_but_content_missing"
        if bool(metrics.get("detail_planner_allowed")) and len(best.text) < SHORT_DESCRIPTION_CHARS:
            metrics["detail_fallback_terminal_reason"] = "detail_page_loaded_but_planner_exhausted"
            metrics["detail_fallback_page_loaded_but_content_missing"] = True
            metrics["detail_fallback_degraded_reason"] = (
                str(metrics.get("detail_fallback_degraded_reason") or "planner_exhausted_without_description")
            )
            metrics["extraction_quality"] = _model_dump(
                self._validate_capture(
                    None,
                    current_url=url,
                    notes=notes,
                    body_text=body_text,
                    packet=packet,
                )
            )
            self._log_progress(
                "extract_failed detail_planner_exhausted_short_description",
                packet=packet,
                backend=backend_name,
            )
            self._record_terminal_manual_validation_evidence(
                page,
                packet,
                metrics,
                blocked_reason="detail_page_loaded_but_content_missing",
            )
            self._capture_final_terminal_debug_artifacts_if_enabled(
                page,
                packet,
                metrics,
                blocked_reason="detail_page_loaded_but_content_missing",
            )
            return None, "detail_page_loaded_but_content_missing"

        body_text = page.body_text()
        url = page.current_url() or fallback_url or str(packet.get("target_url") or "")
        title = self._extract_title(page)
        company = self._extract_company(page, url, notes, known_title=title)
        location = self._extract_location(page, title, company, notes)
        best_text = _trim_description_text(best.text)
        notes.append(f"description_selector={best.selector}")
        source = "LinkedIn" if "linkedin.com" in url else self._source_from_url(url, packet)
        capture = ScrapedJobCapture(
            source=source,
            external_id=self._external_id_from_url(url),
            title=title or "Unknown",
            company=company or "Unknown",
            location=location,
            posted_date=None,
            job_url=url,
            raw_description=best_text,
            raw_description_source="browser_dom",
            raw_description_capture_notes="; ".join(dict.fromkeys(notes)) or "dom_capture",
            application_type="external",
            priority=bool(packet.get("priority", False)),
            source_url=str(packet.get("target_url") or url),
        )
        quality = self._validate_capture(capture, current_url=url, notes=notes, body_text=body_text, packet=packet)
        metrics["extraction_quality"] = _model_dump(quality)
        if not quality.valid:
            self._log_progress(
                f"capture_invalid errors={','.join(quality.errors)[:220]} warnings={','.join(quality.warnings)[:220]}",
                packet=packet,
                backend=backend_name,
            )
            return None, "; ".join(quality.errors)
        self._log_progress(
            f"capture_valid title={capture.title[:120]} company={capture.company[:120]} location={capture.location[:120]} description_chars={len(capture.raw_description)}",
            packet=packet,
            backend=backend_name,
        )
        return (capture, None)

    def _dismiss_common_modals(self, page: BrowserSession, notes: List[str]) -> None:
        selectors = [
            "button:has-text('Accept')",
            "button:has-text('I agree')",
            "button:has-text('Close')",
            "button[aria-label='Dismiss']",
            "button[aria-label='Close']",
        ]
        timeout_ms = int(self.scraper_config.get("popup_timeout_ms", 2500))
        selector = page.click_first_visible(selectors, timeout_ms)
        if selector:
            notes.append(f"popup_dismissed={selector}")

    def _expand_description(self, page: BrowserSession, notes: List[str], force: bool = False) -> None:
        before = len(_normalize_text(page.body_text()))
        selector = page.click_first_visible(GENERIC_SHOW_MORE_SELECTORS, 1500)
        if not selector:
            return
        page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
        after = len(_normalize_text(page.body_text()))
        if after > before:
            notes.append("show_more_clicked")
        elif force:
            notes.append("show_more_clicked_without_growth")

    def _wait_for_workday_detail_hydration(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any],
        notes: List[str],
    ) -> None:
        provider = str(metrics.get("detail_surface_provider") or metrics.get("frontend_provider") or "").strip()
        if provider != "Workday" and not bool(metrics.get("workday_detail_force_deterministic_only")):
            return
        for selector in WORKDAY_DETAIL_HYDRATION_SELECTORS:
            text = _normalize_text(page.read_text(selector, timeout_ms=750))
            if len(text) >= SHORT_DESCRIPTION_CHARS:
                return
        wait_ms = min(int(self.scraper_config.get("timeout_seconds", 30) or 30) * 500, 15000)
        elapsed_ms = 0
        interval_ms = 500
        wait_for_timeout = getattr(page, "wait_for_timeout", None)
        if not callable(wait_for_timeout):
            return
        while elapsed_ms < wait_ms:
            wait_for_timeout(interval_ms)
            elapsed_ms += interval_ms
            for selector in WORKDAY_DETAIL_HYDRATION_SELECTORS:
                text = _normalize_text(page.read_text(selector, timeout_ms=750))
                if len(text) >= SHORT_DESCRIPTION_CHARS:
                    notes.append("workday_detail_hydrated")
                    return

    def _workday_detail_ready_text(self, page: BrowserSession) -> tuple[str, str]:
        selectors = list(dict.fromkeys([*WORKDAY_DETAIL_HYDRATION_SELECTORS, *WORKDAY_DETAIL_DESCRIPTION_SELECTORS]))
        best_text = ""
        best_selector = ""
        for selector in selectors:
            text = _trim_description_text(page.read_text(selector, timeout_ms=1000))
            if len(text) > len(best_text):
                best_text = text
                best_selector = selector
            if len(text) >= SHORT_DESCRIPTION_CHARS:
                return text, selector
        return best_text, best_selector

    def _update_detail_fallback_description_state(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any],
        best_candidate_text: str = "",
    ) -> None:
        provider = str(metrics.get("detail_surface_provider") or metrics.get("frontend_provider") or "").strip()
        if provider != "Workday" and not bool(metrics.get("workday_detail_force_deterministic_only")):
            return
        ready_text, selector = self._workday_detail_ready_text(page)
        candidate_text = _trim_description_text(best_candidate_text)
        ready = len(ready_text) >= SHORT_DESCRIPTION_CHARS or len(candidate_text) >= SHORT_DESCRIPTION_CHARS
        metrics["detail_fallback_description_ready"] = bool(ready)
        if ready and selector and not str(metrics.get("detail_fallback_extraction_strategy") or "").strip():
            metrics["detail_fallback_extraction_strategy"] = f"node_ready:{selector}"
        if not ready and not str(metrics.get("detail_fallback_degraded_reason") or "").strip():
            metrics["detail_fallback_degraded_reason"] = "description_not_ready_after_hydration"

    def _should_attempt_workday_detail_salvage(self, metrics: Dict[str, Any], failure_reasons: List[str]) -> bool:
        provider = str(metrics.get("detail_surface_provider") or metrics.get("frontend_provider") or "").strip()
        if provider != "Workday" and not bool(metrics.get("workday_detail_force_deterministic_only")):
            return False
        failure_reason_set = {str(item or "") for item in failure_reasons}
        degraded_reason = str(metrics.get("detail_fallback_degraded_reason") or "").strip()
        if "missing_or_short_description" in failure_reason_set:
            return True
        if not bool(metrics.get("detail_fallback_description_ready")):
            return True
        if degraded_reason == "description_not_ready_after_hydration":
            return True
        if "detail_signals_visible_but_not_extracted" in {
            str(item) for item in metrics.get("planner_missed_opportunity_flags", []) if str(item)
        }:
            return True
        return False

    def _should_bypass_workday_detail_planner(
        self,
        metrics: Dict[str, Any],
        failure_reasons: List[str],
        *,
        packet: Dict[str, Any] | None = None,
        current_url: str = "",
    ) -> bool:
        """Return whether Workday detail extraction should stop after deterministic recovery."""
        failure_reason_set = {str(item or "") for item in failure_reasons}
        if "missing_or_short_description" not in failure_reason_set:
            return False
        provider = str(metrics.get("detail_surface_provider") or metrics.get("frontend_provider") or "").strip()
        if provider == "Workday":
            if bool(metrics.get("workday_detail_force_deterministic_only")):
                return False
            if str(metrics.get("detail_fallback_mode") or "").strip() == "ats_api_browser_detail":
                if not bool(metrics.get("detail_fallback_description_ready")):
                    return True
                if str(metrics.get("detail_fallback_degraded_reason") or "").strip() == "description_not_ready_after_hydration":
                    return True
                if bool(metrics.get("detail_salvage_attempted")) and not bool(metrics.get("detail_salvage_used")):
                    return True
        normalized_current_url = _clean_url_target(current_url)
        source_url = _clean_url_target(packet.get("target_url")) if isinstance(packet, dict) else ""
        if normalized_current_url and "workdayjobs.com" in _hostname_for_url(normalized_current_url):
            normalized_path = urlparse(normalized_current_url).path.casefold()
            if "/job/" in normalized_path:
                return True
        if (
            normalized_current_url
            and source_url
            and "workdayjobs.com" in _hostname_for_url(normalized_current_url)
            and _url_without_fragment_for_compare(normalized_current_url)
            != _url_without_fragment_for_compare(source_url)
        ):
            return True
        return False

    def _detail_salvage_source_for_selector(self, selector: str) -> str:
        normalized = str(selector or "").strip()
        if normalized.startswith("workday_structured:"):
            return "visible_structured_region"
        if normalized.startswith("workday_embedded_data:"):
            return "embedded_data"
        if normalized.startswith("workday_adjacent_content:"):
            return "adjacent_text"
        return ""

    def _workday_detail_salvage_candidates(self, page: BrowserSession) -> List[Dict[str, str]]:
        run_code = getattr(page, "run_code_text", None)
        if not callable(run_code):
            return []
        payload = _parse_json_payload(
            run_code(
                """async (page) => {
                    return JSON.stringify(await page.evaluate(() => {
                        const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                        const visible = (node) => {
                            if (!node || !(node instanceof Element)) return false;
                            const style = window.getComputedStyle(node);
                            if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
                            const rect = node.getBoundingClientRect();
                            return rect.width > 0 && rect.height > 0;
                        };
                        const hasDetailLanguage = (text) => /responsibilit|qualification|what you(?:'ll| will)|about the role|job description|about you|minimum qualifications|preferred qualifications/i.test(text);
                        const looksDescriptive = (text) => text.length >= 400 && hasDetailLanguage(text);
                        const candidates = [];
                        const seen = new Set();
                        const push = (selector, text) => {
                            const normalized = normalize(text);
                            if (!looksDescriptive(normalized)) return;
                            const key = `${selector}::${normalized.slice(0, 160)}`;
                            if (seen.has(key)) return;
                            seen.add(key);
                            candidates.push({ selector, text: normalized });
                        };
                        const structuredSelectors = [
                            '[data-automation-id="jobPostingDescription"]',
                            '[data-automation-id="jobDetails"]',
                            'main',
                            'article',
                            'section',
                            '[role="main"]',
                        ];
                        for (const selector of structuredSelectors) {
                            let nodes = [];
                            try {
                                nodes = Array.from(document.querySelectorAll(selector));
                            } catch {
                                nodes = [];
                            }
                            for (const node of nodes) {
                                if (!visible(node)) continue;
                                const text = normalize(node.innerText || node.textContent || '');
                                if (!looksDescriptive(text)) continue;
                                push(`workday_structured:${selector}`, text);
                                if (candidates.length >= 8) {
                                    return candidates;
                                }
                            }
                        }
                        const collectStrings = (value, path, results) => {
                            if (!value) return;
                            if (typeof value === 'string') {
                                const text = normalize(value);
                                if (text.length >= 250) {
                                    results.push({ path, text });
                                }
                                return;
                            }
                            if (Array.isArray(value)) {
                                value.forEach((item, index) => collectStrings(item, `${path}[${index}]`, results));
                                return;
                            }
                            if (typeof value === 'object') {
                                Object.entries(value).forEach(([key, item]) => collectStrings(item, path ? `${path}.${key}` : key, results));
                            }
                        };
                        const interestingPath = (path) => /description|jobdescription|jobposting|posteddescription|qualifications|responsibilities|about/i.test(path);
                        const scripts = Array.from(document.querySelectorAll('script[type="application/ld+json"],script[type="application/json"],script'));
                        for (const script of scripts) {
                            const raw = normalize(script.textContent || '');
                            if (!raw || raw.length < 250) continue;
                            let parsed = null;
                            try {
                                parsed = JSON.parse(raw);
                            } catch {
                                parsed = null;
                            }
                            if (parsed) {
                                const values = [];
                                collectStrings(parsed, '', values);
                                for (const candidate of values) {
                                    if (!interestingPath(candidate.path) || !looksDescriptive(candidate.text)) continue;
                                    push(`workday_embedded_data:${candidate.path || 'script'}`, candidate.text);
                                    if (candidates.length >= 10) {
                                        return candidates;
                                    }
                                }
                                continue;
                            }
                            if (looksDescriptive(raw) && /description|jobdescription|responsibilities|qualifications/i.test(raw)) {
                                push('workday_embedded_data:raw_script', raw);
                                if (candidates.length >= 10) {
                                    return candidates;
                                }
                            }
                        }
                        const titleNode = document.querySelector('h1,[data-automation-id="jobPostingHeader"],[data-automation-id="jobTitle"]');
                        const applyNode = Array.from(document.querySelectorAll('a,button,[role="button"]')).find((node) => {
                            if (!visible(node)) return false;
                            const text = normalize(node.innerText || node.textContent || node.getAttribute('aria-label') || '');
                            return /apply|submit application|continue/i.test(text);
                        });
                        for (const [label, node] of [['title', titleNode], ['apply', applyNode]]) {
                            if (!node || !(node instanceof Element)) continue;
                            const container = node.closest('main,article,section,div');
                            if (!container || !visible(container)) continue;
                            const text = normalize(container.innerText || container.textContent || '');
                            if (!looksDescriptive(text)) continue;
                            push(`workday_adjacent_content:${label}`, text);
                        }
                        return candidates.slice(0, 10);
                    }));
                }"""
            ),
            fallback=[],
        )
        return [dict(item) for item in payload if isinstance(item, dict) and str(item.get("text") or "").strip()]

    def _detail_navigation_target_key(self, target: str) -> str:
        normalized = str(target or "").strip()
        if normalized.startswith(("http://", "https://")):
            return _url_without_fragment_for_compare(_clean_url_target(normalized))
        return _normalize_text(normalized).casefold()

    def _mark_detail_navigation_target_exhausted(self, metrics: Dict[str, Any], target: str) -> None:
        key = self._detail_navigation_target_key(target)
        if not key:
            return
        exhausted = [str(item) for item in metrics.get("detail_navigation_targets_exhausted", []) if str(item)]
        if key not in exhausted:
            exhausted.append(key)
        metrics["detail_navigation_targets_exhausted"] = exhausted[-24:]

    def _detail_navigation_target_is_exhausted(self, metrics: Dict[str, Any], target: str) -> bool:
        key = self._detail_navigation_target_key(target)
        if not key:
            return False
        exhausted = {str(item) for item in metrics.get("detail_navigation_targets_exhausted", []) if str(item)}
        return key in exhausted

    def _extract_description_candidates(self, page: BrowserSession) -> List[Dict[str, str]]:
        """Probe generic description selectors [candidate extraction] while tolerating reduced-capability page doubles."""

        extract_text_candidates = getattr(page, "extract_text_candidates", None)
        if not callable(extract_text_candidates):
            return []
        return extract_text_candidates(GENERIC_DESCRIPTION_SELECTORS)

    def _extract_provider_description_candidates(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        provider = str(metrics.get("detail_surface_provider") or metrics.get("frontend_provider") or "").strip()
        if provider == "Ashby":
            return page.extract_text_candidates(ASHBY_DETAIL_DESCRIPTION_SELECTORS)
        if provider == "Workday":
            candidates: List[Dict[str, str]] = []
            for selector in list(dict.fromkeys([*WORKDAY_DETAIL_HYDRATION_SELECTORS, *WORKDAY_DETAIL_DESCRIPTION_SELECTORS])):
                text = _trim_description_text(page.read_text(selector, timeout_ms=1000))
                if text:
                    candidates.append({"selector": selector, "text": text})
            shadow_candidates = self._extract_shadow_root_description_candidates(
                page,
                selectors=list(dict.fromkeys([*WORKDAY_DETAIL_HYDRATION_SELECTORS, *WORKDAY_DETAIL_DESCRIPTION_SELECTORS])),
                metrics=metrics,
            )
            candidates.extend(shadow_candidates)
            candidates.extend(page.extract_text_candidates(WORKDAY_DETAIL_DESCRIPTION_SELECTORS))
            return candidates
        return []

    def _extract_shadow_root_description_candidates(
        self,
        page: BrowserSession,
        *,
        selectors: List[str],
        metrics: Dict[str, Any] | None = None,
    ) -> List[Dict[str, str]]:
        run_code = getattr(page, "run_code_text", None)
        if not callable(run_code) or not selectors:
            return []
        rendered_selectors = json.dumps([str(item) for item in selectors if str(item)], ensure_ascii=False)
        payload = _parse_json_payload(
            run_code(
                f"""async (page) => {{
                    const selectors = {rendered_selectors};
                    return JSON.stringify(await page.evaluate((selectorList) => {{
                        const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                        const roots = [];
                        const seen = new Set();
                        const visitRoot = (root) => {{
                            if (!root || seen.has(root)) return;
                            seen.add(root);
                            roots.push(root);
                            const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
                            let node = walker.currentNode;
                            while (node) {{
                                if (node.shadowRoot) visitRoot(node.shadowRoot);
                                node = walker.nextNode();
                            }}
                        }};
                        visitRoot(document);
                        const results = [];
                        const dedupe = new Set();
                        for (const root of roots) {{
                            if (root === document) continue;
                            for (const selector of selectorList) {{
                                let nodes = [];
                                try {{
                                    nodes = Array.from(root.querySelectorAll(selector));
                                }} catch {{
                                    nodes = [];
                                }}
                                for (const node of nodes) {{
                                    const text = normalize(node.innerText || node.textContent || '');
                                    if (!text) continue;
                                    const key = `${{selector}}::${{text.slice(0, 120)}}`;
                                    if (dedupe.has(key)) continue;
                                    dedupe.add(key);
                                    results.push({{ selector: `shadow:${{selector}}`, text }});
                                    if (results.length >= 8) return {{ shadow_detected: true, candidates: results }};
                                }}
                            }}
                        }}
                        return {{ shadow_detected: results.length > 0, candidates: results }};
                    }}, selectors));
                }}"""
            ),
            fallback={},
        )
        if metrics is not None:
            metrics["detail_planner_shadow_dom_checked"] = True
            detected = bool(payload.get("shadow_detected")) if isinstance(payload, dict) else False
            metrics["detail_planner_shadow_dom_detected"] = bool(
                metrics.get("detail_planner_shadow_dom_detected")
            ) or detected
        candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
        return [dict(item) for item in candidates if isinstance(item, dict) and str(item.get("text") or "").strip()]

    def _detail_fallback_seed_candidates(self, metrics: Dict[str, Any]) -> List[Dict[str, str]]:
        payload = metrics.get("_detail_fallback_seed_candidates")
        if not isinstance(payload, list):
            return []
        return [dict(item) for item in payload if isinstance(item, dict) and str(item.get("text") or "").strip()]

    def _detail_like_body_fallback_candidate(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        if not str(metrics.get("detail_fallback_mode") or "").strip():
            return []
        body_text = _trim_description_text(page.body_text())
        if len(body_text) < max(SHORT_DESCRIPTION_CHARS * 2, 500):
            return []
        return [{"selector": "__detail_body_fallback__", "text": body_text}]

    def _extract_section_description_candidates(self, page: BrowserSession) -> List[Dict[str, str]]:
        script = f"""async (page) => {{
            const headingPatterns = {json.dumps(JOB_SECTION_HEADINGS)};
            const stopPatterns = {json.dumps(SECTION_STOP_PATTERNS)};
            return JSON.stringify(await page.evaluate(({{ headingPatterns, stopPatterns }}) => {{
                const shouldMatchHeading = (text) => headingPatterns.some(pattern => text.includes(pattern));
                const trimAtStop = (text) => {{
                    let cut = text.length;
                    const lower = text.toLowerCase();
                    for (const marker of stopPatterns) {{
                        const index = lower.indexOf(marker);
                        if (index > 500 && index < cut) {{
                            cut = index;
                        }}
                    }}
                    return text.slice(0, cut).trim();
                }};
                const headings = Array.from(document.querySelectorAll('h1,h2,h3,h4,[role="heading"],strong,b'));
                const results = [];
                const seen = new Set();
                for (const heading of headings) {{
                    const headingText = (heading.innerText || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    if (!headingText || !shouldMatchHeading(headingText)) continue;
                    const container = heading.closest('section,article,div,main') || heading.parentElement;
                    if (!container) continue;
                    const text = trimAtStop((container.innerText || '').replace(/\\s+/g, ' ').trim());
                    if (!text || text.length < 200) continue;
                    const key = headingText + '::' + text.slice(0, 120);
                    if (seen.has(key)) continue;
                    seen.add(key);
                    results.push({{ selector: `section_heading:${{headingText}}`, text }});
                }}
                return results.slice(0, 6);
            }}, {{ headingPatterns, stopPatterns }}));
        }}"""
        payload = _parse_json_payload(page.run_code_text(script), fallback=[])
        return [item for item in payload if isinstance(item, dict)]

    def _recover_selectors_with_llm(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        notes: List[str],
        *,
        metrics: Dict[str, Any],
    ) -> List[Dict[str, str]]:
        page_state_excerpt = page.snapshot_text(12000)
        runtime = self.curator_llm
        backend = str(runtime.get("backend") or "")
        model_name = str(runtime.get("model") or "")
        if backend in {"", "manual_chat"} or not model_name:
            return []
        try:
            response = self._curator_text_backend_invoker()(
                backend,
                model_name,
                "You are a CSS selector recovery helper. Return JSON only.",
                build_curator_helper_prompt(packet, page_state_excerpt),
                int(runtime.get("timeout_seconds", 120)),
                int(runtime.get("max_output_tokens", 4096)),
                float(runtime.get("temperature", 0.1)),
                base_url=str(runtime.get("base_url") or ""),
                api_key=str(runtime.get("api_key") or ""),
                extra_body=_ollama_runtime_options(runtime),
            )
            _record_llm_metrics(metrics, response.get("metadata"))
            payload = json.loads(str(response.get("text") or "{}"))
            selectors = [str(item).strip() for item in payload.get("selectors", []) if str(item).strip()]
        except Exception:
            return []

        recovered: List[Dict[str, str]] = []
        for selector in selectors[:5]:
            text = _normalize_text(page.read_text(selector, timeout_ms=750))
            if text:
                recovered.append({"selector": selector, "text": text})
                notes.append(f"llm_selector={selector}")
        return recovered

    def _extract_title(self, page: BrowserSession) -> str:
        return self._first_text(page, GENERIC_TITLE_SELECTORS) or _clean_page_title(page.title()) or "Unknown"

    def _company_from_hosted_page_title(self, page_title: str, *, known_title: str = "") -> str:
        """Extract employer branding from hosted job-page titles like `Role @ Company`."""

        normalized_page_title = _clean_page_title(page_title)
        if not normalized_page_title:
            return ""
        match = re.match(r"^(?P<role>.+?)\s+@\s+(?P<company>.+)$", normalized_page_title)
        if not match:
            return ""
        role = _normalize_text(match.group("role"))
        company_fragment = re.split(r"\s+[|•·]\s+", match.group("company"), maxsplit=1)[0]
        raw_company = _normalize_text(company_fragment)
        if (
            raw_company
            and not re.search(r"[\s/_-]", raw_company)
            and re.search(r"[a-z]", raw_company)
            and re.search(r"[A-Z]", raw_company)
        ):
            company = raw_company
        else:
            company = _render_company_candidate(company_fragment)
        normalized_known_title = _normalize_text(known_title)
        if not company:
            return ""
        if normalized_known_title and role and role.casefold() != normalized_known_title.casefold():
            return ""
        if normalized_known_title and company.casefold() == normalized_known_title.casefold():
            return ""
        return company

    def _extract_company(
        self,
        page: BrowserSession,
        url: str,
        notes: List[str],
        *,
        known_title: str = "",
    ) -> str:
        """Resolve employer branding from page selectors, hosted-page titles, ATS routes, and header fallbacks."""

        normalized_known_title = _normalize_text(known_title)
        company = _normalize_text(self._first_text(page, GENERIC_COMPANY_SELECTORS))
        if company and company.casefold() != normalized_known_title.casefold():
            return company
        company = self._company_from_hosted_page_title(page.title() if hasattr(page, "title") else "", known_title=known_title)
        if company:
            notes.append("company_inferred_from_page_title")
            return company
        inferred = self._infer_company_from_url(url)
        if inferred:
            notes.append("company_inferred_from_url")
            return inferred
        header_text = self._header_text(page)
        for line in header_text.splitlines():
            normalized = _normalize_text(line)
            if not normalized or len(normalized) > 80:
                continue
            if normalized.casefold() == normalized_known_title.casefold():
                continue
            if normalized.casefold() in {"careers", "jobs"}:
                continue
            if "job no" in normalized.casefold():
                continue
            if re.search(r"[A-Za-z]", normalized) and normalized.istitle():
                notes.append("company_inferred_from_header")
                return normalized
        return "Unknown"

    def _extract_location(self, page: BrowserSession, title: str, company: str, notes: List[str]) -> str:
        location = self._first_text(page, GENERIC_LOCATION_SELECTORS)
        if location:
            return location
        header_text = self._header_text(page)
        body_text = _normalize_text(page.body_text())
        for line in header_text.splitlines():
            normalized = _normalize_text(line)
            if not normalized:
                continue
            if normalized in {title, company}:
                continue
            if "job no" in normalized.casefold():
                continue
            for pattern in ROLE_LOCATION_PATTERNS:
                match = pattern.search(normalized)
                if match:
                    notes.append("location_inferred_from_header")
                    return _normalize_text(match.group(1) if match.groups() else match.group(0))
        if "multiple locations" in body_text.casefold():
            notes.append("location_inferred_from_body")
            return "Multiple Locations"
        return ""

    def _header_text(self, page: BrowserSession) -> str:
        return page.run_code_text(
            """async (page) => {
                const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                return page.evaluate(() => {
                    const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                    const root = document.querySelector('main, article') || document.body;
                    const nodes = Array.from(root.querySelectorAll('h1,h2,h3,p,span,li,div')).slice(0, 80);
                    const lines = [];
                    for (const node of nodes) {
                        const text = normalize(node.innerText || '');
                        if (!text || text.length > 160) continue;
                        if (lines.includes(text)) continue;
                        lines.push(text);
                        if (lines.length >= 25) break;
                    }
                    return lines.join('\\n');
                });
            }"""
        )

    def _body_excerpt(self, page: BrowserSession, max_chars: int = 2400) -> str:
        return _trim_description_text(page.body_text())[:max_chars]

    def _planner_visual_summary(self, *, step_count: int, current_url: str, page_title: str) -> str:
        parts = [f"step={max(0, int(step_count or 0))}", f"url={current_url[:180]}"]
        if page_title:
            parts.append(f"title={page_title[:120]}")
        return "prior_planner_state " + " ".join(parts)

    def _capture_planner_visual_snapshot(
        self,
        page: BrowserSession,
        *,
        capture_role: str,
        summary: str = "",
    ) -> PlannerVisualSnapshot | None:
        capture = getattr(page, "capture_visual_snapshot", None)
        if not callable(capture):
            return None
        try:
            payload = capture(
                capture_role=capture_role,
                image_format=self.planner_snapshot_format,
                quality=self.planner_snapshot_quality,
                max_bytes=self.planner_multimodal_image_max_bytes,
            )
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        data_base64 = str(payload.get("data_base64") or "").strip()
        mime_type = str(payload.get("mime_type") or "").strip()
        if not data_base64 or not mime_type:
            return None
        try:
            return PlannerVisualSnapshot(
                capture_role=str(payload.get("capture_role") or capture_role),
                mime_type=mime_type,
                width=int(payload.get("width", 0) or 0),
                height=int(payload.get("height", 0) or 0),
                byte_count=int(payload.get("byte_count", 0) or 0),
                summary=summary[:200],
                data_base64=data_base64,
            )
        except Exception:
            return None

    def _planner_llm_context_images(
        self,
        context: NavigationContext | DiscoveryNavigationContext,
        *,
        metrics: Dict[str, Any],
        planner_prefix: str,
        multimodal_enabled: bool,
    ) -> List[Dict[str, Any]]:
        attempted_key = f"{planner_prefix}_multimodal_attempted"
        used_key = f"{planner_prefix}_multimodal_used"
        supported_key = f"{planner_prefix}_multimodal_backend_supported"
        count_key = f"{planner_prefix}_visual_snapshot_count"
        fallback_key = f"{planner_prefix}_visual_fallback_reason"
        metrics[attempted_key] = bool(multimodal_enabled)
        metrics[supported_key] = False
        metrics[used_key] = False
        metrics[count_key] = 0
        metrics[fallback_key] = ""
        if not multimodal_enabled:
            metrics[fallback_key] = "disabled_by_config"
            return []
        backend = str(self.curator_llm.get("backend") or "")
        model_name = str(self.curator_llm.get("model") or "")
        supported = backend_supports_multimodal(backend, model_name)
        metrics[supported_key] = supported
        if not supported:
            metrics[fallback_key] = "backend_model_unsupported"
            return []
        images: List[Dict[str, Any]] = []
        previous_snapshot = getattr(context, "previous_visual_snapshot", None)
        current_snapshot = getattr(context, "current_visual_snapshot", None)
        if self.planner_multimodal_include_previous and self.planner_multimodal_max_images > 1 and previous_snapshot is not None:
            images.append(_model_dump(previous_snapshot))
        if current_snapshot is not None:
            images.append(_model_dump(current_snapshot))
        if self.planner_multimodal_max_images > 0:
            images = images[-self.planner_multimodal_max_images :]
        metrics[count_key] = len(images)
        if images:
            metrics[used_key] = True
        else:
            metrics[fallback_key] = "snapshot_capture_unavailable"
        return images

    def _navigation_context_payload(self, context: NavigationContext) -> Dict[str, Any]:
        return _model_dump_with_exclude(
            context,
            exclude={
                "current_visual_snapshot": {"data_base64"},
                "previous_visual_snapshot": {"data_base64"},
            },
        )

    def _discovery_context_payload(self, context: DiscoveryNavigationContext) -> Dict[str, Any]:
        return _model_dump_with_exclude(
            context,
            exclude={
                "current_visual_snapshot": {"data_base64"},
                "previous_visual_snapshot": {"data_base64"},
            },
        )

    def _planner_state_fingerprint(self, page: BrowserSession) -> str:
        return "|".join(
            [
                page.current_url(),
                _clean_page_title(page.title()),
                _normalize_text(page.snapshot_text(1200))[:400],
                self._body_excerpt(page, max_chars=800)[:400],
            ]
        )

    def _deterministic_failure_reasons(
        self,
        packet: Dict[str, Any],
        url: str,
        best: DescriptionCandidate | None,
        title: str,
        company: str,
        location: str,
        body_text: str,
    ) -> List[str]:
        hostname = _hostname_for_url(url)
        packet_type = str(packet.get("packet_type") or "")
        reasons: List[str] = []
        detail_like = _detail_like_page(url, title, company, best.text if best else "", body_text)
        if any(token in hostname for token in ("linkedin.com", "indeed.com", "glassdoor")) and not detail_like:
            reasons.append("platform_requires_planner")
        if packet_type == "linkedin_query":
            reasons.append("linkedin_query_packet")
        if packet_type == "indeed_query":
            reasons.append("indeed_query_packet")
        if best is None or len(best.text) < SHORT_DESCRIPTION_CHARS:
            reasons.append("missing_or_short_description")
        if title in {"", "Unknown"}:
            reasons.append("missing_title")
        if company in {"", "Unknown"}:
            reasons.append("missing_company")
        if not location and detail_like and _contains_location_signal(body_text):
            reasons.append("missing_recoverable_location")
        return list(dict.fromkeys(reasons))

    def _build_navigation_context(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        known_title: str,
        known_company: str,
        known_location: str,
        description_selector: str,
        prior_actions: List[Dict[str, str]],
        step_count: int,
        notes: List[str],
        backend_name: str,
        fallback_retry: int,
        failure_reasons: List[str],
        search_recovery_attempts: int,
        planner_mode: str = "",
        shadow_dom_hint: str = "",
        previous_visual_snapshot: PlannerVisualSnapshot | None = None,
        previous_visual_summary: str = "",
    ) -> NavigationContext:
        packet_type = str(packet.get("packet_type") or "")
        search_context = ""
        if packet_type in {"linkedin_query", "indeed_query", "career_page"}:
            search_context = str(packet.get("instructions") or "")
        context = NavigationContext(
            packet_id=str(packet.get("packet_id") or ""),
            packet_type=str(packet.get("packet_type") or ""),
            target_url=str(packet.get("target_url") or ""),
            current_url=page.current_url(),
            page_title=_clean_page_title(page.title()),
            snapshot_text=page.snapshot_text(6000),
            header_text=self._header_text(page)[:1800],
            body_excerpt=self._body_excerpt(page),
            known_title=known_title,
            known_company=known_company,
            known_location=known_location,
            description_selector=description_selector,
            hostname=_hostname_for_url(page.current_url() or str(packet.get("target_url") or "")),
            deterministic_failure_reasons=list(failure_reasons),
            search_recovery_attempts=search_recovery_attempts,
            browser_backend=backend_name,
            fallback_retry=fallback_retry,
            search_context=search_context[:600],
            prior_actions=prior_actions[-4:],
            step_count=step_count,
            retry_count=max(0, len(prior_actions) - step_count),
            notes=notes[-8:],
            current_visual_snapshot=self._capture_planner_visual_snapshot(
                page,
                capture_role="current",
                summary=f"current_navigation_state url={page.current_url()[:180]} title={_clean_page_title(page.title())[:120]}",
            ),
            planner_mode=planner_mode,
            shadow_dom_hint=shadow_dom_hint[:200],
            previous_visual_snapshot=previous_visual_snapshot,
            previous_visual_summary=previous_visual_summary[:200],
        )
        context.visible_evidence_summary = self._planner_visible_evidence_summary(context)
        context.surface_belief = self._planner_surface_belief(context)
        return context

    def _plan_navigation(self, context: NavigationContext, metrics: Dict[str, Any]) -> PlannerDecisionAttempt:
        llm_start = time.time()
        runtime = self.curator_llm
        backend = str(runtime.get("backend") or "")
        model_name = str(runtime.get("model") or "")
        metrics["planner_surface_belief"] = context.surface_belief
        metrics["planner_visible_evidence_summary"] = dict(context.visible_evidence_summary or {})
        metrics["planner_candidate_actions"] = self._planner_candidate_actions_snapshot(context)
        if backend in {"", "manual_chat"} or not model_name:
            self._record_planner_phase_timing(metrics, "llm_invoke", llm_start)
            return PlannerDecisionAttempt(None, failure_reason="planner_unavailable", llm_invoked=False)

        system_prompt_parts = [
            "You are the Curator navigation planner for Career Agent.",
            "Return one JSON object only with keys: action, target, reason, expected_outcome, done, confidence.",
            "You do not write or summarize the job description.",
            "You plan one safe browser action at a time for the configured browser runtime to execute.",
            "Allowed actions: navigate, click, wait, run_code, snapshot, extract, external_search, mark_blocked.",
            "Use navigate only for a direct job/detail URL visible in the current page state.",
            "Use click for Playwright selector targets such as button:has-text('Show more') or .selector.",
            "Use extract when a selector should be read as text.",
            "Use run_code only for small deterministic page-inspection snippets.",
            "Use external_search only as a last resort when employer-site navigation failed; at most two provider-backed external search attempts are allowed per packet.",
            "Use mark_blocked when auth, anti-bot, or a login wall prevents reliable capture.",
            "Prefer title/company/location metadata plus the deepest job-description subtree.",
            "Prefer canonical job-detail pages over listings, company marketing pages, footers, and recommendation rails.",
            "If the page already has a canonical detail URL, complete title/company metadata, and a valid full description, do not escalate further.",
            "Missing location alone is not a reason to escalate unless visible page text clearly exposes recoverable location signals.",
            "When navigation or external search recovery reaches a better detail page, treat that recovered URL as the authoritative job_url.",
            "Identify detail pages using title, company, location, requisition/apply signals, and long responsibilities or qualifications content.",
            "Dismiss cookie or simple closeable modals before reading content.",
            "Reject recommendation rails, footers, similar-jobs blocks, cookie/login content, and pages dominated by bot or security challenges.",
            "If bot protection, CAPTCHA, verify-human, security checks, or access-denied pages appear, return mark_blocked immediately.",
            "If the page already looks complete enough for deterministic extraction, return snapshot with done=true.",
        ]
        if bool(metrics.get("detail_planner_allowed")):
            system_prompt_parts.extend(
                [
                    "This is a detail-only planner pass on a known job detail page.",
                    "Do not navigate to board, home, search, careers hub, or external recovery targets.",
                    "Do not use external_search in detail-only mode.",
                    "Prefer click, wait, extract, run_code, or snapshot actions that enrich the current detail page only.",
                    "If visible content appears present but normal DOM text seems empty, explicitly check whether the description is inside a Shadow DOM or shadow-root-hosted subtree before concluding content is missing.",
                ]
            )
        system_prompt = "\n".join(system_prompt_parts)
        user_message = "\n".join(
            [
                "Current navigation context:",
                json.dumps(self._navigation_context_payload(context), ensure_ascii=False, separators=(",", ":")),
                "",
                "Respond with JSON only.",
            ]
        )
        images = self._planner_llm_context_images(
            context,
            metrics=metrics,
            planner_prefix="planner",
            multimodal_enabled=self.planner_multimodal_enabled,
        )
        try:
            response = self._invoke_curator_llm_with_debug(
                stage="planner",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                metrics=metrics,
                failure_reason_prefix="planner_backend_error",
                packet_id=context.packet_id,
                packet_type=context.packet_type,
                target_url=context.target_url,
                current_url=context.current_url,
                images=images,
            )
            metrics["planner_invoked"] = True
            metadata = response.get("metadata")
            _record_llm_metrics(metrics, metadata)
            _append_llm_usage_snapshot(
                metrics,
                "planner_llm_calls",
                {
                    **_llm_usage_snapshot(metadata, phase="planner", step=int(context.step_count or 0) + 1),
                    "multimodal_used": bool(metadata.get("multimodal_used")),
                    "visual_snapshot_count": int(metadata.get("visual_snapshot_count", len(images)) or 0),
                    **_llm_runtime_snapshot(runtime),
                },
            )
            raw_text = str(response.get("text") or "").strip()
            if not raw_text:
                self._record_curator_llm_debug_capture(
                    stage="planner",
                    runtime=runtime,
                    system_prompt=system_prompt,
                    user_message=user_message,
                    failure_reason="planner_no_decision",
                    metrics=metrics,
                    packet_id=context.packet_id,
                    packet_type=context.packet_type,
                    target_url=context.target_url,
                    current_url=context.current_url,
                    metadata=metadata if isinstance(metadata, dict) else None,
                    images=images,
                )
                self._record_planner_phase_timing(metrics, "llm_invoke", llm_start)
                return PlannerDecisionAttempt(None, failure_reason="planner_no_decision", llm_invoked=True)
            if raw_text.startswith("```"):
                raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL).strip()
            if not raw_text.startswith("{"):
                match = re.search(r"\{.*\}", raw_text, re.DOTALL)
                raw_text = match.group(0) if match else raw_text
            try:
                payload = json.loads(raw_text)
            except Exception:
                self._record_curator_llm_debug_capture(
                    stage="planner",
                    runtime=runtime,
                    system_prompt=system_prompt,
                    user_message=user_message,
                    failure_reason="planner_invalid_json",
                    metrics=metrics,
                    packet_id=context.packet_id,
                    packet_type=context.packet_type,
                    target_url=context.target_url,
                    current_url=context.current_url,
                    response_text=raw_text,
                    metadata=metadata if isinstance(metadata, dict) else None,
                    images=images,
                )
                self._record_planner_phase_timing(metrics, "llm_invoke", llm_start)
                return PlannerDecisionAttempt(None, failure_reason="planner_invalid_json", llm_invoked=True)
            try:
                decision = _model_validate(NavigationDecision, payload)
            except Exception:
                self._record_curator_llm_debug_capture(
                    stage="planner",
                    runtime=runtime,
                    system_prompt=system_prompt,
                    user_message=user_message,
                    failure_reason="planner_invalid_schema",
                    metrics=metrics,
                    packet_id=context.packet_id,
                    packet_type=context.packet_type,
                    target_url=context.target_url,
                    current_url=context.current_url,
                    response_text=raw_text,
                    metadata=metadata if isinstance(metadata, dict) else None,
                    images=images,
                )
                self._record_planner_phase_timing(metrics, "llm_invoke", llm_start)
                return PlannerDecisionAttempt(None, failure_reason="planner_invalid_schema", llm_invoked=True)
        except Exception as exc:
            self._record_planner_phase_timing(metrics, "llm_invoke", llm_start)
            return PlannerDecisionAttempt(
                None,
                failure_reason=_llm_exception_reason("planner_backend_error", exc, max_chars=160),
                llm_invoked=False,
            )
        self._record_planner_phase_timing(metrics, "llm_invoke", llm_start)
        if decision.action not in PLANNER_ACTIONS:
            return PlannerDecisionAttempt(None, failure_reason="planner_invalid_action", llm_invoked=True)
        metrics["planner_action_rationale"] = decision.reason[:200]
        return PlannerDecisionAttempt(decision, failure_reason="", llm_invoked=True)

    def _execute_navigation_decision(
        self,
        page: BrowserSession,
        decision: NavigationDecision,
        notes: List[str],
        *,
        backend_name: str,
        step: int,
        packet: Dict[str, Any],
        known_title: str,
        known_company: str,
        known_location: str,
        search_recovery_attempts: int,
        metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        detail_only_mode = bool(metrics.get("detail_planner_allowed"))
        if decision.action == "snapshot":
            notes.append("planner_snapshot")
            return {"status": "ok"}
        if decision.action == "wait":
            page.wait_for_timeout(1000)
            notes.append("planner_wait")
            return {"status": "ok"}
        if decision.action == "navigate":
            if detail_only_mode:
                metrics["planner_blocked_action_reason"] = "detail_planner_navigation_blocked"
                self._mark_detail_navigation_target_exhausted(metrics, decision.target)
                return {"status": "invalid", "reason": "detail_planner_navigation_blocked"}
            target = _clean_url_target(decision.target)
            current = _url_without_fragment_for_compare(page.current_url())
            if target:
                target_kind = "unknown"
                board_url = _clean_url_target(metrics.get("planner_detail_board_url")) if isinstance(metrics, dict) else ""
                detail_job_url = _clean_url_target(metrics.get("planner_detail_job_url")) if isinstance(metrics, dict) else ""
                if target and board_url and _url_without_fragment_for_compare(target) == _url_without_fragment_for_compare(board_url):
                    target_kind = "board_url"
                elif target and detail_job_url and _url_without_fragment_for_compare(target) == _url_without_fragment_for_compare(detail_job_url):
                    target_kind = "detail_url"
                elif target and _url_without_fragment_for_compare(target) == current:
                    target_kind = "same_url"
                metrics["planner_target_kind"] = target_kind
                detail_fallback_mode = str(metrics.get("detail_fallback_mode") or "")
                current_is_detail_like = bool(
                    detail_job_url and _url_without_fragment_for_compare(current) == _url_without_fragment_for_compare(detail_job_url)
                ) or self._current_surface_detail_like(page, packet)
                if detail_fallback_mode and current_is_detail_like and target_kind == "board_url":
                    metrics["detail_fallback_guard_triggered"] = True
                    metrics["detail_fallback_terminal_reason"] = "ats_detail_fallback_loop_blocked"
                    metrics["planner_blocked_action_reason"] = "ats_detail_fallback_board_navigation_blocked"
                    self._mark_detail_navigation_target_exhausted(metrics, target)
                    self._log_progress(
                        f"planner_action_rejected_detail_fallback action=navigate target_kind={target_kind} target={target[:160]}",
                        packet=packet,
                        backend=backend_name,
                        step=step,
                    )
                    return {"status": "blocked", "reason": "ats_detail_fallback_loop_blocked"}
                if str(metrics.get("planner_detail_mode") or "") == "workday_session_detail" and target_kind == "board_url":
                    metrics["planner_blocked_action_reason"] = "workday_detail_mode_board_navigation_blocked"
                    metrics["planner_repeated_target_count"] = int(metrics.get("planner_repeated_target_count", 0) or 0) + 1
                    self._mark_detail_navigation_target_exhausted(metrics, target)
                    self._log_progress(
                        f"planner_action_rejected_detail_mode action=navigate target_kind={target_kind} target={target[:160]}",
                        packet=packet,
                        backend=backend_name,
                        step=step,
                    )
                    if int(metrics.get("planner_repeated_target_count", 0) or 0) >= 2:
                        self._log_progress(
                            f"planner_repeated_target_blocked target={target[:160]} count={int(metrics.get('planner_repeated_target_count', 0) or 0)}",
                            packet=packet,
                            backend=backend_name,
                            step=step,
                        )
                        return {"status": "blocked", "reason": "repeated_board_navigation_during_detail"}
                    return {"status": "invalid", "reason": "workday_detail_mode_board_navigation_blocked"}
                if _url_without_fragment_for_compare(target) == current:
                    return {"status": "invalid", "reason": "planner_attempted_self_navigation"}
                page.navigate(target)
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                notes.append(f"planner_navigate={target}")
                return {"status": "ok"}
            return {"status": "invalid"}
        if decision.action == "click":
            before = self._planner_state_fingerprint(page)
            selector = page.click_first_visible([decision.target], 1200) if decision.target else None
            if selector:
                after = self._planner_state_fingerprint(page)
                if after != before:
                    notes.append(f"planner_click={selector}")
                    return {"status": "ok", "state_changed": True}
                notes.append(f"planner_click_no_mutation={selector}")
                return {"status": "invalid", "state_changed": False}
            return {"status": "invalid"}
        if decision.action == "extract":
            if not decision.target:
                return {"status": "invalid"}
            text = _normalize_text(page.read_text(decision.target) or "")
            if not text:
                return {"status": "invalid"}
            notes.append(f"planner_extract={decision.target}")
            return {"status": "ok", "candidate": {"selector": decision.target, "text": text}}
        if decision.action == "run_code":
            if not decision.target:
                return {"status": "invalid"}
            output = _normalize_text(page.run_code_text(decision.target))
            if not output:
                return {"status": "invalid"}
            notes.append("planner_run_code")
            return {"status": "ok", "code_output": output}
        if decision.action == "external_search":
            if detail_only_mode:
                metrics["planner_blocked_action_reason"] = "detail_planner_external_search_blocked"
                return {"status": "invalid", "reason": "detail_planner_external_search_blocked"}
            if search_recovery_attempts >= self.search_recovery_max_attempts:
                return {"status": "invalid"}
            if not _is_navigation_heavy_packet(packet):
                return {"status": "invalid"}
            if metrics.get("bot_detection_detected"):
                return {"status": "blocked", "reason": "bot_detection_blocked"}
            queries = self._search_recovery_queries(packet, known_title, known_company, known_location, page.current_url())
            if search_recovery_attempts >= len(queries):
                return {"status": "invalid"}
            query = _normalize_text(decision.target) or queries[search_recovery_attempts]
            metrics["search_recovery_used"] = True
            metrics["search_recovery_attempts"] = int(metrics.get("search_recovery_attempts", 0) or 0) + 1
            metrics["search_recovery_queries"] = list(dict.fromkeys([*list(metrics.get("search_recovery_queries") or []), query]))
            results = self._search_provider_search(query)
            candidate_url = self._pick_search_recovery_candidate_url(results, packet)
            notes.append(f"planner_external_search={query}")
            if not candidate_url:
                return {"status": "invalid"}
            page.navigate(candidate_url)
            page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            metrics["search_recovery_success"] = True
            notes.append(f"planner_external_candidate={candidate_url}")
            return {"status": "ok", "state_changed": True}
        if decision.action == "mark_blocked":
            notes.append("planner_mark_blocked")
            return {"status": "blocked", "reason": decision.reason or "planner_marked_blocked"}
        return {"status": "invalid"}

    def _search_recovery_queries(
        self,
        packet: Dict[str, Any],
        known_title: str,
        known_company: str,
        known_location: str,
        current_url: str,
    ) -> List[str]:
        role = _normalize_text(known_title) or _normalize_text(packet.get("query"))
        company = _normalize_text(known_company) or _normalize_text(packet.get("company")) or self._infer_company_from_url(current_url) or "employer"
        location = _normalize_text(known_location) or _normalize_text(packet.get("location"))
        base_terms = " ".join(part for part in [company, role, location] if part)
        hostname = _hostname_for_url(current_url or str(packet.get("target_url") or ""))
        domain_hint = ""
        if "workday" in hostname:
            domain_hint = "site:myworkdayjobs.com"
        elif "greenhouse" in hostname:
            domain_hint = "site:greenhouse.io/jobs"
        elif "lever" in hostname:
            domain_hint = "site:jobs.lever.co"
        elif "ashby" in hostname:
            domain_hint = "site:jobs.ashbyhq.com"
        elif hostname:
            domain_hint = f"site:{hostname}"
        queries = [
            _normalize_text(f"{base_terms} careers"),
            _normalize_text(f"{base_terms} {domain_hint}"),
        ]
        return [query for query in queries if query]

    def _pick_search_recovery_candidate_url(self, results: List[Dict[str, str]], packet: Dict[str, Any]) -> str:
        target_url = str(packet.get("target_url") or "")
        company_domain = _normalized_hostname_for_compare(target_url)
        best_url = ""
        best_score = 0.0
        for item in results:
            href = str(item.get("url") or item.get("href") or "")
            if not href:
                continue
            href_host = _hostname_for_url(href)
            if href_host.endswith("google.com") or href_host.endswith(".google.com"):
                continue
            score, _, rejected_reason = self._assess_board_recovery_url(href, company_domain)
            if rejected_reason:
                continue
            if score > best_score:
                best_score = score
                best_url = href
        return best_url

    def _run_navigation_planner(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        notes: List[str],
        known_title: str,
        known_company: str,
        known_location: str,
        description_selector: str,
        metrics: Dict[str, Any],
        backend_name: str,
        fallback_retry: int,
        failure_reasons: List[str],
    ) -> Dict[str, Any]:
        metrics["planner_attempted"] = True
        history: List[Dict[str, str]] = []
        state_visits: Dict[str, int] = {}
        recovered: List[Dict[str, str]] = []
        stop_reason = "completed"
        last_no_progress_action = ""
        no_progress_repeats = 0
        previous_visual_snapshot: PlannerVisualSnapshot | None = None
        previous_visual_summary = ""
        for step in range(self.planner_max_steps):
            bot_status = self._check_bot_detection(page)
            self._record_bot_detection_metrics(metrics, bot_status)
            if bot_status.get("detected"):
                stop_reason = "bot_detection_blocked"
                metrics["planner_stop_reason"] = stop_reason
                metrics["planner_stop_reason_detail"] = str(bot_status.get("reason") or stop_reason)
                return {"blocked_reason": str(bot_status.get("reason") or stop_reason), "candidates": recovered, "stop_reason": stop_reason}
            context_start = time.time()
            context = self._build_navigation_context(
                page,
                packet,
                known_title=known_title,
                known_company=known_company,
                known_location=known_location,
                description_selector=description_selector,
                prior_actions=history,
                step_count=step,
                notes=notes,
                backend_name=backend_name,
                fallback_retry=fallback_retry,
                failure_reasons=failure_reasons,
                search_recovery_attempts=int(metrics.get("search_recovery_attempts", 0) or 0),
                planner_mode=str(metrics.get("planner_detail_mode") or ""),
                shadow_dom_hint="shadow_dom_possible_for_visible_workday_detail"
                if str(metrics.get("detail_surface_provider") or "") == "Workday"
                else "",
                previous_visual_snapshot=previous_visual_snapshot,
                previous_visual_summary=previous_visual_summary,
            )
            if context.current_visual_snapshot is not None:
                previous_visual_snapshot = context.current_visual_snapshot
                previous_visual_summary = self._planner_visual_summary(
                    step_count=step + 1,
                    current_url=context.current_url,
                    page_title=context.page_title,
                )
            self._record_planner_phase_timing(metrics, "context_build", context_start)
            fingerprint = self._planner_state_fingerprint(page)
            visit_count = state_visits.get(fingerprint, 0) + 1
            state_visits[fingerprint] = visit_count
            if visit_count > 2:
                notes.append("planner_repeated_state")
                stop_reason = "repeated_state"
                metrics["planner_stop_reason_detail"] = "planner_repeated_state"
                self._record_planner_missed_opportunity_flags(metrics, context, None)
                break
            plan_attempt = self._plan_navigation(context, metrics)
            decision = plan_attempt.decision
            if decision is None:
                failure_reason = plan_attempt.failure_reason or "planner_no_decision"
                metrics["planner_failure_reason"] = failure_reason
                metrics["planner_stop_reason_detail"] = failure_reason
                self._log_progress(
                    f"planner_no_decision reason={failure_reason}",
                    packet=packet,
                    backend=backend_name,
                    step=step + 1,
                )
                stop_reason = failure_reason
                self._record_planner_missed_opportunity_flags(metrics, context, None)
                break
            self._record_planner_missed_opportunity_flags(metrics, context, decision)
            metrics["planner_steps"] += 1
            metrics["planner_actions"].append(
                {
                    "action": decision.action,
                    "target": decision.target,
                    "reason": decision.reason[:160],
                }
            )
            history.append(
                {
                    "action": decision.action,
                    "target": decision.target,
                    "reason": decision.reason[:120],
                }
            )
            self._log_progress(
                f"planner_decision action={decision.action} target={decision.target[:160]} done={decision.done} confidence={decision.confidence:.2f}",
                packet=packet,
                backend=backend_name,
                step=step + 1,
            )
            if decision.action == "navigate" and self._detail_navigation_target_is_exhausted(metrics, decision.target):
                notes.append("planner_exhausted_navigation_target")
                stop_reason = "exhausted_navigation_target"
                metrics["planner_stop_reason_detail"] = "detail_navigation_target_exhausted"
                metrics["planner_blocked_action_reason"] = "detail_navigation_target_exhausted"
                self._log_progress(
                    f"planner_navigation_target_exhausted target={decision.target[:160]}",
                    packet=packet,
                    backend=backend_name,
                    step=step + 1,
                )
                break
            search_attempts_before = int(metrics.get("search_recovery_attempts", 0) or 0)
            execute_start = time.time()
            outcome = self._execute_navigation_decision(
                page,
                decision,
                notes,
                backend_name=backend_name,
                step=step + 1,
                packet=packet,
                known_title=known_title,
                known_company=known_company,
                known_location=known_location,
                search_recovery_attempts=search_attempts_before,
                metrics=metrics,
            )
            self._record_planner_phase_timing(metrics, "action_execute", execute_start)
            post_eval_start = time.time()
            if decision.action != "snapshot":
                metrics["action_count"] += 1
            if decision.target:
                metrics["selected_targets"].append(decision.target)
            if outcome.get("candidate"):
                recovered.append(dict(outcome["candidate"]))
            self._log_progress(
                f"planner_outcome status={str(outcome.get('status') or '')} candidate={bool(outcome.get('candidate'))} reason={str(outcome.get('reason') or '')[:180]} search_attempts={int(metrics.get('search_recovery_attempts', 0) or 0)}",
                packet=packet,
                backend=backend_name,
                step=step + 1,
            )
            self._record_planner_phase_timing(metrics, "post_action_evaluate", post_eval_start)
            if outcome.get("status") == "blocked":
                stop_reason = "blocked"
                metrics["planner_stop_reason"] = stop_reason
                metrics["planner_stop_reason_detail"] = str(outcome.get("reason") or "planner_marked_blocked")
                return {"blocked_reason": outcome.get("reason"), "candidates": recovered, "stop_reason": stop_reason}
            post_fingerprint = self._planner_state_fingerprint(page)
            action_fingerprint = f"{decision.action}|{decision.target}"
            if post_fingerprint == fingerprint:
                if action_fingerprint == last_no_progress_action:
                    no_progress_repeats += 1
                else:
                    last_no_progress_action = action_fingerprint
                    no_progress_repeats = 1
                if no_progress_repeats >= 2:
                    notes.append("planner_repeated_action")
                    stop_reason = "repeated_action"
                    metrics["planner_stop_reason_detail"] = "planner_repeated_action"
                    break
            else:
                last_no_progress_action = ""
                no_progress_repeats = 0
            if decision.done:
                stop_reason = "done"
                metrics["planner_stop_reason_detail"] = "planner_done"
                break
        else:
            stop_reason = "step_cap_reached"
        metrics["planner_stop_reason"] = stop_reason
        if not str(metrics.get("planner_stop_reason_detail") or "").strip():
            metrics["planner_stop_reason_detail"] = stop_reason
        if bool(metrics.get("detail_planner_allowed")) and not str(metrics.get("detail_planner_stop_reason") or "").strip():
            metrics["detail_planner_stop_reason"] = str(metrics.get("planner_stop_reason_detail") or stop_reason)
        return {"blocked_reason": None, "candidates": recovered, "stop_reason": stop_reason}

    def _validate_capture(
        self,
        capture: ScrapedJobCapture | None,
        *,
        current_url: str,
        notes: List[str],
        body_text: str,
        packet: Dict[str, Any] | None = None,
    ) -> ExtractionQualitySummary:
        errors: List[str] = []
        warnings: List[str] = []
        normalized_body = _normalize_text(body_text)
        description = _normalize_text(capture.raw_description if capture else "")
        raw_description_source = str(capture.raw_description_source if capture else "")
        is_api_capture = raw_description_source == "employer_api"
        company_inferred = any(note.startswith("company_inferred") for note in notes)
        location_recoverable = _contains_location_signal(normalized_body)
        detail_signals = _detail_signals_for_capture(capture, normalized_body)
        strong_detail_signal_present = bool(
            "jobposting_schema" in detail_signals
            or "external_id" in detail_signals
            or "role_metadata_block" in detail_signals
            or ("apply_or_req" in detail_signals and ("role_title" in detail_signals or "detail_url" in detail_signals))
            or (
                "detail_url" in detail_signals
                and "role_title" in detail_signals
                and ("title_company_location" in detail_signals or "title_company" in detail_signals)
            )
        )
        detail_signal_present = strong_detail_signal_present
        packet_type = str((packet or {}).get("packet_type") or "")
        allow_external_manual_detail = (
            packet_type == "manual_url"
            and _looks_like_social_host(current_url)
            and _likely_job_detail_url(current_url)
            and strong_detail_signal_present
        )
        fragment_only_careers_home = (
            bool(urlparse(current_url).fragment)
            and _career_surface_url(current_url)
            and not _likely_job_detail_url(current_url)
        )
        non_job_url_reason = "" if allow_external_manual_detail else self._non_job_capture_reason(current_url)
        boilerplate_tail_detected = any(
            description.casefold().endswith(marker) or f" {marker}" in description[-200:].casefold()
            for marker in SECTION_STOP_PATTERNS
        )
        min_description_chars = API_SHORT_DESCRIPTION_CHARS if is_api_capture else SHORT_DESCRIPTION_CHARS
        if capture is None:
            errors.append("missing_capture")
        else:
            if capture.title in {"", "Unknown"}:
                errors.append("missing_title")
            if capture.company in {"", "Unknown"}:
                errors.append("missing_company")
            else:
                lowered_company = capture.company.casefold()
                if any(
                    lowered_company.startswith(p) or lowered_company == p.strip()
                    for p in COMPANY_UI_NOISE_PATTERNS
                ):
                    errors.append("company_ui_noise")
                if capture.title and capture.company.strip() == capture.title.strip():
                    errors.append("company_matches_title")
            if len(description) < min_description_chars:
                errors.append("description_too_short")
            if not capture.location:
                if location_recoverable:
                    errors.append("missing_recoverable_location")
                else:
                    warnings.append("missing_location")
            if (
                _looks_like_landing_title(capture.title, capture.company)
                and (fragment_only_careers_home or not _likely_job_detail_url(current_url))
                and not strong_detail_signal_present
            ):
                errors.append("landing_page_impersonating_job")
            if non_job_url_reason:
                errors.append(non_job_url_reason)
            if not strong_detail_signal_present:
                errors.append("missing_detail_signals")
            if boilerplate_tail_detected:
                if is_api_capture:
                    warnings.append("boilerplate_tail_detected")
                else:
                    errors.append("boilerplate_tail_detected")
            if company_inferred:
                company_val = capture.company.casefold() if capture.company else ""
                if any(p in company_val for p in COMPANY_UI_NOISE_PATTERNS):
                    errors.append("company_inferred_noise")
                else:
                    warnings.append("company_inferred")
        return ExtractionQualitySummary(
            valid=not errors,
            errors=errors,
            warnings=warnings,
            description_chars=len(description),
            boilerplate_tail_detected=boilerplate_tail_detected,
            location_recoverable=location_recoverable,
            company_inferred=company_inferred,
            detail_signal_present=detail_signal_present,
            detail_signals=detail_signals,
        )

    def _non_job_capture_reason(self, current_url: str) -> str:
        if _looks_like_social_host(current_url):
            return "external_non_employer_link"
        if _is_career_taxonomy_url(current_url):
            return "career_taxonomy_page"
        if _is_marketing_editorial_url(current_url):
            return "marketing_editorial_page"
        return ""

    def _first_text(self, page: BrowserSession, selectors: List[str]) -> str | None:
        """Return the first matching text [best-effort selector probe] without forcing every lightweight page double to implement it."""

        first_text = getattr(page, "first_text", None)
        if not callable(first_text):
            return None
        return first_text(selectors, timeout_ms=500)

    def _external_id_from_url(self, url: str) -> str | None:
        match = re.search(r"/jobs/view/(\d+)", url)
        if match:
            return match.group(1)
        tail = url.rstrip("/").split("/")[-1]
        return tail or None

    def _source_from_url(self, url: str, packet: Dict[str, Any]) -> str:
        parsed = urlparse(url)
        hostname = parsed.netloc.casefold()
        if "workday" in hostname:
            return "Workday"
        if "greenhouse" in hostname:
            return "Greenhouse"
        if "lever" in hostname:
            return "Lever"
        if "ashby" in hostname:
            return "Ashby"
        if "smartrecruiters" in hostname:
            return "SmartRecruiters"
        if packet.get("source"):
            return str(packet["source"])
        return hostname or "curator"

    def _infer_company_from_url(self, url: str) -> str | None:
        """Infer employer branding from ATS route context or a non-hosted employer hostname."""

        route_company = _company_from_ats_route(classify_ats_route(url))
        if route_company:
            return route_company
        hostname = urlparse(url).netloc.casefold()
        if not hostname:
            return None
        if any(token in hostname for token in ("workday", "greenhouse", "lever", "ashby", "linkedin", "indeed", "glassdoor")):
            return None
        labels = [label for label in hostname.split(".") if label not in {"www", "careers", "jobs"}]
        if not labels:
            return None
        return labels[0].replace("-", " ").title()

    def _linkedin_sleep(self) -> None:
        minimum = int(self.scraper_config.get("linkedin_min_sleep_ms", 1200))
        maximum = int(self.scraper_config.get("linkedin_max_sleep_ms", 2400))
        if maximum < minimum:
            maximum = minimum
        time.sleep(random.randint(minimum, maximum) / 1000.0)
