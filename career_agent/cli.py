from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List

from .calibration import calibrate_evidence_budget
from .config import load_config, resolve_path
from .profiles import (
    activate_profile,
    create_profile_scaffold,
    resolve_profile_contract_path,
    resolve_profile_output_dir,
    resolve_profile_output_file,
    resolve_profile_report_path,
    with_profile_metadata,
)
from .contracts import (
    SCHEMA_VERSION,
    is_canonical_batch,
    load_json,
    normalize_legacy_evaluated_records,
    normalize_legacy_filtered_batches,
    normalize_legacy_raw_batch,
    write_json,
)
from .curator_context import build_curator_context, curator_context_path, write_curator_context
from .curator_persistence import finalize_curator_run, prepare_persist_result
from .curator_registry import candidate_from_payload, load_registry, precheck_candidate
from .manifest import update_manifest
from .recuration import (
    export_retry_bundle,
    load_json_if_exists,
    merge_retry_results,
    recuration_queue_path,
    select_queue_entries,
    update_queue_attempts,
    write_json as write_recuration_json,
    invoke_antigravity_retry,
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


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _run_date_from_args(args: argparse.Namespace) -> str:
    return args.date


def _canonical_paths(config, run_date: str) -> dict:
    contracts_dir = resolve_profile_output_dir(config, "contracts_dir")
    return {
        "raw": resolve_path(config, "contracts_dir") / f"{run_date}_raw_batch_v2.json",
        "filtered": contracts_dir / f"{run_date}_filtered_batch_v2.json",
        "evaluated": contracts_dir / f"{run_date}_evaluated_batch_v2.json",
    }


def _profile_aware_command(command: str) -> bool:
    return command in {
        "prepare-curator-run",
        "curator-precheck",
        "persist-curated-job",
        "finalize-curator-run",
        "filter",
        "strategize",
        "strategize-next",
        "submit-strategist-job",
        "validate-strategist-output",
        "calibrate-evidence-budget",
        "render-report",
        "run",
        "recurate-quarantine",
    }


def _print_json(payload) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _load_json_payload(input_path: str | None = None, input_json: str | None = None) -> dict:
    if input_json is not None:
        return json.loads(input_json)
    if input_path == "-":
        return json.loads(sys.stdin.read())
    if input_path:
        return load_json(Path(input_path).resolve())
    raise ValueError("Expected either --input, --input -, or --input-json")


def cmd_curate(args: argparse.Namespace, config) -> int:
    repo_root = Path(config["_repo_root"])
    print("Curator remains an external/manual agentic step.")
    if config["curator"]["validate_environment"]:
        import run_curator

        rc = run_curator.main()
        if rc != 0:
            return rc
    if config["curator"]["build_skip_list"]:
        from scripts import build_skip_list  # type: ignore

        build_skip_list.build_skip_list(30, 90)
    if args.print_workflow:
        print(f"Workflow: {repo_root / config['curator']['workflow']}")
    return 0


def cmd_prepare_curator_run(args: argparse.Namespace, config) -> int:
    if config["curator"]["validate_environment"]:
        import run_curator

        rc = run_curator.main()
        if rc != 0:
            return rc
    if config["curator"]["build_skip_list"]:
        from scripts import build_skip_list  # type: ignore

        build_skip_list.build_skip_list(30, 90)
    payload = build_curator_context(
        config,
        args.date,
        mode=args.mode,
        sources=args.sources,
        timeframe=args.timeframe,
        url=args.url,
        priority=args.priority,
        tiers=args.tiers,
    )
    path = write_curator_context(curator_context_path(resolve_profile_output_dir(config, "staging_dir"), args.date), payload)
    _print_json({"context_path": str(path), "source_packet_count": len(payload["source_packets"]), "run": payload["run"]})
    return 0


def cmd_curator_precheck(args: argparse.Namespace, config) -> int:
    payload = _load_json_payload(args.input) if args.input else {
        "source": args.source,
        "external_id": args.external_id,
        "job_url": args.job_url,
        "company": args.company,
        "title": args.title,
        "location": args.location,
        "posted_date": args.posted_date,
    }
    registry = load_registry(resolve_profile_output_file(config, "processed_ids_path"))
    fresh_keys = []
    fresh_path = resolve_profile_output_file(config, "fresh_keys_path")
    if fresh_path.exists():
        maybe = load_json(fresh_path)
        if isinstance(maybe, list):
            fresh_keys = [str(item) for item in maybe if isinstance(item, str)]
    result = precheck_candidate(candidate_from_payload(payload), registry, fresh_keys)
    _print_json(result)
    return 0


def cmd_persist_curated_job(args: argparse.Namespace, config) -> int:
    if not args.input and args.input_json is None:
        raise ValueError("persist-curated-job requires --input, --input -, or --input-json")
    payload = _load_json_payload(args.input, args.input_json)
    result = prepare_persist_result(
        config,
        args.date,
        payload,
        mode=args.mode,
        packet_id=args.packet_id,
        source_path=args.source_path,
        allow_retry_overwrite=args.allow_retry_overwrite,
    )
    _print_json({key: str(value) if isinstance(value, Path) else value for key, value in result.items()})
    return 0 if result["status"] != "error" else 1


def cmd_finalize_curator_run(args: argparse.Namespace, config) -> int:
    result = finalize_curator_run(config, args.date, status=args.status)
    _print_json({key: str(value) if isinstance(value, Path) else value for key, value in result.items()})
    return 0


def cmd_compile(args: argparse.Namespace, config) -> int:
    import scripts.compile_raw as compile_raw  # type: ignore

    compile_raw.compile_raw(args.date)
    return 0


def cmd_filter(args: argparse.Namespace, config) -> int:
    import scripts.l0_filter as l0_filter  # type: ignore

    if hasattr(l0_filter, "main_with_config"):
        l0_filter.main_with_config(config, args.date)
    else:
        l0_filter.main_with_args(args.date)
    filtered_dir = resolve_profile_output_dir(config, "filtered_dir")
    survivors_path = filtered_dir / f"{args.date}_l0_survivors.json"
    discarded_path = filtered_dir / f"{args.date}_l0_discarded.json"
    if not survivors_path.exists():
        return 1
    survivors = load_json(survivors_path)
    discarded = load_json(discarded_path) if discarded_path.exists() else None
    canonical = normalize_legacy_filtered_batches(
        survivors,
        discarded,
        args.date,
        [str(path) for path in [survivors_path, discarded_path] if path.exists()],
    )
    canonical["run"].update(with_profile_metadata(config))
    canonical_path = _canonical_paths(config, args.date)["filtered"]
    write_json(canonical_path, canonical)
    update_manifest(
        resolve_profile_output_dir(config, "manifests_dir"),
        args.date,
        "filter",
        "prepared",
        inputs=[path for path in [survivors_path, discarded_path] if path.exists()],
        outputs=[canonical_path],
        metadata=with_profile_metadata(config, {"schema_version": SCHEMA_VERSION}),
    )
    print(f"Canonical filtered batch: {canonical_path}")
    return 0


def cmd_strategize(args: argparse.Namespace, config) -> int:
    backend = args.backend or config["strategist"]["backend"]
    model_name = args.model or config["strategist"]["model"]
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


def cmd_strategize_next(args: argparse.Namespace, config) -> int:
    backend = args.backend or config["strategist"]["backend"]
    model_name = args.model or config["strategist"]["model"]
    result = strategize_next(config, args.date, backend=backend, model_name=model_name)
    entry = result["entry"]
    counts = result["queue_counts"]
    if entry is None:
        state = "ready to materialize" if result["ready_to_materialize"] else "blocked by invalid jobs"
        print(f"No pending strategist jobs for {args.date}; run is {state}.")
        print(f"Queue: completed={counts['completed']} pending={counts['pending']} invalid={counts['invalid']}")
        return 0

    if result["already_in_progress"]:
        print("Strategist job already in progress:")
    else:
        print("Next strategist job selected:")
    print(f"  company: {entry.get('company')}")
    print(f"  title: {entry.get('title')}")
    print(f"  prompt: {entry.get('prompt_path')}")
    print(f"  selected_evidence: {entry.get('selected_evidence_path')}")
    print(f"  response_template: {entry.get('response_template_path')}")
    print(f"  output: {entry.get('output_path')}")
    print(f"  queue: completed={counts['completed']} pending={counts['pending']} invalid={counts['invalid']}")
    return 0


def cmd_calibrate_evidence_budget(args: argparse.Namespace, config) -> int:
    backend = args.backend or config["strategist"]["backend"]
    model_name = args.model or config["strategist"]["model"]
    paths = calibrate_evidence_budget(config, args.date, backend, model_name)
    print("Evidence budget calibration complete:")
    for label, path in paths.items():
        print(f"  {label}: {path}")
    return 0


def cmd_create_profile(args: argparse.Namespace, config) -> int:
    created = create_profile_scaffold(config, args.profile, args.name)
    _print_json(
        {
            "profile": args.profile,
            "name": args.name,
            "created_files": {key: str(value) for key, value in created.items()},
        }
    )
    return 0


def cmd_submit_strategist_job(args: argparse.Namespace, config) -> int:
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


def cmd_validate_strategist_output(args: argparse.Namespace, config) -> int:
    input_path = Path(args.input).resolve()
    results = validate_and_materialize(config, args.date, input_path)
    print("Strategist output validated and materialized:")
    for label, path in results.items():
        print(f"  {label}: {path}")
    return 0


def cmd_render_report(args: argparse.Namespace, config) -> int:
    if getattr(args, "weekly", False):
        paths = write_weekly_report(resolve_profile_output_dir(config, "reports_dir"), args.date)
        print("Weekly report rendered:")
        for label, path in paths.items():
            print(f"  {label}: {path}")
        return 0

    reports_dir = resolve_profile_output_dir(config, "reports_dir")
    template_path = Path(config["_repo_root"]) / config["reporting"]["template"]
    evaluated_path = _canonical_paths(config, args.date)["evaluated"]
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
    paths = write_reports(batch, args.date, reports_dir, template_path, write_legacy_files=config["contracts"]["write_legacy_files"])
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


def cmd_recurate_quarantine(args: argparse.Namespace, config) -> int:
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
    try:
        invoke_antigravity_retry(Path(config["_repo_root"]), bundle_path, args.date)
    except Exception:
        raise
    write_recuration_json(queue_path, attempted_queue)

    import scripts.compile_raw as compile_raw  # type: ignore

    compile_raw.compile_raw(args.date)

    refreshed_queue = load_json_if_exists(queue_path)
    if refreshed_queue:
        merged = merge_retry_results(
            refreshed_queue,
            [entry["queue_key"] for entry in selected],
            attempted_queue,
        )
        write_recuration_json(queue_path, merged)
    print(f"Recuration retry completed for {len(selected)} target(s).")
    return 0


def cmd_run(args: argparse.Namespace, config) -> int:
    mode = args.mode or config["execution"]["default_mode"]
    start_step = args.start_step or config["execution"]["start_step"]
    steps = ["compile", "filter", "strategize", "render"]
    start_index = steps.index(start_step)

    for step in steps[start_index:]:
        if step == "compile":
            cmd_compile(argparse.Namespace(date=args.date), config)
        elif step == "filter":
            cmd_filter(argparse.Namespace(date=args.date, profile=getattr(args, "profile", None)), config)
        elif step == "strategize":
            if mode == "manual":
                cmd_strategize(
                    argparse.Namespace(
                        date=args.date,
                        mode="export",
                        backend=None,
                        model=None,
                        force_rerun=False,
                        profile=getattr(args, "profile", None),
                    ),
                    config,
                )
                print("Manual mode paused: use strategize-next / submit-strategist-job, then run validate-strategist-output.")
                return 0
            cmd_strategize(
                argparse.Namespace(
                    date=args.date,
                    mode="run",
                    backend=args.backend,
                    model=args.model,
                    force_rerun=False,
                    profile=getattr(args, "profile", None),
                ),
                config,
            )
        elif step == "render" and mode != "manual":
            cmd_render_report(argparse.Namespace(date=args.date, weekly=False, profile=getattr(args, "profile", None)), config)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Unified CLI for the Career Agent v2 pipeline.")
    parser.add_argument("--config", default=None, help="Path to career-agent.yaml")

    subparsers = parser.add_subparsers(dest="command", required=True)

    curate = subparsers.add_parser("curate", help="Prepare for external/manual curator execution.")
    curate.add_argument("--print-workflow", action="store_true", help="Print the curator workflow path.")

    create_profile = subparsers.add_parser("create-profile", help="Scaffold a new candidate profile.")
    create_profile.add_argument("--profile", required=True, help="Profile slug to create.")
    create_profile.add_argument("--name", required=True, help="Display name for the profile.")

    prepare_curator = subparsers.add_parser("prepare-curator-run", help="Build a compact curator run-context bundle.")
    prepare_curator.add_argument("--profile", default=None, help="Optional candidate profile override.")
    prepare_curator.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    prepare_curator.add_argument("--mode", choices=["manual", "scheduled"], required=True)
    prepare_curator.add_argument("--sources", choices=["all", "career-pages", "linkedin"], default="all")
    prepare_curator.add_argument("--timeframe", choices=["day", "week", "month"], default="day")
    prepare_curator.add_argument("--url", default=None, help="Manual single-URL ingestion target.")
    prepare_curator.add_argument("--priority", action="store_true")
    prepare_curator.add_argument("--tiers", nargs="*", default=None, help="Optional tier subset for career page packets.")

    curator_precheck = subparsers.add_parser("curator-precheck", help="Precheck a discovered candidate against fresh and processed identities.")
    curator_precheck.add_argument("--profile", default=None, help="Optional candidate profile override.")
    curator_precheck.add_argument("--input", default=None, help="Optional JSON file containing the candidate payload.")
    curator_precheck.add_argument("--source", default=None)
    curator_precheck.add_argument("--external-id", dest="external_id", default=None)
    curator_precheck.add_argument("--job-url", dest="job_url", default=None)
    curator_precheck.add_argument("--company", default=None)
    curator_precheck.add_argument("--title", default=None)
    curator_precheck.add_argument("--location", default=None)
    curator_precheck.add_argument("--posted-date", dest="posted_date", default=None)

    persist_curated = subparsers.add_parser("persist-curated-job", help="Validate, normalize, and persist one captured curator payload.")
    persist_curated.add_argument("--profile", default=None, help="Optional candidate profile override.")
    persist_curated.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    persist_curated.add_argument("--input", default=None, help="Path to the captured curator JSON payload, or '-' to read JSON from stdin.")
    persist_curated.add_argument("--input-json", default=None, help="Captured curator JSON payload provided inline.")
    persist_curated.add_argument("--mode", choices=["manual", "scheduled"], required=True)
    persist_curated.add_argument("--packet-id", default=None, help="Optional source packet id for tracing.")
    persist_curated.add_argument("--source-path", default=None, help="Optional exact output path. Used for exact-target retry overwrites.")
    persist_curated.add_argument(
        "--allow-retry-overwrite",
        action="store_true",
        help="Bypass freshness/dedupe skips only for an exact queued retry target being overwritten in place.",
    )

    finalize_curator = subparsers.add_parser("finalize-curator-run", help="Finalize curator run logging and sidecar manifest state.")
    finalize_curator.add_argument("--profile", default=None, help="Optional candidate profile override.")
    finalize_curator.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    finalize_curator.add_argument("--status", choices=["completed", "failed"], required=True)

    compile_cmd = subparsers.add_parser("compile", help="Compile legacy raw files and write canonical raw batch.")
    compile_cmd.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")

    filter_cmd = subparsers.add_parser("filter", help="Run deterministic L0 filter and write canonical filtered batch.")
    filter_cmd.add_argument("--profile", default=None, help="Optional candidate profile override.")
    filter_cmd.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")

    strategize = subparsers.add_parser("strategize", help="Prepare or run the strategist stage.")
    strategize.add_argument("--profile", default=None, help="Optional candidate profile override.")
    strategize.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    strategize.add_argument("--mode", choices=["export", "run"], required=True)
    strategize.add_argument("--backend", default=None)
    strategize.add_argument("--model", default=None)
    strategize.add_argument("--force-rerun", action="store_true", help="Archive any existing strategist run for the date and rebuild it fresh.")

    strategize_next_cmd = subparsers.add_parser("strategize-next", help="Select the next pending strategist job in a manual run.")
    strategize_next_cmd.add_argument("--profile", default=None, help="Optional candidate profile override.")
    strategize_next_cmd.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    strategize_next_cmd.add_argument("--backend", default=None)
    strategize_next_cmd.add_argument("--model", default=None)

    submit_job = subparsers.add_parser("submit-strategist-job", help="Validate and store one manual strategist job response.")
    submit_job.add_argument("--profile", default=None, help="Optional candidate profile override.")
    submit_job.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    submit_job.add_argument("--input", required=True, help="Path to the strategist JSON response for the current in-progress job.")

    validate = subparsers.add_parser("validate-strategist-output", help="Validate strategist output and materialize reports.")
    validate.add_argument("--profile", default=None, help="Optional candidate profile override.")
    validate.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    validate.add_argument("--input", required=True, help="Path to a strategist queue directory, queue.json, or legacy batch JSON response.")

    calibrate = subparsers.add_parser("calibrate-evidence-budget", help="Benchmark evidence-selection budgets against the full strategist prompt.")
    calibrate.add_argument("--profile", default=None, help="Optional candidate profile override.")
    calibrate.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    calibrate.add_argument("--backend", default=None)
    calibrate.add_argument("--model", default=None)

    recurate = subparsers.add_parser("recurate-quarantine", help="Retry exact quarantined jobs from the recuration queue.")
    recurate.add_argument("--profile", default=None, help="Optional candidate profile override.")
    recurate.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    recurate.add_argument("--backend", choices=["wrapper", "antigravity"], required=True)
    recurate.add_argument("--include-exhausted", action="store_true", help="Include exhausted auto-retry jobs in the selection.")
    recurate.add_argument("--input", nargs="*", default=None, help="Optional explicit dedup keys or source paths to retry.")

    render = subparsers.add_parser("render-report", help="Render markdown and HTML reports from canonical evaluated JSON.")
    render.add_argument("--profile", default=None, help="Optional candidate profile override.")
    render.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    render.add_argument("--weekly", action="store_true", help="Render a weekly consolidation from canonical evaluated batches.")

    run = subparsers.add_parser("run", help="Run the supported pipeline from compile onward.")
    run.add_argument("--profile", default=None, help="Optional candidate profile override.")
    run.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    run.add_argument("--mode", choices=["manual", "automated", "hybrid"], default=None)
    run.add_argument("--start-step", choices=["compile", "filter", "strategize", "render"], default=None)
    run.add_argument("--backend", default=None)
    run.add_argument("--model", default=None)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(_repo_root(), args.config)
    if getattr(args, "command", None) == "create-profile":
        return cmd_create_profile(args, config)
    if _profile_aware_command(args.command):
        activate_profile(config, getattr(args, "profile", None))

    if args.command == "curate":
        return cmd_curate(args, config)
    if args.command == "prepare-curator-run":
        return cmd_prepare_curator_run(args, config)
    if args.command == "curator-precheck":
        return cmd_curator_precheck(args, config)
    if args.command == "persist-curated-job":
        return cmd_persist_curated_job(args, config)
    if args.command == "finalize-curator-run":
        return cmd_finalize_curator_run(args, config)
    if args.command == "compile":
        return cmd_compile(args, config)
    if args.command == "filter":
        return cmd_filter(args, config)
    if args.command == "strategize":
        return cmd_strategize(args, config)
    if args.command == "strategize-next":
        return cmd_strategize_next(args, config)
    if args.command == "submit-strategist-job":
        return cmd_submit_strategist_job(args, config)
    if args.command == "validate-strategist-output":
        return cmd_validate_strategist_output(args, config)
    if args.command == "calibrate-evidence-budget":
        return cmd_calibrate_evidence_budget(args, config)
    if args.command == "recurate-quarantine":
        return cmd_recurate_quarantine(args, config)
    if args.command == "render-report":
        return cmd_render_report(args, config)
    if args.command == "run":
        return cmd_run(args, config)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
