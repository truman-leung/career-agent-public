from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, List

from .profiles import resolve_profile


DEFAULT_MACHINE_L0_RULES: Dict[str, Any] = {
    "comp_floor_cad": 135000,
    "tc_target_cad": 170000,
    "usd_to_cad_rate": 1.38,
    "lateral_range_cad": [140000, 155000],
    "lateral_eligible_tiers": ["1A", "1C", "1D", "2"],
    "fintech_tier": "1B",
    "title_exclude": ["Director", "VP", "Vice President", "Chief", "Head of", "Junior", "Associate", "Intern", "Co-op", "Entry Level"],
    "title_include": ["Product Manager", "Product Lead", "Technical PM", "Technical Product Manager"],
    "seniority_include": ["Senior", "Staff", "Principal", "Lead"],
    "domain_exclude_keywords": [
        "gambling",
        "casino",
        "crypto",
        "blockchain",
        "cryptocurrency",
        "tobacco",
        "vaping",
        "adult content",
        "pornography",
        "mlm",
        "multi-level marketing",
        "payday lending",
        "predatory lending",
    ],
    "location_exclude_onsite_outside": "CA",
    "flagged_companies": {
        "Example Employer": {"flag": "Example Employer_LATERAL_RISK", "note": "Lateral move, long-tenure perception risk"},
        "Example Employer AI Lab": {"flag": "Example Employer_BOREALIS_FAVORABLE", "note": "AI pivot, not lateral"},
    },
    "clearance_us_discard_keywords": ["US clearance", "US Secret", "US Top Secret", "TS/SCI", "DoD clearance"],
    "clearance_canadian_flag_keywords": ["Canadian Top Secret", "Canadian Secret", "Reliability Status"],
}


def load_career_logic_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def extract_section(text: str, heading: str, next_heading: str | None = None) -> str:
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
    section = extract_section(career_logic_text, "1. Candidate Profile", "2. Compensation Rules")
    rows = parse_markdown_table(section)
    return {
        str(row.get("Attribute") or "").strip(): str(row.get("Value") or "").strip()
        for row in rows
        if str(row.get("Attribute") or "").strip()
    }


def parse_tier_registry(career_logic_text: str) -> Dict[str, List[Dict[str, str]]]:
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


def parse_machine_l0_rules(career_logic_text: str) -> Dict[str, Any]:
    section = extract_section(career_logic_text, "14. Machine-Parseable L0 Rules")
    match = re.search(r"```json\s*(\{.*?\})\s*```", section, re.S)
    if not match:
        return {}
    return json.loads(match.group(1))


def load_profile_career_logic(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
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
        "machine_l0_rules": parse_machine_l0_rules(text),
    }


def load_machine_l0_rules(config: Dict[str, Any], profile_slug: str | None = None) -> Dict[str, Any]:
    payload = copy.deepcopy(DEFAULT_MACHINE_L0_RULES)
    logic = load_profile_career_logic(config, profile_slug)
    overrides = logic.get("machine_l0_rules") or {}
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(payload.get(key), dict):
            merged = dict(payload[key])
            merged.update(value)
            payload[key] = merged
        else:
            payload[key] = value
    payload["lateral_eligible_tiers"] = [str(item) for item in payload.get("lateral_eligible_tiers", [])]
    return payload
