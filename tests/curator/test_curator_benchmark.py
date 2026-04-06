import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from career_agent.curator_benchmark import (
    benchmark_curator_search_step_caps,
    benchmark_curator_step_caps,
    parse_benchmark_targets,
    parse_search_benchmark_targets,
)
from tests.public_test_helpers import make_benchmark_packet_result, make_public_test_config


class CuratorBenchmarkTest(unittest.TestCase):
    def test_parse_benchmark_targets_requires_all_platforms(self) -> None:
        with self.assertRaises(ValueError):
            parse_benchmark_targets(["linkedin=https://example.com"])

    def test_benchmark_curator_step_caps_writes_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            targets = [
                "linkedin=https://example.com/linkedin",
                "workday=https://example.com/workday",
                "greenhouse=https://example.com/greenhouse",
                "lever=https://example.com/lever",
                "ashby=https://example.com/ashby",
            ]
            calls: list[dict] = []

            def fake_run_local_curator(config, run_date, **kwargs):
                calls.append({"config": config, "run_date": run_date, "kwargs": kwargs})
                step_cap = int(config["scraper"]["gemma_planner_max_steps"])
                url = str(kwargs["url"])
                platform = url.rstrip("/").split("/")[-1]
                packet = make_benchmark_packet_result(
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
                    listing_urls_filtered=3,
                    listing_filter_reason_counts={"career_taxonomy_page": 1, "marketing_editorial_page": 2},
                    listing_urls_skipped_relevance=2,
                    listing_relevance_reason_counts={"title_excluded_by_profile": 1, "title_missing_profile_include": 1},
                    listing_relevance_decisions=[
                        {
                            "index": 1,
                            "title": "Senior Product Manager",
                            "url": "https://example.com/jobs/1",
                            "score": 12.0,
                            "skip_reason": "",
                            "relevance_reasons": ["title_exact_include_match", "title_seniority_match"],
                            "signal_counts": {"exact_include_matches": 1, "seniority_matches": 1},
                            "action": "keep",
                        }
                    ],
                )
                packet["metrics"].update(
                    {
                        "manual_validation_evidence_summary": {"blocked_reason": "no_relevant_listing_candidates"},
                        "manual_validation_query_observations": [{"query": "Product Manager", "result_state": "no_visible_results"}],
                        "manual_validation_link_samples": [{"text": "Why Example", "rejection_reason": "marketing_editorial_page"}],
                        "manual_validation_action_samples": [{"action": "use_search_field", "target": "Product Manager", "outcome": "ineffective"}],
                        "manual_validation_stagnation_samples": [{"before_url": url, "after_url": url}],
                        "manual_validation_selected_listing": {"title": "Senior Product Manager", "url": "https://example.com/jobs/1"},
                        "manual_validation_detail_signals": {"title_present": True},
                        "manual_validation_salvage_attempts": [{"source": "embedded_data", "candidate_count": 1, "used": False}],
                        "final_evidence_persisted": True,
                        "final_evidence_manifest_path": "/tmp/final-evidence.json",
                        "final_evidence_html_path": "/tmp/final-evidence.html",
                        "final_evidence_text_path": "/tmp/final-evidence.txt",
                        "final_evidence_ref_hash": "evidence42",
                        "final_evidence_capture_reason": "no_relevant_listing_candidates",
                        "final_evidence_url": url,
                        "final_evidence_title": f"{platform} title",
                        "final_evidence_log_path": "/tmp/run.log",
                        "final_evidence_log_line": 11,
                        "final_evidence_log_ref": "/tmp/run.log:11",
                        "final_evidence_confirmation_attempted": True,
                        "final_evidence_confirmation_verdict": "confirmed_no_relevant_jobs",
                        "final_evidence_confirmation_agrees": True,
                        "final_evidence_confirmation_contradiction": False,
                        "final_evidence_confirmation_recommended_action": "stop_with_no_relevant_listing_candidates",
                        "final_evidence_confirmation_reason": "No relevant visible listings survived the bounded search evidence.",
                        "final_evidence_confirmation_confidence": 0.88,
                        "final_evidence_confirmation_log_path": "/tmp/run.log",
                        "final_evidence_confirmation_log_line": 13,
                        "final_evidence_confirmation_log_ref": "/tmp/run.log:13",
                        "final_snapshot_persisted": True,
                        "final_snapshot_path": "/tmp/final.jpg",
                        "final_snapshot_ref_hash": "feedbeef42",
                        "final_snapshot_capture_reason": "no_relevant_listing_candidates",
                        "final_snapshot_url": url,
                        "final_snapshot_title": f"{platform} title",
                        "final_snapshot_log_path": "/tmp/run.log",
                        "final_snapshot_log_line": 12,
                        "final_snapshot_log_ref": "/tmp/run.log:12",
                    }
                )
                return {
                    "packets": [
                        packet
                    ],
                    "packet_trace_path": str(temp_root / "logs" / "packet_trace.jsonl"),
                }

            with patch("career_agent.curator_benchmark.run_local_curator", side_effect=fake_run_local_curator):
                result = benchmark_curator_step_caps(
                    config,
                    "2026-04-03",
                    targets=targets,
                    step_caps=[1, 3, 5],
                )

            self.assertEqual(result["recommended_step_cap"], 3)
            self.assertEqual(len(calls), 15)
            for call in calls:
                self.assertEqual(call["run_date"], "2026-04-03")
                self.assertEqual(call["kwargs"]["trace_label"], "benchmark")
                self.assertFalse(call["kwargs"]["persist_results"])
                self.assertEqual(call["config"]["browser"]["playwright_mcp_runtime_scope"], "per_packet")
            payload = json.loads(Path(result["summary_path"]).read_text(encoding="utf-8"))
            self.assertEqual(payload["recommended_step_cap"], 3)
            self.assertEqual(len(payload["results"]), 15)
            self.assertIn("aggregates_by_cap", payload)
            self.assertNotIn("google_fallback", json.dumps(payload))
            self.assertEqual(payload["aggregates_by_cap"]["3"]["success_count"], 5)
            self.assertEqual(payload["aggregates_by_cap"]["3"]["token_coverage_count"], 5)
            self.assertEqual(payload["aggregates_by_cap"]["3"]["token_coverage_rate"], 1.0)
            self.assertIn("fallback_count", payload["aggregates_by_cap"]["3"])
            self.assertTrue(payload["results"][0]["packet_trace_path"].endswith("packet_trace.jsonl"))
            self.assertIn(payload["results"][0]["browser_backend"], {"browserless_v2", "playwright_mcp"})
            self.assertTrue(payload["results"][0]["llm_usage_available"])
            self.assertEqual(payload["results"][0]["llm_usage_source"], "ollama_native")
            self.assertFalse(payload["results"][0]["llm_debug_capture_enabled"])
            self.assertFalse(payload["results"][0]["llm_debug_capture_recorded"])
            self.assertEqual(payload["results"][0]["listing_urls_filtered"], 3)
            self.assertEqual(payload["results"][0]["listing_filter_reason_counts"]["marketing_editorial_page"], 2)
            self.assertEqual(payload["results"][0]["listing_urls_skipped_relevance"], 2)
            self.assertEqual(payload["results"][0]["listing_relevance_reason_counts"]["title_missing_profile_include"], 1)
            self.assertEqual(payload["results"][0]["listing_relevance_decisions"][0]["score"], 12.0)
            self.assertIn("title_exact_include_match", payload["results"][0]["listing_relevance_decisions"][0]["relevance_reasons"])
            self.assertEqual(
                payload["results"][0]["manual_validation_evidence_summary"]["blocked_reason"],
                "no_relevant_listing_candidates",
            )
            self.assertEqual(payload["results"][0]["manual_validation_query_observations"][0]["query"], "Product Manager")
            self.assertEqual(payload["results"][0]["manual_validation_link_samples"][0]["text"], "Why Example")
            self.assertEqual(payload["results"][0]["manual_validation_action_samples"][0]["outcome"], "ineffective")
            self.assertEqual(payload["results"][0]["manual_validation_selected_listing"]["title"], "Senior Product Manager")
            self.assertTrue(payload["results"][0]["final_evidence_persisted"])
            self.assertEqual(payload["results"][0]["final_evidence_ref_hash"], "evidence42")
            self.assertEqual(payload["results"][0]["final_evidence_confirmation_verdict"], "confirmed_no_relevant_jobs")
            self.assertTrue(payload["results"][0]["final_evidence_confirmation_agrees"])
            self.assertEqual(
                payload["results"][0]["final_evidence_confirmation_recommended_action"],
                "stop_with_no_relevant_listing_candidates",
            )
            self.assertEqual(payload["results"][0]["final_evidence_confirmation_log_ref"], "/tmp/run.log:13")
            self.assertTrue(payload["results"][0]["final_snapshot_persisted"])
            self.assertEqual(payload["results"][0]["final_snapshot_ref_hash"], "feedbeef42")
            self.assertEqual(payload["results"][0]["final_snapshot_capture_reason"], "no_relevant_listing_candidates")
            self.assertEqual(payload["results"][0]["final_snapshot_log_ref"], "/tmp/run.log:12")

    def test_parse_search_benchmark_targets_accepts_single_platform(self) -> None:
        parsed = parse_search_benchmark_targets(["linkedin_search=https://example.com"])
        self.assertEqual(parsed, [{"platform": "linkedin_search", "url": "https://example.com"}])

    def test_benchmark_curator_search_step_caps_writes_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            targets = [
                "linkedin_search=https://example.com/linkedin-search",
                "indeed_search=https://example.com/indeed-search",
            ]
            calls: list[dict] = []

            def fake_run_local_curator(config, run_date, **kwargs):
                calls.append({"config": config, "run_date": run_date, "kwargs": kwargs})
                step_cap = int(config["scraper"]["gemma_planner_max_steps"])
                packets = []
                for packet in kwargs["context_override"]["source_packets"]:
                    packet_result = make_benchmark_packet_result(
                        packet_id=packet["packet_id"],
                        packet_type=packet["packet_type"],
                        target_url=packet["target_url"],
                        step_cap=step_cap,
                        browser_backend="browserless_v2" if packet["packet_type"] == "linkedin_query" else "playwright_mcp",
                        listing_urls_skipped_relevance=1 if packet["packet_type"] == "linkedin_query" else 0,
                        listing_relevance_reason_counts=(
                            {"title_excluded_by_profile": 1} if packet["packet_type"] == "linkedin_query" else {}
                        ),
                        listing_urls_attempted=1 if step_cap >= 3 else 3,
                        first_valid_capture_index=1 if step_cap >= 3 else 0,
                        search_to_detail_success=step_cap >= 3,
                        search_packet_type=packet["packet_type"],
                        search_recovery_used=step_cap == 5,
                        search_recovery_attempts=2 if step_cap == 5 else 0,
                        search_recovery_queries=["query one", "query two"] if step_cap == 5 else [],
                        search_recovery_success=step_cap == 5,
                    )
                    packet_result["metrics"].update(
                        {
                            "manual_validation_evidence_summary": {"blocked_reason": "routed_search_exhausted_no_relevant_jobs"},
                            "manual_validation_query_observations": [{"query": "query one", "result_state": "no_visible_results"}],
                            "manual_validation_action_samples": [{"action": "use_search_field", "target": "query one", "outcome": "ineffective"}],
                            "final_evidence_persisted": False,
                            "final_evidence_ref_hash": "",
                            "final_evidence_capture_reason": "evidence_capture_unavailable",
                            "final_evidence_url": packet["target_url"],
                            "final_evidence_title": packet["packet_type"],
                            "final_evidence_log_path": "",
                            "final_evidence_log_line": 0,
                            "final_evidence_log_ref": "",
                            "final_evidence_confirmation_attempted": False,
                            "final_evidence_confirmation_verdict": "",
                            "final_evidence_confirmation_agrees": False,
                            "final_evidence_confirmation_contradiction": False,
                            "final_evidence_confirmation_recommended_action": "",
                            "final_evidence_confirmation_reason": "",
                            "final_evidence_confirmation_confidence": 0.0,
                            "final_evidence_confirmation_log_path": "",
                            "final_evidence_confirmation_log_line": 0,
                            "final_evidence_confirmation_log_ref": "",
                            "final_snapshot_persisted": False,
                            "final_snapshot_ref_hash": "",
                            "final_snapshot_capture_reason": "snapshot_capture_unavailable",
                            "final_snapshot_url": packet["target_url"],
                            "final_snapshot_title": packet["packet_type"],
                            "final_snapshot_log_path": "",
                            "final_snapshot_log_line": 0,
                            "final_snapshot_log_ref": "",
                        }
                    )
                    packets.append(packet_result)
                return {
                    "packets": packets,
                    "trace_path": str(temp_root / "logs" / "search_trace.jsonl"),
                    "packet_trace_path": str(temp_root / "logs" / "search_packet_trace.jsonl"),
                }

            with patch("career_agent.curator_benchmark.run_local_curator", side_effect=fake_run_local_curator):
                result = benchmark_curator_search_step_caps(
                    config,
                    "2026-04-03",
                    targets=targets,
                    step_caps=[1, 3, 5],
                    max_listing_candidates=3,
                )

            self.assertEqual(result["recommended_step_cap"], 3)
            self.assertEqual(len(calls), 3)
            for call in calls:
                self.assertEqual(call["run_date"], "2026-04-03")
                self.assertEqual(call["kwargs"]["trace_label"], "benchmark-search")
                self.assertEqual(call["kwargs"]["context_label"], "benchmark-search")
                self.assertFalse(call["kwargs"]["persist_results"])
                self.assertEqual(call["config"]["browser"]["playwright_mcp_runtime_scope"], "per_packet")
            payload = json.loads(Path(result["summary_path"]).read_text(encoding="utf-8"))
            self.assertEqual(payload["recommended_step_cap"], 3)
            self.assertEqual(len(payload["results"]), 6)
            self.assertEqual(payload["max_listing_candidates"], 3)
            self.assertNotIn("google_fallback", json.dumps(payload))
            self.assertEqual(payload["aggregates_by_cap"]["3"]["success_count"], 2)
            self.assertEqual(payload["aggregates_by_cap"]["3"]["token_coverage_count"], 2)
            self.assertIn("search_recovery_count", payload["aggregates_by_cap"]["5"])
            self.assertTrue(payload["results"][0]["packet_trace_path"].endswith("search_packet_trace.jsonl"))
            self.assertFalse(payload["results"][0]["llm_debug_capture_enabled"])
            self.assertFalse(payload["results"][0]["llm_debug_capture_recorded"])
            self.assertIn("listing_urls_skipped_relevance", payload["results"][0])
            self.assertEqual(
                payload["results"][0]["manual_validation_evidence_summary"]["blocked_reason"],
                "routed_search_exhausted_no_relevant_jobs",
            )
            self.assertEqual(payload["results"][0]["manual_validation_query_observations"][0]["query"], "query one")
            self.assertEqual(payload["results"][0]["manual_validation_action_samples"][0]["action"], "use_search_field")
            self.assertFalse(payload["results"][0]["final_evidence_persisted"])
            self.assertEqual(payload["results"][0]["final_evidence_ref_hash"], "")
            self.assertEqual(payload["results"][0]["final_evidence_capture_reason"], "evidence_capture_unavailable")
            self.assertEqual(payload["results"][0]["final_evidence_confirmation_log_ref"], "")
            self.assertFalse(payload["results"][0]["final_snapshot_persisted"])
            self.assertEqual(payload["results"][0]["final_snapshot_ref_hash"], "")
            self.assertEqual(payload["results"][0]["final_snapshot_capture_reason"], "snapshot_capture_unavailable")
            self.assertEqual(payload["results"][0]["final_snapshot_log_ref"], "")

    def test_benchmark_curator_search_step_caps_accepts_single_platform_debug_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            targets = ["linkedin_search=https://example.com/linkedin-search"]

            def fake_run_local_curator(config, run_date, **kwargs):
                step_cap = int(config["scraper"]["gemma_planner_max_steps"])
                packet = kwargs["context_override"]["source_packets"][0]
                return {
                    "packets": [
                        make_benchmark_packet_result(
                            packet_id=packet["packet_id"],
                            packet_type=packet["packet_type"],
                            target_url=packet["target_url"],
                            step_cap=step_cap,
                            success_cap=1,
                            browser_backend="browserless_v2",
                            llm_usage_available=False,
                            llm_usage_source="unavailable",
                            listing_urls_attempted=1,
                            first_valid_capture_index=1,
                            search_to_detail_success=True,
                            search_packet_type=packet["packet_type"],
                        )
                    ],
                    "trace_path": str(temp_root / "logs" / "search_trace.jsonl"),
                    "packet_trace_path": str(temp_root / "logs" / "search_packet_trace.jsonl"),
                }

            with patch("career_agent.curator_benchmark.run_local_curator", side_effect=fake_run_local_curator):
                result = benchmark_curator_search_step_caps(
                    config,
                    "2026-04-03",
                    targets=targets,
                    step_caps=[4],
                    max_listing_candidates=1,
                )

            payload = json.loads(Path(result["summary_path"]).read_text(encoding="utf-8"))
            self.assertEqual(payload["recommended_step_cap"], 4)
            self.assertEqual(len(payload["targets"]), 1)
            self.assertEqual(payload["targets"][0]["platform"], "linkedin_search")
            self.assertEqual(len(payload["results"]), 1)
            self.assertEqual(payload["aggregates_by_cap"]["4"]["token_coverage_count"], 0)
            self.assertEqual(payload["aggregates_by_cap"]["4"]["token_coverage_rate"], 0.0)


if __name__ == "__main__":
    unittest.main()
