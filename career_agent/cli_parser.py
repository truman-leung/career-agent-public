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

"""Build the reduced public CLI parser [public interface] without exposing the full private operator surface."""

import argparse


def build_parser() -> argparse.ArgumentParser:
    """Construct the supported public command surface [public CLI] for the exported repo."""
    parser = argparse.ArgumentParser(description="Public CLI for the Career Agent workflow.")
    parser.add_argument("--config", default=None, help="Path to career-agent.yaml")

    subparsers = parser.add_subparsers(dest="command", required=True)

    create_profile = subparsers.add_parser("create-profile", help="Scaffold a new candidate profile.")
    create_profile.add_argument("--profile", required=True, help="Profile slug to create.")
    create_profile.add_argument("--name", required=True, help="Display name for the profile.")

    compile_cmd = subparsers.add_parser("compile", help="Compile raw intake files into the canonical raw batch.")
    compile_cmd.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")

    filter_cmd = subparsers.add_parser("filter", help="Run deterministic screening and write the canonical filtered batch.")
    filter_cmd.add_argument("--profile", default=None, help="Optional candidate profile override.")
    filter_cmd.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")

    evaluate = subparsers.add_parser("evaluate", help="Prepare or run the structured review stage.")
    evaluate.add_argument("--profile", default=None, help="Optional candidate profile override.")
    evaluate.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    evaluate.add_argument("--mode", choices=["export", "run"], required=True)
    evaluate.add_argument("--backend", default=None)
    evaluate.add_argument("--model", default=None)
    evaluate.add_argument("--force-rerun", action="store_true", help="Archive any existing review run for the date and rebuild it fresh.")

    report = subparsers.add_parser("report", help="Render markdown and HTML reports from structured evaluation output.")
    report.add_argument("--profile", default=None, help="Optional candidate profile override.")
    report.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    report.add_argument("--weekly", action="store_true", help="Render a weekly consolidation from canonical evaluated batches.")

    run = subparsers.add_parser("run", help="Run the supported public pipeline from compile onward.")
    run.add_argument("--profile", default=None, help="Optional candidate profile override.")
    run.add_argument("--date", required=True, help="Target run date YYYY-MM-DD.")
    run.add_argument("--mode", choices=["manual", "automated"], default=None)
    run.add_argument("--start-step", choices=["compile", "filter", "evaluate", "report"], default=None)
    run.add_argument("--backend", default=None)
    run.add_argument("--model", default=None)

    return parser
