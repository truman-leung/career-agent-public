import json
import tempfile
import unittest
from pathlib import Path

from career_agent.config import load_config
from career_agent.curator_context import build_curator_context, curator_context_path, write_curator_context
from career_agent.curator_persistence import (
    acquire_curator_run_lock,
    curator_active_lock_path,
    evaluate_curator_run_health,
    finalize_curator_run,
    inspect_curator_run_lock,
    prepare_persist_result,
    record_curator_profile_timeout_packet,
    record_curator_profile_wrapper_timeout,
    release_curator_run_lock,
    summarize_curator_run,
    write_curator_profile_run_summary,
)
from career_agent.profiles import activate_profile


REPO_ROOT = Path(__file__).resolve().parents[2]


def make_payload(**overrides) -> dict:
    payload = {
        "source": "LinkedIn",
        "external_id": "LinkedIn_4373017775",
        "title": "Senior Product Manager, Computational Design (Canada Remote)",
        "company": "Autodesk",
        "location": "Toronto, ON (Hybrid)",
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
    payload.update(overrides)
    return payload


class CuratorPersistenceTest(unittest.TestCase):
    def _config(self, temp_root: Path) -> dict:
        config = load_config(REPO_ROOT)
        config["paths"]["jds_dir"] = str(temp_root / "data" / "raw" / "jds")
        config["paths"]["staging_dir"] = str(temp_root / "data" / "staging")
        config["paths"]["manifests_dir"] = str(temp_root / "data" / "manifests")
        config["paths"]["logs_dir"] = str(temp_root / "logs")
        config["paths"]["processed_ids_path"] = str(temp_root / "data" / "processed_ids.json")
        config["paths"]["fresh_keys_path"] = str(temp_root / "data" / "fresh_keys.json")
        (temp_root / "data").mkdir(parents=True, exist_ok=True)
        profile_state_dir = temp_root / "data" / "default"
        profile_state_dir.mkdir(parents=True, exist_ok=True)
        (profile_state_dir / "processed_ids.json").write_text("{}", encoding="utf-8")
        (profile_state_dir / "fresh_keys.json").write_text("[]", encoding="utf-8")
        return config

    def test_prepare_persist_result_writes_canonical_record_and_registry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            result = prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")

            self.assertEqual(result["status"], "written")
            record_path = Path(result["record_path"])
            self.assertTrue(record_path.exists())

            stored = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertIn("metadata", stored)
            self.assertIn("job_details", stored)
            self.assertEqual(stored["metadata"]["curator_version"], "1.4")
            self.assertEqual(stored["job_details"]["external_id"], "4373017775")
            self.assertTrue(stored["job_details"]["raw_description"].startswith("Responsibilities\n"))
            self.assertEqual(stored["job_details"]["raw_description_chars"], len(stored["job_details"]["raw_description"]))
            self.assertEqual(stored["artifacts"]["identity"]["source_slug"], "linkedin")
            self.assertEqual(stored["artifacts"]["capture"]["capture_mode"], "scheduled")

            registry = json.loads((Path(config["paths"]["processed_ids_path"]).parent / "default" / "processed_ids.json").read_text(encoding="utf-8"))
            self.assertIn("linkedin_4373017775", registry)
            self.assertIn("LinkedIn_LinkedIn_4373017775", registry["linkedin_4373017775"]["alias_keys"])

            manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["stats"]["files_written"], 1)
            log_lines = Path(result["log_path"]).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(log_lines), 1)

    def test_prepare_persist_result_skips_fresh_alias_before_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            (Path(config["paths"]["fresh_keys_path"]).parent / "default" / "fresh_keys.json").write_text(
                json.dumps(["LinkedIn_4373017775"]),
                encoding="utf-8",
            )

            result = prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")

            self.assertEqual(result["status"], "skipped")
            self.assertEqual(result["decision"], "freshness_skip")
            self.assertFalse(any(Path(config["paths"]["jds_dir"]).glob("*.json")))

    def test_prepare_persist_result_requires_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            payload = make_payload(raw_description_source="", raw_description_capture_notes="")

            result = prepare_persist_result(config, "2026-04-02", payload, mode="manual")

            self.assertEqual(result["status"], "error")
            self.assertIn("raw_description_source is required.", result["errors"])
            self.assertIn("raw_description_capture_notes is required.", result["errors"])

    def test_prepare_persist_result_preserves_ats_api_response_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            payload = make_payload(
                source="Lever",
                job_url="https://jobs.lever.co/examplecorp/abc",
                external_id="abc",
                artifacts={
                    "ats_api_response": {
                        "ats_platform": "Lever",
                        "ats_strategy": "api",
                        "ats_api_endpoint": "https://api.lever.co/v0/postings/examplecorp?mode=json",
                        "job_fragment": {"id": "abc", "text": "Senior Product Manager"},
                    }
                },
            )

            result = prepare_persist_result(config, "2026-04-02", payload, mode="scheduled", packet_id="lever-api")

            stored = json.loads(Path(result["record_path"]).read_text(encoding="utf-8"))
            self.assertEqual(stored["artifacts"]["ats_api_response"]["ats_platform"], "Lever")
            self.assertEqual(stored["artifacts"]["ats_api_response"]["job_fragment"]["id"], "abc")

    def test_prepare_persist_result_uses_run_scoped_logs_and_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            staging_dir = temp_root / "data" / "staging" / "default"

            first_context = build_curator_context(
                config,
                "2026-04-02",
                mode="manual",
                sources="all",
                timeframe="day",
                url="https://jobs.ashbyhq.com/1password",
                priority=False,
                tiers=None,
                manual_packet_type="career_page",
                run_id="run-one",
            )
            write_curator_context(curator_context_path(staging_dir, "2026-04-02"), first_context)
            first = prepare_persist_result(config, "2026-04-02", make_payload(external_id="one"), mode="manual", packet_id="packet-one")

            second_context = build_curator_context(
                config,
                "2026-04-02",
                mode="manual",
                sources="all",
                timeframe="day",
                url="https://jobs.ashbyhq.com/cohere",
                priority=False,
                tiers=None,
                manual_packet_type="career_page",
                run_id="run-two",
            )
            write_curator_context(curator_context_path(staging_dir, "2026-04-02"), second_context)
            second = prepare_persist_result(config, "2026-04-02", make_payload(external_id="two", job_url="https://example.com/jobs/2"), mode="manual", packet_id="packet-two")

            self.assertNotEqual(Path(first["manifest_path"]).name, Path(second["manifest_path"]).name)
            self.assertNotEqual(Path(first["log_path"]).name, Path(second["log_path"]).name)
            self.assertIn("run-one", Path(first["manifest_path"]).name)
            self.assertIn("run-two", Path(second["manifest_path"]).name)

    def test_prepare_persist_result_can_overwrite_exact_retry_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            first = prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")
            record_path = Path(first["record_path"])

            updated_payload = make_payload(
                raw_description="Updated\n" + ("Own complex platform strategy. " * 90),
                raw_description_capture_notes="retry_capture; show_more_clicked",
            )
            result = prepare_persist_result(
                config,
                "2026-04-02",
                updated_payload,
                mode="scheduled",
                packet_id="retry-linkedin-test",
                source_path=str(record_path),
                allow_retry_overwrite=True,
            )

            self.assertEqual(result["status"], "written")
            self.assertEqual(Path(result["record_path"]), record_path)
            stored = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertEqual(stored["job_details"]["raw_description_capture_notes"], "retry_capture; show_more_clicked")
            self.assertTrue(stored["job_details"]["raw_description"].startswith("Updated\n"))

    def test_finalize_curator_run_updates_sidecar_and_pipeline_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")

            result = finalize_curator_run(config, "2026-04-02", status="completed")

            sidecar = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(sidecar["status"], "completed")
            pipeline_manifest = json.loads((Path(config["paths"]["manifests_dir"]) / "default" / "2026-04-02_pipeline_manifest.json").read_text(encoding="utf-8"))
            self.assertIn("curator", pipeline_manifest["stages"])

    def test_record_curator_profile_timeout_packet_writes_blocked_summary_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))

            summary_path = record_curator_profile_timeout_packet(
                config,
                "2026-04-02",
                "timeout-run",
                packet_type="career_page",
                target_url="https://careers.veeva.com/",
                blocked_reason="curator_startup_timeout_before_first_packet",
                timeout_seconds=90,
                mode="manual",
                packet_id="startup-timeout-1",
                label="Veeva",
            )

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["packet_count"], 1)
            self.assertEqual(summary["blocked"], 1)
            packet = summary["packets"][0]
            self.assertEqual(packet["packet_id"], "startup-timeout-1")
            self.assertEqual(packet["blocked_reason"], "curator_startup_timeout_before_first_packet")
            self.assertEqual(packet["target_url"], "https://careers.veeva.com/")
            self.assertEqual(packet["result_class"], "blocked_runtime_or_logic")

    def test_record_curator_profile_wrapper_timeout_preserves_existing_packet_result(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            write_curator_profile_run_summary(
                config,
                "2026-04-02",
                "timeout-run",
                {
                    "mode": "manual",
                    "app_version": "0.1.10",
                    "git_sha": "abc123",
                    "packets": [
                        {
                            "packet_id": "wsib-live",
                            "packet_type": "career_page",
                            "target_url": "https://www.wsib.ca/en/careers",
                            "status": "blocked",
                            "reason": "browser_runtime_exhausted",
                            "captures": [],
                            "metrics": {"browser_backend_final": "playwright_mcp"},
                            "result_class": "blocked_runtime_or_logic",
                        }
                    ],
                },
            )

            summary_path = record_curator_profile_wrapper_timeout(
                config,
                "2026-04-02",
                "timeout-run",
                packet_type="career_page",
                target_url="https://www.wsib.ca/en/careers",
                blocked_reason="curator_target_timeout_after_bootstrap",
                timeout_seconds=20,
                mode="manual",
                packet_id="",
                label="wsib",
                preserve_existing_packet=True,
            )

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["packet_count"], 1)
            self.assertEqual(summary["wrapper_target_timeouts_after_bootstrap"], 1)
            packet = summary["packets"][0]
            self.assertEqual(packet["blocked_reason"], "browser_runtime_exhausted")
            self.assertTrue(packet["wrapper_timeout_after_bootstrap"])
            self.assertEqual(packet["wrapper_timeout_after_bootstrap_seconds"], 20)
            self.assertEqual(packet["wrapper_timeout_after_bootstrap_reason"], "curator_target_timeout_after_bootstrap")

    def test_record_curator_profile_wrapper_timeout_writes_timeout_telemetry_without_existing_packet(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))

            summary_path = record_curator_profile_wrapper_timeout(
                config,
                "2026-04-02",
                "timeout-run",
                packet_type="career_page",
                target_url="https://sanofi.wd3.myworkdayjobs.com/SanofiCareers",
                blocked_reason="curator_target_timeout_after_bootstrap",
                timeout_seconds=120,
                mode="manual",
                packet_id="sanofi-live",
                label="sanofi",
                preserve_existing_packet=False,
            )

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["packet_count"], 1)
            self.assertEqual(summary["wrapper_target_timeouts_after_bootstrap"], 1)
            packet = summary["packets"][0]
            self.assertEqual(packet["blocked_reason"], "curator_target_timeout_after_bootstrap")
            self.assertTrue(packet["wrapper_timeout_after_bootstrap"])
            self.assertEqual(packet["wrapper_timeout_after_bootstrap_seconds"], 120)
            self.assertEqual(packet["wrapper_timeout_after_bootstrap_reason"], "curator_target_timeout_after_bootstrap")

    def test_summarize_curator_run_aggregates_profile_summaries(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            truman_config = self._config(temp_root)
            write_curator_profile_run_summary(
                truman_config,
                "2026-04-02",
                "loop-run",
                {
                    "mode": "manual",
                    "packet_count": 1,
                    "processed_packets": 1,
                    "captures_attempted": 1,
                    "validated_captures": 1,
                    "records_written": 1,
                    "skipped": 0,
                    "duplicate_skips": 0,
                    "duplicates_skipped_pre_detail": 0,
                    "blocked": 0,
                    "packets": [{"packet_id": "one", "packet_type": "career_page", "status": "completed", "captures": [{}], "metrics": {}}],
                },
            )

            mr_config = self._config(temp_root)
            activate_profile(mr_config, "example")
            write_curator_profile_run_summary(
                mr_config,
                "2026-04-02",
                "loop-run",
                {
                    "mode": "manual",
                    "packet_count": 1,
                    "processed_packets": 1,
                    "captures_attempted": 0,
                    "validated_captures": 2,
                    "records_written": 0,
                    "skipped": 0,
                    "duplicate_skips": 2,
                    "duplicates_skipped_pre_detail": 2,
                    "blocked": 1,
                    "packets": [
                        {
                            "packet_id": "two",
                            "packet_type": "career_page",
                            "status": "blocked",
                            "reason": "no_relevant_listing_candidates",
                            "captures": [],
                            "metrics": {"validated_captures": 2, "duplicate_skips": 2, "duplicates_skipped_pre_detail": 2},
                        }
                    ],
                },
            )

            result = summarize_curator_run(truman_config, "2026-04-02", "loop-run")

            self.assertEqual(result["summary"]["profile_count"], 2)
            self.assertEqual(result["summary"]["totals"]["packet_count"], 2)
            self.assertEqual(result["summary"]["totals"]["validated_captures"], 3)
            self.assertEqual(result["summary"]["totals"]["duplicate_skips"], 2)
            self.assertEqual(result["summary"]["totals"]["duplicates_skipped_pre_detail"], 2)
            self.assertTrue(Path(result["summary_path"]).exists())

    def test_write_curator_profile_run_summary_merges_packets_for_same_profile_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)

            write_curator_profile_run_summary(
                config,
                "2026-04-02",
                "loop-run",
                {
                    "mode": "manual",
                    "packets": [
                        {
                            "packet_id": "packet-one",
                            "packet_type": "career_page",
                            "target_url": "https://example.com/careers/one",
                            "status": "completed",
                            "captures": [{}],
                            "metrics": {
                                "captures_attempted": 1,
                                "validated_captures": 1,
                                "records_written": 1,
                                "skipped": 0,
                                "duplicate_skips": 0,
                                "duplicates_skipped_pre_detail": 0,
                            },
                        }
                    ],
                },
            )
            summary_path = write_curator_profile_run_summary(
                config,
                "2026-04-02",
                "loop-run",
                {
                    "mode": "manual",
                    "packets": [
                        {
                            "packet_id": "packet-two",
                            "packet_type": "career_page",
                            "target_url": "https://example.com/careers/two",
                            "status": "blocked",
                            "reason": "source_exhausted_no_candidates",
                            "captures": [],
                            "metrics": {
                                "captures_attempted": 0,
                                "validated_captures": 2,
                                "records_written": 0,
                                "skipped": 0,
                                "duplicate_skips": 2,
                                "duplicates_skipped_pre_detail": 2,
                            },
                        }
                    ],
                },
            )

            summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
            self.assertEqual(summary["packet_count"], 2)
            self.assertEqual(summary["processed_packets"], 2)
            self.assertEqual(summary["validated_captures"], 3)
            self.assertEqual(summary["records_written"], 1)
            self.assertEqual(summary["duplicate_skips"], 2)
            self.assertEqual(summary["duplicates_skipped_pre_detail"], 2)
            self.assertEqual(summary["blocked"], 1)
            self.assertEqual({packet["packet_id"] for packet in summary["packets"]}, {"packet-one", "packet-two"})

    def test_write_curator_profile_run_summary_persists_manual_validation_and_snapshot_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)

            summary_path = write_curator_profile_run_summary(
                config,
                "2026-04-02",
                "evidence-run",
                {
                    "mode": "manual",
                    "packets": [
                        {
                            "packet_id": "packet-evidence",
                            "packet_type": "career_page",
                            "target_url": "https://careers.veeva.com/",
                            "status": "blocked",
                            "reason": "routed_search_exhausted_no_relevant_jobs",
                            "captures": [],
                            "metrics": {
                                "manual_validation_evidence_summary": {
                                    "final_surface_url": "https://careers.veeva.com/job-search-results/",
                                    "blocked_reason": "routed_search_exhausted_no_relevant_jobs",
                                },
                                "manual_validation_query_observations": [
                                    {"query": "Market Access Manager", "result_state": "no_visible_results"}
                                ],
                                "manual_validation_link_samples": [
                                    {"text": "Why Veeva", "rejection_reason": "marketing_editorial_page"}
                                ],
                                "manual_validation_action_samples": [
                                    {"action": "use_search_field", "target": "Market Access Manager", "outcome": "ineffective"}
                                ],
                                "manual_validation_stagnation_samples": [
                                    {"before_url": "https://careers.veeva.com/", "after_url": "https://careers.veeva.com/job-search-results/"}
                                ],
                                "manual_validation_selected_listing": {
                                    "title": "Senior Product Manager",
                                    "url": "https://example.com/jobs/1",
                                },
                                "manual_validation_detail_signals": {"title_present": True},
                                "manual_validation_salvage_attempts": [
                                    {"source": "embedded_data", "candidate_count": 1, "used": False}
                                ],
                                "final_evidence_persisted": True,
                                "final_evidence_manifest_path": "/tmp/final-evidence.json",
                                "final_evidence_html_path": "/tmp/final-evidence.html",
                                "final_evidence_text_path": "/tmp/final-evidence.txt",
                                "final_evidence_ref_hash": "evidence42",
                                "final_evidence_capture_reason": "routed_search_exhausted_no_relevant_jobs",
                                "final_evidence_url": "https://careers.veeva.com/job-search-results/",
                                "final_evidence_title": "Job Search Results",
                                "final_evidence_log_path": "/tmp/run.log",
                                "final_evidence_log_line": 20,
                                "final_evidence_log_ref": "/tmp/run.log:20",
                                "final_evidence_confirmation_attempted": True,
                                "final_evidence_confirmation_verdict": "confirmed_no_relevant_jobs",
                                "final_evidence_confirmation_agrees": True,
                                "final_evidence_confirmation_contradiction": False,
                                "final_evidence_confirmation_recommended_action": "stop_with_routed_search_exhausted_no_relevant_jobs",
                                "final_evidence_confirmation_reason": "Repeated zero-result search evidence supports the no-relevant conclusion.",
                                "final_evidence_confirmation_confidence": 0.86,
                                "final_evidence_confirmation_log_path": "/tmp/run.log",
                                "final_evidence_confirmation_log_line": 22,
                                "final_evidence_confirmation_log_ref": "/tmp/run.log:22",
                                "final_snapshot_persisted": True,
                                "final_snapshot_path": "/tmp/final.jpg",
                                "final_snapshot_ref_hash": "feedbeef42",
                                "final_snapshot_capture_reason": "routed_search_exhausted_no_relevant_jobs",
                                "final_snapshot_url": "https://careers.veeva.com/job-search-results/",
                                "final_snapshot_title": "Job Search Results",
                                "final_snapshot_log_path": "/tmp/run.log",
                                "final_snapshot_log_line": 21,
                                "final_snapshot_log_ref": "/tmp/run.log:21",
                            },
                        }
                    ],
                },
            )

            summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
            packet = summary["packets"][0]
            self.assertEqual(
                packet["manual_validation_evidence_summary"]["blocked_reason"],
                "routed_search_exhausted_no_relevant_jobs",
            )
            self.assertEqual(packet["manual_validation_query_observations"][0]["query"], "Market Access Manager")
            self.assertEqual(packet["manual_validation_link_samples"][0]["text"], "Why Veeva")
            self.assertEqual(packet["manual_validation_action_samples"][0]["outcome"], "ineffective")
            self.assertEqual(packet["manual_validation_selected_listing"]["title"], "Senior Product Manager")
            self.assertEqual(packet["manual_validation_detail_signals"]["title_present"], True)
            self.assertEqual(packet["manual_validation_salvage_attempts"][0]["source"], "embedded_data")
            self.assertTrue(packet["final_evidence_persisted"])
            self.assertEqual(packet["final_evidence_manifest_path"], "/tmp/final-evidence.json")
            self.assertEqual(packet["final_evidence_ref_hash"], "evidence42")
            self.assertEqual(packet["final_evidence_confirmation_verdict"], "confirmed_no_relevant_jobs")
            self.assertTrue(packet["final_evidence_confirmation_agrees"])
            self.assertEqual(
                packet["final_evidence_confirmation_recommended_action"],
                "stop_with_routed_search_exhausted_no_relevant_jobs",
            )
            self.assertEqual(packet["final_evidence_confirmation_log_ref"], "/tmp/run.log:22")
            self.assertTrue(packet["final_snapshot_persisted"])
            self.assertEqual(packet["final_snapshot_path"], "/tmp/final.jpg")
            self.assertEqual(packet["final_snapshot_ref_hash"], "feedbeef42")
            self.assertEqual(
                packet["final_snapshot_capture_reason"],
                "routed_search_exhausted_no_relevant_jobs",
            )
            self.assertEqual(packet["final_snapshot_log_ref"], "/tmp/run.log:21")

    def test_evaluate_curator_run_health_accepts_duplicate_only_match_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            write_curator_profile_run_summary(
                config,
                "2026-04-05",
                "balanced-health",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "t1", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "t2", "packet_type": "career_page", "target_url": "https://jobs.lever.co/plusgrade", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 2}},
                        {"packet_id": "t3", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/cohere", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                    ],
                },
            )
            mr_config = self._config(temp_root)
            activate_profile(mr_config, "example")
            write_curator_profile_run_summary(
                mr_config,
                "2026-04-05",
                "balanced-health",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "m1", "packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                        {"packet_id": "m2", "packet_type": "career_page", "target_url": "https://careers.veeva.com/", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "m3", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                    ],
                },
            )
            example_config = self._config(temp_root)
            activate_profile(example_config, "example")
            write_curator_profile_run_summary(
                example_config,
                "2026-04-05",
                "balanced-health",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "e1", "packet_type": "career_page", "target_url": "https://www.benchsci.com/careers", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "e2", "packet_type": "career_page", "target_url": "https://www.ontariohealth.ca/careers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                    ],
                },
            )

            result = evaluate_curator_run_health(config, "2026-04-05", "balanced-health", "balanced_v1")

            self.assertTrue(result["healthy"])
            self.assertEqual(result["primary_reason"], "healthy")
            self.assertEqual(result["metrics"]["duplicate_only_success_count"], 4)
            self.assertEqual(result["metrics"]["profiles_zero_productive_match"], [])

    def test_evaluate_curator_run_health_fails_on_blocked_rate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            write_curator_profile_run_summary(
                config,
                "2026-04-05",
                "blocked-run",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "t1", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password", "status": "blocked", "captures": [], "metrics": {}},
                        {"packet_id": "t2", "packet_type": "career_page", "target_url": "https://jobs.lever.co/plusgrade", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "t3", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/cohere", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                    ],
                },
            )
            mr_config = self._config(temp_root)
            activate_profile(mr_config, "example")
            write_curator_profile_run_summary(
                mr_config,
                "2026-04-05",
                "blocked-run",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "m1", "packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers", "status": "blocked", "captures": [], "metrics": {}},
                        {"packet_id": "m2", "packet_type": "career_page", "target_url": "https://careers.veeva.com/", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "m3", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                    ],
                },
            )
            example_config = self._config(temp_root)
            activate_profile(example_config, "example")
            write_curator_profile_run_summary(
                example_config,
                "2026-04-05",
                "blocked-run",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "e1", "packet_type": "career_page", "target_url": "https://www.benchsci.com/careers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "e2", "packet_type": "career_page", "target_url": "https://www.ontariohealth.ca/careers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                    ],
                },
            )

            result = evaluate_curator_run_health(config, "2026-04-05", "blocked-run", "balanced_v1")

            self.assertFalse(result["healthy"])
            self.assertIn("blocked_rate_exceeded", result["failure_reasons"])
            self.assertIn("match_packet_blocked", result["failure_reasons"])

    def test_evaluate_curator_run_health_fails_when_match_profile_has_zero_productive_packets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            write_curator_profile_run_summary(
                config,
                "2026-04-05",
                "zero-productive-example",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "t1", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "t2", "packet_type": "career_page", "target_url": "https://jobs.lever.co/plusgrade", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "t3", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/cohere", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                    ],
                },
            )
            mr_config = self._config(temp_root)
            activate_profile(mr_config, "example")
            write_curator_profile_run_summary(
                mr_config,
                "2026-04-05",
                "zero-productive-example",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "m1", "packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "m2", "packet_type": "career_page", "target_url": "https://careers.veeva.com/", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "m3", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                    ],
                },
            )
            example_config = self._config(temp_root)
            activate_profile(example_config, "example")
            write_curator_profile_run_summary(
                example_config,
                "2026-04-05",
                "zero-productive-example",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "e1", "packet_type": "career_page", "target_url": "https://www.benchsci.com/careers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "e2", "packet_type": "career_page", "target_url": "https://www.ontariohealth.ca/careers", "status": "completed", "captures": [], "metrics": {"duplicate_skips": 1}},
                    ],
                },
            )

            result = evaluate_curator_run_health(config, "2026-04-05", "zero-productive-example", "balanced_v1")

            self.assertFalse(result["healthy"])
            self.assertIn("match_profile_zero_productive", result["failure_reasons"])
            self.assertIn("example", result["metrics"]["profiles_zero_productive_match"])

    def test_evaluate_curator_run_health_marks_mismatch_fresh_write_as_false_positive(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            write_curator_profile_run_summary(
                config,
                "2026-04-05",
                "negative-false-positive",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "t1", "packet_type": "career_page", "target_url": "https://www.ontariohealth.ca/careers", "status": "completed", "captures": [], "metrics": {"records_written": 1}},
                        {"packet_id": "t2", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "t3", "packet_type": "career_page", "target_url": "https://proofpoint.wd5.myworkdayjobs.com/ProofpointCareers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                    ],
                },
            )
            mr_config = self._config(temp_root)
            activate_profile(mr_config, "example")
            write_curator_profile_run_summary(
                mr_config,
                "2026-04-05",
                "negative-false-positive",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "m1", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "m2", "packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/cohere", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "m3", "packet_type": "career_page", "target_url": "https://jobs.lever.co/plusgrade", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                    ],
                },
            )
            example_config = self._config(temp_root)
            activate_profile(example_config, "example")
            write_curator_profile_run_summary(
                example_config,
                "2026-04-05",
                "negative-false-positive",
                {
                    "mode": "manual",
                    "packets": [
                        {"packet_id": "e1", "packet_type": "career_page", "target_url": "https://okta.wd1.myworkdayjobs.com/OktaCareers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                        {"packet_id": "e2", "packet_type": "career_page", "target_url": "https://www.shopify.com/careers", "status": "completed", "captures": [], "metrics": {"records_written": 0}},
                    ],
                },
            )

            result = evaluate_curator_run_health(config, "2026-04-05", "negative-false-positive", "negative_focus_v1")

            self.assertFalse(result["healthy"])
            self.assertIn("mismatch_false_positive", result["failure_reasons"])
            flagged = next(item for item in result["packet_results"] if item["target_url"] == "https://www.ontariohealth.ca/careers")
            self.assertEqual(flagged["expectation_result"], "mismatch_false_positive")

    def test_curator_run_lock_acquire_and_release(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            lock = acquire_curator_run_lock(
                config,
                run_date="2026-04-02",
                mode="manual",
                command="curate-local --date 2026-04-02",
                target_url="https://example.com/careers",
                browser_backend="playwright_mcp",
                navigation_backend="browserless_v2",
                shared_browser_context=True,
            )

            status = inspect_curator_run_lock(config)
            self.assertTrue(status["active_curator_lock"])
            self.assertEqual(status["active_curator_pid"], lock["pid"])

            release_curator_run_lock(config, lock_id=str(lock["lock_id"]))
            self.assertFalse(curator_active_lock_path(Path(config["paths"]["manifests_dir"]) / "default").exists())

    def test_run_summaries_use_multiple_for_mixed_git_shas(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            activate_profile(config, "default")

            summary_path = write_curator_profile_run_summary(
                config,
                "2026-04-05",
                "mixed-sha-run",
                {
                    "app_version": "3.27",
                    "mode": "manual",
                    "packets": [
                        {
                            "packet_id": "packet-one",
                            "packet_type": "career_page",
                            "target_url": "https://example.com/jobs/one",
                            "status": "completed",
                            "git_sha": "aaa111",
                            "captures": [],
                            "metrics": {},
                        },
                        {
                            "packet_id": "packet-two",
                            "packet_type": "career_page",
                            "target_url": "https://example.com/jobs/two",
                            "status": "blocked",
                            "git_sha": "bbb222",
                            "captures": [],
                            "metrics": {},
                        },
                    ],
                },
            )

            profile_summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
            self.assertEqual(profile_summary["git_sha"], "multiple")
            self.assertEqual(profile_summary["git_shas"], ["aaa111", "bbb222"])

            aggregate = summarize_curator_run(config, "2026-04-05", "mixed-sha-run")["summary"]
            self.assertEqual(aggregate["git_sha"], "multiple")
            self.assertEqual(aggregate["git_shas"], ["aaa111", "bbb222"])

    def test_curator_run_lock_replaces_stale_lock(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            manifests_dir = Path(config["paths"]["manifests_dir"]) / "default"
            manifests_dir.mkdir(parents=True, exist_ok=True)
            stale_path = curator_active_lock_path(manifests_dir)
            stale_path.write_text(
                json.dumps(
                    {
                        "lock_id": "stale",
                        "pid": 999999,
                        "profile_slug": "default",
                        "run_date": "2026-04-01",
                        "mode": "scheduled",
                        "command": "curate-local --mode scheduled",
                    }
                ),
                encoding="utf-8",
            )

            lock = acquire_curator_run_lock(
                config,
                run_date="2026-04-02",
                mode="manual",
                command="curate-local --date 2026-04-02",
            )

            status = inspect_curator_run_lock(config)
            self.assertTrue(status["active_curator_lock"])
            self.assertFalse(status["active_curator_lock_stale"])
            self.assertEqual(status["active_curator_pid"], lock["pid"])


if __name__ == "__main__":
    unittest.main()
