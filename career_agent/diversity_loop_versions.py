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

import argparse
import json
from dataclasses import asdict, dataclass
from itertools import combinations
from typing import Dict, Iterable, List, Sequence


EXPECTED_PROFILE_COUNTS = {
    "default": 3,
    "example": 3,
    "example": 2,
}

REQUIRED_ATS_FAMILIES = frozenset({"workday", "lever", "ashby_or_greenhouse", "vanity_or_generic"})
IMMUTABLE_VERSION_IDS = frozenset({"balanced_v1", "fit_focus_v1", "negative_focus_v1"})


@dataclass(frozen=True)
class DiversityLoopSpec:
    """Describe one smoke-test packet [loop spec] in the diversity matrix."""

    version: str
    profile: str
    label: str
    url: str
    company_slug: str
    ats_family: str
    case_kind: str


@dataclass(frozen=True)
class DiversityLoopVersion:
    """Group one immutable smoke-test matrix [loop version] and its metadata."""

    version: str
    description: str
    specs: tuple[DiversityLoopSpec, ...]

    @property
    def packet_count(self) -> int:
        return len(self.specs)


def _build_version(version: str, description: str, rows: Sequence[dict[str, str]]) -> DiversityLoopVersion:
    """Build a typed diversity-loop version [loop version] from inline row data."""

    specs = tuple(DiversityLoopSpec(version=version, **row) for row in rows)
    return DiversityLoopVersion(version=version, description=description, specs=specs)


