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
import math
import re
from statistics import median
from typing import Any, Dict, Iterable, List, Sequence, Tuple


SECTION_PRIORITY = {
    "professional_experience": 4,
    "core_competencies": 3,
    "technical_projects": 2,
    "education_awards": 1,
}

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "to",
    "with",
    "will",
    "you",
    "your",
    "our",
    "their",
    "this",
    "those",
    "these",
    "into",
    "over",
    "under",
    "via",
    "using",
    "use",
    "build",
    "built",
}

GENERIC_JOB_TOKENS = {
    "associate",
    "chief",
    "coordinator",
    "director",
    "engineer",
    "group",
    "head",
    "individual",
    "lead",
    "leader",
    "manager",
    "owner",
    "partner",
    "principal",
    "product",
    "program",
    "role",
    "senior",
    "specialist",
    "staff",
    "technical",
    "vp",
}

FAMILY_DEFINITIONS: Dict[str, Dict[str, List[str]]] = {
    "identity_security": {
        "phrases": [
            "active directory",
            "access management",
            "ad provisioning",
            "authentication",
            "identity and access management",
            "identity verification",
            "multi factor authentication",
            "single sign on",
        ],
        "tokens": [
            "auth",
            "authentication",
            "authorization",
            "directory",
            "iam",
            "identity",
            "mfa",
            "okta",
            "provisioning",
            "saml",
            "sso",
        ],
    },
    "risk_compliance_fraud": {
        "phrases": [
            "know your customer",
            "line of defense",
            "risk assessment",
            "trust and safety",
        ],
        "tokens": [
            "aml",
            "appeasements",
            "compliance",
            "fraud",
            "governance",
            "kyc",
            "lod1",
            "privacy",
            "regulatory",
            "risk",
            "trust",
        ],
    },
    "platform_api_developer": {
        "phrases": [
            "blue green",
            "blue green deployment",
            "ci cd",
            "control plane",
            "developer platform",
            "developer portal",
            "feature flag",
            "release verification",
            "shift left",
        ],
        "tokens": [
            "api",
            "apis",
            "ci",
            "cd",
            "deployment",
            "developer",
            "developers",
            "devops",
            "docs",
            "documentation",
            "flag",
            "flags",
            "infra",
            "infrastructure",
            "integration",
            "integrations",
            "platform",
            "release",
            "rollout",
            "sdk",
            "sdks",
        ],
    },
    "fintech_banking_payments": {
        "phrases": [
            "banking as a service",
            "digital banking",
            "financial planning",
            "open banking",
            "regulated data",
        ],
        "tokens": [
            "account",
            "accounts",
            "balances",
            "banking",
            "card",
            "cards",
            "fintech",
            "financial",
            "ledger",
            "loan",
            "loans",
            "mortgage",
            "payments",
            "tax",
            "wealth",
        ],
    },
    "ai_ml_governance": {
        "phrases": [
            "ai control plane",
            "artificial intelligence",
            "machine learning",
            "model governance",
        ],
        "tokens": [
            "ai",
            "guardrails",
            "inference",
            "intelligence",
            "llm",
            "ml",
            "model",
            "models",
        ],
    },
    "analytics_experimentation": {
        "phrases": [
            "a b test",
            "conversion funnel",
            "data mapping",
            "experimentation platform",
        ],
        "tokens": [
            "ab",
            "analytics",
            "experiment",
            "experimentation",
            "funnel",
            "kpi",
            "measurement",
            "metric",
            "metrics",
            "sql",
            "telemetry",
        ],
    },
}

JOB_SIGNAL_DEFINITIONS: Dict[str, Dict[str, List[str]]] = {
    "canada_remote_signal": {
        "phrases": ["canada remote", "remote canada", "work from home", "hybrid work"],
        "tokens": ["canada", "canadian", "hybrid", "remote", "toronto"],
    },
    "clearance_signal": {
        "phrases": ["security clearance", "secret clearance"],
        "tokens": ["clearance", "secret", "topsecret"],
    },
    "salary_signal": {
        "phrases": ["base salary", "salary range", "total compensation"],
        "tokens": ["bonus", "comp", "compensation", "equity", "salary"],
    },
}

