#!/usr/bin/env python3
"""
compile_raw.py — Compile per-job JSON files from data/raw/jds/ into a single
dated raw listings file at data/raw/[DATE]_job_listings.json.

Replaces process_staged_jobs.py for the JD-file-based ingestion workflow.

Usage:
    python scripts/compile_raw.py [--date YYYY-MM-DD]

Options:
    --date YYYY-MM-DD   Date to compile for (defaults to today)
"""

import argparse
from collections import defaultdict
import glob
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from career_agent.config import load_config, resolve_path
from career_agent.contracts import normalize_legacy_raw_batch, write_json
from career_agent.manifest import update_manifest
from career_agent.raw_ingestion import (
    apply_ingestion_validation,
    duplicate_bucket_key_for_record,
    duplicate_report_payload,
    normalize_job_payload,
    partition_records_for_ingestion,
    quarantine_payload,
    record_identity,
    select_best_duplicate_record,
)
from career_agent.recuration import build_recuration_queue_payload, load_json_if_exists, recuration_queue_path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
JDS_DIR = os.path.join(BASE_DIR, "data", "raw", "jds")
RAW_DATA_DIR = os.path.join(BASE_DIR, "data", "raw")
PROCESSED_IDS_PATH = os.path.join(BASE_DIR, "data", "processed_ids.json")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def compile_raw(target_date: str) -> None:
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    output_path = os.path.join(RAW_DATA_DIR, f"{target_date}_job_listings.json")
    pattern = os.path.join(JDS_DIR, f"{target_date}_*.json")

    print(f"compile_raw — date: {target_date}")
    print(f"  JDs dir   : {JDS_DIR}")
    print(f"  Output    : {output_path}")

    # Discover input files
    input_files = sorted(glob.glob(pattern))
    print(f"  Files found: {len(input_files)}")

    if not input_files:
        print("  No JD files matched the date prefix. Nothing to compile.")
        return

    # Build fresh output structure (idempotent — always overwrites)
    raw_data: dict = {
        "run_metadata": {
            "date": target_date,
            "timestamp": now_iso,
            "sources_attempted": [],
            "total_ingested": 0,
            "duplicates_skipped": 0,
            "quarantined": 0,
            "quarantine_reasons": {},
            "errors": [],
        },
        "records": [],
    }

    records_for_validation = []
    duplicate_groups = []
    duplicates_collapsed = 0
    errors = 0

    for file_path in input_files:
        try:
            with open(file_path, "r", encoding="utf-8") as fh:
                job = json.load(fh)
        except Exception as exc:
            msg = f"Failed to read {os.path.basename(file_path)}: {exc}"
            print(f"  ERROR: {msg}")
            raw_data["run_metadata"]["errors"].append(msg)
            errors += 1
            continue

        try:
            record = normalize_job_payload(job, file_path, now_iso, "compile_raw")
        except Exception as exc:
            msg = f"Failed to normalise {os.path.basename(file_path)}: {exc}"
            print(f"  ERROR: {msg}")
            raw_data["run_metadata"]["errors"].append(msg)
            errors += 1
            continue

        # Track sources
        source = record["metadata"].get("source", "unknown")
        if source not in raw_data["run_metadata"]["sources_attempted"]:
            raw_data["run_metadata"]["sources_attempted"].append(source)

        apply_ingestion_validation(record, file_path)
        records_for_validation.append((record, file_path))

    grouped_records: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for record, source_path in records_for_validation:
        grouped_records[duplicate_bucket_key_for_record(record)].append((record, source_path))

    deduped_records_with_sources = []
    for bucket_key, members in grouped_records.items():
        if len(members) == 1:
            deduped_records_with_sources.append(members[0])
            continue
        winner_record = select_best_duplicate_record([record for record, _ in members])
        winner_source_path = next(source_path for record, source_path in members if record is winner_record)
        deduped_records_with_sources.append((winner_record, winner_source_path))
        duplicates_collapsed += len(members) - 1
        duplicate_groups.append(
            {
                "duplicate_bucket_key": bucket_key,
                "winner_record_id": winner_record.get("job_details", {}).get("id"),
                "winner_source_path": winner_source_path,
                "winner_identity": record_identity(winner_record),
                "dropped_records": [
                    {
                        "record_id": record.get("job_details", {}).get("id"),
                        "source_path": source_path,
                        "identity": record_identity(record),
                        "validation": record.get("artifacts", {}).get("ingestion_validation"),
                    }
                    for record, source_path in members
                    if record is not winner_record
                ],
            }
        )

    valid_records, quarantined_records, quarantine_summary = partition_records_for_ingestion(deduped_records_with_sources)
    raw_data["records"] = valid_records

    # Update summary counts
    raw_data["run_metadata"]["total_ingested"] = len(valid_records)
    raw_data["run_metadata"]["duplicates_skipped"] = duplicates_collapsed
    raw_data["run_metadata"]["quarantined"] = quarantine_summary["quarantined_records"]
    raw_data["run_metadata"]["quarantine_reasons"] = quarantine_summary["quarantine_reasons"]

    # Write output (idempotent overwrite)
    os.makedirs(RAW_DATA_DIR, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as fh:
        json.dump(raw_data, fh, indent=2, ensure_ascii=False)

    repo_root = Path(BASE_DIR)
    config = load_config(repo_root)
    canonical = normalize_legacy_raw_batch(raw_data, target_date, output_path)
    canonical_path = resolve_path(config, "contracts_dir") / f"{target_date}_raw_batch_v2.json"
    quarantine_path = resolve_path(config, "quarantine_dir") / f"{target_date}_raw_quarantine.json"
    duplicates_path = resolve_path(config, "quarantine_dir") / f"{target_date}_raw_duplicates.json"
    queue_path = recuration_queue_path(resolve_path(config, "quarantine_dir"), target_date)
    existing_queue = load_json_if_exists(queue_path)
    write_json(canonical_path, canonical)
    write_json(quarantine_path, quarantine_payload(target_date, input_files, quarantined_records))
    write_json(duplicates_path, duplicate_report_payload(target_date, input_files, duplicate_groups))
    write_json(
        queue_path,
        build_recuration_queue_payload(
            target_date,
            input_files,
            quarantined_records,
            existing_payload=existing_queue,
            retry_max_attempts=1,
        ),
    )
    update_manifest(
        resolve_path(config, "manifests_dir"),
        target_date,
        "compile",
        "prepared",
        inputs=[Path(output_path)],
        outputs=[canonical_path, quarantine_path, duplicates_path, queue_path],
        metadata={
            "records_compiled": len(valid_records),
            "duplicates": duplicates_collapsed,
            "quarantined": quarantine_summary["quarantined_records"],
            "quarantine_reasons": quarantine_summary["quarantine_reasons"],
            "duplicate_groups": len(duplicate_groups),
        },
    )

    print()
    print(f"  Records compiled : {len(valid_records)}")
    print(f"  Duplicates skipped: {duplicates_collapsed}")
    print(f"  Quarantined      : {quarantine_summary['quarantined_records']}")
    if errors:
        print(f"  Errors           : {errors}")
    print(f"  Output written   : {output_path}")
    print(f"  Canonical batch  : {canonical_path}")
    print(f"  Quarantine batch : {quarantine_path}")
    print(f"  Duplicate report : {duplicates_path}")
    print(f"  Retry queue      : {queue_path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compile per-job JD files into a single raw listings file."
    )
    parser.add_argument(
        "--date",
        default=datetime.now().strftime("%Y-%m-%d"),
        metavar="YYYY-MM-DD",
        help="Date to compile for (default: today)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    compile_raw(args.date)