VERSION_REGISTRY: Dict[str, DiversityLoopVersion] = {
    "balanced_v1": _build_version(
        "balanced_v1",
        "Historical baseline smoke matrix across ATS families and mixed profile/company fit.",
        (
            {
                "profile": "default",
                "label": "identity_ashby",
                "url": "https://jobs.ashbyhq.com/1password",
                "company_slug": "1password",
                "ats_family": "ashby",
                "case_kind": "match",
            },
            {
                "profile": "default",
                "label": "travel_platform_lever",
                "url": "https://jobs.lever.co/plusgrade",
                "company_slug": "plusgrade",
                "ats_family": "lever",
                "case_kind": "match",
            },
            {
                "profile": "default",
                "label": "ai_native_ashby",
                "url": "https://jobs.ashbyhq.com/cohere",
                "company_slug": "cohere",
                "ats_family": "ashby",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "pharma_workday",
                "url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers",
                "company_slug": "sanofi",
                "ats_family": "workday",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "life_sciences_vanity",
                "url": "https://careers.veeva.com/",
                "company_slug": "veeva",
                "ats_family": "vanity",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "public_safety_net",
                "url": "https://www.wsib.ca/en/careers",
                "company_slug": "wsib",
                "ats_family": "vanity",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "healthtech_ai_platform",
                "url": "https://www.benchsci.com/careers",
                "company_slug": "benchsci",
                "ats_family": "vanity",
                "case_kind": "mixed",
            },
            {
                "profile": "example",
                "label": "public_digital_health",
                "url": "https://www.ontariohealth.ca/careers",
                "company_slug": "ontariohealth",
                "ats_family": "vanity",
                "case_kind": "match",
            },
        ),
    ),
    "fit_focus_v1": _build_version(
        "fit_focus_v1",
        "Mostly positive profile/company matches with ATS diversity and repeatable vanity cases.",
        (
            {
                "profile": "default",
                "label": "identity_workday",
                "url": "https://okta.wd1.myworkdayjobs.com/OktaCareers",
                "company_slug": "okta",
                "ats_family": "workday",
                "case_kind": "match",
            },
            {
                "profile": "default",
                "label": "security_workday",
                "url": "https://proofpoint.wd5.myworkdayjobs.com/ProofpointCareers",
                "company_slug": "proofpoint",
                "ats_family": "workday",
                "case_kind": "match",
            },
            {
                "profile": "default",
                "label": "fintech_vanity_ashby",
                "url": "https://www.wealthsimple.com/en-ca/careers",
                "company_slug": "wealthsimple",
                "ats_family": "vanity_ashby",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "pharma_workday",
                "url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers",
                "company_slug": "sanofi",
                "ats_family": "workday",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "life_sciences_vanity",
                "url": "https://careers.veeva.com/",
                "company_slug": "veeva",
                "ats_family": "vanity",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "public_digital_health",
                "url": "https://www.ontariohealth.ca/careers",
                "company_slug": "ontariohealth",
                "ats_family": "vanity",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "healthtech_ai_platform_lever",
                "url": "https://jobs.lever.co/benchsci",
                "company_slug": "benchsci",
                "ats_family": "lever",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "public_safety_net",
                "url": "https://www.wsib.ca/en/careers",
                "company_slug": "wsib",
                "ats_family": "vanity",
                "case_kind": "match",
            },
        ),
    ),
    "negative_focus_v1": _build_version(
        "negative_focus_v1",
        "Deliberate profile/company mismatches and negative routing cases with ATS diversity preserved.",
        (
            {
                "profile": "default",
                "label": "public_digital_health_mismatch",
                "url": "https://www.ontariohealth.ca/careers",
                "company_slug": "ontariohealth",
                "ats_family": "vanity",
                "case_kind": "mismatch",
            },
            {
                "profile": "default",
                "label": "public_safety_net_mismatch",
                "url": "https://www.wsib.ca/en/careers",
                "company_slug": "wsib",
                "ats_family": "vanity",
                "case_kind": "mismatch",
            },
            {
                "profile": "default",
                "label": "security_workday_mismatch",
                "url": "https://proofpoint.wd5.myworkdayjobs.com/ProofpointCareers",
                "company_slug": "proofpoint",
                "ats_family": "workday",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "identity_ashby_mismatch",
                "url": "https://jobs.ashbyhq.com/1password",
                "company_slug": "1password",
                "ats_family": "ashby",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "ai_native_ashby_mismatch",
                "url": "https://jobs.ashbyhq.com/cohere",
                "company_slug": "cohere",
                "ats_family": "ashby",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "travel_platform_lever_mismatch",
                "url": "https://jobs.lever.co/plusgrade",
                "company_slug": "plusgrade",
                "ats_family": "lever",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "identity_workday_mismatch",
                "url": "https://okta.wd1.myworkdayjobs.com/OktaCareers",
                "company_slug": "okta",
                "ats_family": "workday",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "commerce_greenhouse_mismatch",
                "url": "https://www.shopify.com/careers",
                "company_slug": "shopify",
                "ats_family": "vanity_greenhouse",
                "case_kind": "mismatch",
            },
        ),
    ),
    "fit_focus_v2": _build_version(
        "fit_focus_v2",
        "Mostly positive profile/company matches with ATS diversity and Okta routed through its public careers hub.",
        (
            {
                "profile": "default",
                "label": "identity_public_careers",
                "url": "https://www.okta.com/company/careers/job-listing/",
                "company_slug": "okta",
                "ats_family": "vanity",
                "case_kind": "match",
            },
            {
                "profile": "default",
                "label": "security_workday",
                "url": "https://proofpoint.wd5.myworkdayjobs.com/ProofpointCareers",
                "company_slug": "proofpoint",
                "ats_family": "workday",
                "case_kind": "match",
            },
            {
                "profile": "default",
                "label": "fintech_vanity_ashby",
                "url": "https://www.wealthsimple.com/en-ca/careers",
                "company_slug": "wealthsimple",
                "ats_family": "vanity_ashby",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "pharma_workday",
                "url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers",
                "company_slug": "sanofi",
                "ats_family": "workday",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "life_sciences_vanity",
                "url": "https://careers.veeva.com/",
                "company_slug": "veeva",
                "ats_family": "vanity",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "public_digital_health",
                "url": "https://www.ontariohealth.ca/careers",
                "company_slug": "ontariohealth",
                "ats_family": "vanity",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "healthtech_ai_platform_lever",
                "url": "https://jobs.lever.co/benchsci",
                "company_slug": "benchsci",
                "ats_family": "lever",
                "case_kind": "match",
            },
            {
                "profile": "example",
                "label": "public_safety_net",
                "url": "https://www.wsib.ca/en/careers",
                "company_slug": "wsib",
                "ats_family": "vanity",
                "case_kind": "match",
            },
        ),
    ),
    "negative_focus_v2": _build_version(
        "negative_focus_v2",
        "Deliberate profile/company mismatches with Okta routed through its public careers hub and ATS diversity preserved.",
        (
            {
                "profile": "default",
                "label": "public_digital_health_mismatch",
                "url": "https://www.ontariohealth.ca/careers",
                "company_slug": "ontariohealth",
                "ats_family": "vanity",
                "case_kind": "mismatch",
            },
            {
                "profile": "default",
                "label": "public_safety_net_mismatch",
                "url": "https://www.wsib.ca/en/careers",
                "company_slug": "wsib",
                "ats_family": "vanity",
                "case_kind": "mismatch",
            },
            {
                "profile": "default",
                "label": "security_workday_mismatch",
                "url": "https://proofpoint.wd5.myworkdayjobs.com/ProofpointCareers",
                "company_slug": "proofpoint",
                "ats_family": "workday",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "identity_ashby_mismatch",
                "url": "https://jobs.ashbyhq.com/1password",
                "company_slug": "1password",
                "ats_family": "ashby",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "ai_native_ashby_mismatch",
                "url": "https://jobs.ashbyhq.com/cohere",
                "company_slug": "cohere",
                "ats_family": "ashby",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "travel_platform_lever_mismatch",
                "url": "https://jobs.lever.co/plusgrade",
                "company_slug": "plusgrade",
                "ats_family": "lever",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "identity_public_careers_mismatch",
                "url": "https://www.okta.com/company/careers/job-listing/",
                "company_slug": "okta",
                "ats_family": "vanity",
                "case_kind": "mismatch",
            },
            {
                "profile": "example",
                "label": "commerce_greenhouse_mismatch",
                "url": "https://www.shopify.com/careers",
                "company_slug": "shopify",
                "ats_family": "vanity_greenhouse",
                "case_kind": "mismatch",
            },
        ),
    ),
}

