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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Tuple

from .curator_identity import any_identity_match, build_identity, identical_job_signature


def _deep_copy(value: Any) -> Any:
    """Clone a small JSON-like value [deep copy] so registry merges do not mutate caller state."""

    return json.loads(json.dumps(value))


def _parse_datetime(value: Any) -> datetime | None:
    """Parse saved timestamps [datetime parsing] defensively because older artifacts are not perfectly consistent."""

    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _latest_timestamp(left: Any, right: Any) -> Any:
    """Keep the newest usable timestamp [latest timestamp] while tolerating empty or malformed older values."""

    left_ts = _parse_datetime(left)
    right_ts = _parse_datetime(right)
    if not left_ts:
        return right
    if not right_ts:
        return left
    return left if left_ts >= right_ts else right


def registry_hash(registry: Dict[str, Any]) -> str:
    """Hash the normalized registry [registry fingerprint] so manifests can notice identity-state drift."""

    payload = json.dumps(registry, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_registry(path: Path) -> Dict[str, Any]:
    """Load the processed-job registry [registry] defensively so one bad file does not break duplicate protection."""

    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    return normalize_registry(payload)


def save_registry(path: Path, registry: Dict[str, Any]) -> None:
    """Save the registry [registry file] in a readable format for operators and debugging."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")


def normalize_registry(registry: Dict[str, Any]) -> Dict[str, Any]:
    """Upgrade older registry entries [legacy entries] into the current identity-rich format."""

    normalized: Dict[str, Any] = {}
    for raw_key, raw_entry in registry.items():
        if not isinstance(raw_entry, dict):
            continue
        source = raw_entry.get("source") or raw_entry.get("source_slug") or str(raw_key).split("_", 1)[0]
        external_id = raw_entry.get("external_id_canonical") or raw_entry.get("external_id_raw")
        if external_id is None and "_" in str(raw_key):
            external_id = str(raw_key).split("_", 1)[1]
        identity = build_identity(
            source=source,
            external_id=external_id,
            job_url=raw_entry.get("normalized_job_url") or raw_entry.get("job_url"),
            company=raw_entry.get("company"),
            title=raw_entry.get("title"),
            location=raw_entry.get("location"),
            posted_date=raw_entry.get("posted_date"),
        )
        entry = {
            "internal_id": raw_entry.get("internal_id"),
            "company": raw_entry.get("company", "Unknown"),
            "title": raw_entry.get("title", "Unknown"),
            "source": identity["source_label"],
            "source_slug": identity["source_slug"],
            "external_id_raw": raw_entry.get("external_id_raw") or identity["external_id_raw"],
            "external_id_canonical": raw_entry.get("external_id_canonical") or identity["external_id_canonical"],
            "normalized_job_url": raw_entry.get("normalized_job_url") or identity["normalized_job_url"],
            "identity_key": raw_entry.get("identity_key") or identity["identity_key"],
            "identity_aliases": sorted(
                {
                    *list(raw_entry.get("identity_aliases", [])),
                    identity["identity_key"],
                }
            ),
            "alias_keys": sorted(
                {
                    str(raw_key),
                    *identity["alias_keys"],
                    *list(raw_entry.get("alias_keys", [])),
                }
            ),
            "first_seen": raw_entry.get("first_seen"),
            "last_seen": raw_entry.get("last_seen"),
            "posted_date": raw_entry.get("posted_date"),
            "latest_source_path": raw_entry.get("latest_source_path"),
            "file_paths": sorted(set(raw_entry.get("file_paths", []))),
            "latest_decision": raw_entry.get("latest_decision"),
        }
        target_key = identity["registry_key"]
        normalized[target_key] = _merge_entries(normalized.get(target_key), entry)
    return normalized


def _merge_entries(existing: Dict[str, Any] | None, incoming: Dict[str, Any]) -> Dict[str, Any]:
    """Merge repeated sightings [entry merge] so the registry keeps stable identity plus the newest provenance."""

    if not existing:
        return _deep_copy(incoming)
    merged = _deep_copy(existing)
    merged["internal_id"] = merged.get("internal_id") or incoming.get("internal_id")
    merged["company"] = incoming.get("company") or merged.get("company")
    merged["title"] = incoming.get("title") or merged.get("title")
    merged["source"] = incoming.get("source") or merged.get("source")
    merged["source_slug"] = incoming.get("source_slug") or merged.get("source_slug")
    merged["external_id_raw"] = merged.get("external_id_raw") or incoming.get("external_id_raw")
    merged["external_id_canonical"] = merged.get("external_id_canonical") or incoming.get("external_id_canonical")
    merged["normalized_job_url"] = merged.get("normalized_job_url") or incoming.get("normalized_job_url")
    merged["identity_key"] = merged.get("identity_key") or incoming.get("identity_key")
    merged["identity_aliases"] = sorted(set(merged.get("identity_aliases", [])) | set(incoming.get("identity_aliases", [])))
    merged["alias_keys"] = sorted(set(merged.get("alias_keys", [])) | set(incoming.get("alias_keys", [])))
    merged["first_seen"] = merged.get("first_seen") or incoming.get("first_seen")
    merged["last_seen"] = _latest_timestamp(merged.get("last_seen"), incoming.get("last_seen"))
    merged["posted_date"] = _latest_timestamp(merged.get("posted_date"), incoming.get("posted_date"))
    merged["latest_source_path"] = incoming.get("latest_source_path") or merged.get("latest_source_path")
    merged["file_paths"] = sorted(set(merged.get("file_paths", [])) | set(incoming.get("file_paths", [])))
    merged["latest_decision"] = incoming.get("latest_decision") or merged.get("latest_decision")
    return merged


def build_registry_indexes(registry: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """Build lookup tables [indexes] once so duplicate checks stay cheap during packet processing."""

    aliases: Dict[str, str] = {}
    identity_keys: Dict[str, str] = {}
    urls: Dict[str, str] = {}
    for primary_key, entry in registry.items():
        aliases[primary_key] = primary_key
        for alias in entry.get("alias_keys", []):
            aliases[str(alias)] = primary_key
        for alias in entry.get("identity_aliases", []):
            identity_keys[str(alias)] = primary_key
        if entry.get("normalized_job_url"):
            urls[str(entry["normalized_job_url"])] = primary_key
    return {
        "aliases": aliases,
        "identity_keys": identity_keys,
        "urls": urls,
    }


def candidate_from_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Turn mixed job payload shapes [candidate payload] into the identity fields the registry expects."""

    if "job_details" in payload:
        metadata = payload.get("metadata", {})
        job = payload.get("job_details", {})
    else:
        metadata = payload.get("metadata", {})
        job = payload
    return {
        "source": metadata.get("source", payload.get("source", "curator")),
        "external_id": job.get("external_id", payload.get("external_id")),
        "job_url": job.get("job_url", payload.get("job_url", payload.get("url"))),
        "company": job.get("company", payload.get("company")),
        "title": job.get("title", payload.get("title")),
        "location": job.get("location", payload.get("location")),
        "posted_date": job.get("posted_date", payload.get("posted_date", payload.get("posted"))),
    }


def lookup_registry(candidate: Dict[str, Any], registry: Dict[str, Any]) -> Tuple[str | None, Dict[str, Any] | None, Dict[str, Any]]:
    """Look up a job candidate [registry lookup] by aliases, strong IDs, and normalized URLs."""

    identity = build_identity(
        source=candidate.get("source"),
        external_id=candidate.get("external_id"),
        job_url=candidate.get("job_url"),
        company=candidate.get("company"),
        title=candidate.get("title"),
        location=candidate.get("location"),
        posted_date=candidate.get("posted_date"),
    )
    indexes = build_registry_indexes(registry)
    for alias in [identity["registry_key"], *identity["alias_keys"]]:
        primary = indexes["aliases"].get(alias)
        if primary:
            return primary, registry.get(primary), identity
    primary = indexes["identity_keys"].get(identity["identity_key"])
    if primary:
        return primary, registry.get(primary), identity
    if identity.get("normalized_job_url"):
        primary = indexes["urls"].get(identity["normalized_job_url"])
        if primary:
            return primary, registry.get(primary), identity
    return None, None, identity


def is_repost(existing_entry: Dict[str, Any], candidate: Dict[str, Any]) -> bool:
    """Detect when a newer posting [repost] should be allowed through even if it reuses the same identity."""

    existing_posted = _parse_datetime(existing_entry.get("posted_date"))
    candidate_posted = _parse_datetime(candidate.get("posted_date"))
    if not existing_posted or not candidate_posted:
        return False
    return candidate_posted > existing_posted + timedelta(days=3)


def has_identity_collision(existing_entry: Dict[str, Any], candidate: Dict[str, Any]) -> bool:
    """Flag suspicious ID reuse [identity collision] so Curator captures instead of silently skipping."""

    return not identical_job_signature(existing_entry, candidate)


def precheck_candidate(candidate: Dict[str, Any], registry: Dict[str, Any], fresh_keys: Iterable[str]) -> Dict[str, Any]:
    """Make the early duplicate and freshness decision [precheck] before expensive capture work begins."""

    primary_key, existing, identity = lookup_registry(candidate, registry)
    aliases = [identity["registry_key"], *identity["alias_keys"]]
    if any_identity_match(aliases, fresh_keys):
        return {
            "decision": "freshness_skip",
            "status": "skip",
            "matched_key": primary_key or identity["registry_key"],
            "identity": identity,
        }
    if existing:
        if has_identity_collision(existing, candidate):
            return {
                "decision": "capture",
                "status": "capture",
                "matched_key": primary_key,
                "identity": identity,
                "warning": "identity_collision",
            }
        if is_repost(existing, candidate):
            return {
                "decision": "repost",
                "status": "capture",
                "matched_key": primary_key,
                "identity": identity,
            }
        return {
            "decision": "duplicate_skip",
            "status": "skip",
            "matched_key": primary_key,
            "identity": identity,
        }
    return {
        "decision": "new",
        "status": "capture",
        "matched_key": None,
        "identity": identity,
    }


def upsert_registry_entry(
    registry: Dict[str, Any],
    identity: Dict[str, Any],
    *,
    internal_id: str | None,
    company: str,
    title: str,
    location: str | None,
    posted_date: str | None,
    persisted_at: str,
    source_path: str,
    decision: str,
) -> Dict[str, Any]:
    """Write one job sighting [upsert] back into the canonical registry entry."""

    alias_keys = list(identity.get("alias_keys") or identity.get("identity_aliases") or [])
    primary_key, existing, _ = lookup_registry(
        {
            "source": identity.get("source_label") or identity.get("source_slug"),
            "external_id": identity.get("external_id_canonical") or identity.get("external_id_raw"),
            "job_url": identity.get("normalized_job_url"),
            "company": company,
            "title": title,
            "location": location,
            "posted_date": posted_date,
        },
        registry,
    )
    target_key = identity["registry_key"]
    target = _merge_entries(
        existing,
        {
            "internal_id": internal_id,
            "company": company,
            "title": title,
            "source": identity.get("source_label") or identity.get("source_slug"),
            "source_slug": identity["source_slug"],
            "external_id_raw": identity.get("external_id_raw"),
            "external_id_canonical": identity.get("external_id_canonical"),
            "normalized_job_url": identity.get("normalized_job_url"),
            "identity_key": identity.get("identity_key"),
            "identity_aliases": [identity.get("identity_key")],
            "alias_keys": [target_key, *alias_keys],
            "first_seen": existing.get("first_seen") if existing else persisted_at,
            "last_seen": persisted_at,
            "posted_date": posted_date,
            "latest_source_path": source_path,
            "file_paths": [source_path],
            "latest_decision": decision,
            "location": location,
        },
    )
    if primary_key and primary_key != target_key:
        registry.pop(primary_key, None)
    registry[target_key] = target
    return target
