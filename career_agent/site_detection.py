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
import re
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterable, List
from urllib.parse import parse_qs, urlparse

from .ats_router import AtsRouteResult, classify_ats_route, probe_ats_route


@dataclass(frozen=True)
class DetectionStrategy:
    """Describe how Curator should gather jobs from a detected site [detection strategy]."""

    key: str
    listing_acquisition: str
    detail_acquisition: str
    pagination_strategy: str
    api_normalization: str


@dataclass(frozen=True)
class UnifiedDetectionResult:
    """Store Curator's combined site reading [unified detection], including the frontend, ATS, and fetch plan."""

    frontend_provider: str = ""
    frontend_match_stage: str = "unknown"
    frontend_confidence: float = 0.0
    ats_platform: str = ""
    ats_match_stage: str = "unknown"
    ats_confidence: float = 0.0
    slug: str = ""
    slug_normalized: str = ""
    slug_source: str = ""
    direct_api_candidate: bool = False
    workday_protocol: str = ""
    reason: str = ""
    route: AtsRouteResult = field(default_factory=AtsRouteResult)
    strategy: DetectionStrategy = field(
        default_factory=lambda: DetectionStrategy(
            key="generic_browser",
            listing_acquisition="browser",
            detail_acquisition="browser",
            pagination_strategy="generic",
            api_normalization="generic",
        )
    )