VERSION_ORDER = tuple(VERSION_REGISTRY.keys())


def list_versions() -> List[DiversityLoopVersion]:
    """Return the registered diversity-loop versions [loop registry] in deterministic order."""

    return [VERSION_REGISTRY[version_id] for version_id in VERSION_ORDER]


def get_version(version_id: str) -> DiversityLoopVersion:
    """Look up one diversity-loop version [loop version] or raise a helpful error."""

    try:
        return VERSION_REGISTRY[version_id]
    except KeyError as exc:
        raise KeyError(f"Unknown diversity loop version: {version_id}") from exc


def _coverage_flags(specs: Iterable[DiversityLoopSpec]) -> set[str]:
    """Summarize matrix coverage [coverage flags] so validation can catch accidental gaps."""

    coverage: set[str] = set()
    for spec in specs:
        family = spec.ats_family
        if family == "workday":
            coverage.add("workday")
        if family == "lever":
            coverage.add("lever")
        if family in {"ashby", "greenhouse", "vanity_ashby", "vanity_greenhouse"}:
            coverage.add("ashby_or_greenhouse")
        if family.startswith("vanity") or family == "generic":
            coverage.add("vanity_or_generic")
    return coverage


def shared_company_slug_count(left: DiversityLoopVersion, right: DiversityLoopVersion) -> int:
    """Measure how much company overlap [shared coverage] two loop versions have."""

    left_companies = {spec.company_slug for spec in left.specs}
    right_companies = {spec.company_slug for spec in right.specs}
    return len(left_companies & right_companies)


def _version_family(version_id: str) -> str:
    """Collapse version ids into their family stem [family id] so v1/v2 variants can coexist."""

    return version_id.rsplit("_v", 1)[0] if "_v" in version_id else version_id


