#!/usr/bin/env python3
"""Compatibility shim for the unified v2 strategist CLI."""

from __future__ import annotations

import argparse
import sys

from career_agent.cli import main as career_agent_main


def main() -> int:
    parser = argparse.ArgumentParser(description="Compatibility shim for strategist_ag.py")
    parser.add_argument("--date", required=True, help="Target date YYYY-MM-DD.")
    parser.add_argument(
        "--model",
        default="gemini",
        choices=["manual_chat", "claude_cli", "anthropic", "gemini", "ollama"],
        help="Strategist backend.",
    )
    parser.add_argument("--model-name", default=None, help="Override model name.")
    parser.add_argument("--ollama-model", default=None, help="Alias for --model ollama --model-name <name>.")
    parser.add_argument("--dry-run", action="store_true", help="Export manual strategist bundle instead of calling a backend.")
    args = parser.parse_args()

    backend = args.model
    model_name = args.model_name
    if args.ollama_model:
        backend = "ollama"
        model_name = args.ollama_model

    if args.dry_run:
        return career_agent_main(["strategize", "--date", args.date, "--mode", "export"])

    cli_args = ["strategize", "--date", args.date, "--mode", "run", "--backend", backend]
    if model_name:
        cli_args.extend(["--model", model_name])
    return career_agent_main(cli_args)


if __name__ == "__main__":
    sys.exit(main())
