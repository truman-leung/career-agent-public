import json
import tempfile
import unittest
from pathlib import Path

from career_agent.config import load_config
from career_agent.contracts import load_json
from career_agent.strategist_service import export_manual_bundle, strategize_next, submit_strategist_job
from tests.public_test_helpers import (
    PUBLIC_RUN_DATE,
    make_public_test_config,
    make_valid_record_submission,
    seed_public_filtered_batch,
)

class StrategistQueueTest(unittest.TestCase):
    def _config(self, temp_root: Path) -> dict:
        return make_public_test_config(temp_root)

    def test_strategize_next_marks_only_one_job_in_progress(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            exported = export_manual_bundle(config, PUBLIC_RUN_DATE)
            initial_queue = load_json(exported["queue"])

            first = strategize_next(config, PUBLIC_RUN_DATE)
            second = strategize_next(config, PUBLIC_RUN_DATE)
            queue_payload = load_json(exported["queue"])

            self.assertIsNotNone(first["entry"])
            self.assertTrue(second["already_in_progress"])
            self.assertEqual(first["entry"]["canonical_record_id"], second["entry"]["canonical_record_id"])
            self.assertEqual(sum(1 for entry in queue_payload["records"] if entry["status"] == "in_progress"), 1)
            self.assertTrue(Path(initial_queue["records"][0]["selected_evidence_path"]).exists())

    def test_submit_strategist_job_stores_valid_payload_and_marks_completion(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            exported = export_manual_bundle(config, PUBLIC_RUN_DATE)
            next_result = strategize_next(config, PUBLIC_RUN_DATE)
            entry = next_result["entry"]

            payload = make_valid_record_submission(entry)
            submission_path = temp_root / "submission.json"
            submission_path.write_text(json.dumps(payload), encoding="utf-8")

            result = submit_strategist_job(config, PUBLIC_RUN_DATE, submission_path)
            queue_payload = load_json(exported["queue"])
            updated_entry = next(item for item in queue_payload["records"] if item["canonical_record_id"] == entry["canonical_record_id"])

            self.assertEqual(result["status"], "completed")
            self.assertEqual(updated_entry["status"], "completed")
            self.assertTrue(Path(updated_entry["output_path"]).exists())

    def test_submit_strategist_job_writes_validation_errors_for_invalid_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            export_manual_bundle(config, PUBLIC_RUN_DATE)
            next_result = strategize_next(config, PUBLIC_RUN_DATE)
            entry = next_result["entry"]

            payload = make_valid_record_submission(entry, include_rank=True)
            submission_path = temp_root / "invalid_submission.json"
            submission_path.write_text(json.dumps(payload), encoding="utf-8")

            result = submit_strategist_job(config, PUBLIC_RUN_DATE, submission_path)

            self.assertEqual(result["status"], "invalid")
            self.assertTrue(Path(result["validation_errors_path"]).exists())
            self.assertIn("evaluation.rank must not be supplied by the evaluator.", result["errors"])


if __name__ == "__main__":
    unittest.main()
