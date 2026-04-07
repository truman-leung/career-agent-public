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

"""Group curator/runtime-facing CLI commands away from parser/bootstrap code."""

import argparse
from pathlib import Path

from .curator_benchmark import benchmark_curator_search_step_caps, benchmark_curator_step_caps
from .curator_context import build_curator_context, curator_context_path, write_curator_context
from .curator_persistence import (
    ActiveCuratorRunConflict,
    append_curator_progress_log,
    evaluate_curator_run_health,
    finalize_curator_run,
    inspect_curator_run_lock,
    prepare_persist_result,
    release_curator_run_lock,
    summarize_curator_run,
)
from .curator_registry import candidate_from_payload, load_registry, precheck_candidate
from .local_curator import run_local_curator
from .profiles import resolve_profile_output_dir, resolve_profile_output_file
from .runtime_preflight import check_curator_runtime
from .cli_common import (
    acquire_cli_curator_lock,
    load_json_payload,
    maybe_fail_curator_preflight,
    print_json,
)
from .contracts import load_json


def cmd_curate(args: argparse.Namespace, config: dict) -> int:
    """Prepare for external/manual curator execution without changing the legacy contract."""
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


def cmd_prepare_curator_run(args: argparse.Namespace, config: dict) -> int:
    """Persist the curator run context used by manual and scheduled flows."""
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
        manual_packet_type=getattr(args, "manual_packet_type", None),
        run_id=getattr(args, "run_id", None),
    )
    path = write_curator_context(curator_context_path(resolve_profile_output_dir(config, "staging_dir"), args.date), payload)
    result = {"context_path": str(path), "source_packet_count": len(payload["source_packets"]), "run": payload["run"]}
    lock_status = inspect_curator_run_lock(config)
    if lock_status.get("active_curator_lock"):
        result["warnings"] = [
            "Another browser-backed curator run is active for this profile; prepare completed, but local execution should wait or use --force-run-lock-bypass."
        ]
        result.update(lock_status)
    elif lock_status.get("active_curator_lock_stale"):
        result["warnings"] = [
            "A stale active-curator lock exists for this profile; the next local run will replace it automatically."
        ]
        result.update(lock_status)
    print_json(result)
    return 0


