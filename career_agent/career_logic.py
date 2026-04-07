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
from typing import Any, Dict, List

from .profiles import resolve_profile


DEFAULT_MACHINE_L0_RULES: Dict[str, Any] = {
    "comp_floor_cad": 0,
    "tc_target_cad": 0,
    "usd_to_cad_rate": 1.35,
    "lateral_range_cad": [0, 0],
    "title_exclude": [],
    "title_include": [],
    "seniority_include": [],
    "curator_relevance_mode": "balanced",
    "domain_exclude_keywords": [],
    "location_exclude_onsite_outside": "",
    "flagged_companies": {},
    "clearance_us_discard_keywords": [],
    "clearance_canadian_flag_keywords": [],
    "routing_include_phrases": [],
    "routing_category_regexes": [],
    "routing_family_queries": [],
}

MANAGED_MACHINE_L0_LIST_KEYS = (
    "title_include",
    "title_exclude",
    "seniority_include",
    "domain_exclude_keywords",
)
OPTIONAL_MACHINE_L0_LIST_KEYS = (
    "routing_include_phrases",
    "routing_category_regexes",
    "routing_family_queries",
)
REQUIRED_PROFILE_MACHINE_L0_KEYS = (
    "comp_floor_cad",
    "tc_target_cad",
    "usd_to_cad_rate",
    "lateral_range_cad",
    "title_include",
    "title_exclude",
    "seniority_include",
    "domain_exclude_keywords",
    "location_exclude_onsite_outside",
    "flagged_companies",
    "clearance_us_discard_keywords",
    "clearance_canadian_flag_keywords",
)
VALID_CURATOR_RELEVANCE_MODES = {"conservative", "balanced", "strict"}
TITLE_INCLUDE_HEADING = "3.2 Title Include List"
TITLE_EXCLUDE_HEADING = "3.3 Title Exclude List"
MACHINE_L0_HEADING = "14. Machine-Parseable L0 Rules"
MANAGED_SECTION_NOTE = "> Managed by `career-agent sync-career-logic`. Edit Section 14 JSON instead of this list."


def load_career_logic_text(path: Path) -> str:
    """Load the profile rules document [career logic] exactly as written, without changing formatting."""

    return path.read_text(encoding="utf-8")


def extract_section(text: str, heading: str, next_heading: str | None = None) -> str:
    """Pull out one markdown section [heading block] so profile parsing works on the right slice."""

    start_pattern = rf"^#+\s+{re.escape(heading)}\s*$"
    end_pattern = rf"^#+\s+{re.escape(next_heading)}\s*$" if next_heading else None
    start_match = re.search(start_pattern, text, re.MULTILINE)
    if not start_match:
        return ""
    start = start_match.end()
    end = len(text)
    if end_pattern:
        end_match = re.search(end_pattern, text[start:], re.MULTILINE)
        if end_match:
            end = start + end_match.start()
    return text[start:end]


def parse_markdown_table(section: str) -> List[Dict[str, str]]:
    """Turn a simple markdown table into row dictionaries [parsed table] for profile settings."""

    lines = [line.rstrip() for line in section.splitlines() if line.strip()]
    rows: List[Dict[str, str]] = []
    headers: List[str] | None = None
    for line in lines:
        if not line.startswith("|"):
            continue
        parts = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if headers is None:
            headers = parts
            continue
        if all(set(cell) <= {"-"} for cell in parts):
            continue
        if headers and len(parts) == len(headers):
            rows.append(dict(zip(headers, parts)))
    return rows


def parse_candidate_profile(career_logic_text: str) -> Dict[str, str]:
    """Read the candidate profile table [profile section] that seeds profile-scoped context."""

    section = extract_section(career_logic_text, "1. Candidate Profile", "2. Compensation Rules")
    rows = parse_markdown_table(section)
    return {
        str(row.get("Attribute") or "").strip(): str(row.get("Value") or "").strip()
        for row in rows
        if str(row.get("Attribute") or "").strip()
    }


