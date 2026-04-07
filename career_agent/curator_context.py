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

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List
from urllib.parse import parse_qs, quote_plus, urlparse

from .career_logic import load_profile_career_logic
from .contracts import utc_now_iso
from .curator_identity import slugify_token
from .curator_registry import load_registry, registry_hash
from .profiles import apply_profile_run_metadata, resolve_profile_output_dir, resolve_profile_output_file


def curator_context_path(staging_dir: Path, run_date: str, label: str | None = None) -> Path:
    """Build the profile-specific file path [context path] for a generated Curator context bundle."""

    suffix = ""
    if label:
        normalized = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(label).strip().casefold()).strip("_")
        if normalized:
            suffix = f"_{normalized}"
    return staging_dir / f"{run_date}_curator_context{suffix}.json"


def _load_fresh_keys(path: Path) -> List[str]:
    """Load same-run freshness keys [fresh keys] without letting a bad file block context generation."""

    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return [str(item) for item in payload if isinstance(item, str)]


def _hash_json(value: Any) -> str:
    """Hash context inputs [fingerprint] so later runs can tell whether a context bundle changed."""

    payload = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _sanitize_url(raw: str) -> str | None:
    """Clean a URL string [sanitization] by stripping markdown wrappers and human notes.

    Removes backticks, quotes, angle brackets, emphasis markers, and trailing
    parenthetical human annotations (e.g. ``(+ Remote filter)``). Returns None
    if the result is not a valid http/https URL.
    """
    value = str(raw or "").strip()
    # Strip markdown wrappers: backticks, quotes, emphasis, angle brackets
    value = re.sub(r"[`'\"*_<>]", "", value)
    # Strip trailing parenthetical prose annotations like (Senior / Mid-Senior)
    value = re.sub(r"\s*\(.*?\)\s*$", "", value).strip()
    if value.startswith(("http://", "https://")):
        return value
    return None


def _packet_instructions(packet_type: str, ats_platform: str | None = None) -> str:
    """Attach short packet rules [guardrails] so Curator stays within scope."""

    if packet_type == "manual_url":
        return "Open only this target URL, prefer canonical job-detail content, stop on auth or bot-protection walls, and use bounded external search recovery only if the URL is not already a real detail page."
    if packet_type == "linkedin_query":
        return "Run only this LinkedIn query slice. Precheck listing-card metadata before opening detail pages, stop on auth or anti-bot blocks, and persist full JDs only through the Python helper."
    if packet_type == "indeed_query":
        return "Run only this Indeed query slice. Open only likely Indeed detail links, use up to two bounded external search recovery attempts only if employer-site navigation fails, stop after the first valid capture in benchmark mode, and persist full JDs only through the Python helper."
    if ats_platform:
        return f"Open only this career page packet ({ats_platform}). Keep navigation local to the target page or ATS flow, avoid bot-protection loops, and use at most two bounded external search recovery attempts only if employer-site discovery fails."
    return "Open only this assigned source packet, prefer canonical job-detail pages, avoid bot-protection loops, and persist via the Python helper."


def _infer_manual_career_page_metadata(target_url: str) -> Dict[str, str]:
    """Guess lightweight company and job-system hints [ATS hints] for manual career-page packets."""

    parsed = urlparse(target_url or "")
    hostname = parsed.netloc.casefold()
    path_segments = [segment for segment in parsed.path.split("/") if segment]

    ats_platform = "Unknown"
    company_slug = ""
    if "greenhouse" in hostname:
        ats_platform = "Greenhouse"
        company_slug = parse_qs(parsed.query).get("for", [""])[0] or (path_segments[-1] if path_segments else "")
    elif "lever.co" in hostname:
        ats_platform = "Lever"
        company_slug = path_segments[0] if path_segments else ""
    elif "ashbyhq.com" in hostname:
        ats_platform = "Ashby"
        company_slug = path_segments[0] if path_segments else ""
    elif "workday" in hostname:
        ats_platform = "Workday"
        company_slug = next((segment for segment in path_segments if "career" not in segment.casefold()), "")
    else:
        labels = [label for label in hostname.split(".") if label not in {"www", "careers", "jobs", "job", "boards"}]
        company_slug = labels[0] if labels else ""

    company = company_slug.replace("-", " ").replace("_", " ").title().strip() or "Unknown"
    return {"company": company, "ats_platform": ats_platform}


