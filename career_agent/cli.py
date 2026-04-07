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

"""Expose the reduced public CLI [public interface] while delegating real work to the package-owned modules."""

import argparse
from pathlib import Path
from typing import List

from .cli_parser import build_parser
from .cli_pipeline import cmd_compile, cmd_filter
from .cli_strategist import cmd_create_profile, cmd_render_report
from .config import load_config
from .llm import resolve_runtime_settings
from .profiles import activate_profile
from .strategist_service import export_manual_bundle, run_automated_strategist


PUBLIC_PROFILE_AWARE_COMMANDS = {
    "filter",
    "evaluate",
    "report",
    "run",
}


def cmd_public_run(args: argparse.Namespace, config: dict) -> int:
    """Run the supported public pipeline [public workflow] from the requested public stage onward."""

    mode = args.mode or config.get("execution", {}).get("default_mode") or "manual"
    steps = ["compile", "filter", "evaluate", "report"]
    start_step = args.start_step or config.get("execution", {}).get("start_step") or "compile"
    if start_step not in steps:
        start_step = "compile"
    start_index = steps.index(start_step)

    for step in steps[start_index:]:
        if step == "compile":
            cmd_compile(argparse.Namespace(date=args.date), config)
        elif step == "filter":
            cmd_filter(argparse.Namespace(date=args.date, profile=getattr(args, "profile", None)), config)
        elif step == "evaluate":
            cmd_public_evaluate(
                argparse.Namespace(
                    date=args.date,
                    mode="export" if mode == "manual" else "run",
                    backend=args.backend,
                    model=args.model,
                    force_rerun=False,
                    profile=getattr(args, "profile", None),
                ),
                config,
            )
            if mode == "manual":
                print(
                    "Manual mode paused after exporting the structured review bundle. "
                    "Complete the generated JSON outputs, then run `report` when you are ready."
                )
                return 0
        elif step == "report":
            cmd_render_report(
                argparse.Namespace(
                    command="render-report",
                    date=args.date,
                    weekly=False,
                    profile=getattr(args, "profile", None),
                ),
                config,
            )
    return 0


def cmd_public_evaluate(args: argparse.Namespace, config: dict) -> int:
    """Prepare or run the public structured-review stage [public evaluate] with neutral operator-facing output."""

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
        print("Structured review bundle exported:")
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
    print("Automated review complete:")
    for label, path in results.items():
        print(f"  {label}: {path}")
    return 0


def main(argv: List[str] | None = None) -> int:
    """Parse the reduced public CLI args [public dispatch] and call the supported handlers."""

    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(Path(__file__).resolve().parent.parent, args.config)
    if args.command == "create-profile":
        return cmd_create_profile(args, config)
    if args.command in PUBLIC_PROFILE_AWARE_COMMANDS:
        activate_profile(config, getattr(args, "profile", None))

    if args.command == "compile":
        return cmd_compile(args, config)
    if args.command == "filter":
        return cmd_filter(args, config)
    if args.command == "evaluate":
        return cmd_public_evaluate(args, config)
    if args.command == "report":
        args.command = "render-report"
        return cmd_render_report(args, config)
    if args.command == "run":
        return cmd_public_run(args, config)
    raise ValueError(f"Unsupported public command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
