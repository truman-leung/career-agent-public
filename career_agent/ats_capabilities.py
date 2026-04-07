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

from dataclasses import asdict, dataclass, replace
from typing import Any, Dict
from urllib.parse import urlparse

from .ats_router import AtsRouteResult


@dataclass(frozen=True)
class TenantAtsCapability:
    """Describe one ATS tenant's observed routing contract [tenant capability] for generic path selection."""

    ats_platform: str = ""
    tenant_key: str = ""
    vendor_version: str = ""
    vendor_version_source: str = ""
    capability_profile: str = ""
    capability_source: str = ""
    last_checked_at: str = ""
    last_checked_on_utc: str = ""
    probe_outcome: str = ""
    known_exception: bool = False
    exception_reason: str = ""


def tenant_key_for_route(route: AtsRouteResult | None) -> str:
    """Build a stable ATS-tenant key [tenant key] from route fields so cache lookups stay generic."""

    if route is None or not route.matched:
        return ""
    platform = str(route.ats_platform or "")
    if platform == "Workday":
        parsed = urlparse(str(route.frontend_url or route.target_url or ""))
        hostname = str(parsed.netloc or "").casefold()
        portal = str(route.portal or "").strip()
        if hostname and portal:
            return f"{hostname}|{portal}"
        return hostname or portal
    if platform == "Greenhouse":
        rendered_slug = str(route.slug or "").strip()
        if rendered_slug:
            return rendered_slug
        parsed = urlparse(str(route.frontend_url or route.target_url or ""))
        hostname = str(parsed.netloc or "").casefold()
        if hostname.startswith("www."):
            hostname = hostname[4:]
        return hostname
    if platform == "Lever":
        return str(route.slug or "").strip()
    if platform == "Ashby":
        return str(route.slug or "").strip()
    if platform == "SmartRecruiters":
        return str(route.slug or "").strip()
    return ""


def capability_cache_key(ats_platform: str, tenant_key: str) -> str:
    """Combine platform and tenant key [cache key] so capability cache entries are deterministic."""

    rendered_platform = str(ats_platform or "").strip()
    rendered_tenant = str(tenant_key or "").strip()
    if not rendered_platform or not rendered_tenant:
        return ""
    return f"{rendered_platform}:{rendered_tenant}"


def capability_record_from_cache(entry: Dict[str, Any] | None) -> TenantAtsCapability:
    """Convert a cached capability record [cache entry] back into the typed capability object."""

    payload = dict(entry or {})
    return TenantAtsCapability(
        ats_platform=str(payload.get("ats_platform") or ""),
        tenant_key=str(payload.get("tenant_key") or ""),
        vendor_version=str(payload.get("vendor_version") or ""),
        vendor_version_source=str(payload.get("vendor_version_source") or ""),
        capability_profile=str(payload.get("capability_profile") or ""),
        capability_source=str(payload.get("capability_source") or ""),
        last_checked_at=str(payload.get("last_checked_at") or ""),
        last_checked_on_utc=str(payload.get("last_checked_on_utc") or ""),
        probe_outcome=str(payload.get("probe_outcome") or ""),
        known_exception=bool(payload.get("known_exception")),
        exception_reason=str(payload.get("exception_reason") or ""),
    )


def capability_record_to_cache(capability: TenantAtsCapability, *, now_iso: str) -> Dict[str, Any]:
    """Turn a typed capability [tenant capability] into the JSON-safe cache record shape."""

    record = asdict(capability)
    record["last_checked_at"] = str(capability.last_checked_at or now_iso or "")
    record["last_checked_on_utc"] = str(capability.last_checked_on_utc or _utc_day(record["last_checked_at"]))
    return record


def capability_cache_is_fresh(entry: Dict[str, Any] | None, *, today_utc: str) -> bool:
    """Report whether a cached capability [cache freshness] is current for the same UTC day."""

    payload = dict(entry or {})
    return bool(today_utc) and str(payload.get("last_checked_on_utc") or "") == str(today_utc or "")


def default_tenant_capability(route: AtsRouteResult | None) -> TenantAtsCapability:
    """Return the generic ATS-family default [default capability] when no tenant-specific evidence exists yet."""

    if route is None or not route.matched:
        return TenantAtsCapability()
    tenant_key = tenant_key_for_route(route)
    platform = str(route.ats_platform or "")
    if platform == "Workday":
        return observe_route_capability(route) or TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            capability_profile="route_cxs_jobs",
            capability_source="default_workday_route",
            probe_outcome="not_needed",
        )
    if platform == "Greenhouse":
        if str(route.strategy or "") == "browser" and not str(route.slug or "").strip():
            return TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                capability_profile="custom_frontend_greenhouse_v1",
                capability_source="default_greenhouse_custom_frontend",
                probe_outcome="not_needed",
            )
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            vendor_version="v1",
            vendor_version_source="static_vendor_docs",
            capability_profile="job_board_v1",
            capability_source="default_greenhouse_public_api",
            probe_outcome="not_needed",
        )
    if platform == "Lever":
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            capability_profile="legacy_public_postings_v0_mode_json",
            capability_source="default_lever_public_board",
            probe_outcome="not_needed",
        )
    if platform == "Ashby":
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            capability_profile="public_job_board_v1",
            capability_source="default_ashby_public_board",
            probe_outcome="not_needed",
        )
    if platform == "SmartRecruiters":
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            vendor_version="v1",
            vendor_version_source="static_vendor_docs",
            capability_profile="posting_api_v1",
            capability_source="default_smartrecruiters_posting_api",
            probe_outcome="not_needed",
        )
    return TenantAtsCapability(ats_platform=platform, tenant_key=tenant_key, probe_outcome="not_needed")


