import tempfile
import unittest
from pathlib import Path

import career_agent.strategist_service as strategist_service
from career_agent.config import load_config
from career_agent.profiles import activate_profile
from career_agent.strategist_service import export_manual_bundle, prepare_strategist_input
from tests.public_test_helpers import PUBLIC_RUN_DATE, make_public_test_config, seed_public_filtered_batch


REPO_ROOT = Path(__file__).resolve().parents[2]


class StrategistPrepTest(unittest.TestCase):
    def test_strategist_service_facade_keeps_public_entrypoints(self) -> None:
        self.assertTrue(callable(strategist_service.prepare_strategist_input))
        self.assertTrue(callable(strategist_service.export_manual_bundle))
        self.assertTrue(callable(strategist_service.strategize_next))
        self.assertTrue(callable(strategist_service.submit_strategist_job))
        self.assertTrue(callable(strategist_service.validate_and_materialize))
        self.assertTrue(callable(strategist_service.run_automated_strategist))
        self.assertTrue(callable(strategist_service._force_rerun_backup_stamp))

    def test_prepare_strategist_input_builds_single_job_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            activate_profile(config, "example")
            prepared = prepare_strategist_input(config, PUBLIC_RUN_DATE)

            self.assertEqual(len(prepared["jobs"]), 3)
            self.assertEqual(prepared["profile"]["slug"], "example")
            first_job = prepared["jobs"][0]
            self.assertEqual(first_job["response_template"]["batch_type"], "strategist_record_evaluation_v2")
            self.assertIn("jd_focus", first_job["input_record"])
            self.assertNotIn("raw_description", first_job["input_record"])
            self.assertIn("excerpt", first_job["input_record"]["jd_focus"])
            self.assertIn("Job Evidence Context:", first_job["user_message"])
            self.assertIn("Input Record:", first_job["user_message"])
            self.assertIn("Response Template:", first_job["user_message"])
            self.assertIn("Do not give benefit-of-the-doubt credit", first_job["user_message"])
            self.assertIn("win_probability means interview likelihood", first_job["user_message"])
            self.assertIn("[System Prompt]", first_job["manual_prompt"])
            self.assertNotIn("rank", first_job["response_template"]["evaluation"])
            self.assertNotIn("strategic_score", first_job["response_template"]["evaluation"])
            self.assertIn("selected_evidence_cards", first_job["prompt_evidence"])
            self.assertIn("resolved_budget_chars", first_job["selected_evidence"])
            self.assertEqual(first_job["selected_evidence"]["profile_slug"], "example")
            self.assertIn("strategist_record_evaluation_v2", first_job["manual_prompt"])
            self.assertNotIn("strategist_response_v2", prepared["system_prompt"])
            self.assertNotIn("records[]", prepared["system_prompt"])
            self.assertNotIn("Ranked roles must also include", prepared["system_prompt"])
            self.assertNotIn("strategist_response_v2", first_job["manual_prompt"])
            self.assertIn("Set evaluation.status to evaluated.", first_job["user_message"])
            self.assertIn("Return the same canonical_record_id, normalized_job_key, and alias_record_ids", first_job["user_message"])

    def test_prepare_strategist_input_exposes_alias_ids_and_queue_records(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            activate_profile(config, "example")
            prepared = prepare_strategist_input(config, PUBLIC_RUN_DATE)

            duplicate_jobs = [job for job in prepared["jobs"] if job["alias_record_ids"]]
            self.assertGreater(len(duplicate_jobs), 0)
            self.assertEqual(len(prepared["jobs"]), len(prepared["queue_records"]))
            self.assertIn("normalized_job_key", prepared["jobs"][0]["input_record"])
            self.assertIn("alias_record_ids", prepared["jobs"][0]["input_record"])
            self.assertIn("selected_evidence_path", prepared["queue_records"][0])
            self.assertEqual(prepared["filtered_batch"]["run"]["profile_slug"], "example")

    def test_system_prompt_only_keeps_policy_sections_from_prompt_reference(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            activate_profile(config, "example")

            prepared = prepare_strategist_input(config, PUBLIC_RUN_DATE)

            self.assertIn("If the evidence pack does not prove a competency", prepared["system_prompt"])
            self.assertIn("Hard skills and domain gaps matter most.", prepared["system_prompt"])
            self.assertNotIn("The strategist receives:", prepared["system_prompt"])
            self.assertNotIn("batch_type: strategist_record_evaluation_v2", prepared["system_prompt"])
            self.assertNotIn("batch_type: strategist_response_v2", prepared["system_prompt"])

    def test_export_manual_bundle_writes_profile_scoped_outputs_for_example(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            activate_profile(config, "example")
            results = export_manual_bundle(
                config,
                PUBLIC_RUN_DATE,
                backend="manual_chat",
                model_name="gpt-5.4",
            )

            self.assertTrue(results["queue"].exists())
            self.assertIn("/example/", str(results["queue"]))
            self.assertIn("/example/", str(results["run_dir"]))
            self.assertTrue((temp_root / "data" / "staging" / "example" / f"{PUBLIC_RUN_DATE}_strategist").exists())


if __name__ == "__main__":
    unittest.main()
