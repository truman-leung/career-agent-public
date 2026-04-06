from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

from .ats_router import AtsRouteResult
from .config import resolve_path
from .contracts import utc_now_iso


_ATS_HINT_CACHE_LOCK = threading.Lock()
_ATS_HINT_CACHE_MAX_ENTRIES = 200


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
        return {"entries": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"entries": {}}
    entries = payload.get("entries")
    if not isinstance(entries, dict):
        return {"entries": {}}
    return {"entries": {str(key): dict(value or {}) for key, value in entries.items()}}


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
        return {"written": False, "conflict": False, "entry": {}}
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
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"written": True, "conflict": conflict, "entry": entry}
