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

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence, Tuple

from .contracts import write_json
from .evidence_selection import (
    calibration_metrics,
    choose_recommended_budget,
    default_calibration_budget_ladder,
    normalize_model_family_and_band,
)
from .llm import invoke_backend
from .prompting import strip_json_fences
from .profiles import active_profile, resolve_profile_output_dir, with_profile_metadata
from .strategist_service import prepare_strategist_input


Evaluator = Callable[[str, str, str, str, int, int, float], str]

DEFAULT_BENCHMARK_TARGETS: List[Tuple[str, str]] = [
    ("Instacart", "Senior Product Manager, Fraud & Trust"),
    ("Example Company", "Technical Product Manager (Canada/Remote)"),
    ("GitLab", "Principal Product Manager, AI Control Plane and Guardrails"),
    ("Wealthsimple", "Senior Product Manager, Activities & Balances"),
    ("CIBC", "Senior Manager - Open Banking"),
    ("Marqeta", "Senior Product Manager - Dashboard & Enterprise Operational Platforms"),
    ("GitHub", "Senior Product Manager"),
    ("Harness", "Senior Product Manager, Code"),
    ("Gusto", "Principal Product Manager, Tax Platform"),
    ("Clio", "Senior Product Manager, Manage"),
    ("Stripe", "Product Manager, Banking as a Service"),
    ("MDA Space", "SAR Payload Product Manager"),
]


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80] or "model"


def _evaluate_prompt(
    backend: str,
    model_name: str,
    system_prompt: str,
    user_message: str,
    timeout_seconds: int,
    max_output_tokens: int,
    evaluator: Evaluator,
) -> Dict[str, Any]:
    response_text = evaluator(
        backend,
        model_name,
        system_prompt,
        user_message,
        timeout_seconds,
        max_output_tokens,
        0.0,
    )
    return json.loads(strip_json_fences(response_text))


def _select_benchmark_jobs(prepared: Dict[str, Any], benchmark_targets: Sequence[Tuple[str, str]]) -> List[Dict[str, Any]]:
    target_set = {(company.casefold(), title.casefold()) for company, title in benchmark_targets}
    selected = [
        job
        for job in prepared["jobs"]
        if (str(job.get("company") or "").casefold(), str(job.get("title") or "").casefold()) in target_set
    ]
    selected.sort(key=lambda item: (str(item.get("company") or ""), str(item.get("title") or "")))
    return selected


