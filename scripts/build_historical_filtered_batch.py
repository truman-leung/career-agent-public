#!/usr/bin/env python3
"""
build_historical_filtered_batch.py — build a one-off synthetic filtered batch
by merging all canonical filtered batches currently present in data/contracts/.

This is intended for one-off strategist runs across all collected jobs,
regardless of the original run date.

Usage:
    python3 scripts/build_historical_filtered_batch.py --date YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from career_agent.config import load_config, resolve_path
from career_agent.contracts import is_canonical_batch, load_json, make_batch, write_json


def _record_sort_key(record: Dict[str, Any]) -> tuple[str, str, str, str]:
    source_metadata = record.get("source_metadata", {})
    job = record.get("job", {})
    return (
        str(source_metadata.get("ingested_at") or ""),
        str(job.get("company") or ""),
        str(job.get("title") or ""),
        str(record.get("record_id") or ""),
    )


def discover_filtered_batches(contracts_dir: Path, target_date: str) -> List[Path]:
    target_name = f"{target_date}_filtered_batch_v2.json"
    return sorted(
        path
        for path in contracts_dir.glob("*_filtered_batch_v2.json")
        if path.name != target_name
    )


def build_historical_filtered_batch(input_paths: Iterable[Path], target_date: str) -> Dict[str, Any]:
    records: List[Dict[str, Any]] = []
    source_files: List[str] = []
    input_files: List[str] = []

    for path in input_paths:
        payload = load_json(path)
        if not is_canonical_batch(payload, "filtered_batch_v2"):
            raise ValueError(f"Expected canonical filtered_batch_v2: {path}")
        input_files.append(str(path))
        records.extend(payload.get("records", []))
        source_files.extend(payload.get("run", {}).get("source_files", []))

    merged = make_batch(
        "filtered_batch_v2",
        target_date,
        sorted(records, key=_record_sort_key),
        sorted(set(source_files)),
    )
    merged["run"]["input_filtered_batches"] = input_files
    merged["run"]["historical_merge"] = {
        "mode": "all_filtered_batches",
        "input_batch_count": len(input_files),
        "record_count": len(records),
    }
    return merged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a one-off all-history filtered batch for strategist runs.")
    parser.add_argument("--date", required=True, help="Synthetic target run date YYYY-MM-DD.")
    args = parser.parse_args(argv)

    repo_root = Path(BASE_DIR)
    config = load_config(repo_root)
    contracts_dir = resolve_path(config, "contracts_dir")
    output_path = contracts_dir / f"{args.date}_filtered_batch_v2.json"

    input_paths = discover_filtered_batches(contracts_dir, args.date)
    if not input_paths:
        raise FileNotFoundError(f"No canonical filtered batches found in {contracts_dir}")

    payload = build_historical_filtered_batch(input_paths, args.date)
    write_json(output_path, payload)

    print(json.dumps(
        {
            "output_path": str(output_path),
            "input_batch_count": payload["run"]["historical_merge"]["input_batch_count"],
            "record_count": payload["run"]["historical_merge"]["record_count"],
        },
        indent=2,
        ensure_ascii=False,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
