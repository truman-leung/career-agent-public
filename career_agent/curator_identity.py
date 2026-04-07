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
import unicodedata
from typing import Any, Dict, Iterable, List
from urllib.parse import urlparse


SOURCE_SLUG_ALIASES = {
    "linkedin": "linkedin",
    "companycareers": "companycareers",
    "greenhouse": "greenhouse",
    "lever": "lever",
    "workday": "workday",
    "ashby": "ashby",
    "bamboohr": "bamboohr",
    "smartrecruiters": "smartrecruiters",
}


def slugify_token(value: Any) -> str:
    """Turn free-form text into a stable machine-safe label [slug token] for IDs, filenames, and comparisons."""

    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _normalise_space(value: Any) -> str:
    """Clean repeated spacing [whitespace normalization] so matching is less sensitive to formatting noise."""

    return re.sub(r"\s+", " ", str(value or "")).strip()


def canonical_source_slug(value: Any) -> str:
    """Turn a human source name into the standard machine label [canonical slug] used in identity and storage."""

    slug = slugify_token(value)
    collapsed = slug.replace("-", "")
    return SOURCE_SLUG_ALIASES.get(collapsed, slug or "curator")


def canonical_source_label(value: Any) -> str:
    """Keep a readable source name [label] for logs and artifacts, with a safe fallback when it is empty."""

    text = _normalise_space(value)
    return text or "curator"


def normalized_job_url(value: Any) -> str | None:
    """Reduce a job URL to a comparison form [normalized URL] that ignores common tracking noise."""

    text = _normalise_space(value)
    if not text:
        return None
    parsed = urlparse(text)
    host = parsed.netloc.lower().replace("www.", "")
    path = parsed.path.rstrip("/")
    if not host and not path:
        return None
    return f"{host}{path}"


def canonical_external_id(value: Any, source_slug: str | None = None) -> str | None:
    """Clean an external job ID [canonical external ID] so provider prefixes do not create fake differences."""

    text = _normalise_space(value).strip("/")
    if not text:
        return None
    if source_slug:
        seen = set()
        current = text
        while "_" in current and current not in seen:
            seen.add(current)
            prefix, suffix = current.split("_", 1)
            if canonical_source_slug(prefix) != source_slug or not suffix:
                break
            current = suffix.strip("/")
        text = current
    return text or None


def posting_fingerprint(company: Any, title: Any, location: Any, posted_date: Any) -> str:
    """Build a last-resort job signature [fingerprint] from basic fields when no stronger ID exists."""

    payload = {
        "company": slugify_token(company),
        "title": slugify_token(title),
        "location": slugify_token(location),
        "posted_date": _normalise_space(posted_date),
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]


def identity_aliases(
    source_label: str,
    source_slug: str,
    external_id_raw: str | None,
    external_id_canonical: str | None,
) -> List[str]:
    """Create alternate keys [aliases] so old and new duplicate checks can still recognize the same job."""

    aliases = []
    for source_value in [source_label, source_slug]:
        for external_id in [external_id_raw, external_id_canonical]:
            if source_value and external_id:
                aliases.append(f"{source_value}_{external_id}")
    return sorted({alias for alias in aliases if alias})


def identity_key(
    source_slug: str,
    external_id_canonical: str | None,
    normalized_url: str | None,
    fallback_fingerprint: str,
) -> str:
    """Choose the strongest duplicate key [identity key], preferring ATS IDs over URLs and fallback fingerprints."""

    if external_id_canonical:
        return f"{source_slug}:{external_id_canonical}"
    if normalized_url:
        return f"url:{normalized_url}"
    return f"fingerprint:{fallback_fingerprint}"


def registry_key(
    source_slug: str,
    external_id_canonical: str | None,
    normalized_url: str | None,
    fallback_fingerprint: str,
) -> str:
    """Create the storage-safe key [registry key] used to save this job in the processed-job registry."""

    if external_id_canonical:
        return f"{source_slug}_{external_id_canonical}"
    if normalized_url:
        return f"url_{hashlib.sha256(normalized_url.encode('utf-8')).hexdigest()[:16]}"
    return f"fingerprint_{fallback_fingerprint}"


def build_identity(
    *,
    source: Any,
    external_id: Any,
    job_url: Any,
    company: Any,
    title: Any,
    location: Any,
    posted_date: Any,
) -> Dict[str, Any]:
    """Build the full duplicate-check bundle [identity bundle] shared by early skips and final persistence."""

    source_label = canonical_source_label(source)
    source_slug = canonical_source_slug(source_label)
    external_id_raw = _normalise_space(external_id) or None
    external_id_canonical = canonical_external_id(external_id_raw, source_slug)
    normalized_url = normalized_job_url(job_url)
    fingerprint = posting_fingerprint(company, title, location, posted_date)
    return {
        "source_label": source_label,
        "source_slug": source_slug,
        "external_id_raw": external_id_raw,
        "external_id_canonical": external_id_canonical,
        "normalized_job_url": normalized_url,
        "posting_fingerprint": fingerprint,
        "identity_key": identity_key(source_slug, external_id_canonical, normalized_url, fingerprint),
        "registry_key": registry_key(source_slug, external_id_canonical, normalized_url, fingerprint),
        "alias_keys": identity_aliases(source_label, source_slug, external_id_raw, external_id_canonical),
    }


def canonical_filename_stem(
    run_date: str,
    company: Any,
    title: Any,
    source_slug: str,
    external_id_canonical: str | None,
    fallback_fingerprint: str,
) -> str:
    """Build a readable, stable artifact filename stem [canonical stem] for this job."""

    company_slug = slugify_token(company) or "company"
    title_slug = slugify_token(title) or "role"
    identifier = slugify_token(external_id_canonical) or fallback_fingerprint
    return f"{run_date}_{company_slug}_{title_slug}__{source_slug}-{identifier}"


def identical_job_signature(left: Dict[str, Any], right: Dict[str, Any]) -> bool:
    """Check whether two jobs really look like the same role [signature match] when an ID is reused."""

    checks = [
        slugify_token(left.get("company")) == slugify_token(right.get("company")),
        slugify_token(left.get("title")) == slugify_token(right.get("title")),
    ]
    return all(checks)


def any_identity_match(candidate_aliases: Iterable[str], fresh_keys: Iterable[str]) -> bool:
    """Tell the freshness check whether any known alias [identity alias] was already seen in this run."""

    fresh = set(fresh_keys)
    return any(alias in fresh for alias in candidate_aliases)