def _job_output_summary(job: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    evaluation = payload.get("evaluation", {})
    return {
        "canonical_record_id": job["canonical_record_id"],
        "company": job.get("company"),
        "title": job.get("title"),
        "evaluation": evaluation,
    }


def _render_calibration_markdown(report_payload: Dict[str, Any]) -> str:
    lines = [
        f"# Evidence Budget Calibration - {report_payload['run_date']}",
        "",
        f"- Backend: `{report_payload['backend']}`",
        f"- Model: `{report_payload['model_name']}`",
        f"- Benchmark jobs found: {report_payload['benchmark_job_count']}",
        (
            f"- Recommended budget: `{report_payload['recommended_budget_chars']}`"
            if report_payload.get("recommended_budget_chars") is not None
            else "- Recommended budget: manual review required"
        ),
        "",
        "## Budget Results",
        "",
        "| Budget | Rec Matches | Alignment Matches | Median Match Delta | Median Win Delta | APPLY->SKIP | Strong-Fit Coverage Misses |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for result in report_payload.get("budget_results", []):
        metrics = result.get("metrics", {})
        lines.append(
            "| "
            + " | ".join(
                [
                    str(result["budget_chars"]),
                    str(metrics.get("recommendation_match_count", 0)),
                    str(metrics.get("career_alignment_match_count", 0)),
                    str(metrics.get("median_match_score_delta", 0.0)),
                    str(metrics.get("median_win_probability_delta", 0.0)),
                    str(metrics.get("apply_to_skip_count", 0)),
                    str(metrics.get("strong_fit_uncovered_family_count", 0)),
                ]
            )
            + " |"
        )

    if report_payload.get("recommended_budget_chars") is None:
        lines.extend(
            [
                "",
                "## Outcome",
                "",
                "No tested budget satisfied the calibration thresholds. Review the recorded failure cases and consider a larger budget or model-specific override.",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "## Outcome",
                "",
                f"The smallest passing budget was `{report_payload['recommended_budget_chars']}` characters.",
            ]
        )

    lines.extend(["", "## Failure Cases", ""])
    failure_cases = report_payload.get("failure_cases", [])
    if not failure_cases:
        lines.append("No failure cases recorded.")
    else:
        for case in failure_cases:
            lines.append(
                f"- `{case['budget_chars']}` chars: {case['company']} / {case['title']} - {case['reason']}"
            )
    return "\n".join(lines) + "\n"


def calibrate_evidence_budget(
    config: Dict[str, Any],
    run_date: str,
    backend: str,
    model_name: str,
    *,
    benchmark_targets: Sequence[Tuple[str, str]] | None = None,
    evaluator: Evaluator = invoke_backend,
) -> Dict[str, Path]:
    benchmark_targets = list(benchmark_targets or DEFAULT_BENCHMARK_TARGETS)

    full_prepared = prepare_strategist_input(
        config,
        run_date,
        backend=backend,
        model_name=model_name,
        evidence_prompt_mode="full",
    )
    benchmark_jobs = _select_benchmark_jobs(full_prepared, benchmark_targets)
    if not benchmark_jobs:
        raise ValueError(f"No benchmark jobs found for {run_date}")

    timeout_seconds = int(config["strategist"]["timeout_seconds"])
    max_output_tokens = int(config["strategist"]["max_output_tokens"])

    baseline_payloads: List[Dict[str, Any]] = []
    baseline_by_id: Dict[str, Dict[str, Any]] = {}
    for job in benchmark_jobs:
        payload = _evaluate_prompt(
            backend,
            model_name,
            full_prepared["system_prompt"],
            job["user_message"],
            timeout_seconds,
            max_output_tokens,
            evaluator,
        )
        baseline_payloads.append(payload)
        baseline_by_id[job["canonical_record_id"]] = payload

    normalized = normalize_model_family_and_band(model_name)
    budget_ladder = default_calibration_budget_ladder(model_name, normalized.get("family"))
    budget_results: List[Dict[str, Any]] = []
    failure_cases: List[Dict[str, Any]] = []

    for budget_chars in budget_ladder:
        selected_prepared = prepare_strategist_input(
            config,
            run_date,
            backend=backend,
            model_name=model_name,
            evidence_prompt_mode="selected",
            budget_override_chars=budget_chars,
        )
        selected_jobs = _select_benchmark_jobs(selected_prepared, benchmark_targets)
        candidate_payloads: List[Dict[str, Any]] = []
        selection_payloads: List[Dict[str, Any]] = []
        for job in selected_jobs:
            payload = _evaluate_prompt(
                backend,
                model_name,
                selected_prepared["system_prompt"],
                job["user_message"],
                timeout_seconds,
                max_output_tokens,
                evaluator,
            )
            candidate_payloads.append(payload)
            selection_payloads.append(job["selected_evidence"])

            baseline = baseline_by_id[job["canonical_record_id"]]
            baseline_eval = baseline.get("evaluation", {})
            candidate_eval = payload.get("evaluation", {})
            uncovered = ((job["selected_evidence"].get("selection_debug") or {}).get("uncovered_required_families") or [])
            if baseline_eval.get("apply_recommendation") != candidate_eval.get("apply_recommendation"):
                failure_cases.append(
                    {
                        "budget_chars": budget_chars,
                        "canonical_record_id": job["canonical_record_id"],
                        "company": job.get("company"),
                        "title": job.get("title"),
                        "reason": f"recommendation changed {baseline_eval.get('apply_recommendation')} -> {candidate_eval.get('apply_recommendation')}",
                    }
                )
            elif uncovered and baseline_eval.get("apply_recommendation") in {"APPLY", "CONDITIONAL"}:
                failure_cases.append(
                    {
                        "budget_chars": budget_chars,
                        "canonical_record_id": job["canonical_record_id"],
                        "company": job.get("company"),
                        "title": job.get("title"),
                        "reason": f"uncovered required families: {', '.join(uncovered)}",
                    }
                )

        metrics = calibration_metrics(baseline_payloads, candidate_payloads, selection_payloads)
        budget_results.append(
            {
                "budget_chars": budget_chars,
                "selection_mode": "selected",
                "metrics": metrics,
                "selection_summaries": [
                    {
                        "canonical_record_id": payload["canonical_record_id"],
                        "used_chars": job["selected_evidence"]["used_chars"],
                        "used_chars_total_context": job["selected_evidence"]["used_chars_total_context"],
                        "uncovered_required_families": (
                            (job["selected_evidence"].get("selection_debug") or {}).get("uncovered_required_families") or []
                        ),
                    }
                    for job, payload in zip(selected_jobs, candidate_payloads)
                ],
            }
        )

    recommended = choose_recommended_budget(budget_results)
    recommended_budget_chars = recommended["budget_chars"] if recommended else None
    reports_dir = resolve_profile_output_dir(config, "reports_dir") / "calibration"
    reports_dir.mkdir(parents=True, exist_ok=True)
    base_name = f"{run_date}_{backend}_{_slugify(model_name)}_evidence_budget_calibration"
    json_path = reports_dir / f"{base_name}.json"
    markdown_path = reports_dir / f"{base_name}.md"

    report_payload = {
        "run_date": run_date,
        "backend": backend,
        "model_name": model_name,
        **with_profile_metadata(config),
        "normalized_model_family": normalized.get("family"),
        "normalized_parameter_band": normalized.get("parameter_band"),
        "benchmark_targets": [{"company": company, "title": title} for company, title in benchmark_targets],
        "benchmark_job_count": len(benchmark_jobs),
        "baseline_prompt_mode": "full",
        "budget_results": budget_results,
        "recommended_budget_chars": recommended_budget_chars,
        "manual_review_required": recommended is None,
        "failure_cases": failure_cases,
        "baseline_summaries": [_job_output_summary(job, baseline_by_id[job["canonical_record_id"]]) for job in benchmark_jobs],
    }
    write_json(json_path, report_payload)
    markdown_path.write_text(_render_calibration_markdown(report_payload), encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path}
