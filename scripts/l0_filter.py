#!/usr/bin/env python3
from __future__ import annotations

"""
l0_filter.py — L0 Hard Pre-Filter for Career Agent Job Listings

Reads the compiled daily job listings JSON (or individual JD files),
applies the L0 Hard Filter rules from cynical_hiring_manager.md /
career_logic.md in strict order, and writes two output files:
  - data/filtered/[DATE]_l0_survivors.json  (PASS + FLAGGED records)
  - data/filtered/[DATE]_l0_discarded.json  (FAIL records)

Usage:
    python scripts/l0_filter.py [--date YYYY-MM-DD] [--data-dir PATH]

Defaults:
    --date      today's date (system clock)
    --data-dir  directory containing data/ (parent of script's directory)
"""

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from career_agent.career_logic import load_machine_l0_rules
from career_agent.config import load_config, resolve_path
from career_agent.contracts import normalize_legacy_filtered_batches, write_json
from career_agent.manifest import update_manifest
from career_agent.profiles import activate_profile, resolve_profile_output_dir, with_profile_metadata


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def normalise(text: str) -> str:
    """Lowercase, collapse whitespace."""
    return re.sub(r"\s+", " ", text.lower().strip()) if text else ""


def contains_any(text: str, keywords: List[str]) -> Optional[str]:
    """
    Return the first matching keyword found in text, or None.
    Uses word-boundary matching so that short keywords like 'defi' or 'crypto'
    do not fire on substrings like 'define', 'definition', etc.
    Multi-word phrases (containing a space) are matched as substrings after
    word-boundary anchoring at both ends.
    """
    t = normalise(text)
    for kw in keywords:
        # Build a word-boundary-aware pattern
        # re.escape handles hyphens and slashes in keywords like "ts/sci"
        pattern = r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])"
        if re.search(pattern, t):
            return kw
    return None


def parse_salary_cad(jd: dict, rules: dict) -> Tuple[Optional[float], Optional[float], str]:
    """
    Try to extract (salary_min_cad, salary_max_cad, source) from a job_details
    dict.  Returns (None, None, "unstated") if no parseable salary found.

    Handles:
      - salary_min / salary_max fields (with salary_currency)
      - comp_signals string heuristic parsing
    """
    salary_min  = jd.get("salary_min")
    salary_max  = jd.get("salary_max")
    currency    = (jd.get("salary_currency") or "").upper()
    comp_str    = jd.get("comp_signals") or ""

    # --- Structured fields ---
    if salary_min is not None:
        try:
            mn = float(salary_min)
            mx = float(salary_max) if salary_max is not None else mn
            if currency == "USD":
                mn *= float(rules.get("usd_to_cad_rate", 1.38))
                mx *= float(rules.get("usd_to_cad_rate", 1.38))
            return mn, mx, "structured_field"
        except (TypeError, ValueError):
            pass

    # --- comp_signals string fallback ---
    if comp_str and normalise(comp_str) not in ("not stated", "n/a", "unknown", ""):
        # Detect currency from the string.
        # Order matters: check CAD-explicit markers before generic "$" detection.
        is_cad = bool(re.search(r"\bCAD\b|C\$|CA\$", comp_str, re.IGNORECASE))
        is_usd = bool(re.search(r"\bUSD\b", comp_str, re.IGNORECASE))
        # If only a bare "$" with no CAD/USD qualifier, assume CAD (most CA listings)
        use_usd = is_usd and not is_cad

        # Extract numbers with optional K/M suffix (e.g. "$119K", "180K", "1.2M")
        # Pattern: optional leading digit-comma sequence, then optional K/M
        number_pattern = re.compile(
            r"[\d,]+(?:\.\d+)?[KkMm]?",
            re.IGNORECASE,
        )
        values = []
        for token in number_pattern.findall(comp_str):
            clean = token.replace(",", "").strip()
            if not clean:
                continue
            multiplier = 1
            if clean[-1].upper() == "K":
                multiplier = 1_000
                clean = clean[:-1]
            elif clean[-1].upper() == "M":
                multiplier = 1_000_000
                clean = clean[:-1]
            try:
                v = float(clean) * multiplier
                if v >= 30_000:   # ignore small numbers like "4+" years
                    values.append(v)
            except ValueError:
                pass

        if values:
            mn = min(values)
            mx = max(values)
            if use_usd:
                mn *= float(rules.get("usd_to_cad_rate", 1.38))
                mx *= float(rules.get("usd_to_cad_rate", 1.38))
            return mn, mx, "comp_signals_string"

    return None, None, "unstated"


