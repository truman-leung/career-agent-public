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

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlparse, urlunparse


_GREENHOUSE_HOST_RE = re.compile(r"(?:^|\.)greenhouse\.io$", re.IGNORECASE)
_LEVER_HOST_RE = re.compile(r"(?:^|\.)lever\.co$", re.IGNORECASE)
_ASHBY_HOST_RE = re.compile(r"(?:^|\.)ashbyhq\.com$", re.IGNORECASE)
_WORKDAY_HOST_RE = re.compile(r"(?:^|\.)((?:wd\d+\.)?myworkdayjobs\.com|workdayjobs\.com)$", re.IGNORECASE)
_SMARTRECRUITERS_HOST_RE = re.compile(r"(?:^|\.)smartrecruiters\.com$", re.IGNORECASE)
_LOCALE_SEGMENT_RE = re.compile(r"^[a-z]{2}(?:[-_][A-Z]{2})?$")


@dataclass(frozen=True)
class AtsRouteResult:
    """Store Curator's best path to a job system [ATS route] for a given page or URL."""

    ats_platform: str = ""
    match_stage: str = "unknown"
    strategy: str = "browser"
    target_url: str = ""
    slug: str = ""
    frontend_url: str = ""
    tenant: str = ""
    portal: str = ""
    api_url: str = ""
    detail_mode: str = "browser_only"
    detail_api_template: str = ""
    match_reason: str = ""
    fallback_reason: str = ""

    @property
    def matched(self) -> bool:
        return bool(self.ats_platform)


def _normalized_url(value: str) -> str:
    """Clean a URL-like string so route matching [classification] starts from a consistent value."""

    return str(value or "").strip().strip("`").strip()


def _hostname(value: str) -> str:
    """Pull out the site name [hostname] so ATS matching rules can compare pages reliably."""

    try:
        return urlparse(_normalized_url(value)).netloc.casefold()
    except Exception:
        return ""


def _path_segments(value: str) -> list[str]:
    """Break a URL path into pieces [segments] so route rules can inspect it one part at a time."""

    try:
        return [segment for segment in urlparse(_normalized_url(value)).path.split("/") if segment]
    except Exception:
        return []


def _hostname_root(url: str) -> str:
    """Guess an employer-style name [slug fallback] from the hostname when no better ATS name is visible."""

    hostname = _hostname(url)
    labels = [part for part in hostname.split(".") if part and part not in {"www"}]
    if not labels:
        return ""
    for label in labels:
        if label not in {"careers", "career", "jobs", "job"}:
            return label
    return labels[0]


def _first_query_value(url: str, *names: str) -> str:
    """Read the first non-empty query field [parameter] that might hold a board name [slug]."""

    try:
        payload = parse_qs(urlparse(_normalized_url(url)).query)
    except Exception:
        return ""
    for name in names:
        values = payload.get(name) or []
        if values and str(values[0]).strip():
            return str(values[0]).strip()
    return ""


def _workday_route(url: str, *, stage: str) -> AtsRouteResult:
    """Turn a Workday URL into the fuller route record [route metadata] Curator needs for list and detail fetches."""

    normalized = _normalized_url(url)
    parsed = urlparse(normalized)
    hostname = parsed.netloc
    segments = _path_segments(normalized)
    tenant = hostname.split(".")[0] if hostname else ""
    locale = segments[0] if segments and _LOCALE_SEGMENT_RE.match(segments[0]) else ""
    portal_index = 1 if locale else 0
    portal = segments[portal_index] if len(segments) > portal_index else ""
    frontend_segments: list[str] = []
    if locale:
        frontend_segments.append(locale)
    if portal:
        frontend_segments.append(portal)
    frontend_url = ""
    api_url = ""
    if hostname and tenant and portal:
        frontend_url = urlunparse((parsed.scheme or "https", hostname, "/" + "/".join(frontend_segments), "", "", ""))
        api_url = urlunparse(
            (parsed.scheme or "https", hostname, f"/wday/cxs/{tenant}/{portal}/jobs", "", "", "")
        )
    detail_like = any(segment.casefold() == "job" for segment in segments)
    strategy = "browser" if detail_like else "workday_session_api"
    fallback_reason = "workday_detail_url" if detail_like else ""
    return AtsRouteResult(
        ats_platform="Workday",
        match_stage=stage,
        strategy=strategy,
        target_url=normalized,
        frontend_url=frontend_url,
        tenant=tenant,
        portal=portal,
        api_url=api_url,
        detail_mode="browser_only" if detail_like else "workday_session_detail",
        detail_api_template=(
            urlunparse((parsed.scheme or "https", hostname, f"/wday/cxs/{tenant}/{portal}/job/{{external_path}}", "", "", ""))
            if hostname and tenant and portal
            else ""
        ),
        match_reason="workday_hostname",
        fallback_reason=fallback_reason,
    )


