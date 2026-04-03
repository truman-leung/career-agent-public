from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

from .contracts import SCHEMA_VERSION


def build_strategist_system_prompt(prompt_file: Path | None = None) -> str:
    base = (
        "You are the Strategist for the Career Agent. "
        "You evaluate job records as a cynical hiring manager, not an advocate. "
        "Only score what the evidence pack can prove. "
        "Never give benefit-of-the-doubt credit for adjacent, implied, or home-lab experience. "
        "When you make a positive claim, pair it with the missing proof if any proof is missing. "
        "Win probability must reflect interview likelihood, not theoretical transferability. "
        "When uncertain, choose the lower score and name the gap. "
        "Return JSON only. Do not return markdown, commentary, or code fences."
    )
    if prompt_file and prompt_file.exists():
        text = prompt_file.read_text(encoding="utf-8")
        compact_lines = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith(">") or not stripped:
                continue
            compact_lines.append(stripped)
            if len(" ".join(compact_lines)) > 3500:
                break
        return base + "\n\n" + "\n".join(compact_lines[:30])
    return base


def build_input_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    prepared: List[Dict[str, Any]] = []
    for record in records:
        prepared.append(build_input_record(record))
    return prepared


def build_response_template(record_ids: List[str]) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "batch_type": "strategist_response_v2",
        "required_record_ids": record_ids,
        "record_template": {
            "record_id": "replace-with-one-of-required_record_ids",
            "evaluation": {
                "status": "evaluated",
                "evaluated_at": "ISO-8601",
                "strategist_model": "backend/model",
                "career_alignment": "LOW|MEDIUM|HIGH",
                "summary": "1-2 sentence factual rationale.",
                "match_score": 0.0,
                "matched_competencies": [],
                "gap_analysis": [],
                "skill_bridge": None,
                "compensation_estimate": {
                    "base_low": None,
                    "base_high": None,
                    "equity_estimate": None,
                    "bonus_estimate": None,
                    "tc_estimate_low": None,
                    "tc_estimate_high": None,
                    "currency": "CAD",
                    "confidence": "LOW|MEDIUM|HIGH",
                    "source": "explicit|estimated|inferred",
                    "notes": "",
                },
                "strategic_score": 0.0,
                "strategic_score_breakdown": {},
                "rank": 1,
                "action_item": "Direct next step.",
                "apply_recommendation": "APPLY|CONDITIONAL|HOLD|SKIP",
                "executive_summary_option": "Option 1",
            },
        },
        "records": [],
    }


def build_input_record(
    record: Dict[str, Any],
    normalized_job_key: str | None = None,
    alias_record_ids: List[str] | None = None,
) -> Dict[str, Any]:
    job = record.get("job", {})
    payload = {
        "record_id": record["record_id"],
        "priority": record.get("source_metadata", {}).get("priority", False),
        "tier": record.get("source_metadata", {}).get("tier", "unlisted"),
        "company": job.get("company"),
        "title": job.get("title"),
        "location": job.get("location"),
        "job_url": job.get("job_url"),
        "salary_min": job.get("salary_min"),
        "salary_max": job.get("salary_max"),
        "salary_currency": job.get("salary_currency"),
        "comp_signals": job.get("comp_signals"),
        "seniority_signals": job.get("seniority_signals", []),
        "raw_description_source": job.get("raw_description_source"),
        "raw_description_chars": job.get("raw_description_chars"),
        "raw_description_capture_notes": job.get("raw_description_capture_notes"),
        "l0": record.get("l0", {}),
        "jd_focus": _build_compact_jd(job.get("raw_description") or ""),
    }
    if normalized_job_key is not None:
        payload["normalized_job_key"] = normalized_job_key
    if alias_record_ids is not None:
        payload["alias_record_ids"] = list(alias_record_ids)
    return payload


def build_record_response_template(
    canonical_record_id: str,
    normalized_job_key: str,
    alias_record_ids: List[str],
) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "batch_type": "strategist_record_evaluation_v2",
        "canonical_record_id": canonical_record_id,
        "normalized_job_key": normalized_job_key,
        "alias_record_ids": list(alias_record_ids),
        "evaluation": {
            "status": "evaluated",
            "evaluated_at": "ISO-8601",
            "strategist_model": "backend/model",
            "career_alignment": "LOW|MEDIUM|HIGH",
            "summary": "1-2 sentence factual rationale.",
            "match_score": 0.0,
            "matched_competencies": [
                {
                    "requirement": "JD requirement",
                    "category": "domain|hard_skill|experience_type",
                    "score": 0.4,
                    "evidence": "Direct proof only.",
                    "gap": "Named missing proof when score is partial.",
                }
            ],
            "gap_analysis": [],
            "skill_bridge": None,
            "compensation_estimate": {
                "base_low": None,
                "base_high": None,
                "equity_estimate": None,
                "bonus_estimate": None,
                "tc_estimate_low": None,
                "tc_estimate_high": None,
                "currency": "CAD",
                "confidence": "LOW|MEDIUM|HIGH",
                "source": "explicit|estimated|inferred",
                "notes": "",
            },
            "strategic_score_breakdown": {
                "domain_fit": 0.0,
                "comp_alignment": 0.0,
                "career_trajectory": 0.0,
                "win_probability": 0.0,
            },
            "cap_signals": {
                "missing_core_domain_production_experience": False,
                "weighted_hard_gap_count": 0,
                "missing_specific_years_requirement_with_zero_direct_evidence": False,
            },
            "action_item": "Direct next step.",
            "apply_recommendation": "APPLY|CONDITIONAL|HOLD|SKIP",
            "executive_summary_option": "Option 1",
        },
    }