# ---------------------------------------------------------------------------
# L0 Check Functions
# ---------------------------------------------------------------------------

def check_domain_exclusion(jd: dict, rules: dict) -> Optional[dict]:
    """
    L0-1: Domain Exclusion.
    Returns a fail dict if excluded, else None.
    """
    company  = jd.get("company", "")
    desc     = jd.get("raw_description", "")
    combined = f"{company} {desc}"

    hit = contains_any(combined, [normalise(item) for item in rules.get("domain_exclude_keywords", [])])
    if hit:
        return {
            "result": "FAIL",
            "reason": "DOMAIN_EXCLUSION",
            "detail": f"Matched excluded domain keyword: '{hit}'",
        }
    return None


def check_seniority(jd: dict, rules: dict) -> Optional[dict]:
    """
    L0-2: Seniority.
    Returns a fail dict (FAIL or FLAG), else None = pass.
    """
    title = normalise(jd.get("title", ""))
    seniority_signals = jd.get("seniority_signals") or []
    seniority_text = normalise(" ".join(seniority_signals))

    # Hard excludes
    for kw in [normalise(item) for item in rules.get("title_exclude", [])]:
        if kw in title:
            return {
                "result": "FAIL",
                "reason": "SENIORITY_EXCLUSION",
                "detail": f"Title contains excluded seniority keyword: '{kw}'",
            }

    # Positive signal: title has a seniority_include word
    seniority_include = [normalise(item) for item in rules.get("seniority_include", [])]
    title_has_seniority = any(kw in title for kw in seniority_include)

    # Positive signal: seniority_signals field has a useful value
    signals_has_seniority = bool(seniority_signals) and any(
        word in seniority_text
        for word in seniority_include + ["mid-senior"]
    )

    if not title_has_seniority and not signals_has_seniority:
        # Check if it's a recognisable PM title at all (ambiguous vs. clear mismatch)
        pm_title_keywords = [normalise(item) for item in rules.get("title_include", [])] + ["program manager"]
        is_pm_title = any(kw in title for kw in pm_title_keywords)
        if is_pm_title:
            return {
                "result": "FLAG",
                "reason": "SENIORITY_AMBIGUOUS",
                "detail": "PM title found but no seniority signal in title or seniority_signals field.",
            }
        # No seniority signal and doesn't look like a PM title → fail
        return {
            "result": "FLAG",
            "reason": "SENIORITY_AMBIGUOUS",
            "detail": "No seniority keyword in title and no seniority_signals provided.",
        }

    return None


