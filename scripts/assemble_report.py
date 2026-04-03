#!/usr/bin/env python3
"""Compatibility shim for deterministic report rendering."""

import argparse
import os
import sys
from datetime import date

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from career_agent.cli import main as career_agent_main


def assemble(run_date: str) -> None:
    raise SystemExit(career_agent_main(["render-report", "--date", run_date]))


def main() -> None:
    parser = argparse.ArgumentParser(description="Compatibility shim for assemble_report.py")
    parser.add_argument(
        "--date",
        default=date.today().isoformat(),
        metavar="YYYY-MM-DD",
        help="Date to render for (default: today)",
    )
    args = parser.parse_args()
    assemble(args.date)


if __name__ == "__main__":
    main()
