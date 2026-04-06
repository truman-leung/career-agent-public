import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from career_agent.cli import build_parser, cmd_strategize
from career_agent.config import load_config
from career_agent.contracts import load_json
from career_agent.ranker import queue_counts
from career_agent.strategist_service import export_manual_bundle, strategize_next, submit_strategist_job
from tests.public_test_helpers import (
    PUBLIC_RUN_DATE,
    make_public_test_config,
    make_valid_record_submission,
    seed_public_filtered_batch,
)

class StrategistForceRerunTest(unittest.TestCase):
    def _config(self, temp_root: Path) -> dict:
        return make_public_test_config(temp_root)

    def test_strategize_parser_accepts_force_rerun_only_on_strategize(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["strategize", "--date", "2026-04-01", "--mode", "export", "--force-rerun"])
        self.assertTrue(args.force_rerun)
        with self.assertRaises(SystemExit):
            parser.parse_args(["strategize-next", "--date", "2026-04-01", "--force-rerun"])

    def test_cmd_strategize_threads_force_rerun_to_export_and_run(self) -> None:
        config = load_config(Path(__file__).resolve().parents[2])
        stdout = io.StringIO()
        with patch("career_agent.cli_strategist.export_manual_bundle", return_value={"run_dir": Path("/tmp/run")}) as export_mock:
            with contextlib.redirect_stdout(stdout):
                rc = cmd_strategize(
                    argparse.Namespace(
                        date="2026-04-01",
                        mode="export",
                        backend="manual_chat",
                        model="gpt-5.4",
                        force_rerun=True,
                    ),
                    config,
                )
        self.assertEqual(rc, 0)
        export_mock.assert_called_once_with(
            config,
            "2026-04-01",
            backend="manual_chat",
            model_name="gpt-5.4",
            force_rerun=True,
        )

        stdout = io.StringIO()
        with patch("career_agent.cli_strategist.run_automated_strategist", return_value={"canonical": Path("/tmp/evaluated.json")}) as run_mock:
            with contextlib.redirect_stdout(stdout):
                rc = cmd_strategize(
                    argparse.Namespace(
                        date="2026-04-01",
                        mode="run",
                        backend="anthropic",
                        model="claude-sonnet-4-6",
                        force_rerun=True,
                    ),
                    config,
                )
        self.assertEqual(rc, 0)
        run_mock.assert_called_once_with(
            config,
            "2026-04-01",
            "anthropic",
            "claude-sonnet-4-6",
            force_rerun=True,
        )

    def test_force_rerun_archives_existing_run_and_resets_queue(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            exported = export_manual_bundle(config, PUBLIC_RUN_DATE)

            first = strategize_next(config, PUBLIC_RUN_DATE)
            first_entry = first["entry"]
            valid_payload = make_valid_record_submission(first_entry)
            valid_path = temp_root / "valid_submission.json"
            valid_path.write_text(json.dumps(valid_payload), encoding="utf-8")
            submit_strategist_job(config, PUBLIC_RUN_DATE, valid_path)

            second = strategize_next(config, PUBLIC_RUN_DATE)
            second_entry = second["entry"]
            invalid_payload = make_valid_record_submission(second_entry, include_rank=True)
            invalid_path = temp_root / "invalid_submission.json"
            invalid_path.write_text(json.dumps(invalid_payload), encoding="utf-8")
            submit_strategist_job(config, PUBLIC_RUN_DATE, invalid_path)

            third = strategize_next(config, PUBLIC_RUN_DATE)
            self.assertIsNotNone(third["entry"])

            old_queue = load_json(exported["queue"])
            old_counts = queue_counts(old_queue)
            self.assertEqual(old_counts["completed"], 1)
            self.assertEqual(old_counts["invalid"], 1)
            self.assertEqual(old_counts["pending"], len(old_queue["records"]) - 3)

            rerun = export_manual_bundle(config, PUBLIC_RUN_DATE, force_rerun=True)
            self.assertIn("archived_run", rerun)
            archived_run = Path(rerun["archived_run"])
            self.assertTrue(archived_run.exists())

            new_queue = load_json(rerun["queue"])
            new_counts = queue_counts(new_queue)
            self.assertEqual(new_counts["completed"], 0)
            self.assertEqual(new_counts["invalid"], 0)
            self.assertEqual(new_counts["pending"], len(new_queue["records"]))
            self.assertTrue(all(entry["status"] == "pending" for entry in new_queue["records"]))

            archived_queue = load_json(archived_run / "queue.json")
            archived_counts = queue_counts(archived_queue)
            self.assertEqual(archived_counts["completed"], 1)
            self.assertEqual(archived_counts["invalid"], 1)
            self.assertEqual(archived_counts["pending"], len(archived_queue["records"]) - 3)
            self.assertTrue(any(entry["status"] == "in_progress" for entry in archived_queue["records"]))
            self.assertEqual(len(list((archived_run / "jobs").glob("*/evaluation.json"))), 1)
            self.assertEqual(len(list((archived_run / "jobs").glob("*/validation_errors.json"))), 1)

    def test_force_rerun_is_noop_when_no_existing_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            exported = export_manual_bundle(config, PUBLIC_RUN_DATE, force_rerun=True)
            self.assertNotIn("archived_run", exported)
            self.assertTrue(Path(exported["queue"]).exists())

    def test_force_rerun_backup_names_remain_unique_on_collision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)
            export_manual_bundle(config, PUBLIC_RUN_DATE)
            with patch("career_agent.strategist_service._force_rerun_backup_stamp", return_value="20260402T120000Z"):
                first = export_manual_bundle(config, PUBLIC_RUN_DATE, force_rerun=True)
                second = export_manual_bundle(config, PUBLIC_RUN_DATE, force_rerun=True)

            self.assertEqual(Path(first["archived_run"]).name, f"{PUBLIC_RUN_DATE}_strategist.bak.20260402T120000Z")
            self.assertEqual(Path(second["archived_run"]).name, f"{PUBLIC_RUN_DATE}_strategist.bak.20260402T120000Z-2")


if __name__ == "__main__":
    unittest.main()