def observe_route_capability(route: AtsRouteResult | None) -> TenantAtsCapability | None:
    """Infer ATS capability from the already-selected route [passive route observation] without extra network calls."""

    if route is None or not route.matched:
        return None
    platform = str(route.ats_platform or "")
    tenant_key = tenant_key_for_route(route)
    api_url = str(route.api_url or "")
    if platform == "Workday":
        if "/wday/cxs/v1/search" in api_url:
            return TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                capability_profile="cxs_v1_search",
                capability_source="route_api_url",
                probe_outcome="not_needed",
            )
        if "/wday/cxs/" in api_url and api_url.endswith("/jobs"):
            return TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                capability_profile="route_cxs_jobs",
                capability_source="route_api_url",
                probe_outcome="not_needed",
            )
    if platform == "Greenhouse":
        if "/v1/boards/" in api_url:
            return TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                vendor_version="v1",
                vendor_version_source="route_api_url",
                capability_profile="job_board_v1",
                capability_source="route_api_url",
                probe_outcome="not_needed",
            )
        if str(route.strategy or "") == "browser" and not str(route.slug or "").strip():
            return TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                capability_profile="custom_frontend_greenhouse_v1",
                capability_source="route_strategy",
                probe_outcome="not_needed",
            )
    if platform == "Lever":
        if "/v1/" in api_url:
            return TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                vendor_version="v1",
                vendor_version_source="route_api_url",
                capability_profile="official_api_v1",
                capability_source="route_api_url",
                probe_outcome="not_needed",
            )
        if "/v0/postings/" in api_url:
            return TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                capability_profile="legacy_public_postings_v0_mode_json",
                capability_source="route_api_url",
                probe_outcome="not_needed",
            )
    if platform == "Ashby" and api_url:
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            capability_profile="public_job_board_v1",
            capability_source="route_api_url",
            probe_outcome="not_needed",
        )
    if platform == "SmartRecruiters" and "/v1/companies/" in api_url:
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            vendor_version="v1",
            vendor_version_source="route_api_url",
            capability_profile="posting_api_v1",
            capability_source="route_api_url",
            probe_outcome="not_needed",
        )
    return None


def observe_response_capability(route: AtsRouteResult | None, raw: Any) -> TenantAtsCapability | None:
    """Infer ATS capability from a fetched ATS response [response observation] after the normal request already happened."""

    if route is None or not route.matched:
        return None
    platform = str(route.ats_platform or "")
    tenant_key = tenant_key_for_route(route)
    if platform == "Ashby" and isinstance(raw, dict):
        api_version = str(raw.get("apiVersion") or "").strip()
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            vendor_version=api_version,
            vendor_version_source="response_api_version" if api_version else "",
            capability_profile="public_job_board_v1",
            capability_source="response_shape",
            probe_outcome="not_needed",
        )
    if platform == "Lever" and isinstance(raw, list):
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            capability_profile="legacy_public_postings_v0_mode_json",
            capability_source="response_shape",
            probe_outcome="not_needed",
        )
    if platform == "Greenhouse" and isinstance(raw, dict) and isinstance(raw.get("jobs"), list):
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            vendor_version="v1",
            vendor_version_source="response_shape",
            capability_profile="job_board_v1",
            capability_source="response_shape",
            probe_outcome="not_needed",
        )
    if platform == "SmartRecruiters" and isinstance(raw, dict) and isinstance(raw.get("content"), list):
        return TenantAtsCapability(
            ats_platform=platform,
            tenant_key=tenant_key,
            vendor_version="v1",
            vendor_version_source="response_shape",
            capability_profile="posting_api_v1",
            capability_source="response_shape",
            probe_outcome="not_needed",
        )
    if platform == "Workday" and isinstance(raw, dict):
        if isinstance(raw.get("jobPostings"), list):
            return observe_route_capability(route) or TenantAtsCapability(
                ats_platform=platform,
                tenant_key=tenant_key,
                capability_profile="route_cxs_jobs",
                capability_source="response_shape",
                probe_outcome="not_needed",
            )
        if isinstance(raw.get("jobPostingInfo"), dict):
            observed = observe_route_capability(route) or default_tenant_capability(route)
            return replace(observed, capability_source="response_shape", probe_outcome="not_needed")
    return None