FAMILY_ALIAS_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("gpt", re.compile(r"\bgpt\b", re.IGNORECASE)),
    ("claude-opus", re.compile(r"claude.*opus|opus", re.IGNORECASE)),
    ("claude-sonnet", re.compile(r"claude.*sonnet|sonnet", re.IGNORECASE)),
    ("gemini-pro", re.compile(r"gemini.*pro|gemini[-_ ]?3.*pro", re.IGNORECASE)),
    ("qwen2.5", re.compile(r"qwen[-_ :]*2\.?5", re.IGNORECASE)),
    ("qwen3", re.compile(r"qwen[-_ :]*3\b", re.IGNORECASE)),
    ("gemma3", re.compile(r"gemma[-_ :]*3", re.IGNORECASE)),
    ("deepseek-r1", re.compile(r"deepseek[-_ :]*r1|deekseek[-_ :]*r1", re.IGNORECASE)),
]

PHRASE_TO_FAMILY = {
    phrase: family
    for family, definition in FAMILY_DEFINITIONS.items()
    for phrase in definition["phrases"]
}


def normalise_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.casefold()
    text = text.replace("&", " and ")
    text = text.replace("/", " ")
    text = re.sub(r"[^a-z0-9+$.\- ]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _tokenize(text: str, *, drop_generic_job_tokens: bool = False) -> List[str]:
    tokens = [token for token in re.findall(r"[a-z0-9+.$-]+", normalise_text(text)) if token]
    filtered: List[str] = []
    for token in tokens:
        if token in STOPWORDS:
            continue
        if len(token) <= 1:
            continue
        if drop_generic_job_tokens and token in GENERIC_JOB_TOKENS:
            continue
        filtered.append(token)
    return filtered


def _phrase_candidates(text: str, *, max_n: int = 3) -> List[str]:
    tokens = _tokenize(text, drop_generic_job_tokens=True)
    phrases: List[str] = []
    for ngram_size in range(2, max_n + 1):
        for index in range(0, max(len(tokens) - ngram_size + 1, 0)):
            window = tokens[index : index + ngram_size]
            if not window:
                continue
            if any(token in GENERIC_JOB_TOKENS for token in window):
                continue
            phrases.append(" ".join(window))
    return phrases


def _match_families(text: str, definitions: Dict[str, Dict[str, List[str]]]) -> List[str]:
    normalised = normalise_text(text)
    tokens = set(_tokenize(normalised))
    matches: List[str] = []
    for family, definition in definitions.items():
        if any(phrase in normalised for phrase in definition["phrases"]):
            matches.append(family)
            continue
        if any(token in tokens for token in definition["tokens"]):
            matches.append(family)
    return sorted(set(matches))


def extract_job_signal_families(text: str) -> List[str]:
    return _match_families(text, JOB_SIGNAL_DEFINITIONS)


def build_family_definitions(selector_config: Dict[str, Any] | None = None) -> Dict[str, Dict[str, List[str]]]:
    definitions = copy.deepcopy(FAMILY_DEFINITIONS)
    selector_config = selector_config or {}
    for family, aliases in (selector_config.get("tag_aliases") or {}).items():
        family_key = str(family).strip()
        if not family_key:
            continue
        definitions.setdefault(family_key, {"phrases": [], "tokens": []})
        if isinstance(aliases, dict):
            phrases = [normalise_text(item) for item in aliases.get("phrases", []) if normalise_text(item)]
            tokens = [normalise_text(item) for item in aliases.get("tokens", []) if normalise_text(item)]
            definitions[family_key]["phrases"].extend(phrases)
            definitions[family_key]["tokens"].extend(tokens)
            continue
        for alias in aliases or []:
            normalized = normalise_text(alias)
            if not normalized:
                continue
            if " " in normalized:
                definitions[family_key]["phrases"].append(normalized)
            else:
                definitions[family_key]["tokens"].append(normalized)
    for phrase, family in (selector_config.get("phrase_aliases") or {}).items():
        normalized_phrase = normalise_text(phrase)
        family_key = str(family).strip()
        if not normalized_phrase or not family_key:
            continue
        definitions.setdefault(family_key, {"phrases": [], "tokens": []})
        definitions[family_key]["phrases"].append(normalized_phrase)
    for family, definition in definitions.items():
        definition["phrases"] = sorted(set(definition.get("phrases", [])))
        definition["tokens"] = sorted(set(definition.get("tokens", [])))
    return definitions


def build_phrase_to_family_map(definitions: Dict[str, Dict[str, List[str]]]) -> Dict[str, str]:
    return {
        phrase: family
        for family, definition in definitions.items()
        for phrase in definition.get("phrases", [])
    }


def extract_tag_families(text: str, selector_config: Dict[str, Any] | None = None) -> List[str]:
    definitions = FAMILY_DEFINITIONS if not selector_config else build_family_definitions(selector_config)
    return _match_families(text, definitions)


def card_char_size(card: Dict[str, Any]) -> int:
    return len(json.dumps(card, ensure_ascii=False, separators=(",", ":")))


def estimated_tokens_from_chars(char_count: int) -> int:
    return round(char_count / 4)


def normalize_model_family_and_band(model_name: str) -> Dict[str, str | None]:
    normalized = normalise_text(model_name)
    family: str | None = None
    for candidate, pattern in FAMILY_ALIAS_PATTERNS:
        if pattern.search(model_name):
            family = candidate
            break

    band: str | None = None
    parameter_match = re.search(r"(\d+(?:\.\d+)?)\s*b\b", normalized)
    if parameter_match:
        size = float(parameter_match.group(1))
        if size <= 8:
            band = "<=8b"
        elif size <= 14:
            band = "9-14b"
        else:
            band = "15b+"
    return {"family": family, "parameter_band": band}


def _model_budget_defaults() -> Dict[str, int]:
    return {
        "gpt-5.4": 6500,
        "claude-opus-4-1": 7000,
        "claude-sonnet-4-6": 6000,
        "gemini-3-pro": 5500,
    }


def _family_budget_defaults() -> Dict[str, int]:
    return {
        "gpt": 6500,
        "claude-opus": 7000,
        "claude-sonnet": 6000,
        "gemini-pro": 5500,
    }


def _family_band_defaults() -> Dict[str, Dict[str, int]]:
    return {
        "qwen2.5": {"<=8b": 3500, "9-14b": 4500, "15b+": 5500},
        "qwen3": {"<=8b": 3500, "9-14b": 5000, "15b+": 6000},
        "gemma3": {"<=8b": 3200, "9-14b": 4200, "15b+": 5200},
        "deepseek-r1": {"<=8b": 3000, "9-14b": 3800, "15b+": 4800},
    }


def _backend_budget_defaults() -> Dict[str, int]:
    return {
        "manual_chat": 4500,
        "claude_cli": 6000,
        "anthropic": 6000,
        "gemini": 5000,
        "ollama": 3500,
    }


def resolve_evidence_budget_chars(config: Dict[str, Any], backend: str, model_name: str) -> Dict[str, Any]:
    selection_cfg = config.get("strategist", {}).get("evidence_selection", {})
    normalized = normalize_model_family_and_band(model_name)

    by_model = {**_model_budget_defaults(), **selection_cfg.get("budget_by_model", {})}
    if model_name in by_model:
        return {
            "budget_chars": int(by_model[model_name]),
            "budget_source": f"model:{model_name}",
            "normalized_model_family": normalized["family"],
            "normalized_parameter_band": normalized["parameter_band"],
        }

    family = normalized["family"]
    band = normalized["parameter_band"]
    family_band_defaults = copy.deepcopy(_family_band_defaults())
    for key, value in selection_cfg.get("budget_by_family_band", {}).items():
        family_band_defaults.setdefault(key, {}).update({band_name: int(amount) for band_name, amount in value.items()})
    if family and band and family in family_band_defaults and band in family_band_defaults[family]:
        return {
            "budget_chars": int(family_band_defaults[family][band]),
            "budget_source": f"family_band:{family}/{band}",
            "normalized_model_family": family,
            "normalized_parameter_band": band,
        }

    family_defaults = {**_family_budget_defaults(), **selection_cfg.get("budget_by_family", {})}
    if family and family in family_defaults:
        return {
            "budget_chars": int(family_defaults[family]),
            "budget_source": f"family:{family}",
            "normalized_model_family": family,
            "normalized_parameter_band": band,
        }

    backend_defaults = {**_backend_budget_defaults(), **selection_cfg.get("budget_by_backend", {})}
    if backend in backend_defaults:
        return {
            "budget_chars": int(backend_defaults[backend]),
            "budget_source": f"backend:{backend}",
            "normalized_model_family": family,
            "normalized_parameter_band": band,
        }

    default_budget = int(selection_cfg.get("default_budget_chars", 4500))
    return {
        "budget_chars": default_budget,
        "budget_source": "default",
        "normalized_model_family": family,
        "normalized_parameter_band": band,
    }


def _job_text_chunks(input_record: Dict[str, Any]) -> List[str]:
    chunks: List[str] = []
    for key in ["company", "title", "location"]:
        value = input_record.get(key)
        if value:
            chunks.append(str(value))
    for item in input_record.get("seniority_signals", []) or []:
        if item:
            chunks.append(str(item))
    jd_focus = input_record.get("jd_focus", {}) or {}
    excerpt = jd_focus.get("excerpt")
    if excerpt:
        chunks.append(str(excerpt))
    l0 = input_record.get("l0", {}) or {}
    if l0.get("fail_detail"):
        chunks.append(str(l0["fail_detail"]))
    for key in ["flags", "flag_details"]:
        for item in l0.get(key, []) or []:
            if item:
                chunks.append(str(item))
    return chunks


def build_job_profile(input_record: Dict[str, Any], selector_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    chunks = _job_text_chunks(input_record)
    combined_text = "\n".join(chunks)
    job_tokens = set(_tokenize(combined_text, drop_generic_job_tokens=True))
    phrase_hits = set()
    family_definitions = FAMILY_DEFINITIONS if not selector_config else build_family_definitions(selector_config)
    phrase_to_family = PHRASE_TO_FAMILY if not selector_config else build_phrase_to_family_map(family_definitions)
    for chunk in chunks:
        phrase_hits.update(_phrase_candidates(chunk))
        normalised_chunk = normalise_text(chunk)
        for phrase in phrase_to_family:
            if phrase in normalised_chunk:
                phrase_hits.add(phrase)
    families = _match_families(combined_text, family_definitions)
    signal_families = extract_job_signal_families(combined_text)

    required_families: List[str] = []
    if input_record.get("title"):
        title_text = normalise_text(input_record.get("title"))
        if any(word in title_text for word in ["fraud", "identity", "security", "trust"]):
            required_families.append("identity_security")
            required_families.append("risk_compliance_fraud")
        if "ai" in title_text or "guardrail" in title_text or "control plane" in title_text:
            required_families.append("ai_ml_governance")
        if any(word in title_text for word in ["platform", "sdk", "developer", "api"]):
            required_families.append("platform_api_developer")
        if any(word in title_text for word in ["banking", "payments", "wealth", "tax", "balances"]):
            required_families.append("fintech_banking_payments")

    for phrase in sorted(phrase_hits):
        family = phrase_to_family.get(phrase)
        if family and family not in required_families:
            required_families.append(family)
    for family in families:
        if family not in required_families:
            required_families.append(family)
    required_families = list(dict.fromkeys(required_families))

    return {
        "combined_text": combined_text,
        "normalized_text": normalise_text(combined_text),
        "tokens": sorted(job_tokens),
        "phrases": sorted(phrase_hits),
        "families": sorted(set(families)),
        "signal_families": sorted(set(signal_families)),
        "required_families": required_families,
    }


def _card_score(card: Dict[str, Any], job_profile: Dict[str, Any]) -> Dict[str, Any]:
    card_text = normalise_text(card.get("evidence"))
    card_tokens = set(_tokenize(card_text))
    card_families = set(card.get("tags", []) or [])
    job_tokens = set(job_profile["tokens"])
    job_phrases = set(job_profile["phrases"])
    job_families = set(job_profile["families"])
    signal_families = set(job_profile["signal_families"])

    matched_phrases = sorted(phrase for phrase in job_phrases if phrase and phrase in card_text)
    matched_tokens = sorted(token for token in job_tokens if token in card_tokens)
    matched_families = sorted(card_families & job_families)
    matched_signal_families = sorted(card_families & signal_families)

    score = 0.0
    score += 6.0 * len(matched_phrases)
    score += 4.0 * len(matched_families)
    score += 1.0 * min(len(matched_tokens), 8)
    score += 0.5 * len(matched_signal_families)
    score += float(SECTION_PRIORITY.get(card.get("section", ""), 0))

    reasons: List[str] = []
    if matched_phrases:
        reasons.append("phrase_overlap:" + ",".join(matched_phrases[:5]))
    if matched_families:
        reasons.append("family_overlap:" + ",".join(matched_families))
    if matched_signal_families:
        reasons.append("l0_signal_overlap:" + ",".join(matched_signal_families))
    if matched_tokens:
        reasons.append("token_overlap:" + ",".join(matched_tokens[:8]))
    reasons.append(f"section_priority:{SECTION_PRIORITY.get(card.get('section', ''), 0)}")

    return {
        "card": card,
        "score": score,
        "matched_phrases": matched_phrases,
        "matched_tokens": matched_tokens,
        "matched_families": matched_families,
        "matched_signal_families": matched_signal_families,
        "reasons": reasons,
        "char_size": card_char_size(card),
    }


def rank_evidence_cards(evidence_pack: Dict[str, Any], job_profile: Dict[str, Any]) -> List[Dict[str, Any]]:
    ranked = [_card_score(card, job_profile) for card in evidence_pack.get("evidence_cards", [])]
    ranked.sort(
        key=lambda item: (
            -item["score"],
            -SECTION_PRIORITY.get(item["card"].get("section", ""), 0),
            int(item["card"].get("order", 0)),
        )
    )
    return ranked


def build_job_evidence_context(
    evidence_pack: Dict[str, Any],
    selected_evidence_payload: Dict[str, Any],
) -> Dict[str, Any]:
    return {
        "candidate": evidence_pack.get("candidate", {}),
        "career_context": evidence_pack.get("career_context", []),
        "executive_summaries": evidence_pack.get("executive_summaries", []),
        "known_gaps": evidence_pack.get("known_gaps", []),
        "core_evidence_cards": list(selected_evidence_payload.get("core_evidence_cards", [])),
        "selected_evidence_cards": list(selected_evidence_payload.get("selected_evidence_cards", [])),
    }


def select_evidence_for_record(
    evidence_pack: Dict[str, Any],
    input_record: Dict[str, Any],
    budget_chars: int,
    *,
    selector_config: Dict[str, Any] | None = None,
    soft_overflow_chars: int = 400,
    coverage_retry_extra_chars: int = 800,
) -> Dict[str, Any]:
    cards_by_id = {card["id"]: card for card in evidence_pack.get("evidence_cards", [])}
    core_ids = [card_id for card_id in evidence_pack.get("core_evidence_ids", []) if card_id in cards_by_id]
    core_cards = [cards_by_id[card_id] for card_id in core_ids]
    core_families = sorted({tag for card in core_cards for tag in card.get("tags", [])})
    job_profile = build_job_profile(input_record, selector_config=selector_config)
    ranked = rank_evidence_cards(evidence_pack, job_profile)

    selected: List[Dict[str, Any]] = []
    selected_ids = set(core_ids)
    used_chars = 0
    overflow_used = False

    def maybe_add(card: Dict[str, Any], *, allow_overflow: bool = False) -> bool:
        nonlocal used_chars, overflow_used
        if card["id"] in selected_ids:
            return False
        card_size = card_char_size(card)
        if used_chars + card_size <= budget_chars:
            selected.append(card)
            selected_ids.add(card["id"])
            used_chars += card_size
            return True
        if allow_overflow and not overflow_used and used_chars + card_size <= budget_chars + soft_overflow_chars:
            selected.append(card)
            selected_ids.add(card["id"])
            used_chars += card_size
            overflow_used = True
            return True
        return False

    for entry in ranked:
        maybe_add(entry["card"])

    required_sections = ["professional_experience", "core_competencies"]
    forced_for_diversity: List[str] = []
    for section in required_sections:
        if any(card.get("section") == section for card in selected):
            continue
        candidate = next(
            (
                entry["card"]
                for entry in ranked
                if entry["card"].get("section") == section and entry["score"] > 0 and entry["card"]["id"] not in selected_ids
            ),
            None,
        )
        if candidate and maybe_add(candidate, allow_overflow=True):
            forced_for_diversity.append(candidate["id"])

    selected_families = {tag for card in selected for tag in card.get("tags", [])}
    uncovered_required_families = [
        family
        for family in job_profile["required_families"]
        if family not in selected_families and family not in core_families
    ]
    forced_for_coverage: List[str] = []
    for family in list(uncovered_required_families):
        candidate = next(
            (
                entry["card"]
                for entry in ranked
                if family in entry["card"].get("tags", []) and entry["card"]["id"] not in selected_ids
            ),
            None,
        )
        if candidate and maybe_add(candidate, allow_overflow=True):
            forced_for_coverage.append(candidate["id"])

    selected_families = {tag for card in selected for tag in card.get("tags", [])}
    unresolved_families = [
        family
        for family in job_profile["required_families"]
        if family not in selected_families and family not in core_families
    ]
    unresolved_sections = [
        section for section in required_sections if not any(card.get("section") == section for card in selected)
    ]
    forceable_unresolved_families = [
        family
        for family in unresolved_families
        if any(
            family in entry["card"].get("tags", [])
            and entry["card"]["id"] not in selected_ids
            and entry["char_size"] <= budget_chars + coverage_retry_extra_chars + soft_overflow_chars
            for entry in ranked
        )
    ]
    forceable_unresolved_sections = [
        section
        for section in unresolved_sections
        if any(
            entry["card"].get("section") == section
            and entry["score"] > 0
            and entry["card"]["id"] not in selected_ids
            and entry["char_size"] <= budget_chars + coverage_retry_extra_chars + soft_overflow_chars
            for entry in ranked
        )
    ]
    retry_budget_chars = budget_chars
    budget_expanded_for_coverage = False
    if forceable_unresolved_families or forceable_unresolved_sections:
        retry_budget_chars += coverage_retry_extra_chars
        retry_used = 0
        retry_overflow_used = False
        retry_selected: List[Dict[str, Any]] = []
        retry_selected_ids = set(core_ids)
        retry_forced_diversity = list(forced_for_diversity)
        retry_forced_coverage = list(forced_for_coverage)

        def retry_add(card: Dict[str, Any], *, allow_overflow: bool = False) -> bool:
            nonlocal retry_used, retry_overflow_used
            if card["id"] in retry_selected_ids:
                return False
            card_size = card_char_size(card)
            if retry_used + card_size <= retry_budget_chars:
                retry_selected.append(card)
                retry_selected_ids.add(card["id"])
                retry_used += card_size
                return True
            if allow_overflow and not retry_overflow_used and retry_used + card_size <= retry_budget_chars + soft_overflow_chars:
                retry_selected.append(card)
                retry_selected_ids.add(card["id"])
                retry_used += card_size
                retry_overflow_used = True
                return True
            return False

        for entry in ranked:
            retry_add(entry["card"])
        for section in forceable_unresolved_sections:
            if any(card.get("section") == section for card in retry_selected):
                continue
            candidate = next(
                (
                    entry["card"]
                    for entry in ranked
                    if entry["card"].get("section") == section and entry["score"] > 0 and entry["card"]["id"] not in retry_selected_ids
                ),
                None,
            )
            if candidate:
                if retry_add(candidate, allow_overflow=True):
                    retry_forced_diversity.append(candidate["id"])
        for family in forceable_unresolved_families:
            candidate = next(
                (
                    entry["card"]
                    for entry in ranked
                    if family in entry["card"].get("tags", []) and entry["card"]["id"] not in retry_selected_ids
                ),
                None,
            )
            if candidate:
                if retry_add(candidate, allow_overflow=True):
                    retry_forced_coverage.append(candidate["id"])
        retry_families = {tag for card in retry_selected for tag in card.get("tags", [])}
        retry_sections = {card.get("section") for card in retry_selected}
        if all(family in retry_families or family in core_families for family in forceable_unresolved_families) and all(
            section in retry_sections for section in forceable_unresolved_sections
        ):
            selected = retry_selected
            selected_ids = retry_selected_ids
            used_chars = retry_used
            overflow_used = retry_overflow_used
            budget_expanded_for_coverage = True
            budget_chars = retry_budget_chars
            forced_for_diversity = retry_forced_diversity
            forced_for_coverage = retry_forced_coverage

    final_selected_families = {tag for card in selected for tag in card.get("tags", [])}
    unresolved_families = [
        family
        for family in job_profile["required_families"]
        if family not in final_selected_families and family not in core_families
    ]

    scored_cards = {entry["card"]["id"]: entry for entry in ranked}
    chosen_debug = []
    for card in selected:
        entry = scored_cards[card["id"]]
        chosen_debug.append(
            {
                "id": card["id"],
                "score": round(float(entry["score"]), 2),
                "char_size": entry["char_size"],
                "matched_families": entry["matched_families"],
                "matched_phrases": entry["matched_phrases"][:5],
                "matched_tokens": entry["matched_tokens"][:8],
                "reasons": entry["reasons"],
            }
        )

    excluded_debug = []
    for entry in ranked:
        card = entry["card"]
        if card["id"] in selected_ids or card["id"] in core_ids:
            continue
        excluded_debug.append(
            {
                "id": card["id"],
                "score": round(float(entry["score"]), 2),
                "char_size": entry["char_size"],
                "matched_families": entry["matched_families"],
            }
        )
        if len(excluded_debug) >= 10:
            break

    total_chars = len(
        json.dumps(
            build_job_evidence_context(
                evidence_pack,
                {
                    "core_evidence_cards": core_cards,
                    "selected_evidence_cards": selected,
                },
            ),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )

    return {
        "resolved_budget_chars": int(budget_chars),
        "core_evidence_ids": core_ids,
        "selected_evidence_ids": [card["id"] for card in selected],
        "core_evidence_cards": core_cards,
        "selected_evidence_cards": selected,
        "used_chars": int(used_chars),
        "used_chars_total_context": int(total_chars),
        "estimated_tokens": estimated_tokens_from_chars(total_chars),
        "selection_debug": {
            "job_families": job_profile["families"],
            "job_signal_families": job_profile["signal_families"],
            "required_families": job_profile["required_families"],
            "job_phrases": job_profile["phrases"][:30],
            "job_tokens": job_profile["tokens"][:40],
            "forced_for_coverage": forced_for_coverage,
            "forced_for_diversity": forced_for_diversity,
            "uncovered_required_families": unresolved_families,
            "overflow_used": overflow_used,
            "budget_expanded_for_coverage": budget_expanded_for_coverage,
            "chosen_cards": chosen_debug,
            "excluded_cards": excluded_debug,
        },
    }


def default_calibration_budget_ladder(model_name: str, normalized_family: str | None = None) -> List[int]:
    family = normalized_family or normalize_model_family_and_band(model_name).get("family")
    if family in {"qwen2.5", "qwen3", "gemma3", "deepseek-r1"}:
        return [2500, 3000, 3500, 4000, 4500, 5000]
    return [3500, 4500, 5500, 6500, 7500]


def choose_recommended_budget(results: Sequence[Dict[str, Any]]) -> Dict[str, Any] | None:
    for result in sorted(results, key=lambda item: item["budget_chars"]):
        metrics = result.get("metrics", {})
        record_count = max(int(metrics.get("record_count", 0) or 0), 1)
        required_recommendation_matches = max(1, math.ceil(record_count * (5 / 6)))
        required_alignment_matches = max(1, math.ceil(record_count * (3 / 4)))
        if metrics.get("recommendation_match_count", 0) < required_recommendation_matches:
            continue
        if metrics.get("career_alignment_match_count", 0) < required_alignment_matches:
            continue
        if metrics.get("median_match_score_delta", 1.0) > 0.05:
            continue
        if metrics.get("median_win_probability_delta", 1.0) > 0.07:
            continue
        if metrics.get("apply_to_skip_count", 0) > 0:
            continue
        if metrics.get("strong_fit_uncovered_family_count", 1) > 0:
            continue
        return result
    return None


def calibration_metrics(
    baseline_payloads: Sequence[Dict[str, Any]],
    candidate_payloads: Sequence[Dict[str, Any]],
    selection_payloads: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    baseline_index = {payload["canonical_record_id"]: payload for payload in baseline_payloads}
    candidate_index = {payload["canonical_record_id"]: payload for payload in candidate_payloads}
    selection_index = {payload["canonical_record_id"]: payload for payload in selection_payloads}

    recommendation_match_count = 0
    career_alignment_match_count = 0
    apply_to_skip_count = 0
    strong_fit_uncovered_family_count = 0
    match_score_deltas: List[float] = []
    win_probability_deltas: List[float] = []

    for record_id, baseline in baseline_index.items():
        candidate = candidate_index.get(record_id)
        if candidate is None:
            continue
        baseline_eval = baseline.get("evaluation", {})
        candidate_eval = candidate.get("evaluation", {})
        if baseline_eval.get("apply_recommendation") == candidate_eval.get("apply_recommendation"):
            recommendation_match_count += 1
        if baseline_eval.get("career_alignment") == candidate_eval.get("career_alignment"):
            career_alignment_match_count += 1
        if baseline_eval.get("apply_recommendation") == "APPLY" and candidate_eval.get("apply_recommendation") == "SKIP":
            apply_to_skip_count += 1

        match_score_deltas.append(abs(float(baseline_eval.get("match_score", 0.0)) - float(candidate_eval.get("match_score", 0.0))))
        baseline_win = float((baseline_eval.get("strategic_score_breakdown", {}) or {}).get("win_probability", 0.0))
        candidate_win = float((candidate_eval.get("strategic_score_breakdown", {}) or {}).get("win_probability", 0.0))
        win_probability_deltas.append(abs(baseline_win - candidate_win))

        selection = selection_index.get(record_id, {})
        if baseline_eval.get("apply_recommendation") in {"APPLY", "CONDITIONAL"}:
            uncovered = ((selection.get("selection_debug") or {}).get("uncovered_required_families") or [])
            if uncovered:
                strong_fit_uncovered_family_count += 1

    return {
        "record_count": len(candidate_index),
        "recommendation_match_count": recommendation_match_count,
        "career_alignment_match_count": career_alignment_match_count,
        "median_match_score_delta": round(median(match_score_deltas), 4) if match_score_deltas else 0.0,
        "median_win_probability_delta": round(median(win_probability_deltas), 4) if win_probability_deltas else 0.0,
        "apply_to_skip_count": apply_to_skip_count,
        "strong_fit_uncovered_family_count": strong_fit_uncovered_family_count,
    }
