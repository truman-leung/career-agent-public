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

"""Group strategist, reporting, and profile-management CLI commands."""

import argparse
from pathlib import Path

from .calibration import calibrate_evidence_budget
from .career_logic import sync_profile_career_logic
from .cli_common import canonical_paths, print_json
from .config import resolve_path
from .contracts import SCHEMA_VERSION, load_json, normalize_legacy_evaluated_records
from .manifest import update_manifest
from .profiles import (
    create_profile_scaffold,
    resolve_profile_contract_path,
    resolve_profile_output_dir,
    resolve_profile_report_path,
    with_profile_metadata,
)
from .recuration import (
    export_retry_bundle,
    invoke_antigravity_retry,
    load_json_if_exists,
    merge_retry_results,
    recuration_queue_path,
    select_queue_entries,
    update_queue_attempts,
    write_json as write_recuration_json,
)
from .reporting import write_reports, write_weekly_report
from .strategist_service import (
    export_manual_bundle,
    run_automated_strategist,
    strategize_next,
    submit_strategist_job,
    validate_and_materialize,
)
from .validation import validate_canonical_batch
from .llm import resolve_runtime_settings


def cmd_strategize(args: argparse.Namespace, config: dict) -> int:
    """Prepare or run strategist evaluation while keeping backend resolution centralized."""
    runtime = resolve_runtime_settings(config, "strategist", args.backend, args.model)
    backend = runtime["backend"]
    model_name = runtime["model"]
    if args.mode == "export":
        paths = export_manual_bundle(
            config,
            args.date,
            backend=backend,
            model_name=model_name,
            force_rerun=bool(getattr(args, "force_rerun", False)),
        )
        print("Manual strategist bundle exported:")
        for label, path in paths.items():
            print(f"  {label}: {path}")
        return 0
    results = run_automated_strategist(
        config,
        args.date,
        backend,
        model_name,
        force_rerun=bool(getattr(args, "force_rerun", False)),
    )
    print("Automated strategist complete:")
    for label, path in results.items():
        print(f"  {label}: {path}")
    return 0


def cmd_strategize_next(args: argparse.Namespace, config: dict) -> int:
    """Select the next pending strategist job in a manual run."""
    runtime = resolve_runtime_settings(config, "strategist", args.backend, args.model)
    backend = runtime["backend"]
    model_name = runtime["model"]
    result = strategize_next(config, args.date, backend=backend, model_name=model_name)
    entry = result["entry"]
    counts = result["queue_counts"]
    if entry is None:
        state = "ready to materialize" if result["ready_to_materialize"] else "blocked by invalid jobs"
        print(f"No pending strategist jobs for {args.date}; run is {state}.")
        print(f"Queue: completed={counts['completed']} pending={counts['pending']} invalid={counts['invalid']}")
        return 0

    print("Strategist job already in progress:" if result["already_in_progress"] else "Next strategist job selected:")
    print(f"  company: {entry.get('company')}")
    print(f"  title: {entry.get('title')}")
    print(f"  prompt: {entry.get('prompt_path')}")
    print(f"  selected_evidence: {entry.get('selected_evidence_path')}")
    print(f"  response_template: {entry.get('response_template_path')}")
    print(f"  output: {entry.get('output_path')}")
    print(f"  queue: completed={counts['completed']} pending={counts['pending']} invalid={counts['invalid']}")
    return 0


def cmd_calibrate_evidence_budget(args: argparse.Namespace, config: dict) -> int:
    """Benchmark strategist evidence budgets against the current prompt contract."""
    runtime = resolve_runtime_settings(config, "strategist", args.backend, args.model)
    backend = runtime["backend"]
    model_name = runtime["model"]
    paths = calibrate_evidence_budget(config, args.date, backend, model_name)
    print("Evidence budget calibration complete:")
    for label, path in paths.items():
        print(f"  {label}: {path}")
    return 0


def cmd_create_profile(args: argparse.Namespace, config: dict) -> int:
    """Scaffold a new profile bundle and report the created files as JSON."""
    created = create_profile_scaffold(config, args.profile, args.name)
    print_json({"profile": args.profile, "name": args.name, "created_files": {key: str(value) for key, value in created.items()}})
    return 0


def cmd_sync_career_logic(args: argparse.Namespace, config: dict) -> int:
    """Sync or verify the managed career-logic sections from the canonical rule source."""
    result = sync_profile_career_logic(config, getattr(args, "profile", None), check=bool(getattr(args, "check", False)))
    print_json(result)
    if bool(getattr(args, "check", False)) and not bool(result.get("in_sync")):
        return 1
    return 0