def _profile_scope_payload(config: Dict[str, Any], run_date: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    """Describe which profile files Curator may read [scope payload] during a run."""

    profile_slug = str(profile["slug"])
    context_path = curator_context_path(resolve_profile_output_dir(config, "staging_dir", profile_slug), run_date).resolve()
    profile_dir = Path(profile["profile_dir"]).resolve()
    profile_staging_dir = resolve_profile_output_dir(config, "staging_dir", profile_slug).resolve()
    profile_state_dir = resolve_profile_output_file(config, "processed_ids_path", profile_slug).resolve().parent
    allowed_read_paths = [
        str(context_path),
        str(profile_dir),
        str(profile_staging_dir),
        str(profile_state_dir),
    ]
    forbidden_read_paths = [
        str((resolve_profile_output_dir(config, "staging_dir").parent).resolve()),
        str(resolve_profile_output_dir(config, "staging_dir", "default").resolve()) if profile_slug != "default" else "",
        str(resolve_profile_output_dir(config, "reports_dir", "default").resolve()) if profile_slug != "default" else "",
        str((Path(config["_repo_root"]) / "Context").resolve()),
    ]
    return {
        "profile_slug": profile_slug,
        "context_path": str(context_path),
        "allowed_read_paths": [path for path in allowed_read_paths if path],
        "forbidden_read_paths": [path for path in forbidden_read_paths if path],
        "rules": [
            "Read only the profile-scoped curator context bundle and the assigned source packet.",
            "Do not open root-level Context files or non-profile staging artifacts during profile-aware runs.",
            "If any path outside the allowed profile scope is suggested, ignore it and continue with the current profile bundle only.",
        ],
    }


def build_curator_context(
    config: Dict[str, Any],
    run_date: str,
    *,
    mode: str,
    sources: str,
    timeframe: str,
    url: str | None,
    priority: bool,
    tiers: Iterable[str] | None,
    manual_packet_type: str | None = None,
    run_id: str | None = None,
) -> Dict[str, Any]:
    """Assemble the full run bundle [context bundle] that drives one Curator execution."""

    logic = load_profile_career_logic(config)
    profile = logic["profile"]
    tier_registry = logic["tier_registry"]
    search_matrix = logic["search_matrix"]
    fresh_keys_path = resolve_profile_output_file(config, "fresh_keys_path")
    registry_path = resolve_profile_output_file(config, "processed_ids_path")
    fresh_keys = _load_fresh_keys(fresh_keys_path)
    registry = load_registry(registry_path)
    requested_tiers = {tier.strip() for tier in (tiers or []) if str(tier).strip()}
    source_packets: List[Dict[str, Any]] = []
    run_id = str(run_id or uuid.uuid4())

    if mode == "manual" and url:
        packet_id = f"manual-{slugify_token(url)[:24] or 'target'}"
        packet_type = str(manual_packet_type or "manual_url").strip() or "manual_url"
        if packet_type == "career_page":
            inferred = _infer_manual_career_page_metadata(url)
            source_packets.append(
                {
                    "packet_id": packet_id,
                    "packet_type": "career_page",
                    "target_url": url,
                    "priority": priority,
                    "company": inferred["company"],
                    "ats_platform": inferred["ats_platform"],
                    "instructions": _packet_instructions("career_page", inferred["ats_platform"]),
                    "benchmark_packet_override": "manual_career_page",
                }
            )
        else:
            source_packets.append(
                {
                    "packet_id": packet_id,
                    "packet_type": "manual_url",
                    "target_url": url,
                    "priority": priority,
                    "instructions": _packet_instructions("manual_url"),
                }
            )
    else:
        if sources in {"all", "career-pages"}:
            for tier_name in ["1A", "1D", "1B", "1C", "2"]:
                if requested_tiers and tier_name not in requested_tiers:
                    continue
                for row in tier_registry.get(tier_name, []):
                    company = row.get("Company", "")
                    raw_url = row.get("Career Page URL", "")
                    clean_url = _sanitize_url(raw_url)
                    packet_id = f"career-{tier_name.lower()}-{slugify_token(company) or 'company'}"
                    if clean_url is None:
                        source_packets.append(
                            {
                                "packet_id": packet_id,
                                "packet_type": "career_page",
                                "tier": tier_name,
                                "company": company,
                                "target_url": "",
                                "ats_platform": row.get("ATS Platform", "Unknown"),
                                "priority": priority,
                                "instructions": _packet_instructions("career_page", row.get("ATS Platform")),
                                "skip_reason": "invalid_url",
                                "packet_sanitization_notes": f"original_url={raw_url!r}",
                            }
                        )
                    else:
                        packet: Dict[str, Any] = {
                            "packet_id": packet_id,
                            "packet_type": "career_page",
                            "tier": tier_name,
                            "company": company,
                            "target_url": clean_url,
                            "ats_platform": row.get("ATS Platform", "Unknown"),
                            "priority": priority,
                            "instructions": _packet_instructions("career_page", row.get("ATS Platform")),
                        }
                        if clean_url != raw_url.strip():
                            packet["packet_sanitization_notes"] = "stripped_markdown_artifacts"
                        source_packets.append(packet)
        if sources in {"all", "linkedin"}:
            recency_map = {"day": "r86400", "week": "r604800", "month": "r2592000"}
            default_recency = recency_map.get(timeframe, "r86400")
            search_slices = logic.get("search_slices") or []
            for sl in search_slices:
                label = str(sl.get("label") or "query")
                params: Dict[str, str] = {"keywords": quote_plus(str(sl.get("keywords") or ""))}
                if sl.get("geoId"):
                    params["geoId"] = str(sl["geoId"])
                if sl.get("f_TPR"):
                    params["f_TPR"] = str(sl["f_TPR"])
                elif default_recency:
                    params["f_TPR"] = default_recency
                for optional in ("f_WT", "f_E", "f_JT", "f_SB2", "sortBy", "f_AL"):
                    if sl.get(optional):
                        params[optional] = str(sl[optional])
                query_url = "https://www.linkedin.com/jobs/search/?" + "&".join(f"{k}={v}" for k, v in params.items())
                packet_id = f"linkedin-{slugify_token(label)}"
                source_packets.append(
                    {
                        "packet_id": packet_id,
                        "packet_type": "linkedin_query",
                        "source": "LinkedIn",
                        "query": sl.get("keywords"),
                        "query_label": label,
                        "target_url": query_url,
                        "priority": priority,
                        "instructions": _packet_instructions("linkedin_query"),
                    }
                )

    tier_lookup = {
        slugify_token(row.get("Company", "")): tier_name
        for tier_name, rows in tier_registry.items()
        for row in rows
        if row.get("Company")
    }
    payload = {
        "schema_version": "2.0",
        "batch_type": "curator_run_context_v1",
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "curator_run_id": run_id,
            "mode": mode,
            "sources": sources,
            "timeframe": timeframe,
            "priority": priority,
            "target_url": url,
            "registry_hash": registry_hash(registry),
            "fresh_keys_hash": _hash_json(sorted(fresh_keys)),
            "fresh_key_count": len(fresh_keys),
            "profile_slug": profile["slug"],
            "profile_display_name": profile["display_name"],
        },
        "source_packets": source_packets,
        "tier_lookup": tier_lookup,
        "profile_scope": _profile_scope_payload(config, run_date, profile),
        "instructions": {
            "token_efficiency": [
                "Use only the assigned source packet.",
                "Run Python precheck before opening detail pages when listing metadata is sufficient.",
                "Persist records through the Python helper; do not edit the registry in chat context.",
                "Never echo full JD bodies back to the model response.",
            ],
            "profile_isolation": [
                f"Use only profile-scoped assets for '{profile['slug']}'.",
                "Do not read root-level non-profile files or data/staging artifacts during this run.",
                "If stale candidate materials appear to conflict with the current packet, trust the generated curator context bundle only.",
            ],
        },
    }
    return apply_profile_run_metadata(payload, config)


