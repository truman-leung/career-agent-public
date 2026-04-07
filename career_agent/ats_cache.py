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

import json
import threading
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urldefrag, urlparse

from .ats_capabilities import capability_cache_is_fresh, capability_cache_key
from .ats_router import AtsRouteResult
from .config import resolve_path
from .contracts import utc_now_iso


_ATS_HINT_CACHE_LOCK = threading.Lock()
_ATS_HINT_CACHE_MAX_ENTRIES = 200
_ATS_TENANT_CAPABILITY_MAX_ENTRIES = 500
_ATS_INCOMPATIBILITY_MAX_ENTRIES = 200
_PROVIDER_UNAVAILABLE_RECOVERY_MAX_ENTRIES = 200


def ats_hint_cache_path(config: Dict[str, Any]) -> Path:
    """Find the shared ATS-hint file [cache path] from repo config."""

    return resolve_path(config, "ats_hint_cache_path")


def normalized_source_domain(url: str) -> str:
    """Turn a source URL into the normalized site key [domain key] used by the ATS hint cache."""

    try:
        hostname = urlparse(str(url or "").strip()).netloc.casefold()
    except Exception:
        hostname = ""
    if hostname.startswith("www."):
        hostname = hostname[4:]
    return hostname


def _canonical_target_url(route: AtsRouteResult) -> str:
    """Choose a stable board-style URL [canonical target URL] so cached hints can be reused later."""

    if str(route.target_url or "").strip():
        return str(route.target_url or "").strip()
    if route.ats_platform == "Greenhouse" and route.slug:
        return f"https://boards.greenhouse.io/{route.slug}"
    if route.ats_platform == "Lever" and route.slug:
        return f"https://jobs.lever.co/{route.slug}"
    if route.ats_platform == "Ashby" and route.slug:
        return f"https://jobs.ashbyhq.com/{route.slug}"
    if route.ats_platform == "SmartRecruiters" and route.slug:
        return f"https://careers.smartrecruiters.com/{route.slug}"
    if route.ats_platform == "Workday" and route.frontend_url:
        return str(route.frontend_url or "").strip()
    return ""


def _entry_from_route(source_domain: str, route: AtsRouteResult, *, evidence_stage: str) -> Dict[str, Any]:
    """Turn a detected ATS route [route result] into the saved cache-record [cache entry] format."""

    return {
        "source_domain": source_domain,
        "ats_platform": str(route.ats_platform or ""),
        "strategy": str(route.strategy or "browser"),
        "target_url": _canonical_target_url(route),
        "frontend_url": str(route.frontend_url or ""),
        "slug": str(route.slug or ""),
        "tenant": str(route.tenant or ""),
        "portal": str(route.portal or ""),
        "api_url": str(route.api_url or ""),
        "detail_mode": str(route.detail_mode or "browser_only"),
        "detail_api_template": str(route.detail_api_template or ""),
        "match_reason": str(route.match_reason or ""),
        "evidence_stage": str(evidence_stage or route.match_stage or ""),
        "last_confirmed_at": utc_now_iso(),
        "provider_hint": "",
        "normalized_slug": "",
        "slug_source": "",
        "workday_protocol": "",
    }


def _route_from_entry(entry: Dict[str, Any]) -> AtsRouteResult:
    """Turn a saved ATS cache record [cache entry] back into the route object Curator uses at runtime."""

    return AtsRouteResult(
        ats_platform=str(entry.get("ats_platform") or ""),
        match_stage="cache",
        strategy=str(entry.get("strategy") or "browser"),
        target_url=str(entry.get("target_url") or ""),
        slug=str(entry.get("slug") or ""),
        frontend_url=str(entry.get("frontend_url") or ""),
        tenant=str(entry.get("tenant") or ""),
        portal=str(entry.get("portal") or ""),
        api_url=str(entry.get("api_url") or ""),
        detail_mode=str(entry.get("detail_mode") or "browser_only"),
        detail_api_template=str(entry.get("detail_api_template") or ""),
        match_reason=f"ats_cache_{str(entry.get('evidence_stage') or 'hint')}",
        fallback_reason="",
    )


