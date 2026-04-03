import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path

from career_agent.cli import main


REPO_ROOT = Path(__file__).resolve().parent.parent


def make_payload() -> dict:
    return {
        "source": "LinkedIn",
        "external_id": "LinkedIn_4373017775",
        "title": "Senior Product Manager, Computational Design (Canada Remote)",
        "company": "Autodesk",
        "location": "Toronto, ON",
        "posted_date": "2026-04-01T00:00:00Z",
        "job_url": "https://www.linkedin.com/jobs/view/4373017775/",
        "raw_description": "Responsibilities\n" + ("Own complex platform strategy. " * 80),
        "raw_description_source": "browser_dom",
        "raw_description_capture_notes": "show_more_clicked; detail_pane_loaded",
        "location_type": "hybrid",
        "country": "CA",
        "hires_canadians_signal": "explicit",
        "application_type": "external",
    }


class CuratorCliTest(unittest.TestCase):
    def _config_path(self, temp_root: Path) -> Path:
        config_path = temp_root / "career-agent.test.yaml"
        config_path.write_text(
            "\n".join(
                [
                    "paths:",
                    f"  data_dir: {temp_root / 'data'}",
                    f"  raw_dir: {temp_root / 'data' / 'raw'}",
                    f"  jds_dir: {temp_root / 'data' / 'raw' / 'jds'}",
                    f"  processed_ids_path: {temp_root / 'data' / 'processed_ids.json'}",
                    f"  fresh_keys_path: {temp_root / 'data' / 'fresh_keys.json'}",
                    f"  filtered_dir: {temp_root / 'data' / 'filtered'}",
                    f"  reports_dir: {temp_root / 'data' / 'reports'}",
                    f"  staging_dir: {temp_root / 'data' / 'staging'}",
                    f"  contracts_dir: {temp_root / 'data' / 'contracts'}",
                    f"  quarantine_dir: {temp_root / 'data' / 'quarantine'}",
                    f"  manifests_dir: {temp_root / 'data' / 'manifests'}",
                    f"  logs_dir: {temp_root / 'logs'}",
                    f"  context_dir: {REPO_ROOT / 'Context'}",
                    f"  profiles_dir: {REPO_ROOT / 'Profiles'}",
                    f"  strategy_dir: {REPO_ROOT / 'Strategy Agent'}",
                    "profiles:",
                    "  default_profile: default",
                    "curator:",
                    "  validate_environment: false",
                    "  build_skip_list: false",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        (temp_root / "data").mkdir(parents=True, exist_ok=True)
        for profile_slug in ("default", "example"):
            profile_state_dir = temp_root / "data" / profile_slug
            profile_state_dir.mkdir(parents=True, exist_ok=True)
            (profile_state_dir / "processed_ids.json").write_text("{}", encoding="utf-8")
            (profile_state_dir / "fresh_keys.json").write_text("[]", encoding="utf-8")
        return config_path

    def _run_cli(self, config_path: Path, *args: str) -> tuple[int, dict]:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            rc = main(["--config", str(config_path), *args])
        output = buffer.getvalue().strip()
        return rc, json.loads(output)

    def _run_cli_with_stdin(self, config_path: Path, stdin_payload: str, *args: str) -> tuple[int, dict]:
        buffer = io.StringIO()
        with patch("sys.stdin", io.StringIO(stdin_payload)), redirect_stdout(buffer):
            rc = main(["--config", str(config_path), *args])
        output = buffer.getvalue().strip()
        return rc, json.loads(output)

    def test_prepare_curator_run_manual_writes_single_packet_context(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._config_path(Path(temp_dir))
            rc, payload = self._run_cli(
                config_path,
                "prepare-curator-run",
                "--date",
                "2026-04-02",
                "--mode",
                "manual",
                "--url",
                "https://www.linkedin.com/jobs/view/4373017775/",
            )

            self.assertEqual(rc, 0)
            self.assertEqual(payload["source_packet_count"], 1)
            context = json.loads(Path(payload["context_path"]).read_text(encoding="utf-8"))
            self.assertEqual(context["source_packets"][0]["packet_type"], "manual_url")

    def test_prepare_curator_run_scheduled_writes_packet_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._config_path(Path(temp_dir))
            rc, payload = self._run_cli(
                config_path,
                "prepare-curator-run",
                "--date",
                "2026-04-02",
                "--mode",
                "scheduled",
                "--sources",
                "linkedin",
                "--timeframe",
                "day",
            )

            self.assertEqual(rc, 0)
            self.assertGreater(payload["source_packet_count"], 1)
            context = json.loads(Path(payload["context_path"]).read_text(encoding="utf-8"))
            self.assertTrue(all(packet["packet_type"] == "linkedin_query" for packet in context["source_packets"]))

    def test_prepare_curator_run_profile_scopes_context_to_requested_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._config_path(Path(temp_dir))
            rc, payload = self._run_cli(
                config_path,
                "prepare-curator-run",
                "--date",
                "2026-04-03",
                "--mode",
                "scheduled",
                "--sources",
                "linkedin",
                "--timeframe",
                "week",
                "--profile",
                "example",
            )

            self.assertEqual(rc, 0)
            context = json.loads(Path(payload["context_path"]).read_text(encoding="utf-8"))
            self.assertEqual(context["run"]["profile_slug"], "example")
            self.assertIn("/data/staging/example/", context["profile_scope"]["context_path"])
            self.assertIn("/Context", " ".join(context["profile_scope"]["forbidden_read_paths"]))
            self.assertTrue(context["instructions"]["profile_isolation"])

    def test_curator_precheck_reports_freshness_skip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)
            (temp_root / "data" / "default" / "fresh_keys.json").write_text(
                json.dumps(["LinkedIn_4373017775"]),
                encoding="utf-8",
            )

            rc, payload = self._run_cli(
                config_path,
                "curator-precheck",
                "--source",
                "LinkedIn",
                "--external-id",
                "LinkedIn_4373017775",
                "--job-url",
                "https://www.linkedin.com/jobs/view/4373017775/",
                "--company",
                "Autodesk",
                "--title",
                "Senior Product Manager",
                "--location",
                "Toronto, ON",
                "--posted-date",
                "2026-04-01",
            )

            self.assertEqual(rc, 0)
            self.assertEqual(payload["status"], "skip")
            self.assertEqual(payload["decision"], "freshness_skip")

    def test_persist_and_finalize_curator_run_through_cli(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)
            input_path = temp_root / "captured.json"
            input_path.write_text(json.dumps(make_payload()), encoding="utf-8")

            persist_rc, persist_payload = self._run_cli(
                config_path,
                "persist-curated-job",
                "--date",
                "2026-04-02",
                "--input",
                str(input_path),
                "--mode",
                "scheduled",
                "--packet-id",
                "linkedin-test",
            )

            self.assertEqual(persist_rc, 0)
            self.assertEqual(persist_payload["status"], "written")
            self.assertTrue(Path(persist_payload["record_path"]).exists())

            finalize_rc, finalize_payload = self._run_cli(
                config_path,
                "finalize-curator-run",
                "--date",
                "2026-04-02",
                "--status",
                "completed",
            )

            self.assertEqual(finalize_rc, 0)
            self.assertEqual(finalize_payload["status"], "completed")
            self.assertTrue(Path(finalize_payload["manifest_path"]).exists())

    def test_persist_curated_job_accepts_stdin_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)

            persist_rc, persist_payload = self._run_cli_with_stdin(
                config_path,
                json.dumps(make_payload()),
                "persist-curated-job",
                "--date",
                "2026-04-02",
                "--input",
                "-",
                "--mode",
                "scheduled",
                "--packet-id",
                "linkedin-test-stdin",
            )

            self.assertEqual(persist_rc, 0)
            self.assertEqual(persist_payload["status"], "written")
            self.assertTrue(Path(persist_payload["record_path"]).exists())


if __name__ == "__main__":
    unittest.main()