def parse_tier_registry(career_logic_text: str) -> Dict[str, List[Dict[str, str]]]:
    """Read the company tier tables [tier registry] used to build career-page packets."""

    tier_section = extract_section(career_logic_text, "5.2 Company-to-Tier Mapping", "6. Domain Exclusion List")
    results: Dict[str, List[Dict[str, str]]] = {}
    current_tier = None
    buffer: List[str] = []
    for line in tier_section.splitlines():
        heading_match = re.match(r"\*\*Tier\s+([^\*]+):\*\*", line.strip())
        if heading_match:
            if current_tier and buffer:
                results[current_tier] = parse_markdown_table("\n".join(buffer))
                buffer = []
            current_tier = re.split(r"\s+[—-]\s+", heading_match.group(1), maxsplit=1)[0].strip()
            continue
        if current_tier:
            buffer.append(line)
    if current_tier and buffer:
        results[current_tier] = parse_markdown_table("\n".join(buffer))
    return results


def parse_search_matrix(career_logic_text: str) -> Dict[str, List[str]]:
    """Read the older LinkedIn search settings [search matrix] that still inform scheduled runs."""

    section = extract_section(career_logic_text, "9. LinkedIn Search Configuration", "10. Source Priority Order")
    rows = parse_markdown_table(section)
    matrix = {"Keywords": [], "Locations": []}
    for row in rows:
        parameter = row.get("Parameter")
        values = row.get("Values", "")
        if parameter == "**Keywords**":
            matrix["Keywords"] = [item.strip().strip('"') for item in values.split(",") if item.strip()]
        if parameter == "**Locations**":
            matrix["Locations"] = [item.strip() for item in values.split("/") if item.strip()]
        if parameter == "**Recency**":
            matrix["Recency"] = [item.strip().split()[0].strip("`") for item in values.split(",") if item.strip()]
        if parameter == "**Seniority**":
            matrix["Seniority"] = [item.strip().strip("`") for item in values.split(",") if item.strip()]
        if parameter == "**Job type**":
            matrix["JobType"] = [item.strip().strip("`") for item in values.split(",") if item.strip()]
    return matrix


def parse_search_slices(career_logic_text: str) -> List[Dict[str, Any]]:
    """Read the structured LinkedIn search slices [search slices] from the section 9.2 JSON block.

    Each slice is a dict with at minimum a ``keywords`` field, plus optional
    LinkedIn query params (``geoId``, ``f_TPR``, ``f_WT``, ``f_E``, ``f_JT``,
    ``f_SB2``, ``sortBy``, ``f_AL``) and a human-readable ``label``.
    Returns an empty list if the JSON block is absent or unparseable.
    """
    section = extract_section(career_logic_text, "9. LinkedIn Search Configuration", "10. Source Priority Order")
    # Find the 9.2 heading, then locate the first ```json block after it.
    heading_match = re.search(r"9\.2 Search Slices", section)
    if not heading_match:
        return []
    after_heading = section[heading_match.start():]
    match = re.search(r"```json\s*(\[.*?\])\s*```", after_heading, re.S)
    if not match:
        return []
    try:
        slices = json.loads(match.group(1))
        return [s for s in slices if isinstance(s, dict) and s.get("keywords")]
    except json.JSONDecodeError:
        return []


def parse_machine_l0_rules(career_logic_text: str) -> Dict[str, Any]:
    """Read the machine-readable filtering rules [L0 rules] from the profile logic file."""

    section = extract_section(career_logic_text, MACHINE_L0_HEADING)
    match = re.search(r"```json\s*(\{.*?\})\s*```", section, re.S)
    if not match:
        return {}
    return json.loads(match.group(1))


def _normalize_string_list(value: Any, *, key: str) -> List[str]:
    """Clean a managed rule list [normalized list] so synced output stays stable and deduplicated."""

    if not isinstance(value, list):
        raise ValueError(f"machine_l0_rules.{key} must be a list of strings")
    normalized: List[str] = []
    seen: set[str] = set()
    for item in value:
        rendered = str(item or "").strip()
        if not rendered or rendered in seen:
            continue
        seen.add(rendered)
        normalized.append(rendered)
    return normalized