def _load_cache_payload(path: Path) -> Dict[str, Any]:
    """Load the ATS-hint cache defensively so one bad file does not break ATS routing [route selection]."""

    if not path.exists():
        return {
            "entries": {},
            "tenant_capabilities": {},
            "observed_incompatibilities": [],
            "provider_unavailable_recoveries": {},
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {
            "entries": {},
            "tenant_capabilities": {},
            "observed_incompatibilities": [],
            "provider_unavailable_recoveries": {},
        }
    entries = payload.get("entries")
    tenant_capabilities = payload.get("tenant_capabilities")
    incompatibilities = payload.get("observed_incompatibilities")
    provider_unavailable_recoveries = payload.get("provider_unavailable_recoveries")
    if not isinstance(entries, dict):
        entries = {}
    if not isinstance(tenant_capabilities, dict):
        tenant_capabilities = {}
    if not isinstance(incompatibilities, list):
        incompatibilities = []
    if not isinstance(provider_unavailable_recoveries, dict):
        provider_unavailable_recoveries = {}
    return {
        "entries": {str(key): dict(value or {}) for key, value in entries.items()},
        "tenant_capabilities": {
            str(key): dict(value or {}) for key, value in tenant_capabilities.items() if str(key).strip()
        },
        "observed_incompatibilities": [dict(value or {}) for value in incompatibilities if isinstance(value, dict)],
        "provider_unavailable_recoveries": {
            str(key): dict(value or {})
            for key, value in provider_unavailable_recoveries.items()
            if str(key).strip()
        },
    }


def _provider_unavailable_recovery_key(origin_url: str) -> str:
    """Normalize one outage origin URL [recovery key] so same-day recovery hints can be reused deterministically."""

    rendered = str(origin_url or "").strip()
    if not rendered:
        return ""
    return urldefrag(rendered)[0].rstrip("/")


def lookup_same_day_provider_unavailable_recovery(
    config: Dict[str, Any],
    origin_url: str,
    *,
    today_utc: str,
) -> Dict[str, Any] | None:
    """Return one same-day outage recovery hint [recovery hint] so repeated hosted ATS outages stay stable."""

    cache_key = _provider_unavailable_recovery_key(origin_url)
    if not cache_key:
        return None
    path = ats_hint_cache_path(config)
    with _ATS_HINT_CACHE_LOCK:
        payload = _load_cache_payload(path)
    entry = dict((payload.get("provider_unavailable_recoveries") or {}).get(cache_key) or {})
    if not entry:
        return None
    if str(entry.get("last_checked_on_utc") or "") != str(today_utc or ""):
        return None
    return entry


def refresh_provider_unavailable_recovery(
    config: Dict[str, Any],
    *,
    origin_url: str,
    selected_url: str,
    canonical_url: str = "",
    source: str = "",
) -> Dict[str, Any]:
    """Persist one same-day outage recovery hint [recovery hint refresh] in the shared ATS cache file."""

    cache_key = _provider_unavailable_recovery_key(origin_url)
    rendered_selected_url = str(selected_url or "").strip()
    if not cache_key or not rendered_selected_url:
        return {"written": False, "entry": {}}
    now_iso = utc_now_iso()
    entry = {
        "origin_url": str(origin_url or "").strip(),
        "selected_url": rendered_selected_url,
        "canonical_url": str(canonical_url or rendered_selected_url).strip(),
        "source": str(source or ""),
        "last_checked_at": now_iso,
        "last_checked_on_utc": str(now_iso.split("T", 1)[0] if "T" in now_iso else now_iso),
    }
    path = ats_hint_cache_path(config)
    with _ATS_HINT_CACHE_LOCK:
        payload = _load_cache_payload(path)
        recoveries = dict(payload.get("provider_unavailable_recoveries") or {})
        recoveries[cache_key] = entry
        if len(recoveries) > _PROVIDER_UNAVAILABLE_RECOVERY_MAX_ENTRIES:
            ordered = sorted(
                recoveries.items(),
                key=lambda item: str((item[1] or {}).get("last_checked_at") or ""),
                reverse=True,
            )
            recoveries = dict(ordered[:_PROVIDER_UNAVAILABLE_RECOVERY_MAX_ENTRIES])
        payload["provider_unavailable_recoveries"] = recoveries
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"written": True, "entry": entry}


