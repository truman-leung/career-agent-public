import unittest

from career_agent.contracts import normalize_legacy_raw_batch
from career_agent.raw_ingestion import dedup_key_for_record, normalize_job_payload, partition_records_for_ingestion


LONG_DESCRIPTION = (
    "Responsibilities\n"
    + ("Build platform capabilities for enterprise identity and security systems. " * 20)
    + "\nRequirements\n"
    + ("7+ years product management experience with platform and compliance stakeholders. " * 12)
)


def make_hld_record(**job_overrides):
    job_details = {
        "id": "rec-1",
        "external_id": "123",
        "title": "Senior Product Manager",
        "company": "ExampleCo",
        "location": "Toronto, ON",
        "location_type": "remote",
        "country": "CA",
        "hires_canadians_signal": "explicit",
        "posted_date": "2026-03-31",
        "salary_min": 160000,
        "salary_max": 190000,
        "salary_currency": "CAD",
        "salary_source": "explicit",
        "comp_signals": "160000-190000 CAD",
        "seniority_signals": ["Senior", "7+ years"],
        "security_clearance": None,
        "application_type": "external",
        "is_promoted": False,
        "recruiter_name": None,
        "hiring_manager_name": None,
        "job_url": "https://example.com/jobs/123",
        "raw_description": LONG_DESCRIPTION,
        "raw_description_source": "browser_dom",
        "raw_description_chars": len(LONG_DESCRIPTION),
        "raw_description_capture_notes": "show_more_clicked",
    }
    job_details.update(job_overrides)
    return {
        "metadata": {
            "source": "LinkedIn",
            "ingested_at": "2026-03-31T00:00:00Z",
            "curator_version": "1.3",
            "session_id": "test",
            "source_url": "https://example.com/jobs/123",
            "ingestion_mode": "scheduled",
            "tier": "1A",
            "discovery_source": "primary_search",
            "priority": False,
        },
        "job_details": job_details,
    }


class RawIngestionTest(unittest.TestCase):
    def test_valid_source_extracted_text_passes(self) -> None:
        valid, quarantined, summary = partition_records_for_ingestion([(make_hld_record(), "file.json")])
        self.assertEqual(len(valid), 1)
        self.assertEqual(len(quarantined), 0)
        self.assertEqual(summary["quarantined_records"], 0)
        self.assertEqual(valid[0]["job_details"]["raw_description_chars"], len(LONG_DESCRIPTION))

    def test_model_generated_quarantines(self) -> None:
        record = make_hld_record(raw_description_source="model_generated")
        valid, quarantined, summary = partition_records_for_ingestion([(record, "file.json")])
        self.assertEqual(len(valid), 0)
        self.assertEqual(len(quarantined), 1)
        self.assertIn("MODEL_GENERATED_DESCRIPTION", quarantined[0]["quarantine_reasons"])
        self.assertEqual(summary["quarantined_records"], 1)

    def test_char_count_mismatch_quarantines(self) -> None:
        record = make_hld_record(raw_description_chars=10)
        _, quarantined, _ = partition_records_for_ingestion([(record, "file.json")])
        self.assertIn("RAW_DESCRIPTION_CHAR_MISMATCH", quarantined[0]["quarantine_reasons"])

    def test_suspicious_summary_quarantines(self) -> None:
        record = make_hld_record(
            raw_description=(
                "Based on the provided job description, this role likely focuses on growth strategy. "
                "Here is a summary of the position."
            ),
            raw_description_chars=118,
        )
        _, quarantined, _ = partition_records_for_ingestion([(record, "file.json")])
        self.assertIn("SUSPECT_SUMMARIZED_DESCRIPTION", quarantined[0]["quarantine_reasons"])

    def test_legacy_records_without_provenance_can_still_pass(self) -> None:
        legacy = make_hld_record(
            raw_description_source=None,
            raw_description_chars=None,
            raw_description_capture_notes=None,
        )
        valid, quarantined, _ = partition_records_for_ingestion([(legacy, "legacy.json")])
        self.assertEqual(len(valid), 1)
        self.assertEqual(len(quarantined), 0)

    def test_unknown_provenance_quarantines_for_new_records(self) -> None:
        record = make_hld_record(raw_description_source="unknown")
        _, quarantined, _ = partition_records_for_ingestion([(record, "file.json")])
        self.assertIn("UNKNOWN_DESCRIPTION_SOURCE", quarantined[0]["quarantine_reasons"])

    def test_flat_and_hld_paths_share_quarantine_logic(self) -> None:
        flat = normalize_job_payload(
            {
                "source": "LinkedIn",
                "external_id": "123",
                "title": "Senior Product Manager",
                "company": "ExampleCo",
                "job_url": "https://example.com/jobs/123",
                "raw_description": LONG_DESCRIPTION,
                "raw_description_source": "model_generated",
                "raw_description_chars": len(LONG_DESCRIPTION),
            },
            "flat.json",
            "2026-03-31T00:00:00Z",
            "test",
        )
        hld = make_hld_record(raw_description_source="model_generated")
        _, flat_quarantine, _ = partition_records_for_ingestion([(flat, "flat.json")])
        _, hld_quarantine, _ = partition_records_for_ingestion([(hld, "hld.json")])
        self.assertEqual(flat_quarantine[0]["quarantine_reasons"], hld_quarantine[0]["quarantine_reasons"])

    def test_quarantined_records_do_not_enter_canonical_raw_batch(self) -> None:
        valid, quarantined, summary = partition_records_for_ingestion(
            [
                (make_hld_record(external_id="123"), "good.json"),
                (make_hld_record(id="rec-2", external_id="456", raw_description_source="model_generated"), "bad.json"),
            ]
        )
        raw_payload = {"records": valid}
        batch = normalize_legacy_raw_batch(raw_payload, "2026-03-31", "data/raw/2026-03-31_job_listings.json")
        self.assertEqual(len(batch["records"]), 1)
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(summary["quarantined_records"], 1)
        self.assertEqual(batch["records"][0]["job"]["raw_description_chars"], len(LONG_DESCRIPTION))

    def test_dedup_key_uses_canonical_source_slug_and_external_id(self) -> None:
        record = make_hld_record(external_id="LinkedIn_123")
        self.assertEqual(dedup_key_for_record(record), "linkedin_123")

    def test_new_curator_version_requires_explicit_provenance(self) -> None:
        record = make_hld_record(
            raw_description_source=None,
            raw_description_chars=None,
            raw_description_capture_notes=None,
        )
        record["metadata"]["curator_version"] = "1.4"
        _, quarantined, _ = partition_records_for_ingestion([(record, "new.json")])
        self.assertIn("UNKNOWN_DESCRIPTION_SOURCE", quarantined[0]["quarantine_reasons"])


if __name__ == "__main__":
    unittest.main()
