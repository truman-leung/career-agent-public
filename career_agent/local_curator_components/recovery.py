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
"""Internal Curator recovery implementation."""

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
from ..ats_cache import (
    cached_route_for_source,
    lookup_ats_hint,
    lookup_same_day_provider_unavailable_recovery,
    refresh_ats_hint,
    refresh_provider_unavailable_recovery,
)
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
from ..local_curator_traces import _record_llm_metrics
from .facade import install_local_curator_exports


install_local_curator_exports(
    globals(),
    _local_curator_models,
    _local_curator_helpers,
    _local_curator_traces,
)

class LocalCuratorRecoveryMixin:
    def _lookup_provider_unavailable_recovery_hint(self, origin_url: str) -> Dict[str, Any] | None:
        """Reuse one same-day outage recovery hint [recovery hint] so repeated hosted ATS failures stay deterministic."""

        now_iso = utc_now_iso()
        today_utc = str(now_iso.split("T", 1)[0] if "T" in now_iso else now_iso)
        return lookup_same_day_provider_unavailable_recovery(self.config, origin_url, today_utc=today_utc)

    def _remember_provider_unavailable_recovery_hint(
        self,
        *,
        origin_url: str,
        selected_url: str,
        source: str,
    ) -> Dict[str, Any]:
        """Persist one same-day outage recovery hint [recovery hint refresh] after a trusted recovery succeeds."""

        return refresh_provider_unavailable_recovery(
            self.config,
            origin_url=origin_url,
            selected_url=selected_url,
            canonical_url=selected_url,
            source=source,
        )

    def _search_provider_search(self, query: str) -> List[Dict[str, str]]:
        if self.search_provider != "searxng" or not self.searxng_base_url:
            return []
        self._search_provider_delay()
        base = self.searxng_base_url.rstrip("/")
        parsed = urlparse(base)
        path = parsed.path or "/search"
        query_string = urlencode({"q": query, "format": "json"})
        request_url = urlunparse((parsed.scheme, parsed.netloc, path, "", query_string, ""))
        try:
            req = urllib.request.Request(
                request_url,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=self.searxng_timeout_seconds) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib_error.HTTPError:
            return []
        except Exception:
            return []
        results = payload.get("results") if isinstance(payload, dict) else []
        normalized: List[Dict[str, str]] = []
        for item in results or []:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or item.get("link") or "").strip()
            title = str(item.get("title") or "").strip()
            snippet = _normalize_text(item.get("content") or item.get("snippet") or item.get("description") or "")
            if len(snippet) > 250:
                snippet = snippet[:250].rstrip()
            source = str(item.get("engine") or item.get("source") or "").strip()
            if url:
                normalized.append({"url": url, "title": title, "snippet": snippet, "source": source})
        return normalized

    def _same_employer_domain_for_recovery(
        self,
        origin_url: str,
        candidate_url: str,
        candidate_title: str = "",
    ) -> bool:
        origin_host = _normalized_hostname_for_compare(origin_url)
        candidate_host = _normalized_hostname_for_compare(candidate_url)
        if not origin_host or not candidate_host:
            return False
        if candidate_host == origin_host:
            return True
        if candidate_host.endswith(f".{origin_host}") or origin_host.endswith(f".{candidate_host}"):
            return True
        return _brand_matched_recruiting_host(origin_url, candidate_url, candidate_title)

    def _board_recovery_rejection_reason(self, url: str) -> str:
        normalized = str(url or "").casefold()
        if not normalized:
            return "empty_url"
        if any(host in normalized for host in ("indeed.com", "glassdoor.com", "linkedin.com", "builtin.com", "ziprecruiter.com", "simplyhired.com")):
            return "aggregator_host"
        if any(token in normalized for token in ("/investors", "/press", "/news")):
            return "corporate_boilerplate"
        kind = self._board_recovery_target_kind(url)
        if kind == "maintenance":
            return "maintenance_page"
        if kind == "apply_only":
            return "apply_only_path"
        if kind == "candidate_portal":
            return "candidate_or_login_path"
        if _likely_job_detail_url(url) and not _ats_platform_from_url(url):
            return "non_ats_deep_link"
        return ""

    def _board_recovery_candidate_payload(
        self,
        item: Dict[str, str],
        *,
        origin_url: str,
    ) -> Dict[str, Any]:
        url = str(item.get("url") or "").strip()
        title = _normalize_text(item.get("title"))
        snippet = _normalize_text(item.get("snippet"))
        hostname = _normalized_hostname_for_compare(url)
        kind = self._board_recovery_target_kind(url)
        ats_platform = _ats_platform_from_url(url)
        same_employer_domain = self._same_employer_domain_for_recovery(origin_url, url, title)
        likely_job_detail = _likely_job_detail_url(url)
        cross_employer_detail_risk = bool(ats_platform and likely_job_detail and not same_employer_domain)
        route = classify_ats_route(url)
        return {
            "target_key": url,
            "url": url,
            "hostname": hostname,
            "title": title,
            "snippet": snippet,
            "source": str(item.get("source") or ""),
            "kind": kind,
            "ats_platform": ats_platform,
            "same_employer_domain": same_employer_domain,
            "likely_job_detail": likely_job_detail,
            "cross_employer_detail_risk": cross_employer_detail_risk,
            "reconstructable_ats_path": bool(route.matched and route.ats_platform),
        }

    def _board_recovery_llm_prompt(
        self,
        *,
        target_employer: str,
        original_target_url: str,
        current_routed_url: str,
        current_page_title: str,
        frontend_provider: str,
        frontend_provider_strategy: str,
        routed_surface_state: str,
        candidates: List[Dict[str, Any]],
    ) -> tuple[str, str]:
        system_prompt = (
            "You are an expert routing agent for an automated job-scraping system. "
            f'The system was trying to scrape jobs for the employer "{target_employer}" '
            f"(Original Domain: {_normalized_hostname_for_compare(original_target_url)}). "
            "Choose the single most trustworthy URL that represents the employer's real jobs board, "
            "career hub, or ATS listing page. Prefer ATS listing surfaces first, then canonical employer careers hubs. "
            "Reject cross-employer ATS contamination and prefer root boards over deep links. "
            'If none are trustworthy enough, return action "prefer_current_surface". '
            'Respond with JSON only using keys action, target_key, reason, confidence. '
            'Allowed actions are accept_candidate, reject_candidate, prefer_current_surface. '
            "Do not use markdown fences. Do not add prose before or after the JSON. Do not add extra keys. "
            'Example accept_candidate: {"action":"accept_candidate","target_key":"https://www.shopify.com/careers","reason":"canonical employer careers hub","confidence":0.92}. '
            'Example prefer_current_surface: {"action":"prefer_current_surface","target_key":"","reason":"candidate trust is insufficient","confidence":0.81}.'
        )
        user_message = json.dumps(
            {
                "target_employer": target_employer,
                "original_target_url": original_target_url,
                "current_routed_url": current_routed_url,
                "current_page_title": current_page_title,
                "frontend_provider": frontend_provider,
                "frontend_provider_strategy": frontend_provider_strategy,
                "routed_surface_state": routed_surface_state,
                "candidates": candidates[:8],
            },
            ensure_ascii=True,
        )
        return system_prompt, user_message

    def _coerce_board_recovery_llm_output(
        self,
        raw_text: str,
        *,
        candidates: List[Dict[str, Any]],
    ) -> Dict[str, Any] | None:
        cleaned = str(raw_text or "").strip()
        if not cleaned:
            return None
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
        matched_by_url = {
            _clean_url_target(str(item.get("url") or "")): dict(item)
            for item in candidates
            if _clean_url_target(str(item.get("url") or ""))
        }
        matched_by_target = {
            str(item.get("target_key") or "").strip(): dict(item)
            for item in candidates
            if str(item.get("target_key") or "").strip()
        }
        try:
            payload = json.loads(cleaned)
        except Exception:
            payload = None
        if isinstance(payload, dict):
            action = str(payload.get("action") or "").strip()
            target_key = str(payload.get("target_key") or payload.get("target") or payload.get("target_url") or "").strip()
            normalized_target = _clean_url_target(target_key) or target_key
            if action == "route" and normalized_target:
                matched = matched_by_url.get(normalized_target) or matched_by_target.get(normalized_target)
                if matched is not None:
                    return {
                        "action": "accept_candidate",
                        "target_key": str(matched.get("target_key") or normalized_target),
                        "confidence": float(payload.get("confidence") or 1.0),
                        "reason": str(payload.get("reason") or "route_alias_output").strip()[:100],
                    }
            return payload
        normalized_url = _clean_url_target(cleaned)
        if normalized_url:
            matched = matched_by_url.get(normalized_url)
            if matched is not None:
                return {
                    "action": "accept_candidate",
                    "target_key": str(matched.get("target_key") or normalized_url),
                    "confidence": 1.0,
                    "reason": "bare_url_output",
                }
        embedded_matches: List[str] = []
        for match in re.findall(r"https?://[^\s<>)\"'`]+", cleaned):
            candidate_url = _clean_url_target(match.rstrip(".,;:!?)]}"))
            if candidate_url and candidate_url in matched_by_url and candidate_url not in embedded_matches:
                embedded_matches.append(candidate_url)
        if len(embedded_matches) != 1:
            return None
        matched = matched_by_url[embedded_matches[0]]
        return {
            "action": "accept_candidate",
            "target_key": str(matched.get("target_key") or embedded_matches[0]),
            "confidence": 1.0,
            "reason": "embedded_url_output",
        }

    def _judge_board_recovery_candidates_with_llm(
        self,
        *,
        packet_id: str,
        packet_type: str,
        target_employer: str,
        original_target_url: str,
        current_routed_url: str,
        current_page_title: str,
        frontend_provider: str,
        frontend_provider_strategy: str,
        routed_surface_state: str,
        candidates: List[Dict[str, Any]],
        metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        metrics["board_recovery_llm_attempted"] = True
        bounded_candidates = [dict(item) for item in candidates[:8] if isinstance(item, dict)]
        metrics["board_recovery_llm_candidate_count"] = len(bounded_candidates)
        runtime = dict(self.curator_llm or {})
        runtime["temperature"] = 0.0
        runtime["max_output_tokens"] = 150
        runtime["timeout_seconds"] = 120
        system_prompt, user_message = self._board_recovery_llm_prompt(
            target_employer=target_employer,
            original_target_url=original_target_url,
            current_routed_url=current_routed_url,
            current_page_title=current_page_title,
            frontend_provider=frontend_provider,
            frontend_provider_strategy=frontend_provider_strategy,
            routed_surface_state=routed_surface_state,
            candidates=bounded_candidates,
        )
        try:
            response = self._invoke_curator_llm_with_debug(
                stage="board_recovery",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                metrics=metrics,
                failure_reason_prefix="llm_error",
                packet_id=packet_id,
                packet_type=packet_type,
                target_url=original_target_url,
                current_url=current_routed_url,
            )
            metrics["board_recovery_llm_invoked"] = True
            metadata = response.get("metadata") if isinstance(response, dict) else None
            if isinstance(metadata, dict):
                _record_llm_metrics(metrics, metadata)
            raw_text = str((response or {}).get("text") or "").strip()
        except Exception as exc:
            return {
                "action": "prefer_current_surface",
                "target_key": "",
                "confidence": 0.0,
                "reason": _llm_exception_reason("llm_error", exc),
            }
        payload = self._coerce_board_recovery_llm_output(raw_text, candidates=bounded_candidates)
        if not isinstance(payload, dict):
            self._record_curator_llm_debug_capture(
                stage="board_recovery",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                failure_reason="invalid_output",
                metrics=metrics,
                packet_id=packet_id,
                packet_type=packet_type,
                target_url=original_target_url,
                current_url=current_routed_url,
                response_text=raw_text,
                response_payload=response,
                metadata=metadata if isinstance(metadata, dict) else None,
            )
            return {
                "action": "prefer_current_surface",
                "target_key": "",
                "confidence": 0.0,
                "reason": "invalid_output",
            }
        action = str(payload.get("action") or "").strip()
        target_key = str(payload.get("target_key") or payload.get("target") or "").strip()
        confidence = float(payload.get("confidence") or 0.0)
        reason = str(payload.get("reason") or "").strip()[:100]
        if action not in {"accept_candidate", "reject_candidate", "prefer_current_surface"}:
            self._record_curator_llm_debug_capture(
                stage="board_recovery",
                runtime=runtime,
                system_prompt=system_prompt,
                user_message=user_message,
                failure_reason="invalid_output",
                metrics=metrics,
                packet_id=packet_id,
                packet_type=packet_type,
                target_url=original_target_url,
                current_url=current_routed_url,
                response_text=raw_text,
                response_payload=response,
                metadata=metadata if isinstance(metadata, dict) else None,
            )
            return {
                "action": "prefer_current_surface",
                "target_key": "",
                "confidence": 0.0,
                "reason": "invalid_output",
            }
        if confidence < 0.75:
            return {
                "action": "prefer_current_surface",
                "target_key": "",
                "confidence": confidence,
                "reason": "low_confidence",
            }
        return {
            "action": action,
            "target_key": target_key,
            "confidence": confidence,
            "reason": reason,
        }

    def _recover_board_target_via_search(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        prefer_employer_queries: bool = False,
    ) -> str:
        origin_url = str(packet.get("target_url") or page.current_url() or "")
        current_url = str(page.current_url() or origin_url)
        company_domain = _normalized_hostname_for_compare(origin_url or current_url)
        company_name = _resolve_company_candidate(
            packet.get("company"),
            self._infer_company_from_url(origin_url or current_url),
            _domain_root_for_url(origin_url or current_url),
        )
        queries = self._board_recovery_queries(
            company_name,
            company_domain,
            prefer_employer_queries=prefer_employer_queries,
        )
        pooled_results: List[Dict[str, str]] = []
        seen_urls: set[str] = set()
        for query in queries[: max(self.searxng_max_attempts, 3)]:
            metrics["board_recovery_used"] = True
            metrics["board_recovery_attempts"] = int(metrics.get("board_recovery_attempts", 0) or 0) + 1
            metrics["board_recovery_queries"] = list(dict.fromkeys([*list(metrics.get("board_recovery_queries") or []), query]))
            self._log_progress(
                f"board_recovery_search query={query[:220]} provider={self.search_provider}",
                packet=packet,
                backend=backend_name,
            )
            for item in self._search_provider_search(query):
                url = _clean_url_target(item.get("url"))
                if not url:
                    continue
                normalized_key = urldefrag(url)[0].rstrip("/")
                if normalized_key in seen_urls:
                    continue
                seen_urls.add(normalized_key)
                pooled_results.append(
                    {
                        "url": url,
                        "title": str(item.get("title") or "").strip(),
                        "snippet": _normalize_text(item.get("snippet")),
                        "source": str(item.get("source") or ""),
                    }
                )
        metrics["board_recovery_candidate_count"] = len(pooled_results)
        metrics["board_recovery_candidate_snippet_available_count"] = sum(
            1 for item in pooled_results if str(item.get("snippet") or "").strip()
        )
        viable_candidates: List[Dict[str, Any]] = []
        last_rejected_reason = ""
        last_rejected_kind = ""
        for item in pooled_results:
            url = str(item.get("url") or "")
            kind = self._board_recovery_target_kind(url)
            rejection_reason = self._board_recovery_rejection_reason(url)
            if rejection_reason:
                last_rejected_reason = rejection_reason
                last_rejected_kind = kind
                continue
            viable_candidates.append(self._board_recovery_candidate_payload(item, origin_url=origin_url))
        if not viable_candidates:
            metrics["board_recovery_target_accepted"] = False
            metrics["board_recovery_target_rejected_reason"] = last_rejected_reason
            metrics["board_recovery_target_kind"] = last_rejected_kind
            return ""
        strong_candidates = [
            candidate
            for candidate in viable_candidates
            if str(candidate.get("kind") or "") == "board_surface"
            and not bool(candidate.get("likely_job_detail"))
            and (
                bool(candidate.get("same_employer_domain"))
                or bool(candidate.get("ats_platform"))
            )
        ]
        if len(strong_candidates) == 1:
            selected = strong_candidates[0]
            metrics["board_recovery_success"] = True
            metrics["board_recovery_target_accepted"] = True
            metrics["board_recovery_target_rejected_reason"] = ""
            metrics["board_recovery_target_kind"] = str(selected.get("kind") or "")
            return str(selected.get("url") or "")
        remaining_candidates = viable_candidates[:8]
        while remaining_candidates:
            decision = self._judge_board_recovery_candidates_with_llm(
                packet_id=str(packet.get("packet_id") or ""),
                packet_type=str(packet.get("packet_type") or ""),
                target_employer=company_name,
                original_target_url=origin_url,
                current_routed_url=current_url,
                current_page_title=_clean_page_title(page.title()) if hasattr(page, "title") else "",
                frontend_provider=str(metrics.get("frontend_provider") or ""),
                frontend_provider_strategy=str(metrics.get("frontend_provider_strategy") or ""),
                routed_surface_state=str(metrics.get("routed_surface_state") or ""),
                candidates=remaining_candidates,
                metrics=metrics,
            )
            metrics["board_recovery_llm_decision"] = str(decision.get("action") or "")
            metrics["board_recovery_llm_reason"] = str(decision.get("reason") or "")[:100]
            metrics["board_recovery_prefer_current_surface"] = str(decision.get("action") or "") == "prefer_current_surface"
            if decision.get("action") == "accept_candidate":
                selected = next(
                    (
                        candidate
                        for candidate in remaining_candidates
                        if str(candidate.get("target_key") or "") == str(decision.get("target_key") or "")
                    ),
                    None,
                )
                if selected is None:
                    metrics["board_recovery_llm_decision"] = "prefer_current_surface"
                    metrics["board_recovery_llm_reason"] = "invalid_target"
                    metrics["board_recovery_prefer_current_surface"] = True
                    metrics["board_recovery_target_accepted"] = False
                    return ""
                metrics["board_recovery_success"] = True
                metrics["board_recovery_target_accepted"] = True
                metrics["board_recovery_target_rejected_reason"] = ""
                metrics["board_recovery_target_kind"] = str(selected.get("kind") or "")
                metrics["board_recovery_llm_selected_url"] = str(selected.get("url") or "")
                return str(selected.get("url") or "")
            if decision.get("action") == "reject_candidate":
                target_key = str(decision.get("target_key") or "")
                remaining_candidates = [
                    candidate for candidate in remaining_candidates if str(candidate.get("target_key") or "") != target_key
                ]
                if len(remaining_candidates) == len(viable_candidates[:8]):
                    remaining_candidates = remaining_candidates[1:]
                continue
            metrics["board_recovery_target_accepted"] = False
            return ""
        metrics["board_recovery_target_accepted"] = False
        metrics["board_recovery_prefer_current_surface"] = True
        return ""

    def _recover_provider_unavailable_career_page(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        """Attempt one bounded board recovery [provider-unavailable recovery] before preserving a temporary-outage block."""

        metrics["provider_unavailable_recovery_attempted"] = True
        origin_url = str(packet.get("target_url") or page.current_url() or "")
        metrics["provider_unavailable_original_target_url"] = origin_url
        cached_recovery = self._lookup_provider_unavailable_recovery_hint(origin_url)
        if cached_recovery:
            recovered_url = str(cached_recovery.get("selected_url") or "")
            if recovered_url:
                metrics["provider_unavailable_recovery_cache_hit"] = True
                metrics["provider_unavailable_recovery_hint_source"] = str(
                    cached_recovery.get("source") or "same_day_cache"
                )
                metrics["provider_unavailable_recovery_canonical_url"] = str(
                    cached_recovery.get("canonical_url") or recovered_url
                )
                metrics["provider_unavailable_recovery_outcome"] = "recovered_target"
                metrics["provider_unavailable_recovery_selected_url"] = recovered_url
                self._log_progress(
                    f"board_recovery_selected url={recovered_url[:220]} trigger=provider_unavailable_cache",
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
        recovered_url = self._recover_board_target_via_search(
            page,
            packet,
            metrics=metrics,
            backend_name=backend_name,
            prefer_employer_queries=True,
        )
        if not recovered_url:
            metrics["provider_unavailable_recovery_outcome"] = "no_trusted_target"
            return None
        cache_refresh = self._remember_provider_unavailable_recovery_hint(
            origin_url=origin_url,
            selected_url=recovered_url,
            source="search_provider",
        )
        metrics["provider_unavailable_recovery_cache_hit"] = False
        metrics["provider_unavailable_recovery_hint_source"] = str(
            (cache_refresh.get("entry") or {}).get("source") or "search_provider"
        )
        metrics["provider_unavailable_recovery_canonical_url"] = str(
            (cache_refresh.get("entry") or {}).get("canonical_url") or recovered_url
        )
        metrics["provider_unavailable_recovery_outcome"] = "recovered_target"
        metrics["provider_unavailable_recovery_selected_url"] = recovered_url
        self._log_progress(
            f"board_recovery_selected url={recovered_url[:220]} trigger=provider_unavailable",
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

    def _apply_recovered_board_target(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        recovered_url: str,
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        if not recovered_url:
            return None
        metrics["blocked_recovery_selected_url"] = recovered_url
        platform = _ats_platform_from_url(recovered_url)
        if platform:
            api_jobs = self._try_ats_api_fetch_for_target(recovered_url, platform, packet, metrics=metrics)
            if api_jobs is not None:
                return self._process_api_job_results(
                    api_jobs,
                    dict(
                        packet,
                        target_url=recovered_url,
                        ats_platform=platform,
                        recovered_ats_target=recovered_url,
                        recovered_ats_platform=platform,
                        post_route_ats_pivot_reason=(
                            "workday_session_api_target" if platform == "Workday" else f"{platform.casefold()}_api_target"
                        ),
                    ),
                    backend_name="ats_api",
                    detail_runtime=detail_runtime,
                    detail_backend_name=detail_backend_name,
                    seed_metrics=metrics,
                )
        page.navigate(recovered_url)
        page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
        metrics["discovery_collection_mode"] = "routed_surface"
        if platform == "Workday":
            reason = self._workday_recovery_guard(page, packet, metrics=metrics, backend_name=backend_name)
            if reason:
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet.get("packet_type"),
                    "target_url": recovered_url,
                    "status": "blocked",
                    "reason": reason,
                    "captures": [],
                    "metrics": metrics,
                }
            self._set_recovered_ats_target(
                metrics,
                target=recovered_url,
                platform="Workday",
                pivot_reason="workday_target",
            )
            self._record_vanity_ats_inference(metrics, stage="board_recovery", platform="Workday", used=True)
            workday_route = classify_ats_route(recovered_url)
            if workday_route.matched:
                self._refresh_ats_hint_cache(
                    str(packet.get("target_url") or recovered_url),
                    workday_route,
                    evidence_stage="board_recovery",
                    metrics=metrics,
                    packet=packet,
                )
        return None

    def _recover_planner_blocked_career_page(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        metrics["blocked_recovery_trigger"] = "planner_mark_blocked"
        recovered_url = self._recover_board_target_via_search(page, packet, metrics=metrics, backend_name=backend_name)
        if not recovered_url:
            return None
        metrics["recovery_override_applied"] = True
        metrics["planner_stop_reason"] = "blocked_recovery_override"
        self._log_progress(
            f"board_recovery_selected url={recovered_url[:220]} trigger=planner_mark_blocked",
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

    def _resume_planner_blocked_career_page(
        self,
        page: BrowserSession,
        browser: BrowserRuntime,
        packet: Dict[str, Any],
        *,
        blocked_reason: str,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
        fallback_retry: int,
        listing_limit: int,
        stop_after_first_valid_capture: bool,
    ) -> Dict[str, Any] | None:
        if str(packet.get("packet_type") or "") != "career_page":
            return None
        if str(metrics.get("planner_stop_reason") or "") != "blocked":
            return None
        if str(metrics.get("blocked_recovery_trigger") or "") != "planner_mark_blocked":
            recovery_result = self._recover_planner_blocked_career_page(
                page,
                packet,
                metrics=metrics,
                backend_name=backend_name,
                detail_runtime=detail_runtime,
                detail_backend_name=detail_backend_name,
            )
            if recovery_result is not None:
                return recovery_result
        if not metrics.get("recovery_override_applied"):
            return {
                "packet_id": packet.get("packet_id"),
                "packet_type": packet.get("packet_type"),
                "target_url": page.current_url() or str(packet.get("target_url") or ""),
                "status": "blocked",
                "reason": blocked_reason or "planner_marked_blocked",
                "captures": [],
                "metrics": metrics,
            }
        prepared_result = self._prepare_career_page_surface(
            page,
            packet,
            metrics=metrics,
            backend_name=backend_name,
            detail_runtime=detail_runtime,
            detail_backend_name=detail_backend_name,
        )
        if prepared_result is not None:
            return prepared_result
        listing_rounds_result = self._process_career_page_listing_rounds(
            page,
            browser,
            packet,
            metrics,
            backend_name=backend_name,
            detail_runtime=detail_runtime,
            detail_backend_name=detail_backend_name,
            fallback_retry=fallback_retry,
            listing_limit=listing_limit,
            stop_after_first_valid_capture=stop_after_first_valid_capture,
        )
        if len(listing_rounds_result) >= 3:
            captures, resumed_blocked_reason, ats_result = listing_rounds_result
        else:
            captures, resumed_blocked_reason = listing_rounds_result
            ats_result = None
        if ats_result is not None:
            return ats_result
        result: Dict[str, Any] = {
            "packet_id": packet.get("packet_id"),
            "packet_type": packet.get("packet_type"),
            "target_url": page.current_url() or str(packet.get("target_url") or ""),
            "status": "completed" if captures else "blocked",
            "captures": captures,
            "metrics": metrics,
        }
        if resumed_blocked_reason:
            result["reason"] = resumed_blocked_reason
        return result

    def _try_detected_surface_api_pivot(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        detection = self._detect_site_state(
            _clean_url_target(page.current_url() or packet.get("target_url")),
            page=page,
            allow_cache=True,
            metrics=metrics,
        )
        route = detection.route
        if not route.matched or not detection.direct_api_candidate:
            return None
        current_target_url = _clean_url_target(page.current_url() or packet.get("target_url"))
        on_page_ats_targets = [
            str(target)
            for target in self._discovered_ats_targets(page)
            if str(target).strip() and not _same_url_without_fragment(_clean_url_target(target), current_target_url)
        ]
        if not _ats_platform_from_url(current_target_url) and not on_page_ats_targets and not str(detection.frontend_provider or "").strip():
            self._log_progress(
                (
                    "detected_surface_api_pivot_skipped "
                    "reason=no_live_ats_signal_on_current_surface "
                    f"target={current_target_url[:220]}"
                ),
                packet=packet,
                backend="ats_api",
            )
            return None
        jobs = self._try_ats_api_fetch_for_route(route, str(route.target_url or page.current_url() or packet.get("target_url") or ""), packet, metrics=metrics)
        if jobs is None:
            return None
        pivot_reason = "workday_session_api_target" if route.ats_platform == "Workday" else f"{route.ats_platform.casefold()}_api_target"
        self._record_vanity_ats_inference(
            metrics,
            stage=route.match_stage or "detected_surface",
            platform=route.ats_platform,
            used=True,
        )
        self._set_recovered_ats_target(
            metrics,
            target=str(route.target_url or page.current_url() or packet.get("target_url") or ""),
            platform=str(route.ats_platform or ""),
            pivot_reason=pivot_reason,
        )
        self._refresh_ats_hint_cache(
            str(packet.get("target_url") or page.current_url() or ""),
            route,
            evidence_stage=route.match_stage or "detected_surface",
            metrics=metrics,
            packet=packet,
            provider_hint=str(detection.frontend_provider or ""),
            slug_source=str(detection.slug_source or ""),
            workday_protocol=str(detection.workday_protocol or ""),
        )
        return self._process_api_job_results(
            jobs,
            dict(
                packet,
                target_url=str(route.target_url or page.current_url() or ""),
                ats_platform=str(route.ats_platform or ""),
                recovered_ats_target=str(route.target_url or page.current_url() or ""),
                recovered_ats_platform=str(route.ats_platform or ""),
                post_route_ats_pivot_reason=pivot_reason,
            ),
            backend_name="ats_api",
            detail_runtime=detail_runtime,
            detail_backend_name=detail_backend_name,
            seed_metrics=metrics,
        )

    def _try_discovered_ats_target(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
        recovery_stage: str = "",
    ) -> Dict[str, Any] | None:
        for target in self._discovered_ats_targets(page):
            platform = _ats_platform_from_url(target)
            if not platform:
                continue
            api_jobs = self._try_ats_api_fetch_for_target(target, platform, packet, metrics=metrics)
            if api_jobs is not None:
                pivot_reason = "workday_session_api_target" if platform == "Workday" else f"{platform.casefold()}_api_target"
                self._record_vanity_ats_inference(
                    metrics,
                    stage=recovery_stage or "discovered_target",
                    platform=platform,
                    used=True,
                )
                self._set_recovered_ats_target(
                    metrics,
                    target=target,
                    platform=platform,
                    pivot_reason=pivot_reason,
                )
                metrics["ats_api_extraction_used"] = True
                if recovery_stage == "post_route":
                    metrics["post_route_ats_pivot_reason"] = pivot_reason
                self._log_progress(
                    f"ats_api_recovered platform={platform} target={target[:220]} stage={recovery_stage or 'initial'}",
                    packet=packet,
                    backend="ats_api",
                )
                return self._process_api_job_results(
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
            if platform == "Workday":
                page.navigate(target)
                reason = self._workday_recovery_guard(page, packet, metrics=metrics, backend_name=backend_name)
                if reason:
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
                self._record_vanity_ats_inference(
                    metrics,
                    stage=recovery_stage or "discovered_target",
                    platform="Workday",
                    used=True,
                )
                workday_route = classify_ats_route(target)
                if workday_route.matched:
                    self._refresh_ats_hint_cache(
                        str(packet.get("target_url") or target),
                        workday_route,
                        evidence_stage=recovery_stage or "discovered_target",
                        metrics=metrics,
                        packet=packet,
                    )
                metrics["discovery_collection_mode"] = "routed_surface"
                self._log_progress(
                    f"workday_recovery_target current={page.current_url()[:200]} stage={recovery_stage or 'initial'}",
                    packet=packet,
                    backend=backend_name,
                )
                return None
        return None

    def _post_routing_surface_recovery(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
        detail_runtime: BrowserRuntime | None,
        detail_backend_name: str | None,
    ) -> Dict[str, Any] | None:
        current_url = page.current_url()
        origin_url = str(metrics.get("routing_origin_url") or packet.get("target_url") or "")
        if current_url and self._current_surface_detail_like(page, packet) and not _is_listing_board_url(current_url):
            if bool(metrics.get("routing_origin_listing_surface")) and origin_url and not _same_url_without_fragment(origin_url, current_url):
                metrics["post_route_surface_recovery_action"] = "return_to_origin_listing"
                self._log_progress(
                    f"post_route_surface_reclassified current={current_url[:200]} surface=detail_like action=return_to_origin_listing",
                    packet=packet,
                    backend=backend_name,
                )
                page.navigate(origin_url)
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                return None
            self._log_progress(
                f"post_route_surface_reclassified current={current_url[:200]} surface=detail_like",
                packet=packet,
                backend=backend_name,
            )
            return None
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
            return ats_result
        if self._has_recovered_ats_target(metrics):
            self._log_progress(
                f"post_route_surface_recovery current={str(current_url or page.current_url() or '')[:200]} outcome=recovered_ats_target",
                packet=packet,
                backend=backend_name,
            )
            return None
        self._log_progress(
            f"post_route_surface_recovery current={str(current_url or page.current_url() or '')[:200]} outcome=no_ats_target",
            packet=packet,
            backend=backend_name,
        )
        return None

    def _route_board_entry_target(
        self,
        page: BrowserSession,
        packet: Dict[str, Any],
        *,
        metrics: Dict[str, Any],
        backend_name: str,
    ) -> bool:
        metrics["routing_same_surface_unlock"] = False
        metrics["routing_scope_override_applied"] = False
        metrics["routing_listing_surface_preference_applied"] = False
        metrics["routing_preferred_surface_kind"] = ""
        metrics["routing_suppressed_detail_candidate_count"] = 0
        metrics["routing_handoff_result"] = ""
        metrics["routing_surface_changed"] = False
        metrics["routing_origin_url"] = str(metrics.get("routing_origin_url") or page.current_url() or "")
        metrics["routing_origin_listing_surface"] = self._listing_surface_like(page, packet)
        metrics["routing_post_navigation_url"] = ""
        metrics["routing_post_navigation_title"] = ""
        metrics["routing_selected_candidate_reasons"] = []
        for _ in range(3):
            visited_routing_urls = self._visited_routing_urls(metrics)
            failed_routing_targets = self._failed_routing_targets(metrics)
            candidates = self._board_entry_candidates(
                page,
                packet,
                visited_routing_urls=visited_routing_urls,
                failed_routing_targets=failed_routing_targets,
                metrics=metrics,
            )
            candidate = self._evaluate_candidates_via_llm(
                candidates,
                current_url=page.current_url(),
                visited_routing_urls=list(visited_routing_urls),
                failed_routing_targets=list(failed_routing_targets),
                packet_type=str(packet.get("packet_type") or ""),
                frontend_provider=str(metrics.get("frontend_provider") or ""),
            )
            if not candidate:
                return False
            text = str(candidate.get("text") or "")
            href = str(candidate.get("href") or "")
            resolved_href = str(candidate.get("resolved_href") or self._resolve_routing_target_url(page, href))
            target_kind = (
                "ats_target"
                if _ats_platform_from_url(resolved_href)
                else (
                    "category"
                    if self._routing_category_score(
                        text,
                        href,
                        career_context=bool(candidate.get("career_context")),
                        board_hint=any(
                            phrase in _normalize_text(text).casefold()
                            for phrase in (*BOARD_ENTRY_STRONG_PHRASES, *BOARD_ENTRY_MEDIUM_PHRASES)
                        ),
                        ats_hint=False,
                    )
                    > 0
                    else "board_entry"
                )
            )
            target_key = self._routing_target_key(page, candidate)
            same_surface = bool(target_key) and self._routing_target_is_same_surface(page.current_url(), resolved_href or target_key)
            metrics["routing_target_selected"] = resolved_href or target_key or text
            metrics["routing_target_kind"] = target_kind
            metrics["routing_scope_override_applied"] = bool(candidate.get("routing_scope_override_applied"))
            metrics["routing_listing_surface_preference_applied"] = bool(
                candidate.get("routing_listing_surface_preference_applied")
            )
            metrics["routing_preferred_surface_kind"] = str(candidate.get("routing_preferred_surface_kind") or "")
            metrics["routing_suppressed_detail_candidate_count"] = int(
                candidate.get("routing_suppressed_detail_candidate_count", 0) or 0
            )
            metrics["routing_selected_candidate_reasons"] = [
                str(item) for item in candidate.get("selection_notes", []) if str(item)
            ]
            if bool(metrics.get("routing_listing_surface_preference_applied")):
                self._log_progress(
                    (
                        "board_entry_listing_surface_preferred "
                        f"preferred_surface={str(metrics.get('routing_preferred_surface_kind') or '')} "
                        f"suppressed_detail_candidates={int(metrics.get('routing_suppressed_detail_candidate_count', 0) or 0)} "
                        f"selected={text[:120]}"
                    ),
                    packet=packet,
                    backend=backend_name,
                )
            self._log_progress(
                f"board_entry_target text={text[:120]} href={href[:200]} mode={'same_surface_unlock' if same_surface else 'navigate'}",
                packet=packet,
                backend=backend_name,
            )
            if same_surface:
                before = self._same_surface_unlock_signature(page)
                selectors = self._text_target_selectors(text, tags=("a", "button", "[role='link']", "[role='button']"))
                clicked = page.click_first_visible(selectors, int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                if not clicked:
                    metrics["routing_handoff_result"] = "failed_navigation"
                    self._record_failed_routing_target(metrics, target_key or text)
                    continue
                changed = self._wait_for_same_surface_unlock(page, before, packet=packet, backend_name=backend_name)
                if changed:
                    metrics["routing_same_surface_unlock"] = True
                    metrics["routing_handoff_result"] = "same_surface_unlock"
                    metrics["routing_surface_changed"] = True
                    metrics["routing_post_navigation_url"] = page.current_url()
                    metrics["routing_post_navigation_title"] = _clean_page_title(page.title())
                    self._record_visited_routing_target(metrics, target_key)
                    metrics["discovery_collection_mode"] = "routed_surface"
                    return True
                metrics["routing_handoff_result"] = "failed_noop"
                self._record_failed_routing_target(metrics, target_key or text)
                continue
            if resolved_href and resolved_href != page.current_url():
                before_url = page.current_url()
                page.navigate(resolved_href)
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                after_url = page.current_url()
                after_title = _clean_page_title(page.title())
                metrics["routing_post_navigation_url"] = after_url
                metrics["routing_post_navigation_title"] = after_title
                if not self._routing_surface_materially_changed(before_url, after_url):
                    metrics["routing_handoff_result"] = "failed_same_surface"
                    self._record_failed_routing_target(metrics, target_key or resolved_href)
                    continue
                metrics["routing_handoff_result"] = "navigated"
                metrics["routing_surface_changed"] = True
                self._log_progress(
                    f"routing_post_navigation current={after_url[:200]} title={after_title[:120]}",
                    packet=packet,
                    backend=backend_name,
                )
                self._record_visited_routing_target(metrics, target_key or resolved_href)
                metrics["discovery_collection_mode"] = "routed_surface"
                return True
            selectors = self._text_target_selectors(text, tags=("a", "button", "[role='link']", "[role='button']"))
            before_url = page.current_url()
            clicked = page.click_first_visible(selectors, int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            if clicked:
                page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
                after_url = page.current_url()
                after_title = _clean_page_title(page.title())
                metrics["routing_surface_changed"] = self._routing_surface_materially_changed(before_url, after_url)
                metrics["routing_post_navigation_url"] = after_url
                metrics["routing_post_navigation_title"] = after_title
                if not metrics["routing_surface_changed"]:
                    metrics["routing_handoff_result"] = "failed_same_surface"
                    self._record_failed_routing_target(metrics, target_key or text)
                    continue
                metrics["routing_handoff_result"] = "navigated"
                self._log_progress(
                    f"routing_post_navigation current={after_url[:200]} title={after_title[:120]}",
                    packet=packet,
                    backend=backend_name,
                )
                self._record_visited_routing_target(metrics, target_key or text)
                metrics["discovery_collection_mode"] = "routed_surface"
                return True
            metrics["routing_handoff_result"] = "failed_navigation"
            self._record_failed_routing_target(metrics, target_key or text)
        return False

    def _api_hybrid_recoverable_errors(self, quality: ExtractionQualitySummary) -> List[str]:
        allowed = {"description_too_short", "missing_recoverable_location", "boilerplate_tail_detected"}
        errors = [str(item) for item in quality.errors if str(item)]
        if not errors or any(error not in allowed for error in errors):
            return []
        return errors

    def _workday_job_supports_degraded_capture(
        self,
        job: Dict[str, Any],
        packet: Dict[str, Any],
        route: AtsRouteResult,
    ) -> bool:
        if str(route.ats_platform or "") != "Workday":
            return False
        title = str(job.get("title") or "").strip()
        job_url = _clean_url_target(job.get("job_url"))
        location = str(job.get("location") or "").strip()
        external_id = str(job.get("external_id") or "").strip()
        company = _resolve_company_candidate(
            job.get("company"),
            packet.get("company"),
            _company_from_ats_payload_fragment(job.get("_raw_detail_api_fragment")),
            _company_from_ats_payload_fragment(job.get("_raw_api_fragment")),
            _company_from_ats_route(route),
            self._infer_company_from_url(job_url),
        )
        return bool(title and job_url and location and external_id and company and company != "Unknown")

    def _accept_degraded_workday_capture(
        self,
        capture: ScrapedJobCapture,
        quality: ExtractionQualitySummary,
        *,
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        backend_name: str,
        index: int,
    ) -> bool:
        if str(capture.source or "").casefold() != "workday":
            return False
        if str(capture.raw_description_source or "") != "employer_api":
            return False
        allowed_errors = {"description_too_short"}
        quality_errors = {str(item) for item in quality.errors if str(item)}
        if not quality_errors or not quality_errors.issubset(allowed_errors):
            return False
        if not all(
            (
                str(capture.title or "").strip(),
                _clean_url_target(capture.job_url),
                str(capture.location or "").strip(),
                str(capture.external_id or "").strip(),
                str(capture.company or "").strip() and str(capture.company or "") != "Unknown",
            )
        ):
            return False
        metrics["workday_detail_degraded_capture_used"] = True
        metrics["workday_detail_degraded_capture_reason"] = ",".join(sorted(quality_errors))
        metrics["detail_fallback_description_ready"] = False
        if not str(metrics.get("detail_fallback_degraded_reason") or "").strip():
            metrics["detail_fallback_degraded_reason"] = "seeded_capture_without_recovered_description"
        self._log_progress(
            f"api_capture_degraded_workday index={index} errors={','.join(sorted(quality_errors))}",
            packet=packet,
            backend=backend_name,
        )
        return True

    def _try_api_hybrid_enrichment_capture(
        self,
        detail_runtime: BrowserRuntime,
        packet: Dict[str, Any],
        *,
        job_url: str,
        detail_backend_name: str,
        metrics: Dict[str, Any],
    ) -> ScrapedJobCapture | None:
        detail_page = detail_runtime.new_page()
        try:
            detail_page.navigate(job_url)
            detail_page.wait_for_timeout(int(self.scraper_config.get("dom_stability_timeout_ms", 1500)))
            capture, _ = self._extract_from_current_page(
                detail_page,
                packet,
                fallback_url=job_url,
                metrics=metrics,
                backend_name=detail_backend_name,
                fallback_retry=0,
            )
            return capture
        finally:
            detail_page.close()

    def _process_api_job_results(
        self,
        api_jobs: List[Dict[str, Any]],
        packet: Dict[str, Any],
        *,
        backend_name: str = "ats_api",
        detail_runtime: "BrowserRuntime | None" = None,
        detail_backend_name: str = "",
        seed_metrics: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """Build the standard packet result dict from ATS API job data.

        ATS list/index responses are triaged first.  Only shortlisted jobs move on
        to duplicate precheck, selective detail fetch, and final capture
        validation.
        """
        packet_started = time.monotonic()
        packet_metrics = _merge_metrics([seed_metrics]) if seed_metrics is not None else _empty_metrics()
        packet_metrics["browser_backend"] = backend_name
        packet_metrics["browser_backend_primary"] = backend_name
        packet_metrics["browser_backend_final"] = backend_name
        packet_metrics["ats_api_extraction_used"] = True
        packet_type = str(packet.get("packet_type") or "")
        first_api_job = dict(api_jobs[0]) if api_jobs else {}
        target_url = _clean_url_target(packet.get("target_url")) or _clean_url_target(first_api_job.get("_ats_target_url"))
        ats_platform = str(packet.get("ats_platform") or first_api_job.get("_ats_platform") or "")
        packet_metrics["ats_router_stage"] = str(first_api_job.get("_ats_router_stage") or packet_metrics.get("ats_router_stage") or "")
        packet_metrics["ats_router_strategy"] = str(first_api_job.get("_ats_strategy") or packet_metrics.get("ats_router_strategy") or "")
        packet_metrics["ats_router_platform"] = str(ats_platform or packet_metrics.get("ats_router_platform") or "")
        packet_metrics["ats_router_match_reason"] = str(first_api_job.get("_ats_router_match_reason") or packet_metrics.get("ats_router_match_reason") or "")
        packet_metrics["ats_router_target_url"] = str(first_api_job.get("_ats_target_url") or target_url or "")
        packet_metrics["recovered_ats_target"] = str(packet.get("recovered_ats_target") or target_url or "")
        packet_metrics["recovered_ats_platform"] = str(packet.get("recovered_ats_platform") or ats_platform or "")
        if packet.get("post_route_ats_pivot_reason"):
            packet_metrics["post_route_ats_pivot_reason"] = str(packet.get("post_route_ats_pivot_reason") or "")
        listing_limit = int(
            packet.get("max_listing_candidates", self.scraper_config.get("max_jobs_per_source", 10)) or 0
        )
        if listing_limit > 0:
            listing_limit = min(listing_limit, 15)
        else:
            listing_limit = 15
        stop_after_first = bool(packet.get("stop_after_first_valid_capture", False))
        max_consecutive_detail_failures = int(
            self.scraper_config.get("ats_detail_max_failures_per_packet", 3) or 3
        )
        max_detail_budget_seconds = float(
            self.scraper_config.get("ats_detail_max_wall_seconds_per_packet", 45.0) or 45.0
        )
        packet_metrics["listing_urls_discovered"] = len(api_jobs)
        packet_metrics["listing_urls_discovered_total"] = len(api_jobs)
        captures: List[Dict[str, Any]] = []
        blocked_reason = ""
        detail_failure_count = 0
        route = self._resolve_ats_route(target_url or str(packet.get("target_url") or ""), allow_probe=False, packet=packet, metrics=packet_metrics)
        route_company = _company_from_ats_route(route)
        ranked_api_jobs = self._rank_api_jobs_for_profile(
            api_jobs,
            packet,
            packet_metrics,
            backend_name=backend_name,
        )
        packet_metrics["manual_validation_evidence_summary"] = {
            "final_surface_url": str(target_url or packet.get("target_url") or "")[:240],
            "final_surface_title": "",
            "packet_type": str(packet_type or "")[:64],
            "workday_api_jobs_found": int(packet_metrics.get("workday_api_jobs_found", 0) or len(api_jobs)),
            "relevant_listing_candidates": len(ranked_api_jobs),
            "listing_urls_skipped_relevance": int(packet_metrics.get("listing_urls_skipped_relevance", 0) or 0),
            "listing_urls_skipped_location": int(packet_metrics.get("listing_urls_skipped_location", 0) or 0),
        }
        if ranked_api_jobs:
            first_ranked_job = dict(ranked_api_jobs[0].get("job") or {})
            self._record_manual_validation_selected_listing(
                packet_metrics,
                title=str(first_ranked_job.get("title") or ""),
                url=str(first_ranked_job.get("job_url") or ""),
                relevant_listing_count=len(ranked_api_jobs),
                relevant_listings_existed=True,
            )
        if not ranked_api_jobs and int(packet_metrics.get("listing_urls_skipped_relevance", 0) or 0):
            blocked_reason = "no_relevant_listing_candidates"
        elif not ranked_api_jobs and int(packet_metrics.get("listing_urls_skipped_location", 0) or 0):
            blocked_reason = "location_filtered_no_candidates"

        for ranked_job in ranked_api_jobs[:listing_limit]:
            if detail_failure_count >= max_consecutive_detail_failures or (time.monotonic() - packet_started) >= max_detail_budget_seconds:
                packet_metrics["detail_enrichment_budget_exhausted"] = True
                blocked_reason = blocked_reason or "detail_enrichment_exhausted"
                self._log_progress(
                    f"detail_enrichment_budget_exhausted failures={detail_failure_count} wall_seconds={round(time.monotonic() - packet_started, 2)}",
                    packet=packet,
                    backend=backend_name,
                )
                break
            index = int(ranked_job["index"])
            job = dict(ranked_job["job"])
            packet_metrics["listing_urls_attempted"] += 1
            job_url = str(job.get("job_url") or "")
            title = str(job.get("title") or "Unknown")
            location = str(job.get("location") or "")
            external_id = str(job.get("external_id") or "")
            raw_desc = str(job.get("raw_description") or "")
            raw_desc_source = str(job.get("raw_description_source") or "employer_api")
            inline_detail_html = str(job.get("_ats_inline_detail_html") or "")
            resolved_company = _resolve_company_candidate(
                job.get("company"),
                packet.get("company"),
                _company_from_ats_payload_fragment(job.get("_raw_detail_api_fragment")),
                _company_from_ats_payload_fragment(job.get("_raw_api_fragment")),
                route_company,
                self._infer_company_from_url(job_url),
            )
            if resolved_company:
                job["company"] = resolved_company
            if raw_desc_source == "employer_api":
                raw_desc = _trim_description_text(raw_desc)
            location_source = str(job.get("location_source") or "")
            allow_degraded_workday_capture = False
            self._record_manual_validation_selected_listing(
                packet_metrics,
                title=title,
                url=job_url,
                relevant_listing_count=len(ranked_api_jobs),
                relevant_listings_existed=bool(ranked_api_jobs),
            )

            self._log_progress(
                (
                    f"api_job index={index} title={title[:100]} url={job_url[:200]}"
                    + (f" location_source={location_source}" if location_source else "")
                ),
                packet=packet, backend=backend_name,
            )

            precheck = self._strong_duplicate_precheck(job, packet)
            if precheck.get("status") == "skip":
                packet_metrics["duplicate_skips"] = int(packet_metrics.get("duplicate_skips", 0) or 0) + 1
                packet_metrics["duplicates_skipped_pre_detail"] = int(packet_metrics.get("duplicates_skipped_pre_detail", 0) or 0) + 1
                packet_metrics["skipped"] = int(packet_metrics.get("skipped", 0) or 0) + 1
                self._log_progress(
                    f"ats_detail_precheck_duplicate_skip index={index} decision={str(precheck.get('decision') or '')} url={job_url[:200]}",
                    packet=packet,
                    backend=backend_name,
                )
                continue

            if not raw_desc and inline_detail_html:
                raw_desc = _trim_description_text(_html_to_text(inline_detail_html))
                raw_desc_source = "employer_api"
                job["raw_description"] = raw_desc
                job["raw_description_source"] = raw_desc_source
                job["_ats_detail_source"] = "inline_firehose"

            if not raw_desc and route.matched:
                detail_job = self._ats_detail_api_fetch(route, job, packet, metrics=packet_metrics)
                if detail_job is not None:
                    job = detail_job
                    raw_desc = _trim_description_text(str(job.get("raw_description") or ""))
                    raw_desc_source = str(job.get("raw_description_source") or "employer_api")
                elif route.detail_mode in {"workday_session_detail", "api_detail"}:
                    detail_failure_count += 1

            # ATS detail fetch failed or was unavailable — fall back to browser detail.
            if not raw_desc and detail_runtime is not None:
                detail_backend = detail_backend_name or "playwright_mcp"
                deterministic_only = bool(route.detail_mode == "workday_session_detail")
                packet_metrics["detail_surface_provider"] = str(route.ats_platform or "")
                packet_metrics["detail_fallback_mode"] = "ats_api_browser_detail"
                packet_metrics["_detail_fallback_seed_candidates"] = self._build_detail_fallback_seed_candidates(
                    job,
                    route,
                    metrics=packet_metrics,
                )
                if not packet_metrics.get("detail_fallback_extraction_strategy"):
                    packet_metrics["detail_fallback_extraction_strategy"] = (
                        "workday_browser_detail"
                        if route.ats_platform == "Workday"
                        else "ats_browser_detail"
                    )
                self._log_progress(
                    f"api_detail_fetch index={index} backend={detail_backend} url={job_url[:200]}",
                    packet=packet, backend=backend_name,
                )
                try:
                    packet_metrics["planner_detail_mode"] = str(route.detail_mode or "")
                    packet_metrics["planner_detail_job_url"] = job_url
                    packet_metrics["planner_detail_board_url"] = str(route.frontend_url or route.target_url or "")
                    if deterministic_only:
                        packet_metrics["workday_detail_browser_fallback_used"] = True
                        packet_metrics["workday_detail_force_deterministic_only"] = True
                    detail_page = detail_runtime.new_page()
                    try:
                        detail_page.navigate(job_url)
                        detail_page.wait_for_timeout(
                            int(self.scraper_config.get("dom_stability_timeout_ms", 1500))
                        )
                        capture, _ = self._extract_from_current_page(
                            detail_page, packet,
                            fallback_url=job_url,
                            metrics=packet_metrics,
                            backend_name=detail_backend,
                            fallback_retry=0,
                        )
                    finally:
                        detail_page.close()
                    if deterministic_only:
                        packet_metrics.pop("workday_detail_force_deterministic_only", None)
                    if capture:
                        packet_metrics["detail_fallback_extraction_strategy"] = (
                            "browser_detail_dom_capture"
                            if route.ats_platform == "Workday"
                            else str(packet_metrics.get("detail_fallback_extraction_strategy") or "browser_detail_dom_capture")
                        )
                        payload = self._attach_ats_api_snapshot_to_payload(
                            capture_to_payload(capture),
                            job,
                            metrics=packet_metrics,
                            packet=packet,
                            backend_name=backend_name,
                        )
                        captures.append(payload)
                        self._log_progress(
                            f"api_detail_capture_success index={index} title={capture.title[:100]}",
                            packet=packet, backend=backend_name,
                        )
                        if not packet_metrics["first_valid_capture_index"]:
                            packet_metrics["first_valid_capture_index"] = index
                        detail_failure_count = 0
                        if stop_after_first:
                            break
                    elif deterministic_only and self._workday_job_supports_degraded_capture(job, packet, route):
                        allow_degraded_workday_capture = True
                        packet_metrics["workday_detail_degraded_capture_candidate"] = True
                        self._log_progress(
                            f"api_detail_fetch_degraded index={index} reason=deterministic_detail_unavailable url={job_url[:200]}",
                            packet=packet,
                            backend=backend_name,
                        )
                    elif deterministic_only and not blocked_reason:
                        blocked_reason = "workday_detail_page_loaded_but_content_missing"
                    elif not blocked_reason and packet_metrics.get("detail_fallback_terminal_reason"):
                        blocked_reason = str(packet_metrics.get("detail_fallback_terminal_reason") or "")
                    elif not blocked_reason and packet_metrics.get("detail_fallback_page_loaded_but_content_missing"):
                        blocked_reason = "ats_detail_page_loaded_but_content_missing"
                    if not allow_degraded_workday_capture:
                        packet_metrics.pop("_detail_fallback_seed_candidates", None)
                        continue
                except Exception as exc:
                    if deterministic_only:
                        packet_metrics.pop("workday_detail_force_deterministic_only", None)
                    if deterministic_only and self._workday_job_supports_degraded_capture(job, packet, route):
                        allow_degraded_workday_capture = True
                        packet_metrics["workday_detail_degraded_capture_candidate"] = True
                    else:
                        detail_failure_count += 1
                    self._log_progress(
                        f"api_detail_fetch_failed index={index} reason={str(exc)[:180]}",
                        packet=packet, backend=backend_name,
                    )
                    if not allow_degraded_workday_capture:
                        packet_metrics.pop("_detail_fallback_seed_candidates", None)
                        continue
                packet_metrics.pop("_detail_fallback_seed_candidates", None)
            elif not raw_desc:
                if self._workday_job_supports_degraded_capture(job, packet, route):
                    allow_degraded_workday_capture = True
                    packet_metrics["workday_detail_degraded_capture_candidate"] = True
                    self._log_progress(
                        f"api_job_degraded index={index} reason=no_description_no_detail_runtime url={job_url[:200]}",
                        packet=packet,
                        backend=backend_name,
                    )
                else:
                    detail_failure_count += 1
                    self._log_progress(
                        f"api_job_skipped index={index} reason=no_description_no_detail_runtime",
                        packet=packet, backend=backend_name,
                    )
                    continue

            # Platforms with full description in the list response
            capture = ScrapedJobCapture(
                source=ats_platform or self._source_from_url(job_url, packet),
                external_id=external_id or self._external_id_from_url(job_url),
                title=title,
                company=resolved_company or "Unknown",
                location=location,
                posted_date=None,
                job_url=job_url,
                raw_description=raw_desc,
                raw_description_source=raw_desc_source,
                raw_description_capture_notes="ats_api_list_response",
                application_type="external",
                priority=bool(packet.get("priority", False)),
                source_url=target_url or job_url,
                artifacts={},
            )
            quality = self._validate_capture(capture, current_url=job_url, notes=[], body_text=raw_desc, packet=packet)
            packet_metrics["extraction_quality"] = _model_dump(quality)
            if not quality.valid:
                if allow_degraded_workday_capture and self._accept_degraded_workday_capture(
                    capture,
                    quality,
                    packet=packet,
                    metrics=packet_metrics,
                    backend_name=backend_name,
                    index=index,
                ):
                    payload = self._attach_ats_api_snapshot_to_payload(
                        capture_to_payload(capture),
                        job,
                        metrics=packet_metrics,
                        packet=packet,
                        backend_name=backend_name,
                    )
                    captures.append(payload)
                    if not packet_metrics["first_valid_capture_index"]:
                        packet_metrics["first_valid_capture_index"] = index
                    detail_failure_count = 0
                    if stop_after_first:
                        break
                    continue
                recoverable_errors = self._api_hybrid_recoverable_errors(quality)
                if raw_desc_source == "employer_api" and detail_runtime is not None and recoverable_errors:
                    detail_backend = detail_backend_name or "playwright_mcp"
                    packet_metrics["ats_api_hybrid_attempted"] += 1
                    self._log_progress(
                        (
                            f"api_hybrid_enrichment_triggered index={index} backend={detail_backend} "
                            f"errors={','.join(recoverable_errors)[:180]} url={job_url[:200]}"
                        ),
                        packet=packet,
                        backend=backend_name,
                    )
                    try:
                        hybrid_capture = self._try_api_hybrid_enrichment_capture(
                            detail_runtime,
                            packet,
                            job_url=job_url,
                            detail_backend_name=detail_backend,
                            metrics=packet_metrics,
                        )
                    except Exception as exc:
                        hybrid_capture = None
                        packet_metrics["ats_api_hybrid_failed"] += 1
                        self._log_progress(
                            f"api_hybrid_enrichment_failed index={index} reason={str(exc)[:180]}",
                            packet=packet,
                            backend=backend_name,
                        )
                    else:
                        if hybrid_capture:
                            payload = self._attach_ats_api_snapshot_to_payload(
                                capture_to_payload(hybrid_capture),
                                job,
                                metrics=packet_metrics,
                                packet=packet,
                                backend_name=backend_name,
                            )
                            captures.append(payload)
                            packet_metrics["ats_api_hybrid_succeeded"] += 1
                            packet_metrics["ats_api_hybrid_salvaged_captures"] += 1
                            self._log_progress(
                                f"api_hybrid_enrichment_succeeded index={index} title={hybrid_capture.title[:100]}",
                                packet=packet,
                                backend=backend_name,
                            )
                            if not packet_metrics["first_valid_capture_index"]:
                                packet_metrics["first_valid_capture_index"] = index
                            detail_failure_count = 0
                            if stop_after_first:
                                break
                            continue
                        packet_metrics["ats_api_hybrid_failed"] += 1
                        self._log_progress(
                            (
                                f"api_hybrid_enrichment_failed index={index} "
                                f"reason=no_valid_browser_capture errors={','.join(recoverable_errors)[:180]}"
                            ),
                            packet=packet,
                            backend=backend_name,
                        )
                self._log_progress(
                    f"api_capture_invalid index={index} errors={','.join(quality.errors)[:180]}",
                    packet=packet, backend=backend_name,
                )
                detail_failure_count += 1
                if not blocked_reason:
                    blocked_reason = "; ".join(quality.errors)
                continue
            payload = self._attach_ats_api_snapshot_to_payload(
                capture_to_payload(capture),
                job,
                metrics=packet_metrics,
                packet=packet,
                backend_name=backend_name,
            )
            captures.append(payload)
            self._log_progress(
                f"api_capture_valid index={index} title={capture.title[:100]} company={capture.company[:100]}",
                packet=packet, backend=backend_name,
            )
            detail_failure_count = 0
            if not packet_metrics["first_valid_capture_index"]:
                packet_metrics["first_valid_capture_index"] = index
            if stop_after_first:
                break

        packet_metrics["wall_seconds"] = round(time.monotonic() - packet_started, 2)
        packet_metrics["peak_memory_mb"] = _current_peak_memory_mb()
        final_blocked_reason = "" if captures else self._synthesize_blocked_reason(packet, packet_metrics, blocked_reason)
        status = self._final_packet_status(captures, final_blocked_reason)
        result: Dict[str, Any] = {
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
            f"api_result status={status} captures={len(captures)} blocked_reason={final_blocked_reason[:180]}",
            packet=packet, backend=backend_name,
        )
        return result

    def _api_job_listing_candidate(self, job: Dict[str, Any]) -> ListingCandidate:
        item = {
            "href": _clean_url_target(job.get("job_url")),
            "text": str(job.get("title") or ""),
            "title": str(job.get("title") or ""),
            "location": str(job.get("location") or ""),
            "external_id": str(job.get("external_id") or ""),
            "department": str(job.get("department") or job.get("team") or ""),
        }
        return ListingCandidate(
            href=str(item["href"] or ""),
            text=str(item["text"] or ""),
            identity=self._listing_candidate_identity(item),
        )

    def _api_job_location_skip_reason(self, job: Dict[str, Any]) -> str:
        allowed_country = str(self._location_exclude_onsite_outside or "").strip().upper()
        if not allowed_country:
            return ""
        location = _normalize_text(job.get("location"))
        if not location:
            return ""
        work_mode = _coarse_work_mode_from_location_text(location)
        if work_mode not in {"onsite", "hybrid"}:
            return ""
        country = _coarse_country_from_location_text(location)
        if not country or country == allowed_country:
            return ""
        return f"{work_mode}_outside_{allowed_country}"

    def _rank_api_jobs_for_profile(
        self,
        api_jobs: List[Dict[str, Any]],
        packet: Dict[str, Any],
        metrics: Dict[str, Any],
        *,
        backend_name: str,
    ) -> List[Dict[str, Any]]:
        ranked: List[Dict[str, Any]] = []
        for index, job in enumerate(api_jobs, start=1):
            candidate = self._api_job_listing_candidate(job)
            relevance_decision = self._record_listing_relevance_decision(
                index,
                candidate,
                packet,
                metrics,
                backend_name=backend_name,
            )
            if relevance_decision.skip_reason:
                self._log_progress(
                    f"api_job_skipped_relevance index={index} reason={relevance_decision.skip_reason} title={candidate.text[:120]}",
                    packet=packet,
                    backend=backend_name,
                )
                continue
            location_skip_reason = self._api_job_location_skip_reason(job)
            if location_skip_reason:
                metrics["listing_urls_skipped_location"] = int(metrics.get("listing_urls_skipped_location", 0) or 0) + 1
                location_counts = dict(metrics.get("listing_location_reason_counts") or {})
                location_counts[location_skip_reason] = int(location_counts.get(location_skip_reason, 0) or 0) + 1
                metrics["listing_location_reason_counts"] = location_counts
                self._log_progress(
                    (
                        f"api_job_skipped_location index={index} reason={location_skip_reason} "
                        f"title={candidate.text[:120]} location={str(job.get('location') or '')[:120]}"
                    ),
                    packet=packet,
                    backend=backend_name,
                )
                continue
            ranked.append(
                {
                    "index": index,
                    "score": float(relevance_decision.score),
                    "job": dict(job),
                }
            )
        ranked.sort(key=lambda item: (-float(item.get("score") or 0.0), int(item.get("index") or 0)))
        return ranked