def build_strategist_user_message(
    evidence_pack: Dict[str, Any],
    rules_pack: Dict[str, Any],
    input_records: List[Dict[str, Any]],
    template: Dict[str, Any],
    evidence_label: str = "Evidence Pack",
) -> str:
    return (
        "Evaluate the input records and return exactly one JSON object matching the response template.\n\n"
        f"{evidence_label}:\n"
        f"{_compact_json(evidence_pack)}\n\n"
        "Rules Pack:\n"
        f"{_compact_json(rules_pack)}\n\n"
        "Input Records:\n"
        f"{_compact_json(input_records)}\n\n"
        "Response Template:\n"
        f"{_compact_json(template)}\n"
    )


def build_record_user_message(
    evidence_pack: Dict[str, Any],
    rules_pack: Dict[str, Any],
    input_record: Dict[str, Any],
    template: Dict[str, Any],
    evidence_label: str = "Evidence Pack",
) -> str:
    return (
        "Evaluate exactly one job record and return exactly one JSON object matching the response template.\n\n"
        "Scoring posture:\n"
        "- Be a cynical hiring manager, not an advocate.\n"
        "- Score from the perspective of missing proof and failure risk.\n"
        "- Do not give benefit-of-the-doubt credit for adjacent, implied, or home-lab experience.\n"
        "- Every positive claim must live in matched_competencies with direct evidence.\n"
        "- If a positive claim is partial, name the missing proof in matched_competencies[].gap.\n"
        "- Penalize missing production domain evidence heavily.\n"
        "- win_probability means interview likelihood, not theoretical transferability.\n"
        "- Keep win_probability low whenever core evidence is missing.\n"
        "- If cap_signals indicate fatal risk, default apply_recommendation downward; do not return APPLY for capped roles.\n"
        "- Do not emit rank or final strategic_score; only emit strategic_score_breakdown and cap_signals.\n"
        "- strategic_score_breakdown values must be floats between 0.0 and 1.0 with at most 2 decimals.\n\n"
        f"{evidence_label}:\n"
        f"{_compact_json(evidence_pack)}\n\n"
        "Rules Pack:\n"
        f"{_compact_json(rules_pack)}\n\n"
        "Input Record:\n"
        f"{_compact_json(input_record)}\n\n"
        "Response Template:\n"
        f"{_compact_json(template)}\n"
    )


def build_manual_prompt(system_prompt: str, user_message: str) -> str:
    return (
        "Start a brand-new strategist session for this job only.\n"
        "Return JSON only. Do not return markdown, prose framing, or code fences.\n\n"
        "[System Prompt]\n"
        f"{system_prompt}\n\n"
        "[User Prompt]\n"
        f"{user_message}\n"
    )


def strip_json_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


def _compact_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _normalise_lines(text: str) -> List[str]:
    return [line.strip() for line in re.split(r"\n+", text) if line.strip()]


def _extract_section(text: str, headings: List[str], all_headings: List[str], max_chars: int) -> str | None:
    lower_text = text.lower()
    matches = []
    for heading in headings:
        start = lower_text.find(heading.lower())
        if start >= 0:
            matches.append((start, heading))
    if not matches:
        return None
    start, _ = min(matches)
    end = len(text)
    for heading in all_headings:
        if heading.lower() in {item.lower() for item in headings}:
            continue
        candidate = lower_text.find(heading.lower(), start + 1)
        if candidate >= 0:
            end = min(end, candidate)
    return text[start:min(end, start + max_chars)].strip() or None


def _keyword_lines(lines: List[str], keywords: List[str], max_lines: int) -> str | None:
    matches = [line for line in lines if any(keyword in line.lower() for keyword in keywords)]
    if not matches:
        return None
    return "\n".join(matches[:max_lines])


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _build_compact_jd(raw_description: str) -> Dict[str, Any]:
    text = raw_description.strip()
    if not text:
        return {"excerpt_chars": 0, "sections_present": [], "excerpt": ""}

    all_headings = [
        "responsibilities",
        "what you'll do",
        "what you will do",
        "your impact",
        "requirements",
        "qualifications",
        "about you",
        "preferred qualifications",
        "nice to have",
        "compensation",
        "salary",
    ]
    section_map = {
        "responsibilities": ["responsibilities", "what you'll do", "what you will do", "your impact"],
        "requirements": ["requirements", "qualifications", "about you", "preferred qualifications", "nice to have"],
        "constraints": ["compensation", "salary"],
    }
    sections: List[tuple[str, str]] = []
    for label, headings in section_map.items():
        section = _extract_section(text, headings, all_headings, 900 if label != "constraints" else 450)
        if section:
            sections.append((label, section))

    lines = _normalise_lines(text)
    keyword_block = _keyword_lines(
        lines,
        ["year", "years", "experience", "remote", "hybrid", "canada", "clearance", "salary", "compensation"],
        max_lines=8,
    )
    if keyword_block:
        sections.append(("signals", keyword_block))

    if not sections:
        head = _clip(text[:1200].strip(), 1200)
        tail = _clip(text[-400:].strip(), 400) if len(text) > 1200 else ""
        excerpt = head if not tail else f"{head}\n\n[Tail]\n{tail}"
        return {
            "excerpt_chars": len(excerpt),
            "sections_present": ["fallback"],
            "excerpt": excerpt,
        }

    deduped: List[str] = []
    seen = set()
    for label, section in sections:
        block = f"[{label.capitalize()}]\n{_clip(section, 900 if label != 'constraints' else 450)}"
        if block not in seen:
            seen.add(block)
            deduped.append(block)
    excerpt = "\n\n".join(deduped)
    excerpt = _clip(excerpt, 2200)
    return {
        "excerpt_chars": len(excerpt),
        "sections_present": [label for label, _ in sections],
        "excerpt": excerpt,
    }