_STATIC_ATS_HOST_RE = re.compile(
    r"https?://[^\"'\s<>]+(?:greenhouse\.io|jobs\.lever\.co|jobs\.ashbyhq\.com|myworkdayjobs\.com|workdayjobs\.com|smartrecruiters\.com)[^\"'\s<>]*",
    flags=re.IGNORECASE,
)
_OG_URL_RE = re.compile(
    r"""<meta[^>]+property=["']og:url["'][^>]+content=["']([^"']+)["']""",
    flags=re.IGNORECASE,
)
_JSON_LD_RE = re.compile(
    r"""<script[^>]+type=["']application/ld\+json["'][^>]*>(.*?)</script>""",
    flags=re.IGNORECASE | re.DOTALL,
)
_GREENHOUSE_TOKEN_RE = re.compile(
    r"""["'](?:greenhouse_board_token|boardToken)["']\s*:\s*["']([^"']+)["']""",
    flags=re.IGNORECASE,
)
_WORKDAY_V1_SEARCH_RE = re.compile(
    r"https?://[^\"'\s<>]+/wday/cxs/v1/search[^\"'\s<>]*",
    flags=re.IGNORECASE,
)
_REQ_PATTERNS: Dict[str, re.Pattern[str]] = {
    "Workday": re.compile(r"^(?:R-\d+|JR\d+)$", flags=re.IGNORECASE),
    "Lever": re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", flags=re.IGNORECASE),
}
_PROVIDER_SIGNATURES: List[Dict[str, Any]] = [
    {
        "provider": "Phenom",
        "html": ("phenompeople.com", "/jobs-api/", "phapp"),
        "network": ("jobs-api",),
        "confidence": 0.93,
        "reason": "phenom_fingerprint",
    },
    {
        "provider": "Eightfold",
        "html": ("eightfold.ai", "/api/v1/public/", "eightfold"),
        "network": ("/api/v1/public/",),
        "confidence": 0.91,
        "reason": "eightfold_fingerprint",
    },
    {
        "provider": "Beamery",
        "html": ("frontier.beamery.com", "beamery"),
        "network": ("beamery",),
        "confidence": 0.88,
        "reason": "beamery_fingerprint",
    },
    {
        "provider": "Paradox",
        "html": ("paradox.ai", "olivia-chat", "paradox"),
        "network": ("paradox.ai",),
        "confidence": 0.88,
        "reason": "paradox_fingerprint",
    },
    {
        "provider": "Avature",
        "html": ("avature.net", "avatureportal"),
        "network": ("avature.net",),
        "confidence": 0.88,
        "reason": "avature_fingerprint",
    },
    {
        "provider": "SuccessFactors",
        "html": ("successfactors", "rmk"),
        "network": ("successfactors", "rmk"),
        "confidence": 0.84,
        "reason": "successfactors_fingerprint",
    },
    {
        "provider": "PeopleSoft",
        "url": ("/pshrextp/start.html", "hrs_hram.hrs_ce.gbl", "/employee/hrms/c/hrs_"),
        "html": ("/pshrextp/start.html", "hrs_hram.hrs_ce.gbl", "ptifrmtgtframe", "submitaction_win0"),
        "network": ("hrs_hram.hrs_ce.gbl", "/pshrextp/"),
        "confidence": 0.86,
        "reason": "peoplesoft_hcm_fingerprint",
    },
]
_DETECTION_STRATEGIES: Dict[tuple[str, str], DetectionStrategy] = {
    ("", "Lever"): DetectionStrategy("lever_api", "api", "inline_firehose", "api", "lever"),
    ("", "Greenhouse"): DetectionStrategy("greenhouse_api", "api", "inline_firehose", "api", "greenhouse"),
    ("", "Ashby"): DetectionStrategy("ashby_api", "api", "api_detail", "api", "ashby"),
    ("", "SmartRecruiters"): DetectionStrategy("smartrecruiters_api", "api", "api_detail", "api", "smartrecruiters"),
    ("", "Workday"): DetectionStrategy("workday_session_api", "session_api", "workday_detail", "api", "workday"),
    ("Phenom", ""): DetectionStrategy("phenom_browser", "browser", "browser", "provider_native", "generic"),
    ("Eightfold", ""): DetectionStrategy("eightfold_browser", "browser", "browser", "provider_native", "generic"),
    ("Beamery", ""): DetectionStrategy("beamery_browser", "browser", "browser", "provider_native", "generic"),
    ("Paradox", ""): DetectionStrategy("paradox_browser", "browser", "browser", "provider_native", "generic"),
    ("Avature", ""): DetectionStrategy("avature_browser", "browser", "browser", "provider_native", "generic"),
    ("SuccessFactors", ""): DetectionStrategy("successfactors_browser", "browser", "browser", "provider_native", "generic"),
    ("PeopleSoft", ""): DetectionStrategy("peoplesoft_hcm_browser", "browser", "browser", "provider_native", "generic"),
    ("Phenom", "Lever"): DetectionStrategy("phenom_lever", "api", "inline_firehose", "provider_native", "lever"),
    ("Phenom", "Workday"): DetectionStrategy("phenom_workday", "session_api", "workday_detail", "provider_native", "workday"),
    ("Eightfold", "Workday"): DetectionStrategy("eightfold_workday", "session_api", "workday_detail", "provider_native", "workday"),
    ("SuccessFactors", "Workday"): DetectionStrategy("successfactors_workday", "session_api", "workday_detail", "provider_native", "workday"),
}


def normalize_slug(value: str) -> str:
    """Clean a board or company name [slug] so cached hints and live detections compare cleanly."""

    rendered = str(value or "").strip()
    if not rendered:
        return ""
    normalized = re.sub(r"[^a-z0-9_-]+", "-", rendered.casefold()).strip("-")
    return normalized


def route_supports_direct_api_pivot(route: AtsRouteResult) -> bool:
    """Tell Curator when a route has enough detail for a direct API handoff [direct API pivot] instead of browser discovery."""

    if not route.matched:
        return False
    if route.ats_platform == "Workday":
        return bool(route.api_url and route.frontend_url and route.tenant and route.portal)
    if route.ats_platform in {"Lever", "Greenhouse", "Ashby", "SmartRecruiters"}:
        return bool(route.api_url and (route.slug or route.target_url))
    return False