def lookup_ats_hint(config: Dict[str, Any], source_url: str) -> Dict[str, Any] | None:
    """Look up the saved ATS hint [cache hint] for a source domain if that site was confirmed before."""

    source_domain = normalized_source_domain(source_url)
    if not source_domain:
        return None
    path = ats_hint_cache_path(config)
    with _ATS_HINT_CACHE_LOCK:
        payload = _load_cache_payload(path)
    entry = dict(payload.get("entries", {}).get(source_domain) or {})
    return entry or None


def cached_route_for_source(config: Dict[str, Any], source_url: str) -> AtsRouteResult | None:
    """Convenience helper that returns the matched cached ATS route [route result] or None."""

    entry = lookup_ats_hint(config, source_url)
    if not entry:
        return None
    route = _route_from_entry(entry)
    return route if route.matched else None


def refresh_ats_hint(
    config: Dict[str, Any],
    source_url: str,
    route: AtsRouteResult,
    *,
    evidence_stage: str,
    provider_hint: str = "",
    normalized_slug: str = "",
    slug_source: str = "",
    workday_protocol: str = "",
) -> Dict[str, Any]:
    """Save the latest confirmed ATS route [cache refresh] so future vanity pages can pivot earlier."""

    source_domain = normalized_source_domain(source_url)
    if not source_domain or not route.matched:
        return {"written": False, "conflict": False, "entry": {}, "prior": {}}
    path = ats_hint_cache_path(config)
    entry = _entry_from_route(source_domain, route, evidence_stage=evidence_stage)
    entry["provider_hint"] = str(provider_hint or "")
    entry["normalized_slug"] = str(normalized_slug or "")
    entry["slug_source"] = str(slug_source or "")
    entry["workday_protocol"] = str(workday_protocol or "")
    with _ATS_HINT_CACHE_LOCK:
        payload = _load_cache_payload(path)
        entries = dict(payload.get("entries") or {})
        prior = dict(entries.get(source_domain) or {})
        conflict = bool(
            prior
            and (
                str(prior.get("ats_platform") or "") != str(entry.get("ats_platform") or "")
                or str(prior.get("target_url") or "") != str(entry.get("target_url") or "")
            )
        )
        entries[source_domain] = entry
        if len(entries) > _ATS_HINT_CACHE_MAX_ENTRIES:
            ordered = sorted(
                entries.items(),
                key=lambda item: str((item[1] or {}).get("last_confirmed_at") or ""),
                reverse=True,
            )
            entries = dict(ordered[:_ATS_HINT_CACHE_MAX_ENTRIES])
        payload["entries"] = entries
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"written": True, "conflict": conflict, "entry": entry, "prior": prior}


def lookup_tenant_capability(config: Dict[str, Any], ats_platform: str, tenant_key: str) -> Dict[str, Any] | None:
    """Look up one cached ATS tenant capability [tenant capability] if the platform and tenant key are known."""

    cache_key = capability_cache_key(ats_platform, tenant_key)
    if not cache_key:
        return None
    path = ats_hint_cache_path(config)
    with _ATS_HINT_CACHE_LOCK:
        payload = _load_cache_payload(path)
    entry = dict((payload.get("tenant_capabilities") or {}).get(cache_key) or {})
    return entry or None


def lookup_same_day_tenant_capability(
    config: Dict[str, Any],
    ats_platform: str,
    tenant_key: str,
    *,
    today_utc: str,
) -> Dict[str, Any] | None:
    """Return one fresh ATS tenant capability [same-day capability] when the cache was already checked today."""

    entry = lookup_tenant_capability(config, ats_platform, tenant_key)
    if not capability_cache_is_fresh(entry, today_utc=today_utc):
        return None
    return entry


