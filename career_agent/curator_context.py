from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List
from urllib.parse import quote_plus

from .career_logic import load_profile_career_logic
from .contracts import utc_now_iso
from .curator_identity import slugify_token
from .curator_registry import load_registry, registry_hash
from .profiles import apply_profile_run_metadata, resolve_profile_output_dir, resolve_profile_output_file


def curator_context_path(staging_dir: Path, run_date: str) -> Path:
    return staging_dir / f"{run_date}_curator_context.json"


def _load_fresh_keys(path: Path) -> List[str]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return [str(item) for item in payload if isinstance(item, str)]


def _hash_json(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _packet_instructions(packet_type: str, ats_platform: str | None = None) -> str:
    if packet_type == "manual_url":
        return "Open only this target URL, extract one matching job, run precheck before detail capture when possible, then persist via the Python helper."
    if packet_type == "linkedin_query":
        return "Run only this LinkedIn query slice. Precheck listing-card metadata before opening detail pages, and persist full JDs only through the Python helper."
    if ats_platform:
        return f"Open only this career page packet ({ats_platform}). Keep navigation local to the target page or ATS flow, precheck candidates before detail capture, and persist via the Python helper."
    return "Open only this assigned source packet, precheck candidates before detail capture, and persist via the Python helper."


def _profile_scope_payload(config: Dict[str, Any], run_date: str, profile: Dict[str, Any]) -> Dict[str, Any]:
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
) -> Dict[str, Any]:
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
    run_id = str(uuid.uuid4())

    if mode == "manual" and url:
        packet_id = f"manual-{slugify_token(url)[:24] or 'target'}"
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
                    packet_id = f"career-{tier_name.lower()}-{slugify_token(company) or 'company'}"
                    source_packets.append(
                        {
                            "packet_id": packet_id,
                            "packet_type": "career_page",
                            "tier": tier_name,
                            "company": company,
                            "target_url": row.get("Career Page URL", ""),
                            "ats_platform": row.get("ATS Platform", "Unknown"),
                            "priority": priority,
                            "instructions": _packet_instructions("career_page", row.get("ATS Platform")),
                        }
                    )
        if sources in {"all", "linkedin"}:
            recency = {"day": "r86400", "week": "r604800", "month": "r2592000"}.get(timeframe, "r86400")
            seniority = search_matrix.get("Seniority", ["4"])[0]
            job_type = ",".join(search_matrix.get("JobType", ["F", "C"]))
            for keyword in search_matrix.get("Keywords", []):
                for location in search_matrix.get("Locations", []):
                    packet_id = f"linkedin-{slugify_token(keyword)}-{slugify_token(location)}"
                    query_url = (
                        "https://www.linkedin.com/jobs/search/"
                        f"?keywords={quote_plus(keyword)}&location={quote_plus(location)}"
                        f"&f_TPR={recency}&f_E={seniority}&f_JT={quote_plus(job_type)}"
                    )
                    source_packets.append(
                        {
                            "packet_id": packet_id,
                            "packet_type": "linkedin_query",
                            "source": "LinkedIn",
                            "query": keyword,
                            "location": location,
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
                "Do not read root-level Context/ files or non-profile data/staging artifacts during this run.",
                "If stale candidate materials appear to conflict with the current packet, trust the generated curator context bundle only.",
            ],
        },
    }
    return apply_profile_run_metadata(payload, config)


def write_curator_context(path: Path, payload: Dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
