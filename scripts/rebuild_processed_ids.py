#!/usr/bin/env python3
"""Rebuild processed_ids.json from per-job JD files."""

import json
from pathlib import Path

from career_agent.curator_identity import build_identity
from career_agent.curator_registry import normalize_registry, save_registry


BASE_DIR = Path(__file__).resolve().parent.parent
JDS_DIR = BASE_DIR / "data" / "raw" / "jds"
REGISTRY_PATH = BASE_DIR / "data" / "processed_ids.json"


def derive_entry(payload: dict, file_path: Path) -> tuple[str, dict]:
    if "job_details" in payload:
        metadata = payload.get("metadata", {})
        job = payload.get("job_details", {})
        source = metadata.get("source", "curator")
    else:
        metadata = payload.get("metadata", {})
        job = payload
        source = payload.get("source", "curator")

    identity = build_identity(
        source=source,
        external_id=job.get("external_id"),
        job_url=job.get("job_url", payload.get("job_url", payload.get("url", ""))),
        company=job.get("company"),
        title=job.get("title"),
        location=job.get("location"),
        posted_date=job.get("posted_date", payload.get("posted")),
    )
    seen_at = metadata.get("ingested_at") or file_path.stat().st_mtime
    if isinstance(seen_at, (int, float)):
        from datetime import datetime, timezone

        seen_at = datetime.fromtimestamp(seen_at, timezone.utc).isoformat()
    return identity["registry_key"], {
        "internal_id": job.get("id") or job.get("external_id") or file_path.stem,
        "company": job.get("company", "Unknown"),
        "title": job.get("title", "Unknown"),
        "source": identity["source_label"],
        "source_slug": identity["source_slug"],
        "external_id_raw": identity["external_id_raw"],
        "external_id_canonical": identity["external_id_canonical"],
        "normalized_job_url": identity["normalized_job_url"],
        "identity_key": identity["identity_key"],
        "identity_aliases": [identity["identity_key"]],
        "alias_keys": sorted(set(identity["alias_keys"] + [identity["registry_key"]])),
        "first_seen": seen_at,
        "last_seen": seen_at,
        "posted_date": job.get("posted_date", payload.get("posted")),
        "latest_source_path": str(file_path),
        "file_paths": [str(file_path)],
    }


def main() -> int:
    registry = {}
    for jd_file in sorted(JDS_DIR.glob("*.json")):
        payload = json.loads(jd_file.read_text(encoding="utf-8"))
        key, entry = derive_entry(payload, jd_file)
        registry[key] = entry

    normalized = normalize_registry(registry)
    save_registry(REGISTRY_PATH, normalized)
    print(f"Rebuilt {len(normalized)} processed_ids entries at {REGISTRY_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
