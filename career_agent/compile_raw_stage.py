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

"""
Own raw-compilation orchestration so the script wrapper can stay compatibility-only.
"""

import argparse
import glob
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .config import load_config, resolve_path
from .contracts import normalize_legacy_raw_batch, write_json
from .manifest import update_manifest
from .raw_ingestion import (
    apply_ingestion_validation,
    duplicate_bucket_key_for_record,
    duplicate_report_payload,
    normalize_job_payload,
    partition_records_for_ingestion,
    quarantine_payload,
    record_identity,
    select_best_duplicate_record,
)
from .recuration import build_recuration_queue_payload, load_json_if_exists, recuration_queue_path


REPO_ROOT = Path(__file__).resolve().parent.parent
JDS_DIR = REPO_ROOT / "data" / "raw" / "jds"
RAW_DATA_DIR = REPO_ROOT / "data" / "raw"


def compile_raw(target_date: str) -> None:
    """Compile per-job raw captures into canonical raw, quarantine, and retry outputs."""
    now_iso = datetime.now(timezone.utc).isoformat()
    jds_dir = Path(JDS_DIR)
    raw_data_dir = Path(RAW_DATA_DIR)

    output_path = raw_data_dir / f"{target_date}_job_listings.json"
    pattern = str(jds_dir / f"{target_date}_*.json")

    print(f"compile_raw — date: {target_date}")
    print(f"  JDs dir   : {jds_dir}")
    print(f"  Output    : {output_path}")

    input_files = sorted(glob.glob(pattern))
    print(f"  Files found: {len(input_files)}")
    if not input_files:
        print("  No JD files matched the date prefix. Nothing to compile.")
        return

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
        path = Path(file_path)
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            msg = f"Failed to read {path.name}: {exc}"
            print(f"  ERROR: {msg}")
            raw_data["run_metadata"]["errors"].append(msg)
            errors += 1
            continue

        try:
            record = normalize_job_payload(job, file_path, now_iso, "compile_raw")
        except Exception as exc:
            msg = f"Failed to normalise {path.name}: {exc}"
            print(f"  ERROR: {msg}")
            raw_data["run_metadata"]["errors"].append(msg)
            errors += 1
            continue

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
    raw_data["run_metadata"]["total_ingested"] = len(valid_records)
    raw_data["run_metadata"]["duplicates_skipped"] = duplicates_collapsed
    raw_data["run_metadata"]["quarantined"] = quarantine_summary["quarantined_records"]
    raw_data["run_metadata"]["quarantine_reasons"] = quarantine_summary["quarantine_reasons"]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(raw_data, indent=2, ensure_ascii=False), encoding="utf-8")

    config = load_config(REPO_ROOT)
    canonical = normalize_legacy_raw_batch(raw_data, target_date, str(output_path))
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
        inputs=[output_path],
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the legacy script arguments without changing the CLI contract."""
    parser = argparse.ArgumentParser(description="Compile per-job JD files into a single raw listings file.")
    parser.add_argument(
        "--date",
        default=datetime.now().strftime("%Y-%m-%d"),
        metavar="YYYY-MM-DD",
        help="Date to compile for (default: today)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Provide a stable script-style main for wrappers and tests."""
    args = parse_args(argv)
    compile_raw(args.date)
    return 0
