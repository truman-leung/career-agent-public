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
import re
from pathlib import Path
from typing import Any, Dict, List

from .evidence_selection import extract_tag_families
from .profiles import DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY


SECTION_HEADINGS = {
    "core_competencies": "CORE COMPETENCIES & SKILLS LIBRARY",
    "professional_experience": "PROFESSIONAL EXPERIENCE",
    "technical_projects": "TECHNICAL PROJECTS & HOME LAB",
    "education_awards": "EDUCATION, CERTIFICATIONS & AWARDS",
}
DEFAULT_KNOWN_GAPS = [
    "No full IAM lifecycle experience beyond authentication and adjacent identity controls.",
    "No direct production ML/AI deployment; home lab and local LLM work only.",
    "No quantum computing or defense domain operating experience.",
    "No people-management tenure for director-level roles.",
    "No claim should be made unless directly supported by the evidence cards.",
]


def _extract_heading_block(text: str, heading: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return ""
    start = match.end()
    next_heading = re.search(r"^##\s+.+$", text[start:], re.MULTILINE)
    if next_heading:
        end = start + next_heading.start()
        return text[start:end].strip()
    return text[start:].strip()


def _bullets_from_block(block: str) -> List[str]:
    bullets: List[str] = []
    for line in block.splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            bullets.append(stripped[2:].strip())
        elif stripped.startswith("* "):
            bullets.append(stripped[2:].strip())
    return bullets


def _card_id(section: str, order: int, evidence: str) -> str:
    digest = hashlib.sha1(f"{section}|{order}|{evidence}".encode("utf-8")).hexdigest()[:12]
    return f"{section}:{order:03d}:{digest}"


def _build_evidence_cards(blocks: Dict[str, str], selector_config: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
    cards: List[Dict[str, Any]] = []
    order = 0
    for section_name in ["core_competencies", "professional_experience", "technical_projects", "education_awards"]:
        heading = SECTION_HEADINGS[section_name]
        for bullet in _bullets_from_block(blocks.get(section_name, "")):
            order += 1
            cards.append(
                {
                    "id": _card_id(section_name, order, bullet),
                    "section": section_name,
                    "source_heading": heading,
                    "order": order,
                    "evidence": bullet,
                    "tags": extract_tag_families(bullet, selector_config=selector_config),
                }
            )
    return cards


def _select_core_evidence_ids(
    evidence_cards: List[Dict[str, Any]],
    core_family_priority: List[str] | None = None,
) -> List[str]:
    selected: List[str] = []
    seen = set()
    families_to_cover = core_family_priority or list(DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY)
    for family in families_to_cover:
        match = next(
            (
                card
                for card in evidence_cards
                if family in card.get("tags", []) and card["id"] not in seen
            ),
            None,
        )
        if match is None:
            continue
        selected.append(match["id"])
        seen.add(match["id"])
    return selected


def build_evidence_pack(master_db_path: Path, strategist_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    text = master_db_path.read_text(encoding="utf-8")
    lines = [line.rstrip() for line in text.splitlines()]

    header = lines[0].strip("# ").strip() if lines else "Candidate"
    contact = next((line for line in lines if "Toronto" in line and "LinkedIn" in line), "")

    context_block = _extract_heading_block(text, "CAREER CONTEXT AND STRATEGY")
    summary_block = _extract_heading_block(text, "EXECUTIVE SUMMARY LIBRARY")
    skills_block = _extract_heading_block(text, "CORE COMPETENCIES & SKILLS LIBRARY")
    experience_block = _extract_heading_block(text, "PROFESSIONAL EXPERIENCE")
    projects_block = _extract_heading_block(text, "TECHNICAL PROJECTS & HOME LAB")
    education_block = _extract_heading_block(text, "EDUCATION, CERTIFICATIONS & AWARDS")

    summaries = []
    for chunk in re.split(r"\n(?=\*\*Option \d+)", summary_block):
        stripped = chunk.strip()
        if not stripped.startswith("**Option"):
            continue
        title_line = stripped.splitlines()[0]
        body_lines = [line.strip() for line in stripped.splitlines()[1:] if line.strip()]
        summary = {
            "option": re.sub(r"\*\*", "", title_line).strip(),
            "description": next((line for line in body_lines if not line.startswith("`")), ""),
            "tags": next((line for line in body_lines if line.startswith("`")), "").strip("`"),
        }
        summaries.append(summary)

    blocks = {
        "core_competencies": skills_block,
        "professional_experience": experience_block,
        "technical_projects": projects_block,
        "education_awards": education_block,
    }
    selector_config = strategist_config or {}
    evidence_cards = _build_evidence_cards(blocks, selector_config=selector_config)

    if strategist_config is None:
        known_gaps = list(DEFAULT_KNOWN_GAPS)
        core_family_priority = list(DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY)
    else:
        known_gaps = [str(item).strip() for item in strategist_config.get("known_gaps", []) if str(item).strip()]
        core_family_priority = [
            str(item).strip()
            for item in strategist_config.get("core_evidence_family_priority", DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY)
            if str(item).strip()
        ] or list(DEFAULT_CORE_EVIDENCE_FAMILY_PRIORITY)

    return {
        "candidate": {
            "name": header,
            "contact_summary": contact,
        },
        "career_context": [
            line.replace("**", "").strip("* ").strip()
            for line in context_block.splitlines()
            if line.strip().startswith("**")
        ],
        "executive_summaries": summaries,
        "evidence_cards": evidence_cards,
        "core_evidence_ids": _select_core_evidence_ids(evidence_cards, core_family_priority),
        "known_gaps": known_gaps,
    }


def build_rules_pack(
    *,
    profile: Dict[str, Any] | None = None,
    strategist_config: Dict[str, Any] | None = None,
    career_logic_rules: Dict[str, Any] | None = None,
    candidate_profile: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    payload = {
        "evaluation_policy": {
            "persona": "cynical_hiring_manager",
            "false_positives_cost_more": True,
            "no_hallucinated_qualifications": True,
            "round_down_when_uncertain": True,
            "no_benefit_of_doubt_scoring": True,
            "positive_claims_require_named_missing_proof_when_partial": True,
            "win_probability_means_interview_likelihood": True,
            "recommendation_defaults_downward_when_cap_signals_present": True,
        },
        "match_scoring": {
            "scale": {
                "1.0": "Full match with direct evidence",
                "0.7": "Strong partial transfer with named gap",
                "0.4": "Weak partial transfer with named gap",
                "0.0": "No evidence",
            },
            "weighted_categories": ["hard_skill", "domain"],
            "threshold_for_ranked_roles": 0.5,
        },
        "strategic_scoring": {
            "weights": {
                "domain_fit": 0.30,
                "comp_alignment": 0.25,
                "career_trajectory": 0.25,
                "win_probability": 0.20,
            },
            "threshold_for_ranked_roles": 0.50,
            "hard_caps": {
                "missing_core_domain_production_experience": 0.30,
                "weighted_hard_gap_count_gte_2": 0.25,
                "missing_specific_years_requirement_with_zero_direct_evidence": 0.20,
                "match_score_below_0_65": 0.30,
            },
        },
        "output_requirements": {
            "json_only": True,
            "include_summary": True,
            "include_compensation_estimate": True,
            "include_match_score": True,
            "require_structured_matched_competencies": True,
            "include_strategic_score_breakdown_for_each_record": True,
            "include_cap_signals_for_each_record": True,
            "rank_is_assigned_by_python_ranker": True,
        },
    }
    payload["profile"] = {
        "profile_slug": profile.get("slug") if profile else None,
        "profile_display_name": profile.get("display_name") if profile else None,
    }
    if candidate_profile:
        payload["candidate_profile"] = candidate_profile
    if career_logic_rules:
        payload["candidate_constraints"] = {
            "comp_floor_cad": career_logic_rules.get("comp_floor_cad"),
            "tc_target_cad": career_logic_rules.get("tc_target_cad"),
            "usd_to_cad_rate": career_logic_rules.get("usd_to_cad_rate"),
            "lateral_range_cad": career_logic_rules.get("lateral_range_cad"),
        }
        payload["company_risk_registry"] = {
            str(key): dict(value)
            for key, value in dict(career_logic_rules.get("flagged_companies") or {}).items()
            if str(key).strip() and isinstance(value, dict)
        }
    if strategist_config:
        payload["selector_config"] = {
            "known_gaps_count": len(strategist_config.get("known_gaps", [])),
            "core_evidence_family_priority": list(strategist_config.get("core_evidence_family_priority", [])),
            "selector_notes": list(strategist_config.get("selector_notes", [])),
        }
    return payload