def classify_ats_route(url: str) -> AtsRouteResult:
    """Look at a URL and choose the best direct job-system route [ATS route] without opening the page."""

    normalized = _normalized_url(url)
    if not normalized:
        return AtsRouteResult(target_url="")
    parsed = urlparse(normalized)
    hostname = parsed.netloc.casefold()
    if not hostname:
        return AtsRouteResult(target_url=normalized)

    if _GREENHOUSE_HOST_RE.search(hostname):
        slug = _first_query_value(normalized, "for", "slug", "board")
        if not slug:
            parts = [part for part in parsed.path.split("/") if part and part not in {"embed", "job_board", "jobs"}]
            slug = parts[0] if parts else ""
        return AtsRouteResult(
            ats_platform="Greenhouse",
            match_stage="url",
            strategy="api" if slug else "browser",
            target_url=normalized,
            slug=slug,
            api_url=f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true" if slug else "",
            detail_mode="inline_firehose" if slug else "browser_only",
            match_reason="greenhouse_hostname",
            fallback_reason="" if slug else "greenhouse_slug_missing",
        )

    if _LEVER_HOST_RE.search(hostname):
        parts = [part for part in parsed.path.split("/") if part]
        slug = parts[0] if parts else ""
        strategy = "browser" if len(parts) >= 2 else ("api" if slug else "browser")
        fallback_reason = "lever_detail_url" if len(parts) >= 2 else ("lever_slug_missing" if not slug else "")
        return AtsRouteResult(
            ats_platform="Lever",
            match_stage="url",
            strategy=strategy,
            target_url=normalized,
            slug=slug,
            api_url=f"https://api.lever.co/v0/postings/{slug}?mode=json" if slug else "",
            detail_mode="inline_firehose" if slug and strategy == "api" else "browser_only",
            match_reason="lever_hostname",
            fallback_reason=fallback_reason,
        )

    if _ASHBY_HOST_RE.search(hostname):
        parts = [part for part in parsed.path.split("/") if part]
        slug = parts[0] if parts else ""
        strategy = "browser" if len(parts) >= 2 else ("api" if slug else "browser")
        fallback_reason = "ashby_detail_url" if len(parts) >= 2 else ("ashby_slug_missing" if not slug else "")
        return AtsRouteResult(
            ats_platform="Ashby",
            match_stage="url",
            strategy=strategy,
            target_url=normalized,
            slug=slug,
            api_url=f"https://api.ashbyhq.com/posting-api/job-board/{slug}" if slug else "",
            detail_mode="api_detail" if slug and strategy == "api" else "browser_only",
            detail_api_template=f"https://api.ashbyhq.com/posting-api/job-board/{slug}/job/{{job_id}}" if slug else "",
            match_reason="ashby_hostname",
            fallback_reason=fallback_reason,
        )

    if _SMARTRECRUITERS_HOST_RE.search(hostname):
        parts = [part for part in parsed.path.split("/") if part]
        slug = parts[0] if parts else ""
        strategy = "browser" if len(parts) >= 2 else ("api" if slug else "browser")
        fallback_reason = (
            "smartrecruiters_detail_url" if len(parts) >= 2 else ("smartrecruiters_slug_missing" if not slug else "")
        )
        return AtsRouteResult(
            ats_platform="SmartRecruiters",
            match_stage="url",
            strategy=strategy,
            target_url=normalized,
            slug=slug,
            api_url=f"https://api.smartrecruiters.com/v1/companies/{slug}/postings" if slug else "",
            detail_mode="api_detail" if slug and strategy == "api" else "browser_only",
            detail_api_template=f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{{job_id}}" if slug else "",
            match_reason="smartrecruiters_hostname",
            fallback_reason=fallback_reason,
        )

    if _WORKDAY_HOST_RE.search(hostname):
        return _workday_route(normalized, stage="url")

    return AtsRouteResult(target_url=normalized)


