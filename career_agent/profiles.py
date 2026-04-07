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

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict

from .config import resolve_path


PROFILE_AWARE_DIR_KEYS = {
    "filtered_dir",
    "reports_dir",
    "staging_dir",
    "contracts_dir",
    "quarantine_dir",
    "manifests_dir",
    "logs_dir",
}
PROFILE_AWARE_FILE_KEYS = {
    "processed_ids_path",
    "fresh_keys_path",
}
DEFAULT_PROFILE_SLUG = "default"
LEGACY_CONTEXT_PROFILE_SLUG = "legacy"
DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY = [
    "identity_security",
    "risk_compliance_fraud",
    "fintech_banking_payments",
    "platform_api_developer",
    "analytics_experimentation",
]
DEFAULT_STRATEGIST_CONFIG: Dict[str, Any] = {
    "known_gaps": [],
    "tag_aliases": {},
    "phrase_aliases": {},
    "core_evidence_family_priority": list(DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY),
    "selector_notes": [],
}


def slugify_profile_slug(value: str) -> str:
    """Turn a profile name into a stable machine-safe label [profile slug]."""

    slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").casefold()).strip("-")
    return slug or "default"


def _read_json(path: Path) -> Dict[str, Any] | None:
    """Load a small profile JSON file [payload] only if it exists."""

    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _coerce_profile_json(slug: str, payload: Dict[str, Any] | None) -> Dict[str, Any]:
    """Fill in missing basic profile fields [profile metadata] so older scaffolds still resolve cleanly."""

    payload = dict(payload or {})
    payload.setdefault("slug", slug)
    payload.setdefault("display_name", slug.replace("-", " ").title())
    return payload


def _profile_dir(config: Dict[str, Any], profile_slug: str) -> Path:
    """Find the root folder [profile directory] for one profile scaffold."""

    return resolve_path(config, "profiles_dir") / profile_slug


def _legacy_context_profile(config: Dict[str, Any]) -> Dict[str, Any]:
    """Describe the public default scaffold [public fallback] used when private legacy context is not exported."""

    profile_dir = _profile_dir(config, DEFAULT_PROFILE_SLUG)
    return {
        "slug": DEFAULT_PROFILE_SLUG,
        "display_name": "Legacy Candidate",
        "profile_dir": profile_dir,
        "profile_json_path": profile_dir / "profile.json",
        "career_logic_path": profile_dir / "career_logic.md",
        "master_career_database_path": profile_dir / "master_career_database.md",
        "strategist_config_path": profile_dir / "strategist_config.json",
        "source": "public_default_profile",
        "is_template": True,
    }


