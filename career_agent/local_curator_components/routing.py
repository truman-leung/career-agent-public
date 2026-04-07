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
"""Internal Curator routing implementation."""

from __future__ import annotations

import html as html_lib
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
from .facade import install_local_curator_exports


install_local_curator_exports(
    globals(),
    _local_curator_models,
    _local_curator_helpers,
    _local_curator_traces,
)

class LocalCuratorRoutingMixin:
    def _discovery_target_is_generic_prompt(self, text: str) -> bool:
        """Reject generic hero-prompt targets unless they resolve to a stronger ATS/detail destination."""
        normalized = _normalize_text(text).casefold()
        if not normalized:
            return False
        return normalized in {
            "join our team",
            "find what you're looking for",
            "let's go",
            "skip the line",
        }

    def _routed_surface_should_use_listing_discovery(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
    ) -> bool:
        if str(packet.get("packet_type") or "") != "career_page":
            return False
        if not bool(metrics.get("routing_surface_changed")):
            return False
        if str(metrics.get("routing_handoff_result") or "") not in {"navigated", "same_surface_unlock"}:
            return False
        if str(metrics.get("routing_target_kind") or "") not in {"board_entry", "category"}:
            return False
        return not self._current_surface_detail_like(page, packet)

    def _discovery_target_disallowed(self, text: str, href: str = "") -> bool:
        haystack = " ".join(part for part in (_normalize_text(text).casefold(), str(href or "").casefold()) if part)
        return any(pattern in haystack for pattern in DISCOVERY_DISALLOWED_TARGET_PATTERNS)

    def _discovery_click_target_allowed(self, page: BrowserSession, packet: Dict[str, Any], target: str) -> bool:
        """Return whether a discovery click target is safe and worth attempting."""
        normalized_target = _normalize_text(target).casefold()
        if not normalized_target or self._discovery_target_disallowed(target):
            return False
        current_url_getter = getattr(page, "current_url", None)
        current_url_value = current_url_getter() if callable(current_url_getter) else packet.get("target_url")
        current_url = _clean_url_target(current_url_value)
        route_nodes: List[Dict[str, Any]] = []
        if hasattr(page, "run_code_text"):
            route_nodes = self._career_page_route_nodes(page)
        if not route_nodes:
            return not self._discovery_target_is_generic_prompt(target)
        matched_target = False
        for candidate in route_nodes:
            text = _normalize_text(candidate.get("text"))
            if text.casefold() != normalized_target:
                continue
            matched_target = True
            href = str(candidate.get("href") or "")
            resolved_href = self._resolve_routing_target_url(page, href)
            if self._discovery_target_disallowed(text, resolved_href or href):
                return False
            if current_url and resolved_href:
                if resolved_href == current_url:
                    return False
                if _same_url_without_fragment(resolved_href, current_url):
                    fragment = urlparse(resolved_href).fragment
                    if not fragment or not _looks_like_structured_job_tail(fragment):
                        return False
            if (
                self._discovery_target_is_generic_prompt(text)
                and not (_ats_platform_from_url(resolved_href) or _likely_job_detail_url(resolved_href))
                and (not resolved_href or _same_url_without_fragment(resolved_href, current_url))
            ):
                return False
            if _ats_platform_from_url(resolved_href) or _likely_job_detail_url(resolved_href):
                return True
            if self._routing_category_score(
                text,
                resolved_href or href,
                career_context=bool(candidate.get("career_context")),
                board_hint=any(phrase in text.casefold() for phrase in BOARD_ENTRY_MEDIUM_PHRASES),
                ats_hint=False,
            ) >= 11.0:
                return True
            relevance_skip = self._listing_relevance_skip_reason(
                ListingCandidate(href=resolved_href or href, text=text),
                packet,
            )
            if not relevance_skip and bool(candidate.get("career_context")) and not bool(candidate.get("nav_like")):
                return True
        return not matched_target and not self._discovery_target_is_generic_prompt(target)

    def _same_surface_unlock_signature(self, page: BrowserSession) -> Dict[str, Any]:
        payload = self._effective_surface_signature(page)
        return {
            "visible_link_count": int(payload.get("visible_link_count", 0) or 0),
            "meaningful_link_count": int(payload.get("meaningful_link_count", 0) or 0),
            "context_enriched_count": int(payload.get("context_enriched_count", 0) or 0),
            "generic_label_count": int(payload.get("generic_label_count", 0) or 0),
            "has_job_container": bool(payload.get("has_job_container")),
        }

    def _wait_for_same_surface_unlock(
        self,
        page: BrowserSession,
        before: Dict[str, Any],
        *,
        packet: Dict[str, Any] | None = None,
        backend_name: str = "",
    ) -> bool:
        deadline = time.monotonic() + (ANCHOR_SETTLE_TIMEOUT_MS / 1000.0)
        before_count = int(before.get("visible_link_count", 0) or 0)
        before_meaningful_count = int(before.get("meaningful_link_count", 0) or 0)
        before_has_job = bool(before.get("has_job_container"))
        while time.monotonic() < deadline:
            after = self._same_surface_unlock_signature(page)
            visible_after = int(after.get("visible_link_count", 0) or 0)
            meaningful_after = int(after.get("meaningful_link_count", 0) or 0)
            if visible_after >= before_count + MATERIAL_DOM_MUTATION_THRESHOLD:
                if packet is not None and backend_name:
                    self._log_progress(
                        (
                            f"same_surface_unlock_wait before_visible={before_count} before_meaningful={before_meaningful_count} "
                            f"after_visible={visible_after} after_meaningful={meaningful_after} outcome=visible_link_jump"
                        ),
                        packet=packet,
                        backend=backend_name,
                    )
                return True
            if meaningful_after >= before_meaningful_count + 2:
                if packet is not None and backend_name:
                    self._log_progress(
                        (
                            f"same_surface_unlock_wait before_visible={before_count} before_meaningful={before_meaningful_count} "
                            f"after_visible={visible_after} after_meaningful={meaningful_after} outcome=meaningful_link_jump"
                        ),
                        packet=packet,
                        backend=backend_name,
                    )
                return True
            if bool(after.get("has_job_container")) and not before_has_job:
                if packet is not None and backend_name:
                    self._log_progress(
                        (
                            f"same_surface_unlock_wait before_visible={before_count} before_meaningful={before_meaningful_count} "
                            f"after_visible={visible_after} after_meaningful={meaningful_after} outcome=job_container_appeared"
                        ),
                        packet=packet,
                        backend=backend_name,
                    )
                return True
            page.wait_for_timeout(250)
        if packet is not None and backend_name:
            after = self._same_surface_unlock_signature(page)
            self._log_progress(
                (
                    f"same_surface_unlock_wait before_visible={before_count} before_meaningful={before_meaningful_count} "
                    f"after_visible={int(after.get('visible_link_count', 0) or 0)} "
                    f"after_meaningful={int(after.get('meaningful_link_count', 0) or 0)} outcome=timeout"
                ),
                packet=packet,
                backend=backend_name,
            )
        return False

    def _routing_category_score(
        self,
        text: str,
        href: str = "",
        *,
        career_context: bool = False,
        board_hint: bool = False,
        ats_hint: bool = False,
    ) -> float:
        if not self._routing_category_patterns:
            return 0.0
        haystacks = [_normalize_text(text).casefold(), str(href or "").casefold()]
        if not (career_context or board_hint or ats_hint or _career_surface_url(href)):
            return 0.0
        pure_match = False
        partial_match = False
        for pattern in self._routing_category_patterns:
            for haystack in haystacks:
                if not haystack:
                    continue
                if pattern.search(haystack):
                    pure_match = True
                    break
            if pure_match:
                break
        if not pure_match:
            phrase_hits = [phrase for phrase in self._routing_include_phrases if _normalize_text(phrase).casefold() in " ".join(haystacks)]
            partial_match = bool(phrase_hits)
        if pure_match:
            mixed_match = any(token in " ".join(haystacks) for token in ("design", "strategy", "operations", "ops"))
            return 11.0 if mixed_match else 12.0
        if partial_match:
            return 11.0
        return 0.0

    def _career_page_route_nodes(self, page: BrowserSession) -> List[Dict[str, Any]]:
        """Collect visible route-like controls from the current careers surface."""
        candidates: List[Dict[str, Any]] = []
        seen: set[tuple[str, str, str, str, int]] = set()
        payload = _parse_json_payload(
            page.run_code_text(
                """async (page) => {
                    return await page.evaluate(() => {
                        const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                        const isVisible = (node) => {
                            if (!node) return false;
                            const style = window.getComputedStyle(node);
                            if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
                            const rect = node.getBoundingClientRect();
                            return rect.width > 0 && rect.height > 0;
                        };
                        const navSelector = 'header, nav, footer, [class*="menu"], [id*="menu"], [class*="nav"], [id*="nav"]';
                        const careerSelector = 'main, [class*="career"], [id*="career"], [class*="job"], [id*="job"], [class*="opening"], [id*="opening"], [class*="position"], [id*="position"]';
                        const domPathHint = (node) => {
                            const parts = [];
                            let current = node;
                            let depth = 0;
                            while (current && depth < 4) {
                                const tag = (current.tagName || '').toLowerCase();
                                if (!tag) break;
                                let segment = tag;
                                const nodeId = normalize(current.getAttribute('id') || '');
                                if (nodeId) {
                                    segment += `#${nodeId}`;
                                } else if (current.parentElement) {
                                    const siblings = Array.from(current.parentElement.children).filter((item) => item.tagName === current.tagName);
                                    const index = Math.max(0, siblings.indexOf(current));
                                    segment += `:${index}`;
                                }
                                parts.unshift(segment);
                                current = current.parentElement;
                                depth += 1;
                            }
                            return parts.join('>');
                        };
                        const nodes = Array.from(document.querySelectorAll('a, button, [role="link"], [role="button"]'));
                        const results = [];
                        const seen = new Set();
                        for (const node of nodes) {
                            if (!isVisible(node)) continue;
                            const text = normalize(node.innerText || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            const href = normalize(node.getAttribute('href') || node.href || '');
                            if (!text && !href) continue;
                            const kind = (node.tagName || '').toLowerCase() === 'a' || (node.getAttribute('role') || '').toLowerCase() === 'link'
                                ? 'link'
                                : 'button';
                            const navLike = Boolean(node.closest(navSelector));
                            const careerContext = Boolean(node.closest(careerSelector));
                            const domId = normalize(node.getAttribute('id') || '');
                            const onclick = normalize(node.getAttribute('onclick') || '');
                            const pathHint = domPathHint(node);
                            const elementIndex = results.length;
                            const key = `${kind}::${text}::${href}::${domId}::${onclick}::${pathHint}::${elementIndex}`;
                            if (seen.has(key)) continue;
                            seen.add(key);
                            results.push({
                                kind,
                                text,
                                href,
                                nav_like: navLike,
                                career_context: careerContext,
                                dom_id: domId,
                                onclick,
                                dom_path_hint: pathHint,
                                element_index: elementIndex,
                            });
                            if (results.length >= 80) break;
                        }
                        return JSON.stringify({ route_nodes: results });
                    });
                }""",
            ),
            fallback={},
        )
        for item in payload.get("route_nodes", []) if isinstance(payload, dict) else []:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "link").strip() or "link"
            text = _normalize_text(item.get("text"))
            href = str(item.get("href") or "").strip()
            nav_like = bool(item.get("nav_like"))
            career_context = bool(item.get("career_context"))
            dom_id = str(item.get("dom_id") or "").strip()
            onclick = _normalize_text(item.get("onclick"))
            dom_path_hint = str(item.get("dom_path_hint") or "").strip().casefold()
            try:
                element_index = int(item.get("element_index", len(candidates)) or 0)
            except Exception:
                element_index = len(candidates)
            if not text and not href:
                continue
            dedupe_key = (
                kind,
                href or text.casefold(),
                dom_id,
                dom_path_hint,
                element_index,
            )
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            candidates.append(
                {
                    "kind": kind,
                    "text": text,
                    "href": href,
                    "nav_like": nav_like,
                    "career_context": career_context,
                    "dom_id": dom_id,
                    "onclick": onclick,
                    "dom_path_hint": dom_path_hint,
                    "element_index": element_index,
                }
            )
        for item in self._effective_surface_links(page, limit=120):
            text = _normalize_text(item.get("text"))
            href = str(item.get("href") or "").strip()
            if not text and not href:
                continue
            career_context = _career_surface_url(href)
            dedupe_key = ("link", href or text.casefold(), "", "", len(candidates))
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            candidates.append(
                {
                    "kind": "link",
                    "text": text,
                    "href": href,
                    "nav_like": False,
                    "career_context": career_context,
                    "dom_id": "",
                    "onclick": "",
                    "dom_path_hint": "",
                    "element_index": len(candidates),
                }
            )
        controls = self._career_page_navigation_controls(page)
        for control_index, text in enumerate(list(controls.get("buttons") or [])):
            normalized_text = _normalize_text(text)
            if not normalized_text:
                continue
            dedupe_key = ("button", "", "", f"control_list_idx:{control_index}", control_index)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            candidates.append(
                {
                    "kind": "button",
                    "text": normalized_text,
                    "href": "",
                    "nav_like": False,
                    "career_context": False,
                    "dom_id": "",
                    "onclick": "",
                    "dom_path_hint": "",
                    "element_index": control_index,
                }
            )
        return candidates

    def _page_html_text(self, page: BrowserSession) -> str:
        if hasattr(page, "html_text"):
            try:
                return str(page.html_text() or "")  # type: ignore[attr-defined]
            except Exception:
                return ""
        return ""

    def _page_frame_urls(self, page: BrowserSession) -> List[str]:
        if hasattr(page, "frame_urls"):
            try:
                return [str(item) for item in page.frame_urls() if str(item)]  # type: ignore[attr-defined]
            except Exception:
                return []
        return []

    def _page_recent_network_activity(self, page: BrowserSession) -> List[Dict[str, Any]]:
        if hasattr(page, "recent_network_activity"):
            try:
                return [
                    dict(item)
                    for item in page.recent_network_activity()  # type: ignore[attr-defined]
                    if isinstance(item, dict)
                ]
            except Exception:
                return []
        return []

    def _surface_candidate_urls(self, page: BrowserSession, *, limit: int = 40) -> List[str]:
        urls: List[str] = []
        current_url = _clean_url_target(page.current_url())
        if current_url:
            urls.append(current_url)
        urls.extend(self._page_frame_urls(page))
        for item in self._effective_surface_links(page, limit=limit):
            href = _clean_url_target(item.get("href"))
            if href:
                urls.append(href)
        urls.extend(self._extract_ats_targets_from_html(self._page_html_text(page)))
        return list(dict.fromkeys([str(item) for item in urls if str(item)]))

    def _record_unified_detection_metrics(
        self,
        metrics: Dict[str, Any] | None,
        detection: UnifiedDetectionResult,
        *,
        network_observed: bool = False,
    ) -> None:
        if metrics is None:
            return
        metrics["frontend_provider"] = str(detection.frontend_provider or "")
        metrics["frontend_provider_match_stage"] = str(detection.frontend_match_stage or "")
        metrics["frontend_provider_confidence"] = float(detection.frontend_confidence or 0.0)
        metrics["frontend_provider_strategy"] = str(detection.strategy.key or "")
        metrics["slug"] = str(detection.slug or "")
        metrics["slug_source"] = str(detection.slug_source or "")
        metrics["slug_normalized"] = str(detection.slug_normalized or "")
        metrics["direct_api_pivot_protocol"] = str(detection.workday_protocol or "")
        self._record_surface_classification(
            metrics,
            confidence=max(float(detection.frontend_confidence or 0.0), float(detection.ats_confidence or 0.0)),
            reason=str(detection.reason or ""),
        )
        metrics["network_detection_attempted"] = metrics.get("network_detection_attempted") or bool(
            network_observed or detection.frontend_match_stage == "network" or detection.ats_match_stage == "network"
        )
        metrics["network_detection_used"] = metrics.get("network_detection_used") or bool(
            detection.frontend_match_stage == "network" or detection.ats_match_stage == "network"
        )

    def _record_greenhouse_detection_metrics(
        self,
        metrics: Dict[str, Any] | None,
        *,
        detection: UnifiedDetectionResult,
        target_url: str,
        html: str,
    ) -> None:
        """Record company-hosted Greenhouse clues [custom frontend signals] so operators can review the browser path chosen."""

        if metrics is None:
            return
        lowered_url = str(target_url or "").casefold()
        lowered_html = str(html or "").casefold()
        source_token_detected = "gh_src" in lowered_url or "gh_src" in lowered_html or "gh-src" in lowered_html
        job_id_hint_detected = "gh_jid" in lowered_url or "gh_jid" in lowered_html
        board_token_detected = bool(
            detection.ats_platform == "Greenhouse"
            and detection.slug
            and detection.slug_source in {"route", "greenhouse_board_token", "embedded_url", "network_payload"}
        )
        custom_frontend_detected = bool(
            detection.ats_platform == "Greenhouse"
            and not detection.direct_api_candidate
            and (
                source_token_detected
                or job_id_hint_detected
                or "greenhouse@" in lowered_html
                or "greenhouse.io/embed/job_app" in lowered_html
                or "greenhouse_board_token" in lowered_html
            )
        )
        metrics["greenhouse_custom_frontend_detected"] = bool(
            metrics.get("greenhouse_custom_frontend_detected")
        ) or custom_frontend_detected
        metrics["greenhouse_source_token_detected"] = bool(metrics.get("greenhouse_source_token_detected")) or source_token_detected
        metrics["greenhouse_job_id_hint_detected"] = bool(metrics.get("greenhouse_job_id_hint_detected")) or job_id_hint_detected
        metrics["greenhouse_board_token_detected"] = bool(metrics.get("greenhouse_board_token_detected")) or board_token_detected

    def _detect_site_state(
        self,
        target_url: str,
        *,
        page: BrowserSession | None = None,
        html_override: str = "",
        allow_probe: bool = False,
        allow_cache: bool = True,
        discovered_urls: Iterable[str] | None = None,
        metrics: Dict[str, Any] | None = None,
    ) -> UnifiedDetectionResult:
        html = str(html_override or "")
        network_events: List[Dict[str, Any]] = []
        candidates = list(discovered_urls or [])
        if page is not None and not html:
            html = self._page_html_text(page)
            network_events = self._page_recent_network_activity(page)
            if not candidates:
                candidates = self._surface_candidate_urls(page)
        elif allow_probe and not html:
            try:
                html = self._probe_html_fetch(target_url)
            except Exception:
                html = ""
        cached_hint = lookup_ats_hint(self.config, target_url) if allow_cache else None
        detection = detect_site(
            target_url,
            html=html,
            cached_hint=cached_hint,
            network_events=network_events,
            discovered_urls=candidates,
        )
        self._record_unified_detection_metrics(metrics, detection, network_observed=bool(network_events))
        self._record_greenhouse_detection_metrics(
            metrics,
            detection=detection,
            target_url=target_url,
            html=html,
        )
        return detection

    def _record_surface_classification(
        self,
        metrics: Dict[str, Any] | None,
        *,
        confidence: float,
        reason: str,
    ) -> None:
        if metrics is None:
            return
        if confidence >= float(metrics.get("surface_classification_confidence", 0.0) or 0.0):
            metrics["surface_classification_confidence"] = float(confidence)
            metrics["surface_classification_reason"] = str(reason or "")

    def _peoplesoft_hcm_surface_summary(
        self,
        page: BrowserSession | None = None,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> tuple[bool, float, str]:
        urls: List[str] = []
        html = ""
        if page is not None:
            current_url_fn = getattr(page, "current_url", None)
            if callable(current_url_fn):
                urls.append(str(current_url_fn() or ""))
            urls.extend(self._page_frame_urls(page))
            html = self._page_html_text(page)
        lowered_urls = [item.casefold() for item in urls if item]
        lowered_html = html.casefold()
        signal_reasons: List[str] = []
        confidence = 0.0
        if any(
            token in haystack
            for haystack in lowered_urls
            for token in PEOPLESOFT_SURFACE_URL_MARKERS
        ):
            confidence = max(confidence, 0.96 if lowered_urls and any("/pshrextp/start.html" in hay for hay in lowered_urls) else 0.93)
            signal_reasons.append("peoplesoft_url")
        if lowered_html and any(token in lowered_html for token in PEOPLESOFT_SURFACE_HTML_MARKERS):
            confidence = max(confidence, 0.9)
            signal_reasons.append("peoplesoft_html")
        provider = str((metrics or {}).get("frontend_provider") or "")
        strategy = str((metrics or {}).get("frontend_provider_strategy") or "")
        if confidence <= 0.0 and page is None and (provider == "PeopleSoft" or strategy == "peoplesoft_hcm_browser"):
            confidence = 0.86
            signal_reasons.append("peoplesoft_metrics")
        if confidence <= 0.0 and page is not None and (provider == "PeopleSoft" or strategy == "peoplesoft_hcm_browser"):
            return False, 0.0, ""
        return confidence >= 0.86, confidence, ",".join(signal_reasons[:3])

    def _looks_like_peoplesoft_hcm_surface(
        self,
        page: BrowserSession | None = None,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> bool:
        detected, _, _ = self._peoplesoft_hcm_surface_summary(page, metrics=metrics)
        return detected

    def _ensure_peoplesoft_hcm_provider_metrics(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> None:
        if metrics is None:
            return
        detected, confidence, reason = self._peoplesoft_hcm_surface_summary(page, metrics=metrics)
        if not detected:
            return
        if not str(metrics.get("frontend_provider") or "").strip():
            metrics["frontend_provider"] = "PeopleSoft"
        if not str(metrics.get("frontend_provider_match_stage") or "").strip():
            current_url = str(page.current_url() or "").casefold()
            metrics["frontend_provider_match_stage"] = "url" if "/pshrextp/start.html" in current_url else "discovered_url"
        metrics["frontend_provider_confidence"] = max(
            float(metrics.get("frontend_provider_confidence", 0.0) or 0.0),
            float(confidence or 0.86),
        )
        if not str(metrics.get("frontend_provider_strategy") or "").strip():
            metrics["frontend_provider_strategy"] = "peoplesoft_hcm_browser"
        frame_urls = self._page_frame_urls(page)
        if frame_urls:
            metrics["provider_frame_detected"] = True
        self._record_surface_classification(metrics, confidence=max(confidence, 0.86), reason=reason or "peoplesoft_hcm_surface")

    def _peoplesoft_landing_state(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> str:
        if not self._looks_like_peoplesoft_hcm_surface(page, metrics=metrics):
            return ""
        title_fn = getattr(page, "title", None)
        body_text_fn = getattr(page, "body_text", None)
        title = _clean_page_title(title_fn() if callable(title_fn) else "").casefold()
        body = _normalize_text(body_text_fn() if callable(body_text_fn) else "").casefold()
        haystacks = [title, body, " ".join(url.casefold() for url in self._page_frame_urls(page))]
        for pattern in PEOPLESOFT_LANDING_STATE_PATTERNS:
            if any(pattern in haystack for haystack in haystacks):
                state = "applicant_home" if pattern == "applicant home" else "search_jobs_landing"
                if metrics is not None:
                    metrics["provider_landing_state"] = state
                return state
        return ""

    def _record_provider_open_results_outcome(
        self,
        metrics: Dict[str, Any] | None,
        *,
        attempted: bool,
        outcome: str,
    ) -> None:
        if metrics is None:
            return
        metrics["provider_open_results_attempted"] = bool(metrics.get("provider_open_results_attempted")) or bool(
            attempted
        )
        if outcome:
            metrics["provider_open_results_outcome"] = str(outcome)

    def _auth_surface_status(self, page: BrowserSession) -> Dict[str, str]:
        current_url = str(page.current_url() or "").strip()
        title = _clean_page_title(page.title())
        body = _normalize_text(page.body_text())
        url_lower = current_url.casefold()
        title_lower = title.casefold()
        body_lower = body.casefold()
        probe = self._auth_surface_dom_probe(page)
        explicit_auth_url = any(marker in url_lower for marker in AUTH_SURFACE_URL_MARKERS)
        auth_form_present = bool(probe.get("has_password_input")) or (
            bool(probe.get("has_email_input")) and bool(probe.get("has_auth_submit"))
        )
        explicit_auth_copy = any(marker in title_lower for marker in AUTH_SURFACE_TITLE_MARKERS) and any(
            marker in body_lower for marker in AUTH_SURFACE_BODY_MARKERS
        )
        if explicit_auth_url and (auth_form_present or explicit_auth_copy):
            return {
                "detected": "true",
                "reason": "auth_sign_in_surface",
                "url": current_url,
            }
        if auth_form_present and explicit_auth_copy:
            return {
                "detected": "true",
                "reason": "auth_sign_in_surface",
                "url": current_url,
            }
        if bool(probe.get("has_password_input")) and any(
            marker in body_lower for marker in ("password", "work email", "email address", "continue")
        ):
            return {
                "detected": "true",
                "reason": "auth_sign_in_surface",
                "url": current_url,
            }
        return {}

    def _auth_surface_dom_probe(self, page: BrowserSession) -> Dict[str, Any]:
        run_code = getattr(page, "run_code_text", None)
        if not callable(run_code):
            return {}
        payload = _parse_json_payload(
            run_code(
                """async (page) => {
                    return JSON.stringify(await page.evaluate(() => {
                        const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                        const isVisible = (node) => {
                            if (!node) return false;
                            const style = window.getComputedStyle(node);
                            if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
                            const rect = node.getBoundingClientRect();
                            return rect.width > 0 && rect.height > 0;
                        };
                        const controls = Array.from(document.querySelectorAll('input,button,a,[role="button"]')).filter(isVisible);
                        const hasPasswordInput = controls.some((node) => normalize(node.getAttribute('type') || '') === 'password');
                        const hasEmailInput = controls.some((node) => {
                            const meta = normalize([
                                node.getAttribute('type') || '',
                                node.getAttribute('placeholder') || '',
                                node.getAttribute('aria-label') || '',
                                node.getAttribute('name') || '',
                                node.getAttribute('id') || '',
                            ].join(' '));
                            return meta.includes('email') || meta.includes('username') || meta.includes('work email');
                        });
                        const authSubmitLabels = ['sign in', 'log in', 'login', 'continue with sso', 'continue with email', 'single sign-on', 'sso'];
                        const hasAuthSubmit = controls.some((node) => {
                            const text = normalize(node.innerText || node.textContent || node.getAttribute('value') || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            return authSubmitLabels.some((label) => text.includes(label));
                        });
                        return {
                            has_password_input: hasPasswordInput,
                            has_email_input: hasEmailInput,
                            has_auth_submit: hasAuthSubmit,
                        };
                    }));
                }"""
            ),
            fallback={},
        )
        return payload if isinstance(payload, dict) else {}

    def _record_auth_surface_metrics(self, metrics: Dict[str, Any], status: Dict[str, str]) -> None:
        if not status:
            return
        metrics["auth_surface_detected"] = True
        metrics["auth_surface_reason"] = str(status.get("reason") or "")
        metrics["auth_required"] = True
        metrics["auth_detected"] = True
        metrics["auth_blocked"] = True
        metrics["auth_block_reason"] = "source_auth_required"
        self._record_surface_classification(metrics, confidence=0.96, reason=str(status.get("reason") or "auth_surface"))

    def _routed_surface_state(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any],
    ) -> str:
        if self._has_recovered_ats_target(metrics):
            return "ats_backed_surface"
        if self._looks_like_peoplesoft_hcm_surface(page, metrics=metrics):
            if self._peoplesoft_landing_state(page, metrics=metrics):
                return "provider_landing_state"
            return "provider_results_state"
        controls = self._career_page_navigation_controls(page, metrics=metrics)
        if list(controls.get("search_inputs") or []):
            return "generic_routed_search_page"
        if self._listing_surface_like(page, {"packet_type": "career_page", "target_url": page.current_url()}):
            return "generic_routed_results_state"
        return "generic_routed_surface"

    def _effective_surface_probe(
        self,
        page: BrowserSession,
        *,
        action: str,
        fallback: Any,
        limit: int = 0,
        target_text: str = "",
        query: str = "",
    ) -> Any:
        config = {
            "action": str(action or ""),
            "limit": int(limit or 0),
            "target_text": str(target_text or ""),
            "query": str(query or ""),
        }
        rendered_config = json.dumps(config, ensure_ascii=False, separators=(",", ":"))
        if not hasattr(page, "run_code_text"):
            return fallback
        try:
            text = page.run_code_text(
                f"""async (page) => {{
                const CAREER_AGENT_EFFECTIVE_SURFACE = {rendered_config};
                return JSON.stringify(await page.evaluate((config) => {{
                    const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                    const genericLabels = new Set({json.dumps(list(GENERIC_LINK_LABELS), ensure_ascii=False)});
                    const sameOriginDocuments = () => {{
                        const docs = [];
                        const seen = new Set();
                        const visit = (doc) => {{
                            if (!doc || seen.has(doc)) return;
                            seen.add(doc);
                            docs.push(doc);
                            const frames = Array.from(doc.querySelectorAll('frame, iframe'));
                            for (const frame of frames) {{
                                try {{
                                    const childDoc = frame.contentDocument;
                                    if (childDoc) visit(childDoc);
                                }} catch {{}}
                            }}
                        }};
                        visit(document);
                        return docs;
                    }};
                    const docs = sameOriginDocuments();
                    const peopleSoftFrameScore = (doc) => {{
                        if (!doc) return 0;
                        let score = 0;
                        try {{
                            const href = String(doc.defaultView?.location?.href || '').toLowerCase();
                            if (href.includes('hrs_hram.hrs_ce.gbl')) score += 40;
                            if (href.includes('/employee/hrms/c/hrs_')) score += 30;
                            if (href.includes('/pshrextp/')) score += 10;
                        }} catch {{}}
                        try {{
                            const frame = doc.defaultView?.frameElement;
                            const frameMeta = normalize([
                                frame?.id || '',
                                frame?.getAttribute?.('name') || '',
                                frame?.getAttribute?.('title') || '',
                                frame?.getAttribute?.('src') || '',
                            ].join(' ')).toLowerCase();
                            if (frameMeta.includes('ptifrmtgtframe')) score += 100;
                            if (frameMeta.includes('hrs_hram')) score += 30;
                            if (frameMeta.includes('pshrextp')) score += 20;
                        }} catch {{}}
                        return score;
                    }};
                    const orderedDocs = docs.slice().sort((left, right) => peopleSoftFrameScore(right) - peopleSoftFrameScore(left));
                    const queryAllDeep = (roots, selectors) => {{
                        const results = [];
                        const seenNodes = new Set();
                        const visitedRoots = new Set();
                        const visitRoot = (root) => {{
                            if (!root || visitedRoots.has(root)) return;
                            visitedRoots.add(root);
                            for (const selector of selectors) {{
                                let nodes = [];
                                try {{
                                    nodes = Array.from(root.querySelectorAll(selector));
                                }} catch {{
                                    nodes = [];
                                }}
                                for (const node of nodes) {{
                                    if (seenNodes.has(node)) continue;
                                    seenNodes.add(node);
                                    results.push(node);
                                }}
                            }}
                            let shadowHosts = [];
                            try {{
                                shadowHosts = Array.from(root.querySelectorAll('*')).filter((node) => Boolean(node.shadowRoot));
                            }} catch {{
                                shadowHosts = [];
                            }}
                            for (const host of shadowHosts) visitRoot(host.shadowRoot);
                        }};
                        for (const root of roots) visitRoot(root);
                        return results;
                    }};
                    const topDocument = document;
                    const surfaceKindFor = (node) => {{
                        if (!node || !node.ownerDocument) return 'top_document';
                        if (node.ownerDocument !== topDocument) return 'same_origin_frame';
                        const root = typeof node.getRootNode === 'function' ? node.getRootNode() : null;
                        if (root && String(root).includes('ShadowRoot')) return 'shadow_root';
                        return 'top_document';
                    }};
                    const frameUrlFor = (node) => {{
                        try {{
                            return node?.ownerDocument?.defaultView?.location?.href || '';
                        }} catch {{
                            return '';
                        }}
                    }};
                    const isVisible = (node) => {{
                        if (!node || !node.ownerDocument || !node.ownerDocument.defaultView) return false;
                        const style = node.ownerDocument.defaultView.getComputedStyle(node);
                        if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
                        const rect = node.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                    }};
                    const titleTextFor = (container, fallbackNode) => {{
                        if (!container) return '';
                        const selectors = [
                            'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
                            '[data-automation-id="jobTitle"]',
                            '[data-automation-id="jobPostingTitle"]',
                            '[class*="job-title"]',
                            '[class*="job_title"]',
                            '[class*="role-title"]',
                            '[class*="role_title"]',
                            '[class*="opening-title"]',
                            '[class*="posting-title"]',
                            '[class*="position-title"]',
                            '[class*="title"]',
                        ];
                        for (const selector of selectors) {{
                            let nodes = [];
                            try {{
                                nodes = Array.from(container.querySelectorAll(selector));
                            }} catch {{
                                nodes = [];
                            }}
                            for (const node of nodes) {{
                                if (node === fallbackNode || !isVisible(node)) continue;
                                const text = normalize(
                                    node.innerText || node.textContent || node.getAttribute('aria-label') || node.getAttribute('title') || ''
                                );
                                if (!text) continue;
                                if (text.length < 4 && !/[A-Z]/.test(text)) continue;
                                return text;
                            }}
                        }}
                        return '';
                    }};
                    const scoreText = (text, enriched) => {{
                        const normalized = normalize(text);
                        const lower = normalized.toLowerCase();
                        const generic = genericLabels.has(lower) || normalized.length < 6;
                        return (enriched ? 1000 : 0) + (generic ? 0 : 200) + normalized.length;
                    }};
                    const jobishHrefScore = (href) => {{
                        const lower = normalize(href).toLowerCase();
                        let score = 0;
                        if (!lower) return score;
                        if (
                            lower.includes('boards.greenhouse.io')
                            || lower.includes('boards-api.greenhouse.io')
                            || lower.includes('jobs.lever.co')
                            || lower.includes('jobs.ashbyhq.com')
                            || lower.includes('smartrecruiters.com')
                            || lower.includes('myworkdayjobs.com')
                            || lower.includes('workdayjobs.com')
                        ) {{
                            score += 1200;
                        }}
                        if (
                            /\\/(?:job|jobs|career|careers|openings|positions|postings)\\//i.test(lower)
                            || /\\/(?:job-listing|open-positions|job-search)(?:[/?#]|$)/i.test(lower)
                        ) {{
                            score += 450;
                        }}
                        if (/(?:[_-]|\\b)(?:r\\d{{5,}}|jr\\d+|\\d{{6,10}})(?:[/?#]|$)/i.test(lower)) {{
                            score += 280;
                        }}
                        return score;
                    }};
                    const jobishTextScore = (text) => {{
                        const normalized = normalize(text);
                        const lower = normalized.toLowerCase();
                        if (!normalized) return 0;
                        let score = 0;
                        if (genericLabels.has(lower) || normalized.length < 6) {{
                            return score;
                        }}
                        if (/[A-Z].+[A-Z]/.test(normalized) || normalized.split(' ').length >= 2) {{
                            score += 120;
                        }}
                        if (/(manager|engineer|developer|analyst|specialist|designer|director|lead|intern|architect|administrator|consultant|scientist|coordinator|associate|officer|product|marketing|sales)/i.test(normalized)) {{
                            score += 220;
                        }}
                        if (/(apply|register now|learn more)/i.test(lower)) {{
                            score -= 120;
                        }}
                        return score;
                    }};
                    const overallLinkScore = (item) => {{
                        if (!item) return 0;
                        return (
                            scoreText(item.text || '', Boolean(item.context_enriched))
                            + jobishHrefScore(item.href || '')
                            + jobishTextScore(item.text || '')
                        );
                    }};
                    const rankedSearchInputs = () => {{
                        const details = [];
                        const seen = new Set();
                        for (const node of queryAllDeep(baseRoots, ['input', 'textarea', '[role="searchbox"]', '[role="combobox"]'])) {{
                            if (!isVisible(node)) continue;
                            const meta = normalize([
                                node.getAttribute('type') || '',
                                node.getAttribute('placeholder') || '',
                                node.getAttribute('aria-label') || '',
                                node.getAttribute('name') || '',
                                node.getAttribute('id') || '',
                                node.getAttribute('role') || '',
                            ].join(' ')).toLowerCase();
                            if (!meta.includes('search') && !meta.includes('keyword') && !meta.includes('filter')) continue;
                            const form = node.form || node.closest('form');
                            const formMeta = normalize([
                                form?.id || '',
                                form?.getAttribute?.('name') || '',
                                form?.getAttribute?.('action') || '',
                                String(form?.className || ''),
                            ].join(' ')).toLowerCase();
                            const container = node.closest('main, [role="main"], section, article, div, form');
                            const containerMeta = normalize([
                                container?.id || '',
                                String(container?.className || ''),
                                container?.getAttribute?.('data-automation-id') || '',
                            ].join(' ')).toLowerCase();
                            const fieldMeta = form
                                ? Array.from(form.querySelectorAll('input,select,textarea'))
                                    .map((field) => normalize([
                                        field.getAttribute('name') || '',
                                        field.getAttribute('id') || '',
                                        field.getAttribute('aria-label') || '',
                                        field.getAttribute('placeholder') || '',
                                    ].join(' ')).toLowerCase())
                                    .join(' ')
                                : '';
                            const globalContainer = Boolean(
                                node.closest('header, nav, [role="banner"], [class*="header"], [class*="nav"], [class*="menu"]')
                            );
                            const scoped = Boolean(
                                (
                                    formMeta.includes('career')
                                    || formMeta.includes('job')
                                    || formMeta.includes('opening')
                                    || formMeta.includes('position')
                                    || formMeta.includes('views-exposed-form')
                                    || containerMeta.includes('career')
                                    || containerMeta.includes('job')
                                    || containerMeta.includes('opening')
                                    || containerMeta.includes('position')
                                    || fieldMeta.includes('department')
                                    || fieldMeta.includes('location')
                                    || fieldMeta.includes('keyword')
                                ) && !globalContainer
                            ) || Boolean(node.closest('main, [role="main"]') && !globalContainer);
                            const fieldHint = Boolean(
                                fieldMeta.includes('department')
                                || fieldMeta.includes('location')
                                || fieldMeta.includes('keyword')
                            );
                            const label = normalize(
                                node.getAttribute('placeholder')
                                || node.getAttribute('aria-label')
                                || node.getAttribute('name')
                                || 'search'
                            );
                            const key = `${{label}}::${{formMeta}}::${{containerMeta}}`;
                            if (!label || seen.has(key)) continue;
                            seen.add(key);
                            const score = (scoped ? 60 : 0) + (fieldHint ? 40 : 0) + (globalContainer ? -40 : 0) + (meta.includes('keyword') ? 15 : 0);
                            details.push({{
                                label,
                                scoped,
                                global: globalContainer,
                                field_hint: fieldHint,
                                score,
                                form_scope: scoped ? 'listing' : (globalContainer ? 'global' : 'generic'),
                            }});
                        }}
                        details.sort((left, right) => (right.score - left.score) || Number(right.scoped) - Number(left.scoped));
                        return details;
                    }};
                    const collectSmartLinks = (roots, maxItems) => {{
                        const results = new Map();
                        let genericLabelCount = 0;
                        let contextEnrichedCount = 0;
                        for (const node of queryAllDeep(roots, ['a[href]'])) {{
                            if (!isVisible(node)) continue;
                            const href = normalize(node.getAttribute('href') || node.href || '');
                            let text = normalize(node.innerText || node.textContent || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            if (!href || !text || href.startsWith('javascript:')) continue;
                            const lowerText = text.toLowerCase();
                            const generic = genericLabels.has(lowerText) || text.length < 6;
                            let enriched = false;
                            if (generic) {{
                                genericLabelCount += 1;
                                const container = node.closest(
                                    'article, li, tr, section, div.opening, tr.job-post, div.posting, li.opening-job, [data-automation-id="jobResultsItem"], [data-automation-id="compositeContainer"], [class*="card"], [class*="item"], [class*="job"], [class*="role"], [class*="opening"], [class*="position"]'
                                );
                                const headingText = titleTextFor(container, node);
                                if (headingText && headingText.toLowerCase() !== lowerText) {{
                                    text = `[${{headingText}}] ${{text}}`;
                                    enriched = true;
                                    contextEnrichedCount += 1;
                                }}
                            }}
                            const item = {{
                                href,
                                text,
                                surface_kind: surfaceKindFor(node),
                                frame_url: frameUrlFor(node),
                                context_enriched: enriched,
                            }};
                            const existing = results.get(href);
                            if (!existing || scoreText(text, enriched) > scoreText(existing.text, Boolean(existing.context_enriched))) {{
                                results.set(href, item);
                            }}
                        }}
                        const items = Array.from(results.values()).sort((left, right) => overallLinkScore(right) - overallLinkScore(left));
                        const meaningfulLinkCount = items.filter((item) => {{
                            const normalized = normalize(item.text);
                            return Boolean(item.context_enriched) || !genericLabels.has(normalized.toLowerCase());
                        }}).length;
                        return {{
                            items: maxItems > 0 ? items.slice(0, maxItems) : items,
                            genericLabelCount,
                            contextEnrichedCount,
                            meaningfulLinkCount,
                        }};
                    }};
                    const baseRoots = orderedDocs.map((doc) => doc.body || doc.documentElement).filter(Boolean);
                    const scopedRoots = [];
                    for (const doc of orderedDocs) {{
                        const roots = queryAllDeep(
                            [doc.body || doc.documentElement].filter(Boolean),
                            ['main', '[role="main"]', '[class*="job"]', '[class*="career"]', '[class*="opening"]', '[class*="position"]', '[role="list"]', '[role="grid"]', 'section', 'article']
                        );
                        for (const root of roots) {{
                            if (isVisible(root)) scopedRoots.push(root);
                        }}
                    }}
                    const effectiveSurfaceMode = docs.length > 1
                        ? 'same_origin_frame'
                        : queryAllDeep(baseRoots, ['*']).some((node) => surfaceKindFor(node) === 'shadow_root')
                            ? 'shadow_root'
                            : 'top_document';
                    const metadata = {{
                        effective_surface_mode: effectiveSurfaceMode,
                        effective_surface_frame_count: Math.max(0, docs.length - 1),
                    }};
                    if (config.action === 'links' || config.action === 'scoped_links') {{
                        const roots = config.action === 'scoped_links' && scopedRoots.length ? scopedRoots : baseRoots;
                        const collected = collectSmartLinks(roots, config.limit);
                        return {{
                            ...metadata,
                            items: collected.items,
                            generic_label_count: collected.genericLabelCount,
                            context_enriched_count: collected.contextEnrichedCount,
                            meaningful_link_count: collected.meaningfulLinkCount,
                        }};
                    }}
                    if (config.action === 'controls') {{
                        const buttons = [];
                        for (const node of queryAllDeep(baseRoots, ['button', 'a', '[role="button"]'])) {{
                            if (!isVisible(node)) continue;
                            const text = normalize(node.innerText || node.textContent || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            if (!text) continue;
                            buttons.push(text);
                            if (buttons.length >= 20) break;
                        }}
                        const searchInputDetails = rankedSearchInputs();
                        return {{
                            ...metadata,
                            buttons,
                            search_inputs: searchInputDetails.map((item) => item.label).slice(0, 5),
                            scoped_search_inputs: searchInputDetails.filter((item) => item.scoped).map((item) => item.label).slice(0, 5),
                            global_search_inputs: searchInputDetails.filter((item) => item.global).map((item) => item.label).slice(0, 5),
                            scoped_listing_form_detected: searchInputDetails.some((item) => item.scoped && item.field_hint),
                        }};
                    }}
                    if (config.action === 'signature') {{
                        const roots = scopedRoots.length ? scopedRoots : baseRoots;
                        const visibleLinks = queryAllDeep(roots, ['a[href]']).filter((node) => isVisible(node));
                        const collected = collectSmartLinks(roots, 120);
                        const hasJobContainer = queryAllDeep(
                            baseRoots,
                            ['[class*="job"]', '[class*="career"]', '[class*="opening"]', '[class*="position"]', '[role="list"]', '[role="grid"]']
                        ).some((node) => isVisible(node));
                        return {{
                            ...metadata,
                            visible_link_count: visibleLinks.length,
                            meaningful_link_count: collected.meaningfulLinkCount,
                            context_enriched_count: collected.contextEnrichedCount,
                            generic_label_count: collected.genericLabelCount,
                            has_job_container: hasJobContainer,
                        }};
                    }}
                    if (config.action === 'click_text') {{
                        const target = normalize(config.target_text).toLowerCase();
                        if (!target) return {{ ...metadata, clicked: false, target: '' }};
                        const candidates = queryAllDeep(
                            baseRoots,
                            ['a', 'button', '[role="button"]', '[role="link"]', 'input[type="submit"]', 'input[type="button"]']
                        );
                        for (const node of candidates) {{
                            if (!isVisible(node)) continue;
                            const text = normalize(node.innerText || node.textContent || node.getAttribute('value') || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            if (!text) continue;
                            const normalizedText = text.toLowerCase();
                            if (normalizedText !== target && !normalizedText.includes(target)) continue;
                            try {{
                                node.click();
                                return {{ ...metadata, clicked: true, target: text, surface_kind: surfaceKindFor(node) }};
                            }} catch {{}}
                        }}
                        return {{ ...metadata, clicked: false, target: config.target_text }};
                    }}
                    if (config.action === 'peoplesoft_open_search') {{
                        const searchPatterns = {json.dumps(list(PEOPLESOFT_OPEN_SEARCH_PATTERNS), ensure_ascii=False)};
                        const candidates = queryAllDeep(
                            baseRoots,
                            ['a', 'button', '[role="button"]', '[role="link"]', 'input[type="submit"]', 'input[type="button"]']
                        );
                        for (const node of candidates) {{
                            if (!isVisible(node)) continue;
                            const text = normalize(node.innerText || node.textContent || node.getAttribute('value') || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            const lower = text.toLowerCase();
                            const idText = normalize([node.id || '', node.getAttribute('name') || '', node.getAttribute('href') || ''].join(' ')).toLowerCase();
                            const matched = searchPatterns.some((pattern) => lower.includes(pattern) || idText.includes(pattern.replace(/\\s+/g, '')));
                            if (!matched) continue;
                            try {{
                                node.click();
                                return {{ ...metadata, clicked: true, target: text || 'Search Jobs', method: 'pattern_click', surface_kind: surfaceKindFor(node) }};
                            }} catch {{}}
                        }}
                        return {{ ...metadata, clicked: false, target: 'Search Jobs', method: '' }};
                    }}
                    if (config.action === 'peoplesoft_candidates') {{
                        const results = [];
                        const seen = new Set();
                        const selectors = [
                            "a[id*='HRS_APP_JBSCHL']",
                            "a[id*='HRS_APP_JBPST']",
                            "a[id^='SCH_JOB_TITLE']",
                            "a[id*='SCH_JOB_TITLE']",
                            "a.ps-link",
                            "[id*='HRS_APP_JBSCHL_HRS_JOB_OPENING_ID']",
                            "[id*='HRS_APP_JBPST_HRS_JOB_OPENING_ID']",
                            "[data-bind*='submitAction']",
                        ];
                        for (const node of queryAllDeep(baseRoots, selectors)) {{
                            if (!isVisible(node)) continue;
                            const text = normalize(node.innerText || node.textContent || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            if (!text) continue;
                            const hrefAttr = normalize(node.getAttribute('href') || '');
                            const onclick = normalize(node.getAttribute('onclick') || '');
                            let controlId = normalize(node.id || node.getAttribute('name') || '');
                            if (!controlId) {{
                                const actionSource = `${{hrefAttr}} ${{onclick}}`;
                                const actionMatch = actionSource.match(/submitAction_win0\\([^,]+,\\s*['"]([^'"]+)['"]/i);
                                if (actionMatch && actionMatch[1]) controlId = normalize(actionMatch[1]);
                            }}
                            let href = '';
                            if (hrefAttr && !hrefAttr.toLowerCase().startsWith('javascript:')) {{
                                try {{
                                    href = new URL(hrefAttr, frameUrlFor(node) || document.location.href).toString();
                                }} catch {{
                                    href = hrefAttr;
                                }}
                            }}
                            const key = `${{controlId}}::${{text}}`;
                            if (seen.has(key)) continue;
                            seen.add(key);
                            results.push({{ href, text, control_id: controlId, onclick }});
                            if (config.limit > 0 && results.length >= config.limit) break;
                        }}
                        return results;
                    }}
                    if (config.action === 'search_submit') {{
                        const searchInputDetails = rankedSearchInputs();
                        if (!searchInputDetails.length) return {{ ...metadata, submitted: false, method: 'no_search_input' }};
                        const inputs = queryAllDeep(baseRoots, ['input', 'textarea', '[role="searchbox"]', '[role="combobox"]']).filter((node) => {{
                            if (!isVisible(node)) return false;
                            const meta = normalize([
                                node.getAttribute('type') || '',
                                node.getAttribute('placeholder') || '',
                                node.getAttribute('aria-label') || '',
                                node.getAttribute('name') || '',
                                node.getAttribute('id') || '',
                                node.getAttribute('role') || '',
                            ].join(' ')).toLowerCase();
                            return meta.includes('search') || meta.includes('keyword') || meta.includes('filter');
                        }});
                        let input = inputs[0];
                        const preferred = searchInputDetails[0] || null;
                        if (preferred) {{
                            const matchingInput = inputs.find((node) => {{
                                const label = normalize(
                                    node.getAttribute('placeholder')
                                    || node.getAttribute('aria-label')
                                    || node.getAttribute('name')
                                    || 'search'
                                );
                                return label === preferred.label;
                            }});
                            if (matchingInput) {{
                                input = matchingInput;
                            }}
                        }}
                        if (!input) return {{ ...metadata, submitted: false, method: 'no_search_input' }};
                        input.focus();
                        input.value = '';
                        input.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        input.value = config.query || '';
                        input.dispatchEvent(new Event('input', {{ bubbles: true }}));
                        input.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        const localSubmitRoots = [];
                        if (input.form) localSubmitRoots.push(input.form);
                        let submitContainer = input.parentElement;
                        let submitDepth = 0;
                        while (submitContainer && submitDepth < 4) {{
                            localSubmitRoots.push(submitContainer);
                            submitContainer = submitContainer.parentElement;
                            submitDepth += 1;
                        }}
                        const submitCandidates = queryAllDeep(localSubmitRoots.length ? localSubmitRoots : baseRoots, ['button', 'a', '[role="button"]', 'input[type="submit"]']);
                        for (const node of submitCandidates) {{
                            if (!isVisible(node)) continue;
                            const text = normalize(node.innerText || node.textContent || node.getAttribute('value') || node.getAttribute('aria-label') || '');
                            const lower = text.toLowerCase();
                            if (!lower.includes('search') && !lower.includes('find') && !lower.includes('view all jobs') && !lower.includes('view results') && !lower.includes('apply filters')) continue;
                            try {{
                                node.click();
                                return {{
                                    ...metadata,
                                    submitted: true,
                                    method: 'submitted_button',
                                    scoped_used: Boolean(preferred?.scoped),
                                    global_search_suppressed: Boolean(preferred?.scoped && searchInputDetails.some((item) => item.global)),
                                    scoped_listing_form_detected: Boolean(searchInputDetails.some((item) => item.scoped && item.field_hint)),
                                }};
                            }} catch {{}}
                        }}
                        if (input.form && typeof input.form.requestSubmit === 'function') {{
                            input.form.requestSubmit();
                            return {{
                                ...metadata,
                                submitted: true,
                                method: 'submitted_form',
                                scoped_used: Boolean(preferred?.scoped),
                                global_search_suppressed: Boolean(preferred?.scoped && searchInputDetails.some((item) => item.global)),
                                scoped_listing_form_detected: Boolean(searchInputDetails.some((item) => item.scoped && item.field_hint)),
                            }};
                        }}
                        input.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', code: 'Enter', bubbles: true }}));
                        input.dispatchEvent(new KeyboardEvent('keyup', {{ key: 'Enter', code: 'Enter', bubbles: true }}));
                        return {{
                            ...metadata,
                            submitted: true,
                            method: 'submitted_enter',
                            scoped_used: Boolean(preferred?.scoped),
                            global_search_suppressed: Boolean(preferred?.scoped && searchInputDetails.some((item) => item.global)),
                            scoped_listing_form_detected: Boolean(searchInputDetails.some((item) => item.scoped && item.field_hint)),
                        }};
                    }}
                    if (config.action === 'scroll') {{
                        for (const doc of docs) {{
                            try {{
                                const win = doc.defaultView;
                                const delta = Math.max((win?.innerHeight || 0) * 1.15, 1800);
                                win?.scrollBy(0, delta);
                            }} catch {{}}
                        }}
                        return {{ ...metadata, scrolled: true }};
                    }}
                    return metadata;
                }}, CAREER_AGENT_EFFECTIVE_SURFACE));
            }}"""
            )
        except Exception:
            return fallback
        return _parse_json_payload(text, fallback=fallback)

    def _record_effective_surface_metrics(self, metrics: Dict[str, Any] | None, payload: Any) -> None:
        if metrics is None or not isinstance(payload, dict):
            return
        mode = str(payload.get("effective_surface_mode") or "").strip()
        if mode:
            metrics["effective_surface_mode"] = mode
        frame_count = int(payload.get("effective_surface_frame_count", 0) or 0)
        if frame_count:
            metrics["effective_surface_frame_count"] = max(
                int(metrics.get("effective_surface_frame_count", 0) or 0),
                frame_count,
            )
            metrics["provider_frame_detected"] = True
            if mode == "same_origin_frame":
                metrics["provider_frame_switch_used"] = True
        for payload_key, metrics_key in (
            ("generic_label_count", "effective_surface_generic_label_count"),
            ("context_enriched_count", "effective_surface_context_enriched_count"),
            ("meaningful_link_count", "effective_surface_meaningful_link_count"),
        ):
            value = int(payload.get(payload_key, 0) or 0)
            metrics[f"{metrics_key}_last"] = value
            if value:
                metrics[metrics_key] = max(int(metrics.get(metrics_key, 0) or 0), value)
        if payload.get("scoped_listing_form_detected") is not None:
            metrics["public_hub_scoped_listing_form_detected"] = bool(
                metrics.get("public_hub_scoped_listing_form_detected")
            ) or bool(payload.get("scoped_listing_form_detected"))
        if payload.get("scoped_used") is not None:
            metrics["public_hub_scoped_search_used"] = bool(metrics.get("public_hub_scoped_search_used")) or bool(
                payload.get("scoped_used")
            )
        if payload.get("global_search_suppressed") is not None:
            metrics["public_hub_global_search_suppressed"] = bool(
                metrics.get("public_hub_global_search_suppressed")
            ) or bool(payload.get("global_search_suppressed"))

    def _effective_surface_links(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
        scoped: bool = False,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        payload = self._effective_surface_probe(
            page,
            action="scoped_links" if scoped else "links",
            fallback={},
            limit=limit,
        )
        self._record_effective_surface_metrics(metrics, payload)
        items = payload.get("items", []) if isinstance(payload, dict) else []
        normalized = [item for item in items if isinstance(item, dict)]
        if normalized:
            return normalized
        if hasattr(page, "collect_links"):
            try:
                return [item for item in page.collect_links() if isinstance(item, dict)]  # type: ignore[attr-defined]
            except Exception:
                return []
        return []

    def _effective_surface_controls(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        payload = self._effective_surface_probe(page, action="controls", fallback={})
        self._record_effective_surface_metrics(metrics, payload)
        if isinstance(payload, dict) and (payload.get("buttons") or payload.get("search_inputs")):
            return payload
        if not hasattr(page, "run_code_text"):
            return {"buttons": [], "search_inputs": []}
        legacy = _parse_json_payload(
            page.run_code_text(
                """async (page) => {
                    return JSON.stringify(await page.evaluate(() => {
                        const isVisible = (node) => {
                            if (!node) return false;
                            const style = window.getComputedStyle(node);
                            if (!style || style.visibility === 'hidden' || style.display === 'none') return false;
                            const rect = node.getBoundingClientRect();
                            return rect.width > 0 && rect.height > 0;
                        };
                        const normalize = (value) => (value || '').replace(/\\s+/g, ' ').trim();
                        const visibleButtons = Array.from(document.querySelectorAll('button,a,[role="button"]'))
                            .filter(node => isVisible(node))
                            .map(node => normalize(node.innerText || node.getAttribute('aria-label') || ''))
                            .filter(Boolean)
                            .slice(0, 20);
                        const searchInputs = Array.from(document.querySelectorAll('input,textarea'))
                            .filter(node => {
                                if (!isVisible(node)) return false;
                                const meta = [
                                    node.getAttribute('type') || '',
                                    node.getAttribute('placeholder') || '',
                                    node.getAttribute('aria-label') || '',
                                    node.getAttribute('name') || '',
                                    node.getAttribute('id') || '',
                                ].join(' ').toLowerCase();
                                return meta.includes('search') || meta.includes('keyword') || meta.includes('filter');
                            })
                            .map(node => normalize(node.getAttribute('placeholder') || node.getAttribute('aria-label') || node.getAttribute('name') || 'search'))
                            .filter(Boolean)
                            .slice(0, 5);
                        return { buttons: visibleButtons, search_inputs: searchInputs };
                    }));
                }"""
            ),
            fallback={},
        )
        return legacy if isinstance(legacy, dict) else {"buttons": [], "search_inputs": []}

    def _effective_surface_signature(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        payload = self._effective_surface_probe(page, action="signature", fallback={})
        self._record_effective_surface_metrics(metrics, payload)
        if isinstance(payload, dict) and (
            payload.get("visible_link_count") is not None
            or payload.get("meaningful_link_count") is not None
            or payload.get("has_job_container") is not None
        ):
            return payload
        if not hasattr(page, "run_code_text"):
            return {"visible_link_count": 0, "meaningful_link_count": 0, "has_job_container": False}
        result = page.run_code_text(
            """async (page) => {
                return await page.evaluate(() => {
                    const main = document.querySelector('main, [role="main"]') || document.body;
                    const isVisible = (node) => {
                        if (!node) return false;
                        const style = window.getComputedStyle(node);
                        if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
                        const rect = node.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                    };
                    const links = Array.from(main.querySelectorAll('a')).filter(isVisible);
                    const hasJobContainer = Array.from(document.querySelectorAll('[class*="job"], [class*="career"], [class*="opening"], [class*="position"]')).some(isVisible);
                    return JSON.stringify({
                        visible_link_count: links.length,
                        meaningful_link_count: links.length,
                        has_job_container: hasJobContainer
                    });
                });
            }"""
        )
        try:
            legacy = json.loads(result or "{}")
        except Exception:
            legacy = {}
        return legacy if isinstance(legacy, dict) else {"visible_link_count": 0, "meaningful_link_count": 0, "has_job_container": False}

    def _effective_surface_click_text(
        self,
        page: BrowserSession,
        target_text: str,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        payload = self._effective_surface_probe(
            page,
            action="click_text",
            fallback={},
            target_text=target_text,
        )
        self._record_effective_surface_metrics(metrics, payload)
        return payload if isinstance(payload, dict) else {"clicked": False, "target": target_text}

    def _effective_surface_open_provider_search(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        payload = self._effective_surface_probe(page, action="peoplesoft_open_search", fallback={})
        self._record_effective_surface_metrics(metrics, payload)
        return payload if isinstance(payload, dict) else {"clicked": False, "target": "", "method": ""}

    def _record_provider_open_search_outcome(
        self,
        metrics: Dict[str, Any] | None,
        *,
        used: bool,
        outcome: str,
    ) -> None:
        if metrics is None:
            return
        metrics["provider_open_search_used"] = bool(metrics.get("provider_open_search_used")) or bool(used)
        if outcome:
            metrics["provider_open_search_outcome"] = outcome

    def _effective_surface_search_submit(
        self,
        page: BrowserSession,
        query: str,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        payload = self._effective_surface_probe(
            page,
            action="search_submit",
            fallback={},
            query=query,
        )
        self._record_effective_surface_metrics(metrics, payload)
        return payload if isinstance(payload, dict) else {"submitted": False, "method": ""}

    def _effective_surface_scroll(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        payload = self._effective_surface_probe(page, action="scroll", fallback={})
        self._record_effective_surface_metrics(metrics, payload)
        return payload if isinstance(payload, dict) else {"scrolled": False}

    def _collect_peoplesoft_listing_candidates(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None,
        max_urls: int,
        seen_urls: set[str] | None,
        seen_identities: set[str] | None,
    ) -> List[ListingCandidate]:
        payload = self._effective_surface_probe(page, action="peoplesoft_candidates", fallback=[], limit=max_urls)
        items = payload if isinstance(payload, list) else []
        normalized_items: List[Dict[str, Any]] = []
        current_url = str(page.current_url() or "")
        for item in items:
            if not isinstance(item, dict):
                continue
            text = _normalize_text(item.get("text"))
            control_id = str(item.get("control_id") or item.get("id") or "").strip()
            href = _clean_url_target(item.get("href"))
            if not href and control_id:
                href = _build_peoplesoft_action_href(current_url, control_id)
            if not href or not text:
                continue
            normalized_items.append(
                {
                    "href": href,
                    "text": text,
                    "req_id": control_id,
                }
            )
        if not normalized_items:
            link_fallback = self._effective_surface_links(page, metrics=metrics, scoped=True, limit=max(max_urls * 3, 20))
            for item in link_fallback:
                if not isinstance(item, dict):
                    continue
                href = _clean_url_target(item.get("href"))
                text = _normalize_text(item.get("text"))
                if not href or not text:
                    continue
                normalized_items.append(
                    {
                        "href": href,
                        "text": text,
                        "req_id": str(item.get("control_id") or ""),
                    }
                )
        if not normalized_items:
            return []
        if metrics is not None:
            metrics["peoplesoft_listing_candidates_collected"] = len(normalized_items)
            if any(str(item.get("href") or "").startswith("peoplesoft-action://") for item in normalized_items):
                metrics["provider_candidate_mode"] = "action_controls"
            else:
                metrics["provider_candidate_mode"] = "frame_links"
        return self._filter_listing_items(
            normalized_items,
            packet,
            metrics=metrics,
            max_urls=max_urls,
            seen_urls=seen_urls,
            seen_identities=seen_identities,
        )

    def _click_peoplesoft_job_control(self, page: BrowserSession, control_id: str) -> bool:
        rendered_control_id = json.dumps(str(control_id or ""))
        payload = _parse_json_payload(
            page.run_code_text(
                f"""async (page) => {{
                    const controlId = {rendered_control_id};
                    return JSON.stringify(await page.evaluate((targetId) => {{
                        const sameOriginDocuments = () => {{
                            const docs = [];
                            const seen = new Set();
                            const visit = (doc) => {{
                                if (!doc || seen.has(doc)) return;
                                seen.add(doc);
                                docs.push(doc);
                                for (const frame of Array.from(doc.querySelectorAll('frame, iframe'))) {{
                                    try {{
                                        if (frame.contentDocument) visit(frame.contentDocument);
                                    }} catch {{}}
                                }}
                            }};
                            visit(document);
                            return docs;
                        }};
                        for (const doc of sameOriginDocuments()) {{
                            const node = doc.getElementById(targetId);
                            if (!node) continue;
                            try {{
                                node.click();
                                return {{ clicked: true }};
                            }} catch {{}}
                        }}
                        return {{ clicked: false }};
                    }}, controlId));
                }}"""
            ),
            fallback={},
        )
        return bool(payload.get("clicked")) if isinstance(payload, dict) else False

    def _capture_peoplesoft_listing_action(
        self,
        listing_candidate: ListingCandidate,
        *,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        backend_name: str,
        runtime: BrowserRuntime,
        fallback_retry: int,
    ) -> tuple[ScrapedJobCapture | None, str | None]:
        source_url, control_id = _parse_peoplesoft_action_href(listing_candidate.href)
        if not source_url or not control_id:
            return None, "peoplesoft_action_unresolved"
        detail_page = runtime.new_page()
        try:
            detail_page.navigate(source_url)
            detail_page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            if not self._click_peoplesoft_job_control(detail_page, control_id):
                return None, "peoplesoft_control_click_failed"
            detail_page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            metrics["peoplesoft_action_navigation_used"] = True
            return self._extract_from_current_page(
                detail_page,
                packet,
                fallback_url=source_url,
                metrics=metrics,
                backend_name=backend_name,
                fallback_retry=fallback_retry,
            )
        finally:
            detail_page.close()

    def _meaningful_text_length(self, text: str) -> int:
        normalized = re.sub(r"\s+", " ", str(text or "")).strip()
        if not normalized:
            return 0
        meaningful = re.sub(r"[^A-Za-z0-9]+", "", normalized)
        return len(meaningful)

    def _career_page_waf_status(self, page: BrowserSession) -> Dict[str, Any]:
        detection = self._check_bot_detection(page)
        title = _clean_page_title(page.title()).casefold()
        body_text = page.body_text()
        soft_block_title = any(
            token in title
            for token in (
                "just a moment",
                "access denied",
                "verify you are human",
                "security check",
                "attention required",
            )
        )
        low_text = self._meaningful_text_length(body_text) < 100
        lower_body = _normalize_text(body_text).casefold()
        challenge_text = any(
            token in lower_body
            for token in (
                "verify you are human",
                "access denied",
                "security check",
                "just a moment",
                "please enable javascript",
                "checking your browser",
            )
        )
        sparse_surface = low_text and challenge_text
        blocked = bool(detection.get("detected")) or soft_block_title or sparse_surface
        signals = list(detection.get("signals") or [])
        if soft_block_title:
            signals.append("challenge_title")
        if sparse_surface:
            signals.append("low_meaningful_text")
        reason = str(detection.get("reason") or "")
        if not reason and soft_block_title:
            reason = "challenge_page_title"
        elif not reason and sparse_surface:
            reason = "challenge_low_meaningful_text"
        return {
            "detected": blocked,
            "reason": reason,
            "signals": list(dict.fromkeys(signals)),
        }

    def _candidate_surface_quality(self, candidates: List[ListingCandidate], packet: Dict[str, Any]) -> str:
        if not candidates:
            return "nav_dominant"
        job_like = 0
        for candidate in candidates:
            normalized_text = _normalize_text(candidate.text).casefold()
            if any(phrase in normalized_text for phrase in (*BOARD_ENTRY_STRONG_PHRASES, *BOARD_ENTRY_MEDIUM_PHRASES)) and not _likely_job_detail_url(candidate.href):
                continue
            if _likely_job_detail_url(candidate.href) or _looks_like_job_link_text(candidate.text):
                job_like += 1
                continue
            if not self._listing_relevance_skip_reason(candidate, packet):
                job_like += 1
        if job_like == 0:
            return "nav_dominant"
        if job_like * 2 < len(candidates):
            return "mixed"
        return "job_dominant"

    def _looks_like_landing_page_surface(self, page: BrowserSession, packet: Dict[str, Any]) -> bool:
        current_url = page.current_url()
        if _likely_job_detail_url(current_url):
            return False
        if _is_listing_board_url(current_url):
            return False
        visible = self._visible_listing_items(page, packet, max_urls=10)
        surface_quality = self._candidate_surface_quality(visible, packet)
        job_like_visible = 0
        for candidate in visible:
            normalized_text = _normalize_text(candidate.text).casefold()
            if any(phrase in normalized_text for phrase in (*BOARD_ENTRY_STRONG_PHRASES, *BOARD_ENTRY_MEDIUM_PHRASES)) and not _likely_job_detail_url(candidate.href):
                continue
            if _likely_job_detail_url(candidate.href) or _looks_like_job_link_text(candidate.text):
                job_like_visible += 1
                continue
            if not self._listing_relevance_skip_reason(candidate, packet):
                job_like_visible += 1
        if job_like_visible >= 3:
            return False
        if self._best_board_entry_candidate(page, packet) is not None:
            return True
        return surface_quality == "nav_dominant"

    def _listing_surface_like(self, page: BrowserSession, packet: Dict[str, Any]) -> bool:
        current_url = page.current_url() or str(packet.get("target_url") or "")
        if _is_listing_board_url(current_url) or _career_surface_url(current_url):
            return True
        visible = self._visible_listing_items(page, packet, max_urls=10)
        return self._candidate_surface_quality(visible, packet) != "nav_dominant"

    def _routing_action_signature(self, candidate: Dict[str, Any]) -> str:
        dom_id = str(candidate.get("dom_id") or "").strip()
        if dom_id:
            return dom_id
        onclick = _normalize_text(candidate.get("onclick"))
        if onclick:
            return onclick
        text = _normalize_text(candidate.get("text")).casefold()
        dom_path_hint = str(candidate.get("dom_path_hint") or "").strip().casefold()
        element_index = candidate.get("element_index")
        if text and dom_path_hint:
            return f"button:{text}:{dom_path_hint}"
        if text and element_index not in (None, ""):
            return f"button:{text}:idx:{int(element_index)}"
        if text:
            return f"button:{text}"
        return ""

    def _normalize_board_entry_candidate(
        self,
        page: BrowserSession,
        candidate: Dict[str, Any],
    ) -> Dict[str, Any] | None:
        text = _normalize_text(candidate.get("text"))
        href = str(candidate.get("href") or "").strip()
        resolved_href = self._resolve_routing_target_url(page, href) if href else ""
        normalized_text = text.casefold()
        normalized_href = str(resolved_href or href or "").casefold()
        element_type = str(candidate.get("kind") or candidate.get("element_type") or "link").strip() or "link"
        action_signature = self._routing_action_signature(candidate) if element_type != "link" or not href else ""
        target_key = resolved_href or href or action_signature or text.casefold()
        if not text and not href and not action_signature:
            return None
        same_domain = False
        if resolved_href:
            same_domain = _normalized_hostname_for_compare(resolved_href) == _normalized_hostname_for_compare(page.current_url())
        ats_platform = _ats_platform_from_url(resolved_href or href)
        likely_job_detail = _likely_job_detail_url(resolved_href or href)
        selection_notes: List[str] = []
        structural_priority = 0
        if any(phrase in normalized_text for phrase in BOARD_ENTRY_STRONG_PHRASES):
            selection_notes.append("strong_intent_text")
            structural_priority += 40
        elif any(phrase in normalized_text for phrase in BOARD_ENTRY_MEDIUM_PHRASES):
            selection_notes.append("medium_intent_text")
            structural_priority += 20
        if not likely_job_detail and any(hint in normalized_href for hint in BOARD_ENTRY_ROUTE_HINTS):
            selection_notes.append("route_hint")
            structural_priority += 15 if ats_platform else 10
        if _brand_matched_recruiting_host(page.current_url(), resolved_href or href):
            selection_notes.append("brand_matched_recruiting_portal")
            structural_priority += 15
        category_score = self._routing_category_score(
            text,
            resolved_href or href,
            career_context=bool(candidate.get("career_context")),
            board_hint=any(phrase in normalized_text for phrase in (*BOARD_ENTRY_STRONG_PHRASES, *BOARD_ENTRY_MEDIUM_PHRASES)),
            ats_hint=bool(ats_platform),
        )
        if category_score >= 12.0:
            selection_notes.append("pure_category_route")
            structural_priority += 25
        elif category_score > 0:
            selection_notes.append("category_route")
            structural_priority += 15
        if bool(candidate.get("nav_like")):
            selection_notes.append("nav_like")
            structural_priority -= 20
        if likely_job_detail:
            selection_notes.append("likely_job_detail")
            structural_priority -= 10
        if any(term in normalized_text or term in normalized_href for term in BOARD_ENTRY_PENALTY_TERMS):
            structural_priority -= 60
            selection_notes.append("penalty_terms")
        if _same_domain_business_route(resolved_href or href, text):
            structural_priority -= 60
            selection_notes.append("same_domain_business_route")
        return {
            "target_key": target_key,
            "text": text,
            "href": href,
            "resolved_href": resolved_href,
            "element_type": element_type,
            "action_signature": action_signature,
            "dom_path_hint": str(candidate.get("dom_path_hint") or "").strip().casefold(),
            "element_index": int(candidate.get("element_index", 0) or 0),
            "career_context": bool(candidate.get("career_context")),
            "nav_like": bool(candidate.get("nav_like")),
            "same_domain": same_domain,
            "ats_platform": ats_platform,
            "likely_job_detail": likely_job_detail,
            "selection_notes": selection_notes,
            "structural_priority": structural_priority,
            "routing_scope_override_applied": "brand_matched_recruiting_portal" in selection_notes,
        }

    def _board_entry_score_details(
        self,
        candidate: Dict[str, Any],
        *,
        page: BrowserSession,
        visited_routing_urls: set[str] | None = None,
        failed_routing_targets: set[str] | None = None,
    ) -> Dict[str, Any]:
        normalized = self._normalize_board_entry_candidate(page, candidate)
        if normalized is None:
            return {"score": None, "selection_notes": [], "routing_scope_override_applied": False}
        notes = [str(item) for item in normalized.get("selection_notes", []) if str(item)]
        target_key = str(normalized.get("target_key") or "")
        if self._discovery_target_disallowed(str(normalized.get("text") or ""), str(normalized.get("resolved_href") or normalized.get("href") or "")):
            notes.append("filtered_out:disallowed_target")
        if target_key and target_key in (visited_routing_urls or set()):
            notes.append("filtered_out:visited_route")
        if target_key and target_key in (failed_routing_targets or set()):
            notes.append("filtered_out:failed_route")
        return {
            "score": None,
            "selection_notes": notes,
            "routing_scope_override_applied": bool(normalized.get("routing_scope_override_applied")),
        }

    def _board_entry_candidates(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        visited_routing_urls: set[str] | None = None,
        failed_routing_targets: set[str] | None = None,
        metrics: Dict[str, Any] | None = None,
    ) -> List[Dict[str, Any]]:
        normalized_candidates: List[Dict[str, Any]] = []
        compatibility: List[Dict[str, Any]] = []
        seen_keys: set[str] = set()
        for item in self._career_page_route_nodes(page):
            normalized = self._normalize_board_entry_candidate(page, item)
            if normalized is None:
                continue
            target_key = str(normalized.get("target_key") or "")
            dedupe_key = target_key or f"{normalized.get('element_type')}::{normalized.get('text')}::{normalized.get('dom_path_hint')}::{normalized.get('element_index')}"
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            target_url = str(normalized.get("resolved_href") or normalized.get("href") or "")
            if self._discovery_target_disallowed(str(normalized.get("text") or ""), target_url):
                continue
            normalized_candidates.append(normalized)
        filtered_candidates: List[Dict[str, Any]] = []
        suppressed_all: List[Dict[str, Any]] = []
        for candidate in normalized_candidates:
            target_key = str(candidate.get("target_key") or "")
            notes = list(candidate.get("selection_notes") or [])
            suppressed = False
            if target_key and target_key in (visited_routing_urls or set()):
                notes.append("filtered_out:visited_route")
                suppressed = True
                if metrics is not None:
                    metrics["routing_loop_prevented_count"] = int(metrics.get("routing_loop_prevented_count", 0) or 0) + 1
            if target_key and target_key in (failed_routing_targets or set()):
                notes.append("filtered_out:failed_route")
                suppressed = True
                if metrics is not None:
                    metrics["routing_loop_prevented_count"] = int(metrics.get("routing_loop_prevented_count", 0) or 0) + 1
            rendered = dict(candidate)
            rendered["selection_notes"] = notes
            suppressed_all.append(rendered)
            if not suppressed:
                filtered_candidates.append(rendered)
        if not filtered_candidates and suppressed_all:
            filtered_candidates = []
            for candidate in suppressed_all:
                retry_candidate = dict(candidate)
                notes = [str(item) for item in retry_candidate.get("selection_notes", []) if str(item)]
                notes.append("fallback_retry_all_candidates")
                retry_candidate["selection_notes"] = list(dict.fromkeys(notes))
                filtered_candidates.append(retry_candidate)
        compatibility = [
            {
                "text": str(item.get("text") or ""),
                "href": str(item.get("href") or item.get("target_key") or ""),
                "resolved_href": str(item.get("resolved_href") or ""),
                "score": None,
                "selection_notes": [str(note) for note in item.get("selection_notes", []) if str(note)],
            }
            for item in filtered_candidates[:20]
        ]
        if metrics is not None:
            metrics["routing_score_reasons"] = compatibility
        return filtered_candidates

    def _same_domain_routing_target(self, page: BrowserSession, candidate: Dict[str, Any]) -> bool:
        resolved_href = str(candidate.get("resolved_href") or self._resolve_routing_target_url(page, str(candidate.get("href") or "")))
        if not resolved_href:
            return False
        return _normalized_hostname_for_compare(resolved_href) == _normalized_hostname_for_compare(page.current_url())

    def _best_board_entry_candidate(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        visited_routing_urls: set[str] | None = None,
        failed_routing_targets: set[str] | None = None,
        metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any] | None:
        candidates = self._board_entry_candidates(
            page,
            packet,
            visited_routing_urls=visited_routing_urls,
            failed_routing_targets=failed_routing_targets,
            metrics=metrics,
        )
        return self._evaluate_candidates_via_llm(
            candidates,
            current_url=page.current_url(),
            visited_routing_urls=list(visited_routing_urls or []),
            failed_routing_targets=list(failed_routing_targets or []),
            packet_type=str(packet.get("packet_type") or ""),
        )

    def _routing_candidate_sort_key(self, candidate: Dict[str, Any]) -> tuple[float, int]:
        """Keep deterministic board-entry ranking [selection ordering] stable across runs and backends."""

        return (
            float(candidate.get("structural_priority") or 0.0),
            -int(candidate.get("element_index", 0) or 0),
        )

    def _board_entry_candidate_is_listing_surface(
        self,
        candidate: Dict[str, Any],
        *,
        current_url: str,
    ) -> bool:
        """Recognize listing/search entry targets [listing surface] so Curator enters the board before any one detail page."""

        target_url = str(candidate.get("resolved_href") or candidate.get("href") or "")
        if not target_url or bool(candidate.get("nav_like")) or bool(candidate.get("likely_job_detail")):
            return False
        if float(candidate.get("structural_priority") or 0.0) <= 0 and not bool(candidate.get("routing_scope_override_applied")):
            return False
        if not (bool(candidate.get("same_domain")) or _hostname_in_employer_scope(current_url, target_url)):
            return False
        normalized_text = _normalize_text(candidate.get("text")).casefold()
        normalized_url = _clean_url_target(target_url).casefold()
        listing_route_hints = (
            "/jobs",
            "/openings",
            "/positions",
            "/job-search",
            "/job-listing",
            "/open-positions",
            "/search",
        )
        if any(phrase in normalized_text for phrase in (*BOARD_ENTRY_STRONG_PHRASES, *BOARD_ENTRY_MEDIUM_PHRASES)):
            return True
        if any(hint in normalized_url for hint in listing_route_hints):
            return True
        if any(token in normalized_text for token in ("search jobs", "search careers", "view jobs", "all jobs", "job listing")):
            return True
        return False

    def _select_board_entry_candidate(
        self,
        candidates_list: List[Dict[str, Any]],
        *,
        current_url: str,
        packet_type: str,
    ) -> Optional[Dict[str, Any]]:
        """Choose one routed target [board entry selection] and annotate why it won so telemetry stays human-reviewable."""

        candidates = [dict(item) for item in candidates_list if isinstance(item, dict)]
        if not candidates:
            return None
        for candidate in candidates:
            if bool(candidate.get("ats_platform")) and str(candidate.get("resolved_href") or "") and not bool(candidate.get("likely_job_detail")):
                selected = dict(candidate)
                selected["selection_notes"] = list(
                    dict.fromkeys([*list(selected.get("selection_notes") or []), "selected_by_stub:ats_hosted"])
                )
                selected["routing_listing_surface_preference_applied"] = False
                selected["routing_preferred_surface_kind"] = "ats_hosted_non_detail"
                selected["routing_suppressed_detail_candidate_count"] = 0
                return selected
        listing_surface_preference_applies = str(packet_type or "") == "career_page"
        if listing_surface_preference_applies:
            listing_surface_candidates = [
                candidate
                for candidate in candidates
                if self._board_entry_candidate_is_listing_surface(candidate, current_url=current_url)
            ]
            detail_candidates = [
                candidate
                for candidate in candidates
                if bool(candidate.get("likely_job_detail"))
                and not bool(candidate.get("nav_like"))
                and (
                    bool(candidate.get("same_domain"))
                    or _hostname_in_employer_scope(
                        current_url,
                        str(candidate.get("resolved_href") or candidate.get("href") or ""),
                    )
                )
                and float(candidate.get("structural_priority") or 0.0) > 0
            ]
            if listing_surface_candidates and detail_candidates:
                selected = max(listing_surface_candidates, key=self._routing_candidate_sort_key)
                selected = dict(selected)
                selected["selection_notes"] = list(
                    dict.fromkeys(
                        [
                            *list(selected.get("selection_notes") or []),
                            "listing_surface_preferred_over_detail",
                            "detail_candidate_suppressed",
                            "selected_by_stub:same_domain_listing_surface",
                        ]
                    )
                )
                selected["routing_listing_surface_preference_applied"] = True
                selected["routing_preferred_surface_kind"] = "listing_surface"
                selected["routing_suppressed_detail_candidate_count"] = len(detail_candidates)
                return selected
        same_domain_candidates = [
            candidate
            for candidate in candidates
            if bool(candidate.get("same_domain"))
            and not bool(candidate.get("nav_like"))
            and float(candidate.get("structural_priority") or 0.0) > 0
        ]
        if same_domain_candidates:
            selected = max(same_domain_candidates, key=self._routing_candidate_sort_key)
            selected = dict(selected)
            selected["selection_notes"] = list(
                dict.fromkeys([*list(selected.get("selection_notes") or []), "selected_by_stub:same_domain_structural"])
            )
            selected["routing_listing_surface_preference_applied"] = False
            selected["routing_preferred_surface_kind"] = (
                "detail_surface" if bool(selected.get("likely_job_detail")) else "same_domain_structural"
            )
            selected["routing_suppressed_detail_candidate_count"] = 0
            return selected
        employer_scope_candidates = []
        for candidate in candidates:
            target_url = str(candidate.get("resolved_href") or candidate.get("href") or "")
            if bool(candidate.get("nav_like")) or not target_url:
                continue
            if not _hostname_in_employer_scope(current_url, target_url):
                continue
            if float(candidate.get("structural_priority") or 0.0) <= 0 and not bool(candidate.get("routing_scope_override_applied")):
                continue
            employer_scope_candidates.append(candidate)
        if employer_scope_candidates:
            selected = max(employer_scope_candidates, key=self._routing_candidate_sort_key)
            selected = dict(selected)
            selected["selection_notes"] = list(
                dict.fromkeys([*list(selected.get("selection_notes") or []), "selected_by_stub:employer_scope_structural"])
            )
            selected["routing_listing_surface_preference_applied"] = False
            selected["routing_preferred_surface_kind"] = (
                "detail_surface" if bool(selected.get("likely_job_detail")) else "employer_scope_structural"
            )
            selected["routing_suppressed_detail_candidate_count"] = 0
            return selected
        return None

    def _evaluate_candidates_via_llm(
        self,
        candidates_list: List[Dict[str, Any]],
        *,
        current_url: str,
        visited_routing_urls: List[str],
        failed_routing_targets: List[str],
        packet_type: str,
        frontend_provider: str = "",
        ats_hints: List[str] | None = None,
    ) -> Optional[Dict[str, Any]]:
        del visited_routing_urls, failed_routing_targets, frontend_provider, ats_hints
        return self._select_board_entry_candidate(
            candidates_list,
            current_url=current_url,
            packet_type=packet_type,
        )

    def _extract_ats_targets_from_html(self, html: str) -> List[str]:
        rendered = str(html or "")
        if not rendered:
            return []
        targets: List[str] = []
        direct_urls = re.findall(
            r"https?://[^\"'\\s<>]+(?:greenhouse\\.io|jobs\\.lever\\.co|jobs\\.ashbyhq\\.com|myworkdayjobs\\.com|workdayjobs\\.com|smartrecruiters\\.com)[^\"'\\s<>]*",
            rendered,
            flags=re.IGNORECASE,
        )
        targets.extend(direct_urls)
        for match in re.findall(r"""["'](?:greenhouse_board_token|boardToken)["']\s*:\s*["']([^"']+)["']""", rendered):
            targets.append(f"https://boards.greenhouse.io/{match}")
        for match in re.findall(r"""["'](?:lever_posting|leverToken)["']\s*:\s*["']([^"']+)["']""", rendered):
            targets.append(f"https://jobs.lever.co/{match}")
        return list(dict.fromkeys([str(item).strip() for item in targets if str(item).strip()]))

    def _fallback_listing_text_from_jobish_url(self, url: str) -> str:
        """Derive readable link text [URL-derived title] when the page exposes a job URL but not a usable anchor label."""

        cleaned = _clean_url_target(url)
        if not cleaned:
            return ""
        parsed = urlparse(cleaned)
        segments = [unquote(segment) for segment in parsed.path.split("/") if segment]
        if not segments:
            return ""
        tail = str(segments[-1] or "").strip()
        if not tail:
            return ""
        if not (_likely_job_detail_url(cleaned) or _looks_like_structured_job_tail(tail)):
            return ""
        rendered = re.sub(r"[-_]+", " ", tail)
        rendered = re.sub(r"\b\d{4,}\b", " ", rendered)
        rendered = re.sub(r"\b(job|jobs|posting|postings|career|careers)\b", " ", rendered, flags=re.IGNORECASE)
        rendered = _normalize_text(rendered).strip(" -/")
        if len(rendered.split()) < 2:
            return ""
        return rendered.title()

    def _html_listing_link_records(
        self,
        page: BrowserSession,
        *,
        limit: int = 240,
    ) -> List[Dict[str, Any]]:
        """Extract job-shaped anchors [HTML fallback] from the current page when live DOM link probes miss public-hub listings."""

        current_url_getter = getattr(page, "current_url", None)
        current_url = _clean_url_target(current_url_getter() if callable(current_url_getter) else "")
        if not current_url or _likely_job_detail_url(current_url):
            return []
        rendered = self._page_html_text(page)
        if not rendered:
            return []
        anchor_pattern = re.compile(
            r"<a\b(?P<attrs>[^>]*?\bhref\s*=\s*(?P<quote>['\"])(?P<href>.*?)(?P=quote)[^>]*)>(?P<body>.*?)</a>",
            flags=re.IGNORECASE | re.DOTALL,
        )
        records: List[Dict[str, Any]] = []
        seen_hrefs: set[str] = set()
        for match in anchor_pattern.finditer(rendered):
            raw_href = html_lib.unescape(str(match.group("href") or "")).strip()
            if not raw_href or raw_href.startswith("#") or raw_href.casefold().startswith(("javascript:", "mailto:", "tel:")):
                continue
            href = _clean_url_target(urljoin(current_url, raw_href))
            if not href or href in seen_hrefs:
                continue
            if not (_hostname_in_employer_scope(current_url, href) or _ats_platform_from_url(href)):
                continue
            attrs = str(match.group("attrs") or "")
            label_match = re.search(
                r"""\b(?:aria-label|title)\s*=\s*(["'])(?P<label>.*?)\1""",
                attrs,
                flags=re.IGNORECASE | re.DOTALL,
            )
            label = html_lib.unescape(str(label_match.group("label") or "")) if label_match else ""
            body = html_lib.unescape(str(match.group("body") or ""))
            body_text = _normalize_text(re.sub(r"<[^>]+>", " ", body))
            text = _normalize_text(label) or body_text or self._fallback_listing_text_from_jobish_url(href)
            if not text and not (_likely_job_detail_url(href) or _ats_platform_from_url(href)):
                continue
            seen_hrefs.add(href)
            records.append(
                {
                    "href": href,
                    "text": text,
                    "surface_kind": "html_fallback",
                    "frame_url": current_url,
                    "context_enriched": False,
                    "html_fallback": True,
                }
            )
            if len(records) >= limit:
                break
        return records

    def _current_surface_listing_item_priority(self, item: Dict[str, Any], *, current_url: str) -> tuple[int, int, int]:
        """Rank listing links [candidate priority] so job-detail and ATS targets beat generic employer navigation on public hubs."""

        href = _clean_url_target(item.get("href"))
        text = _normalize_text(item.get("text"))
        score = 0
        if _ats_platform_from_url(href):
            score += 240
        if _likely_job_detail_url(href):
            score += 180
        elif _career_surface_url(href):
            score += 40
        if _looks_like_job_link_text(text):
            score += 120
        if _hostname_in_employer_scope(current_url, href):
            score += 40
        if bool(item.get("context_enriched")):
            score += 15
        if bool(item.get("html_fallback")):
            score += 20
        return score, len(text), len(href)

    def _current_surface_listing_link_items(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
        scoped: bool = True,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        """Merge live and HTML link evidence [listing fallback] so public careers hubs stay deterministic across browser backends."""

        items = self._effective_surface_links(page, metrics=metrics, scoped=scoped, limit=limit)
        current_url_getter = getattr(page, "current_url", None)
        current_url_value = current_url_getter() if callable(current_url_getter) else packet.get("target_url")
        current_url = _clean_url_target(current_url_value or packet.get("target_url"))
        if str(packet.get("packet_type") or "") != "career_page" or not current_url or _likely_job_detail_url(current_url):
            return items
        html_items = self._html_listing_link_records(page, limit=max(limit, 240))
        if not html_items:
            return items
        if metrics is not None:
            metrics["public_hub_html_listing_fallback_used"] = True
            metrics["public_hub_html_job_anchor_count"] = max(
                int(metrics.get("public_hub_html_job_anchor_count", 0) or 0),
                len(html_items),
            )
        merged: Dict[str, Dict[str, Any]] = {}
        for item in [*html_items, *items]:
            if not isinstance(item, dict):
                continue
            href = _clean_url_target(item.get("href"))
            if not href:
                continue
            candidate = dict(item)
            if not _normalize_text(candidate.get("text")):
                candidate["text"] = self._fallback_listing_text_from_jobish_url(href)
            existing = merged.get(href)
            if existing is None:
                merged[href] = candidate
                continue
            if self._current_surface_listing_item_priority(candidate, current_url=current_url) > self._current_surface_listing_item_priority(
                existing,
                current_url=current_url,
            ):
                merged[href] = candidate
        ranked = sorted(
            merged.values(),
            key=lambda item: self._current_surface_listing_item_priority(item, current_url=current_url),
            reverse=True,
        )
        return ranked[:limit]

    def _surface_outbound_ats_targets(
        self,
        page: BrowserSession,
        *,
        metrics: Dict[str, Any] | None = None,
        scoped: bool = True,
        limit: int = 200,
    ) -> List[str]:
        """Collect visible outbound ATS links [outbound ATS harvest] from the live surface before broader fallback search."""

        targets: List[str] = []
        for item in self._effective_surface_links(page, metrics=metrics, scoped=scoped, limit=limit):
            href = _clean_url_target(item.get("href"))
            if href and _ats_platform_from_url(href):
                targets.append(href)
        for item in self._html_listing_link_records(page, limit=limit):
            href = _clean_url_target(item.get("href"))
            if href and _ats_platform_from_url(href):
                targets.append(href)
        return list(dict.fromkeys(targets))

    def _public_hub_visible_listing_evidence(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
        limit: int = 120,
    ) -> Dict[str, Any]:
        """Summarize live listing evidence [public-hub evidence] so discovery can prefer current-page jobs over generic search."""

        controls = self._career_page_navigation_controls(page, metrics=metrics)
        links = self._current_surface_listing_link_items(page, packet, metrics=metrics, scoped=True, limit=limit)
        current_url = str(page.current_url() or packet.get("target_url") or "")
        visible_job_anchor_count = 0
        for item in links:
            href = _clean_url_target(item.get("href"))
            text = _normalize_text(item.get("text"))
            if not href:
                continue
            if _ats_platform_from_url(href):
                visible_job_anchor_count += 1
                continue
            if _likely_job_detail_url(href) and (
                _normalized_hostname_for_compare(href) == _normalized_hostname_for_compare(current_url)
                or _hostname_in_employer_scope(current_url, href)
            ):
                visible_job_anchor_count += 1
                continue
            if text and not self._listing_url_rejection_reason(current_url, href, text, packet):
                visible_job_anchor_count += 1
        scoped_listing_form_detected = bool(controls.get("scoped_listing_form_detected"))
        explicit_ats_link_count = len(self._surface_outbound_ats_targets(page, metrics=metrics, scoped=True, limit=limit))
        evidence = {
            "visible_job_anchor_count": int(visible_job_anchor_count),
            "explicit_ats_link_count": int(explicit_ats_link_count),
            "scoped_listing_form_detected": bool(scoped_listing_form_detected),
            "strong_visible_listing_evidence": bool(
                explicit_ats_link_count > 0
                or visible_job_anchor_count >= 3
                or (visible_job_anchor_count >= 1 and scoped_listing_form_detected)
            ),
        }
        if metrics is not None:
            metrics["public_hub_visible_job_anchor_count"] = max(
                int(metrics.get("public_hub_visible_job_anchor_count", 0) or 0),
                int(evidence["visible_job_anchor_count"]),
            )
            metrics["public_hub_scoped_listing_form_detected"] = bool(
                metrics.get("public_hub_scoped_listing_form_detected")
            ) or bool(scoped_listing_form_detected)
        return evidence

    def _public_hub_should_prefer_visible_listing_evidence(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any] | None = None,
    ) -> bool:
        """Return whether the current public careers page [listing hub] already shows enough job evidence to skip generic search first."""

        if str(packet.get("packet_type") or "") != "career_page":
            return False
        evidence = self._public_hub_visible_listing_evidence(page, packet, metrics=metrics)
        return bool(evidence.get("strong_visible_listing_evidence"))

    def _discovered_ats_targets(self, page: BrowserSession) -> List[str]:
        targets: List[str] = []
        current_url_getter = getattr(page, "current_url", None)
        current_url = current_url_getter() if callable(current_url_getter) else ""
        if current_url:
            targets.append(current_url)
        targets.extend(self._page_frame_urls(page))
        targets.extend(self._surface_outbound_ats_targets(page, scoped=True, limit=200))
        collect_links = getattr(page, "collect_links", None)
        if callable(collect_links):
            for item in collect_links():
                href = str(item.get("href") or "").strip()
                if href:
                    targets.append(href)
        targets.extend(self._extract_ats_targets_from_html(self._page_html_text(page)))
        return [item for item in dict.fromkeys(targets) if _ats_platform_from_url(item)]

    def _workday_recovery_guard(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
    ) -> str:
        page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
        provider_unavailable = self._provider_unavailable_status(page)
        self._record_provider_unavailable_metrics(metrics, provider_unavailable)
        if provider_unavailable:
            self._log_progress(
                f"provider_unavailable reason={str(provider_unavailable.get('reason') or 'source_temporarily_unavailable')[:180]} url={str(provider_unavailable.get('url') or '')[:180]}",
                packet=packet,
                backend=backend_name,
            )
            return "source_temporarily_unavailable"
        auth_surface = self._auth_surface_status(page)
        self._record_auth_surface_metrics(metrics, auth_surface)
        if auth_surface:
            self._log_progress(
                f"auth_surface_detected reason={str(auth_surface.get('reason') or 'source_auth_required')[:180]} url={str(auth_surface.get('url') or '')[:180]}",
                packet=packet,
                backend=backend_name,
            )
            return "source_auth_required"
        waf_status = self._career_page_waf_status(page)
        self._record_bot_detection_metrics(metrics, waf_status)
        if waf_status.get("detected"):
            self._log_progress(
                f"workday_recovery_blocked reason={str(waf_status.get('reason') or 'workday_waf_blocked')[:180]}",
                packet=packet,
                backend=backend_name,
            )
            return str(waf_status.get("reason") or "workday_waf_blocked")
        return ""

    def _set_recovered_ats_target(
        self,
        metrics: Dict[str, Any],
        *,
        target: str,
        platform: str,
        pivot_reason: str,
    ) -> None:
        metrics["recovered_ats_target"] = str(target or "")
        metrics["recovered_ats_platform"] = str(platform or "")
        metrics["post_route_ats_pivot_reason"] = str(pivot_reason or "")

    def _has_recovered_ats_target(self, metrics: Dict[str, Any]) -> bool:
        return bool(str(metrics.get("recovered_ats_target") or "").strip() and str(metrics.get("recovered_ats_platform") or "").strip())

    def _search_provider_delay(self) -> None:
        if not self.searxng_rate_limit_enabled:
            return
        delay = random.uniform(self.searxng_min_delay_seconds, self.searxng_max_delay_seconds)
        time.sleep(max(0.0, delay))

    def _provider_unavailable_status(self, page: BrowserSession) -> Dict[str, str]:
        current_url = str(page.current_url() or "").strip()
        title = _clean_page_title(page.title())
        body = _normalize_text(page.body_text())
        url_lower = current_url.casefold()
        title_lower = title.casefold()
        body_lower = body.casefold()
        if "workday" not in url_lower and "workday" not in title_lower and "workday" not in body_lower:
            return {}
        if "maintenance-page" in url_lower or any(marker in title_lower for marker in PROVIDER_UNAVAILABLE_TITLE_MARKERS) or any(
            marker in body_lower for marker in PROVIDER_UNAVAILABLE_BODY_MARKERS
        ):
            return {
                "detected": "true",
                "reason": "workday_maintenance_page",
                "url": current_url,
            }
        return {}

    def _record_provider_unavailable_metrics(self, metrics: Dict[str, Any], status: Dict[str, str]) -> None:
        if not status:
            return
        metrics["provider_unavailable_detected"] = True
        metrics["provider_unavailable_reason"] = str(status.get("reason") or "")
        metrics["provider_unavailable_url"] = str(status.get("url") or "")
        self._record_surface_classification(metrics, confidence=0.95, reason=str(status.get("reason") or "provider_unavailable"))

    def _board_recovery_target_kind(self, url: str) -> str:
        raw_url = str(url or "").strip()
        normalized = raw_url.casefold()
        if not normalized:
            return ""
        if "maintenance-page" in normalized:
            return "maintenance"
        if any(token in normalized for token in ("/autofillwithresume", "/apply/")):
            return "apply_only"
        if any(token in normalized for token in ("/candidate", "/candidates", "/login", "/signin")):
            return "candidate_portal"
        parsed = urlparse(raw_url)
        hostname = _normalized_hostname_for_compare(raw_url)
        path = parsed.path.casefold()
        segments = [segment for segment in path.split("/") if segment]
        board_segments = {"search", "jobs", "careers", "openings", "positions", "vacancies"}
        if "ashbyhq.com" in hostname:
            if len(segments) >= 2 and _looks_like_structured_job_tail(segments[-1]):
                return "detail_surface"
            if len(segments) <= 1:
                return "board_surface"
        if "lever.co" in hostname:
            if len(segments) >= 2 and segments[-1]:
                return "detail_surface"
            if len(segments) <= 1:
                return "board_surface"
        if any(segment in board_segments for segment in segments):
            if _likely_job_detail_url(raw_url) and len(segments) >= 2 and _looks_like_structured_job_tail(segments[-1]):
                return "detail_surface"
            return "board_surface"
        if _likely_job_detail_url(raw_url):
            return "detail_surface"
        return "unknown"

    def _assess_board_recovery_url(self, url: str, company_domain: str) -> tuple[float, str, str]:
        normalized = str(url or "").casefold()
        if not normalized:
            return -100.0, "", "empty_url"
        if any(token in normalized for token in ("glassdoor", "ziprecruiter", "talent.com", "jobrapido", "simplyhired")):
            return -100.0, "search_aggregator", "aggregator_host"
        kind = self._board_recovery_target_kind(url)
        if kind == "maintenance":
            return -100.0, kind, "maintenance_page"
        if kind == "apply_only":
            return -100.0, kind, "apply_only_path"
        if kind == "candidate_portal":
            return -100.0, kind, "candidate_or_login_path"
        route = classify_ats_route(url)
        if route.matched:
            if route.ats_platform == "Workday" and kind not in {"board_surface", "detail_surface"}:
                return -100.0, kind or "workday_surface", "workday_untrusted_shape"
            hostname = _normalized_hostname_for_compare(url)
            same_employer_domain = bool(
                company_domain and (hostname == company_domain or hostname.endswith(f".{company_domain}"))
            )
            if kind == "detail_surface" and not same_employer_domain:
                return -25.0, kind, "cross_employer_detail_surface"
            score = 20.0 if kind == "board_surface" else (12.0 if same_employer_domain else 4.0)
            return score, kind or "ats_surface", ""
        hostname = _normalized_hostname_for_compare(url)
        if company_domain and (hostname == company_domain or hostname.endswith(f".{company_domain}")):
            if kind == "board_surface":
                return 12.0, kind, ""
            if kind == "detail_surface":
                return 8.0, kind, ""
        return -10.0, kind or "unknown", "unrelated_domain_without_evidence"