def probe_ats_route(url: str, html: str) -> AtsRouteResult:
    """Look inside page HTML to recover a hidden job-system route [ATS route] when the visible URL is a branded landing page."""

    normalized = _normalized_url(url)
    haystack = str(html or "")
    lowered = haystack.casefold()
    if not lowered:
        return AtsRouteResult(target_url=normalized)

    extracted_url = _extract_first_embedded_ats_url(haystack)
    if extracted_url:
        route = classify_ats_route(extracted_url)
        if route.matched:
            return AtsRouteResult(
                ats_platform=route.ats_platform,
                match_stage="probe",
                strategy=route.strategy,
                target_url=route.target_url,
                slug=route.slug,
                frontend_url=route.frontend_url,
                tenant=route.tenant,
                portal=route.portal,
                api_url=route.api_url,
                detail_mode=route.detail_mode,
                detail_api_template=route.detail_api_template,
                match_reason=f"{route.ats_platform.casefold()}_probe_embedded_url",
                fallback_reason=route.fallback_reason,
            )

    greenhouse_custom_frontend_detected = any(
        signal in lowered
        for signal in (
            "boards.greenhouse.io/embed/job_board.js",
            "boards-api.greenhouse.io/v1/boards/",
            "gh-src",
            "gh_src",
            "gh_jid",
            "greenhouse@",
            "greenhouse.io/embed/job_app",
        )
    )
    if greenhouse_custom_frontend_detected:
        slug = _extract_greenhouse_slug_from_probe(haystack)
        return AtsRouteResult(
            ats_platform="Greenhouse",
            match_stage="probe",
            strategy="api" if slug else "browser",
            target_url=normalized,
            slug=slug,
            api_url=f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true" if slug else "",
            detail_mode="inline_firehose" if slug else "browser_only",
            match_reason="greenhouse_probe_fingerprint" if slug else "greenhouse_probe_custom_frontend",
            fallback_reason="" if slug else "greenhouse_board_token_unresolved",
        )

    lever_payload_detected = (
        "lever-source=" in lowered
        or "jobs.lever.co/" in lowered
        or '"source":"lever"' in lowered
        or '"source_system":"lever"' in lowered
    )
    if lever_payload_detected:
        slug = _extract_slug_from_embedded_url(haystack, r"https?://jobs\.lever\.co/([^\"'/?#<>\s]+)")
        if not slug:
            slug = _extract_slug_from_embedded_url(haystack, r"lever-source[=:/\"']+([^&\"'/?#<>\s]+)")
        if not slug:
            slug = _extract_slug_from_provider_payload(haystack)
        if not slug and ("lever" in lowered or '"source":"lever"' in lowered or '"source_system":"lever"' in lowered):
            slug = _hostname_root(normalized)
        return AtsRouteResult(
            ats_platform="Lever",
            match_stage="probe",
            strategy="api" if slug else "browser",
            target_url=normalized,
            slug=slug,
            api_url=f"https://api.lever.co/v0/postings/{slug}?mode=json" if slug else "",
            detail_mode="inline_firehose" if slug else "browser_only",
            match_reason="lever_probe_fingerprint",
            fallback_reason="" if slug else "lever_probe_slug_missing",
        )

    if "ashby" in lowered and ("jobs.ashbyhq.com/" in lowered or "__next_data__" in lowered):
        slug = _extract_slug_from_embedded_url(haystack, r"https?://jobs\.ashbyhq\.com/([^\"'/?#<>\s]+)")
        return AtsRouteResult(
            ats_platform="Ashby",
            match_stage="probe",
            strategy="api" if slug else "browser",
            target_url=normalized,
            slug=slug,
            api_url=f"https://api.ashbyhq.com/posting-api/job-board/{slug}" if slug else "",
            detail_mode="api_detail" if slug else "browser_only",
            detail_api_template=f"https://api.ashbyhq.com/posting-api/job-board/{slug}/job/{{job_id}}" if slug else "",
            match_reason="ashby_probe_fingerprint",
            fallback_reason="" if slug else "ashby_probe_slug_missing",
        )

    if "smartrecruiters" in lowered and ("api.smartrecruiters.com" in lowered or "jobs.smartrecruiters.com" in lowered):
        slug = _extract_slug_from_embedded_url(
            haystack,
            r"https?://(?:careers|jobs)\.smartrecruiters\.com/([^\"'/?#<>\s]+)",
        )
        return AtsRouteResult(
            ats_platform="SmartRecruiters",
            match_stage="probe",
            strategy="api" if slug else "browser",
            target_url=normalized,
            slug=slug,
            api_url=f"https://api.smartrecruiters.com/v1/companies/{slug}/postings" if slug else "",
            detail_mode="api_detail" if slug else "browser_only",
            detail_api_template=f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{{job_id}}" if slug else "",
            match_reason="smartrecruiters_probe_fingerprint",
            fallback_reason="" if slug else "smartrecruiters_probe_slug_missing",
        )

    if "workdayjobs.com" in lowered or "myworkdayjobs.com" in lowered or "workdayapplicationframe" in lowered or "wday/cxs" in lowered:
        embedded_workday = _extract_first_specific_url(
            haystack,
            r"https?://[^\"'<>\s]+(?:myworkdayjobs\.com|workdayjobs\.com)[^\"'<>\s]*",
        )
        if embedded_workday:
            route = classify_ats_route(embedded_workday)
            if route.matched:
                return AtsRouteResult(
                    ats_platform=route.ats_platform,
                    match_stage="probe",
                    strategy=route.strategy,
                    target_url=route.target_url,
                    slug=route.slug,
                    frontend_url=route.frontend_url,
                    tenant=route.tenant,
                    portal=route.portal,
                    api_url=route.api_url,
                    detail_mode=route.detail_mode,
                    detail_api_template=route.detail_api_template,
                    match_reason="workday_probe_embedded_url",
                    fallback_reason=route.fallback_reason,
                )
        return AtsRouteResult(
            ats_platform="Workday",
            match_stage="probe",
            strategy="browser",
            target_url=normalized,
            match_reason="workday_probe_fingerprint",
            fallback_reason="workday_probe_metadata_unresolved",
        )

    return AtsRouteResult(target_url=normalized)


