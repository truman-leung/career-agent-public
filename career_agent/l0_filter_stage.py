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

"""
Own the deterministic L0 filtering stage so the script entrypoint can stay thin.
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import List, Optional, Tuple

from .career_logic import load_machine_l0_rules
from .config import load_config, resolve_path
from .contracts import normalize_legacy_filtered_batches, utc_now_iso, write_json
from .manifest import update_manifest
from .profiles import activate_profile, resolve_profile_output_dir, with_profile_metadata


def normalise(text: str) -> str:
    """Normalize free text before deterministic keyword checks."""
    return re.sub(r"\s+", " ", text.lower().strip()) if text else ""


def contains_any(text: str, keywords: List[str]) -> Optional[str]:
    """Return the first keyword that matches using boundary-aware matching."""
    t = normalise(text)
    for kw in keywords:
        pattern = r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])"
        if re.search(pattern, t):
            return kw
    return None


def parse_salary_cad(jd: dict, rules: dict) -> Tuple[Optional[float], Optional[float], str]:
    """Extract a salary range in CAD so later L0 checks share one parser."""
    salary_min = jd.get("salary_min")
    salary_max = jd.get("salary_max")
    currency = (jd.get("salary_currency") or "").upper()
    comp_str = jd.get("comp_signals") or ""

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

    if comp_str and normalise(comp_str) not in ("not stated", "n/a", "unknown", ""):
        is_cad = bool(re.search(r"\bCAD\b|C\$|CA\$", comp_str, re.IGNORECASE))
        is_usd = bool(re.search(r"\bUSD\b", comp_str, re.IGNORECASE))
        use_usd = is_usd and not is_cad

        number_pattern = re.compile(r"[\d,]+(?:\.\d+)?[KkMm]?", re.IGNORECASE)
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
                value = float(clean) * multiplier
                if value >= 30_000:
                    values.append(value)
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


def check_domain_exclusion(jd: dict, rules: dict) -> Optional[dict]:
    """Discard roles whose company or description matches excluded domains."""
    company = jd.get("company", "")
    desc = jd.get("raw_description", "")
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
    """Reject clearly mismatched seniority and flag ambiguous cases."""
    title = normalise(jd.get("title", ""))
    seniority_signals = jd.get("seniority_signals") or []
    seniority_text = normalise(" ".join(seniority_signals))

    for kw in [normalise(item) for item in rules.get("title_exclude", [])]:
        if kw in title:
            return {
                "result": "FAIL",
                "reason": "SENIORITY_EXCLUSION",
                "detail": f"Title contains excluded seniority keyword: '{kw}'",
            }

    seniority_include = [normalise(item) for item in rules.get("seniority_include", [])]
    title_has_seniority = any(kw in title for kw in seniority_include)
    signals_has_seniority = bool(seniority_signals) and any(
        word in seniority_text for word in seniority_include + ["mid-senior"]
    )

    if not title_has_seniority and not signals_has_seniority:
        return {
            "result": "FLAG",
            "reason": "SENIORITY_AMBIGUOUS",
            "detail": "No acceptable seniority signal found in title or seniority_signals field.",
        }
    return None


def check_location(jd: dict, rules: dict) -> Optional[dict]:
    """Enforce geography/work-authorization constraints before strategist review."""
    location_type = normalise(jd.get("location_type", ""))
    country = (jd.get("country") or "").strip().upper()
    hires_canadians = normalise(jd.get("hires_canadians_signal", ""))
    location_text = normalise(jd.get("location", ""))

    if country in ("", "UNSPECIFIED"):
        if any(
            marker in location_text
            for marker in ["canada", ", on", ", bc", ", ab", ", qc", "toronto", "ontario", "montreal", "vancouver", "calgary"]
        ):
            country = "CA"
        elif any(
            marker in location_text
            for marker in ["united states", ", ca", "new york", "san francisco", "seattle", "chicago", ", tx", ", wa", ", ny"]
        ):
            country = "US"

    if location_type in ("", "unspecified"):
        if "remote" in location_text:
            location_type = "remote"
        elif "hybrid" in location_text:
            location_type = "hybrid"
        elif location_text:
            location_type = "onsite"

    allowed_onsite_country = str(rules.get("location_exclude_onsite_outside", "CA") or "CA").upper()
    if location_type == "onsite" and country not in (allowed_onsite_country, ""):
        return {
            "result": "FAIL",
            "reason": "LOCATION_EXCLUSION",
            "detail": f"On-site role outside Canada (country={country or 'unknown'}, location='{jd.get('location', '')}').",
        }

    if country == "US" and location_type in ("onsite", "hybrid"):
        return {
            "result": "FAIL",
            "reason": "US_ONSITE",
            "detail": "US on-site or hybrid role. No US work authorization.",
        }

    if country == "US" and location_type == "remote" and hires_canadians in ("unknown", ""):
        return {
            "result": "FLAG",
            "reason": "US_REMOTE_CANADIAN_HIRING_UNKNOWN",
            "detail": "US remote role with no Canadian hiring signal. Strategist must verify eligibility.",
        }

    return None


def check_compensation(jd: dict, tier: str, rules: dict) -> Optional[dict]:
    """Apply the deterministic comp floor and lateral-review band checks."""
    del tier
    sal_min, sal_max, source = parse_salary_cad(jd, rules)
    comp_floor_cad = float(rules.get("comp_floor_cad", 135000))
    lateral_range = rules.get("lateral_range_cad", [140000, 155000]) or [140000, 155000]
    lateral_min = float(lateral_range[0])
    lateral_max = float(lateral_range[1])
    comp_review_band_max = float(rules.get("comp_review_band_max_cad", comp_floor_cad + 10000))

    if source == "unstated":
        return {
            "result": "FLAG",
            "reason": "SALARY_UNKNOWN",
            "detail": "Salary not explicitly stated. Strategist should estimate from market signals.",
        }

    if sal_min is not None and sal_min < comp_floor_cad:
        tc_estimate = sal_max if sal_max else sal_min
        in_lateral_range = lateral_min <= tc_estimate <= lateral_max

        if in_lateral_range:
            return {
                "result": "FLAG",
                "reason": "LATERAL_OVERRIDE",
                "detail": (
                    f"TC estimate ~${tc_estimate:,.0f} CAD falls in the lateral review band "
                    f"({lateral_min:,.0f}–{lateral_max:,.0f}). "
                    "Strategist should judge whether the move is justified despite limited comp lift."
                ),
            }

        return {
            "result": "FAIL",
            "reason": "COMP_FLOOR",
            "detail": f"salary_min ~${sal_min:,.0f} CAD is below the ${comp_floor_cad:,.0f} CAD hard floor.",
        }

    if sal_max is not None and lateral_min <= sal_max <= lateral_max:
        return {
            "result": "FLAG",
            "reason": "LATERAL_OVERRIDE",
            "detail": (
                f"TC cap ~${sal_max:,.0f} CAD falls in the lateral review band "
                f"({lateral_min:,.0f}–{lateral_max:,.0f}). "
                "Strategist should judge whether the move is justified despite limited comp lift."
            ),
        }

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
    """Reject hard-clearance requirements and flag expensive Canadian ones."""
    del tier
    clearance_field = normalise(jd.get("security_clearance") or "")
    desc = normalise(jd.get("raw_description") or "")
    combined = f"{clearance_field} {desc}"

    hit = contains_any(combined, [normalise(item) for item in rules.get("clearance_us_discard_keywords", [])])
    if hit:
        return {
            "result": "FAIL",
            "reason": "US_CLEARANCE",
            "detail": f"US security clearance requirement detected: '{hit}'. Not obtainable without US citizenship/PR.",
        }

    hit = contains_any(combined, [normalise(item) for item in rules.get("clearance_canadian_flag_keywords", [])])
    if hit:
        return {
            "result": "FLAG",
            "reason": "CLEARANCE_CANADIAN_TS",
            "detail": f"Canadian high-clearance requirement detected: '{hit}'. Significant process; flag for human review.",
        }

    return None


def apply_l0_filter(record: dict, rules: dict) -> dict:
    """Run all deterministic L0 checks and annotate the record in place."""
    meta = record.get("metadata", {})
    jd = record.get("job_details", {})
    tier = meta.get("tier", "unlisted")

    l0_flags: List[str] = []
    flag_details: List[str] = []
    l0_result = "PASS"
    l0_fail_reason = None
    l0_fail_detail = None

    for outcome in (
        check_domain_exclusion(jd, rules),
        check_seniority(jd, rules),
        check_location(jd, rules),
        check_compensation(jd, tier, rules),
        check_security_clearance(jd, tier, rules),
    ):
        if not outcome:
            continue
        if outcome["result"] == "FAIL":
            l0_result = "FAIL"
            l0_fail_reason = outcome["reason"]
            l0_fail_detail = outcome["detail"]
            _annotate(record, l0_result, l0_flags, l0_fail_reason, l0_fail_detail, flag_details)
            return record
        l0_flags.append(outcome["reason"])
        flag_details.append(outcome["detail"])

    l0_result = "FLAG" if l0_flags else "PASS"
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
    """Persist the L0 outcome in the legacy metadata envelope."""
    meta = record.setdefault("metadata", {})
    meta["l0_result"] = l0_result
    meta["l0_flags"] = l0_flags[:]
    meta["l0_flag_details"] = flag_details[:]
    meta["l0_fail_reason"] = l0_fail_reason
    meta["l0_fail_detail"] = l0_fail_detail
    meta["l0_filtered_at"] = utc_now_iso()


def load_compiled_file(path: Path) -> Tuple[dict, List[dict]]:
    """Load the compiled raw listings file used by the legacy stage wrapper."""
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data.get("run_metadata", {}), data.get("records", [])


def load_jds_directory(jds_dir: Path) -> Tuple[dict, List[dict]]:
    """Load per-job raw JD files when the compiled batch does not exist yet."""
    records = []
    for jd_file in sorted(jds_dir.glob("*.json")):
        try:
            with jd_file.open("r", encoding="utf-8") as handle:
                obj = json.load(handle)
            records.append(obj if "job_details" in obj else {"metadata": {}, "job_details": obj})
        except (json.JSONDecodeError, IOError) as exc:
            print(f"  [WARN] Could not load {jd_file.name}: {exc}", file=sys.stderr)
    run_meta = {"date": "unknown", "source": "jds_directory", "total_ingested": len(records)}
    return run_meta, records


def write_output(path: Path, run_metadata: dict, records: List[dict], filter_meta: dict) -> None:
    """Write the legacy survivors/discarded format consumed by downstream helpers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    output = {"run_metadata": {**run_metadata, "l0_filter": filter_meta}, "records": records}
    with path.open("w", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, ensure_ascii=False)