def refresh_tenant_capability(config: Dict[str, Any], capability_entry: Dict[str, Any]) -> Dict[str, Any]:
    """Persist one ATS tenant capability [tenant capability refresh] into the shared ATS cache file."""

    entry = dict(capability_entry or {})
    cache_key = capability_cache_key(str(entry.get("ats_platform") or ""), str(entry.get("tenant_key") or ""))
    if not cache_key:
        return {"written": False, "conflict": False, "entry": {}}
    path = ats_hint_cache_path(config)
    with _ATS_HINT_CACHE_LOCK:
        payload = _load_cache_payload(path)
        tenant_capabilities = dict(payload.get("tenant_capabilities") or {})
        prior = dict(tenant_capabilities.get(cache_key) or {})
        conflict = bool(
            prior
            and (
                str(prior.get("vendor_version") or "") != str(entry.get("vendor_version") or "")
                or str(prior.get("capability_profile") or "") != str(entry.get("capability_profile") or "")
            )
        )
        tenant_capabilities[cache_key] = entry
        if len(tenant_capabilities) > _ATS_TENANT_CAPABILITY_MAX_ENTRIES:
            ordered = sorted(
                tenant_capabilities.items(),
                key=lambda item: str((item[1] or {}).get("last_checked_at") or ""),
                reverse=True,
            )
            tenant_capabilities = dict(ordered[:_ATS_TENANT_CAPABILITY_MAX_ENTRIES])
        payload["tenant_capabilities"] = tenant_capabilities
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"written": True, "conflict": conflict, "entry": entry}


def record_ats_incompatibility(config: Dict[str, Any], incompatibility_entry: Dict[str, Any]) -> Dict[str, Any]:
    """Append or compact one ATS incompatibility observation [human review signal] in the shared ATS cache."""

    entry = dict(incompatibility_entry or {})
    if not str(entry.get("ats_platform") or "").strip() or not str(entry.get("tenant_key") or "").strip():
        return {"written": False, "entry": {}}
    path = ats_hint_cache_path(config)
    dedupe_fields = (
        str(entry.get("observed_day") or ""),
        str(entry.get("ats_platform") or ""),
        str(entry.get("tenant_key") or ""),
        str(entry.get("kind") or ""),
        str(entry.get("expected_vendor_version") or ""),
        str(entry.get("observed_vendor_version") or ""),
        str(entry.get("expected_capability_profile") or ""),
        str(entry.get("observed_capability_profile") or ""),
        str(entry.get("failure_reason") or ""),
    )
    with _ATS_HINT_CACHE_LOCK:
        payload = _load_cache_payload(path)
        incompatibilities = [dict(item or {}) for item in payload.get("observed_incompatibilities") or [] if isinstance(item, dict)]
        matched = False
        for existing in incompatibilities:
            existing_dedupe = (
                str(existing.get("observed_day") or ""),
                str(existing.get("ats_platform") or ""),
                str(existing.get("tenant_key") or ""),
                str(existing.get("kind") or ""),
                str(existing.get("expected_vendor_version") or ""),
                str(existing.get("observed_vendor_version") or ""),
                str(existing.get("expected_capability_profile") or ""),
                str(existing.get("observed_capability_profile") or ""),
                str(existing.get("failure_reason") or ""),
            )
            if existing_dedupe != dedupe_fields:
                continue
            existing["observed_at"] = str(entry.get("observed_at") or existing.get("observed_at") or "")
            existing["selected_path"] = str(entry.get("selected_path") or existing.get("selected_path") or "")
            existing["target_url"] = str(entry.get("target_url") or existing.get("target_url") or "")
            existing["observed_signal"] = str(entry.get("observed_signal") or existing.get("observed_signal") or "")
            existing["evidence_excerpt"] = str(entry.get("evidence_excerpt") or existing.get("evidence_excerpt") or "")
            existing["observed_count"] = int(existing.get("observed_count", 1) or 1) + 1
            entry = existing
            matched = True
            break
        if not matched:
            entry["observed_count"] = int(entry.get("observed_count", 1) or 1)
            incompatibilities.append(entry)
        incompatibilities.sort(key=lambda item: str(item.get("observed_at") or ""), reverse=True)
        payload["observed_incompatibilities"] = incompatibilities[:_ATS_INCOMPATIBILITY_MAX_ENTRIES]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"written": True, "entry": entry}