def cmd_curator_precheck(args: argparse.Namespace, config: dict) -> int:
    """Expose duplicate/freshness precheck as a CLI for debugging and harness use."""
    payload = load_json_payload(args.input) if args.input else {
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
    print_json(result)
    return 0


def cmd_persist_curated_job(args: argparse.Namespace, config: dict) -> int:
    """Validate and persist a single captured curator payload."""
    if not args.input and args.input_json is None:
        raise ValueError("persist-curated-job requires --input, --input -, or --input-json")
    payload = load_json_payload(args.input, args.input_json)
    result = prepare_persist_result(
        config,
        args.date,
        payload,
        mode=args.mode,
        packet_id=args.packet_id,
        source_path=args.source_path,
        allow_retry_overwrite=args.allow_retry_overwrite,
    )
    print_json({key: str(value) if isinstance(value, Path) else value for key, value in result.items()})
    return 0 if result["status"] != "error" else 1


def cmd_finalize_curator_run(args: argparse.Namespace, config: dict) -> int:
    """Close out run-scoped curator logging and summary state."""
    result = finalize_curator_run(config, args.date, status=args.status, run_id=getattr(args, "run_id", None))
    print_json({key: str(value) if isinstance(value, Path) else value for key, value in result.items()})
    return 0


def _lock_wrapped_curator_call(args: argparse.Namespace, config: dict, runner) -> int:
    """Share the lock/preflight pattern across browser-backed curator commands."""
    preflight_rc = maybe_fail_curator_preflight(args, config)
    if preflight_rc is not None:
        return preflight_rc
    lock_payload = None
    try:
        lock_payload = acquire_cli_curator_lock(args, config)
        if lock_payload:
            append_curator_progress_log(
                config,
                str(getattr(args, "date", "") or ""),
                run_id=str(getattr(args, "run_id", "") or "") or None,
                message=(
                    f"curator_lock_created target={str(getattr(args, 'url', '') or '')[:200]} "
                    f"lock_path={str(lock_payload.get('lock_path') or '')[:220]}"
                ).strip(),
                backend=str(config.get("browser", {}).get("backend") or ""),
            )
        result = runner()
    except ActiveCuratorRunConflict as exc:
        print_json({"error": "curator_run_in_progress", **exc.payload})
        return 1
    finally:
        if lock_payload:
            release_curator_run_lock(config, lock_id=str(lock_payload.get("lock_id") or ""))
    print_json({key: str(value) if isinstance(value, Path) else value for key, value in result.items()})
    return 0


def _with_optional_llm_debug_capture(config: dict, args: argparse.Namespace) -> dict:
    """Enable one-shot Curator LLM debug capture without mutating the shared config object."""
    if not bool(getattr(args, "llm_debug_capture", False)):
        return config
    updated = dict(config)
    updated["curator_llm"] = dict(config.get("curator_llm", {}))
    updated["curator_llm"]["debug_capture_enabled"] = True
    return updated


def _with_optional_final_snapshot_debug(config: dict, args: argparse.Namespace) -> dict:
    """Enable one-shot final terminal snapshot capture without mutating the shared config object."""
    if not bool(getattr(args, "final_snapshot_debug", False)):
        return config
    updated = dict(config)
    updated["curator"] = dict(config.get("curator", {}))
    updated["curator"]["final_snapshot_debug_enabled"] = True
    return updated


def _with_optional_final_evidence_debug(config: dict, args: argparse.Namespace) -> dict:
    """Enable one-shot final terminal evidence capture without mutating the shared config object."""
    evidence_debug = bool(getattr(args, "final_evidence_debug", False))
    evidence_confirmation = bool(getattr(args, "final_evidence_confirmation", False))
    if not evidence_debug and not evidence_confirmation:
        return config
    updated = dict(config)
    updated["curator"] = dict(config.get("curator", {}))
    updated["curator"]["final_evidence_debug_enabled"] = True
    if evidence_confirmation:
        updated["curator"]["final_evidence_confirmation_enabled"] = True
    return updated


def cmd_curate_local(args: argparse.Namespace, config: dict) -> int:
    """Run the local curator with the supported preflight and active-lock safeguards."""
    config = _with_optional_llm_debug_capture(dict(config), args)
    config = _with_optional_final_snapshot_debug(config, args)
    config = _with_optional_final_evidence_debug(config, args)
    if getattr(args, "playwright_runtime_scope", None):
        config["browser"] = dict(config.get("browser", {}))
        config["browser"]["playwright_mcp_runtime_scope"] = str(args.playwright_runtime_scope)

    def _runner():
        return run_local_curator(
            config,
            args.date,
            mode=args.mode,
            sources=args.sources,
            timeframe=args.timeframe,
            url=args.url,
            priority=bool(args.priority),
            tiers=args.tiers,
            dry_run=bool(getattr(args, "dry_run", False)),
            manual_packet_type=getattr(args, "manual_packet_type", None),
            run_id=getattr(args, "run_id", None),
        )

    return _lock_wrapped_curator_call(args, config, _runner)


def cmd_benchmark_curator_steps(args: argparse.Namespace, config: dict) -> int:
    """Run the direct-detail benchmark sweep behind the same safety checks as curation."""
    config = _with_optional_llm_debug_capture(dict(config), args)
    config = _with_optional_final_snapshot_debug(config, args)
    config = _with_optional_final_evidence_debug(config, args)
    return _lock_wrapped_curator_call(
        args,
        config,
        lambda: benchmark_curator_step_caps(config, args.date, targets=args.target, step_caps=args.step_cap),
    )


def cmd_benchmark_curator_search_steps(args: argparse.Namespace, config: dict) -> int:
    """Run the search benchmark sweep behind the same safety checks as curation."""
    config = _with_optional_llm_debug_capture(dict(config), args)
    config = _with_optional_final_snapshot_debug(config, args)
    config = _with_optional_final_evidence_debug(config, args)
    return _lock_wrapped_curator_call(
        args,
        config,
        lambda: benchmark_curator_search_step_caps(
            config,
            args.date,
            targets=args.target,
            step_caps=args.step_cap,
            max_listing_candidates=args.max_listing_candidates,
        ),
    )


def cmd_summarize_curator_run(args: argparse.Namespace, config: dict) -> int:
    """Summarize one run id across profiles in machine-readable form."""
    result = summarize_curator_run(config, args.date, args.run_id)
    print_json({key: str(value) if isinstance(value, Path) else value for key, value in result.items()})
    return 0


def cmd_evaluate_curator_run_health(args: argparse.Namespace, config: dict) -> int:
    """Evaluate the version-aware diversity-loop health gate for one run id."""
    result = evaluate_curator_run_health(config, args.date, args.run_id, args.version)
    print_json({key: str(value) if isinstance(value, Path) else value for key, value in result.items()})
    return 0 if result.get("healthy") else 1


def cmd_check_curator_runtime(args: argparse.Namespace, config: dict) -> int:
    """Expose runtime-preflight status as JSON for operators and scripts."""
    payload = check_curator_runtime(config, check_linkedin_session=bool(getattr(args, "check_linkedin_session", False)))
    print_json(payload)
    return 0 if not payload["fatal_errors"] else 1