def direct_api_pivot_route(route: AtsRouteResult, *, workday_protocol: str = "") -> AtsRouteResult:
    """Switch a detected route to its safer direct-API form [pivot] when the needed fields are present."""

    if not route.matched:
        return route
    if route.ats_platform == "Workday":
        strategy = "workday_session_api" if route_supports_direct_api_pivot(route) else route.strategy
        fallback_reason = "" if route_supports_direct_api_pivot(route) else route.fallback_reason
        if workday_protocol == "cxs_v1_search" and route.api_url:
            return replace(route, strategy=strategy, fallback_reason=fallback_reason)
        return replace(route, strategy=strategy, fallback_reason=fallback_reason)
    if route_supports_direct_api_pivot(route):
        return replace(route, strategy="api", fallback_reason="")
    return route


def resolve_detection_strategy(frontend_provider: str, ats_platform: str) -> DetectionStrategy:
    """Choose the fetch plan [strategy] that fits the detected frontend/provider and ATS."""

    provider = str(frontend_provider or "")
    platform = str(ats_platform or "")
    return _DETECTION_STRATEGIES.get(
        (provider, platform),
        _DETECTION_STRATEGIES.get(
            ("", platform),
            _DETECTION_STRATEGIES.get(
                (provider, ""),
                DetectionStrategy(
                    key="generic_browser",
                    listing_acquisition="browser",
                    detail_acquisition="browser",
                    pagination_strategy="generic",
                    api_normalization="generic",
                ),
            ),
        ),
    )


def detect_frontend_provider(
    url: str,
    *,
    html: str = "",
    network_events: Iterable[Dict[str, Any]] | None = None,
    discovered_urls: Iterable[str] | None = None,
) -> Dict[str, Any]:
    """Guess which recruiting frontend [provider] a page is using so Curator can apply the right browser rules."""

    lowered_html = str(html or "").casefold()
    url_haystacks = [str(url or "").casefold()]
    url_haystacks.extend(str(item or "").casefold() for item in (discovered_urls or ()))
    network_haystacks: List[str] = []
    for item in network_events or []:
        network_haystacks.append(str(item.get("url") or "").casefold())
        network_haystacks.append(str(item.get("response_excerpt") or "").casefold())
    for entry in _PROVIDER_SIGNATURES:
        html_patterns = tuple(str(item).casefold() for item in entry.get("html", ()))
        url_patterns = tuple(str(item).casefold() for item in entry.get("url", ()))
        network_patterns = tuple(str(item).casefold() for item in entry.get("network", ()))
        if lowered_html and any(pattern in lowered_html for pattern in html_patterns):
            return {
                "frontend_provider": str(entry["provider"]),
                "frontend_match_stage": "html",
                "frontend_confidence": float(entry["confidence"]),
                "reason": str(entry["reason"]),
            }
        for index, haystack in enumerate(url_haystacks):
            if haystack and any(pattern in haystack for pattern in url_patterns):
                return {
                    "frontend_provider": str(entry["provider"]),
                    "frontend_match_stage": "url" if index == 0 else "discovered_url",
                    "frontend_confidence": float(entry["confidence"]) - 0.04,
                    "reason": f"{entry['reason']}_url",
                }
        if any(any(pattern in haystack for pattern in network_patterns) for haystack in network_haystacks if haystack):
            return {
                "frontend_provider": str(entry["provider"]),
                "frontend_match_stage": "network",
                "frontend_confidence": float(entry["confidence"]) - 0.03,
                "reason": f"{entry['reason']}_network",
            }
    return {
        "frontend_provider": "",
        "frontend_match_stage": "unknown",
        "frontend_confidence": 0.0,
        "reason": "",
    }