def validate_machine_l0_rules(rules: Dict[str, Any], *, require_profile_keys: bool = False) -> Dict[str, Any]:
    """Check and normalize a profile's machine-readable filter rules [L0 rules] before Curator or Strategist uses them."""

    if not isinstance(rules, dict):
        raise ValueError("machine_l0_rules must be a JSON object")
    payload = copy.deepcopy(rules)
    if require_profile_keys:
        missing = [key for key in REQUIRED_PROFILE_MACHINE_L0_KEYS if key not in payload]
        if missing:
            raise ValueError(
                "machine_l0_rules is missing required keys: " + ", ".join(missing)
            )
    for key in MANAGED_MACHINE_L0_LIST_KEYS:
        payload[key] = _normalize_string_list(payload.get(key, []), key=key)
    for key in OPTIONAL_MACHINE_L0_LIST_KEYS:
        payload[key] = _normalize_string_list(payload.get(key, []), key=key)
    mode = str(payload.get("curator_relevance_mode") or DEFAULT_MACHINE_L0_RULES["curator_relevance_mode"]).strip().casefold()
    if mode not in VALID_CURATOR_RELEVANCE_MODES:
        raise ValueError(
            "machine_l0_rules.curator_relevance_mode must be one of: "
            + ", ".join(sorted(VALID_CURATOR_RELEVANCE_MODES))
        )
    payload["curator_relevance_mode"] = mode
    return payload


def _render_managed_title_section(values: List[str]) -> str:
    """Render the sync-managed title list [managed section] from the canonical JSON rules."""

    bullets = "\n".join(f"- {value}" for value in values)
    if bullets:
        return f"\n{MANAGED_SECTION_NOTE}\n\n{bullets}\n\n"
    return f"\n{MANAGED_SECTION_NOTE}\n\n- None configured\n\n"


def _replace_heading_section(text: str, heading: str, rendered_body: str) -> str:
    """Replace one managed markdown section [heading block] while leaving the rest of the document alone."""

    pattern = re.compile(
        rf"(^#+\s+{re.escape(heading)}\s*$)(.*?)(?=^#+\s+|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(text)
    if not match:
        raise ValueError(f"Missing managed heading in career_logic.md: {heading}")
    replacement = f"{match.group(1)}{rendered_body}"
    return text[: match.start()] + replacement + text[match.end() :]


def render_synced_career_logic_text(career_logic_text: str) -> str:
    """Write the canonical machine rules [L0 rules] back into the managed helper sections of the markdown file."""

    rules = validate_machine_l0_rules(parse_machine_l0_rules(career_logic_text), require_profile_keys=True)
    rendered = _replace_heading_section(
        career_logic_text,
        TITLE_INCLUDE_HEADING,
        _render_managed_title_section(list(rules.get("title_include", []))),
    )
    rendered = _replace_heading_section(
        rendered,
        TITLE_EXCLUDE_HEADING,
        _render_managed_title_section(list(rules.get("title_exclude", []))),
    )
    return rendered


def sync_profile_career_logic(config: Dict[str, Any], profile_slug: str | None = None, *, check: bool = False) -> Dict[str, Any]:
    """Sync one profile's derived helper sections [career logic sync] with its machine-readable rules."""

    logic = load_profile_career_logic(config, profile_slug)
    path = Path(logic["path"])
    current_text = str(logic["text"] or "")
    rendered = render_synced_career_logic_text(current_text)
    changed = rendered != current_text
    result = {
        "profile_slug": str(logic["profile"]["slug"]),
        "path": str(path),
        "managed_sections": [TITLE_INCLUDE_HEADING, TITLE_EXCLUDE_HEADING],
        "changed": changed,
        "in_sync": not changed,
        "updated": False,
    }
    if check:
        return result
    if changed:
        path.write_text(rendered, encoding="utf-8")
        result["updated"] = True
    return result


def load_profile_career_logic(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    """Load the full profile logic bundle [career logic bundle] used by Curator and Strategist setup."""

    profile = resolve_profile(config, profile_slug)
    path = Path(profile["career_logic_path"])
    text = load_career_logic_text(path)
    return {
        "profile": profile,
        "path": path,
        "text": text,
        "candidate_profile": parse_candidate_profile(text),
        "tier_registry": parse_tier_registry(text),
        "search_matrix": parse_search_matrix(text),
        "search_slices": parse_search_slices(text),
        "machine_l0_rules": parse_machine_l0_rules(text),
    }


def load_machine_l0_rules(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    """Load the active profile's cleaned machine-readable rules [L0 rules]."""

    payload = copy.deepcopy(DEFAULT_MACHINE_L0_RULES)
    logic = load_profile_career_logic(config, profile_slug)
    overrides = validate_machine_l0_rules(logic.get("machine_l0_rules") or {}, require_profile_keys=True)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(payload.get(key), dict):
            merged = dict(payload[key])
            merged.update(value)
            payload[key] = merged
        else:
            payload[key] = value
    return validate_machine_l0_rules(payload)
