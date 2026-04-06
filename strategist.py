#!/usr/bin/env python3
"""Compatibility shim for the unified v2 strategist CLI."""

from __future__ import annotations

import argparse
import sys

from career_agent.cli import main as career_agent_main


def main() -> int:
    parser = argparse.ArgumentParser(description="Compatibility shim for strategist.py")
    parser.add_argument("--date", required=True, help="Target date YYYY-MM-DD.")
    args = parser.parse_args()
    return career_agent_main(
        [
            "strategize",
            "--date",
            args.date,
            "--mode",
            "run",
            "--backend",
            "claude_cli",
            "--model",
            "claude-sonnet-4-6",
        ]
    )


if __name__ == "__main__":
    sys.exit(main())