def detect_site(
    url: str,
    *,
    html: str = "",
    cached_hint: Dict[str, Any] | None = None,
    network_events: Iterable[Dict[str, Any]] | None = None,
    discovered_urls: Iterable[str] | None = None,
) -> UnifiedDetectionResult:
    """Combine clues from the URL, page HTML, cache, and network activity into one site decision [unified detection]."""

    normalized_url = str(url or "").strip()
    provider = detect_frontend_provider(
        normalized_url,
        html=html,
        network_events=network_events,
        discovered_urls=discovered_urls,
    )
    direct_route = classify_ats_route(normalized_url)
    static_route = _static_route_for_target(normalized_url, html)
    network_route = _network_route_for_target(normalized_url, network_events or (), cached_hint or {})
    direct_link_route = _direct_link_route(discovered_urls or ())
    cached_route = _route_from_cached_hint(cached_hint or {})

    route = AtsRouteResult(target_url=normalized_url)
    ats_confidence = 0.0
    reason = ""

    if direct_route.matched:
        route = direct_route
        ats_confidence = 0.99
        reason = direct_route.match_reason
    elif static_route.matched:
        route = static_route
        ats_confidence = 0.94 if route.match_stage == "probe" else 0.91
        reason = route.match_reason
    elif network_route.matched:
        route = network_route
        ats_confidence = 0.9
        reason = route.match_reason
    elif direct_link_route.matched:
        route = direct_link_route
        ats_confidence = 0.88
        reason = route.match_reason
    elif cached_route.matched:
        route = cached_route
        ats_confidence = 0.7
        reason = cached_route.match_reason

    slug, slug_source = _resolved_slug(route, normalized_url, html, cached_hint or {}, network_events or ())
    workday_protocol = _resolved_workday_protocol(route, html, network_events or (), cached_hint or {})
    upgraded_route = direct_api_pivot_route(_apply_slug_and_protocol(route, slug, workday_protocol), workday_protocol=workday_protocol)
    strategy = resolve_detection_strategy(str(provider.get("frontend_provider") or ""), upgraded_route.ats_platform)

    return UnifiedDetectionResult(
        frontend_provider=str(provider.get("frontend_provider") or ""),
        frontend_match_stage=str(provider.get("frontend_match_stage") or "unknown"),
        frontend_confidence=float(provider.get("frontend_confidence") or 0.0),
        ats_platform=str(upgraded_route.ats_platform or ""),
        ats_match_stage=str(upgraded_route.match_stage or "unknown"),
        ats_confidence=ats_confidence,
        slug=slug,
        slug_normalized=normalize_slug(slug),
        slug_source=slug_source,
        direct_api_candidate=route_supports_direct_api_pivot(upgraded_route),
        workday_protocol=workday_protocol,
        reason=reason or str(provider.get("reason") or ""),
        route=upgraded_route,
        strategy=strategy,
    )


