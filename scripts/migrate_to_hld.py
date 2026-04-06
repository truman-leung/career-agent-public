"""Deprecated one-off migration helper kept for legacy data recovery only.

This script rewrites raw files in place and preserves historical provenance
assumptions from an older contract. It is not part of the supported runtime.
"""

import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
raw_data_dir = os.path.join(BASE_DIR, "data", "raw")

def migrate():
    print(
        "WARNING: scripts/migrate_to_hld.py is a deprecated legacy migrator. "
        "Review outputs carefully before relying on them.",
        file=sys.stderr,
    )
    # Only migrate today's for now, or just iterate all in raw/
    files = [f for f in os.listdir(raw_data_dir) if f.endswith('_job_listings.json')]
    for file in files:
        file_path = os.path.join(raw_data_dir, file)
        with open(file_path, 'r') as f:
            data = json.load(f)

        new_records = []
        for r in data.get('records', []):
            # Check if it's already migrated
            if 'job_details' in r and 'metadata' in r:
                new_records.append(r)
                continue

            old_meta = r.get('metadata', {})

            new_record = {
                "metadata": {
                    "source": r.get('source', 'unknown'),
                    "ingested_at": old_meta.get('ingested_at', ''),
                    "curator_version": "1.3",
                    "session_id": old_meta.get('session_id', 'unknown'),
                    "source_url": r.get('job_url', ''),
                    "ingestion_mode": old_meta.get('ingestion_mode', 'scheduled'),
                    "tier": r.get('tier', 'unlisted'),
                    "discovery_source": old_meta.get('discovery_source', 'primary_search'),
                    "priority": old_meta.get('priority', False)
                },
                "job_details": {
                    "id": r.get('uuid', ''),
                    "external_id": r.get('external_id', ''),
                    "title": r.get('title', ''),
                    "company": r.get('company', ''),
                    "location": r.get('location', ''),
                    "location_type": r.get('location_type', 'unspecified'),
                    "country": r.get('country', 'unspecified'),
                    "hires_canadians_signal": r.get('hires_canadians_signal', 'unknown'),
                    "posted_date": r.get('posted_date', ''),
                    "salary_min": r.get('salary_min', None),
                    "salary_max": r.get('salary_max', None),
                    "salary_currency": r.get('salary_currency', None),
                    "salary_source": r.get('salary_source', None),
                    "comp_signals": r.get('comp_signals', ''), # We keep this as legacy/raw extraction
                    "seniority_signals": [r.get('seniority_signals', '')] if isinstance(r.get('seniority_signals'), str) else r.get('seniority_signals', []),
                    "security_clearance": r.get('security_clearance', None),
                    "application_type": r.get('application_type', 'unknown'),
                    "is_promoted": r.get('is_promoted', False),
                    "recruiter_name": r.get('recruiter_name', None),
                    "hiring_manager_name": r.get('hiring_manager_name', None),
                    "job_url": r.get('job_url', ''),
                    "raw_description": r.get('raw_description', ''),
                    "raw_description_source": r.get('raw_description_source', None),
                    "raw_description_chars": r.get('raw_description_chars', None),
                    "raw_description_capture_notes": r.get('raw_description_capture_notes', None),
                }
            }
            new_records.append(new_record)

        data['records'] = new_records
        with open(file_path, 'w') as f:
            json.dump(data, f, indent=2)

    print("Migration complete.")

if __name__ == "__main__":
    migrate()