def print_summary(
    records: List[dict],
    survivors: List[dict],
    discarded: List[dict],
    run_date: str,
    survivors_path: Path,
    discarded_path: Path,
) -> None:
    """Print a human-readable L0 summary for manual pipeline runs."""
    total = len(records)
    n_pass = sum(1 for record in survivors if record["metadata"]["l0_result"] == "PASS")
    n_flag = sum(1 for record in survivors if record["metadata"]["l0_result"] == "FLAG")
    n_discard = len(discarded)

    flag_counter = Counter()
    fail_counter = Counter()
    for record in survivors:
        for flag in record["metadata"].get("l0_flags", []):
            flag_counter[flag] += 1
    for record in discarded:
        fail_counter[record["metadata"].get("l0_fail_reason") or "UNKNOWN"] += 1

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

    if survivors:
        print("  SURVIVORS:")
        for record in survivors:
            meta = record["metadata"]
            jd = record["job_details"]
            flags_str = ", ".join(meta.get("l0_flags", [])) or "—"
            tier = meta.get("tier", "?")
            comp = jd.get("comp_signals", "N/A")
            print(
                f"    [{meta['l0_result']}] {jd.get('company', '?')} | {jd.get('title', '?')} "
                f"(Tier {tier}) | {comp}"
            )
            if meta.get("l0_flags"):
                print(f"           Flags: {flags_str}")
        print()

    if discarded:
        print("  DISCARDED:")
        for record in discarded:
            meta = record["metadata"]
            jd = record["job_details"]
            print(
                f"    [FAIL:{meta.get('l0_fail_reason', '?')}] {jd.get('company', '?')} | "
                f"{jd.get('title', '?')} — {meta.get('l0_fail_detail', '')}"
            )
        print()


