from __future__ import annotations

"""Expose the stable unified CLI surface while delegating real work to domain modules."""

import argparse
from pathlib import Path
from typing import List

from .cli_common import profile_aware_command
from .cli_curator import (
    cmd_benchmark_curator_search_steps,
    cmd_benchmark_curator_steps,
    cmd_check_curator_runtime,
    cmd_curate,
    cmd_curate_local,
    cmd_curator_precheck,
    cmd_evaluate_curator_run_health,
    cmd_finalize_curator_run,
    cmd_persist_curated_job,
    cmd_prepare_curator_run,
    cmd_summarize_curator_run,
)
from .cli_parser import build_parser
from .cli_pipeline import cmd_compile, cmd_filter, cmd_run as _cmd_run
from .cli_strategist import (
    cmd_calibrate_evidence_budget,
    cmd_create_profile,
    cmd_recurate_quarantine,
    cmd_render_report,
    cmd_strategize,
    cmd_strategize_next,
    cmd_submit_strategist_job,
    cmd_sync_career_logic,
    cmd_validate_strategist_output,
)
from .config import load_config
from .profiles import activate_profile


def cmd_run(args: argparse.Namespace, config: dict) -> int:
    """Preserve the stable run-command patch points while delegating orchestration to the pipeline module."""
    return _cmd_run(
        args,
        config,
        cmd_curate_local_fn=cmd_curate_local,
        cmd_prepare_curator_run_fn=cmd_prepare_curator_run,
        cmd_compile_fn=cmd_compile,
        cmd_filter_fn=cmd_filter,
        cmd_strategize_fn=cmd_strategize,
        cmd_render_report_fn=cmd_render_report,
    )


def main(argv: List[str] | None = None) -> int:
    """Parse the unified CLI args and dispatch to the stable command handlers."""
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(Path(__file__).resolve().parent.parent, args.config)
    if getattr(args, "command", None) == "create-profile":
        return cmd_create_profile(args, config)
    if profile_aware_command(args.command):
        activate_profile(config, getattr(args, "profile", None))

    handlers = {
        "curate": cmd_curate,
        "prepare-curator-run": cmd_prepare_curator_run,
        "curate-local": cmd_curate_local,
        "benchmark-curator-steps": cmd_benchmark_curator_steps,
        "benchmark-curator-search-steps": cmd_benchmark_curator_search_steps,
        "check-curator-runtime": cmd_check_curator_runtime,
        "curator-precheck": cmd_curator_precheck,
        "persist-curated-job": cmd_persist_curated_job,
        "finalize-curator-run": cmd_finalize_curator_run,
        "summarize-curator-run": cmd_summarize_curator_run,
        "evaluate-curator-run-health": cmd_evaluate_curator_run_health,
        "compile": cmd_compile,
        "filter": cmd_filter,
        "strategize": cmd_strategize,
        "strategize-next": cmd_strategize_next,
        "submit-strategist-job": cmd_submit_strategist_job,
        "validate-strategist-output": cmd_validate_strategist_output,
        "render-report": cmd_render_report,
        "calibrate-evidence-budget": cmd_calibrate_evidence_budget,
        "recurate-quarantine": cmd_recurate_quarantine,
        "sync-career-logic": cmd_sync_career_logic,
        "run": cmd_run,
    }
    return handlers[args.command](args, config)


if __name__ == "__main__":
    raise SystemExit(main())
