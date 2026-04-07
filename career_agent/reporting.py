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

import html
import json
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

from .contracts import to_legacy_evaluated_records, utc_now_iso, write_json


def _score_text(score: Any) -> str:
    """Format an optional numeric score [score text] the same way in markdown and HTML reports."""

    return "N/A" if score is None else f"{float(score):.3f}".rstrip("0").rstrip(".")


def _sorted_records(batch: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Sort job records into the shared display order [report order] used by all report views."""

    return sorted(
        batch.get("records", []),
        key=lambda record: (
            record.get("evaluation", {}).get("rank") is None,
            record.get("evaluation", {}).get("rank") or 999,
            -(float(record.get("evaluation", {}).get("strategic_score") or -1)),
            record.get("source_metadata", {}).get("priority") is False,
            record.get("source_metadata", {}).get("ingested_at") or "",
            record.get("record_id") or "",
        ),
    )


def _evaluated_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keep only records that passed L0 and finished evaluation [evaluated records]."""

    return [
        record
        for record in records
        if record.get("l0", {}).get("result") in {"PASS", "FLAG"} and record.get("evaluation", {}).get("status") == "evaluated"
    ]


def _dedupe_preserve_order(values: List[str]) -> List[str]:
    """Remove repeated bullet text [dedupe] without changing its reading order."""

    seen = set()
    ordered: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        ordered.append(text)
    return ordered


def _fit_points(evaluation: Dict[str, Any]) -> List[str]:
    """Turn structured matched-competency data [fit evidence] into readable fit bullets."""

    points: List[str] = []
    for competency in evaluation.get("matched_competencies", []):
        evidence = str(competency.get("evidence") or "").strip()
        if not evidence:
            continue
        requirement = str(competency.get("requirement") or "Relevant fit").strip()
        category = str(competency.get("category") or "uncategorized").strip()
        points.append(
            f"{requirement} [{category}, score {_score_text(competency.get('score'))}]: {evidence}"
        )
    return _dedupe_preserve_order(points)


def _gap_points(evaluation: Dict[str, Any]) -> List[str]:
    """Turn structured gap data [gap evidence] into the readable gap bullets shown in reports."""

    points: List[str] = []
    for competency in evaluation.get("matched_competencies", []):
        gap = str(competency.get("gap") or "").strip()
        if not gap:
            continue
        requirement = str(competency.get("requirement") or "Requirement").strip()
        points.append(f"{requirement}: {gap}")
    points.extend([str(item).strip() for item in evaluation.get("gap_analysis", []) if str(item or "").strip()])
    return _dedupe_preserve_order(points)


def render_markdown(batch: Dict[str, Any], run_date: str) -> str:
    """Build the main strategic review document [markdown report] used in normal operator review."""

    records = _sorted_records(batch)
    evaluated = _evaluated_records(records)
    ranked = [record for record in evaluated if record.get("evaluation", {}).get("rank") is not None]
    near_misses = [record for record in evaluated if record.get("evaluation", {}).get("rank") is None]
    flagged = [record for record in records if record.get("l0", {}).get("flags")]
    discarded = [record for record in records if record.get("l0", {}).get("result") == "FAIL"]
    top = ranked[0] if ranked else None

    profile_slug = batch.get("run", {}).get("profile_slug")
    profile_display_name = batch.get("run", {}).get("profile_display_name")
    lines = [f"# Strategic Review — {run_date}"]
    if profile_display_name or profile_slug:
        label = profile_display_name or profile_slug
        slug_suffix = f" (`{profile_slug}`)" if profile_slug and profile_display_name else ""
        lines.extend(["", f"- Profile: {label}{slug_suffix}"])
    lines.extend(["", "## Run Summary"])
    lines.append(f"- Records evaluated: {len(records)}")
    lines.append(f"- Evaluated: {len(evaluated)}")
    lines.append(f"- Ranked: {len(ranked)}")
    lines.append(f"- Near Misses: {len(near_misses)}")
    lines.append(f"- Flagged: {len(flagged)}")
    lines.append(f"- Discarded: {len(discarded)}")
    lines.append("")

    lines.append("## Top Recommendation")
    if not top:
        lines.append("No ranked roles available.")
        return "\n".join(lines).strip() + "\n"

    job = top["job"]
    evaluation = top["evaluation"]
    lines.append(f"### [Rank {evaluation.get('rank')}] {job.get('company')} — {job.get('title')}")
    lines.append(f"- Strategic Score: {_score_text(evaluation.get('strategic_score'))}")
    lines.append(f"- Match Score: {_score_text(evaluation.get('match_score'))}")
    lines.append(f"- Tier: {top.get('source_metadata', {}).get('tier', 'unlisted')}")
    lines.append(f"- L0 Result: {top.get('l0', {}).get('result')}")
    if top.get("l0", {}).get("flags"):
        lines.append(f"- L0 Flags: {', '.join(top['l0']['flags'])}")
    lines.append("")
    lines.append("#### Why This Role")
    lines.append(evaluation.get("summary") or "No summary provided.")
    lines.append("")
    lines.append("#### Application Strategy")
    lines.append(evaluation.get("action_item") or "No action item provided.")
    lines.append("")

    if evaluation.get("matched_competencies"):
        lines.append("#### Gap Analysis")
        lines.append("| Requirement | Category | Score | Evidence | Gap |")
        lines.append("|---|---|---|---|---|")
        for competency in evaluation["matched_competencies"]:
            lines.append(
                f"| {competency.get('requirement', '')} | {competency.get('category', '')} | "
                f"{_score_text(competency.get('score'))} | {competency.get('evidence', '')} | {competency.get('gap') or 'N/A'} |"
            )
        lines.append("")

    if len(ranked) > 1:
        lines.append("## Other Ranked Roles")
        for record in ranked[1:]:
            job = record["job"]
            evaluation = record["evaluation"]
            lines.append(
                f"- [Rank {evaluation.get('rank')}] {job.get('company')} — {job.get('title')} "
                f"(Strategic {_score_text(evaluation.get('strategic_score'))}, Match {_score_text(evaluation.get('match_score'))})"
            )
        lines.append("")

    if near_misses:
        lines.append("## Near Misses")
        for record in near_misses:
            job = record["job"]
            evaluation = record["evaluation"]
            lines.append(
                f"- {job.get('company')} — {job.get('title')} "
                f"(Strategic {_score_text(evaluation.get('strategic_score'))}, Match {_score_text(evaluation.get('match_score'))})"
            )
        lines.append("")

    if flagged:
        lines.append("## Flagged for Review")
        for record in flagged:
            lines.append(
                f"- {record['job'].get('company')} — {record['job'].get('title')}: "
                f"{', '.join(record.get('l0', {}).get('flags', []))}"
            )
        lines.append("")

    if discarded:
        lines.append("## Discarded")
        for record in discarded:
            lines.append(
                f"- {record['job'].get('company')} — {record['job'].get('title')}: "
                f"{record.get('l0', {}).get('fail_reason')}"
            )
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def render_fit_gap_markdown(batch: Dict[str, Any], run_date: str) -> str:
    """Build the expanded fit-gap document [fit-gap report] for deeper job-by-job review."""

    records = _sorted_records(batch)
    evaluated = _evaluated_records(records)

    lines = [f"# Fit and Gap Analysis — {run_date}", ""]
    profile_slug = batch.get("run", {}).get("profile_slug")
    profile_display_name = batch.get("run", {}).get("profile_display_name")
    if profile_display_name or profile_slug:
        label = profile_display_name or profile_slug
        slug_suffix = f" (`{profile_slug}`)" if profile_slug and profile_display_name else ""
        lines.append(f"- Profile: {label}{slug_suffix}")
    lines.append(f"- Evaluated roles: {len(evaluated)}")
    lines.append("")

    for record in evaluated:
        job = record.get("job", {})
        evaluation = record.get("evaluation", {})
        rank = evaluation.get("rank")
        header_prefix = f"[Rank {rank}] " if rank is not None else ""
        lines.append(f"## {header_prefix}{job.get('company')} — {job.get('title')}")
        lines.append(f"- Recommendation: {evaluation.get('apply_recommendation') or 'N/A'}")
        lines.append(f"- Strategic Score: {_score_text(evaluation.get('strategic_score'))}")
        lines.append(f"- Match Score: {_score_text(evaluation.get('match_score'))}")
        lines.append(f"- Summary: {evaluation.get('summary') or 'No summary provided.'}")
        lines.append("")

        lines.append("### Fit Analysis")
        fit_points = _fit_points(evaluation)
        if fit_points:
            for point in fit_points:
                lines.append(f"- {point}")
        else:
            lines.append("- No explicit fit evidence recorded in the evaluation.")
        lines.append("")

        lines.append("### Gap Analysis")
        gap_points = _gap_points(evaluation)
        if gap_points:
            for point in gap_points:
                lines.append(f"- {point}")
        else:
            lines.append("- No explicit gaps recorded in the evaluation.")
        lines.append("")

        lines.append("### Recommended Action")
        lines.append(evaluation.get("action_item") or "No action item provided.")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def render_html(batch: Dict[str, Any], run_date: str, template_path: Path) -> str:
    """Build the HTML summary [HTML report] using the same ordering and evidence as markdown."""

    records = _sorted_records(batch)
    evaluated = _evaluated_records(records)
    ranked = [record for record in evaluated if record.get("evaluation", {}).get("rank") is not None]
    near_misses = [record for record in evaluated if record.get("evaluation", {}).get("rank") is None]
    flagged = [record for record in records if record.get("l0", {}).get("flags")]
    discarded = [record for record in records if record.get("l0", {}).get("result") == "FAIL"]
    top = ranked[0] if ranked else None

    profile_slug = batch.get("run", {}).get("profile_slug")
    profile_display_name = batch.get("run", {}).get("profile_display_name")
    def row(label: str, value: str) -> str:
        return f"<tr><td style='padding:6px 10px;font-weight:700'>{html.escape(label)}</td><td style='padding:6px 10px'>{html.escape(value)}</td></tr>"

    run_summary_html = (
        "<table style='width:100%;border-collapse:collapse'>"
        + (row("Profile", f"{profile_display_name} ({profile_slug})" if profile_display_name and profile_slug else str(profile_display_name or profile_slug)) if (profile_display_name or profile_slug) else "")
        + row("Records Evaluated", str(len(records)))
        + row("Evaluated", str(len(evaluated)))
        + row("Ranked", str(len(ranked)))
        + row("Near Misses", str(len(near_misses)))
        + row("Flagged", str(len(flagged)))
        + row("Discarded", str(len(discarded)))
        + "</table>"
    )

    if top:
        top_eval = top["evaluation"]
        top_html = (
            f"<h2 style='margin:0 0 8px 0'>{html.escape(top['job'].get('company') or '')} — {html.escape(top['job'].get('title') or '')}</h2>"
            f"<p><strong>Strategic:</strong> {_score_text(top_eval.get('strategic_score'))} "
            f"<strong>Match:</strong> {_score_text(top_eval.get('match_score'))}</p>"
            f"<p>{html.escape(top_eval.get('summary') or 'No summary provided.')}</p>"
            f"<p><strong>Action:</strong> {html.escape(top_eval.get('action_item') or 'No action item provided.')}</p>"
        )
    else:
        top_html = "<p>No ranked roles available.</p>"

    other_roles_html = "<ul>" + "".join(
        f"<li>{html.escape(record['job'].get('company') or '')} — {html.escape(record['job'].get('title') or '')} "
        f"(Strategic {_score_text(record['evaluation'].get('strategic_score'))}, Match {_score_text(record['evaluation'].get('match_score'))})</li>"
        for record in ranked[1:]
    ) + "</ul>"
    if len(ranked) <= 1:
        other_roles_html = "<p>No other ranked roles this run.</p>"

    near_misses_html = "<ul>" + "".join(
        f"<li>{html.escape(record['job'].get('company') or '')} — {html.escape(record['job'].get('title') or '')} "
        f"(Strategic {_score_text(record['evaluation'].get('strategic_score'))}, Match {_score_text(record['evaluation'].get('match_score'))})</li>"
        for record in near_misses
    ) + "</ul>"
    if not near_misses:
        near_misses_html = "<p>No near misses this run.</p>"

    flagged_html = "<ul>" + "".join(
        f"<li>{html.escape(record['job'].get('company') or '')} — {html.escape(record['job'].get('title') or '')}: "
        f"{html.escape(', '.join(record.get('l0', {}).get('flags', [])))}</li>"
        for record in flagged
    ) + "</ul>"
    if not flagged:
        flagged_html = "<p>No roles flagged this run.</p>"

    discarded_html = "<ul>" + "".join(
        f"<li>{html.escape(record['job'].get('company') or '')} — {html.escape(record['job'].get('title') or '')}: "
        f"{html.escape(record.get('l0', {}).get('fail_reason') or 'UNKNOWN')}</li>"
        for record in discarded
    ) + "</ul>"
    if not discarded:
        discarded_html = "<p>No discarded roles this run.</p>"

    template = template_path.read_text(encoding="utf-8")
    return (
        template.replace("{date}", run_date)
        .replace("{run_summary_html}", run_summary_html)
        .replace("{top_recommendation_html}", top_html)
        .replace("{other_roles_html}", other_roles_html)
        .replace("{near_misses_html}", near_misses_html)
        .replace("{flagged_html}", flagged_html)
        .replace("{discarded_html}", discarded_html)
    )


def write_reports(
    batch: Dict[str, Any],
    run_date: str,
    reports_dir: Path,
    template_path: Path,
    write_legacy_files: bool = True,
) -> Dict[str, Path]:
    """Write the full daily report set [report bundle] in markdown, HTML, and JSON forms."""

    reports_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = reports_dir / f"{run_date}_Strategic_Review.md"
    fit_gap_markdown_path = reports_dir / f"{run_date}_Fit_Gap_Analysis.md"
    html_path = reports_dir / f"{run_date}_Strategic_Review.html"
    canonical_path = reports_dir / f"{run_date}_evaluated_batch_v2.json"
    legacy_json_path = reports_dir / f"{run_date}_evaluated_records.json"

    markdown_path.write_text(render_markdown(batch, run_date), encoding="utf-8")
    fit_gap_markdown_path.write_text(render_fit_gap_markdown(batch, run_date), encoding="utf-8")
    html_path.write_text(render_html(batch, run_date, template_path), encoding="utf-8")
    write_json(canonical_path, batch)

    if write_legacy_files:
        write_json(legacy_json_path, to_legacy_evaluated_records(batch))

    return {
        "markdown": markdown_path,
        "fit_gap_markdown": fit_gap_markdown_path,
        "html": html_path,
        "canonical_json": canonical_path,
        "legacy_json": legacy_json_path,
    }


def write_weekly_report(reports_dir: Path, target_date: str) -> Dict[str, Path]:
    """Combine daily evaluated batches into one ISO-week summary [weekly report]."""

    target = date.fromisoformat(target_date)
    target_year, target_week, _ = target.isocalendar()
    weekly_records: List[Dict[str, Any]] = []
    source_files: List[str] = []

    for path in sorted(reports_dir.glob("*_evaluated_batch_v2.json")):
        if "_weekly_" in path.name:
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        run_date = payload.get("run", {}).get("date")
        if not run_date:
            continue
        year, week, _ = date.fromisoformat(run_date).isocalendar()
        if (year, week) != (target_year, target_week):
            continue
        weekly_records.extend(
            [
                record
                for record in payload.get("records", [])
                if record.get("evaluation", {}).get("strategic_score") is not None
            ]
        )
        source_files.append(str(path))

    weekly_records = sorted(
        weekly_records,
        key=lambda record: (
            record.get("evaluation", {}).get("strategic_score") is None,
            -(record.get("evaluation", {}).get("strategic_score") or -1),
            record.get("evaluation", {}).get("rank") or 999,
        ),
    )

    markdown_path = reports_dir / f"{target_date}_Weekly_Strategic_Review.md"
    json_path = reports_dir / f"{target_date}_weekly_evaluated_batch_v2.json"
    summary = [
        f"# Weekly Strategic Review — {target_date}",
        "",
        f"- Source batches: {len(source_files)}",
        f"- Records aggregated: {len(weekly_records)}",
        "",
        "## Top Roles",
    ]
    for index, record in enumerate(weekly_records[:10], start=1):
        summary.append(
            f"- [{index}] {record.get('job', {}).get('company')} — {record.get('job', {}).get('title')} "
            f"(Strategic {_score_text(record.get('evaluation', {}).get('strategic_score'))}, "
            f"Match {_score_text(record.get('evaluation', {}).get('match_score'))})"
        )
    markdown_path.write_text("\n".join(summary).strip() + "\n", encoding="utf-8")
    write_json(
        json_path,
        {
            "schema_version": "2.0",
            "batch_type": "weekly_evaluated_batch_v2",
            "run": {
                "date": target_date,
                "generated_at": utc_now_iso(),
                "source_files": source_files,
            },
            "records": weekly_records,
        },
    )
    return {"markdown": markdown_path, "canonical_json": json_path}
