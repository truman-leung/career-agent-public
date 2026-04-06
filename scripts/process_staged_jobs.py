"""Deprecated legacy staging merger kept only for reference and manual recovery.

This script predates the current unified CLI and writes directly into shared
raw, quarantine, and registry paths. Prefer the supported `career-agent`
commands for normal operation.
"""

import glob
import json
import os
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from career_agent.raw_ingestion import normalize_job_payload, partition_records_for_ingestion, quarantine_payload
from career_agent.recuration import build_recuration_queue_payload, load_json_if_exists, recuration_queue_path

# Paths
STAGING_DIR = os.path.join(BASE_DIR, "data", "staging")
RAW_DATA_DIR = os.path.join(BASE_DIR, "data", "raw")
QUARANTINE_DIR = os.path.join(BASE_DIR, "data", "quarantine")
PROCESSED_IDS_PATH = os.path.join(BASE_DIR, "data", "processed_ids.json")
SESSION_LEDGER_PATH = os.path.join(STAGING_DIR, "session_ledger.txt")

def process_staging():
    print(
        "WARNING: scripts/process_staged_jobs.py is a deprecated legacy utility. "
        "Prefer the supported career-agent CLI flow for normal runs.",
        file=sys.stderr,
    )
    print(f"Scanning for staged files in: {STAGING_DIR}")
    staged_files = glob.glob(os.path.join(STAGING_DIR, "*.json"))

    if os.path.exists(SESSION_LEDGER_PATH):
        try:
            os.remove(SESSION_LEDGER_PATH)
            print("Cleared session ledger for next run.")
        except Exception as e:
            print(f"Failed to clear session ledger: {e}")

    if not staged_files:
        print("No staged files found. Exiting.")
        return

    # Load registry
    if os.path.exists(PROCESSED_IDS_PATH):
        try:
            with open(PROCESSED_IDS_PATH, 'r') as f:
                processed_ids = json.load(f)
        except json.JSONDecodeError:
            print("Error parsing registry. Defaulting to empty dict.")
            processed_ids = {}
    else:
        processed_ids = {}

    # Load today's raw listings or create schema
    today_date = datetime.now().strftime("%Y-%m-%d")
    raw_listings_path = os.path.join(RAW_DATA_DIR, f"{today_date}_job_listings.json")

    if os.path.exists(raw_listings_path):
        with open(raw_listings_path, 'r') as f:
            raw_data = json.load(f)
    else:
        raw_data = {
            "run_metadata": {
                "date": today_date,
                "timestamp": datetime.now().isoformat(),
                "sources_attempted": [],
                "total_ingested": 0,
                "duplicates_skipped": 0,
                "quarantined": 0,
                "quarantine_reasons": {},
                "errors": []
            },
            "records": []
        }

    records_for_validation = []
    pending_registry_updates = {}
    duplicates = 0

    for file_path in staged_files:
        try:
            with open(file_path, 'r') as f:
                job = json.load(f)
        except Exception as e:
            print(f"Failed to read {file_path}: {e}")
            continue

        try:
            record = normalize_job_payload(job, file_path, datetime.now().isoformat(), "auto_staging_merge")
        except Exception as e:
            print(f"Failed to normalize {file_path}: {e}")
            continue

        job_url = record['job_details'].get('job_url', '')
        ext_id = record['job_details'].get('external_id', '') or job_url.rstrip('/').split('/')[-1] or os.path.basename(file_path)
        company = record['job_details'].get('company', 'Unknown')
        title = record['job_details'].get('title', 'Unknown')
        internal_id = record['job_details'].get('id')

        # Deduplication check
        if ext_id in processed_ids:
            duplicates += 1
            os.remove(file_path)
            continue

        records_for_validation.append((record, file_path))
        pending_registry_updates[record['job_details'].get('id')] = {
            "ext_id": ext_id,
            "internal_id": internal_id,
            "company": company,
            "title": title,
            "first_seen": datetime.now().isoformat(),
            "last_seen": datetime.now().isoformat()
        }
        os.remove(file_path)

    valid_records, quarantined_records, quarantine_summary = partition_records_for_ingestion(records_for_validation)
    raw_data['records'].extend(valid_records)
    for record in valid_records:
        update = pending_registry_updates.get(record['job_details'].get('id'))
        if not update:
            continue
        processed_ids[update["ext_id"]] = {
            "internal_id": update["internal_id"],
            "company": update["company"],
            "title": update["title"],
            "first_seen": update["first_seen"],
            "last_seen": update["last_seen"],
        }

    # Update metadata and save
    raw_data['run_metadata']['total_ingested'] += len(valid_records)
    raw_data['run_metadata']['duplicates_skipped'] += duplicates
    raw_data['run_metadata']['quarantined'] += quarantine_summary['quarantined_records']
    combined_reasons = dict(raw_data['run_metadata'].get('quarantine_reasons', {}))
    for reason, count in quarantine_summary['quarantine_reasons'].items():
        combined_reasons[reason] = combined_reasons.get(reason, 0) + count
    raw_data['run_metadata']['quarantine_reasons'] = combined_reasons

    with open(PROCESSED_IDS_PATH, 'w') as f:
        json.dump(processed_ids, f, indent=2)

    with open(raw_listings_path, 'w') as f:
        json.dump(raw_data, f, indent=2)

    os.makedirs(QUARANTINE_DIR, exist_ok=True)
    quarantine_path = os.path.join(QUARANTINE_DIR, f"{today_date}_raw_quarantine.json")
    queue_path = recuration_queue_path(Path(QUARANTINE_DIR), today_date)
    with open(quarantine_path, 'w') as f:
        json.dump(quarantine_payload(today_date, staged_files, quarantined_records), f, indent=2)
    queue_payload = build_recuration_queue_payload(
        today_date,
        staged_files,
        quarantined_records,
        existing_payload=load_json_if_exists(queue_path),
        retry_max_attempts=1,
    )
    with open(queue_path, 'w') as f:
        json.dump(queue_payload, f, indent=2)

    print(f"Successfully processed {len(valid_records)} new records (HLD Format strict).")
    print(f"Skipped {duplicates} duplicates.")
    print(f"Quarantined {quarantine_summary['quarantined_records']} records.")
    print(f"Retry queue written to {queue_path}.")

if __name__ == "__main__":
    process_staging()
