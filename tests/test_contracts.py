import unittest
from pathlib import Path

from career_agent.contracts import load_json, normalize_legacy_raw_batch
from career_agent.validation import validate_canonical_batch


REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_ROOT = REPO_ROOT / "tests" / "fixtures"


class ContractsTest(unittest.TestCase):
    def test_normalize_legacy_raw_batch(self) -> None:
        source_path = FIXTURES_ROOT / "raw" / "legacy_job_listings_sample.json"
        payload = load_json(source_path)
        batch = normalize_legacy_raw_batch(payload, "2026-03-31", str(source_path))

        self.assertEqual(batch["schema_version"], "2.0")
        self.assertEqual(batch["batch_type"], "raw_batch_v2")
        self.assertGreater(len(batch["records"]), 0)
        self.assertIn("raw_description_source", batch["records"][0]["job"])
        self.assertIn("raw_description_chars", batch["records"][0]["job"])
        self.assertIn("ingestion_validation", batch["records"][0]["artifacts"])
        self.assertIn("identity", batch["records"][0]["artifacts"])
        self.assertEqual(validate_canonical_batch(batch, "raw_batch_v2"), [])


if __name__ == "__main__":
    unittest.main()