def check_location(jd: dict, rules: dict) -> Optional[dict]:
    """
    L0-3: Location.
    Returns a fail/flag dict, else None = pass.
    """
    location_type         = normalise(jd.get("location_type", ""))
    country               = (jd.get("country") or "").strip().upper()
    hires_canadians       = normalise(jd.get("hires_canadians_signal", ""))
    location_text         = normalise(jd.get("location", ""))

    # Infer country from location string if field is empty / unspecified
    if country in ("", "UNSPECIFIED"):
        if any(x in location_text for x in ["canada", ", on", ", bc", ", ab", ", qc", "toronto", "ontario", "montreal", "vancouver", "calgary"]):
            country = "CA"
        elif any(x in location_text for x in ["united states", ", ca", "new york", "san francisco", "seattle", "chicago", ", tx", ", wa", ", ny"]):
            # Only infer US if clearly US, not CA (ambiguous "CA" abbreviation handled below)
            country = "US"

    # Infer location_type from location string if unspecified
    if location_type in ("", "unspecified"):
        if "remote" in location_text:
            location_type = "remote"
        elif "hybrid" in location_text:
            location_type = "hybrid"
        elif location_text:
            # Has a city/location string but no remote/hybrid qualifier → treat as onsite
            location_type = "onsite"

    # On-site outside Canada → hard fail
    allowed_onsite_country = str(rules.get("location_exclude_onsite_outside", "CA") or "CA").upper()
    if location_type == "onsite" and country not in (allowed_onsite_country, ""):
        return {
            "result": "FAIL",
            "reason": "LOCATION_EXCLUSION",
            "detail": f"On-site role outside Canada (country={country or 'unknown'}, location='{jd.get('location', '')}').",
        }

    # US on-site → hard fail (belt-and-suspenders)
    if country == "US" and location_type in ("onsite", "hybrid"):
        return {
            "result": "FAIL",
            "reason": "US_ONSITE",
            "detail": f"US on-site or hybrid role. No US work authorization.",
        }

    # US remote + Canadian hiring unknown → flag
    if country == "US" and location_type == "remote" and hires_canadians in ("unknown", ""):
        return {
            "result": "FLAG",
            "reason": "US_REMOTE_CANADIAN_HIRING_UNKNOWN",
            "detail": "US remote role with no Canadian hiring signal. Strategist must verify eligibility.",
        }

    return None


def check_compensation(jd: dict, tier: str, rules: dict) -> Optional[dict]:
    """
    L0-4: Compensation.
    Returns a fail/flag dict, else None = pass.
    """
    sal_min, sal_max, source = parse_salary_cad(jd, rules)
    comp_floor_cad = float(rules.get("comp_floor_cad", 135000))
    lateral_range = rules.get("lateral_range_cad", [140000, 155000]) or [140000, 155000]
    lateral_min = float(lateral_range[0])
    lateral_max = float(lateral_range[1])
    lateral_eligible_tiers = {str(item) for item in rules.get("lateral_eligible_tiers", ["1A", "1C", "1D", "2"])}
    fintech_tier = str(rules.get("fintech_tier", "1B"))
    comp_review_band_max = float(rules.get("comp_review_band_max_cad", comp_floor_cad + 10000))

    if source == "unstated":
        return {
            "result": "FLAG",
            "reason": "SALARY_UNKNOWN",
            "detail": "Salary not explicitly stated. Strategist should estimate from market signals.",
        }

    # Hard floor check
    if sal_min is not None and sal_min < comp_floor_cad:
        # Check if it might qualify as a lateral override via the max end
        tc_estimate = sal_max if sal_max else sal_min
        in_lateral_range = lateral_min <= tc_estimate <= lateral_max

        if in_lateral_range:
            if tier == fintech_tier:
                return {
                    "result": "FAIL",
                    "reason": "LATERAL_NO_BRIDGE",
                    "detail": (
                        f"TC estimate ~${tc_estimate:,.0f} CAD falls in lateral range "
                        f"({lateral_min:,.0f}–{lateral_max:,.0f}) at Tier {tier} (FinTech). "
                        "Lateral FinTech move adds no resume leverage. Auto-discard."
                    ),
                }
            elif tier in lateral_eligible_tiers:
                return {
                    "result": "FLAG",
                    "reason": "LATERAL_OVERRIDE",
                    "detail": (
                        f"TC estimate ~${tc_estimate:,.0f} CAD is lateral at Tier {tier}. "
                        "L1 MUST document a concrete Skill Bridge. Override revoked if none identified."
                    ),
                }
            else:
                # Unlisted or unknown tier in lateral range — still below floor, fail
                return {
                    "result": "FAIL",
                    "reason": "COMP_FLOOR",
                    "detail": (
                        f"salary_min ~${sal_min:,.0f} CAD is below the ${comp_floor_cad:,.0f} CAD floor. "
                        f"TC estimate ~${tc_estimate:,.0f} — lateral override not applicable for tier '{tier}'."
                    ),
                }

        # Straight below floor
        return {
            "result": "FAIL",
            "reason": "COMP_FLOOR",
            "detail": f"salary_min ~${sal_min:,.0f} CAD is below the ${comp_floor_cad:,.0f} CAD hard floor.",
        }

    # Lateral range check even if min clears the floor (e.g. min=137K, max=152K)
    if sal_max is not None and lateral_min <= sal_max <= lateral_max:
        if tier == fintech_tier:
            return {
                "result": "FAIL",
                "reason": "LATERAL_NO_BRIDGE",
                "detail": (
                    f"TC cap ~${sal_max:,.0f} CAD falls in lateral range at Tier {tier} (FinTech). "
                    "Lateral FinTech move adds no resume leverage. Auto-discard."
                ),
            }
        elif tier in lateral_eligible_tiers:
            return {
                "result": "FLAG",
                "reason": "LATERAL_OVERRIDE",
                "detail": (
                    f"TC cap ~${sal_max:,.0f} CAD is lateral at Tier {tier}. "
                    "L1 MUST document a concrete Skill Bridge. Override revoked if none identified."
                ),
            }

    # Low-but-passing base band flag
    if sal_min is not None and comp_floor_cad <= sal_min <= comp_review_band_max:
        return {
            "result": "FLAG",
            "reason": "COMP_REVIEW_BAND",
            "detail": (
                f"Base salary_min ~${sal_min:,.0f} CAD clears the floor but sits in the "
                f"${comp_floor_cad:,.0f}–${comp_review_band_max:,.0f} review band. "
                "Strategist must model full TC (equity + bonus) to assess target reachability."
            ),
        }

    return None


