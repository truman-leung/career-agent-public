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

"""Group compile/filter/run workflow commands away from CLI bootstrap code."""

import argparse

from .cli_common import canonical_paths
from .compile_raw_stage import compile_raw
from .contracts import SCHEMA_VERSION, load_json, normalize_legacy_filtered_batches, write_json
from .l0_filter_stage import main_with_config as filter_with_config
from .manifest import update_manifest
from .profiles import resolve_profile_output_dir, with_profile_metadata


def cmd_compile(args: argparse.Namespace, config: dict) -> int:
    """Run the raw compilation stage without changing the legacy command contract."""
    del config
    compile_raw(args.date)
    return 0


def cmd_filter(args: argparse.Namespace, config: dict) -> int:
    """Run the deterministic L0 filter and write the canonical filtered batch."""
    filter_with_config(config, args.date)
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
    canonical_path = canonical_paths(config, args.date)["filtered"]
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


def cmd_run(
    args: argparse.Namespace,
    config: dict,
    *,
    cmd_curate_local_fn=None,
    cmd_prepare_curator_run_fn=None,
    cmd_compile_fn=None,
    cmd_filter_fn=None,
    cmd_strategize_fn=None,
    cmd_render_report_fn=None,
) -> int:
    """Run the supported pipeline from the requested start step onward."""
    from .cli_curator import cmd_curate_local, cmd_prepare_curator_run
    from .cli_strategist import cmd_render_report, cmd_strategize

    cmd_curate_local_fn = cmd_curate_local_fn or cmd_curate_local
    cmd_prepare_curator_run_fn = cmd_prepare_curator_run_fn or cmd_prepare_curator_run
    cmd_compile_fn = cmd_compile_fn or cmd_compile
    cmd_filter_fn = cmd_filter_fn or cmd_filter
    cmd_strategize_fn = cmd_strategize_fn or cmd_strategize
    cmd_render_report_fn = cmd_render_report_fn or cmd_render_report

    mode = args.mode or config["execution"]["default_mode"]
    start_step = args.start_step or config["execution"]["start_step"]
    curator_mode = getattr(args, "curator_mode", None) or "external"
    steps = ["curate", "compile", "filter", "strategize", "render"]
    start_index = steps.index(start_step)

    for step in steps[start_index:]:
        if step == "curate":
            if curator_mode == "local":
                cmd_curate_local_fn(
                    argparse.Namespace(
                        command="curate-local",
                        date=args.date,
                        mode="manual" if getattr(args, "url", None) else "scheduled",
                        sources=getattr(args, "sources", "all"),
                        timeframe=getattr(args, "timeframe", "day"),
                        url=getattr(args, "url", None),
                        priority=bool(getattr(args, "priority", False)),
                        tiers=getattr(args, "tiers", None),
                        dry_run=False,
                        profile=getattr(args, "profile", None),
                        force_run_lock_bypass=bool(getattr(args, "force_run_lock_bypass", False)),
                    ),
                    config,
                )
                continue
            cmd_prepare_curator_run_fn(
                argparse.Namespace(
                    date=args.date,
                    mode="manual" if getattr(args, "url", None) else "scheduled",
                    sources=getattr(args, "sources", "all"),
                    timeframe=getattr(args, "timeframe", "day"),
                    url=getattr(args, "url", None),
                    priority=bool(getattr(args, "priority", False)),
                    tiers=getattr(args, "tiers", None),
                    profile=getattr(args, "profile", None),
                ),
                config,
            )
            print("Curator preparation complete. Run the external/manual Curator, then resume from --start-step compile.")
            return 0
        if step == "compile":
            cmd_compile_fn(argparse.Namespace(date=args.date), config)
        elif step == "filter":
            cmd_filter_fn(argparse.Namespace(date=args.date, profile=getattr(args, "profile", None)), config)
        elif step == "strategize":
            if mode == "manual":
                cmd_strategize_fn(
                    argparse.Namespace(
                        date=args.date,
                        mode="export",
                        backend=args.backend,
                        model=args.model,
                        force_rerun=False,
                        profile=getattr(args, "profile", None),
                    ),
                    config,
                )
                print("Manual mode paused: use strategize-next / submit-strategist-job, then run validate-strategist-output.")
                return 0
            cmd_strategize_fn(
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
            cmd_render_report_fn(
                argparse.Namespace(date=args.date, weekly=False, profile=getattr(args, "profile", None)),
                config,
            )
    return 0