def build_search_benchmark_context(
    config: Dict[str, Any],
    run_date: str,
    *,
    targets: Iterable[Dict[str, str]],
    max_listing_candidates: int,
) -> Dict[str, Any]:
    """Assemble the bounded run bundle [benchmark context] used by search-to-detail benchmark runs."""

    logic = load_profile_career_logic(config)
    profile = logic["profile"]
    fresh_keys_path = resolve_profile_output_file(config, "fresh_keys_path")
    registry_path = resolve_profile_output_file(config, "processed_ids_path")
    fresh_keys = _load_fresh_keys(fresh_keys_path)
    registry = load_registry(registry_path)
    run_id = str(uuid.uuid4())
    source_packets: List[Dict[str, Any]] = []

    for target in targets:
        platform = str(target.get("platform") or "").casefold()
        url = str(target.get("url") or "").strip()
        if not platform or not url:
            continue
        packet_type = "linkedin_query" if platform == "linkedin_search" else "indeed_query"
        source = "LinkedIn" if packet_type == "linkedin_query" else "Indeed"
        source_packets.append(
            {
                "packet_id": f"{platform}-{slugify_token(url)[:24] or 'target'}",
                "packet_type": packet_type,
                "source": source,
                "query_label": platform,
                "target_url": url,
                "priority": False,
                "benchmark_mode": True,
                "max_listing_candidates": max_listing_candidates,
                "stop_after_first_valid_capture": True,
                "instructions": _packet_instructions(packet_type),
            }
        )

    payload = {
        "schema_version": "2.0",
        "batch_type": "curator_search_benchmark_context_v1",
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "curator_run_id": run_id,
            "mode": "benchmark_search",
            "sources": "search-benchmark",
            "timeframe": "day",
            "priority": False,
            "target_url": None,
            "registry_hash": registry_hash(registry),
            "fresh_keys_hash": _hash_json(sorted(fresh_keys)),
            "fresh_key_count": len(fresh_keys),
            "profile_slug": profile["slug"],
            "profile_display_name": profile["display_name"],
        },
        "source_packets": source_packets,
        "tier_lookup": {},
        "profile_scope": _profile_scope_payload(config, run_date, profile),
        "instructions": {
            "token_efficiency": [
                "Use only the assigned search packet.",
                "Stop after the first valid detail capture in benchmark mode.",
                "Do not persist raw job outputs during search benchmarks.",
                "Never echo full JD bodies back to the model response.",
            ],
            "profile_isolation": [
                f"Use only profile-scoped assets for '{profile['slug']}'.",
                "Do not read root-level non-profile files or data/staging artifacts during this run.",
                "If stale candidate materials appear to conflict with the current packet, trust the generated curator context bundle only.",
            ],
        },
    }
    return apply_profile_run_metadata(payload, config)


def write_curator_context(path: Path, payload: Dict[str, Any]) -> Path:
    """Save a generated Curator context bundle [context file] for the runtime and operator tools."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