def check_security_clearance(jd: dict, tier: str, rules: dict) -> Optional[dict]:
    """
    L0-5: Security Clearance (primarily Tier 1D, but applied to all).
    Returns a fail/flag dict, else None = pass.
    """
    clearance_field = normalise(jd.get("security_clearance") or "")
    desc            = normalise(jd.get("raw_description") or "")
    combined        = f"{clearance_field} {desc}"

    # US clearance → hard discard
    hit = contains_any(combined, [normalise(item) for item in rules.get("clearance_us_discard_keywords", [])])
    if hit:
        return {
            "result": "FAIL",
            "reason": "US_CLEARANCE",
            "detail": f"US security clearance requirement detected: '{hit}'. Not obtainable without US citizenship/PR.",
        }

    # Canadian high clearance → flag (only truly relevant for Tier 1D but flag anywhere)
    hit = contains_any(combined, [normalise(item) for item in rules.get("clearance_canadian_flag_keywords", [])])
    if hit:
        return {
            "result": "FLAG",
            "reason": "CLEARANCE_CANADIAN_TS",
            "detail": f"Canadian high-clearance requirement detected: '{hit}'. Significant process; flag for human review.",
        }

    return None


def check_flagged_companies(jd: dict, rules: dict) -> List[dict]:
    """
    L0-6: Flagged Companies.
    Returns a list of flag dicts (can be multiple, but typically 0-1).
    """
    company = normalise(jd.get("company", ""))
    flags = []

    flagged_companies = rules.get("flagged_companies", {}) or {}
    for candidate, payload in sorted(flagged_companies.items(), key=lambda item: len(item[0]), reverse=True):
        if normalise(candidate) not in company:
            continue
        flags.append(
            {
                "result": "FLAG",
                "reason": str(payload.get("flag") or "FLAGGED_COMPANY"),
                "detail": str(payload.get("note") or f"{candidate} requires strategic review."),
            }
        )
        break

    return flags


# ---------------------------------------------------------------------------
# Main Filter Logic
# ---------------------------------------------------------------------------