def merge_capability_observation(
    current: TenantAtsCapability,
    observed: TenantAtsCapability | None,
    *,
    now_iso: str,
    probe_outcome: str = "",
) -> TenantAtsCapability:
    """Merge newer ATS evidence [capability observation] onto the current tenant capability without losing known fields."""

    if observed is None:
        return replace(
            current,
            last_checked_at=str(now_iso or current.last_checked_at or ""),
            last_checked_on_utc=_utc_day(str(now_iso or current.last_checked_at or "")),
            probe_outcome=str(probe_outcome or current.probe_outcome or ""),
        )
    merged = replace(
        current,
        vendor_version=str(observed.vendor_version or current.vendor_version or ""),
        vendor_version_source=str(observed.vendor_version_source or current.vendor_version_source or ""),
        capability_profile=str(observed.capability_profile or current.capability_profile or ""),
        capability_source=str(observed.capability_source or current.capability_source or ""),
        known_exception=bool(observed.known_exception or current.known_exception),
        exception_reason=str(observed.exception_reason or current.exception_reason or ""),
        last_checked_at=str(now_iso or current.last_checked_at or ""),
        last_checked_on_utc=_utc_day(str(now_iso or current.last_checked_at or "")),
        probe_outcome=str(probe_outcome or observed.probe_outcome or current.probe_outcome or ""),
    )
    if not merged.tenant_key:
        merged = replace(merged, tenant_key=current.tenant_key or observed.tenant_key)
    if not merged.ats_platform:
        merged = replace(merged, ats_platform=current.ats_platform or observed.ats_platform)
    return merged


def capability_selected_path(route: AtsRouteResult | None, capability: TenantAtsCapability | None) -> str:
    """Describe the runtime path [selected path] chosen for this ATS route and tenant capability."""

    if route is None or not route.matched:
        return ""
    if capability is not None and str(capability.capability_profile or "") == "custom_frontend_greenhouse_v1":
        return "browser"
    if route.ats_platform == "Workday":
        return str(route.strategy or "")
    if str(route.strategy or "") == "api":
        return "ats_api"
    return str(route.strategy or "")


def capability_active_probe_needed(route: AtsRouteResult | None, capability: TenantAtsCapability | None) -> bool:
    """Tell runtime whether a separate active probe [bounded probe] is actually needed before path selection."""

    if route is None or not route.matched or capability is None:
        return False
    # Current supported ATS families can select a safe path from route/default/response observations alone.
    # This hook exists so future ATS families can opt into one bounded per-day probe.
    return False


def raw_payload_excerpt(raw: Any, *, max_chars: int = 240) -> str:
    """Compress a raw ATS payload [evidence excerpt] into a short human-reviewable summary for logs and cache."""

    if isinstance(raw, dict):
        keys = [str(key) for key in list(raw.keys())[:8]]
        return f"dict_keys={keys!r}"[:max_chars]
    if isinstance(raw, list):
        return f"list_len={len(raw)}"[:max_chars]
    rendered = str(raw or "").strip()
    return rendered[:max_chars]


def detect_capability_incompatibility(
    route: AtsRouteResult | None,
    expected: TenantAtsCapability | None,
    observed: TenantAtsCapability | None,
    *,
    selected_path: str,
    failure_reason: str = "",
    evidence_excerpt: str = "",
) -> Dict[str, Any]:
    """Build a compact incompatibility record [human review signal] when tenant behavior contradicts the expected path."""

    if route is None or not route.matched:
        return {}
    expected_capability = expected or TenantAtsCapability(
        ats_platform=str(route.ats_platform or ""),
        tenant_key=tenant_key_for_route(route),
    )
    observed_capability = observed or expected_capability
    kind = ""
    if (
        expected_capability.vendor_version
        and observed_capability.vendor_version
        and expected_capability.vendor_version != observed_capability.vendor_version
    ):
        kind = "vendor_version_mismatch"
    elif (
        expected_capability.capability_profile
        and observed_capability.capability_profile
        and expected_capability.capability_profile != observed_capability.capability_profile
    ):
        kind = "capability_profile_mismatch"
    elif failure_reason:
        kind = "payload_shape_contradiction"
    if not kind:
        return {}
    return {
        "kind": kind,
        "ats_platform": str(route.ats_platform or ""),
        "tenant_key": tenant_key_for_route(route),
        "target_url": str(route.target_url or route.frontend_url or ""),
        "expected_vendor_version": str(expected_capability.vendor_version or ""),
        "observed_vendor_version": str(observed_capability.vendor_version or ""),
        "expected_capability_profile": str(expected_capability.capability_profile or ""),
        "observed_capability_profile": str(observed_capability.capability_profile or ""),
        "observed_signal": str(
            observed_capability.capability_source
            or observed_capability.vendor_version_source
            or failure_reason
            or "observation"
        ),
        "selected_path": str(selected_path or ""),
        "failure_reason": str(failure_reason or ""),
        "evidence_excerpt": str(evidence_excerpt or "")[:240],
    }


def _utc_day(value: str) -> str:
    """Extract the UTC calendar day [UTC day] from an ISO timestamp string for same-day cache reuse."""

    rendered = str(value or "").strip()
    if "T" in rendered:
        return rendered.split("T", 1)[0]
    return rendered[:10]