def validate_registry(registry: Dict[str, DiversityLoopVersion] | None = None) -> List[str]:
    """Check the diversity-loop registry [registry validation] for coverage, counts, and immutability drift."""

    registry = registry or VERSION_REGISTRY
    errors: List[str] = []

    for version_id, version in registry.items():
        if version.packet_count != 8:
            errors.append(f"{version_id}: expected 8 specs, found {version.packet_count}")
        profile_counts: Dict[str, int] = {}
        profile_url_pairs = set()
        company_slugs = set()
        for spec in version.specs:
            profile_counts[spec.profile] = profile_counts.get(spec.profile, 0) + 1
            profile_url_pair = (spec.profile, spec.url)
            if profile_url_pair in profile_url_pairs:
                errors.append(f"{version_id}: duplicate profile/url pair {profile_url_pair}")
            profile_url_pairs.add(profile_url_pair)
            company_slugs.add(spec.company_slug)
            if spec.case_kind not in {"match", "mixed", "mismatch"}:
                errors.append(f"{version_id}: unsupported case_kind {spec.case_kind}")
        if profile_counts != EXPECTED_PROFILE_COUNTS:
            errors.append(f"{version_id}: unexpected profile distribution {profile_counts}")
        missing_coverage = REQUIRED_ATS_FAMILIES - _coverage_flags(version.specs)
        if missing_coverage:
            errors.append(f"{version_id}: missing ATS coverage {sorted(missing_coverage)}")
        if len(company_slugs) != version.packet_count:
            errors.append(f"{version_id}: company slugs must be unique within the version")

    for left_id, right_id in combinations(registry, 2):
        left = registry[left_id]
        right = registry[right_id]
        if _version_family(left_id) == _version_family(right_id):
            continue
        shared_count = shared_company_slug_count(left, right)
        if shared_count > 5:
            errors.append(
                f"{left_id}/{right_id}: shared company overlap {shared_count} exceeds repeatability threshold"
            )

    if not IMMUTABLE_VERSION_IDS.issubset(registry.keys()):
        errors.append("registry is missing one or more immutable baseline version ids")

    return errors


def serialize_specs(version_id: str) -> List[dict[str, str]]:
    """Turn one loop version back into JSON-friendly row data [serialized specs]."""

    return [asdict(spec) for spec in get_version(version_id).specs]


def _build_parser() -> argparse.ArgumentParser:
    """Build the tiny CLI argument parser [parser] used to inspect the diversity-loop registry."""

    parser = argparse.ArgumentParser(description="Inspect diversity loop version definitions.")
    parser.add_argument("--list-versions", action="store_true", help="Print all available versions.")
    parser.add_argument("--list-version-ids", action="store_true", help="Print version ids only.")
    parser.add_argument("--version", help="Specific diversity loop version id.")
    parser.add_argument(
        "--emit-specs",
        action="store_true",
        help="Emit tab-separated spec rows for the selected version.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON instead of plain text where applicable.",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate the checked-in registry and exit non-zero on error.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Provide a command-line view [command-line interface] of the diversity-loop registry for operators and tests."""

    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.validate:
        errors = validate_registry()
        if errors:
            for error in errors:
                print(error)
            return 1
        print("ok")
        return 0

    if args.list_version_ids:
        for version_id in VERSION_ORDER:
            print(version_id)
        return 0

    if args.list_versions:
        payload = [
            {
                "version": version.version,
                "packet_count": version.packet_count,
                "description": version.description,
            }
            for version in list_versions()
        ]
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            for item in payload:
                print(f'{item["version"]}\t{item["packet_count"]}\t{item["description"]}')
        return 0

    if args.emit_specs:
        if not args.version:
            parser.error("--emit-specs requires --version")
        specs = serialize_specs(args.version)
        if args.json:
            print(json.dumps(specs, indent=2))
        else:
            for spec in specs:
                print(
                    "\t".join(
                        [
                            spec["profile"],
                            spec["label"],
                            spec["url"],
                            spec["company_slug"],
                            spec["ats_family"],
                            spec["case_kind"],
                        ]
                    )
                )
        return 0

    if args.version:
        version = get_version(args.version)
        print(json.dumps({"version": version.version, "description": version.description}, indent=2))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