def apply_l0_filter(record: dict, rules: dict) -> dict:
    """
    Run all L0 checks on a single record.
    Returns the record with added l0_result, l0_flags, l0_fail_reason fields.
    """
    meta = record.get("metadata", {})
    jd   = record.get("job_details", {})
    tier = meta.get("tier", "unlisted")

    l0_flags = []       # type: List[str]
    flag_details = []   # type: List[str]
    l0_result      = "PASS"
    l0_fail_reason = None
    l0_fail_detail = None

    # --- L0-1: Domain Exclusion ---
    outcome = check_domain_exclusion(jd, rules)
    if outcome:
        if outcome["result"] == "FAIL":
            l0_result      = "FAIL"
            l0_fail_reason = outcome["reason"]
            l0_fail_detail = outcome["detail"]
            _annotate(record, l0_result, l0_flags, l0_fail_reason, l0_fail_detail, flag_details)
            return record

    # --- L0-2: Seniority ---
    outcome = check_seniority(jd, rules)
    if outcome:
        if outcome["result"] == "FAIL":
            l0_result      = "FAIL"
            l0_fail_reason = outcome["reason"]
            l0_fail_detail = outcome["detail"]
            _annotate(record, l0_result, l0_flags, l0_fail_reason, l0_fail_detail, flag_details)
            return record
        else:  # FLAG
            l0_flags.append(outcome["reason"])
            flag_details.append(outcome["detail"])

    # --- L0-3: Location ---
    outcome = check_location(jd, rules)
    if outcome:
        if outcome["result"] == "FAIL":
            l0_result      = "FAIL"
            l0_fail_reason = outcome["reason"]
            l0_fail_detail = outcome["detail"]
            _annotate(record, l0_result, l0_flags, l0_fail_reason, l0_fail_detail, flag_details)
            return record
        else:  # FLAG
            l0_flags.append(outcome["reason"])
            flag_details.append(outcome["detail"])

    # --- L0-4: Compensation ---
    outcome = check_compensation(jd, tier, rules)
    if outcome:
        if outcome["result"] == "FAIL":
            l0_result      = "FAIL"
            l0_fail_reason = outcome["reason"]
            l0_fail_detail = outcome["detail"]
            _annotate(record, l0_result, l0_flags, l0_fail_reason, l0_fail_detail, flag_details)
            return record
        else:  # FLAG
            l0_flags.append(outcome["reason"])
            flag_details.append(outcome["detail"])

    # --- L0-5: Security Clearance ---
    outcome = check_security_clearance(jd, tier, rules)
    if outcome:
        if outcome["result"] == "FAIL":
            l0_result      = "FAIL"
            l0_fail_reason = outcome["reason"]
            l0_fail_detail = outcome["detail"]
            _annotate(record, l0_result, l0_flags, l0_fail_reason, l0_fail_detail, flag_details)
            return record
        else:  # FLAG
            l0_flags.append(outcome["reason"])
            flag_details.append(outcome["detail"])

    # --- L0-6: Flagged Companies ---
    company_flags = check_flagged_companies(jd, rules)
    for cf in company_flags:
        l0_flags.append(cf["reason"])
        flag_details.append(cf["detail"])

    # If we reach here, record passes (with possible flags)
    if l0_flags:
        l0_result = "FLAG"
    else:
        l0_result = "PASS"

    _annotate(record, l0_result, l0_flags, l0_fail_reason, l0_fail_detail, flag_details)
    return record


def _annotate(
    record: dict,
    l0_result: str,
    l0_flags: List[str],
    l0_fail_reason: Optional[str],
    l0_fail_detail: Optional[str],
    flag_details: List[str],
) -> None:
    """Mutate record in-place to add L0 result fields to metadata."""
    meta = record.setdefault("metadata", {})
    meta["l0_result"]      = l0_result
    meta["l0_flags"]       = l0_flags[:]
    meta["l0_flag_details"] = flag_details[:]
    meta["l0_fail_reason"] = l0_fail_reason
    meta["l0_fail_detail"] = l0_fail_detail
    meta["l0_filtered_at"] = datetime.utcnow().isoformat() + "Z"