def cmd_submit_strategist_job(args: argparse.Namespace, config: dict) -> int:
    """Validate and persist one manual strategist job response."""
    result = submit_strategist_job(config, args.date, Path(args.input).resolve())
    counts = result["queue_counts"]
    if result["status"] == "invalid":
        print("Strategist submission is invalid:")
        for error in result["errors"]:
            print(f"  - {error}")
        print(f"  validation_errors: {result['validation_errors_path']}")
        print(f"  queue: completed={counts['completed']} pending={counts['pending']} invalid={counts['invalid']}")
        return 1

    print("Strategist submission stored:")
    print(f"  output: {result['output_path']}")
    print(f"  queue: completed={counts['completed']} pending={counts['pending']} invalid={counts['invalid']}")
    print(f"  next: career-agent strategize-next --date {args.date}")
    return 0


def cmd_validate_strategist_output(args: argparse.Namespace, config: dict) -> int:
    """Validate a strategist run or job and materialize the canonical outputs."""
    input_path = Path(args.input).resolve()
    results = validate_and_materialize(config, args.date, input_path)
    print("Strategist output validated and materialized:")
    for label, path in results.items():
        print(f"  {label}: {path}")
    return 0


def cmd_render_report(args: argparse.Namespace, config: dict) -> int:
    """Render markdown and HTML reports from canonical or legacy strategist outputs."""
    if getattr(args, "weekly", False):
        paths = write_weekly_report(resolve_profile_output_dir(config, "reports_dir"), args.date)
        print("Weekly report rendered:")
        for label, path in paths.items():
            print(f"  {label}: {path}")
        return 0

    reports_dir = resolve_profile_output_dir(config, "reports_dir")
    template_path = Path(config["_repo_root"]) / config["reporting"]["template"]
    evaluated_path = canonical_paths(config, args.date)["evaluated"]
    evaluated_read_path = resolve_profile_contract_path(
        config,
        f"{args.date}_evaluated_batch_v2.json",
        legacy_read_fallback=True,
    )
    if evaluated_read_path.exists():
        batch = load_json(evaluated_read_path)
    else:
        legacy_path = resolve_profile_report_path(config, f"{args.date}_evaluated_records.json", legacy_read_fallback=True)
        if not legacy_path.exists():
            raise FileNotFoundError(f"No evaluated output found for {args.date}")
        legacy_records = load_json(legacy_path)
        filtered_path = resolve_profile_contract_path(
            config,
            f"{args.date}_filtered_batch_v2.json",
            legacy_read_fallback=True,
        )
        filtered_batch = load_json(filtered_path) if filtered_path.exists() else None
        batch = normalize_legacy_evaluated_records(legacy_records, args.date, filtered_batch, str(legacy_path))

    errors = validate_canonical_batch(batch, "evaluated_batch_v2")
    if errors:
        raise ValueError("Cannot render invalid batch:\n- " + "\n- ".join(errors))
    batch["run"].update(with_profile_metadata(config))
    paths = write_reports(
        batch,
        args.date,
        reports_dir,
        template_path,
        write_legacy_files=config["contracts"]["write_legacy_files"],
    )
    update_manifest(
        resolve_profile_output_dir(config, "manifests_dir"),
        args.date,
        "render",
        "rendered",
        inputs=[evaluated_path] if evaluated_path.exists() else [],
        outputs=[paths["markdown"], paths["html"]],
        metadata=with_profile_metadata(config, {"template": str(template_path)}),
    )
    print("Reports rendered:")
    for label, path in paths.items():
        print(f"  {label}: {path}")
    return 0


def cmd_recurate_quarantine(args: argparse.Namespace, config: dict) -> int:
    """Retry queued quarantine records through the selected retry backend."""
    quarantine_dir = resolve_path(config, "quarantine_dir")
    staging_dir = resolve_profile_output_dir(config, "staging_dir")
    queue_path = recuration_queue_path(quarantine_dir, args.date)
    queue_payload = load_json_if_exists(queue_path)
    if not queue_payload:
        print(f"No recuration queue found for {args.date}: {queue_path}")
        return 0

    selected = select_queue_entries(
        queue_payload,
        include_exhausted=getattr(args, "include_exhausted", False),
        explicit_targets=getattr(args, "input", None),
    )
    if not selected:
        print(f"No retryable recuration targets selected for {args.date}.")
        return 0

    bundle_path = export_retry_bundle(staging_dir, args.date, selected)
    print(f"Recuration bundle exported: {bundle_path}")
    if args.backend == "wrapper":
        print("Wrapper backend selected: bundle exported for wrapper/manual retry consumption.")
        return 0

    attempted_queue = update_queue_attempts(
        queue_payload,
        [entry["queue_key"] for entry in selected],
        result_label=f"{args.backend}_retry_invoked",
    )
    invoke_antigravity_retry(Path(config["_repo_root"]), bundle_path, args.date)
    write_recuration_json(queue_path, attempted_queue)

    from .compile_raw_stage import compile_raw

    compile_raw(args.date)

    refreshed_queue = load_json_if_exists(queue_path)
    if refreshed_queue:
        merged = merge_retry_results(refreshed_queue, [entry["queue_key"] for entry in selected], attempted_queue)
        write_recuration_json(queue_path, merged)
    print(f"Recuration retry completed for {len(selected)} target(s).")
    return 0