def resolve_profile(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    """Find the active profile bundle [profile resolution] from profile folders or the legacy fallback."""

    requested_slug = slugify_profile_slug(
        profile_slug
        or config.get("_active_profile_slug")
        or config.get("profiles", {}).get("default_profile")
        or DEFAULT_PROFILE_SLUG
    )
    cache = config.setdefault("_profile_cache", {})
    if requested_slug in cache:
        return copy.deepcopy(cache[requested_slug])

    profile_dir = _profile_dir(config, requested_slug)
    if profile_dir.exists():
        profile_json_path = profile_dir / "profile.json"
        profile_json = _coerce_profile_json(requested_slug, _read_json(profile_json_path))
        resolved = {
            "slug": requested_slug,
            "display_name": str(profile_json.get("display_name") or requested_slug.replace("-", " ").title()),
            "profile_dir": profile_dir,
            "profile_json_path": profile_json_path,
            "career_logic_path": profile_dir / "career_logic.md",
            "master_career_database_path": profile_dir / "master_career_database.md",
            "strategist_config_path": profile_dir / "strategist_config.json",
            "source": "profile_dir",
            "is_template": bool(profile_json.get("is_template", False)),
        }
        cache[requested_slug] = copy.deepcopy(resolved)
        return resolved

    if requested_slug == LEGACY_CONTEXT_PROFILE_SLUG:
        legacy = _legacy_context_profile(config)
        if legacy["career_logic_path"].exists() and legacy["master_career_database_path"].exists():
            cache[requested_slug] = copy.deepcopy(legacy)
            return legacy

    raise FileNotFoundError(
        f"Profile '{requested_slug}' not found under {resolve_path(config, 'profiles_dir')} "
        f"and no compatible public default fallback is available."
    )


def activate_profile(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    """Save the chosen active profile [active profile] on shared runtime config."""

    resolved = resolve_profile(config, profile_slug)
    config["_active_profile_slug"] = resolved["slug"]
    config["_active_profile"] = resolved
    return resolved


def active_profile(config: Dict[str, Any]) -> Dict[str, Any]:
    """Return the active profile [active profile], resolving and caching it on first access."""

    existing = config.get("_active_profile")
    if existing:
        return copy.deepcopy(existing)
    return activate_profile(config)


def profile_metadata(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    """Return the small profile identity bundle [profile metadata] shared across payloads and logs."""

    profile = resolve_profile(config, profile_slug)
    return {
        "profile_slug": profile["slug"],
        "profile_display_name": profile["display_name"],
    }


def with_profile_metadata(config: Dict[str, Any], metadata: Dict[str, Any] | None = None, profile_slug: str | None = None) -> Dict[str, Any]:
    """Add resolved profile identity [profile metadata] to an existing payload dictionary."""

    payload = dict(metadata or {})
    payload.update(profile_metadata(config, profile_slug))
    return payload


def apply_profile_run_metadata(batch: Dict[str, Any], config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    """Stamp a batch envelope [run metadata] with the resolved profile identity."""

    batch.setdefault("run", {}).update(profile_metadata(config, profile_slug))
    return batch


def resolve_profile_output_dir(config: Dict[str, Any], key: str, profile_slug: str | None = None) -> Path:
    """Find a profile-specific output folder [profile output dir] under the shared repo paths."""

    if key not in PROFILE_AWARE_DIR_KEYS:
        raise KeyError(f"{key} is not configured as a profile-aware directory path")
    profile = resolve_profile(config, profile_slug)
    return resolve_path(config, key) / profile["slug"]


def resolve_profile_output_file(config: Dict[str, Any], key: str, profile_slug: str | None = None) -> Path:
    """Find a profile-specific output file [profile output file] under the shared repo paths."""

    if key not in PROFILE_AWARE_FILE_KEYS:
        raise KeyError(f"{key} is not configured as a profile-aware file path")
    profile = resolve_profile(config, profile_slug)
    base = resolve_path(config, key)
    return base.parent / profile["slug"] / base.name


def resolve_profile_contract_path(
    config: Dict[str, Any],
    filename: str,
    *,
    profile_slug: str | None = None,
    legacy_read_fallback: bool = False,
) -> Path:
    """Find a profile-specific contract file [contract path], with optional legacy fallback reads."""

    profile = resolve_profile(config, profile_slug)
    target = resolve_profile_output_dir(config, "contracts_dir", profile["slug"]) / filename
    if legacy_read_fallback and profile["slug"] == LEGACY_CONTEXT_PROFILE_SLUG and not target.exists():
        legacy = resolve_path(config, "contracts_dir") / filename
        if legacy.exists():
            return legacy
    return target


def resolve_profile_report_path(
    config: Dict[str, Any],
    filename: str,
    *,
    profile_slug: str | None = None,
    legacy_read_fallback: bool = False,
) -> Path:
    """Find a profile-specific report file [report path], with optional legacy fallback reads."""

    profile = resolve_profile(config, profile_slug)
    target = resolve_profile_output_dir(config, "reports_dir", profile["slug"]) / filename
    if legacy_read_fallback and profile["slug"] == LEGACY_CONTEXT_PROFILE_SLUG and not target.exists():
        legacy = resolve_path(config, "reports_dir") / filename
        if legacy.exists():
            return legacy
    return target


def load_profile_strategist_config(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    """Load and clean one profile's Strategist settings [strategist config], filling in shared defaults."""

    profile = resolve_profile(config, profile_slug)
    path = profile.get("strategist_config_path")
    payload = copy.deepcopy(DEFAULT_STRATEGIST_CONFIG)
    if path and Path(path).exists():
        data = _read_json(Path(path))
        if data:
            for key, value in data.items():
                if isinstance(value, dict) and isinstance(payload.get(key), dict):
                    merged = dict(payload[key])
                    merged.update(value)
                    payload[key] = merged
                else:
                    payload[key] = value
    payload["core_evidence_family_priority"] = [
        str(item)
        for item in payload.get("core_evidence_family_priority", DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY)
        if str(item).strip()
    ] or list(DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY)
    payload["known_gaps"] = [str(item).strip() for item in payload.get("known_gaps", []) if str(item).strip()]
    payload["selector_notes"] = [str(item).strip() for item in payload.get("selector_notes", []) if str(item).strip()]
    return payload


def _career_logic_template(display_name: str) -> str:
    """Render the starter profile-rules document [career logic template] for a new profile."""

    return f"""# Career Logic — System Configuration

> **Document Type:** Agent Configuration File
> **Consumers:** Curator (Ingestion Agent), Strategist (Reasoning Agent), Orchestrator
> **Status:** Draft Template
> **Owner:** {display_name}

## 1. Candidate Profile

| Attribute | Value |
|---|---|
| Name | {display_name} |
| Current Role | Fill in current role |
| Current All-In TC | Fill in current compensation |
| Location | Fill in primary location |
| Open to US-Remote | Fill in yes/no and constraints |
| Work Authorization | Fill in work authorization details |
| Notice Period | Fill in notice period |

## 2. Compensation Rules

### 2.1 Hard Floors & Targets

| Rule | Value | Notes |
|---|---|---|
| **Base salary floor** | $0 CAD | Replace with candidate minimum |
| **Total compensation target** | $0 CAD | Replace with candidate target |
| **USD conversion** | 1.35 CAD/USD | Replace if needed |
| **STRATEGIC LATERAL OVERRIDE** | **$0–$0 TC** | Replace with lateral band if relevant |

## 3. Seniority Rules

### 3.2 Title Include List

> Managed by `career-agent sync-career-logic`. Edit Section 14 JSON instead of this list.

- Senior Product Manager
- Staff Product Manager
- Principal Product Manager

### 3.3 Title Exclude List

> Managed by `career-agent sync-career-logic`. Edit Section 14 JSON instead of this list.

- Associate
- Junior
- Intern
- Co-op
- Director
- VP

## 5. Tier Registry

### 5.2 Company-to-Tier Mapping

**Tier 1A — Example Tier:**

| Company | Career Page URL | ATS Platform | Notes |
|---|---|---|---|
| Example Company | `https://example.com/careers` | Greenhouse | Replace me. |

## 9. LinkedIn Search Configuration

| Parameter | Values |
|---|---|
| **Keywords** | "Senior Product Manager", "Technical Product Manager" |
| **Locations** | Toronto / Canada |
| **Recency** | `r86400` |
| **Seniority** | `4` |
| **Job type** | `F`, `C` |

## 14. Machine-Parseable L0 Rules

```json
{{
  "comp_floor_cad": 0,
  "tc_target_cad": 0,
  "usd_to_cad_rate": 1.35,
  "lateral_range_cad": [0, 0],
  "title_exclude": ["Director", "VP", "Vice President", "Chief", "Head of", "Junior", "Associate", "Intern", "Co-op", "Entry Level"],
  "title_include": ["Product Manager", "Product Lead", "Technical PM", "Technical Product Manager"],
  "routing_include_phrases": [],
  "routing_category_regexes": [],
  "routing_family_queries": [],
  "seniority_include": ["Senior", "Staff", "Principal", "Lead"],
  "curator_relevance_mode": "balanced",
  "domain_exclude_keywords": [],
  "location_exclude_onsite_outside": "CA",
  "flagged_companies": {{}},
  "clearance_us_discard_keywords": ["US clearance", "TS/SCI", "DoD clearance"],
  "clearance_canadian_flag_keywords": ["Canadian Top Secret", "Canadian Secret", "Reliability Status"]
}}
```
"""


def _master_career_database_template(display_name: str) -> str:
    """Render the starter experience document [master database template] for a new profile."""

    return f"""# {display_name.upper()}

Primary location | email@example.com | [LinkedIn](https://linkedin.com)

---

## CAREER CONTEXT AND STRATEGY

**Positioning:** Replace with core positioning statement.

**Comp target:** Replace with target compensation range.

**Perception risks to manage:** Replace with genuine narrative risks to manage.

**Authenticity principle:** Only include claims the candidate can defend in conversation.

## EXECUTIVE SUMMARY LIBRARY

**Option 1 — Primary Narrative**

Replace with a role-targeted executive summary.

`[PRIMARY] [PLATFORM]`

## CORE COMPETENCIES & SKILLS LIBRARY

- Replace with a provable core competency.

## PROFESSIONAL EXPERIENCE

- Replace with a provable experience bullet.

## TECHNICAL PROJECTS & HOME LAB

- Replace with a provable technical project bullet.

## EDUCATION, CERTIFICATIONS & AWARDS

- Replace with education, certification, or award evidence.
"""


def _strategist_config_template() -> Dict[str, Any]:
    """Build the starter Strategist settings [config template] for a new profile."""

    return {
        "known_gaps": [],
        "tag_aliases": {},
        "phrase_aliases": {},
        "core_evidence_family_priority": list(DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY),
        "selector_notes": [
            "Add aliases only when they map real candidate evidence to an existing concept family.",
            "Do not add aliases that imply unsupported experience.",
        ],
    }


def create_profile_scaffold(config: Dict[str, Any], profile_slug: str, display_name: str) -> Dict[str, Any]:
    """Create a full profile starter folder [profile scaffold] so operators do not have to copy files by hand."""

    slug = slugify_profile_slug(profile_slug)
    profile_dir = _profile_dir(config, slug)
    if profile_dir.exists():
        raise FileExistsError(f"Profile already exists: {profile_dir}")

    profile_dir.mkdir(parents=True, exist_ok=False)
    created = {
        "profile_dir": profile_dir,
        "profile_json": profile_dir / "profile.json",
        "career_logic": profile_dir / "career_logic.md",
        "master_career_database": profile_dir / "master_career_database.md",
        "strategist_config": profile_dir / "strategist_config.json",
        "readme": profile_dir / "README.md",
    }
    created["profile_json"].write_text(
        json.dumps(
            {
                "slug": slug,
                "display_name": display_name,
                "is_template": True,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    created["career_logic"].write_text(_career_logic_template(display_name), encoding="utf-8")
    created["master_career_database"].write_text(_master_career_database_template(display_name), encoding="utf-8")
    created["strategist_config"].write_text(
        json.dumps(_strategist_config_template(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    created["readme"].write_text(
        (
            f"# {display_name}\n\n"
            "Fill in `career_logic.md`, `master_career_database.md`, and `strategist_config.json`, "
            "then validate with a strategist prep run before making this profile active.\n"
        ),
        encoding="utf-8",
    )
    return created