# ---------------------------------------------------------------------------
# I/O Helpers
# ---------------------------------------------------------------------------

def load_compiled_file(path: Path) -> Tuple[dict, List[dict]]:
    """Load a compiled _job_listings.json and return (run_metadata, records)."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("run_metadata", {}), data.get("records", [])


def load_jds_directory(jds_dir: Path) -> Tuple[dict, List[dict]]:
    """Load individual JD JSON files from the jds/ directory."""
    records = []
    for jd_file in sorted(jds_dir.glob("*.json")):
        try:
            with open(jd_file, "r", encoding="utf-8") as f:
                obj = json.load(f)
            # Support both bare job_details dicts and full record dicts
            if "job_details" in obj:
                records.append(obj)
            else:
                # Wrap bare JD in a record envelope
                records.append({"metadata": {}, "job_details": obj})
        except (json.JSONDecodeError, IOError) as e:
            print(f"  [WARN] Could not load {jd_file.name}: {e}", file=sys.stderr)
    run_meta = {
        "date": "unknown",
        "source": "jds_directory",
        "total_ingested": len(records),
    }
    return run_meta, records


def write_output(
    path: Path,
    run_metadata: dict,
    records: List[dict],
    filter_meta: dict,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    output = {
        "run_metadata": {**run_metadata, "l0_filter": filter_meta},
        "records": records,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Summary Printing
# ---------------------------------------------------------------------------

def print_summary(
    records: List[dict],
    survivors: List[dict],
    discarded: List[dict],
    run_date: str,
    survivors_path: Path,
    discarded_path: Path,
) -> None:
    total     = len(records)
    n_pass    = sum(1 for r in survivors if r["metadata"]["l0_result"] == "PASS")
    n_flag    = sum(1 for r in survivors if r["metadata"]["l0_result"] == "FLAG")
    n_discard = len(discarded)

    # Tally flags and fail reasons
    from collections import Counter
    flag_counter   = Counter()
    fail_counter   = Counter()
    for r in survivors:
        for flag in r["metadata"].get("l0_flags", []):
            flag_counter[flag] += 1
    for r in discarded:
        reason = r["metadata"].get("l0_fail_reason") or "UNKNOWN"
        fail_counter[reason] += 1

    print()
    print("=" * 60)
    print(f"  L0 FILTER RESULTS — {run_date}")
    print("=" * 60)
    print(f"  Total records processed : {total}")
    print(f"  PASS (clean)            : {n_pass}")
    print(f"  FLAG (proceed w/ flag)  : {n_flag}")
    print(f"  DISCARD (failed L0)     : {n_discard}")
    print()

    if flag_counter:
        print("  Flags on survivors:")
        for flag, count in flag_counter.most_common():
            print(f"    {flag:<40} {count}")
        print()

    if fail_counter:
        print("  Discard breakdown by fail reason:")
        for reason, count in fail_counter.most_common():
            print(f"    {reason:<40} {count}")
        print()

    print(f"  Survivors written to : {survivors_path}")
    print(f"  Discarded written to : {discarded_path}")
    print("=" * 60)
    print()

    # Survivors detail
    if survivors:
        print("  SURVIVORS:")
        for r in survivors:
            m  = r["metadata"]
            jd = r["job_details"]
            result_str = m["l0_result"]
            flags_str  = ", ".join(m.get("l0_flags", [])) or "—"
            tier       = m.get("tier", "?")
            comp       = jd.get("comp_signals", "N/A")
            print(
                f"    [{result_str}] {jd.get('company','?')} | {jd.get('title','?')} "
                f"(Tier {tier}) | {comp}"
            )
            if m.get("l0_flags"):
                print(f"           Flags: {flags_str}")
        print()

    if discarded:
        print("  DISCARDED:")
        for r in discarded:
            m  = r["metadata"]
            jd = r["job_details"]
            print(
                f"    [FAIL:{m.get('l0_fail_reason','?')}] "
                f"{jd.get('company','?')} | {jd.get('title','?')} — "
                f"{m.get('l0_fail_detail','')}"
            )
        print()


def load_json_file(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def run_filter(
    run_date: str,
    data_dir_override: str | None = None,
    *,
    config: dict | None = None,
    profile_slug: str | None = None,
) -> None:
    script_dir = Path(__file__).resolve().parent
    repo_root = script_dir.parent
    config = config or load_config(repo_root)
    activate_profile(config, profile_slug)
    rules = load_machine_l0_rules(config)

    if data_dir_override:
        data_dir = Path(data_dir_override).resolve()
        raw_dir = data_dir / "raw"
        filtered_dir = data_dir / "filtered"
    else:
        raw_dir = resolve_path(config, "raw_dir")
        filtered_dir = resolve_profile_output_dir(config, "filtered_dir")
    compiled_file = raw_dir / f"{run_date}_job_listings.json"
    jds_dir = resolve_path(config, "jds_dir")

    # --- Load records ---
    if compiled_file.exists():
        print(f"[l0_filter] Loading compiled file: {compiled_file.name}")
        run_metadata, records = load_compiled_file(compiled_file)
    elif jds_dir.exists():
        print(f"[l0_filter] Compiled file not found. Loading from jds/: {jds_dir}")
        run_metadata, records = load_jds_directory(jds_dir)
    else:
        print(
            f"[l0_filter] ERROR: Neither {compiled_file} nor {jds_dir} found.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"[l0_filter] {len(records)} records loaded. Applying L0 filters...")

    # --- Apply filter ---
    survivors = []
    discarded = []
    for record in records:
        filtered = apply_l0_filter(record, rules)
        if filtered["metadata"]["l0_result"] == "FAIL":
            discarded.append(filtered)
        else:
            survivors.append(filtered)

    # --- Write outputs ---
    survivors_path = filtered_dir / f"{run_date}_l0_survivors.json"
    discarded_path = filtered_dir / f"{run_date}_l0_discarded.json"

    filter_meta = {
        "filter_version": "1.0",
        "filtered_at": datetime.utcnow().isoformat() + "Z",
        "input_file": str(compiled_file),
        "total_input": len(records),
        "survivors": len(survivors),
        "discarded": len(discarded),
    }

    write_output(survivors_path, run_metadata, survivors, filter_meta)
    write_output(discarded_path, run_metadata, discarded, filter_meta)

    canonical = normalize_legacy_filtered_batches(
        load_json_file(survivors_path),
        load_json_file(discarded_path),
        run_date,
        [str(survivors_path), str(discarded_path)],
    )
    canonical["run"].update(with_profile_metadata(config))
    canonical_path = resolve_profile_output_dir(config, "contracts_dir") / f"{run_date}_filtered_batch_v2.json"
    write_json(canonical_path, canonical)
    update_manifest(
        resolve_profile_output_dir(config, "manifests_dir"),
        run_date,
        "filter",
        "prepared",
        inputs=[survivors_path, discarded_path],
        outputs=[canonical_path],
        metadata=with_profile_metadata(config, {"survivors": len(survivors), "discarded": len(discarded)}),
    )

    # --- Print summary ---
    print_summary(
        records, survivors, discarded,
        run_date, survivors_path, discarded_path,
    )
    print(f"  Canonical batch         : {canonical_path}")


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

def main_with_config(config: dict, run_date: str) -> None:
    run_filter(run_date, config=config)


def main_with_args(run_date: str, data_dir: str | None = None, profile: str | None = None) -> None:
    run_filter(run_date, data_dir, profile_slug=profile)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="L0 Hard Pre-Filter for Career Agent job listings."
    )
    parser.add_argument(
        "--date",
        default=date.today().isoformat(),
        help="Date to process in YYYY-MM-DD format (default: today).",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Root data directory (default: ../data relative to this script).",
    )
    parser.add_argument("--profile", default=None, help="Optional candidate profile override.")
    args = parser.parse_args()
    run_filter(args.date, args.data_dir, profile_slug=args.profile)


if __name__ == "__main__":
    main()
