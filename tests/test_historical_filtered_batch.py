import tempfile
import unittest
from pathlib import Path

from career_agent.contracts import make_batch, write_json
from scripts.build_historical_filtered_batch import build_historical_filtered_batch, discover_filtered_batches


def record(record_id: str, company: str, title: str, ingested_at: str) -> dict:
    return {
        "record_id": record_id,
        "source_metadata": {
            "source": "LinkedIn",
            "ingested_at": ingested_at,
            "curator_version": "1.4",
            "session_id": "test",
            "source_url": f"https://example.com/jobs/{record_id}",
            "ingestion_mode": "scheduled",
            "tier": "unlisted",
            "discovery_source": "primary_search",
            "priority": False,
        },
        "job": {
            "external_id": record_id,
            "title": title,
            "company": company,
            "location": "Toronto, ON",
            "location_type": "remote",
            "country": "CA",
            "hires_canadians_signal": "explicit",
            "posted_date": "2026-04-01",
            "salary_min": None,
            "salary_max": None,
            "salary_currency": None,
            "salary_source": None,
            "comp_signals": None,
            "seniority_signals": [],
            "security_clearance": None,
            "application_type": "external",
            "is_promoted": False,
            "recruiter_name": None,
            "hiring_manager_name": None,
            "job_url": f"https://example.com/jobs/{record_id}",
            "raw_description": "Example description",
            "raw_description_source": "browser_dom",
            "raw_description_chars": 19,
            "raw_description_capture_notes": "captured",
        },
        "l0": {
            "result": "PASS",
            "flags": [],
            "flag_details": [],
            "fail_reason": None,
            "fail_detail": None,
            "filtered_at": ingested_at,
        },
        "evaluation": {
            "status": "pending",
        },
        "artifacts": {},
    }


class HistoricalFilteredBatchTest(unittest.TestCase):
    def test_build_historical_filtered_batch_merges_all_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            contracts_dir = Path(temp_dir)
            write_json(
                contracts_dir / "2026-03-31_filtered_batch_v2.json",
                make_batch(
                    "filtered_batch_v2",
                    "2026-03-31",
                    [record("rec-1", "Acme", "Senior PM", "2026-03-31T12:00:00Z")],
                    ["a.json"],
                ),
            )
            write_json(
                contracts_dir / "2026-04-01_filtered_batch_v2.json",
                make_batch(
                    "filtered_batch_v2",
                    "2026-04-01",
                    [record("rec-2", "Bravo", "Staff PM", "2026-04-01T12:00:00Z")],
                    ["b.json"],
                ),
            )

            input_paths = discover_filtered_batches(contracts_dir, "2026-04-02")
            payload = build_historical_filtered_batch(input_paths, "2026-04-02")

            self.assertEqual(payload["batch_type"], "filtered_batch_v2")
            self.assertEqual(payload["run"]["date"], "2026-04-02")
            self.assertEqual(payload["run"]["historical_merge"]["input_batch_count"], 2)
            self.assertEqual(payload["run"]["historical_merge"]["record_count"], 2)
            self.assertEqual(len(payload["records"]), 2)
            self.assertEqual([item["record_id"] for item in payload["records"]], ["rec-1", "rec-2"])
            self.assertEqual(payload["run"]["source_files"], ["a.json", "b.json"])


if __name__ == "__main__":
    unittest.main()