def load_json_file(path: Path) -> dict:
    """Load a JSON payload without coupling callers to a script-local helper."""
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def run_filter(
    run_date: str,
    data_dir_override: str | None = None,
    *,
    config: dict | None = None,
    profile_slug: str | None = None,
) -> None:
    """Run the full L0 stage while keeping the legacy wrapper interface stable."""
    repo_root = Path(__file__).resolve().parent.parent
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

    if compiled_file.exists():
        print(f"[l0_filter] Loading compiled file: {compiled_file.name}")
        run_metadata, records = load_compiled_file(compiled_file)
    elif jds_dir.exists():
        print(f"[l0_filter] Compiled file not found. Loading from jds/: {jds_dir}")
        run_metadata, records = load_jds_directory(jds_dir)
    else:
        print(f"[l0_filter] ERROR: Neither {compiled_file} nor {jds_dir} found.", file=sys.stderr)
        raise SystemExit(1)

    print(f"[l0_filter] {len(records)} records loaded. Applying L0 filters...")

    survivors = []
    discarded = []
    for record in records:
        filtered = apply_l0_filter(record, rules)
        if filtered["metadata"]["l0_result"] == "FAIL":
            discarded.append(filtered)
        else:
            survivors.append(filtered)

    survivors_path = filtered_dir / f"{run_date}_l0_survivors.json"
    discarded_path = filtered_dir / f"{run_date}_l0_discarded.json"
    filter_meta = {
        "filter_version": "1.0",
        "filtered_at": utc_now_iso(),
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

    print_summary(records, survivors, discarded, run_date, survivors_path, discarded_path)
    print(f"  Canonical batch         : {canonical_path}")


def main_with_config(config: dict, run_date: str) -> None:
    """Support the unified CLI path without re-parsing arguments."""
    run_filter(run_date, config=config)


def main_with_args(run_date: str, data_dir: str | None = None, profile: str | None = None) -> None:
    """Support legacy direct script invocation with explicit arguments."""
    run_filter(run_date, data_dir, profile_slug=profile)


def main(argv: list[str] | None = None) -> None:
    """Provide a stable CLI entrypoint for the wrapper script."""
    parser = argparse.ArgumentParser(description="L0 Hard Pre-Filter for Career Agent job listings.")
    parser.add_argument("--date", default=date.today().isoformat(), help="Date to process in YYYY-MM-DD format (default: today).")
    parser.add_argument("--data-dir", default=None, help="Root data directory override.")
    parser.add_argument("--profile", default=None, help="Optional candidate profile override.")
    args = parser.parse_args(argv)
    run_filter(args.date, args.data_dir, profile_slug=args.profile)
