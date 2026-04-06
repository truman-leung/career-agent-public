import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from career_agent.cli import main
from career_agent.config import load_config
from career_agent.curator_persistence import write_curator_profile_run_summary
from career_agent.profiles import activate_profile
from tests.public_test_helpers import make_benchmark_packet_result


REPO_ROOT = Path(__file__).resolve().parents[2]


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

    def test_python_module_entrypoint_dispatches_cli_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._config_path(Path(temp_dir))
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "career_agent.cli",
                    "--config",
                    str(config_path),
                    "prepare-curator-run",
                    "--date",
                    "2026-04-02",
                    "--mode",
                    "manual",
                    "--url",
                    "https://example.com/careers",
                ],
                cwd=REPO_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            payload = json.loads(completed.stdout.strip())
            self.assertEqual(payload["source_packet_count"], 1)
            self.assertTrue(str(payload["context_path"]).endswith("2026-04-02_curator_context.json"))

    def test_sync_career_logic_check_reports_in_sync_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._config_path(Path(temp_dir))
            rc, payload = self._run_cli(
                config_path,
                "sync-career-logic",
                "--profile",
                "default",
                "--check",
            )

            self.assertEqual(rc, 0)
            self.assertTrue(payload["in_sync"])
            self.assertFalse(payload["changed"])
            self.assertIn("3.2 Title Include List", payload["managed_sections"])

    def test_prepare_curator_run_warns_when_active_curator_lock_exists(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = self._config_path(Path(temp_dir))
            with patch(
                "career_agent.cli_curator.inspect_curator_run_lock",
                return_value={
                    "active_curator_lock": True,
                    "active_curator_lock_stale": False,
                    "active_curator_lock_path": str(Path(temp_dir) / "data" / "manifests" / "default" / "curator_active.lock.json"),
                    "active_curator_pid": 4242,
                    "active_curator_command": "curate-local --mode scheduled",
                    "active_curator_profile": "default",
                    "active_curator_run_date": "2026-04-04",
                    "active_curator_mode": "scheduled",
                    "active_curator_started_at": "2026-04-04T13:00:00Z",
                    "active_curator_target_url": "",
                    "active_curator_browser_backend": "playwright_mcp",
                    "active_curator_navigation_backend": "browserless_v2",
                    "active_curator_shared_browser_context": True,
                },
            ):
                rc, payload = self._run_cli(
                    config_path,
                    "prepare-curator-run",
                    "--date",
                    "2026-04-02",
                    "--mode",
                    "manual",
                    "--url",
                    "https://example.com/careers",
                )

            self.assertEqual(rc, 0)
            self.assertTrue(payload["active_curator_lock"])
            self.assertTrue(payload["warnings"])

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
                "career-pages",
                "--timeframe",
                "day",
                "--profile",
                "example",
                "--tiers",
                "1A",
            )

            self.assertEqual(rc, 0)
            self.assertGreater(payload["source_packet_count"], 0)
            context = json.loads(Path(payload["context_path"]).read_text(encoding="utf-8"))
            self.assertTrue(all(packet["packet_type"] == "career_page" for packet in context["source_packets"]))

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

    def test_evaluate_curator_run_health_cli_returns_zero_for_healthy_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)
            truman_config = load_config(REPO_ROOT, config_path)
            write_curator_profile_run_summary(
                truman_config,
                "2026-04-05",
                "healthy-run",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "t1", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "t2", "packet_type": "career_page", "target_url": "https://jobs.lever.co/plusgrade", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                        {"packet_id": "t3", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/cohere", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                    ],
                },
            )
            mr_config = load_config(REPO_ROOT, config_path)
            activate_profile(mr_config, "example")
            write_curator_profile_run_summary(
                mr_config,
                "2026-04-05",
                "healthy-run",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "m1", "packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                        {"packet_id": "m2", "packet_type": "career_page", "target_url": "https://careers.veeva.com/", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "m3", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                    ],
                },
            )
            example_config = load_config(REPO_ROOT, config_path)
            activate_profile(example_config, "example")
            write_curator_profile_run_summary(
                example_config,
                "2026-04-05",
                "healthy-run",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "e1", "packet_type": "career_page", "target_url": "https://www.benchsci.com/careers", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "e2", "packet_type": "career_page", "target_url": "https://www.ontariohealth.ca/careers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                    ],
                },
            )

            rc, payload = self._run_cli(
                config_path,
                "evaluate-curator-run-health",
                "--date",
                "2026-04-05",
                "--run-id",
                "healthy-run",
                "--version",
                "balanced_v1",
            )

            self.assertEqual(rc, 0)
            self.assertTrue(payload["healthy"])
            self.assertEqual(payload["verdict"], "HEALTHY")

    def test_evaluate_curator_run_health_cli_returns_one_for_unhealthy_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)
            truman_config = load_config(REPO_ROOT, config_path)
            write_curator_profile_run_summary(
                truman_config,
                "2026-04-05",
                "unhealthy-run",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "t1", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password", "status": "blocked", "captures": [], "metrics": {}},
                    ],
                },
            )

            rc, payload = self._run_cli(
                config_path,
                "evaluate-curator-run-health",
                "--date",
                "2026-04-05",
                "--run-id",
                "unhealthy-run",
                "--version",
                "balanced_v1",
            )

            self.assertEqual(rc, 1)
            self.assertFalse(payload["healthy"])
            self.assertEqual(payload["verdict"], "UNHEALTHY")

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

    def test_benchmark_curator_steps_writes_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)
            calls: list[dict] = []

            def fake_run_local_curator(config, run_date, **kwargs):
                calls.append({"config": config, "run_date": run_date, "kwargs": kwargs})
                step_cap = int(config["scraper"]["gemma_planner_max_steps"])
                url = str(kwargs["url"])
                platform = url.rstrip("/").split("/")[-1]
                return {
                    "packets": [
                        make_benchmark_packet_result(
                            packet_id=platform,
                            packet_type="manual_url",
                            target_url=url,
                            step_cap=step_cap,
                            browser_backend="browserless_v2" if platform == "linkedin" else "playwright_mcp",
                            browser_backend_primary="playwright_mcp",
                            browser_backend_final="browserless_v2" if platform == "linkedin" else "playwright_mcp",
                            browser_backend_fallback_used=platform == "linkedin",
                            browser_backend_fallback_attempts=1 if platform == "linkedin" else 0,
                            browser_backend_fallback_reason="primary_backend_failed" if platform == "linkedin" else "",
                        )
                    ]
                }

            with patch(
                "career_agent.cli_common.check_curator_runtime",
                return_value={
                    "python_ok": True,
                    "dependencies_ok": True,
                    "ollama_ok": True,
                    "playwright_mcp_http_ok": True,
                    "playwright_mcp_sdk_ok": True,
                    "fatal_errors": [],
                    "warnings": [],
                    "recommended_python": "3.11+",
                    "recommended_command_prefix": ".venv-curator/bin/python -m career_agent.cli",
                },
            ), patch("career_agent.curator_benchmark.run_local_curator", side_effect=fake_run_local_curator):
                rc, payload = self._run_cli(
                    config_path,
                    "benchmark-curator-steps",
                    "--date",
                    "2026-04-03",
                    "--target",
                    "linkedin=https://example.com/linkedin",
                    "--target",
                    "workday=https://example.com/workday",
                    "--target",
                    "greenhouse=https://example.com/greenhouse",
                    "--target",
                    "lever=https://example.com/lever",
                    "--target",
                    "ashby=https://example.com/ashby",
                )

            self.assertEqual(rc, 0)
            self.assertEqual(payload["recommended_step_cap"], 3)
            self.assertTrue(str(payload["summary_path"]).endswith("_curator_step_benchmark.json"))
            summary = json.loads(Path(payload["summary_path"]).read_text(encoding="utf-8"))
            self.assertEqual(len(calls), len(summary["step_caps"]) * len(summary["targets"]))
            self.assertEqual(summary["aggregates_by_cap"]["3"]["success_count"], 5)

    def test_benchmark_curator_search_steps_writes_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)
            calls: list[dict] = []

            def fake_run_local_curator(config, run_date, **kwargs):
                calls.append({"config": config, "run_date": run_date, "kwargs": kwargs})
                step_cap = int(config["scraper"]["gemma_planner_max_steps"])
                packets = []
                for packet in kwargs["context_override"]["source_packets"]:
                    packets.append(
                        make_benchmark_packet_result(
                            packet_id=packet["packet_id"],
                            packet_type=packet["packet_type"],
                            target_url=packet["target_url"],
                            step_cap=step_cap,
                            browser_backend="browserless_v2" if packet["packet_type"] == "linkedin_query" else "playwright_mcp",
                            search_to_detail_success=step_cap >= 3,
                            listing_urls_attempted=1 if step_cap >= 3 else 3,
                            first_valid_capture_index=1 if step_cap >= 3 else 0,
                            search_packet_type=packet["packet_type"],
                        )
                    )
                return {"packets": packets}

            with patch(
                "career_agent.cli_common.check_curator_runtime",
                return_value={
                    "python_ok": True,
                    "dependencies_ok": True,
                    "ollama_ok": True,
                    "playwright_mcp_http_ok": True,
                    "playwright_mcp_sdk_ok": True,
                    "fatal_errors": [],
                    "warnings": [],
                    "recommended_python": "3.11+",
                    "recommended_command_prefix": ".venv-curator/bin/python -m career_agent.cli",
                },
            ), patch("career_agent.curator_benchmark.run_local_curator", side_effect=fake_run_local_curator):
                rc, payload = self._run_cli(
                    config_path,
                    "benchmark-curator-search-steps",
                    "--date",
                    "2026-04-03",
                    "--target",
                    "linkedin_search=https://example.com/linkedin-search",
                    "--target",
                    "indeed_search=https://example.com/indeed-search",
                    "--max-listing-candidates",
                    "3",
                )

            self.assertEqual(rc, 0)
            self.assertEqual(payload["recommended_step_cap"], 3)
            self.assertTrue(str(payload["summary_path"]).endswith("_curator_search_step_benchmark.json"))
            summary = json.loads(Path(payload["summary_path"]).read_text(encoding="utf-8"))
            self.assertEqual(len(calls), len(summary["step_caps"]))
            self.assertEqual(summary["aggregates_by_cap"]["3"]["success_count"], 2)

    def test_check_curator_runtime_prints_preflight_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)

            with patch(
                "career_agent.cli_curator.check_curator_runtime",
                return_value={
                    "python_ok": True,
                    "dependencies_ok": True,
                    "ollama_ok": True,
                    "playwright_mcp_http_ok": True,
                    "playwright_mcp_sdk_ok": True,
                    "linkedin_session_check_ok": False,
                    "linkedin_session_check_reason": "linkedin session check not requested",
                    "fatal_errors": [],
                    "warnings": [],
                    "recommended_python": "3.11+",
                    "recommended_command_prefix": ".venv-curator/bin/python -m career_agent.cli",
                },
            ) as preflight_mock:
                rc, payload = self._run_cli(
                    config_path,
                    "check-curator-runtime",
                )

            self.assertEqual(rc, 0)
            self.assertTrue(payload["python_ok"])
            self.assertEqual(payload["recommended_python"], "3.11+")
            preflight_mock.assert_called_once()
            _, kwargs = preflight_mock.call_args
            self.assertFalse(kwargs["check_linkedin_session"])

    def test_check_curator_runtime_supports_linkedin_session_verification(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)

            with patch(
                "career_agent.cli_curator.check_curator_runtime",
                return_value={
                    "python_ok": True,
                    "dependencies_ok": True,
                    "ollama_ok": True,
                    "playwright_mcp_http_ok": True,
                    "playwright_mcp_sdk_ok": True,
                    "linkedin_session_check_ok": True,
                    "linkedin_session_check_reason": "",
                    "fatal_errors": [],
                    "warnings": [],
                    "recommended_python": "3.11+",
                    "recommended_command_prefix": ".venv-curator/bin/python -m career_agent.cli",
                },
            ) as preflight_mock:
                rc, payload = self._run_cli(
                    config_path,
                    "check-curator-runtime",
                    "--check-linkedin-session",
                )

            self.assertEqual(rc, 0)
            self.assertTrue(payload["linkedin_session_check_ok"])
            _, kwargs = preflight_mock.call_args
            self.assertTrue(kwargs["check_linkedin_session"])

    def test_curate_local_fails_fast_when_preflight_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)

            with patch(
                "career_agent.cli_common.check_curator_runtime",
                return_value={
                    "python_ok": False,
                    "dependencies_ok": False,
                    "ollama_ok": False,
                    "playwright_mcp_http_ok": False,
                    "playwright_mcp_sdk_ok": False,
                    "fatal_errors": ["Python >= 3.10 is required"],
                    "warnings": [],
                    "recommended_python": "3.11+",
                    "recommended_command_prefix": ".venv-curator/bin/python -m career_agent.cli",
                },
            ), patch("career_agent.cli_curator.run_local_curator") as run_mock:
                rc, payload = self._run_cli(
                    config_path,
                    "curate-local",
                    "--date",
                    "2026-04-03",
                    "--mode",
                    "manual",
                    "--url",
                    "https://example.com/job/1",
                )

            self.assertEqual(rc, 1)
            self.assertEqual(payload["error"], "curator_runtime_preflight_failed")
            self.assertFalse(run_mock.called)

    def test_curate_local_returns_run_in_progress_when_lock_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config_path = self._config_path(temp_root)
            conflict_payload = {
                "active_curator_lock": True,
                "active_curator_lock_path": str(temp_root / "data" / "manifests" / "default" / "curator_active.lock.json"),
                "active_curator_pid": 4242,
                "active_curator_command": "curate-local --mode scheduled",
                "active_curator_profile": "default",
                "active_curator_run_date": "2026-04-04",
                "message": "Another browser-backed curator run is already active for profile default (pid=4242).",
            }

            from career_agent.curator_persistence import ActiveCuratorRunConflict

            with patch(
                "career_agent.cli_common.check_curator_runtime",
                return_value={
                    "python_ok": True,
                    "dependencies_ok": True,
                    "ollama_ok": True,
                    "playwright_mcp_http_ok": True,
                    "playwright_mcp_sdk_ok": True,
                    "fatal_errors": [],
                    "warnings": [],
                    "recommended_python": "3.11+",
                    "recommended_command_prefix": ".venv-curator/bin/python -m career_agent.cli",
                },
            ), patch(
                "career_agent.cli_common.acquire_curator_run_lock",
                side_effect=ActiveCuratorRunConflict(conflict_payload),
            ), patch("career_agent.cli_curator.run_local_curator") as run_mock:
                rc, payload = self._run_cli(
                    config_path,
                    "curate-local",
                    "--date",
                    "2026-04-03",
                    "--mode",
                    "manual",
                    "--url",
                    "https://example.com/job/1",
                )

            self.assertEqual(rc, 1)
            self.assertEqual(payload["error"], "curator_run_in_progress")
            self.assertEqual(payload["active_curator_pid"], 4242)
            self.assertFalse(run_mock.called)


if __name__ == "__main__":
    unittest.main()