def _extract_first_embedded_ats_url(html: str) -> str:
    """Find the first embedded job-board URL [ATS URL] that can save Curator a browser detour."""

    patterns = (
        r"https?://[^\"'<>\s]+boards\.greenhouse\.io[^\"'<>\s]*",
        r"https?://[^\"'<>\s]+jobs\.lever\.co[^\"'<>\s]*",
        r"https?://[^\"'<>\s]+jobs\.ashbyhq\.com[^\"'<>\s]*",
        r"https?://[^\"'<>\s]+(?:careers|jobs)\.smartrecruiters\.com[^\"'<>\s]*",
        r"https?://[^\"'<>\s]+(?:myworkdayjobs\.com|workdayjobs\.com)[^\"'<>\s]*",
    )
    for pattern in patterns:
        match = re.search(pattern, html, flags=re.IGNORECASE)
        if match:
            return match.group(0)
    return ""


def _extract_slug_from_embedded_url(html: str, pattern: str) -> str:
    """Pull a board name [slug] from a matched embedded ATS URL pattern."""

    match = re.search(pattern, html, flags=re.IGNORECASE)
    if not match:
        return ""
    return str(match.group(1) or "").strip()


def _extract_first_specific_url(html: str, pattern: str) -> str:
    """Return the first URL match for a provider-specific recovery rule [heuristic]."""

    match = re.search(pattern, html, flags=re.IGNORECASE)
    if not match:
        return ""
    return str(match.group(0) or "").strip()


def _extract_greenhouse_slug_from_probe(html: str) -> str:
    """Recover a Greenhouse board name [slug] from common embed clues [fingerprints]."""

    slug = _extract_slug_from_embedded_url(
        html,
        r"https?://boards\.greenhouse\.io/embed/job_board(?:\?[^\"'#<>\s]*for=([^&\"'#<>\s]+))?",
    )
    if slug:
        return slug
    slug = _extract_slug_from_embedded_url(
        html,
        r"https?://boards(?:-api)?\.greenhouse\.io(?:/v1)?/boards/([^\"'/?#<>\s]+)",
    )
    if slug:
        return slug
    token_match = re.search(
        r"""["'](?:greenhouse_board_token|boardToken)["']\s*:\s*["']([^"']+)["']""",
        html,
        flags=re.IGNORECASE,
    )
    if token_match:
        return str(token_match.group(1) or "").strip()
    return slug


def _extract_slug_from_provider_payload(excerpt: str) -> str:
    """Guess a reusable board or company name [slug] from provider data [payload] when branding text is unreliable."""

    patterns = (
        r'"slug"\s*:\s*"([^"]+)"',
        r'"companySlug"\s*:\s*"([^"]+)"',
        r'"boardToken"\s*:\s*"([^"]+)"',
        r'"tenant"\s*:\s*"([^"]+)"',
    )
    for pattern in patterns:
        match = re.search(pattern, str(excerpt or ""), flags=re.IGNORECASE)
        if not match:
            continue
        value = str(match.group(1) or "").strip()
        if value and value.casefold() not in {"workday", "lever", "greenhouse", "ashby", "smartrecruiters"}:
            return value
    return ""