def _route_from_cached_hint(entry: Dict[str, Any]) -> AtsRouteResult:
    """Turn a saved ATS hint [cache entry] back into the route object Curator uses at runtime."""

    if not entry:
        return AtsRouteResult()
    return AtsRouteResult(
        ats_platform=str(entry.get("ats_platform") or ""),
        match_stage="cache" if str(entry.get("ats_platform") or "").strip() else "unknown",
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


def _static_route_for_target(url: str, html: str) -> AtsRouteResult:
    """Find the best ATS route visible in page source [static HTML] before relying on heavier clues."""

    rendered = str(html or "")
    attr_route = _query_parameter_route(url, rendered)
    if attr_route.matched:
        return attr_route
    if not rendered.strip():
        return AtsRouteResult(target_url=str(url or ""))
    probe_route = probe_ats_route(url, rendered)
    if probe_route.matched:
        return probe_route
    for candidate in _candidate_urls_from_html(rendered):
        route = classify_ats_route(candidate)
        if route.matched:
            return replace(route, match_stage="static", match_reason=f"{route.ats_platform.casefold()}_static_target")
    og_url = _extract_og_url(rendered)
    if og_url:
        route = classify_ats_route(og_url)
        if route.matched:
            return replace(route, match_stage="static", match_reason=f"{route.ats_platform.casefold()}_og_url")
    json_ld_route = _json_ld_route(rendered)
    if json_ld_route.matched:
        return json_ld_route
    return AtsRouteResult(target_url=str(url or ""))


def _network_route_for_target(url: str, events: Iterable[Dict[str, Any]], cached_hint: Dict[str, Any]) -> AtsRouteResult:
    """Infer an ATS route from network traffic [network evidence] when the page source hides it or is too weak."""

    workday_search_url = ""
    inferred_platform = ""
    inferred_slug = ""
    for item in events:
        event_url = str(item.get("url") or "").strip()
        excerpt = str(item.get("response_excerpt") or "")
        route = classify_ats_route(event_url)
        if route.matched:
            if route.ats_platform == "Workday" and _WORKDAY_V1_SEARCH_RE.search(event_url):
                workday_search_url = event_url
                frontend_url = str(cached_hint.get("frontend_url") or url or "")
                tenant = str(cached_hint.get("tenant") or "")
                portal = str(cached_hint.get("portal") or "")
                if not tenant or not portal:
                    derived = classify_ats_route(frontend_url)
                    tenant = tenant or derived.tenant
                    portal = portal or derived.portal
                return AtsRouteResult(
                    ats_platform="Workday",
                    match_stage="network",
                    strategy="workday_session_api",
                    target_url=event_url,
                    frontend_url=frontend_url,
                    tenant=tenant,
                    portal=portal,
                    api_url=workday_search_url,
                    detail_mode="workday_session_detail",
                    detail_api_template=str(cached_hint.get("detail_api_template") or ""),
                    match_reason="workday_network_search_endpoint",
                    fallback_reason="",
                )
            return replace(route, match_stage="network", match_reason=f"{route.ats_platform.casefold()}_network_url")
        lowered = excerpt.casefold()
        if '"source":"lever"' in lowered or '"source_system":"lever"' in lowered:
            inferred_platform = "Lever"
        elif '"source":"greenhouse"' in lowered or '"source_system":"greenhouse"' in lowered:
            inferred_platform = "Greenhouse"
        elif '"source":"workday"' in lowered or '"source_system":"workday"' in lowered:
            inferred_platform = "Workday"
        elif '"source":"ashby"' in lowered or '"source_system":"ashby"' in lowered:
            inferred_platform = "Ashby"
        if inferred_platform and not inferred_slug:
            inferred_slug = _slug_from_provider_payload(excerpt)
    if inferred_platform and inferred_slug:
        synthetic = _synthetic_route(inferred_platform, inferred_slug, url=url)
        if synthetic.matched:
            return replace(synthetic, match_stage="network", match_reason=f"{synthetic.ats_platform.casefold()}_network_payload")
    return AtsRouteResult(target_url=str(url or ""))


def _direct_link_route(discovered_urls: Iterable[str]) -> AtsRouteResult:
    """Turn discovered direct job links into a reusable ATS route [direct-link pivot] when possible."""

    for item in discovered_urls:
        route = classify_ats_route(str(item or "").strip())
        if not route.matched:
            continue
        if route_supports_direct_api_pivot(route):
            return replace(route, match_stage="direct_job_link", match_reason=f"{route.ats_platform.casefold()}_direct_job_link")
        if route.ats_platform in {"Lever", "Greenhouse", "Ashby", "SmartRecruiters", "Workday"}:
            upgraded = direct_api_pivot_route(route)
            if route_supports_direct_api_pivot(upgraded):
                return replace(upgraded, match_stage="direct_job_link", match_reason=f"{route.ats_platform.casefold()}_direct_job_link")
    return AtsRouteResult()


def _candidate_urls_from_html(html: str) -> List[str]:
    """Collect likely ATS URLs from page markup [HTML] before broader fallback rules run."""

    targets: List[str] = []
    targets.extend(_STATIC_ATS_HOST_RE.findall(html))
    for match in _GREENHOUSE_TOKEN_RE.findall(html):
        targets.append(f"https://boards.greenhouse.io/{match}")
    return list(dict.fromkeys([str(item).strip() for item in targets if str(item).strip()]))


def _extract_og_url(html: str) -> str:
    """Read the canonical page URL [og:url] when metadata is the only place an ATS clue appears."""

    match = _OG_URL_RE.search(html)
    return str(match.group(1) or "").strip() if match else ""


def _json_ld_route(html: str) -> AtsRouteResult:
    """Scan structured page metadata [JSON-LD] for ATS URLs the normal page view [DOM] does not show."""

    for value in _json_ld_string_values(html):
        route = classify_ats_route(value)
        if route.matched:
            return replace(route, match_stage="static", match_reason=f"{route.ats_platform.casefold()}_json_ld")
    return AtsRouteResult()


def _json_ld_string_values(html: str) -> List[str]:
    """Pull string values out of JSON-LD blocks so route detection can inspect them."""

    values: List[str] = []
    for match in _JSON_LD_RE.findall(html):
        rendered = str(match or "").strip()
        if not rendered:
            continue
        try:
            payload = json.loads(rendered)
        except Exception:
            continue
        _flatten_json_strings(payload, values)
    return values


def _flatten_json_strings(payload: Any, values: List[str]) -> None:
    """Walk nested JSON data [tree] and collect every string so metadata scans stay schema-agnostic."""

    if isinstance(payload, str):
        values.append(payload)
        return
    if isinstance(payload, dict):
        for item in payload.values():
            _flatten_json_strings(item, values)
        return
    if isinstance(payload, list):
        for item in payload:
            _flatten_json_strings(item, values)


def _query_parameter_route(url: str, html: str) -> AtsRouteResult:
    """Recover ATS identity from URL query fields [parameters] when the hostname is too generic to help."""

    candidates = [str(url or ""), _extract_og_url(html)]
    apply_urls = _candidate_urls_from_html(html)
    candidates.extend(apply_urls[:5])
    for candidate in candidates:
        parsed = urlparse(str(candidate or ""))
        query = parse_qs(parsed.query)
        if query.get("lever-source"):
            slug = str(query.get("lever-source", [""])[0] or "").strip()
            return replace(_synthetic_route("Lever", slug, url=url), match_stage="static", match_reason="lever_query_param")
        if query.get("gh_src") or query.get("gh_jid"):
            return AtsRouteResult(
                ats_platform="Greenhouse",
                match_stage="static",
                strategy="browser",
                target_url=str(url or ""),
                detail_mode="browser_only",
                match_reason="greenhouse_query_param_hint",
                fallback_reason="greenhouse_board_token_unresolved",
            )
        if str(query.get("utm_source", [""])[0] or "").strip().casefold() == "workday":
            route = classify_ats_route(candidate)
            if route.matched:
                return replace(route, match_stage="static", match_reason="workday_query_param")
    return AtsRouteResult()


def _resolved_slug(
    route: AtsRouteResult,
    url: str,
    html: str,
    cached_hint: Dict[str, Any],
    network_events: Iterable[Dict[str, Any]],
) -> tuple[str, str]:
    """Choose the best board name [slug] and note where it came from [provenance] for telemetry and API routing."""

    if route.slug:
        return route.slug, "route"
    if route.ats_platform == "Workday" and route.tenant:
        return route.tenant, "route_tenant"
    cached_slug = str(cached_hint.get("slug") or "")
    if cached_slug:
        return cached_slug, str(cached_hint.get("slug_source") or "cache")
    og_url = _extract_og_url(html)
    if og_url:
        og_route = classify_ats_route(og_url)
        if og_route.slug:
            return og_route.slug, "og_url"
    if route.ats_platform == "Greenhouse":
        token_match = _GREENHOUSE_TOKEN_RE.search(html)
        if token_match:
            return str(token_match.group(1) or "").strip(), "greenhouse_board_token"
    for candidate in _candidate_urls_from_html(html):
        candidate_route = classify_ats_route(candidate)
        if candidate_route.slug:
            return candidate_route.slug, "embedded_url"
        if candidate_route.ats_platform == "Workday" and candidate_route.tenant:
            return candidate_route.tenant, "embedded_workday_hostname"
    for event in network_events:
        event_slug = _slug_from_provider_payload(str(event.get("response_excerpt") or ""))
        if event_slug:
            return event_slug, "network_payload"
    for pattern_platform, pattern in _REQ_PATTERNS.items():
        if route.ats_platform and route.ats_platform != pattern_platform:
            continue
        for value in _json_ld_string_values(html):
            tail = str(value or "").strip().split("/")[-1]
            if tail and pattern.match(tail):
                return tail, "requisition_id"
    parsed = urlparse(str(url or ""))
    hostname_root = parsed.netloc.split(".")[0] if parsed.netloc else ""
    if hostname_root and route.ats_platform == "Workday":
        return hostname_root, "hostname_root"
    return "", ""


def _resolved_workday_protocol(
    route: AtsRouteResult,
    html: str,
    network_events: Iterable[Dict[str, Any]],
    cached_hint: Dict[str, Any],
) -> str:
    """Figure out which Workday API style [protocol] is in use so later requests use the right shape."""

    cached_protocol = str(cached_hint.get("workday_protocol") or "")
    if cached_protocol:
        return cached_protocol
    if route.ats_platform != "Workday":
        return ""
    if _WORKDAY_V1_SEARCH_RE.search(str(route.api_url or "")):
        return "cxs_v1_search"
    if _WORKDAY_V1_SEARCH_RE.search(str(html or "")):
        return "cxs_v1_search"
    for event in network_events:
        if _WORKDAY_V1_SEARCH_RE.search(str(event.get("url") or "")):
            return "cxs_v1_search"
    if "/wday/cxs/" in str(route.api_url or ""):
        return "route_cxs_jobs"
    return ""


def _apply_slug_and_protocol(route: AtsRouteResult, slug: str, workday_protocol: str) -> AtsRouteResult:
    """Add recovered board-name and Workday-style hints [slug/protocol] back onto the chosen route."""

    if not route.matched:
        return route
    updated = route
    if slug and not updated.slug:
        updated = replace(updated, slug=slug)
    if updated.ats_platform == "Workday" and slug and not updated.tenant:
        updated = replace(updated, tenant=slug)
    if updated.ats_platform == "Workday" and workday_protocol == "cxs_v1_search" and updated.frontend_url:
        parsed = urlparse(updated.frontend_url)
        api_url = f"{parsed.scheme or 'https'}://{parsed.netloc}/wday/cxs/v1/search"
        updated = replace(updated, api_url=api_url)
    if updated.ats_platform != "Workday" and slug and not updated.api_url:
        updated = _synthetic_route(updated.ats_platform, slug, url=updated.target_url or updated.frontend_url or "")
    return updated


def _slug_from_provider_payload(excerpt: str) -> str:
    """Pull a likely reusable board or company name [slug] from provider data [payload] when no direct board URL is present."""

    lowered = str(excerpt or "")
    patterns = (
        r'"slug"\s*:\s*"([^"]+)"',
        r'"companySlug"\s*:\s*"([^"]+)"',
        r'"boardToken"\s*:\s*"([^"]+)"',
        r'"tenant"\s*:\s*"([^"]+)"',
        r'"source"\s*:\s*"([^"]+)"',
        r'"source_system"\s*:\s*"([^"]+)"',
    )
    for pattern in patterns:
        match = re.search(pattern, lowered, flags=re.IGNORECASE)
        if match:
            value = str(match.group(1) or "").strip()
            if value and value.casefold() not in {"workday", "lever", "greenhouse", "ashby"}:
                return value
    return ""


def _synthetic_route(platform: str, slug: str, *, url: str) -> AtsRouteResult:
    """Build a usable ATS route [synthetic route] when the platform and board name are known but a direct board URL is not."""

    rendered_slug = str(slug or "").strip()
    if not rendered_slug:
        return AtsRouteResult(target_url=str(url or ""))
    platform_key = str(platform or "").strip()
    if platform_key == "Lever":
        return AtsRouteResult(
            ats_platform="Lever",
            match_stage="static",
            strategy="api",
            target_url=f"https://jobs.lever.co/{rendered_slug}",
            slug=rendered_slug,
            api_url=f"https://api.lever.co/v0/postings/{rendered_slug}?mode=json",
            detail_mode="inline_firehose",
            match_reason="lever_slug_hint",
        )
    if platform_key == "Greenhouse":
        return AtsRouteResult(
            ats_platform="Greenhouse",
            match_stage="static",
            strategy="api",
            target_url=f"https://boards.greenhouse.io/{rendered_slug}",
            slug=rendered_slug,
            api_url=f"https://boards-api.greenhouse.io/v1/boards/{rendered_slug}/jobs?content=true",
            detail_mode="inline_firehose",
            match_reason="greenhouse_slug_hint",
        )
    if platform_key == "Ashby":
        return AtsRouteResult(
            ats_platform="Ashby",
            match_stage="static",
            strategy="api",
            target_url=f"https://jobs.ashbyhq.com/{rendered_slug}",
            slug=rendered_slug,
            api_url=f"https://api.ashbyhq.com/posting-api/job-board/{rendered_slug}",
            detail_mode="api_detail",
            detail_api_template=f"https://api.ashbyhq.com/posting-api/job-board/{rendered_slug}/job/{{job_id}}",
            match_reason="ashby_slug_hint",
        )
    if platform_key == "SmartRecruiters":
        return AtsRouteResult(
            ats_platform="SmartRecruiters",
            match_stage="static",
            strategy="api",
            target_url=f"https://careers.smartrecruiters.com/{rendered_slug}",
            slug=rendered_slug,
            api_url=f"https://api.smartrecruiters.com/v1/companies/{rendered_slug}/postings",
            detail_mode="api_detail",
            detail_api_template=f"https://api.smartrecruiters.com/v1/companies/{rendered_slug}/postings/{{job_id}}",
            match_reason="smartrecruiters_slug_hint",
        )
    if platform_key == "Workday":
        parsed = urlparse(str(url or ""))
        frontend_url = str(url or "")
        portal = ""
        if parsed.path:
            parts = [part for part in parsed.path.split("/") if part]
            portal = parts[1] if len(parts) > 1 and re.match(r"^[a-z]{2}(?:[-_][A-Z]{2})?$", parts[0]) else (parts[0] if parts else "")
        if parsed.netloc and portal:
            api_url = f"{parsed.scheme or 'https'}://{parsed.netloc}/wday/cxs/{rendered_slug}/{portal}/jobs"
            detail_api_template = (
                f"{parsed.scheme or 'https'}://{parsed.netloc}/wday/cxs/{rendered_slug}/{portal}/job/{{external_path}}"
            )
        else:
            api_url = ""
            detail_api_template = ""
        return AtsRouteResult(
            ats_platform="Workday",
            match_stage="static",
            strategy="workday_session_api" if api_url and frontend_url else "browser",
            target_url=frontend_url or str(url or ""),
            frontend_url=frontend_url,
            tenant=rendered_slug,
            portal=portal,
            api_url=api_url,
            detail_mode="workday_session_detail" if api_url else "browser_only",
            detail_api_template=detail_api_template,
            match_reason="workday_slug_hint",
        )
    return AtsRouteResult(target_url=str(url or ""))
