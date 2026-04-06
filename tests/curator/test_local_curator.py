import io
import json
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from career_agent.cli import main
from career_agent.ats_cache import refresh_ats_hint
from career_agent.ats_router import AtsRouteResult, classify_ats_route
from career_agent import __version__ as APP_VERSION
from career_agent.config import load_config
from career_agent.local_curator import (
    DiscoveryActionResult,
    DiscoveryNavigationDecision,
    DiscoveryNavigationContext,
    ExtractionQualitySummary,
    ListingCandidate,
    LocalCuratorBackend,
    NavigationDecision,
    NavigationContext,
    PlannerVisualSnapshot,
    ScrapedJobCapture,
    _merge_metrics,
    _packet_trace_from_packet_result,
    _trace_from_packet_result,
    _current_app_git_sha,
    _empty_metrics,
    choose_best_description_candidate,
    run_local_curator,
)
from career_agent.browser_browserless import BrowserlessBrowserSession
from career_agent.browser_mcp import BrowserBackendError, PlaywrightMcpBrowserRuntime, PlaywrightMcpBrowserSession
from career_agent.site_detection import UnifiedDetectionResult
from tests.public_test_helpers import make_public_test_config


REPO_ROOT = Path(__file__).resolve().parents[2]


class LocalCuratorTest(unittest.TestCase):
    def test_default_config_exposes_split_llm_and_scraper_sections(self) -> None:
        config = load_config(REPO_ROOT)

        self.assertIn("curator_llm", config)
        self.assertIn("strategist_llm", config)
        self.assertIn("browser", config)
        self.assertIn("scraper", config)
        self.assertEqual(config["curator_llm"]["backend"], "ollama")
        self.assertEqual(config["curator_llm"]["model"], "your-local-curator-model")
        self.assertEqual(config["curator_llm"]["context_window_tokens"], 16384)
        self.assertTrue(config["curator_llm"]["flash_attention"])
        self.assertEqual(config["curator_llm"]["kv_cache_type"], "q4_0")
        self.assertFalse(config["curator_llm"]["debug_capture_enabled"])
        self.assertEqual(config["curator_llm"]["debug_capture_scope"], "failures_only")
        self.assertEqual(config["curator_llm"]["debug_capture_detail"], "sanitized_raw")
        self.assertEqual(config["curator_llm"]["debug_capture_max_chars"], 12000)
        self.assertFalse(config["curator"]["final_snapshot_debug_enabled"])
        self.assertFalse(config["curator"]["final_evidence_debug_enabled"])
        self.assertFalse(config["curator"]["final_evidence_confirmation_enabled"])
        self.assertEqual(config["strategist_llm"]["backend"], "ollama")
        self.assertEqual(config["strategist_llm"]["context_window_tokens"], 16384)
        self.assertEqual(config["strategist_llm"]["structured_output_mode"], "json_schema")
        self.assertEqual(config["browser"]["backend"], "playwright_mcp")
        self.assertEqual(config["browser"]["direct_detail_backend"], "playwright_mcp")
        self.assertEqual(config["browser"]["navigation_backend"], "browserless_v2")
        self.assertEqual(config["browser"]["browserless_connect_mode"], "cdp")
        self.assertEqual(config["browser"]["browserless_profile_path"], "/data/shared-profile")
        self.assertTrue(config["browser"]["browserless_stealth"])
        self.assertTrue(config["browser"]["allow_cross_origin_iframe_access"])
        self.assertEqual(config["browser"]["auth_mode"], "persistent_profile")
        self.assertTrue(config["browser"]["linkedin_session_required"])
        self.assertEqual(config["browser"]["playwright_mcp_runtime_scope"], "shared")
        self.assertEqual(config["browser"]["planner_snapshot_format"], "jpeg")
        self.assertEqual(config["browser"]["planner_snapshot_quality"], 60)
        self.assertTrue(config["browser"]["recent_network_capture_enabled"])
        self.assertEqual(config["browser"]["recent_network_capture_max_events"], 30)
        self.assertEqual(config["browser"]["recent_network_capture_body_chars"], 400)
        self.assertEqual(config["paths"]["ats_hint_cache_path"], "data/staging/ats_hint_cache.json")
        self.assertTrue(config["scraper"]["adapters"]["linkedin"])
        self.assertEqual(config["scraper"]["gemma_planner_max_steps"], 4)
        self.assertTrue(config["scraper"]["planner_multimodal_enabled"])
        self.assertFalse(config["scraper"]["discovery_planner_multimodal_enabled"])
        self.assertTrue(config["scraper"]["planner_multimodal_include_previous"])
        self.assertEqual(config["scraper"]["planner_multimodal_max_images"], 2)
        self.assertEqual(config["scraper"]["planner_multimodal_image_max_bytes"], 524288)
        self.assertEqual(config["scraper"]["search_recovery_max_attempts"], 2)
        self.assertEqual(config["scraper"]["search_provider"], "searxng")
        self.assertEqual(config["scraper"]["searxng_timeout_seconds"], 15)
        self.assertEqual(config["scraper"]["searxng_max_attempts"], 2)
        self.assertTrue(config["scraper"]["searxng_rate_limit_enabled"])
        self.assertTrue(config["scraper"]["career_page_extended_discovery_enabled"])
        self.assertEqual(config["scraper"]["career_page_extended_discovery_rounds"], 3)
        self.assertEqual(config["scraper"]["career_page_extended_discovery_step"], 10)
        self.assertEqual(config["scraper"]["career_page_extended_discovery_navigation_step_cap"], 4)
        self.assertEqual(config["scraper"]["career_page_extended_discovery_search_query_cap"], 3)

    def test_finalize_packet_result_reclassifies_duplicate_only_as_completed(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        result = backend._finalize_packet_result(
            {
                "packet_id": "dup-only",
                "packet_type": "career_page",
                "target_url": "https://jobs.example.com/board",
                "status": "blocked",
                "reason": "duplicate_only_no_new_records",
                "captures": [],
                "metrics": {"duplicate_skips": 2, "validated_captures": 0},
            }
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result_class"], "duplicate_only")

    def test_choose_best_description_candidate_prefers_job_content(self) -> None:
        candidate = choose_best_description_candidate(
            [
                {
                    "selector": "footer",
                    "text": "Privacy Policy Cookie Settings Equal Opportunity Employer Sign in Join now",
                },
                {
                    "selector": "main article",
                    "text": (
                        "About the role Responsibilities Build platform capabilities and own roadmap. "
                        "Requirements 7+ years product management experience, stakeholder alignment, "
                        "analytics, experimentation, and platform delivery across regulated environments. "
                    )
                        * 8,
                },
            ]
        )

        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate.selector, "main article")
        self.assertGreater(candidate.score, 0)

    def test_playwright_mcp_session_close_requests_browser_close(self) -> None:
        class FakeClient:
            def __init__(self) -> None:
                self.calls: list[tuple[str, dict]] = []

            def call_tool(self, name: str, arguments: dict | None = None):
                self.calls.append((name, arguments or {}))
                return None

        client = FakeClient()
        session = PlaywrightMcpBrowserSession(client)

        session.close()

        self.assertEqual(client.calls, [("browser_close", {})])

    def test_playwright_mcp_runtime_reboot_swaps_clients(self) -> None:
        created_clients = []

        class FakeClient:
            def __init__(self, mcp_url: str, timeout_seconds: int = 30) -> None:
                self.mcp_url = mcp_url
                self.timeout_seconds = timeout_seconds
                self.calls: list[tuple[str, dict]] = []
                self.closed = threading.Event()
                created_clients.append(self)

            def start(self):
                return self

            def call_tool(self, name: str, arguments: dict | None = None):
                self.calls.append((name, arguments or {}))
                return None

            def close(self) -> None:
                self.closed.set()

        config = load_config(REPO_ROOT)
        config["browser"]["mcp_url"] = "http://example.test/mcp"

        with patch("career_agent.browser_mcp.PlaywrightMcpClient", FakeClient):
            runtime = PlaywrightMcpBrowserRuntime(config)
            first_session = runtime.new_page()
            runtime.reboot()
            second_session = runtime.new_page()
            runtime.close()

        self.assertEqual(len(created_clients), 2)
        self.assertIs(first_session.client, created_clients[0])
        self.assertIs(second_session.client, created_clients[1])
        self.assertTrue(created_clients[0].closed.wait(0.2))
        self.assertTrue(created_clients[1].closed.wait(0.2))

    def test_playwright_mcp_collect_links_accepts_smart_collector_payload(self) -> None:
        session = PlaywrightMcpBrowserSession(client=object())
        session._run_code_text = lambda code: json.dumps(  # type: ignore[method-assign]
            {
                "items": [
                    {
                        "href": "https://jobs.example.com/pm",
                        "text": "[Senior Product Manager] Apply",
                        "context_enriched": True,
                    }
                ],
                "context_enriched_count": 1,
                "meaningful_link_count": 1,
            }
        )

        links = session.collect_links()

        self.assertEqual(
            links,
            [{"href": "https://jobs.example.com/pm", "text": "[Senior Product Manager] Apply", "context_enriched": True}],
        )

    def test_browserless_collect_links_returns_enriched_items(self) -> None:
        class FakeFrame:
            url = "https://jobs.example.com/careers"

            def evaluate(self, script: str, arguments: dict | None = None):
                if arguments and arguments.get("action") == "links":
                    return {
                        "items": [
                            {
                                "href": "https://jobs.example.com/pm",
                                "text": "[Senior Product Manager] Apply",
                                "surface_kind": "top_document",
                                "context_enriched": True,
                            }
                        ],
                        "context_enriched_count": 1,
                        "meaningful_link_count": 1,
                        "generic_label_count": 1,
                    }
                return {}

        class FakePage:
            def __init__(self) -> None:
                self.url = "https://jobs.example.com/careers"
                self.main_frame = FakeFrame()
                self.frames = [self.main_frame]

        session = BrowserlessBrowserSession(FakePage())

        links = session.collect_links()

        self.assertEqual(links, [{"href": "https://jobs.example.com/pm", "text": "[Senior Product Manager] Apply"}])

    def test_browserless_session_exposes_recent_network_activity(self) -> None:
        class FakePage:
            def __init__(self) -> None:
                self.handlers = {}

            def on(self, name, handler):
                self.handlers[name] = handler

        page = FakePage()
        session = BrowserlessBrowserSession(page, network_capture_enabled=True)
        session.attach_network_observers()

        class FakeRequest:
            method = "GET"

            def __init__(self, url: str) -> None:
                self.url = url

        class FakeResponse:
            status = 200

            def __init__(self, url: str) -> None:
                self.url = url
                self.request = FakeRequest(url)
                self.headers = {"content-type": "application/json"}

            def text(self) -> str:
                return '{"source":"lever","slug":"veeva"}'

        page.handlers["request"](FakeRequest("https://example.com/api/v1/public/jobs"))
        page.handlers["response"](FakeResponse("https://example.com/api/v1/public/jobs"))

        events = session.recent_network_activity()

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["phase"], "response")
        self.assertIn('"source":"lever"', events[0]["response_excerpt"])

    def test_playwright_mcp_capture_visual_snapshot_parses_payload(self) -> None:
        session = PlaywrightMcpBrowserSession(client=object())
        session._run_code_text = lambda code: json.dumps(  # type: ignore[method-assign]
            {
                "data_base64": "YWJj",
                "mime_type": "image/jpeg",
                "width": 1280,
                "height": 720,
                "byte_count": 3,
            }
        )

        snapshot = session.capture_visual_snapshot(capture_role="current")

        assert snapshot is not None
        self.assertEqual(snapshot["capture_role"], "current")
        self.assertEqual(snapshot["mime_type"], "image/jpeg")
        self.assertEqual(snapshot["width"], 1280)

    def test_browserless_capture_visual_snapshot_returns_base64(self) -> None:
        class FakePage:
            viewport_size = {"width": 1440, "height": 900}

            def screenshot(self, **kwargs):
                self.kwargs = kwargs
                return b"abc"

        session = BrowserlessBrowserSession(FakePage())

        snapshot = session.capture_visual_snapshot(capture_role="current")

        assert snapshot is not None
        self.assertEqual(snapshot["data_base64"], "YWJj")
        self.assertEqual(snapshot["width"], 1440)
        self.assertEqual(snapshot["height"], 900)

    def test_capture_final_terminal_snapshot_is_disabled_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            backend = LocalCuratorBackend(config, run_date="2026-04-06")
            metrics = _empty_metrics()

            class FakePage:
                def current_url(self) -> str:
                    return "https://example.com/careers"

                def title(self) -> str:
                    return "Example Careers"

                def capture_visual_snapshot(self, **kwargs):
                    raise AssertionError("snapshot capture should stay disabled by default")

            backend._capture_final_terminal_snapshot_if_enabled(
                FakePage(),
                {"packet_id": "packet-1", "target_url": "https://example.com/careers"},
                metrics,
                blocked_reason="no_jobs_visible_on_surface",
            )

            self.assertFalse(metrics["final_snapshot_persisted"])
            self.assertEqual(metrics["final_snapshot_path"], "")
            self.assertEqual(metrics["final_snapshot_ref_hash"], "")
            self.assertEqual(metrics["final_snapshot_capture_reason"], "")
            self.assertEqual(metrics["final_snapshot_log_path"], "")
            self.assertEqual(metrics["final_snapshot_log_line"], 0)
            self.assertEqual(metrics["final_snapshot_log_ref"], "")

    def test_capture_final_terminal_snapshot_persists_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            config["curator"]["final_snapshot_debug_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06")
            backend._current_run_id = "snapshot-run"
            metrics = _empty_metrics()

            class FakePage:
                def current_url(self) -> str:
                    return "https://example.com/careers"

                def title(self) -> str:
                    return "Example Careers"

                def capture_visual_snapshot(self, **kwargs):
                    return {
                        "data_base64": "YWJj",
                        "mime_type": "image/jpeg",
                        "width": 1280,
                        "height": 720,
                        "byte_count": 3,
                    }

            backend._capture_final_terminal_snapshot_if_enabled(
                FakePage(),
                {"packet_id": "packet-1", "target_url": "https://example.com/careers"},
                metrics,
                blocked_reason="no_jobs_visible_on_surface",
            )

            self.assertTrue(metrics["final_snapshot_persisted"])
            self.assertTrue(metrics["final_snapshot_path"].endswith(".jpg"))
            self.assertIn("/debug/final_snapshots/", metrics["final_snapshot_path"])
            self.assertRegex(Path(metrics["final_snapshot_path"]).name, r"^2026-04-06_fs_no_jobs_visible_[0-9a-f]{10}\.jpg$")
            self.assertRegex(metrics["final_snapshot_ref_hash"], r"^[0-9a-f]{10}$")
            self.assertEqual(metrics["final_snapshot_capture_reason"], "no_jobs_visible_on_surface")
            self.assertEqual(metrics["final_snapshot_url"], "https://example.com/careers")
            self.assertEqual(metrics["final_snapshot_title"], "Example Careers")
            self.assertTrue(Path(metrics["final_snapshot_path"]).exists())
            self.assertEqual(Path(metrics["final_snapshot_path"]).read_bytes(), b"abc")
            self.assertTrue(metrics["final_snapshot_log_path"].endswith(".log"))
            self.assertGreater(metrics["final_snapshot_log_line"], 0)
            self.assertIn(":", metrics["final_snapshot_log_ref"])
            log_line = Path(metrics["final_snapshot_log_path"]).read_text(encoding="utf-8").splitlines()[
                metrics["final_snapshot_log_line"] - 1
            ]
            self.assertIn("final_snapshot_saved", log_line)
            self.assertIn(Path(metrics["final_snapshot_path"]).name, log_line)
            self.assertIn(f"snapshot_ref={metrics['final_snapshot_ref_hash']}", log_line)

    def test_capture_final_terminal_snapshot_records_unavailable_capture(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            config["curator"]["final_snapshot_debug_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06")
            metrics = _empty_metrics()

            class FakePage:
                def current_url(self) -> str:
                    return "https://example.com/careers"

                def title(self) -> str:
                    return "Example Careers"

                def capture_visual_snapshot(self, **kwargs):
                    return None

            backend._capture_final_terminal_snapshot_if_enabled(
                FakePage(),
                {"packet_id": "packet-1", "target_url": "https://example.com/careers"},
                metrics,
                blocked_reason="no_jobs_visible_on_surface",
            )

            self.assertFalse(metrics["final_snapshot_persisted"])
            self.assertEqual(metrics["final_snapshot_ref_hash"], "")
            self.assertEqual(metrics["final_snapshot_capture_reason"], "snapshot_capture_unavailable")
            self.assertEqual(metrics["final_snapshot_url"], "https://example.com/careers")
            self.assertEqual(metrics["final_snapshot_title"], "Example Careers")
            self.assertEqual(metrics["final_snapshot_log_path"], "")
            self.assertEqual(metrics["final_snapshot_log_line"], 0)
            self.assertEqual(metrics["final_snapshot_log_ref"], "")

    def test_capture_final_terminal_evidence_persists_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            config["curator"]["final_evidence_debug_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06")
            backend._current_run_id = "evidence-run"
            metrics = _empty_metrics()
            metrics["manual_validation_evidence_summary"] = {"blocked_reason": "no_jobs_visible_on_surface"}

            class FakePage:
                def current_url(self) -> str:
                    return "https://example.com/careers"

                def title(self) -> str:
                    return "Example Careers"

                def body_text(self) -> str:
                    return "No openings at the moment."

                def snapshot_text(self, max_chars: int) -> str:
                    return "Join our team. No openings at the moment."[:max_chars]

                def html_text(self) -> str:
                    return (
                        "<html><head>"
                        '<script type="application/ld+json">{"@type":"JobPosting","title":"Example"}</script>'
                        "<script>window.__NEXT_DATA__={\"page\":\"careers\"};</script>"
                        "</head><body>No openings at the moment.</body></html>"
                    )

                def frame_urls(self) -> list[str]:
                    return ["https://example.com/frame"]

                def recent_network_activity(self) -> list[dict]:
                    return [{"url": "https://example.com/api/jobs", "method": "GET", "status": 200}]

            manifest_path = backend._capture_final_terminal_evidence_if_enabled(
                FakePage(),
                {"packet_id": "packet-1", "target_url": "https://example.com/careers"},
                metrics,
                blocked_reason="no_jobs_visible_on_surface",
            )

            self.assertTrue(metrics["final_evidence_persisted"])
            self.assertIsNotNone(manifest_path)
            self.assertIn("/debug/final_evidence/", metrics["final_evidence_manifest_path"])
            self.assertRegex(Path(metrics["final_evidence_manifest_path"]).name, r"^2026-04-06_fe_no_jobs_visible_[0-9a-f]{10}\.json$")
            self.assertRegex(metrics["final_evidence_ref_hash"], r"^[0-9a-f]{10}$")
            self.assertTrue(Path(metrics["final_evidence_manifest_path"]).exists())
            self.assertTrue(Path(metrics["final_evidence_html_path"]).exists())
            self.assertTrue(Path(metrics["final_evidence_text_path"]).exists())
            manifest = json.loads(Path(metrics["final_evidence_manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["final_surface_url"], "https://example.com/careers")
            self.assertEqual(manifest["manual_validation_evidence_summary"]["blocked_reason"], "no_jobs_visible_on_surface")
            self.assertEqual(manifest["embedded_data_samples"][0]["source"], "application_ld_json")
            self.assertTrue(metrics["final_evidence_log_path"].endswith(".log"))
            self.assertGreater(metrics["final_evidence_log_line"], 0)
            self.assertIn(":", metrics["final_evidence_log_ref"])
            log_line = Path(metrics["final_evidence_log_path"]).read_text(encoding="utf-8").splitlines()[
                metrics["final_evidence_log_line"] - 1
            ]
            self.assertIn("final_evidence_saved", log_line)
            self.assertIn(Path(metrics["final_evidence_manifest_path"]).name, log_line)
            self.assertIn(f"evidence_ref={metrics['final_evidence_ref_hash']}", log_line)

    def test_final_evidence_confirmation_records_verdict_and_log_ref(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            config["curator"]["final_evidence_debug_enabled"] = True
            config["curator"]["final_evidence_confirmation_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06")
            backend._current_run_id = "confirm-run"
            metrics = _empty_metrics()
            metrics["manual_validation_evidence_summary"] = {"blocked_reason": "no_jobs_visible_on_surface"}
            metrics["manual_validation_query_observations"] = [{"query": "Product Manager", "result_state": "no_visible_results"}]

            class FakePage:
                def current_url(self) -> str:
                    return "https://example.com/careers"

                def title(self) -> str:
                    return "Example Careers"

                def body_text(self) -> str:
                    return "No openings at the moment."

                def snapshot_text(self, max_chars: int) -> str:
                    return "No openings at the moment."[:max_chars]

                def html_text(self) -> str:
                    return "<html><body>No openings at the moment.</body></html>"

                def frame_urls(self) -> list[str]:
                    return []

                def recent_network_activity(self) -> list[dict]:
                    return []

            manifest_path = backend._capture_final_terminal_evidence_if_enabled(
                FakePage(),
                {"packet_id": "packet-1", "target_url": "https://example.com/careers", "packet_type": "career_page"},
                metrics,
                blocked_reason="no_jobs_visible_on_surface",
            )

            with patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                return_value={
                    "text": json.dumps(
                        {
                            "verdict": "confirmed_no_jobs_visible",
                            "agrees": True,
                            "recommended_next_action": "stop_with_no_jobs_visible_on_surface",
                            "confidence": 0.92,
                            "reason": "No visible listings, no search recovery evidence, and the surface remained unchanged.",
                        }
                    ),
                    "metadata": {},
                },
            ):
                backend._run_final_evidence_confirmation_if_enabled(
                    FakePage(),
                    {"packet_id": "packet-1", "target_url": "https://example.com/careers", "packet_type": "career_page"},
                    metrics,
                    blocked_reason="no_jobs_visible_on_surface",
                    manifest_path=manifest_path,
                )

            self.assertTrue(metrics["final_evidence_confirmation_attempted"])
            self.assertEqual(metrics["final_evidence_confirmation_verdict"], "confirmed_no_jobs_visible")
            self.assertTrue(metrics["final_evidence_confirmation_agrees"])
            self.assertFalse(metrics["final_evidence_confirmation_contradiction"])
            self.assertEqual(
                metrics["final_evidence_confirmation_recommended_action"],
                "stop_with_no_jobs_visible_on_surface",
            )
            self.assertIn("surface remained unchanged", metrics["final_evidence_confirmation_reason"])
            self.assertGreater(metrics["final_evidence_confirmation_confidence"], 0.9)
            self.assertTrue(metrics["final_evidence_confirmation_log_path"].endswith(".log"))
            self.assertGreater(metrics["final_evidence_confirmation_log_line"], 0)
            self.assertIn(":", metrics["final_evidence_confirmation_log_ref"])
            log_line = Path(metrics["final_evidence_confirmation_log_path"]).read_text(encoding="utf-8").splitlines()[
                metrics["final_evidence_confirmation_log_line"] - 1
            ]
            self.assertIn("final_evidence_confirmation", log_line)
            self.assertIn("agrees=true", log_line)
            self.assertIn("recommended_next_action=stop_with_no_jobs_visible_on_surface", log_line)
            manifest = json.loads(Path(metrics["final_evidence_manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["evidence_only_llm_confirmation"]["verdict"], "confirmed_no_jobs_visible")
            self.assertTrue(manifest["evidence_only_llm_confirmation"]["agrees"])
            self.assertEqual(
                manifest["evidence_only_llm_confirmation"]["recommended_next_action"],
                "stop_with_no_jobs_visible_on_surface",
            )
            self.assertEqual(
                manifest["evidence_only_llm_confirmation"]["log_ref"],
                metrics["final_evidence_confirmation_log_ref"],
            )

    def test_final_evidence_confirmation_notes_contradiction_when_agreeing_but_recommending_more_work(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            config["curator"]["final_evidence_debug_enabled"] = True
            config["curator"]["final_evidence_confirmation_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06")
            backend._current_run_id = "confirm-contradiction-run"
            metrics = _empty_metrics()
            metrics["manual_validation_evidence_summary"] = {"blocked_reason": "no_jobs_visible_on_surface"}
            metrics["manual_validation_query_observations"] = [{"query": "Product Manager", "result_state": "no_visible_results"}]

            class FakePage:
                def current_url(self) -> str:
                    return "https://example.com/careers"

                def title(self) -> str:
                    return "Example Careers"

                def body_text(self) -> str:
                    return "No openings at the moment."

                def snapshot_text(self, max_chars: int) -> str:
                    return "No openings at the moment."[:max_chars]

                def html_text(self) -> str:
                    return "<html><body>No openings at the moment.</body></html>"

                def frame_urls(self) -> list[str]:
                    return []

                def recent_network_activity(self) -> list[dict]:
                    return []

            manifest_path = backend._capture_final_terminal_evidence_if_enabled(
                FakePage(),
                {"packet_id": "packet-1", "target_url": "https://example.com/careers", "packet_type": "career_page"},
                metrics,
                blocked_reason="no_jobs_visible_on_surface",
            )

            with patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                return_value={
                    "text": json.dumps(
                        {
                            "verdict": "confirmed_no_jobs_visible",
                            "agrees": True,
                            "recommended_next_action": "try_visible_search_with_broader_query_once",
                            "confidence": 0.57,
                            "reason": "The current evidence supports the stop, but one broader search query still looks tempting.",
                        }
                    ),
                    "metadata": {},
                },
            ):
                backend._run_final_evidence_confirmation_if_enabled(
                    FakePage(),
                    {"packet_id": "packet-1", "target_url": "https://example.com/careers", "packet_type": "career_page"},
                    metrics,
                    blocked_reason="no_jobs_visible_on_surface",
                    manifest_path=manifest_path,
                )

            self.assertEqual(metrics["final_evidence_confirmation_verdict"], "confirmed_no_jobs_visible")
            self.assertTrue(metrics["final_evidence_confirmation_agrees"])
            self.assertTrue(metrics["final_evidence_confirmation_contradiction"])
            self.assertEqual(
                metrics["final_evidence_confirmation_recommended_action"],
                "try_visible_search_with_broader_query_once",
            )
            log_line = Path(metrics["final_evidence_confirmation_log_path"]).read_text(encoding="utf-8").splitlines()[
                metrics["final_evidence_confirmation_log_line"] - 1
            ]
            self.assertIn("contradiction=true", log_line)
            self.assertIn("recommended_next_action=try_visible_search_with_broader_query_once", log_line)
            manifest = json.loads(Path(metrics["final_evidence_manifest_path"]).read_text(encoding="utf-8"))
            self.assertTrue(manifest["evidence_only_llm_confirmation"]["contradiction"])

    def test_final_evidence_confirmation_invalid_output_still_logs_and_updates_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            config["curator"]["final_evidence_debug_enabled"] = True
            config["curator"]["final_evidence_confirmation_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06")
            backend._current_run_id = "confirm-invalid-run"
            metrics = _empty_metrics()
            metrics["manual_validation_evidence_summary"] = {"blocked_reason": "no_jobs_visible_on_surface"}

            class FakePage:
                def current_url(self) -> str:
                    return "https://example.com/careers"

                def title(self) -> str:
                    return "Example Careers"

                def body_text(self) -> str:
                    return "No openings at the moment."

                def snapshot_text(self, max_chars: int) -> str:
                    return "No openings at the moment."[:max_chars]

                def html_text(self) -> str:
                    return "<html><body>No openings at the moment.</body></html>"

                def frame_urls(self) -> list[str]:
                    return []

                def recent_network_activity(self) -> list[dict]:
                    return []

            manifest_path = backend._capture_final_terminal_evidence_if_enabled(
                FakePage(),
                {"packet_id": "packet-1", "target_url": "https://example.com/careers", "packet_type": "career_page"},
                metrics,
                blocked_reason="no_jobs_visible_on_surface",
            )

            with patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                return_value={"text": "not-json", "metadata": {}},
            ):
                backend._run_final_evidence_confirmation_if_enabled(
                    FakePage(),
                    {"packet_id": "packet-1", "target_url": "https://example.com/careers", "packet_type": "career_page"},
                    metrics,
                    blocked_reason="no_jobs_visible_on_surface",
                    manifest_path=manifest_path,
                )

            self.assertTrue(metrics["final_evidence_confirmation_attempted"])
            self.assertEqual(metrics["final_evidence_confirmation_verdict"], "invalid_output")
            self.assertEqual(metrics["final_evidence_confirmation_reason"], "final_evidence_confirmation_invalid_output")
            self.assertTrue(metrics["final_evidence_confirmation_log_path"].endswith(".log"))
            self.assertGreater(metrics["final_evidence_confirmation_log_line"], 0)
            self.assertIn(":", metrics["final_evidence_confirmation_log_ref"])
            log_line = Path(metrics["final_evidence_confirmation_log_path"]).read_text(encoding="utf-8").splitlines()[
                metrics["final_evidence_confirmation_log_line"] - 1
            ]
            self.assertIn("final_evidence_confirmation", log_line)
            self.assertIn("verdict=invalid_output", log_line)
            manifest = json.loads(Path(metrics["final_evidence_manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["evidence_only_llm_confirmation"]["verdict"], "invalid_output")
            self.assertEqual(
                manifest["evidence_only_llm_confirmation"]["log_ref"],
                metrics["final_evidence_confirmation_log_ref"],
            )

    def test_planner_visual_images_use_current_only_then_previous_and_current(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        current = PlannerVisualSnapshot(
            capture_role="current",
            mime_type="image/jpeg",
            width=1280,
            height=720,
            byte_count=3,
            data_base64="YWJj",
        )
        previous = PlannerVisualSnapshot(
            capture_role="previous",
            mime_type="image/jpeg",
            width=1280,
            height=720,
            byte_count=3,
            data_base64="ZGVm",
        )
        first_context = NavigationContext(
            packet_id="packet-1",
            packet_type="career_page",
            target_url="https://example.com/jobs/1",
            current_url="https://example.com/jobs/1",
            page_title="Role",
            snapshot_text="snapshot",
            header_text="header",
            body_excerpt="body",
            known_title="Role",
            known_company="Example",
            known_location="Toronto, ON",
            description_selector="main",
            current_visual_snapshot=current,
        )
        later_context = NavigationContext(
            packet_id="packet-1",
            packet_type="career_page",
            target_url="https://example.com/jobs/1",
            current_url="https://example.com/jobs/1",
            page_title="Role",
            snapshot_text="snapshot",
            header_text="header",
            body_excerpt="body",
            known_title="Role",
            known_company="Example",
            known_location="Toronto, ON",
            description_selector="main",
            current_visual_snapshot=current,
            previous_visual_snapshot=previous,
            previous_visual_summary="prior_planner_state",
        )

        first_metrics = _empty_metrics()
        later_metrics = _empty_metrics()

        first_images = backend._planner_llm_context_images(  # type: ignore[attr-defined]
            first_context,
            metrics=first_metrics,
            planner_prefix="planner",
            multimodal_enabled=True,
        )
        later_images = backend._planner_llm_context_images(  # type: ignore[attr-defined]
            later_context,
            metrics=later_metrics,
            planner_prefix="planner",
            multimodal_enabled=True,
        )

        self.assertEqual(len(first_images), 1)
        self.assertEqual(first_metrics["planner_visual_snapshot_count"], 1)
        self.assertEqual(len(later_images), 2)
        self.assertEqual(later_metrics["planner_visual_snapshot_count"], 2)

    def test_navigation_planner_records_multimodal_telemetry(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        context = NavigationContext(
            packet_id="packet-1",
            packet_type="career_page",
            target_url="https://example.com/jobs/1",
            current_url="https://example.com/jobs/1",
            page_title="Role",
            snapshot_text="snapshot",
            header_text="header",
            body_excerpt="body",
            known_title="Role",
            known_company="Example",
            known_location="Toronto, ON",
            description_selector="main",
            current_visual_snapshot=PlannerVisualSnapshot(
                capture_role="current",
                mime_type="image/jpeg",
                width=1280,
                height=720,
                byte_count=3,
                data_base64="YWJj",
            ),
        )
        metrics = _empty_metrics()

        with patch.object(backend, "_planner_candidate_actions_snapshot", return_value=[]), patch(
            "career_agent.local_curator.invoke_multimodal_backend_with_metadata",
            return_value={
                "text": json.dumps(
                    {
                        "action": "snapshot",
                        "target": "",
                        "reason": "detail complete",
                        "expected_outcome": "use current page",
                        "done": True,
                        "confidence": 0.92,
                    }
                ),
                "metadata": {
                    "prompt_eval_count": 9,
                    "eval_count": 3,
                    "usage_available": True,
                    "usage_source": "ollama_native",
                    "multimodal_used": True,
                    "visual_snapshot_count": 1,
                },
            },
        ) as invoke_mock:
            attempt = backend._plan_navigation(context, metrics)

        self.assertIsInstance(attempt.decision, NavigationDecision)
        self.assertTrue(metrics["planner_multimodal_attempted"])
        self.assertTrue(metrics["planner_multimodal_used"])
        self.assertTrue(metrics["planner_multimodal_backend_supported"])
        self.assertEqual(metrics["planner_visual_snapshot_count"], 1)
        self.assertTrue(invoke_mock.call_args.kwargs["images"])

    def test_discovery_planner_falls_back_to_text_when_multimodal_unsupported(self) -> None:
        config = load_config(REPO_ROOT)
        config["curator_llm"]["model"] = "mistral:7b"
        config["scraper"]["discovery_planner_multimodal_enabled"] = True
        backend = LocalCuratorBackend(config)
        context = DiscoveryNavigationContext(
            packet_id="packet-1",
            packet_type="career_page",
            target_url="https://example.com/jobs",
            current_url="https://example.com/jobs",
            page_title="Jobs",
            snapshot_text="snapshot",
            current_visual_snapshot=PlannerVisualSnapshot(
                capture_role="current",
                mime_type="image/jpeg",
                width=1280,
                height=720,
                byte_count=3,
                data_base64="YWJj",
            ),
        )
        metrics = _empty_metrics()

        with patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value={
                "text": json.dumps(
                    {
                        "action": "stop",
                        "target": "",
                        "reason": "no better route",
                        "confidence": 0.8,
                    }
                ),
                "metadata": {
                    "prompt_eval_count": 8,
                    "eval_count": 2,
                    "usage_available": True,
                    "usage_source": "ollama_native",
                    "multimodal_used": False,
                    "visual_snapshot_count": 0,
                },
            },
        ):
            decision = backend._plan_discovery_navigation_with_llm(context, metrics)

        self.assertIsInstance(decision, DiscoveryNavigationDecision)
        self.assertTrue(metrics["discovery_planner_multimodal_attempted"])
        self.assertFalse(metrics["discovery_planner_multimodal_backend_supported"])
        self.assertFalse(metrics["discovery_planner_multimodal_used"])
        self.assertEqual(metrics["discovery_planner_visual_fallback_reason"], "backend_model_unsupported")

    def test_curate_local_dry_run_writes_profile_scoped_context(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config_path = temp_root / "career-agent.test.yaml"
            config_path.write_text("", encoding="utf-8")

            buffer = io.StringIO()
            with redirect_stdout(buffer), patch("career_agent.cli.load_config", return_value=config), patch(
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
            ):
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "curate-local",
                        "--profile",
                        "example",
                        "--date",
                        "2026-04-03",
                        "--mode",
                        "scheduled",
                        "--sources",
                        "linkedin",
                        "--timeframe",
                        "day",
                        "--dry-run",
                    ]
                )

            self.assertEqual(rc, 0)
            payload = json.loads(buffer.getvalue())
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["packet_count"], len(payload["packets"]))
            self.assertIn("/example/", payload["context_path"])
            self.assertEqual(payload["mode"], "scheduled")

    def test_curate_local_cli_flag_enables_llm_debug_capture(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config_path = temp_root / "career-agent.test.yaml"
            config_path.write_text("", encoding="utf-8")

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
            ), patch("career_agent.cli_curator.run_local_curator", return_value={"ok": True}) as run_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "curate-local",
                        "--date",
                        "2026-04-06",
                        "--mode",
                        "manual",
                        "--url",
                        "https://example.com/careers",
                        "--llm-debug-capture",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = run_mock.call_args.args[0]
            self.assertTrue(call_config["curator_llm"]["debug_capture_enabled"])

    def test_benchmark_cli_flags_enable_llm_debug_capture(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config_path = temp_root / "career-agent.test.yaml"
            config_path.write_text("", encoding="utf-8")

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
                "career_agent.cli_curator.benchmark_curator_step_caps",
                return_value={"summary_path": temp_root / "logs" / "bench.json", "recommended_step_cap": 1},
            ) as benchmark_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "benchmark-curator-steps",
                        "--date",
                        "2026-04-06",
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
                        "--llm-debug-capture",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = benchmark_mock.call_args.args[0]
            self.assertTrue(call_config["curator_llm"]["debug_capture_enabled"])

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
                "career_agent.cli_curator.benchmark_curator_search_step_caps",
                return_value={"summary_path": temp_root / "logs" / "search-bench.json", "recommended_step_cap": 1},
            ) as search_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "benchmark-curator-search-steps",
                        "--date",
                        "2026-04-06",
                        "--target",
                        "linkedin_search=https://example.com/linkedin-search",
                        "--llm-debug-capture",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = search_mock.call_args.args[0]
            self.assertTrue(call_config["curator_llm"]["debug_capture_enabled"])

    def test_curate_local_cli_flag_enables_final_snapshot_debug(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config_path = temp_root / "career-agent.test.yaml"
            config_path.write_text("", encoding="utf-8")

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
            ), patch("career_agent.cli_curator.run_local_curator", return_value={"ok": True}) as run_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "curate-local",
                        "--date",
                        "2026-04-06",
                        "--mode",
                        "manual",
                        "--url",
                        "https://example.com/careers",
                        "--final-snapshot-debug",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = run_mock.call_args.args[0]
            self.assertTrue(call_config["curator"]["final_snapshot_debug_enabled"])

    def test_curate_local_cli_flags_enable_final_evidence_debug_and_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config_path = temp_root / "career-agent.test.yaml"
            config_path.write_text("", encoding="utf-8")

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
            ), patch("career_agent.cli_curator.run_local_curator", return_value={"ok": True}) as run_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "curate-local",
                        "--date",
                        "2026-04-06",
                        "--mode",
                        "manual",
                        "--url",
                        "https://example.com/careers",
                        "--final-evidence-confirmation",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = run_mock.call_args.args[0]
            self.assertTrue(call_config["curator"]["final_evidence_debug_enabled"])
            self.assertTrue(call_config["curator"]["final_evidence_confirmation_enabled"])

    def test_benchmark_cli_flags_enable_final_snapshot_debug(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config_path = temp_root / "career-agent.test.yaml"
            config_path.write_text("", encoding="utf-8")

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
                "career_agent.cli_curator.benchmark_curator_step_caps",
                return_value={"summary_path": temp_root / "logs" / "bench.json", "recommended_step_cap": 1},
            ) as benchmark_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "benchmark-curator-steps",
                        "--date",
                        "2026-04-06",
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
                        "--final-snapshot-debug",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = benchmark_mock.call_args.args[0]
            self.assertTrue(call_config["curator"]["final_snapshot_debug_enabled"])

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
                "career_agent.cli_curator.benchmark_curator_search_step_caps",
                return_value={"summary_path": temp_root / "logs" / "search-bench.json", "recommended_step_cap": 1},
            ) as search_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "benchmark-curator-search-steps",
                        "--date",
                        "2026-04-06",
                        "--target",
                        "linkedin_search=https://example.com/linkedin-search",
                        "--final-snapshot-debug",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = search_mock.call_args.args[0]
            self.assertTrue(call_config["curator"]["final_snapshot_debug_enabled"])

    def test_benchmark_cli_flags_enable_final_evidence_debug_and_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config_path = temp_root / "career-agent.test.yaml"
            config_path.write_text("", encoding="utf-8")

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
                "career_agent.cli_curator.benchmark_curator_step_caps",
                return_value={"summary_path": temp_root / "logs" / "bench.json", "recommended_step_cap": 1},
            ) as benchmark_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "benchmark-curator-steps",
                        "--date",
                        "2026-04-06",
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
                        "--final-evidence-debug",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = benchmark_mock.call_args.args[0]
            self.assertTrue(call_config["curator"]["final_evidence_debug_enabled"])
            self.assertFalse(call_config["curator"]["final_evidence_confirmation_enabled"])

            with patch("career_agent.cli.load_config", return_value=config), patch(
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
                "career_agent.cli_curator.benchmark_curator_search_step_caps",
                return_value={"summary_path": temp_root / "logs" / "search-bench.json", "recommended_step_cap": 1},
            ) as search_mock:
                rc = main(
                    [
                        "--config",
                        str(config_path),
                        "benchmark-curator-search-steps",
                        "--date",
                        "2026-04-06",
                        "--target",
                        "linkedin_search=https://example.com/linkedin-search",
                        "--final-evidence-confirmation",
                    ]
                )

            self.assertEqual(rc, 0)
            call_config = search_mock.call_args.args[0]
            self.assertTrue(call_config["curator"]["final_evidence_debug_enabled"])
            self.assertTrue(call_config["curator"]["final_evidence_confirmation_enabled"])

    def test_execute_discovery_action_rejects_disallowed_target(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT), run_date="2026-04-03")

        class FakePage:
            def click_first_visible(self, selectors, timeout_ms):
                raise AssertionError("click should not be attempted for disallowed targets")

        result = backend._execute_discovery_action(
            FakePage(),
            DiscoveryNavigationDecision(action="click_category_link", target="Applicant Privacy Notice", reason="test"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(result["outcome"], "invalid")

    def test_board_entry_candidates_reject_skip_to_main_content_before_scoring(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT), run_date="2026-04-03")
        metrics = _empty_metrics()

        class FakePage:
            def current_url(self) -> str:
                return "https://example.com/careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "Skip to main content",
                                    "href": "#main-content",
                                    "nav_like": False,
                                    "career_context": True,
                                },
                                {
                                    "kind": "link",
                                    "text": "Product",
                                    "href": "https://example.com/careers/disciplines/product",
                                    "nav_like": False,
                                    "career_context": True,
                                },
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

        candidates = backend._board_entry_candidates(
            FakePage(),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=metrics,
        )

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["text"], "Product")

    def test_process_packet_with_fallback_marks_mcp_cooldown_bypass(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT), run_date="2026-04-03")
        backend._mcp_cooldown_packets_remaining = 1
        packet = {"packet_id": "packet-1", "packet_type": "career_page", "target_url": "https://jobs.lever.co/example/role-1"}

        class FakeRuntime:
            def close(self):
                return None

        with patch.object(backend, "_get_cached_runtime", return_value=FakeRuntime()), patch.object(
            backend,
            "_load_browser_runtime",
            return_value=FakeRuntime(),
        ), patch.object(
            backend,
            "process_packet",
            return_value={"status": "completed", "captures": [], "metrics": {}},
        ):
            result = backend._process_packet_with_fallback(packet, {})

        self.assertTrue(result["metrics"]["mcp_cooldown_bypassed_primary"])
        self.assertEqual(result["metrics"]["browser_backend_primary"], "browserless_v2")
        self.assertEqual(backend._mcp_cooldown_packets_remaining, 0)

    def test_process_packet_with_fallback_retries_mcp_contention_then_promotes_browserless(self) -> None:
        config = load_config(REPO_ROOT)
        config["browser"]["browserless_fallback_enabled"] = True
        backend = LocalCuratorBackend(config, run_date="2026-04-03")
        packet = {"packet_id": "packet-2", "packet_type": "career_page", "target_url": "https://jobs.lever.co/example/role-2"}
        contention_calls = {"playwright_mcp": 0}

        class FakeRuntime:
            def close(self):
                return None

            def reboot(self):
                return None

        def fake_process_packet(runtime, packet, *, backend_name="", **kwargs):
            if backend_name == "playwright_mcp":
                contention_calls["playwright_mcp"] += 1
                raise BrowserBackendError("Browser is already in use")
            return {"status": "completed", "captures": [], "metrics": {}}

        with patch.object(backend, "_get_cached_runtime", return_value=FakeRuntime()), patch.object(
            backend,
            "_load_browser_runtime",
            return_value=FakeRuntime(),
        ), patch.object(backend, "process_packet", side_effect=fake_process_packet):
            result = backend._process_packet_with_fallback(packet, {})

        self.assertEqual(contention_calls["playwright_mcp"], 2)
        self.assertTrue(result["metrics"]["mcp_contention_retry_attempted"])
        self.assertEqual(result["metrics"]["mcp_contention_retry_count"], 1)
        self.assertTrue(result["metrics"]["mcp_cooldown_started"])
        self.assertTrue(result["metrics"]["browserless_promoted_early"])
        self.assertEqual(result["metrics"]["browser_backend_final"], "browserless_v2")
        self.assertEqual(backend._mcp_cooldown_packets_remaining, 2)

    def test_process_packet_with_fallback_quarantines_browserless_after_two_closed_runtime_failures(self) -> None:
        config = load_config(REPO_ROOT)
        config["browser"]["browserless_fallback_enabled"] = True
        backend = LocalCuratorBackend(config, run_date="2026-04-03")
        packet = {"packet_id": "packet-browserless-quarantine", "packet_type": "career_page", "target_url": "https://example.com/careers"}
        browserless_calls = 0

        class FakeRuntime:
            def close(self):
                return None

            def reboot(self):
                return None

        def fake_process_packet(runtime, packet, *, backend_name="", **kwargs):
            nonlocal browserless_calls
            if backend_name == "browserless_v2":
                browserless_calls += 1
                raise BrowserBackendError("Target page, context or browser has been closed")
            return {"status": "completed", "captures": [], "metrics": {}}

        with patch.object(backend, "_get_cached_runtime", return_value=FakeRuntime()), patch.object(
            backend,
            "_load_browser_runtime",
            return_value=FakeRuntime(),
        ), patch.object(backend, "process_packet", side_effect=fake_process_packet):
            result = backend._process_packet_with_fallback(packet, {})

        self.assertEqual(browserless_calls, 2)
        self.assertEqual(result["metrics"]["browserless_runtime_unhealthy_count"], 2)
        self.assertEqual(result["metrics"]["browser_backend_final"], "playwright_mcp")

    def test_process_packet_with_fallback_exhausts_runtimes_after_dual_quarantine(self) -> None:
        config = load_config(REPO_ROOT)
        config["browser"]["browserless_fallback_enabled"] = True
        backend = LocalCuratorBackend(config, run_date="2026-04-03")
        packet = {"packet_id": "packet-runtime-collapse", "packet_type": "career_page", "target_url": "https://example.com/careers"}

        class FakeRuntime:
            def close(self):
                return None

            def reboot(self):
                return None

        def fake_process_packet(runtime, packet, *, backend_name="", **kwargs):
            if backend_name == "browserless_v2":
                raise BrowserBackendError("Target page, context or browser has been closed")
            raise BrowserBackendError("Browser is already in use")

        with patch.object(backend, "_get_cached_runtime", return_value=FakeRuntime()), patch.object(
            backend,
            "_load_browser_runtime",
            return_value=FakeRuntime(),
        ), patch.object(backend, "process_packet", side_effect=fake_process_packet):
            result = backend._process_packet_with_fallback(packet, {})

        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "browser_runtime_exhausted")
        self.assertEqual(result["metrics"]["browserless_runtime_unhealthy_count"], 2)
        self.assertEqual(result["metrics"]["playwright_mcp_runtime_unhealthy_count"], 2)

    def test_run_with_external_curator_mode_pauses_after_preparing_context(self) -> None:
        config = load_config(REPO_ROOT)

        with patch("career_agent.cli.cmd_prepare_curator_run") as prepare_mock, patch(
            "career_agent.cli.cmd_compile"
        ) as compile_mock:
            rc = main(
                [
                    "run",
                    "--date",
                    "2026-04-03",
                    "--start-step",
                    "curate",
                    "--curator-mode",
                    "external",
                    "--sources",
                    "linkedin",
                ]
            )

        self.assertEqual(rc, 0)
        self.assertTrue(prepare_mock.called)
        self.assertFalse(compile_mock.called)

    def test_run_with_local_curator_mode_invokes_local_path_before_pipeline(self) -> None:
        with patch("career_agent.cli.cmd_curate_local") as local_mock, patch(
            "career_agent.cli.cmd_compile"
        ) as compile_mock, patch("career_agent.cli.cmd_filter") as filter_mock, patch(
            "career_agent.cli.cmd_strategize"
        ) as strategize_mock, patch("career_agent.cli.cmd_render_report") as render_mock:
            rc = main(
                [
                    "run",
                    "--date",
                    "2026-04-03",
                    "--start-step",
                    "curate",
                    "--curator-mode",
                    "local",
                    "--mode",
                    "automated",
                ]
            )

        self.assertEqual(rc, 0)
        self.assertTrue(local_mock.called)
        self.assertTrue(compile_mock.called)
        self.assertTrue(filter_mock.called)
        self.assertTrue(strategize_mock.called)
        self.assertTrue(render_mock.called)

    def test_local_curator_backend_processes_manual_packet_through_browser_runtime(self) -> None:
        long_description = (
            "About the role Responsibilities Build product strategy and own roadmap. "
            "Requirements 7+ years in product, experimentation, and stakeholder alignment. "
        ) * 20

        class FakePage:
            def __init__(self) -> None:
                self.url = ""
                self.page_title = "Senior Product Manager - Example Company Careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return self.page_title

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_description

            def extract_text_candidates(self, selectors):
                return [{"selector": "main article", "text": long_description}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first or "org-name" in first:
                    return "Example Company"
                return "Toronto, ON"

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Senior Product Manager\nExample Company\nToronto, ON"
                if "section_heading" in code or "headingPatterns" in code:
                    return json.dumps([{"selector": "section_heading:job description", "text": long_description}])
                return ""

        class FakeRuntime:
            def new_page(self):
                return FakePage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 3
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-1",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/1",
                    "priority": True,
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()):
            results = backend.run_context(context)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], "completed")
        self.assertEqual(results[0]["captures"][0]["title"], "Senior Product Manager")
        self.assertEqual(results[0]["captures"][0]["company"], "Example Company")
        self.assertEqual(results[0]["captures"][0]["raw_description_source"], "browser_dom")
        self.assertEqual(results[0]["metrics"]["llm_input_tokens"], 0)
        self.assertEqual(results[0]["metrics"]["llm_output_tokens"], 0)
        self.assertEqual(results[0]["metrics"]["deterministic_failure_reasons"], [])

    def test_linkedin_manual_packet_blocks_when_session_missing(self) -> None:
        class FakeLinkedInPage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "LinkedIn Jobs"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Sign in to see more jobs"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "sign in to continue"

            def run_code_text(self, code: str) -> str:
                if "hasLoginForm" in code and "hasAccountSignal" in code:
                    return json.dumps(
                        {
                            "currentUrl": self.url,
                            "pageTitle": "LinkedIn Jobs",
                            "hasLoginForm": True,
                            "hasAuthWallClass": False,
                            "hasBlockingDialog": False,
                            "hasAccountSignal": False,
                            "signInTextPresent": True,
                            "joinNowTextPresent": False,
                            "bodySnippet": "sign in",
                        }
                    )
                return ""

        class FakeRuntime:
            def new_page(self):
                return FakeLinkedInPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 3
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-linkedin",
                    "packet_type": "manual_url",
                    "target_url": "https://www.linkedin.com/jobs/view/1",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "blocked")
        self.assertEqual(results[0]["reason"], "linkedin_session_missing")
        self.assertTrue(results[0]["metrics"]["auth_required"])
        self.assertFalse(results[0]["metrics"]["auth_detected"])
        self.assertTrue(results[0]["metrics"]["auth_blocked"])

    def test_linkedin_manual_detail_packet_skips_planner_when_extractable(self) -> None:
        long_description = (
            "About the role Responsibilities Build platform capabilities and improve hiring workflows. "
            "Qualifications 8+ years of software engineering experience across distributed systems. "
            "Apply now to learn more about the requisition and team. "
        ) * 15

        class FakeLinkedInDetailPage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Staff Software Engineer - Applications | LinkedIn | LinkedIn"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_description + " Mountain View, CA "

            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": long_description}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Staff Software Engineer - Applications"
                if "company" in first or "org-name" in first:
                    return "Example Company"
                if "location" in first:
                    return "Mountain View, CA"
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "LinkedIn Staff Software Engineer Applications Mountain View, CA"

            def run_code_text(self, code: str) -> str:
                if "hasLoginForm" in code and "hasAccountSignal" in code:
                    return json.dumps(
                        {
                            "currentUrl": self.url,
                            "pageTitle": self.title(),
                            "hasLoginForm": False,
                            "hasAuthWallClass": False,
                            "hasBlockingDialog": False,
                            "hasAccountSignal": True,
                            "signInTextPresent": False,
                            "joinNowTextPresent": False,
                            "bodySnippet": "authenticated linkedin job detail",
                        }
                    )
                if "headingPatterns" in code:
                    return "[]"
                if "return lines.join" in code:
                    return "Staff Software Engineer - Applications\nExample Company\nMountain View, CA"
                return ""

        class FakeRuntime:
            def new_page(self):
                return FakeLinkedInDetailPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-linkedin-detail",
                    "packet_type": "manual_url",
                    "target_url": "https://www.linkedin.com/jobs/view/staff-software-engineer-applications-at-linkedin-4361321748/",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata"
        ) as llm_mock:
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertEqual(results[0]["captures"][0]["company"], "Example Company")
        self.assertFalse(results[0]["metrics"]["planner_invoked"])
        self.assertNotIn("platform_requires_planner", results[0]["metrics"]["deterministic_failure_reasons"])
        llm_mock.assert_not_called()

    def test_packets_route_by_split_browser_policy(self) -> None:
        config = load_config(REPO_ROOT)
        config["browser"]["browserless_ws_url_base"] = "wss://browserless.example.com/playwright/chromium"
        backend = LocalCuratorBackend(config)

        self.assertEqual(
            backend._primary_backend_for_packet(
                {"packet_type": "linkedin_query", "target_url": "https://www.linkedin.com/jobs/search/?keywords=software"}
            ),
            "browserless_v2",
        )

    def test_primary_backend_strips_backticks_from_target_url(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        self.assertEqual(
            backend._primary_backend_for_packet(
                {"packet_type": "manual_url", "target_url": "`https://www.linkedin.com/jobs/view/1`"}
            ),
            "browserless_v2",
        )
        self.assertEqual(
            backend._primary_backend_for_packet(
                {"packet_type": "manual_url", "target_url": "https://jobs.lever.co/example/1"}
            ),
            "playwright_mcp",
        )
        self.assertEqual(
            backend._primary_backend_for_packet(
                {"packet_type": "career_page", "target_url": "https://jobs.lever.co/example"}
            ),
            "browserless_v2",
        )

    def test_primary_backend_keeps_mcp_for_career_page_detail_url(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        self.assertEqual(
            backend._primary_backend_for_packet(
                {"packet_type": "career_page", "target_url": "https://jobs.lever.co/example/senior-product-manager"}
            ),
            "playwright_mcp",
        )

    def test_run_local_curator_aggregates_metrics_without_touching_payload_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)

            packet_results = [
                {
                    "packet_id": "manual-1",
                    "status": "completed",
                    "captures": [
                        {
                            "source": "Example",
                            "title": "Role",
                            "company": "Example Company",
                            "location": "Toronto, ON",
                            "job_url": "https://example.com/jobs/1",
                            "raw_description": "Responsibilities build things." * 100,
                            "raw_description_source": "browser_dom",
                            "raw_description_capture_notes": "dom_capture",
                        }
                    ],
                    "metrics": {
                        "planner_invoked": True,
                        "planner_steps": 2,
                        "action_count": 2,
                        "llm_input_tokens": 123,
                        "llm_output_tokens": 45,
                        "llm_prompt_eval_duration": 11,
                        "llm_eval_duration": 12,
                        "llm_load_duration": 13,
                        "llm_total_duration": 14,
                        "wall_seconds": 1.5,
                        "peak_memory_mb": 64.0,
                        "browser_backend_primary": "playwright_mcp",
                        "browser_backend_final": "playwright_mcp",
                        "browser_backend_fallback_used": False,
                        "browser_backend_fallback_attempts": 0,
                        "search_recovery_used": False,
                        "search_recovery_attempts": 0,
                        "search_recovery_queries": [],
                        "search_recovery_success": False,
                        "bot_detection_detected": False,
                        "bot_detection_reason": "",
                        "bot_detection_signals": [],
                    },
                }
            ]

            with patch("career_agent.local_curator._ensure_context", return_value=(temp_root / "ctx.json", {"source_packets": [{}]})), patch(
                "career_agent.local_curator.LocalCuratorBackend.run_context",
                return_value=packet_results,
            ), patch("career_agent.local_curator.prepare_persist_result", return_value={"status": "written"}), patch(
                "career_agent.local_curator.finalize_curator_run"
            ):
                from career_agent.local_curator import run_local_curator

                payload = run_local_curator(
                    config,
                    "2026-04-03",
                    mode="manual",
                    sources="all",
                    timeframe="day",
                    url="https://example.com/jobs/1",
                )

        self.assertEqual(payload["records_written"], 1)
        self.assertEqual(payload["metrics"]["llm_input_tokens"], 123)
        self.assertEqual(payload["metrics"]["llm_output_tokens"], 45)
        self.assertEqual(payload["metrics"]["planner_packet_count"], 1)
        self.assertEqual(payload["metrics"]["browser_backend_primary"], "playwright_mcp")

    def test_navigation_planner_can_recover_description_candidate(self) -> None:
        long_description = ("Responsibilities build platform strategy and deliver roadmap. " * 40).strip()

        class PlannerPage:
            def __init__(self) -> None:
                self.url = "https://example.com/jobs/2"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Senior Product Manager - Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Short summary"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                if selector == "main":
                    return long_description
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "page snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Senior Product Manager\nExample Company\nToronto, ON"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return PlannerPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 3
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-2",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/2",
                }
            ]
        }

        planner_response = {
            "text": json.dumps(
                {
                    "action": "extract",
                    "target": "main",
                    "reason": "main contains the full description",
                    "expected_outcome": "extract the JD",
                    "done": True,
                    "confidence": 0.9,
                }
            ),
            "metadata": {"prompt_eval_count": 12, "eval_count": 4},
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=planner_response,
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertEqual(results[0]["captures"][0]["company"], "Example")
        self.assertEqual(results[0]["captures"][0]["location"], "Toronto, ON")
        self.assertTrue(results[0]["metrics"]["planner_attempted"])
        self.assertTrue(results[0]["metrics"]["planner_invoked"])
        self.assertEqual(results[0]["metrics"]["llm_input_tokens"], 12)
        self.assertEqual(results[0]["metrics"]["llm_output_tokens"], 4)

    def test_navigation_planner_reports_invalid_json_failure_reason(self) -> None:
        class PlannerPage:
            def navigate(self, url: str) -> None:
                return None

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return "https://example.com/jobs/invalid-json"

            def title(self) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Responsibilities build the roadmap. " * 60

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                if "h1" in list(selectors)[0]:
                    return "Example Careers"
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Example Careers"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return PlannerPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 2
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-invalid-json",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/invalid-json",
                }
            ]
        }

        planner_response = {"text": "not json", "metadata": {"prompt_eval_count": 3, "eval_count": 1}}

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=planner_response,
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "blocked")
        self.assertTrue(results[0]["metrics"]["planner_attempted"])
        self.assertTrue(results[0]["metrics"]["planner_invoked"])
        self.assertEqual(results[0]["metrics"]["planner_stop_reason"], "planner_invalid_json")
        self.assertEqual(results[0]["metrics"]["planner_failure_reason"], "planner_invalid_json")

    def test_navigation_planner_records_specific_backend_error_reason(self) -> None:
        class PlannerPage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Responsibilities build the roadmap. " * 60

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                if "h1" in list(selectors)[0]:
                    return "Example Careers"
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Example Careers"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return PlannerPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 2
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-backend-error",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/backend-error",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            side_effect=RuntimeError("connection refused"),
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "blocked")
        self.assertTrue(results[0]["metrics"]["planner_attempted"])
        self.assertFalse(results[0]["metrics"]["planner_invoked"])
        self.assertEqual(results[0]["metrics"]["planner_stop_reason"], "planner_backend_error:RuntimeError:connection refused")
        self.assertEqual(results[0]["metrics"]["planner_failure_reason"], "planner_backend_error:RuntimeError:connection refused")

    def test_discovery_planner_records_specific_backend_error_reason(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        context = DiscoveryNavigationContext(
            packet_id="discovery-backend-error",
            packet_type="career_page",
            target_url="https://example.com/careers",
            current_url="https://example.com/careers/jobs",
            page_title="Example Jobs",
            snapshot_text="Example jobs board",
            surface_belief="board_page",
            routed_surface_state="generic_routed_results_state",
        )

        with patch.object(LocalCuratorBackend, "_planner_llm_context_images", return_value=[]), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            side_effect=RuntimeError("connection refused"),
        ):
            decision = backend._plan_discovery_navigation_with_llm(context, metrics)

        self.assertIsNone(decision)
        self.assertTrue(metrics["discovery_planner_attempted"])
        self.assertFalse(metrics["discovery_planner_invoked"])
        self.assertEqual(
            metrics["discovery_planner_stop_reason_detail"],
            "discovery_planner_backend_error:RuntimeError:connection refused",
        )

    def test_discovery_planner_backend_error_writes_debug_row_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config["curator_llm"]["debug_capture_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06", trace_label="debug-discovery")
            metrics = _empty_metrics()
            context = DiscoveryNavigationContext(
                packet_id="discovery-debug",
                packet_type="career_page",
                target_url="https://example.com/careers",
                current_url="https://example.com/careers/jobs",
                page_title="Example Jobs",
                snapshot_text="Example jobs board",
                surface_belief="board_page",
                routed_surface_state="generic_routed_results_state",
            )

            with patch.object(LocalCuratorBackend, "_planner_llm_context_images", return_value=[]), patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                side_effect=RuntimeError("connection refused"),
            ):
                decision = backend._plan_discovery_navigation_with_llm(context, metrics)

            self.assertIsNone(decision)
            self.assertTrue(metrics["llm_debug_capture_recorded"])
            record = json.loads(Path(metrics["llm_debug_capture_path"]).read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(record["stage"], "discovery_planner")
            self.assertEqual(record["packet_id"], "discovery-debug")
            self.assertEqual(record["failure_reason"], "discovery_planner_backend_error:RuntimeError:connection refused")

    def test_planner_backend_error_writes_debug_row_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config["curator_llm"]["debug_capture_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06", trace_label="debug-planner")
            metrics = _empty_metrics()
            context = NavigationContext(
                packet_id="planner-debug",
                packet_type="manual_url",
                target_url="https://example.com/jobs/1",
                current_url="https://example.com/jobs/1",
                page_title="Senior Product Manager",
                snapshot_text="Senior Product Manager Responsibilities Qualifications Apply now",
                header_text="Senior Product Manager",
                body_excerpt="Responsibilities Qualifications Apply now",
                known_title="Senior Product Manager",
                known_company="Example",
                known_location="Toronto, ON",
                description_selector="main",
                surface_belief="detail_page",
            )

            with patch.object(LocalCuratorBackend, "_planner_llm_context_images", return_value=[]), patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                side_effect=RuntimeError("connection refused"),
            ):
                decision = backend._plan_navigation(context, metrics)

            self.assertIsNone(decision.decision)
            self.assertEqual(decision.failure_reason, "planner_backend_error:RuntimeError:connection refused")
            self.assertTrue(metrics["llm_debug_capture_recorded"])
            record = json.loads(Path(metrics["llm_debug_capture_path"]).read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(record["stage"], "planner")
            self.assertEqual(record["packet_id"], "planner-debug")
            self.assertEqual(record["failure_reason"], "planner_backend_error:RuntimeError:connection refused")

    def test_curator_llm_debug_capture_sanitizes_and_truncates_failure_payloads(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config["curator_llm"]["debug_capture_enabled"] = True
            config["curator_llm"]["debug_capture_max_chars"] = 80
            backend = LocalCuratorBackend(config, run_date="2026-04-06", trace_label="debug-test")
            metrics = _empty_metrics()

            path = backend._record_curator_llm_debug_capture(
                stage="planner",
                runtime=backend.curator_llm,
                system_prompt="Authorization: Bearer secret-token " + ("x" * 120),
                user_message='{"cookie":"session=abcd","api_key":"shh"}',
                failure_reason="planner_backend_error:RuntimeError:timeout",
                metrics=metrics,
                packet_id="packet-1",
                packet_type="career_page",
                target_url="https://example.com/careers",
                current_url="https://example.com/careers",
                response_text='{"data_base64":"AAAA","token":"response-secret"}',
                images=[
                    {
                        "capture_role": "current",
                        "mime_type": "image/jpeg",
                        "byte_count": 1234,
                        "data_base64": "Zm9vYmFy",
                    }
                ],
            )

            self.assertIsNotNone(path)
            assert path is not None
            record = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(record["stage"], "planner")
            self.assertIn("[REDACTED]", record["system_prompt"])
            self.assertIn("[REDACTED]", record["user_message"])
            self.assertNotIn("session=abcd", record["user_message"])
            self.assertNotIn("response-secret", record["response_text"])
            self.assertNotIn("Zm9vYmFy", json.dumps(record))
            self.assertEqual(record["visual_snapshot_count"], 1)
            self.assertEqual(record["visual_snapshot_byte_counts"], [1234])
            self.assertTrue(metrics["llm_debug_capture_enabled"])
            self.assertTrue(metrics["llm_debug_capture_recorded"])
            self.assertEqual(metrics["llm_debug_capture_path"], str(path))

    def test_curator_llm_debug_capture_does_not_record_successes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config["curator_llm"]["debug_capture_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06", trace_label="debug-success")
            metrics = _empty_metrics()

            with patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                return_value={"text": "{\"action\": \"stop\"}", "metadata": {}},
            ):
                response = backend._invoke_curator_llm_with_debug(
                    stage="planner",
                    runtime=backend.curator_llm,
                    system_prompt="Return JSON only.",
                    user_message="{}",
                    metrics=metrics,
                    failure_reason_prefix="planner_backend_error",
                    packet_id="packet-success",
                    packet_type="career_page",
                    target_url="https://example.com/careers",
                    current_url="https://example.com/careers",
                )

            self.assertEqual(response["text"], "{\"action\": \"stop\"}")
            self.assertTrue(metrics["llm_debug_capture_enabled"])
            self.assertFalse(metrics["llm_debug_capture_recorded"])
            self.assertTrue(metrics["llm_debug_capture_path"].endswith("2026-04-06_curator_llm_debug_debug-success.jsonl"))
            self.assertFalse(Path(metrics["llm_debug_capture_path"]).exists())

    def test_backend_fallback_retries_on_alternate_runtime(self) -> None:
        long_description = ("Responsibilities build resilient distributed systems. " * 40).strip()

        class GoodPage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Senior Software Engineer - Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_description

            def extract_text_candidates(self, selectors):
                return [{"selector": "main article", "text": long_description}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Software Engineer"
                if "company" in first or "org-name" in first:
                    return "Example Company"
                return "Toronto, ON"

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Senior Software Engineer\nExample Company\nToronto, ON"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class GoodRuntime:
            def new_page(self):
                return GoodPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-fallback",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/1",
                }
            ]
        }

        def fake_load(backend_name: str):
            if backend_name == "playwright_mcp":
                raise BrowserBackendError("mcp unavailable")
            return GoodRuntime()

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", side_effect=fake_load):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertTrue(results[0]["metrics"]["browser_backend_fallback_used"])
        self.assertEqual(results[0]["metrics"]["browser_backend_primary"], "playwright_mcp")
        self.assertEqual(results[0]["metrics"]["browser_backend_final"], "browserless_v2")
        self.assertEqual(results[0]["metrics"]["browser_backend_fallback_attempts"], 1)

    def test_process_packet_falls_back_when_career_page_prepare_surface_times_out_on_mcp(self) -> None:
        class BasePage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return ""

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "snapshot"

            def run_code_text(self, code: str) -> str:
                return ""

            def html_text(self) -> str:
                return ""

            def frame_urls(self) -> list[str]:
                return []

        class Runtime:
            def new_page(self):
                return BasePage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "career-prepare-timeout",
                    "packet_type": "career_page",
                    "target_url": "https://jobs.lever.co/example/prepare-timeout",
                }
            ]
        }

        def fake_prepare(page, packet, *, metrics, backend_name, detail_runtime, detail_backend_name):
            if backend_name == "playwright_mcp":
                time.sleep(0.05)
                return None
            return {
                "packet_id": packet.get("packet_id"),
                "packet_type": packet.get("packet_type"),
                "target_url": packet.get("target_url"),
                "status": "completed",
                "captures": [],
                "metrics": metrics,
            }

        def fake_load_runtime(backend_name):
            return Runtime()

        with patch("career_agent.local_curator.MCP_CAREER_PAGE_PREP_STAGE_TIMEOUT_SECONDS", 0.01), patch.object(
            LocalCuratorBackend, "_prepare_career_page_surface", side_effect=fake_prepare
        ), patch.object(LocalCuratorBackend, "_load_browser_runtime", side_effect=fake_load_runtime):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertTrue(results[0]["metrics"]["browser_backend_fallback_used"])
        self.assertEqual(results[0]["metrics"]["browser_backend_final"], "browserless_v2")

    def test_process_packet_falls_back_when_career_page_extract_times_out_on_mcp(self) -> None:
        long_description = ("Responsibilities build resilient distributed systems. " * 40).strip()

        class BasePage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_description

            def extract_text_candidates(self, selectors):
                return [{"selector": "main article", "text": long_description}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first or "org-name" in first:
                    return "Example Company"
                return "Toronto, ON"

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "snapshot"

            def run_code_text(self, code: str) -> str:
                if "headingPatterns" in code:
                    return "[]"
                if "return lines.join" in code:
                    return "Senior Product Manager\nExample Company\nToronto, ON"
                return ""

            def html_text(self) -> str:
                return ""

            def frame_urls(self) -> list[str]:
                return []

        class Runtime:
            def new_page(self):
                return BasePage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "career-extract-timeout",
                    "packet_type": "career_page",
                    "target_url": "https://jobs.lever.co/example/extract-timeout",
                }
            ]
        }

        original_extract = LocalCuratorBackend._extract_from_current_page

        def fake_extract(self, page, packet, *, metrics, backend_name, fallback_retry):
            if backend_name == "playwright_mcp":
                time.sleep(0.05)
            return original_extract(self, page, packet, metrics=metrics, backend_name=backend_name, fallback_retry=fallback_retry)

        def fake_prepare(page, packet, *, metrics, backend_name, detail_runtime, detail_backend_name):
            if backend_name == "browserless_v2":
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet.get("packet_type"),
                    "target_url": packet.get("target_url"),
                    "status": "completed",
                    "captures": [{"title": "Recovered Role"}],
                    "metrics": metrics,
                }
            return None

        with patch("career_agent.local_curator.MCP_CAREER_PAGE_EXTRACT_STAGE_TIMEOUT_SECONDS", 0.01), patch.object(
            LocalCuratorBackend, "_prepare_career_page_surface", side_effect=fake_prepare
        ), patch.object(LocalCuratorBackend, "_extract_from_current_page", new=fake_extract), patch.object(
            LocalCuratorBackend, "_load_browser_runtime", side_effect=lambda backend_name: Runtime()
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertTrue(results[0]["metrics"]["browser_backend_fallback_used"])
        self.assertEqual(results[0]["metrics"]["browser_backend_final"], "browserless_v2")

    def test_process_packet_stage_timeout_reboots_cached_mcp_runtime_and_reuses_it(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            backend = LocalCuratorBackend(config, run_date="2026-04-04")
            context = {
                "source_packets": [
                    {
                        "packet_id": "career-stage-timeout-evict",
                        "packet_type": "career_page",
                        "target_url": "https://jobs.lever.co/example/stage-timeout-evict",
                    },
                    {
                        "packet_id": "career-stage-timeout-reuse",
                        "packet_type": "career_page",
                        "target_url": "https://jobs.lever.co/example/stage-timeout-reuse",
                    }
                ]
            }

            class BasePage:
                def __init__(self) -> None:
                    self.url = ""

                def navigate(self, url: str) -> None:
                    self.url = url

                def close(self) -> None:
                    return None

                def current_url(self) -> str:
                    return self.url

                def title(self) -> str:
                    return "Example Careers"

                def wait_for_timeout(self, timeout_ms: int) -> None:
                    return None

                def collect_links(self) -> list[dict]:
                    return []

                def click_first_visible(self, selectors, timeout_ms: int):
                    return None

                def body_text(self) -> str:
                    return ""

                def extract_text_candidates(self, selectors):
                    return []

                def first_text(self, selectors, timeout_ms: int = 500):
                    return None

                def read_text(self, selector: str, timeout_ms: int = 750):
                    return None

                def snapshot_text(self, max_chars: int) -> str:
                    return "snapshot"

                def run_code_text(self, code: str) -> str:
                    return ""

                def html_text(self) -> str:
                    return ""

                def frame_urls(self) -> list[str]:
                    return []

            class FakeRuntime:
                def __init__(self, name: str) -> None:
                    self.name = name
                    self.close_calls = 0
                    self.reboot_calls = 0

                def new_page(self):
                    page = BasePage()
                    page.runtime = self
                    return page

                def reboot(self) -> None:
                    self.reboot_calls += 1

                def close(self) -> None:
                    self.close_calls += 1

            mcp_runtime = FakeRuntime("playwright_mcp")
            browserless_runtimes: list[FakeRuntime] = []

            def fake_load_runtime(backend_name: str):
                if backend_name == "playwright_mcp":
                    return mcp_runtime
                if backend_name == "browserless_v2":
                    runtime = FakeRuntime("browserless_v2")
                    browserless_runtimes.append(runtime)
                    return runtime
                raise RuntimeError(f"unexpected backend {backend_name}")

            def fake_prepare(page, packet, *, metrics, backend_name, detail_runtime, detail_backend_name):
                if backend_name == "playwright_mcp" and getattr(page, "runtime", None) is not None and page.runtime.reboot_calls == 0:
                    time.sleep(0.05)
                    backend._log_progress("late_timed_out_prepare", packet=packet, backend=backend_name)
                    return None
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet.get("packet_type"),
                    "target_url": packet.get("target_url"),
                    "status": "completed",
                    "captures": [{"title": "Recovered Role"}],
                    "metrics": metrics,
                }

            with patch("career_agent.local_curator.MCP_CAREER_PAGE_PREP_STAGE_TIMEOUT_SECONDS", 0.01), patch.object(
                LocalCuratorBackend, "_prepare_career_page_surface", side_effect=fake_prepare
            ), patch.object(LocalCuratorBackend, "_load_browser_runtime", side_effect=fake_load_runtime):
                results = backend.run_context(context)

            self.assertEqual(len(results), 2)
            self.assertEqual(results[0]["status"], "completed")
            self.assertFalse(results[0]["metrics"]["browser_backend_fallback_used"])
            self.assertEqual(results[0]["metrics"]["browser_backend_final"], "playwright_mcp")
            self.assertTrue(results[0]["metrics"]["mcp_contention_retry_attempted"])
            self.assertEqual(results[1]["status"], "completed")
            self.assertFalse(results[1]["metrics"]["browser_backend_fallback_used"])
            self.assertEqual(results[1]["metrics"]["browser_backend_final"], "playwright_mcp")
            self.assertEqual(mcp_runtime.reboot_calls, 2)
            self.assertEqual(len(browserless_runtimes), 0)

            log_path = backend._progress_log_path()
            self.assertIsNotNone(log_path)
            assert log_path is not None
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn(f"app_version={APP_VERSION}", log_text)
            self.assertIn(f"git_sha={_current_app_git_sha()}", log_text)
            self.assertIn("mcp_contention_retry reason=playwright_mcp_stage_timeout", log_text)
            self.assertIn("playwright_mcp_runtime_rebooted reason=stage_timeout", log_text)
            self.assertNotIn("late_timed_out_prepare", log_text)

    def test_navigation_planner_can_block_packet(self) -> None:
        class BlockedPage:
            def navigate(self, url: str) -> None:
                return None

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return "https://linkedin.com/jobs/view/1"

            def title(self) -> str:
                return "Sign in"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Sign in to continue"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "LinkedIn sign-in wall"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Sign in\nJoin now"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return BlockedPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 3
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-blocked",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/view/1",
                }
            ]
        }

        planner_response = {
            "text": json.dumps(
                {
                    "action": "mark_blocked",
                    "target": "",
                    "reason": "login wall",
                    "expected_outcome": "stop the packet",
                    "done": True,
                    "confidence": 0.98,
                }
            ),
            "metadata": {"prompt_eval_count": 9, "eval_count": 3},
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=planner_response,
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "blocked")
        self.assertEqual(results[0]["reason"], "login wall")
        self.assertEqual(results[0]["metrics"]["planner_stop_reason"], "blocked")

    def test_navigation_planner_can_retry_same_state_with_different_action(self) -> None:
        long_description = ("Responsibilities build platform strategy and deliver roadmap. " * 40).strip()

        class RetryPlannerPage:
            def __init__(self) -> None:
                self.url = "https://example.com/jobs/3"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Senior Product Manager - Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return "button.more"

            def body_text(self) -> str:
                return "Short summary"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                if selector == "main":
                    return long_description
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "page snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Senior Product Manager\nExample Company\nToronto, ON"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return RetryPlannerPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 3
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-3",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/3",
                }
            ]
        }

        planner_responses = [
            {
                "text": json.dumps(
                    {
                        "action": "click",
                        "target": "button.more",
                        "reason": "try expanding the role body",
                        "expected_outcome": "more description text becomes visible",
                        "done": False,
                        "confidence": 0.7,
                    }
                ),
                "metadata": {"prompt_eval_count": 10, "eval_count": 3},
            },
            {
                "text": json.dumps(
                    {
                        "action": "extract",
                        "target": "main",
                        "reason": "extract the full description directly",
                        "expected_outcome": "capture the JD from main",
                        "done": True,
                        "confidence": 0.9,
                    }
                ),
                "metadata": {"prompt_eval_count": 11, "eval_count": 4},
            },
        ]

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            side_effect=planner_responses,
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertEqual(results[0]["captures"][0]["company"], "Example")
        self.assertEqual(results[0]["metrics"]["planner_steps"], 2)
        self.assertEqual(results[0]["metrics"]["planner_stop_reason"], "done")
        self.assertEqual(results[0]["metrics"]["planner_stop_reason_detail"], "planner_done")
        self.assertEqual(results[0]["metrics"]["planner_action_rationale"], "extract the full description directly")
        self.assertEqual(results[0]["metrics"]["planner_surface_belief"], "detail_like")
        self.assertTrue(results[0]["metrics"]["planner_candidate_actions"])
        self.assertIn("context_build", results[0]["metrics"]["planner_phase_timings_ms"])
        self.assertIn("llm_invoke", results[0]["metrics"]["planner_phase_timings_ms"])
        self.assertEqual(len(results[0]["metrics"]["planner_llm_calls"]), 2)
        self.assertEqual(results[0]["metrics"]["planner_llm_calls"][0]["prompt_tokens"], 10)
        self.assertEqual(results[0]["metrics"]["planner_llm_calls"][1]["output_tokens"], 4)
        self.assertEqual(results[0]["metrics"]["planner_llm_calls"][0]["backend"], "ollama")
        self.assertEqual(results[0]["metrics"]["planner_llm_calls"][0]["model"], "your-local-curator-model")
        self.assertEqual(results[0]["metrics"]["planner_llm_calls"][0]["timeout_seconds"], 120)
        self.assertEqual(results[0]["metrics"]["planner_llm_calls"][0]["max_output_tokens"], 4096)
        self.assertEqual(results[0]["metrics"]["planner_llm_calls"][0]["temperature"], 0.1)
        self.assertEqual(results[0]["metrics"]["llm_input_tokens"], 21)
        self.assertEqual(results[0]["metrics"]["llm_output_tokens"], 7)

    def test_planner_navigation_uses_recovered_detail_url_in_capture(self) -> None:
        long_description = ("Responsibilities build platform strategy and deliver roadmap. " * 40).strip()

        class PlannerNavigatePage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                if self.url.endswith("/jobs/view/99"):
                    return "Senior Product Manager - Example Careers"
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                if self.url.endswith("/jobs/view/99"):
                    return long_description
                return "Careers landing page"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                if not self.url.endswith("/jobs/view/99"):
                    return None
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first or "org-name" in first:
                    return "Example Company"
                return "Toronto, ON"

            def read_text(self, selector: str, timeout_ms: int = 750):
                if selector == "main" and self.url.endswith("/jobs/view/99"):
                    return long_description
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return self.body_text()[:max_chars]

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    if self.url.endswith("/jobs/view/99"):
                        return "Senior Product Manager\nExample Company\nToronto, ON"
                    return "Example Careers"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return PlannerNavigatePage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["scraper"]["gemma_planner_max_steps"] = 3
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-canonical-url",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/search",
                }
            ]
        }

        planner_responses = [
            {
                "text": json.dumps(
                    {
                        "action": "navigate",
                        "target": "https://example.com/jobs/view/99",
                        "reason": "open the canonical detail page",
                        "expected_outcome": "the full job detail is available",
                        "done": False,
                        "confidence": 0.9,
                    }
                ),
                "metadata": {"prompt_eval_count": 8, "eval_count": 2},
            },
            {
                "text": json.dumps(
                    {
                        "action": "extract",
                        "target": "main",
                        "reason": "extract the full description",
                        "expected_outcome": "capture the JD from the detail page",
                        "done": True,
                        "confidence": 0.95,
                    }
                ),
                "metadata": {"prompt_eval_count": 9, "eval_count": 3},
            },
        ]

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            side_effect=planner_responses,
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertEqual(results[0]["captures"][0]["job_url"], "https://example.com/jobs/view/99")
        self.assertEqual(results[0]["captures"][0]["external_id"], "99")
        self.assertTrue(results[0]["metrics"]["planner_invoked"])

    def test_manual_url_without_recoverable_location_skips_planner(self) -> None:
        long_description = ("Responsibilities build product strategy and deliver roadmap. " * 40).strip()

        class NoLocationPage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Senior Product Manager - Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_description

            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": long_description}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first or "org-name" in first:
                    return "Example Company"
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Senior Product Manager\nExample Company"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return NoLocationPage()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-no-location",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/4",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()), patch(
            "career_agent.local_curator.invoke_backend_with_metadata"
        ) as llm_mock:
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertEqual(results[0]["captures"][0]["location"], "")
        self.assertFalse(results[0]["metrics"]["planner_invoked"])
        llm_mock.assert_not_called()

    def test_missing_recoverable_location_remains_a_planner_signal(self) -> None:
        from career_agent.local_curator import DescriptionCandidate

        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        reasons = backend._deterministic_failure_reasons(
            {"packet_type": "manual_url", "target_url": "https://example.com/jobs/5"},
            "https://example.com/jobs/5",
            DescriptionCandidate(selector="main", text="Role body " * 300, score=10, reason="length"),
            "Senior Product Manager",
            "Example Company",
            "",
            "This role is based in Toronto, ON and owns platform delivery.",
        )

        self.assertIn("missing_recoverable_location", reasons)
        self.assertNotIn("metadata_incomplete", reasons)

    def test_missing_recoverable_location_not_added_for_landing_page(self) -> None:
        from career_agent.local_curator import DescriptionCandidate

        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        reasons = backend._deterministic_failure_reasons(
            {"packet_type": "manual_url", "target_url": "https://example.com/careers"},
            "https://example.com/careers",
            DescriptionCandidate(selector="main", text="Join our teams across Toronto, ON and beyond. " * 40, score=10, reason="length"),
            "Example Careers",
            "Example Company",
            "",
            "Join our teams across Toronto, ON and beyond. Explore open opportunities.",
        )

        self.assertNotIn("missing_recoverable_location", reasons)

    def test_landing_page_capture_requires_detail_signals(self) -> None:
        long_marketing_copy = ("Responsibilities and benefits across our teams. Apply now to explore opportunities. " * 50).strip()

        class LandingPage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_marketing_copy

            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": long_marketing_copy}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Example Careers"
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Example Careers"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Example Careers"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return LandingPage()

            def close(self) -> None:
                return None

        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        context = {
            "source_packets": [
                {
                    "packet_id": "manual-careers-landing",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/careers",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()):
            results = backend.run_context(context)

        quality = results[0]["metrics"]["extraction_quality"]
        self.assertEqual(results[0]["status"], "blocked")
        self.assertIn("landing_page_impersonating_job", quality["errors"])
        self.assertIn("missing_detail_signals", quality["errors"])
        self.assertFalse(quality["detail_signal_present"])

    def test_career_page_listing_discovery_filters_shopify_style_non_job_links(self) -> None:
        class CareerLandingPage:
            def collect_links(self) -> list[dict]:
                return [
                    {"href": "https://www.shopify.com/careers#WhatWeDo", "text": "What We Do"},
                    {"href": "https://www.shopify.com/careers/disciplines/design", "text": "Design"},
                    {"href": "https://www.shopify.com/careers/product-principles", "text": "Product Principles"},
                    {"href": "https://x.com/tobi/status/1909251946235437514?lang=en", "text": "Tobi on X"},
                    {
                        "href": "https://www.shopify.com/careers/lead-marketer-growth-shop-app_9c6666c2-9b6a-469d-afa0-04b84f332b31",
                        "text": "Lead Marketer, Growth - Shop App",
                    },
                ]

        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = {"listing_urls_filtered": 0, "listing_filter_reason_counts": {}}
        urls = backend._collect_listing_urls(
            CareerLandingPage(),
            {
                "packet_type": "career_page",
                "target_url": "https://www.shopify.com/careers",
                "company": "Shopify",
                "max_listing_candidates": 10,
            },
            metrics=metrics,
        )

        self.assertEqual(
            urls,
            ["https://www.shopify.com/careers/lead-marketer-growth-shop-app_9c6666c2-9b6a-469d-afa0-04b84f332b31"],
        )
        self.assertEqual(metrics["listing_urls_filtered"], 4)
        self.assertEqual(metrics["listing_filter_reason_counts"]["fragment_link"], 1)
        self.assertEqual(metrics["listing_filter_reason_counts"]["career_taxonomy_page"], 1)
        self.assertEqual(metrics["listing_filter_reason_counts"]["marketing_editorial_page"], 1)
        self.assertEqual(metrics["listing_filter_reason_counts"]["external_non_employer_link"], 1)

    def test_marketing_editorial_url_allows_explicit_job_paths(self) -> None:
        from career_agent.local_curator import _is_marketing_editorial_url

        self.assertTrue(_is_marketing_editorial_url("https://1password.com/for-good"))
        self.assertFalse(_is_marketing_editorial_url("https://example.com/jobs/for-good-program-manager"))

    def test_non_listing_surface_does_not_use_global_fallback(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class PolicyPage:
            def current_url(self) -> str:
                return "https://www.wsib.ca/en/policy"

            def collect_links(self) -> list[dict]:
                return [
                    {"href": "https://www.wsib.ca/en/businesses", "text": "Businesses"},
                    {
                        "href": "https://www.wsib.ca/en/businesses/premiums-and-payment/experience-rating-programs",
                        "text": "Experience rating programs",
                    },
                ]

        metrics = _empty_metrics()
        metrics["discovery_collection_mode"] = "global_fallback"
        batch, stop_reason, collection_mode = backend._collect_career_page_listing_candidates(
            PolicyPage(),
            {"packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
            metrics=metrics,
            target_total=10,
            raw_seen_urls=set(),
            seen_listing_identities=set(),
            backend_name="browserless_v2",
        )

        self.assertEqual(batch, [])
        self.assertEqual(stop_reason, "source_exhausted")
        self.assertEqual(collection_mode, "global_fallback")

    def test_profile_relevance_skip_reason_is_profile_specific(self) -> None:
        truman_config = load_config(REPO_ROOT)
        truman_config["profiles"]["default_profile"] = "default"
        mr_config = load_config(REPO_ROOT)
        mr_config["profiles"]["default_profile"] = "example"

        truman_backend = LocalCuratorBackend(truman_config)
        mr_backend = LocalCuratorBackend(mr_config)
        candidate = ListingCandidate(
            href="https://example.com/jobs/government-affairs-director",
            text="Government Affairs Director",
        )
        packet = {"packet_type": "career_page", "target_url": "https://example.com/careers"}

        self.assertEqual(truman_backend._listing_relevance_skip_reason(candidate, packet), "title_excluded_by_profile")
        self.assertEqual(mr_backend._listing_relevance_skip_reason(candidate, packet), "")

    def test_ambiguous_profile_tokens_require_role_shape_support(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "example"
        backend = LocalCuratorBackend(config)
        packet = {"packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"}

        self.assertEqual(
            backend._listing_relevance_skip_reason(
                ListingCandidate(
                    href="https://www.wsib.ca/en/businesses/premiums-and-payment/experience-rating-programs",
                    text="Experience rating programs",
                ),
                packet,
            ),
            "title_missing_profile_include",
        )
        self.assertEqual(
            backend._listing_relevance_skip_reason(
                ListingCandidate(
                    href="https://example.com/careers/policy-analyst",
                    text="Policy Analyst",
                ),
                packet,
            ),
            "",
        )

    def test_wsib_edi_page_is_rejected_pre_detail(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        rejection_reason = backend._listing_url_rejection_reason(
            "https://www.wsib.ca/en/careers",
            "https://www.wsib.ca/en/integrating-inclusion-everything-we-do-equity-diversity-and-inclusion",
            "Equity, Diversity and Inclusion Strategy",
            {"packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
        )

        self.assertEqual(rejection_reason, "marketing_editorial_page")

    def test_profile_relevance_exact_phrase_and_seniority_score(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(href="https://example.com/jobs/senior-product-manager", text="Senior Product Manager"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, 12.0)
        self.assertIn("title_exact_include_match", decision.reasons)
        self.assertIn("title_seniority_match", decision.reasons)
        self.assertEqual(decision.signal_counts["exact_include_matches"], 1)
        self.assertEqual(decision.signal_counts["seniority_matches"], 1)

    def test_profile_relevance_keeps_technical_product_manager_exact_phrase(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/technical-product-manager",
                text="Technical Product Manager",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.skip_reason, "")
        self.assertIn("title_exact_include_match", decision.reasons)
        self.assertNotIn("title_token_include_match", decision.reasons)

    def test_profile_relevance_keeps_technical_pm_exact_phrase(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/technical-pm",
                text="Technical PM",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.skip_reason, "")
        self.assertIn("title_exact_include_match", decision.reasons)
        self.assertNotIn("title_token_include_match", decision.reasons)

    def test_profile_relevance_token_only_support_scores_three(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(href="https://example.com/jobs/product-roadmap", text="Product Roadmap"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, 3.0)
        self.assertEqual(decision.skip_reason, "")
        self.assertIn("title_token_include_match", decision.reasons)

    def test_profile_relevance_ambiguous_token_does_not_admit_member_of_technical_staff(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://jobs.ashbyhq.com/cohere/31c47498-0ccf-4d23-a418-0d2c616ba909",
                text="Member of Technical Staff, MLE (Korea)",
            ),
            {"packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/cohere"},
        )

        self.assertEqual(decision.score, -100.0)
        self.assertEqual(decision.skip_reason, "title_excluded_by_profile")
        self.assertNotIn("title_token_include_match", decision.reasons)

    def test_profile_relevance_hard_skips_systems_administrator_for_product_profile(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/senior-systems-administrator",
                text="Senior Systems Administrator",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, -100.0)
        self.assertEqual(decision.skip_reason, "title_excluded_by_profile")

    def test_profile_relevance_hard_skips_site_reliability_for_product_profile(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/staff-site-reliability-engineer",
                text="Staff Site Reliability Engineer",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, -100.0)
        self.assertEqual(decision.skip_reason, "title_excluded_by_profile")

    def test_profile_relevance_hard_skips_it_support_for_product_profile(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/it-support-lead",
                text="IT Support Lead",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, -100.0)
        self.assertEqual(decision.skip_reason, "title_excluded_by_profile")

    def test_profile_relevance_skip_reason_skips_zero_signal_titles_in_balanced_mode(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        candidate = ListingCandidate(
            href="https://example.com/jobs/platform-lead",
            text="Platform Lead",
        )

        self.assertEqual(
            backend._listing_relevance_skip_reason(candidate, {"packet_type": "career_page", "target_url": "https://example.com/careers"}),
            "title_missing_profile_include",
        )

    def test_profile_relevance_profile_excludes_can_hard_skip_before_weighting(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(href="https://example.com/jobs/lead-marketer", text="Lead Marketer"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, -100.0)
        self.assertEqual(decision.skip_reason, "title_excluded_by_profile")
        self.assertIn("title_excluded_by_profile", decision.reasons)

    def test_profile_relevance_seniority_does_not_count_without_include_support(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(href="https://example.com/jobs/social-lead", text="Social Lead - Developer"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, -5.0)
        self.assertEqual(decision.skip_reason, "title_negative_weight_social_family")
        self.assertIn("title_seniority_ignored_without_include_support", decision.reasons)
        self.assertNotIn("title_seniority_match", decision.reasons)

    def test_profile_relevance_example_profile_keeps_business_systems_and_platform_operations(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "example"
        backend = LocalCuratorBackend(config)
        packet = {"packet_type": "career_page", "target_url": "https://example.com/careers"}

        business_systems = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/business-systems-analyst",
                text="Business Systems Analyst",
            ),
            packet,
        )
        platform_ops = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/platform-operations-manager",
                text="Platform Operations Manager",
            ),
            packet,
        )

        self.assertEqual(business_systems.skip_reason, "")
        self.assertEqual(platform_ops.skip_reason, "")
        self.assertIn("title_exact_include_match", business_systems.reasons)
        self.assertIn("title_exact_include_match", platform_ops.reasons)

    def test_profile_relevance_hard_excludes_unsupported_compound_family(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/senior-product-marketing-lead",
                text="Senior Product Marketing Lead",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, -100.0)
        self.assertEqual(decision.skip_reason, "title_excluded_by_profile")

    def test_profile_relevance_skip_reason_skips_explicit_excludes(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        candidate = ListingCandidate(
            href="https://example.com/jobs/junior-product-manager",
            text="Junior Product Manager",
        )

        self.assertEqual(
            backend._listing_relevance_skip_reason(candidate, {"packet_type": "career_page", "target_url": "https://example.com/careers"}),
            "title_excluded_by_profile",
        )

    def test_profile_relevance_conservative_mode_keeps_negative_titles(self) -> None:
        config = load_config(REPO_ROOT)
        rules = {
            "comp_floor_cad": 100000,
            "tc_target_cad": 120000,
            "usd_to_cad_rate": 1.35,
            "lateral_range_cad": [100000, 120000],
            "title_include": ["Product Manager"],
            "title_exclude": ["Intern"],
            "seniority_include": ["Senior", "Lead"],
            "curator_relevance_mode": "conservative",
            "domain_exclude_keywords": ["crypto"],
            "location_exclude_onsite_outside": "CA",
            "flagged_companies": {},
            "clearance_us_discard_keywords": ["TS/SCI"],
            "clearance_canadian_flag_keywords": ["Reliability Status"],
        }

        with patch("career_agent.local_curator.load_machine_l0_rules", return_value=rules):
            backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(href="https://example.com/jobs/lead-marketer", text="Lead Marketer"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )
        self.assertEqual(decision.skip_reason, "")

    def test_profile_relevance_strict_mode_requires_ten_points(self) -> None:
        config = load_config(REPO_ROOT)
        rules = {
            "comp_floor_cad": 100000,
            "tc_target_cad": 120000,
            "usd_to_cad_rate": 1.35,
            "lateral_range_cad": [100000, 120000],
            "title_include": ["Product Manager"],
            "title_exclude": ["Intern"],
            "seniority_include": ["Senior", "Lead"],
            "curator_relevance_mode": "strict",
            "domain_exclude_keywords": ["crypto"],
            "location_exclude_onsite_outside": "CA",
            "flagged_companies": {},
            "clearance_us_discard_keywords": ["TS/SCI"],
            "clearance_canadian_flag_keywords": ["Reliability Status"],
        }

        with patch("career_agent.local_curator.load_machine_l0_rules", return_value=rules):
            backend = LocalCuratorBackend(config)

        weak_decision = backend._listing_relevance_decision(
            ListingCandidate(href="https://example.com/jobs/lead-product", text="Lead Product"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )
        strong_decision = backend._listing_relevance_decision(
            ListingCandidate(href="https://example.com/jobs/product-manager", text="Product Manager"),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(weak_decision.score, 5.0)
        self.assertEqual(weak_decision.skip_reason, "title_missing_profile_include")
        self.assertEqual(strong_decision.score, 10.0)
        self.assertEqual(strong_decision.skip_reason, "")

    def test_profile_relevance_balanced_skips_zero_score(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "example"
        backend = LocalCuratorBackend(config)

        decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/senior-financial-analyst",
                text="Senior Financial Analyst - Multiple Roles",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(decision.score, -100.0)
        self.assertEqual(decision.skip_reason, "title_excluded_by_profile")

    def test_profile_relevance_operations_and_infra_penalties_skip_operational_titles(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        infra_decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/lending-infrastructure-manager",
                text="Manager of Lending Infrastructure",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )
        recovery_decision = backend._listing_relevance_decision(
            ListingCandidate(
                href="https://example.com/jobs/recovery-manager",
                text="Recovery Manager",
            ),
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
        )

        self.assertEqual(infra_decision.skip_reason, "title_excluded_by_profile")
        self.assertEqual(infra_decision.score, -100.0)
        self.assertEqual(recovery_decision.skip_reason, "title_negative_weight_operations_family")
        self.assertLess(recovery_decision.score, 0)

    def test_taxonomy_career_page_is_rejected_even_with_long_text(self) -> None:
        long_copy = ("Responsibilities build, mentor, and design across teams. Qualifications apply now. " * 40).strip()

        class TaxonomyPage:
            def __init__(self) -> None:
                self.url = "https://www.shopify.com/careers/disciplines/design"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Designers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_copy

            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": long_copy}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Designers"
                if "company" in first or "org-name" in first:
                    return "Shopify"
                return "Remote"

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Designers"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Designers\nShopify\nRemote"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return TaxonomyPage()

            def close(self) -> None:
                return None

        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        context = {
            "source_packets": [
                {
                    "packet_id": "career-taxonomy-page",
                    "packet_type": "career_page",
                    "target_url": "https://www.shopify.com/careers/disciplines/design",
                    "company": "Shopify",
                    "ats_platform": "Unknown",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "blocked")
        self.assertIn("career_taxonomy_page", results[0]["metrics"]["extraction_quality"]["errors"])

    def test_career_page_packet_can_extract_current_detail_page_with_mcp_primary(self) -> None:
        long_description = ("Responsibilities build platform strategy and roadmap. " * 40).strip()

        class CareerDetailPage:
            def __init__(self) -> None:
                self.url = "https://jobs.lever.co/example/abc123"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Senior Product Manager - Example"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return long_description

            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": long_description}]

            def first_text(self, selectors, timeout_ms: int = 500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first or "org-name" in first:
                    return "Example Company"
                return "Toronto, ON"

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "detail snapshot"

            def run_code_text(self, code: str) -> str:
                if "return lines.join" in code:
                    return "Senior Product Manager\nExample Company\nToronto, ON"
                if "headingPatterns" in code:
                    return "[]"
                return ""

        class FakeRuntime:
            def new_page(self):
                return CareerDetailPage()

            def close(self) -> None:
                return None

        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        context = {
            "source_packets": [
                {
                    "packet_id": "career-detail-current-page",
                    "packet_type": "career_page",
                    "target_url": "https://jobs.lever.co/example/abc123",
                    "company": "Example Company",
                    "ats_platform": "Lever",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertEqual(results[0]["captures"][0]["job_url"], "https://jobs.lever.co/example/abc123")
        self.assertEqual(results[0]["metrics"]["browser_backend_primary"], "playwright_mcp")

    def test_career_page_mcp_preflight_falls_back_to_browserless_when_no_listings_found(self) -> None:
        class Runtime:
            def new_page(self):
                return object()

            def close(self) -> None:
                return None

        config = load_config(REPO_ROOT)
        config["browser"]["backend"] = "playwright_mcp"
        config["browser"]["navigation_backend"] = "playwright_mcp"
        backend = LocalCuratorBackend(config)
        context = {
            "source_packets": [
                {
                    "packet_id": "career-fallback-browserless",
                    "packet_type": "career_page",
                    "target_url": "https://example.com/careers",
                    "company": "Example Company",
                    "ats_platform": "Unknown",
                }
            ]
        }

        runtime = Runtime()

        def fake_get_cached_runtime(runtimes, backend_name):
            return runtime

        def fake_load_runtime(backend_name):
            return runtime

        def fake_process_packet(
            self,
            browser,
            packet,
            *,
            backend_name="",
            primary_backend="",
            fallback_retry=0,
            detail_runtime=None,
            detail_backend_name="",
        ):
            metrics = _empty_metrics()
            if backend_name == "playwright_mcp":
                metrics["listing_urls_discovered"] = 0
                return {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet.get("packet_type"),
                    "target_url": packet.get("target_url"),
                    "status": "blocked",
                    "reason": "source_exhausted_no_candidates",
                    "captures": [],
                    "metrics": metrics,
                }
            return {
                "packet_id": packet.get("packet_id"),
                "packet_type": packet.get("packet_type"),
                "target_url": packet.get("target_url"),
                "status": "completed",
                "captures": [
                    {
                        "title": "Senior Product Manager",
                        "job_url": "https://jobs.lever.co/example/role-1",
                    }
                ],
                "metrics": metrics,
            }

        with patch.object(LocalCuratorBackend, "_get_cached_runtime", side_effect=fake_get_cached_runtime), patch.object(
            LocalCuratorBackend, "_load_browser_runtime", side_effect=fake_load_runtime
        ), patch.object(
            LocalCuratorBackend, "process_packet", new=fake_process_packet
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertTrue(results[0]["metrics"]["browser_backend_fallback_used"])
        self.assertEqual(results[0]["metrics"]["browser_backend_primary"], "playwright_mcp")
        self.assertEqual(results[0]["metrics"]["browser_backend_final"], "browserless_v2")
        self.assertEqual(results[0]["metrics"]["browser_backend_fallback_reason"], "no_listing_urls_discovered")

    def test_run_local_curator_writes_gemma_trace_only_for_planner_packets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)

            packet_results = [
                {
                    "packet_id": "deterministic-1",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/1",
                    "status": "completed",
                    "captures": [],
                    "metrics": {
                        "planner_invoked": False,
                        "planner_steps": 0,
                        "action_count": 0,
                        "llm_input_tokens": 0,
                        "llm_output_tokens": 0,
                        "llm_prompt_eval_duration": 0,
                        "llm_eval_duration": 0,
                        "llm_load_duration": 0,
                        "llm_total_duration": 0,
                        "wall_seconds": 1.0,
                        "peak_memory_mb": 10.0,
                        "deterministic_failure_reasons": [],
                        "planner_stop_reason": "",
                        "planner_actions": [],
                        "selected_targets": [],
                        "extraction_quality": {},
                    },
                },
                {
                    "packet_id": "planner-1",
                    "packet_type": "manual_url",
                    "target_url": "https://example.com/jobs/2",
                    "status": "blocked",
                    "reason": "login wall",
                    "captures": [],
                    "metrics": {
                        "planner_invoked": True,
                        "planner_steps": 2,
                        "action_count": 2,
                        "llm_input_tokens": 44,
                        "llm_output_tokens": 10,
                        "llm_usage_available": True,
                        "llm_usage_source": "ollama_native",
                        "llm_prompt_eval_duration": 1,
                        "llm_eval_duration": 2,
                        "llm_load_duration": 3,
                        "llm_total_duration": 4,
                        "wall_seconds": 3.0,
                        "peak_memory_mb": 20.0,
                        "deterministic_failure_reasons": ["platform_requires_planner"],
                        "planner_stop_reason": "blocked",
                        "planner_actions": [{"action": "click", "target": "button"}],
                        "selected_targets": ["button"],
                        "extraction_quality": {"valid": False, "errors": ["missing_capture"]},
                    },
                },
            ]

            with patch("career_agent.local_curator._ensure_context", return_value=(temp_root / "ctx.json", {"source_packets": [{}, {}]})), patch(
                "career_agent.local_curator.LocalCuratorBackend.run_context",
                return_value=packet_results,
            ), patch("career_agent.local_curator.finalize_curator_run"):
                from career_agent.local_curator import run_local_curator

                payload = run_local_curator(
                    config,
                    "2026-04-03",
                    mode="manual",
                    sources="all",
                    timeframe="day",
                    url="https://example.com/jobs/1",
                    persist_results=False,
                )
                trace_path = Path(payload["trace_path"])
                self.assertFalse(payload["persisted"])
                self.assertTrue(trace_path.exists())
                lines = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines() if line.strip()]
                self.assertEqual(len(lines), 1)
                self.assertEqual(lines[0]["packet_id"], "planner-1")
                self.assertEqual(lines[0]["step_cap"], config["scraper"]["gemma_planner_max_steps"])
                self.assertTrue(lines[0]["llm_usage_available"])
                self.assertEqual(lines[0]["llm_usage_source"], "ollama_native")

    def test_run_local_curator_passes_run_date_and_trace_label_to_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)

            with patch("career_agent.local_curator._ensure_context", return_value=(temp_root / "ctx.json", {"source_packets": []})), patch(
                "career_agent.local_curator.LocalCuratorBackend"
            ) as backend_cls, patch("career_agent.local_curator.finalize_curator_run"):
                backend_instance = backend_cls.return_value
                backend_instance.run_context.return_value = []
                payload = run_local_curator(
                    config,
                    "2026-04-03",
                    mode="manual",
                    sources="all",
                    timeframe="day",
                    url="https://example.com/jobs/1",
                    persist_results=False,
                    trace_label="benchmark-search",
                )

        backend_cls.assert_called_once_with(config, run_date="2026-04-03", trace_label="benchmark-search")
        self.assertFalse(payload["persisted"])

    def test_run_local_curator_writes_packet_trace_with_step_cap(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)

            packet_results = [
                {
                    "packet_id": "search-1",
                    "packet_type": "linkedin_query",
                    "target_url": "https://example.com/search",
                    "status": "completed",
                    "captures": [
                        {
                            "job_url": "https://example.com/jobs/1",
                            "title": "Example Role",
                            "company": "Example Company",
                            "location": "Toronto, ON",
                        }
                    ],
                    "metrics": {
                        "planner_invoked": False,
                        "planner_steps": 0,
                        "action_count": 0,
                        "llm_input_tokens": 0,
                        "llm_output_tokens": 0,
                        "llm_usage_available": False,
                        "llm_usage_source": "unavailable",
                        "llm_prompt_eval_duration": 0,
                        "llm_eval_duration": 0,
                        "llm_load_duration": 0,
                        "llm_total_duration": 0,
                        "wall_seconds": 1.0,
                        "peak_memory_mb": 10.0,
                        "deterministic_failure_reasons": ["linkedin_query_packet"],
                        "planner_stop_reason": "",
                        "planner_actions": [],
                        "selected_targets": [],
                        "browser_backend": "browserless_v2",
                        "browser_backend_primary": "browserless_v2",
                        "browser_backend_final": "browserless_v2",
                        "browser_backend_fallback_used": False,
                        "browser_backend_fallback_attempts": 0,
                        "browser_backend_fallback_reason": "",
                        "auth_required": True,
                        "auth_detected": True,
                        "auth_blocked": False,
                        "auth_block_reason": "",
                        "bot_detection_detected": False,
                        "bot_detection_reason": "",
                        "bot_detection_signals": [],
                        "search_recovery_used": False,
                        "search_recovery_attempts": 0,
                        "search_recovery_queries": [],
                        "search_recovery_success": False,
                        "extraction_quality": {"valid": True, "errors": [], "warnings": [], "description_chars": 1500},
                    },
                }
            ]

            with patch("career_agent.local_curator._ensure_context", return_value=(temp_root / "ctx.json", {"source_packets": [{}]})), patch(
                "career_agent.local_curator.LocalCuratorBackend.run_context",
                return_value=packet_results,
            ), patch("career_agent.local_curator.finalize_curator_run"):
                payload = run_local_curator(
                    config,
                    "2026-04-03",
                    mode="manual",
                    sources="all",
                    timeframe="day",
                    url="https://example.com/search",
                    persist_results=False,
                    trace_label="packet-check",
                )

            packet_trace_path = Path(payload["packet_trace_path"])
            self.assertTrue(packet_trace_path.exists())
            lines = [json.loads(line) for line in packet_trace_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(payload["app_version"], APP_VERSION)
            self.assertEqual(payload["git_sha"], _current_app_git_sha())
            self.assertEqual(lines[0]["app_version"], APP_VERSION)
            self.assertEqual(lines[0]["git_sha"], _current_app_git_sha())
            self.assertEqual(lines[0]["step_cap"], config["scraper"]["gemma_planner_max_steps"])
            self.assertFalse(lines[0]["llm_usage_available"])
            self.assertEqual(lines[0]["llm_usage_source"], "unavailable")
            self.assertEqual(lines[0]["listing_urls_filtered"], 0)
            self.assertEqual(lines[0]["listing_filter_reason_counts"], {})

    def test_run_local_curator_reports_duplicate_heavy_rerun_observability(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            packet_results = [
                {
                    "packet_id": "ats-rerun",
                    "packet_type": "career_page",
                    "target_url": "https://jobs.example.com/board",
                    "status": "completed",
                    "captures": [
                        {"job_url": "https://jobs.example.com/1", "title": "Product Manager", "company": "Example", "location": "Toronto, ON"},
                        {"job_url": "https://jobs.example.com/2", "title": "Senior Product Manager", "company": "Example", "location": "Toronto, ON"},
                    ],
                    "metrics": {},
                }
            ]

            with patch("career_agent.local_curator._ensure_context", return_value=(temp_root / "ctx.json", {"source_packets": [{}]})), patch(
                "career_agent.local_curator.LocalCuratorBackend.run_context",
                return_value=packet_results,
            ), patch(
                "career_agent.local_curator.prepare_persist_result",
                side_effect=[
                    {"status": "skipped", "decision": "duplicate_skip_existing"},
                    {"status": "skipped", "decision": "duplicate_skip_existing"},
                ],
            ), patch("career_agent.local_curator.finalize_curator_run"):
                payload = run_local_curator(
                    config,
                    "2026-04-03",
                    mode="manual",
                    sources="all",
                    timeframe="day",
                    url="https://jobs.example.com/board",
                    run_id="duplicate-summary",
                )

        self.assertEqual(payload["records_written"], 0)
        self.assertEqual(payload["validated_captures"], 2)
        self.assertEqual(payload["duplicate_skips"], 2)
        self.assertEqual(payload["packets"][0]["result_class"], "completed_no_new_records")

    def test_run_local_curator_counts_pre_detail_duplicate_skips_without_curating(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            packet_results = [
                {
                    "packet_id": "ats-pre-detail-dup",
                    "packet_type": "career_page",
                    "target_url": "https://jobs.example.com/board",
                    "status": "blocked",
                    "captures": [],
                    "metrics": {"duplicate_skips": 1, "duplicates_skipped_pre_detail": 1, "skipped": 1},
                }
            ]

            with patch("career_agent.local_curator._ensure_context", return_value=(temp_root / "ctx.json", {"source_packets": [{}]})), patch(
                "career_agent.local_curator.LocalCuratorBackend.run_context",
                return_value=packet_results,
            ), patch("career_agent.local_curator.finalize_curator_run"):
                payload = run_local_curator(
                    config,
                    "2026-04-03",
                    mode="manual",
                    sources="all",
                    timeframe="day",
                    url="https://jobs.example.com/board",
                    run_id="duplicate-summary",
                )
                run_summary = json.loads(Path(payload["run_summary_path"]).read_text(encoding="utf-8"))

        self.assertEqual(payload["records_written"], 0)
        self.assertEqual(payload["validated_captures"], 0)
        self.assertEqual(payload["duplicate_skips"], 1)
        self.assertEqual(payload["metrics"]["duplicates_skipped_pre_detail"], 1)
        self.assertEqual(payload["packets"][0]["result_class"], "duplicate_only")
        self.assertEqual(payload["packets"][0]["status"], "completed")
        self.assertEqual(payload["packets"][0]["reason"], "duplicate_only_no_new_records")
        self.assertEqual(run_summary["duplicate_only_packets"], 1)
        self.assertEqual(run_summary["packets"][0]["git_sha"], _current_app_git_sha())

    def test_search_packet_collects_until_enough_links(self) -> None:
        class SearchPage:
            def __init__(self) -> None:
                self.collect_calls = 0
                self.scroll_calls = 0

            def collect_links(self):
                self.collect_calls += 1
                if self.collect_calls == 1:
                    return [{"href": "https://www.linkedin.com/jobs/view/1", "text": "one"}]
                return [
                    {"href": "https://www.linkedin.com/jobs/view/1", "text": "one"},
                    {"href": "https://www.linkedin.com/jobs/view/2", "text": "two"},
                    {"href": "https://www.linkedin.com/jobs/view/3", "text": "three"},
                ]

            def run_code_text(self, code: str) -> str:
                self.scroll_calls += 1
                return "scrolled"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        page = SearchPage()
        urls = backend._collect_listing_urls(
            page,
            {
                "packet_type": "linkedin_query",
                "target_url": "https://www.linkedin.com/jobs/search/?keywords=software%20engineer",
                "max_listing_candidates": 3,
            },
        )

        self.assertEqual(
            urls,
            [
                "https://www.linkedin.com/jobs/view/1",
                "https://www.linkedin.com/jobs/view/2",
                "https://www.linkedin.com/jobs/view/3",
            ],
        )
        self.assertGreaterEqual(page.collect_calls, 2)
        self.assertGreaterEqual(page.scroll_calls, 1)

    def test_career_page_extended_discovery_can_reach_later_relevant_role(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_description = ("Responsibilities build product strategy and own roadmap. " * 40).strip()

        class DiscoveryPage:
            def __init__(self) -> None:
                self.phase = 0
                self.url = "https://example.com/careers"

            def collect_links(self):
                base = [
                    {"href": f"https://example.com/jobs/irrelevant-{index}", "text": f"Lead Marketer {index}"}
                    for index in range(1, 11)
                ]
                if self.phase >= 1:
                    base.append({"href": "https://example.com/jobs/relevant-1", "text": "Senior Product Manager"})
                return base

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def run_code_text(self, code: str) -> str:
                if "window.scrollBy" in code:
                    self.phase = 1
                    return "scrolled"
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Example Careers"

        page = DiscoveryPage()
        packet = {"packet_type": "career_page", "packet_id": "career-extended", "target_url": "https://example.com/careers"}
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_attempt_listing_capture",
            return_value=(
                ScrapedJobCapture(
                    source="Example",
                    external_id="relevant-1",
                    title="Senior Product Manager",
                    company="Example Company",
                    location="Toronto, ON",
                    job_url="https://example.com/jobs/relevant-1",
                    raw_description=long_description,
                    raw_description_source="browser_dom",
                    raw_description_capture_notes="dom_capture",
                    application_type="external",
                    priority=False,
                    source_url="https://example.com/careers",
                ),
                None,
            ),
        ):
            captures, blocked_reason, _ = backend._process_career_page_listing_rounds(
                page,
                browser=object(),
                packet=packet,
                metrics=metrics,
                backend_name="playwright_mcp",
                detail_runtime=None,
                detail_backend_name=None,
                fallback_retry=0,
                listing_limit=10,
                stop_after_first_valid_capture=True,
            )

        self.assertEqual(blocked_reason, "")
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0]["title"], "Senior Product Manager")
        self.assertEqual(metrics["listing_discovery_rounds"], 1)
        self.assertFalse(metrics["listing_discovery_expanded"])
        self.assertEqual(metrics["listing_discovery_stop_reason"], "relevant_candidates_found")
        self.assertEqual(metrics["listing_urls_discovered_total"], 11)
        self.assertEqual(len(metrics["listing_relevance_decisions"]), 11)

    def test_career_page_extended_discovery_can_use_search_field_with_llm_navigation(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_description = ("Responsibilities build product strategy and own roadmap. " * 40).strip()

        class SearchFirstPage:
            def __init__(self) -> None:
                self.search_submitted = False
                self.url = "https://example.com/careers"

            def collect_links(self):
                if self.search_submitted:
                    return [{"href": "https://example.com/jobs/pm-1", "text": "Product Manager"}]
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": ["Search"], "search_inputs": ["Search jobs"]})
                if "queryText" in code:
                    self.search_submitted = True
                    return "submitted"
                if "window.scrollBy" in code:
                    return "scrolled"
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers Search"

            def snapshot_text(self, max_chars: int) -> str:
                return "Search roles"

        page = SearchFirstPage()
        packet = {"packet_type": "career_page", "packet_id": "career-search", "target_url": "https://example.com/careers"}
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(
                action="use_search_field",
                target="Product Manager",
                reason="search_box_visible",
                confidence=0.9,
            ),
        ), patch.object(
            LocalCuratorBackend,
            "_attempt_listing_capture",
            return_value=(
                ScrapedJobCapture(
                    source="Example",
                    external_id="pm-1",
                    title="Product Manager",
                    company="Example Company",
                    location="Toronto, ON",
                    job_url="https://example.com/jobs/pm-1",
                    raw_description=long_description,
                    raw_description_source="browser_dom",
                    raw_description_capture_notes="dom_capture",
                    application_type="external",
                    priority=False,
                    source_url="https://example.com/careers",
                ),
                None,
            ),
        ):
            captures, blocked_reason, _ = backend._process_career_page_listing_rounds(
                page,
                browser=object(),
                packet=packet,
                metrics=metrics,
                backend_name="playwright_mcp",
                detail_runtime=None,
                detail_backend_name=None,
                fallback_retry=0,
                listing_limit=10,
                stop_after_first_valid_capture=True,
            )

        self.assertEqual(blocked_reason, "")
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0]["title"], "Product Manager")
        self.assertTrue(metrics["discovery_search_queries"])
        self.assertEqual(metrics["discovery_search_queries"][0], "Product Manager")
        self.assertEqual(metrics["discovery_last_search_query"], "Product Manager")
        self.assertEqual(metrics["listing_discovery_stop_reason"], "relevant_candidates_found")

    def test_board_entry_router_prefers_open_positions_before_generic_harvest(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class LandingPage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Careers at Example"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return [
                    {"href": "https://example.com/pricing", "text": "Pricing"},
                    {"href": "https://example.com/open-positions", "text": "View open positions"},
                    {"href": "https://example.com/docs", "text": "Developer docs"},
                ]

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Join Example and build the future with us."

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "View open positions"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        page = LandingPage()
        metrics = _empty_metrics()
        result = backend._prepare_career_page_surface(
            page,
            {"packet_id": "board-entry", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=metrics,
            backend_name="playwright_mcp",
            detail_runtime=None,
            detail_backend_name=None,
        )

        self.assertIsNone(result)
        self.assertEqual(page.current_url(), "https://example.com/open-positions")

    def test_board_entry_router_handles_same_surface_anchor_unlock(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class AnchorLandingPage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"
                self.unlocked = False

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Careers at Example"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return [
                    {"href": "#open-roles", "text": "View open positions"},
                    {"href": "https://example.com/pricing", "text": "Pricing"},
                ]

            def click_first_visible(self, selectors, timeout_ms: int):
                self.unlocked = True
                return "a:has-text('View open positions')"

            def body_text(self) -> str:
                return "Join Example and build the future with us."

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "View open positions"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                if "visible_link_count" in code:
                    return json.dumps(
                        {
                            "visible_link_count": 6 if self.unlocked else 2,
                            "has_job_container": self.unlocked,
                        }
                    )
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        page = AnchorLandingPage()
        metrics = _empty_metrics()
        result = backend._prepare_career_page_surface(
            page,
            {"packet_id": "anchor-entry", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=metrics,
            backend_name="playwright_mcp",
            detail_runtime=None,
            detail_backend_name=None,
        )

        self.assertIsNone(result)
        self.assertTrue(page.unlocked)
        self.assertTrue(metrics["routing_same_surface_unlock"])
        self.assertIn("https://example.com/careers#open-roles", metrics["visited_routing_urls"])

    def test_board_entry_router_unlocks_on_meaningful_link_jump(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class MeaningfulUnlockPage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"
                self.unlocked = False

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Careers at Example"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return [{"href": "#open-roles", "text": "View open positions"}]

            def click_first_visible(self, selectors, timeout_ms: int):
                self.unlocked = True
                return selectors[0]

            def body_text(self) -> str:
                return "Join Example and build the future with us."

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "View open positions"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                if "visible_link_count" in code:
                    return json.dumps(
                        {
                            "visible_link_count": 2,
                            "meaningful_link_count": 5 if self.unlocked else 1,
                            "context_enriched_count": 4 if self.unlocked else 0,
                            "generic_label_count": 4 if self.unlocked else 1,
                            "has_job_container": self.unlocked,
                        }
                    )
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        page = MeaningfulUnlockPage()
        metrics = _empty_metrics()
        result = backend._prepare_career_page_surface(
            page,
            {"packet_id": "meaningful-anchor-entry", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=metrics,
            backend_name="playwright_mcp",
            detail_runtime=None,
            detail_backend_name=None,
        )

        self.assertIsNone(result)
        self.assertTrue(page.unlocked)
        self.assertTrue(metrics["routing_same_surface_unlock"])
        self.assertEqual(metrics["routing_handoff_result"], "same_surface_unlock")

    def test_board_entry_router_penalizes_nav_like_candidates(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class NavPenaltyPage:
            def current_url(self) -> str:
                return "https://example.com/careers"

            def title(self) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Join Example"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "View open positions",
                                    "href": "https://example.com/open-positions-nav",
                                    "nav_like": True,
                                },
                                {
                                    "kind": "link",
                                    "text": "View open positions",
                                    "href": "https://example.com/open-positions-main",
                                    "nav_like": False,
                                },
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        page = NavPenaltyPage()
        candidates = backend._board_entry_candidates(
            page,
            {"packet_id": "nav-penalty", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            visited_routing_urls=set(),
            metrics=_empty_metrics(),
        )
        candidate = backend._evaluate_candidates_via_llm(
            candidates,
            current_url=page.current_url(),
            visited_routing_urls=[],
            failed_routing_targets=[],
            packet_type="career_page",
        )

        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate["href"], "https://example.com/open-positions-main")
        self.assertFalse(bool(candidate.get("nav_like")))
        self.assertIn("selected_by_stub:same_domain_structural", candidate["selection_notes"])

    def test_board_entry_router_skips_visited_category_route(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        class ProductDisciplinePage:
            def __init__(self) -> None:
                self.url = "https://www.shopify.com/careers/disciplines/product"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Shopify Product Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return [
                    {"href": "https://www.shopify.com/careers/disciplines/product", "text": "Product"},
                    {"href": "https://www.shopify.com/careers/disciplines/engineering", "text": "Engineering"},
                ]

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Product roles at Shopify"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Product roles"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Product</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        metrics = _empty_metrics()
        metrics["visited_routing_urls"] = ["https://www.shopify.com/careers/disciplines/product"]
        page = ProductDisciplinePage()
        candidates = backend._board_entry_candidates(
            page,
            {"packet_id": "shopify-product", "packet_type": "career_page", "target_url": "https://www.shopify.com/careers"},
            visited_routing_urls=backend._visited_routing_urls(metrics),
            metrics=metrics,
        )
        candidate = backend._evaluate_candidates_via_llm(
            candidates,
            current_url=page.current_url(),
            visited_routing_urls=list(backend._visited_routing_urls(metrics)),
            failed_routing_targets=[],
            packet_type="career_page",
        )

        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate["href"], "https://www.shopify.com/careers/disciplines/engineering")
        self.assertEqual(metrics["routing_loop_prevented_count"], 1)

    def test_board_entry_candidates_retry_full_list_when_memory_filters_remove_everything(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        class SingleRoutePage:
            def current_url(self) -> str:
                return "https://example.com/careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "View open positions",
                                    "href": "https://example.com/open-positions",
                                    "nav_like": False,
                                    "career_context": True,
                                }
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

            def collect_links(self) -> list[dict]:
                return []

        candidates = backend._board_entry_candidates(
            SingleRoutePage(),
            {"packet_id": "retry-full-list", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            visited_routing_urls={"https://example.com/open-positions"},
            metrics=metrics,
        )

        self.assertEqual(len(candidates), 1)
        self.assertIn("filtered_out:visited_route", candidates[0]["selection_notes"])
        self.assertIn("fallback_retry_all_candidates", candidates[0]["selection_notes"])

    def test_board_entry_candidates_derive_action_signature_and_target_key_for_buttons(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class ButtonOnlyPage:
            def current_url(self) -> str:
                return "https://example.com/careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "button",
                                    "text": "Search Jobs",
                                    "href": "",
                                    "nav_like": False,
                                    "career_context": True,
                                    "dom_id": "BTN_SEARCH_JOBS",
                                    "onclick": "submitAction_win0(document.win0,'BTN_SEARCH_JOBS')",
                                }
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": ["Search Jobs"], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

            def collect_links(self) -> list[dict]:
                return []

        candidates = backend._board_entry_candidates(
            ButtonOnlyPage(),
            {"packet_id": "button-action", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=_empty_metrics(),
        )

        button_candidate = next((item for item in candidates if item.get("action_signature") == "BTN_SEARCH_JOBS"), None)
        self.assertIsNotNone(button_candidate)
        assert button_candidate is not None
        self.assertEqual(button_candidate["target_key"], "BTN_SEARCH_JOBS")

    def test_board_entry_candidates_keep_duplicate_label_buttons_distinct(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class DuplicateButtonPage:
            def current_url(self) -> str:
                return "https://example.com/careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "button",
                                    "text": "View Details",
                                    "href": "",
                                    "nav_like": False,
                                    "career_context": True,
                                    "dom_id": "",
                                    "onclick": "",
                                    "dom_path_hint": "main>section:0>div:0>button:0",
                                    "element_index": 0,
                                },
                                {
                                    "kind": "button",
                                    "text": "View Details",
                                    "href": "",
                                    "nav_like": False,
                                    "career_context": True,
                                    "dom_id": "",
                                    "onclick": "",
                                    "dom_path_hint": "main>section:1>div:0>button:0",
                                    "element_index": 1,
                                },
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

            def collect_links(self) -> list[dict]:
                return []

        candidates = backend._board_entry_candidates(
            DuplicateButtonPage(),
            {"packet_id": "duplicate-buttons", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=_empty_metrics(),
        )

        button_candidates = [item for item in candidates if item.get("text") == "View Details"]
        self.assertEqual(len(button_candidates), 2)
        self.assertNotEqual(button_candidates[0]["target_key"], button_candidates[1]["target_key"])
        self.assertEqual(
            button_candidates[0]["action_signature"],
            "button:view details:main>section:0>div:0>button:0",
        )
        self.assertEqual(
            button_candidates[1]["action_signature"],
            "button:view details:main>section:1>div:0>button:0",
        )

    def test_board_entry_router_prefers_pure_category_over_generic_board_target(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        class ShopifyLandingPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers"

            def title(self) -> str:
                return "Shopify Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Build different at Shopify"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Shopify Careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "View open positions",
                                    "href": "https://www.shopify.com/careers/all-jobs",
                                    "nav_like": False,
                                },
                                {
                                    "kind": "link",
                                    "text": "Product",
                                    "href": "https://www.shopify.com/careers/disciplines/product",
                                    "nav_like": False,
                                },
                                {
                                    "kind": "link",
                                    "text": "Product Principles",
                                    "href": "https://www.shopify.com/careers/product-principles",
                                    "nav_like": False,
                                },
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Shopify Careers</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        page = ShopifyLandingPage()
        candidates = backend._board_entry_candidates(
            page,
            {"packet_id": "shopify-category", "packet_type": "career_page", "target_url": "https://www.shopify.com/careers"},
            visited_routing_urls=set(),
            metrics=_empty_metrics(),
        )
        candidate = backend._evaluate_candidates_via_llm(
            candidates,
            current_url=page.current_url(),
            visited_routing_urls=[],
            failed_routing_targets=[],
            packet_type="career_page",
        )

        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate["href"], "https://www.shopify.com/careers/all-jobs")

    def test_wsib_policy_route_is_not_selected_as_board_entry(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class WsibPolicyLandingPage:
            def current_url(self) -> str:
                return "https://www.wsib.ca/en/careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "Policy",
                                    "href": "https://www.wsib.ca/en/policy",
                                    "nav_like": False,
                                    "career_context": True,
                                }
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers at the WSIB</body></html>"

            def frame_urls(self) -> list[str]:
                return []

            def collect_links(self) -> list[dict]:
                return []

        page = WsibPolicyLandingPage()
        candidates = backend._board_entry_candidates(
            page,
            {"packet_id": "wsib-policy", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
            visited_routing_urls=set(),
            metrics=_empty_metrics(),
        )
        candidate = backend._evaluate_candidates_via_llm(
            candidates,
            current_url=page.current_url(),
            visited_routing_urls=[],
            failed_routing_targets=[],
            packet_type="career_page",
        )

        self.assertIsNone(candidate)

    def test_wsib_erecruit_host_is_treated_as_employer_scope(self) -> None:
        from career_agent.local_curator import _hostname_in_employer_scope

        self.assertTrue(
            _hostname_in_employer_scope(
                "https://www.wsib.ca/en/careers",
                "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
            )
        )
        self.assertFalse(
            _hostname_in_employer_scope(
                "https://www.wsib.ca/en/careers",
                "https://careers.other-company.com/jobs",
            )
        )

    def test_join_our_team_outranks_summer_student_anchor(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        class WsibLandingPage:
            def current_url(self) -> str:
                return "https://www.wsib.ca/en/careers"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "Join us as a summer student",
                                    "href": "#summerstudent",
                                    "nav_like": False,
                                    "career_context": True,
                                },
                                {
                                    "kind": "link",
                                    "text": "Join our team",
                                    "href": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                                    "nav_like": False,
                                    "career_context": True,
                                },
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers at the WSIB</body></html>"

            def frame_urls(self) -> list[str]:
                return []

            def collect_links(self) -> list[dict]:
                return []

        page = WsibLandingPage()
        candidates = backend._board_entry_candidates(
            page,
            {"packet_id": "wsib-join-our-team", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
            visited_routing_urls=set(),
            failed_routing_targets=set(),
            metrics=metrics,
        )
        candidate = next(
            (item for item in candidates if item.get("href") == "https://erecruit.wsib.on.ca/PSHREXTP/start.html"),
            None,
        )

        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate["href"], "https://erecruit.wsib.on.ca/PSHREXTP/start.html")
        route_reason = next(
            item for item in metrics["routing_score_reasons"] if item.get("href") == "https://erecruit.wsib.on.ca/PSHREXTP/start.html"
        )
        self.assertIsNone(route_reason["score"])
        self.assertIn("brand_matched_recruiting_portal", route_reason["selection_notes"])

    def test_listing_fragment_filter_normalizes_trailing_slashes_and_allows_structured_tail(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        fragment_reason = backend._listing_url_rejection_reason(
            "https://www.wsib.ca/en/careers/",
            "https://www.wsib.ca/en/careers#summerstudent",
            "Summer student",
            {"packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers/"},
        )
        structured_reason = backend._listing_url_rejection_reason(
            "https://jobs.example.com/openings/",
            "https://jobs.example.com/openings#req-123e4567-e89b-12d3-a456-426614174000",
            "Software Engineer",
            {"packet_type": "career_page", "target_url": "https://jobs.example.com/openings/"},
        )

        self.assertEqual(fragment_reason, "fragment_link")
        self.assertEqual(structured_reason, "")

    def test_same_surface_route_noop_retries_next_best_candidate(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        class WsibRoutingPage:
            def __init__(self) -> None:
                self.url = "https://www.wsib.ca/en/careers"
                self.anchor_clicked = False
                self.navigated_to = ""

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                if self.url == "https://erecruit.wsib.on.ca/PSHREXTP/start.html":
                    return ""
                return "Careers at the WSIB"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "View open positions",
                                    "href": "#open-roles",
                                    "nav_like": False,
                                    "career_context": True,
                                },
                                {
                                    "kind": "link",
                                    "text": "Join our team",
                                    "href": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                                    "nav_like": False,
                                    "career_context": True,
                                },
                            ]
                        }
                    )
                if "visible_link_count" in code:
                    if self.anchor_clicked:
                        return json.dumps({"visible_link_count": 1, "has_job_container": False})
                    return json.dumps({"visible_link_count": 1, "has_job_container": False})
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def click_first_visible(self, selectors, timeout_ms: int):
                rendered = " ".join(selectors)
                if "View open positions" in rendered and not self.anchor_clicked:
                    self.anchor_clicked = True
                    return selectors[0]
                return None

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def navigate(self, url: str) -> None:
                self.navigated_to = url
                self.url = url

            def collect_links(self) -> list[dict]:
                return []

        page = WsibRoutingPage()
        routed = backend._route_board_entry_target(
            page,
            {"packet_id": "wsib-noop-retry", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
            metrics=metrics,
            backend_name="browserless_v2",
        )

        self.assertTrue(routed)
        self.assertEqual(page.navigated_to, "https://erecruit.wsib.on.ca/PSHREXTP/start.html")
        self.assertIn("https://www.wsib.ca/en/careers#open-roles", metrics["failed_routing_targets"])
        self.assertTrue(metrics["routing_scope_override_applied"])
        self.assertEqual(metrics["routing_handoff_result"], "navigated")
        self.assertTrue(metrics["routing_surface_changed"])
        self.assertEqual(metrics["routing_post_navigation_url"], "https://erecruit.wsib.on.ca/PSHREXTP/start.html")
        self.assertEqual(metrics["routing_post_navigation_title"], "")
        self.assertIn("selected_by_stub:employer_scope_structural", metrics["routing_selected_candidate_reasons"])

    def test_invalid_discovery_action_is_not_reselected(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {"packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"}
        backend._record_discovery_action_result(
            packet,
            metrics=metrics,
            backend_name="browserless_v2",
            decision=DiscoveryNavigationDecision(action="click_category_link", target="Careers", reason="retry", confidence=0.4),
            outcome="invalid",
            surface_changed=False,
            candidate_title_overlap=1.0,
            submission_method="",
            target="Careers",
            collection_mode="global_fallback",
            preflight_used=False,
            preflight_replanned=False,
        )

        with patch.object(
            backend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="wsib-action-loop",
                packet_type="career_page",
                target_url="https://www.wsib.ca/en/careers",
                current_url="https://www.wsib.ca/en/careers",
                page_title="Careers at the WSIB",
                snapshot_text="Careers",
                surface_kind="landing_page",
                candidate_surface_quality="nav_dominant",
                board_entry_controls=[{"text": "Careers", "href": "https://www.wsib.ca/en/careers"}],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=[],
                profile_queries=[],
                profile_include_terms=[],
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=[],
                failed_discovery_actions=[],
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(backend, "_plan_discovery_navigation_with_llm", return_value=None):
            decision = backend._choose_career_page_discovery_action(
                page=object(),
                packet=packet,
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertNotEqual((decision.action, decision.target), ("click_category_link", "Careers"))

    def test_effective_routed_filter_action_preserves_routed_collection_mode(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["discovery_collection_mode"] = "routed_surface"
        packet = {"packet_type": "career_page", "packet_id": "routed-filter", "target_url": "https://jobs.example.com/search"}

        class RoutedResultsPage:
            def current_url(self) -> str:
                return "https://jobs.example.com/search"

            def title(self) -> str:
                return "Search Jobs"

            def snapshot_text(self, max_chars: int) -> str:
                return "Product jobs"

        with patch.object(
            backend,
            "_choose_career_page_discovery_action",
            return_value=DiscoveryNavigationDecision(
                action="click_category_link",
                target="Product",
                reason="profile_matched_job_function_filter",
                confidence=0.91,
            ),
        ), patch.object(
            backend,
            "_capture_discovery_surface_fingerprint",
            side_effect=[object(), object()],
        ), patch.object(
            backend,
            "_override_failed_discovery_decision",
            side_effect=lambda page, packet, *, metrics, decision: decision,
        ), patch.object(
            backend,
            "_execute_discovery_action",
            return_value={"outcome": "ok", "target": "Product"},
        ), patch.object(
            backend,
            "_discovery_surface_change",
            return_value=(True, 0.95),
        ):
            result = backend._perform_underperforming_discovery_action(
                RoutedResultsPage(),
                packet,
                metrics=metrics,
                raw_seen_urls=set(),
                backend_name="browserless_v2",
                discovery_round=1,
                budget_target=10,
            )

        self.assertTrue(result.attempted)
        self.assertEqual(result.collection_mode, "routed_surface")
        self.assertEqual(metrics["discovery_collection_mode"], "routed_surface")

    def test_invalid_routed_category_replan_bypasses_planner_and_uses_search(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()
        metrics["zero_candidate_route_recovery_used"] = True
        metrics["routed_surface_escalation_reason"] = "routed_surface_underperforming_after_zero_candidate_recovery"
        packet = {
            "packet_type": "career_page",
            "packet_id": "shopify-replan",
            "target_url": "https://www.shopify.com/careers",
        }
        progress_messages: list[str] = []

        class ShopifyPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers"

            def title(self) -> str:
                return "Shopify Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Product filters and search are visible"

        context = DiscoveryNavigationContext(
            packet_id="shopify-replan",
            packet_type="career_page",
            target_url="https://www.shopify.com/careers",
            current_url="https://www.shopify.com/careers",
            page_title="Shopify Careers",
            snapshot_text="Product filters and search are visible",
            surface_kind="board_page",
            candidate_surface_quality="mixed",
            board_entry_controls=[],
            ats_targets=[],
            visible_links=[],
            visible_buttons=[],
            search_inputs=["Search by title or location..."],
            visible_filter_groups=[{"type": "job_function", "mode": "facet_link", "values": ["Product"]}],
            profile_queries=["Product Manager"],
            profile_include_terms=["Product Manager"],
            profile_function_hints=["Product Manager"],
            preferred_geography_summary="Prefer CA when a location filter is available.",
            disallowed_onsite_geography_summary="Avoid onsite or hybrid roles outside CA.",
            remote_unknown_tolerance_summary="Remote or unknown location is acceptable.",
            surface_belief="board_page",
            routing_category_regexes=[],
            seen_candidate_urls=[],
            seen_candidate_titles=[],
            visited_routing_urls=[],
            failed_routing_targets=[],
            failed_discovery_actions=[],
            routing_score_reasons=[],
            routing_selected_candidate_reasons=[],
            routing_scope_override_applied=False,
            routing_handoff_result="navigated",
            routing_surface_changed=True,
            effective_surface_mode="top_document",
            effective_surface_frame_count=0,
            routed_surface_preflight_action="search:submitted_enter",
            routed_surface_state="generic_routed_search_page",
            discovery_round=1,
            budget_target=10,
            action_budget_remaining=3,
        )

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=context,
        ), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(
                action="click_category_link",
                target="Product",
                reason="profile_matched_job_function_filter",
                confidence=0.91,
            ),
        ) as planner_mock, patch.object(
            LocalCuratorBackend,
            "_override_failed_discovery_decision",
            side_effect=lambda page, packet, *, metrics, decision: decision,
        ), patch.object(
            LocalCuratorBackend,
            "_capture_discovery_surface_fingerprint",
            side_effect=[object(), object(), object()],
        ), patch.object(
            LocalCuratorBackend,
            "_run_discovery_preflight",
            return_value=None,
        ), patch.object(
            LocalCuratorBackend,
            "_execute_discovery_action",
            side_effect=[
                {"outcome": "invalid", "target": "Product", "reason": "target_rejected_by_policy"},
                {"outcome": "ok", "target": "Product Manager", "submission_method": "enter"},
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_discovery_surface_change",
            return_value=(True, 0.0),
        ), patch.object(
            LocalCuratorBackend,
            "_log_progress",
            side_effect=lambda message, **kwargs: progress_messages.append(message),
        ):
            result = backend._perform_underperforming_discovery_action(
                ShopifyPage(),
                packet,
                metrics=metrics,
                raw_seen_urls=set(),
                backend_name="browserless_v2",
                discovery_round=1,
                budget_target=10,
            )

        self.assertTrue(result.attempted)
        self.assertEqual(result.action, "use_search_field")
        self.assertEqual(result.target, "Product Manager")
        self.assertEqual(result.outcome, "effective")
        self.assertTrue(metrics["discovery_replan_attempted"])
        self.assertEqual(metrics["discovery_replan_trigger_reason"], "target_rejected_by_policy")
        self.assertTrue(metrics["discovery_replan_planner_bypassed"])
        self.assertEqual(metrics["discovery_replan_selected_action"], "use_search_field")
        self.assertEqual(planner_mock.call_count, 1)
        self.assertEqual(metrics["discovery_actions_attempted"], 2)
        self.assertEqual(metrics["discovery_actions_invalid"], 1)
        self.assertEqual(metrics["discovery_actions_effective"], 1)
        self.assertEqual(metrics["discovery_last_search_query"], "Product Manager")
        self.assertIn("Product Manager", metrics["discovery_search_queries"])
        self.assertTrue(
            any(
                "listing_discovery_replan trigger=target_rejected_by_policy planner_bypassed=true" in message
                for message in progress_messages
            )
        )

    def test_prepare_surface_logs_routed_surface_ready_after_successful_route(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        progress: list[str] = []

        class RoutedPage:
            def __init__(self) -> None:
                self.url = "https://www.wsib.ca/en/careers"

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "WSIB Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def navigate(self, url: str) -> None:
                self.url = url

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                rendered = " ".join(selectors)
                if "Join our team" in rendered:
                    self.url = "https://erecruit.wsib.on.ca/PSHREXTP/start.html"
                    return selectors[0]
                return None

            def body_text(self) -> str:
                return "Careers at the WSIB"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Join our team"

            def run_code_text(self, code: str) -> str:
                if "route_nodes" in code:
                    return json.dumps(
                        {
                            "route_nodes": [
                                {
                                    "kind": "link",
                                    "text": "Join our team",
                                    "href": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                                    "nav_like": False,
                                    "career_context": True,
                                }
                            ]
                        }
                    )
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Careers at the WSIB</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        with patch.object(LocalCuratorBackend, "_try_discovered_ats_target", return_value=None), patch.object(
            LocalCuratorBackend,
            "_log_progress",
            side_effect=lambda message, **kwargs: progress.append(message),
        ):
            result = backend._prepare_career_page_surface(
                RoutedPage(),
                {"packet_id": "wsib-routed-ready", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
                metrics=metrics,
                backend_name="browserless_v2",
                detail_runtime=None,
                detail_backend_name=None,
            )

        self.assertIsNone(result)
        self.assertIn("career_page_prepare_surface_done outcome=routed_surface_ready", progress)

    def test_try_discovered_ats_target_workday_sets_recovered_target_metrics(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        class WorkdayPage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def current_url(self) -> str:
                return self.url

        with patch.object(LocalCuratorBackend, "_discovered_ats_targets", return_value=["https://oh.wd3.myworkdayjobs.com/OH"]), patch.object(
            LocalCuratorBackend,
            "_workday_recovery_guard",
            return_value="",
        ), patch.object(
            LocalCuratorBackend,
            "_try_ats_api_fetch_for_target",
            return_value=None,
        ):
            result = backend._try_discovered_ats_target(
                WorkdayPage(),
                {"packet_id": "career-workday-target", "packet_type": "career_page", "target_url": "https://example.com/careers"},
                metrics=metrics,
                backend_name="browserless_v2",
                detail_runtime=None,
                detail_backend_name=None,
                recovery_stage="post_route",
            )

        self.assertIsNone(result)
        self.assertEqual(metrics["recovered_ats_target"], "https://oh.wd3.myworkdayjobs.com/OH")
        self.assertEqual(metrics["recovered_ats_platform"], "Workday")
        self.assertEqual(metrics["post_route_ats_pivot_reason"], "workday_target")

    def test_try_discovered_ats_target_supported_api_returns_result_with_recovered_target_metrics(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "career-lever-target",
            "packet_type": "career_page",
            "target_url": "https://example.com/careers",
            "company": "Example Company",
        }

        with patch.object(LocalCuratorBackend, "_discovered_ats_targets", return_value=["https://jobs.lever.co/example/role-1"]), patch.object(
            LocalCuratorBackend,
            "_try_ats_api_fetch_for_target",
            return_value=[
                {
                    "title": "Product Manager",
                    "job_url": "https://jobs.lever.co/example/role-1",
                    "location": "Toronto, ON",
                    "raw_description": "Responsibilities " * 100,
                    "external_id": "role-1",
                    "raw_description_source": "employer_api",
                }
            ],
        ):
            result = backend._try_discovered_ats_target(
                page=object(),
                packet=packet,
                metrics=_empty_metrics(),
                backend_name="browserless_v2",
                detail_runtime=None,
                detail_backend_name=None,
                recovery_stage="post_route",
            )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["metrics"]["recovered_ats_target"], "https://jobs.lever.co/example/role-1")
        self.assertEqual(result["metrics"]["recovered_ats_platform"], "Lever")
        self.assertEqual(result["metrics"]["post_route_ats_pivot_reason"], "lever_api_target")

    def test_resolve_ats_route_uses_cached_hint_before_probe(self) -> None:
        config = load_config(REPO_ROOT)
        with tempfile.TemporaryDirectory() as tmpdir:
            config["paths"]["ats_hint_cache_path"] = str(Path(tmpdir) / "ats_hint_cache.json")
            refresh_ats_hint(
                config,
                "https://careers.example.com",
                classify_ats_route("https://jobs.lever.co/examplecorp"),
                evidence_stage="probe",
            )
            backend = LocalCuratorBackend(config)
            metrics = _empty_metrics()

            with patch.object(LocalCuratorBackend, "_probe_html_fetch", side_effect=AssertionError("probe should not run")):
                route = backend._resolve_ats_route(
                    "https://careers.example.com",
                    allow_probe=True,
                    packet={"packet_id": "cache-hit", "packet_type": "career_page", "target_url": "https://careers.example.com"},
                    metrics=metrics,
                )

        self.assertEqual(route.match_stage, "cache")
        self.assertEqual(route.ats_platform, "Lever")
        self.assertTrue(metrics["ats_cache_lookup_attempted"])
        self.assertTrue(metrics["ats_cache_hit"])
        self.assertEqual(metrics["ats_cache_platform"], "Lever")

    def test_cached_hint_fetch_failure_falls_back_to_probe_and_refreshes_cache(self) -> None:
        config = load_config(REPO_ROOT)
        with tempfile.TemporaryDirectory() as tmpdir:
            config["paths"]["ats_hint_cache_path"] = str(Path(tmpdir) / "ats_hint_cache.json")
            refresh_ats_hint(
                config,
                "https://careers.example.com",
                classify_ats_route("https://jobs.lever.co/examplecorp"),
                evidence_stage="probe",
            )
            backend = LocalCuratorBackend(config)
            metrics = _empty_metrics()
            packet = {"packet_id": "cache-conflict", "packet_type": "career_page", "target_url": "https://careers.example.com"}

            def fake_fetch(self, route, target_url, packet_payload, *, metrics=None):
                if route.match_stage == "cache":
                    return None
                return [{"title": "PM", "job_url": "https://jobs.ashbyhq.com/examplecorp/role-1", "external_id": "role-1"}]

            with patch.object(LocalCuratorBackend, "_probe_html_fetch", return_value='<a href="https://jobs.ashbyhq.com/examplecorp/role-1">Role</a>'), patch.object(
                LocalCuratorBackend,
                "_try_ats_api_fetch_for_route",
                new=fake_fetch,
            ):
                jobs = backend._try_ats_api_fetch_for_target(
                    "https://careers.example.com",
                    "",
                    packet,
                    metrics=metrics,
                )

        assert jobs is not None
        self.assertTrue(metrics["ats_cache_hit"])
        self.assertFalse(metrics["ats_cache_used_for_pivot"])
        self.assertTrue(metrics["ats_cache_conflict_detected"])
        self.assertTrue(metrics["ats_cache_refreshed"])
        self.assertEqual(metrics["ats_router_platform"], "Ashby")

    def test_first_listing_candidate_can_pivot_to_api_result(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "career-first-listing-pivot",
            "packet_type": "career_page",
            "target_url": "https://careers.example.com",
            "company": "Example Company",
        }
        metrics = _empty_metrics()
        candidate = ListingCandidate(href="https://jobs.lever.co/examplecorp/role-1", text="Product Manager")

        with patch.object(
            LocalCuratorBackend,
            "_try_ats_api_fetch_for_target",
            return_value=[
                {
                    "title": "Product Manager",
                    "job_url": "https://jobs.lever.co/examplecorp/role-1",
                    "location": "Toronto, ON",
                    "raw_description": "Responsibilities " * 100,
                    "external_id": "role-1",
                    "raw_description_source": "employer_api",
                }
            ],
        ):
            result = backend._try_first_listing_ats_pivot(
                candidate,
                packet,
                metrics=metrics,
                detail_runtime=None,
                detail_backend_name=None,
            )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["status"], "completed")
        self.assertTrue(metrics["first_job_ats_pivot_attempted"])
        self.assertTrue(metrics["first_job_ats_pivot_used"])
        self.assertEqual(metrics["first_job_ats_pivot_platform"], "Lever")
        self.assertEqual(metrics["post_route_ats_pivot_reason"], "first_listing_candidate_lever_api_target")

    def test_process_packet_uses_listing_rounds_after_routed_portal_handoff(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class FakePage:
            def __init__(self) -> None:
                self.url = "https://www.wsib.ca/en/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "WSIB eRecruit"

            def close(self) -> None:
                return None

            def body_text(self) -> str:
                return "Join our team and browse open roles"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Join our team and browse open roles"

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Open roles</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        class FakeRuntime:
            def new_page(self):
                return FakePage()

        def fake_prepare(page, packet, *, metrics, **kwargs):
            page.url = "https://erecruit.wsib.on.ca/PSHREXTP/start.html"
            metrics["discovery_collection_mode"] = "routed_surface"
            metrics["routing_handoff_result"] = "navigated"
            metrics["routing_surface_changed"] = True
            metrics["routing_target_kind"] = "board_entry"
            metrics["routing_post_navigation_url"] = page.current_url()
            metrics["routing_post_navigation_title"] = page.title()
            return None

        with patch.object(LocalCuratorBackend, "_prepare_career_page_surface", side_effect=fake_prepare), patch.object(
            LocalCuratorBackend,
            "_extract_from_current_page",
            side_effect=AssertionError("current-page extraction should be skipped for routed listing surfaces"),
        ), patch.object(
            LocalCuratorBackend,
            "_process_career_page_listing_rounds",
            return_value=([{"title": "Senior Product Manager"}], ""),
        ) as rounds_mock:
            result = backend.process_packet(
                FakeRuntime(),
                {"packet_id": "wsib-listing-trap", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
                backend_name="browserless_v2",
                primary_backend="browserless_v2",
            )

        self.assertTrue(rounds_mock.called)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["captures"][0]["title"], "Senior Product Manager")

    def test_process_packet_still_extracts_routed_direct_detail_page(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class FakePage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Senior Product Manager"

            def close(self) -> None:
                return None

            def body_text(self) -> str:
                return ("Responsibilities own roadmap. Requirements strong product leadership. " * 20).strip()

            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": self.body_text()}]

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return self.body_text()[:max_chars]

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Senior Product Manager</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        class FakeRuntime:
            def new_page(self):
                return FakePage()

        capture = ScrapedJobCapture(
            source="Example",
            external_id="req-1",
            title="Senior Product Manager",
            company="Example Co",
            location="Toronto, ON",
            posted_date=None,
            job_url="https://example.com/job/req-1",
            raw_description=("Responsibilities own roadmap. Requirements strong product leadership. " * 20).strip(),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            priority=False,
            source_url="https://example.com/careers",
        )

        def fake_prepare(page, packet, *, metrics, **kwargs):
            page.url = "https://example.com/job/req-1"
            metrics["discovery_collection_mode"] = "routed_surface"
            metrics["routing_handoff_result"] = "navigated"
            metrics["routing_surface_changed"] = True
            metrics["routing_target_kind"] = "board_entry"
            return None

        with patch.object(LocalCuratorBackend, "_prepare_career_page_surface", side_effect=fake_prepare), patch.object(
            LocalCuratorBackend,
            "_extract_from_current_page",
            return_value=(capture, None),
        ) as extract_mock:
            result = backend.process_packet(
                FakeRuntime(),
                {"packet_id": "routed-direct-detail", "packet_type": "career_page", "target_url": "https://example.com/careers"},
                backend_name="browserless_v2",
                primary_backend="browserless_v2",
            )

        self.assertTrue(extract_mock.called)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["captures"][0]["title"], "Senior Product Manager")

    def test_process_packet_skips_current_page_extract_on_non_detail_career_surface(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class FakePage:
            def __init__(self) -> None:
                self.url = "https://www.ontariohealth.ca/about/work/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Careers"

            def close(self) -> None:
                return None

            def body_text(self) -> str:
                return "Loading Loading Loading"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Loading Loading Loading"

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": ["keywords"]})
                return ""

            def html_text(self) -> str:
                return "<html><body>Loading</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        class FakeRuntime:
            def new_page(self):
                return FakePage()

        with patch.object(LocalCuratorBackend, "_prepare_career_page_surface", return_value=None), patch.object(
            LocalCuratorBackend,
            "_current_surface_detail_like",
            return_value=False,
        ), patch.object(
            LocalCuratorBackend,
            "_extract_from_current_page",
            side_effect=AssertionError("current-page extraction should be skipped for non-detail surfaces"),
        ), patch.object(
            LocalCuratorBackend,
            "_process_career_page_listing_rounds",
            return_value=([{"title": "Business Systems Analyst"}], ""),
        ) as rounds_mock:
            result = backend.process_packet(
                FakeRuntime(),
                {"packet_id": "ontario-health-surface", "packet_type": "career_page", "target_url": "https://www.ontariohealth.ca/careers"},
                backend_name="browserless_v2",
                primary_backend="browserless_v2",
            )

        self.assertTrue(rounds_mock.called)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["captures"][0]["title"], "Business Systems Analyst")

    def test_process_packet_reboots_poisoned_mcp_runtime_and_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            backend = LocalCuratorBackend(config, run_date="2026-04-04")
            context = {
                "source_packets": [
                    {
                        "packet_id": "manual-mcp-poison",
                        "packet_type": "manual_url",
                        "target_url": "https://example.com/jobs/1",
                    }
                ]
            }
            capture = ScrapedJobCapture(
                source="Example",
                external_id="req-1",
                title="Senior Product Manager",
                company="Example Co",
                location="Toronto, ON",
                posted_date=None,
                job_url="https://example.com/job/req-1",
                raw_description=("Responsibilities own roadmap. Requirements strong product leadership. " * 20).strip(),
                raw_description_source="browser_dom",
                raw_description_capture_notes="dom_capture",
                application_type="external",
                priority=False,
                source_url="https://example.com/careers",
            )

            class PoisonPage:
                def __init__(self) -> None:
                    self.url = ""

                def navigate(self, url: str) -> None:
                    self.url = url

                def wait_for_timeout(self, timeout_ms: int) -> None:
                    return None

                def current_url(self) -> str:
                    return "### Error"

                def title(self) -> str:
                    return "### Error"

                def close(self) -> None:
                    return None

                def body_text(self) -> str:
                    return ""

                def extract_text_candidates(self, selectors):
                    return []

                def first_text(self, selectors, timeout_ms: int = 500):
                    return None

                def read_text(self, selector: str, timeout_ms: int = 750):
                    return None

                def snapshot_text(self, max_chars: int) -> str:
                    return ""

                def collect_links(self) -> list[dict]:
                    return []

                def click_first_visible(self, selectors, timeout_ms: int):
                    return None

                def run_code_text(self, code: str) -> str:
                    return ""

                def html_text(self) -> str:
                    return ""

                def frame_urls(self) -> list[str]:
                    return []

            class GoodPage(PoisonPage):
                def current_url(self) -> str:
                    return self.url

                def title(self) -> str:
                    return "Example Job"

            class PoisonRuntime:
                def __init__(self) -> None:
                    self.reboot_calls = 0

                def new_page(self):
                    return PoisonPage()

                def reboot(self) -> None:
                    self.reboot_calls += 1

                def close(self) -> None:
                    return None

            class GoodRuntime:
                def new_page(self):
                    return GoodPage()

                def close(self) -> None:
                    return None

            poison_runtime = PoisonRuntime()
            progress_messages: list[str] = []

            def fake_load_runtime(backend_name: str):
                if backend_name == "playwright_mcp":
                    return poison_runtime
                if backend_name == "browserless_v2":
                    return GoodRuntime()
                raise RuntimeError(f"unexpected backend {backend_name}")

            def record_progress(message: str, **kwargs) -> None:
                progress_messages.append(message)

            with patch.object(LocalCuratorBackend, "_load_browser_runtime", side_effect=fake_load_runtime), patch.object(
                LocalCuratorBackend,
                "_extract_from_current_page",
                return_value=(capture, None),
            ), patch.object(LocalCuratorBackend, "_log_progress", side_effect=record_progress):
                results = backend.run_context(context)

            self.assertEqual(results[0]["status"], "completed")
            self.assertTrue(results[0]["metrics"]["browser_backend_fallback_used"])
            self.assertEqual(results[0]["metrics"]["browser_backend_final"], "browserless_v2")
            self.assertGreaterEqual(poison_runtime.reboot_calls, 2)
            self.assertTrue(results[0]["metrics"]["mcp_contention_retry_attempted"])
            self.assertTrue(any("backend_poisoned_detected" in message for message in progress_messages))
            self.assertTrue(any("playwright_mcp_runtime_rebooted reason=poisoned_page" in message for message in progress_messages))

    def test_process_packet_does_not_reboot_browserless_on_error_like_page(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        capture = ScrapedJobCapture(
            source="Example",
            external_id="req-1",
            title="Senior Product Manager",
            company="Example Co",
            location="Toronto, ON",
            posted_date=None,
            job_url="https://example.com/job/req-1",
            raw_description=("Responsibilities own roadmap. Requirements strong product leadership. " * 20).strip(),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            priority=False,
            source_url="https://example.com/careers",
        )

        class ErrorLikePage:
            def __init__(self) -> None:
                self.url = ""

            def navigate(self, url: str) -> None:
                self.url = url

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return "### Error"

            def title(self) -> str:
                return "### Error"

            def close(self) -> None:
                return None

            def body_text(self) -> str:
                return ""

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return ""

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def run_code_text(self, code: str) -> str:
                return ""

            def html_text(self) -> str:
                return ""

            def frame_urls(self) -> list[str]:
                return []

        class ErrorLikeRuntime:
            def __init__(self) -> None:
                self.reboot_calls = 0

            def new_page(self):
                return ErrorLikePage()

            def reboot(self) -> None:
                self.reboot_calls += 1

            def close(self) -> None:
                return None

        runtime = ErrorLikeRuntime()

        with patch.object(LocalCuratorBackend, "_extract_from_current_page", return_value=(capture, None)):
            result = backend.process_packet(
                runtime,
                {"packet_id": "browserless-error-like", "packet_type": "manual_url", "target_url": "https://example.com/jobs/1"},
                backend_name="browserless_v2",
                primary_backend="browserless_v2",
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(runtime.reboot_calls, 0)

    def test_build_discovery_context_includes_routing_memory_and_explainability(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["failed_routing_targets"] = ["https://www.wsib.ca/en/careers#work"]
        metrics["routing_score_reasons"] = [
            {
                "text": "Join our team",
                "href": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                "resolved_href": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                "score": None,
                "selection_notes": ["brand_matched_recruiting_portal", "selected_by_stub:employer_scope_structural"],
            }
        ]
        metrics["routing_selected_candidate_reasons"] = [
            "brand_matched_recruiting_portal",
            "selected_by_stub:employer_scope_structural",
        ]
        metrics["routing_scope_override_applied"] = True
        metrics["routing_handoff_result"] = "navigated"
        metrics["routing_surface_changed"] = True
        metrics["effective_surface_mode"] = "same_origin_frame"
        metrics["effective_surface_frame_count"] = 1
        metrics["routed_surface_preflight_action"] = "click:Search Jobs"

        class ContextPage:
            def current_url(self) -> str:
                return "https://erecruit.wsib.on.ca/PSHREXTP/start.html"

            def title(self) -> str:
                return "Join our team"

            def snapshot_text(self, max_chars: int) -> str:
                return "Join our team"

            def collect_links(self) -> list[dict]:
                return [{"href": "https://erecruit.wsib.on.ca/PSHREXTP/apply", "text": "Apply"}]

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": ["Join our team"], "search_inputs": []})
                return ""

        context = backend._build_discovery_navigation_context(
            ContextPage(),
            {"packet_id": "routing-context", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
            metrics=metrics,
            raw_seen_urls=set(),
            discovery_round=1,
            budget_target=10,
            action_budget_remaining=3,
        )

        self.assertEqual(context.failed_routing_targets, ["https://www.wsib.ca/en/careers#work"])
        self.assertEqual(
            context.routing_selected_candidate_reasons,
            ["brand_matched_recruiting_portal", "selected_by_stub:employer_scope_structural"],
        )
        self.assertTrue(context.routing_scope_override_applied)
        self.assertEqual(context.routing_handoff_result, "navigated")
        self.assertTrue(context.routing_surface_changed)
        self.assertEqual(context.effective_surface_mode, "same_origin_frame")
        self.assertEqual(context.effective_surface_frame_count, 1)
        self.assertEqual(context.routed_surface_preflight_action, "click:Search Jobs")

    def test_failed_discovery_decision_is_overridden_and_telemetry_recorded(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["failed_discovery_actions"] = [backend._failed_discovery_action_key("click_category_link", "Careers", "")]

        class OverridePage:
            def current_url(self) -> str:
                return "https://www.wsib.ca/en/careers"

        decision = backend._override_failed_discovery_decision(
            OverridePage(),
            {"packet_id": "override", "packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
            metrics=metrics,
            decision=DiscoveryNavigationDecision(action="click_category_link", target="Careers", reason="retry", confidence=0.4),
        )

        self.assertEqual(decision.action, "scroll")
        self.assertTrue(metrics["discovery_decision_overridden"])
        self.assertEqual(metrics["discovery_override_reason"], "known_failed_discovery_action")

    def test_failed_discovery_decision_is_overridden_for_visited_routing_target(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["visited_routing_urls"] = ["https://www.shopify.com/careers/disciplines/product"]

        class OverridePage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers"

        with patch.object(
            LocalCuratorBackend,
            "_board_entry_candidates",
            return_value=[
                {
                    "text": "Product",
                    "href": "/careers/disciplines/product",
                    "resolved_href": "https://www.shopify.com/careers/disciplines/product",
                }
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_routing_target_key",
            return_value="https://www.shopify.com/careers/disciplines/product",
        ):
            decision = backend._override_failed_discovery_decision(
                OverridePage(),
                {"packet_id": "override-visited", "packet_type": "career_page", "target_url": "https://www.shopify.com/careers"},
                metrics=metrics,
                decision=DiscoveryNavigationDecision(action="click_category_link", target="Product", reason="retry", confidence=0.4),
            )

        self.assertEqual(decision.action, "scroll")
        self.assertTrue(metrics["discovery_decision_overridden"])
        self.assertEqual(metrics["discovery_override_reason"], "known_visited_routing_target")

    def test_trace_serialization_includes_routing_handoff_and_override_metrics(self) -> None:
        packet = {
            "packet_id": "trace-routing",
            "packet_type": "career_page",
            "target_url": "https://www.wsib.ca/en/careers",
            "status": "blocked",
            "result_class": "blocked_runtime_or_logic",
            "reason": "missing_detail_signals",
            "captures": [],
            "metrics": {
                **_empty_metrics(),
                "git_sha": _current_app_git_sha(),
                "discovery_planner_attempted": True,
                "planner_candidate_actions": [{"action": "extract", "target": "main", "source": "description_selector", "reason": "visible_description_selector", "score": 80}],
                "planner_action_rationale": "extract the full description directly",
                "planner_surface_belief": "detail_like",
                "planner_missed_opportunity_flags": ["detail_like_url_but_navigation_continued"],
                "planner_stop_reason_detail": "planner_done",
                "planner_blocked_action_reason": "workday_detail_mode_board_navigation_blocked",
                "planner_target_kind": "board_url",
                "planner_repeated_target_count": 2,
                "planner_visible_evidence_summary": {"detail_like_url": 1, "apply_signals": 1},
                "planner_phase_timings_ms": {"context_build": 12, "llm_invoke": 55},
                "planner_llm_calls": [{"phase": "planner", "step": 1, "prompt_tokens": 11, "output_tokens": 4, "usage_available": True, "usage_estimated": False, "usage_source": "ollama_native", "prompt_eval_duration": 1, "eval_duration": 2, "load_duration": 3, "total_duration": 4, "backend": "ollama", "model": "your-local-curator-model", "timeout_seconds": 120, "max_output_tokens": 4096, "temperature": 0.1, "base_url_origin": "http://localhost:11434", "context_window_tokens": 16384, "flash_attention": True, "kv_cache_type": "q4_0"}],
                "routing_handoff_result": "navigated",
                "routing_surface_changed": True,
                "routing_origin_url": "https://www.wsib.ca/en/careers",
                "routing_post_navigation_url": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                "routing_post_navigation_title": "Join our team",
                "routing_selected_candidate_reasons": ["brand_matched_recruiting_portal", "selected_by_stub:employer_scope_structural"],
                "routed_surface_restore_before_planner": True,
                "routed_surface_restore_before_planner_reason": "marketing_editorial_page",
                "routed_surface_restore_before_planner_url": "https://www.wsib.ca/en/careers",
                "effective_surface_mode": "same_origin_frame",
                "effective_surface_frame_count": 1,
                "routed_surface_preflight_action": "click:Search Jobs",
                "discovery_decision_overridden": True,
                "discovery_override_reason": "known_failed_discovery_action",
                "discovery_last_invalid_reason": "target_rejected_by_policy",
                "discovery_replan_attempted": True,
                "discovery_replan_trigger_reason": "target_rejected_by_policy",
                "discovery_replan_planner_bypassed": True,
                "discovery_replan_selected_action": "use_search_field",
                "discovery_recovery_shortcut_used": True,
                "discovery_recovery_shortcut_reason": "recovered_hub_search_visible_and_exhausted_categories",
                "discovery_recovery_shortcut_action": "use_search_field",
                "listing_collection_mode_last": "routed_surface_search",
                "post_route_ats_pivot_reason": "workday_target",
                "recovered_ats_target": "https://oh.wd3.myworkdayjobs.com/OH",
                "recovered_ats_platform": "Workday",
                "frontend_provider": "Phenom",
                "frontend_provider_match_stage": "html",
                "frontend_provider_confidence": 0.93,
                "slug": "oh",
                "slug_source": "embedded_url",
                "slug_normalized": "oh",
                "direct_api_pivot_attempted": True,
                "direct_api_pivot_used": True,
                "direct_api_pivot_protocol": "route_cxs_jobs",
                "direct_job_link_ats_attempted": True,
                "direct_job_link_ats_used": False,
                "direct_job_link_ats_platform": "Lever",
                "network_detection_attempted": True,
                "network_detection_used": False,
                "career_page_early_planner_escalation": True,
                "career_page_early_planner_reason": "routed_surface_underperforming_after_zero_candidate_recovery",
                "routed_surface_unused_matched_actions": ["job_function:Product", "search:Product Manager"],
                "discovery_planner_candidate_actions": [
                    {"action": "click_category_link", "target": "Product", "source": "matched_filter", "reason": "profile_matched_job_function_filter", "score": 90}
                ],
                "discovery_planner_action_rationale": "Product filter matches the target role family",
                "discovery_planner_surface_belief": "search_results",
                "discovery_planner_query_variants_tried": [{"query": "Product Manager", "type": "role"}],
                "discovery_planner_missed_opportunity_flags": ["visible_profile_matched_filter_unused"],
                "discovery_visible_filter_groups": [{"type": "job_function", "mode": "facet_link", "values": ["Product"]}],
                "discovery_visible_evidence_summary": {"visible_job_cards": 3, "profile_matched_filter_groups": 1},
                "discovery_planner_stop_reason_detail": "stalled_actions_exhausted",
                "discovery_filter_match_quality": [{"type": "job_function", "value": "Product", "quality": "strong"}],
                "discovery_candidate_rejection_breakdown_pre_llm": {"title_missing_profile_include": 2},
                "discovery_phase_timings_ms": {"context_build": 8, "llm_invoke": 44, "action_execute": 18},
                "discovery_planner_llm_calls": [{"phase": "discovery_planner", "step": 1, "prompt_tokens": 9, "output_tokens": 3, "usage_available": True, "usage_estimated": False, "usage_source": "ollama_native", "prompt_eval_duration": 1, "eval_duration": 1, "load_duration": 1, "total_duration": 3, "backend": "ollama", "model": "your-local-curator-model", "timeout_seconds": 120, "max_output_tokens": 1024, "temperature": 0.1, "base_url_origin": "http://localhost:11434", "context_window_tokens": 16384, "flash_attention": True, "kv_cache_type": "q4_0"}],
                "discovery_filter_actions_attempted": 1,
                "discovery_filter_actions_effective": 1,
                "discovery_last_filter_type": "job_function",
                "discovery_last_filter_value": "Product",
                "mcp_contention_retry_attempted": True,
                "mcp_contention_retry_count": 1,
                "mcp_cooldown_started": True,
                "mcp_cooldown_bypassed_primary": False,
                "browserless_promoted_early": True,
                "detail_fetch_attempted": 2,
                "detail_fetch_succeeded": 1,
                "detail_fetch_failed": 1,
                "detail_enrichment_budget_exhausted": True,
                "detail_salvage_attempted": True,
                "detail_salvage_used": True,
                "detail_salvage_source": "embedded_data",
                "detail_navigation_targets_exhausted": ["https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"],
                "manual_validation_evidence_summary": {
                    "final_surface_url": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                    "final_surface_title": "Join our team",
                    "blocked_reason": "routed_search_exhausted_no_relevant_jobs",
                    "visible_job_cards": 0,
                },
                "manual_validation_query_observations": [
                    {"query": "Product Manager", "result_state": "no_visible_results"}
                ],
                "manual_validation_link_samples": [
                    {
                        "text": "Why WSIB",
                        "href": "https://www.wsib.ca/en/why-wsib",
                        "rejection_reason": "marketing_editorial_page",
                    }
                ],
                "manual_validation_action_samples": [
                    {
                        "action": "click_category_link",
                        "target": "Join our team",
                        "outcome": "rejected_pre_llm",
                        "reason": "generic_prompt_text",
                    }
                ],
                "manual_validation_stagnation_samples": [
                    {"before_url": "https://www.wsib.ca/en/careers", "after_url": "https://www.wsib.ca/en/careers"}
                ],
                "manual_validation_selected_listing": {
                    "title": "Senior Product Manager",
                    "url": "https://sanofi.wd3.myworkdayjobs.com/job/Toronto-ON/Senior-Product-Manager_R12345",
                },
                "manual_validation_detail_signals": {
                    "url": "https://sanofi.wd3.myworkdayjobs.com/job/Toronto-ON/Senior-Product-Manager_R12345",
                    "title_present": True,
                    "location_present": True,
                },
                "manual_validation_salvage_attempts": [
                    {"source": "embedded_data", "candidate_count": 1, "used": True}
                ],
                "final_evidence_persisted": True,
                "final_evidence_manifest_path": "/tmp/final-evidence.json",
                "final_evidence_html_path": "/tmp/final-evidence.html",
                "final_evidence_text_path": "/tmp/final-evidence.txt",
                "final_evidence_ref_hash": "fedcba9876",
                "final_evidence_capture_reason": "routed_search_exhausted_no_relevant_jobs",
                "final_evidence_url": "https://erecruit.wsib.on.ca/PSHREXTP/start.html",
                "final_evidence_title": "Join our team",
                "final_evidence_log_path": "/tmp/run.log",
                "final_evidence_log_line": 41,
                "final_evidence_log_ref": "/tmp/run.log:41",
                "final_evidence_confirmation_attempted": True,
                "final_evidence_confirmation_verdict": "contradicted_by_evidence",
                "final_evidence_confirmation_agrees": False,
                "final_evidence_confirmation_contradiction": True,
                "final_evidence_confirmation_recommended_action": "try_visible_search_with_broader_query_once",
                "final_evidence_confirmation_reason": "The rejected controls suggest a remaining visible search action may still be worth one bounded try.",
                "final_evidence_confirmation_confidence": 0.61,
                "final_evidence_confirmation_log_path": "/tmp/run.log",
                "final_evidence_confirmation_log_line": 43,
                "final_evidence_confirmation_log_ref": "/tmp/run.log:43",
                "final_snapshot_persisted": True,
                "final_snapshot_path": "/tmp/final.jpg",
                "final_snapshot_ref_hash": "abc123def4",
                "final_snapshot_capture_reason": "detail_page_loaded_but_content_missing",
                "final_snapshot_url": "https://sanofi.wd3.myworkdayjobs.com/job/Toronto-ON/Senior-Product-Manager_R12345",
                "final_snapshot_title": "Senior Product Manager",
                "final_snapshot_log_path": "/tmp/run.log",
                "final_snapshot_log_line": 42,
                "final_snapshot_log_ref": "/tmp/run.log:42",
                "zero_candidate_route_recovery_attempted": True,
                "zero_candidate_route_recovery_used": True,
                "zero_candidate_route_recovery_outcome": "alternate_route",
                "zero_candidate_route_recovery_strategy": "click_category_link",
                "browserless_runtime_unhealthy_count": 2,
                "playwright_mcp_runtime_unhealthy_count": 1,
                "listing_urls_skipped_location": 2,
                "listing_location_reason_counts": {"hybrid_outside_CA": 2},
                "validated_captures": 3,
                "duplicate_skips": 1,
                "duplicates_skipped_pre_detail": 1,
                "board_recovery_candidate_snippet_available_count": 1,
                "board_recovery_llm_attempted": True,
                "board_recovery_llm_invoked": True,
                "board_recovery_llm_decision": "accept_candidate",
                "board_recovery_llm_reason": "Canonical careers jobs page.",
                "board_recovery_llm_selected_url": "https://example.com/careers/jobs",
                "board_recovery_llm_candidate_count": 2,
                "board_recovery_prefer_current_surface": False,
            },
        }

        gemma_trace = _trace_from_packet_result("2026-04-04", packet)
        packet_trace = _packet_trace_from_packet_result("2026-04-04", packet)

        self.assertIsNotNone(gemma_trace)
        assert gemma_trace is not None
        self.assertEqual(gemma_trace.app_version, APP_VERSION)
        self.assertEqual(gemma_trace.git_sha, _current_app_git_sha())
        self.assertEqual(gemma_trace.result_class, "blocked_runtime_or_logic")
        self.assertEqual(gemma_trace.planner_action_rationale, "extract the full description directly")
        self.assertEqual(gemma_trace.planner_surface_belief, "detail_like")
        self.assertEqual(gemma_trace.planner_stop_reason_detail, "planner_done")
        self.assertEqual(gemma_trace.planner_blocked_action_reason, "workday_detail_mode_board_navigation_blocked")
        self.assertEqual(gemma_trace.planner_target_kind, "board_url")
        self.assertEqual(gemma_trace.planner_repeated_target_count, 2)
        self.assertEqual(gemma_trace.planner_phase_timings_ms, {"context_build": 12, "llm_invoke": 55})
        self.assertEqual(gemma_trace.planner_llm_calls[0]["prompt_tokens"], 11)
        self.assertEqual(gemma_trace.planner_llm_calls[0]["backend"], "ollama")
        self.assertEqual(gemma_trace.planner_llm_calls[0]["base_url_origin"], "http://localhost:11434")
        self.assertEqual(gemma_trace.routing_handoff_result, "navigated")
        self.assertTrue(gemma_trace.routing_surface_changed)
        self.assertEqual(gemma_trace.routing_origin_url, "https://www.wsib.ca/en/careers")
        self.assertEqual(gemma_trace.routing_post_navigation_url, "https://erecruit.wsib.on.ca/PSHREXTP/start.html")
        self.assertEqual(
            gemma_trace.routing_selected_candidate_reasons,
            ["brand_matched_recruiting_portal", "selected_by_stub:employer_scope_structural"],
        )
        self.assertTrue(gemma_trace.routed_surface_restore_before_planner)
        self.assertEqual(gemma_trace.routed_surface_restore_before_planner_reason, "marketing_editorial_page")
        self.assertEqual(gemma_trace.routed_surface_restore_before_planner_url, "https://www.wsib.ca/en/careers")
        self.assertEqual(gemma_trace.effective_surface_mode, "same_origin_frame")
        self.assertEqual(gemma_trace.effective_surface_frame_count, 1)
        self.assertEqual(gemma_trace.routed_surface_preflight_action, "click:Search Jobs")
        self.assertTrue(gemma_trace.discovery_decision_overridden)
        self.assertEqual(gemma_trace.discovery_override_reason, "known_failed_discovery_action")
        self.assertEqual(gemma_trace.discovery_last_invalid_reason, "target_rejected_by_policy")
        self.assertEqual(gemma_trace.listing_collection_mode_last, "routed_surface_search")
        self.assertEqual(gemma_trace.post_route_ats_pivot_reason, "workday_target")
        self.assertEqual(gemma_trace.recovered_ats_target, "https://oh.wd3.myworkdayjobs.com/OH")
        self.assertEqual(gemma_trace.recovered_ats_platform, "Workday")
        self.assertEqual(gemma_trace.board_recovery_candidate_snippet_available_count, 1)
        self.assertTrue(gemma_trace.board_recovery_llm_attempted)
        self.assertTrue(gemma_trace.board_recovery_llm_invoked)
        self.assertEqual(gemma_trace.board_recovery_llm_decision, "accept_candidate")
        self.assertEqual(gemma_trace.board_recovery_llm_selected_url, "https://example.com/careers/jobs")
        self.assertEqual(gemma_trace.frontend_provider, "Phenom")
        self.assertEqual(gemma_trace.slug, "oh")
        self.assertTrue(gemma_trace.direct_api_pivot_attempted)
        self.assertEqual(gemma_trace.direct_api_pivot_protocol, "route_cxs_jobs")
        self.assertTrue(gemma_trace.direct_job_link_ats_attempted)
        self.assertEqual(gemma_trace.direct_job_link_ats_platform, "Lever")
        self.assertTrue(gemma_trace.network_detection_attempted)
        self.assertTrue(gemma_trace.career_page_early_planner_escalation)
        self.assertEqual(gemma_trace.routed_surface_unused_matched_actions, ["job_function:Product", "search:Product Manager"])
        self.assertEqual(gemma_trace.discovery_planner_action_rationale, "Product filter matches the target role family")
        self.assertEqual(gemma_trace.discovery_planner_surface_belief, "search_results")
        self.assertEqual(gemma_trace.discovery_planner_query_variants_tried, [{"query": "Product Manager", "type": "role"}])
        self.assertIn("visible_profile_matched_filter_unused", gemma_trace.discovery_planner_missed_opportunity_flags)
        self.assertEqual(gemma_trace.discovery_visible_evidence_summary, {"visible_job_cards": 3, "profile_matched_filter_groups": 1})
        self.assertEqual(gemma_trace.discovery_planner_stop_reason_detail, "stalled_actions_exhausted")
        self.assertEqual(gemma_trace.discovery_candidate_rejection_breakdown_pre_llm, {"title_missing_profile_include": 2})
        self.assertEqual(gemma_trace.discovery_planner_llm_calls[0]["output_tokens"], 3)
        self.assertEqual(gemma_trace.discovery_planner_llm_calls[0]["model"], "your-local-curator-model")
        self.assertTrue(gemma_trace.discovery_replan_attempted)
        self.assertEqual(gemma_trace.discovery_replan_trigger_reason, "target_rejected_by_policy")
        self.assertTrue(gemma_trace.discovery_replan_planner_bypassed)
        self.assertEqual(gemma_trace.discovery_replan_selected_action, "use_search_field")
        self.assertTrue(gemma_trace.discovery_recovery_shortcut_used)
        self.assertEqual(
            gemma_trace.discovery_recovery_shortcut_reason,
            "recovered_hub_search_visible_and_exhausted_categories",
        )
        self.assertEqual(gemma_trace.discovery_recovery_shortcut_action, "use_search_field")
        self.assertEqual(gemma_trace.discovery_last_filter_type, "job_function")
        self.assertEqual(gemma_trace.discovery_last_filter_value, "Product")
        self.assertEqual(gemma_trace.listing_urls_skipped_location, 2)
        self.assertEqual(gemma_trace.listing_location_reason_counts, {"hybrid_outside_CA": 2})
        self.assertEqual(gemma_trace.browserless_runtime_unhealthy_count, 2)
        self.assertEqual(gemma_trace.playwright_mcp_runtime_unhealthy_count, 1)
        self.assertEqual(gemma_trace.validated_captures, 3)
        self.assertEqual(gemma_trace.duplicate_skips, 1)
        self.assertEqual(gemma_trace.duplicates_skipped_pre_detail, 1)
        self.assertEqual(gemma_trace.detail_fetch_attempted, 2)
        self.assertEqual(gemma_trace.detail_fetch_succeeded, 1)
        self.assertEqual(gemma_trace.detail_fetch_failed, 1)
        self.assertTrue(gemma_trace.detail_enrichment_budget_exhausted)
        self.assertTrue(gemma_trace.detail_salvage_attempted)
        self.assertTrue(gemma_trace.detail_salvage_used)
        self.assertEqual(gemma_trace.detail_salvage_source, "embedded_data")
        self.assertEqual(
            gemma_trace.detail_navigation_targets_exhausted,
            ["https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"],
        )
        self.assertEqual(
            gemma_trace.manual_validation_evidence_summary["blocked_reason"],
            "routed_search_exhausted_no_relevant_jobs",
        )
        self.assertEqual(gemma_trace.manual_validation_query_observations[0]["query"], "Product Manager")
        self.assertEqual(gemma_trace.manual_validation_link_samples[0]["rejection_reason"], "marketing_editorial_page")
        self.assertEqual(gemma_trace.manual_validation_action_samples[0]["outcome"], "rejected_pre_llm")
        self.assertEqual(
            gemma_trace.manual_validation_selected_listing["title"],
            "Senior Product Manager",
        )
        self.assertTrue(gemma_trace.manual_validation_detail_signals["title_present"])
        self.assertEqual(gemma_trace.manual_validation_salvage_attempts[0]["source"], "embedded_data")
        self.assertTrue(gemma_trace.final_evidence_persisted)
        self.assertEqual(gemma_trace.final_evidence_ref_hash, "fedcba9876")
        self.assertEqual(gemma_trace.final_evidence_confirmation_verdict, "contradicted_by_evidence")
        self.assertFalse(gemma_trace.final_evidence_confirmation_agrees)
        self.assertTrue(gemma_trace.final_evidence_confirmation_contradiction)
        self.assertEqual(
            gemma_trace.final_evidence_confirmation_recommended_action,
            "try_visible_search_with_broader_query_once",
        )
        self.assertTrue(gemma_trace.final_snapshot_persisted)
        self.assertEqual(gemma_trace.final_snapshot_capture_reason, "detail_page_loaded_but_content_missing")
        self.assertEqual(gemma_trace.final_snapshot_path, "/tmp/final.jpg")
        self.assertEqual(gemma_trace.final_snapshot_ref_hash, "abc123def4")
        self.assertEqual(gemma_trace.final_snapshot_log_ref, "/tmp/run.log:42")
        self.assertTrue(gemma_trace.zero_candidate_route_recovery_attempted)
        self.assertEqual(gemma_trace.zero_candidate_route_recovery_outcome, "alternate_route")
        self.assertTrue(gemma_trace.mcp_contention_retry_attempted)
        self.assertEqual(gemma_trace.mcp_contention_retry_count, 1)
        self.assertTrue(gemma_trace.browserless_promoted_early)
        self.assertEqual(packet_trace.app_version, APP_VERSION)
        self.assertEqual(packet_trace.git_sha, _current_app_git_sha())
        self.assertEqual(packet_trace.result_class, "blocked_runtime_or_logic")
        self.assertEqual(packet_trace.routing_handoff_result, "navigated")
        self.assertEqual(packet_trace.routing_origin_url, "https://www.wsib.ca/en/careers")
        self.assertTrue(packet_trace.routed_surface_restore_before_planner)
        self.assertEqual(packet_trace.routed_surface_restore_before_planner_reason, "marketing_editorial_page")
        self.assertEqual(packet_trace.routed_surface_restore_before_planner_url, "https://www.wsib.ca/en/careers")
        self.assertEqual(packet_trace.effective_surface_mode, "same_origin_frame")
        self.assertTrue(packet_trace.discovery_decision_overridden)
        self.assertEqual(packet_trace.discovery_last_invalid_reason, "target_rejected_by_policy")
        self.assertEqual(packet_trace.listing_collection_mode_last, "routed_surface_search")
        self.assertEqual(packet_trace.post_route_ats_pivot_reason, "workday_target")
        self.assertEqual(packet_trace.recovered_ats_target, "https://oh.wd3.myworkdayjobs.com/OH")
        self.assertEqual(packet_trace.recovered_ats_platform, "Workday")
        self.assertEqual(packet_trace.board_recovery_candidate_snippet_available_count, 1)
        self.assertTrue(packet_trace.board_recovery_llm_attempted)
        self.assertEqual(packet_trace.board_recovery_llm_decision, "accept_candidate")
        self.assertEqual(packet_trace.frontend_provider, "Phenom")
        self.assertEqual(packet_trace.slug_source, "embedded_url")
        self.assertTrue(packet_trace.direct_api_pivot_used)
        self.assertTrue(packet_trace.direct_job_link_ats_attempted)
        self.assertTrue(packet_trace.network_detection_attempted)
        self.assertEqual(
            packet_trace.career_page_early_planner_reason,
            "routed_surface_underperforming_after_zero_candidate_recovery",
        )
        self.assertEqual(packet_trace.routed_surface_unused_matched_actions, ["job_function:Product", "search:Product Manager"])
        self.assertEqual(packet_trace.discovery_planner_surface_belief, "search_results")
        self.assertEqual(packet_trace.discovery_phase_timings_ms, {"context_build": 8, "llm_invoke": 44, "action_execute": 18})
        self.assertEqual(packet_trace.discovery_planner_llm_calls[0]["phase"], "discovery_planner")
        self.assertEqual(packet_trace.discovery_planner_llm_calls[0]["timeout_seconds"], 120)
        self.assertTrue(packet_trace.discovery_replan_attempted)
        self.assertEqual(packet_trace.discovery_replan_trigger_reason, "target_rejected_by_policy")
        self.assertTrue(packet_trace.discovery_replan_planner_bypassed)
        self.assertEqual(packet_trace.discovery_replan_selected_action, "use_search_field")
        self.assertTrue(packet_trace.discovery_recovery_shortcut_used)
        self.assertEqual(
            packet_trace.discovery_recovery_shortcut_reason,
            "recovered_hub_search_visible_and_exhausted_categories",
        )
        self.assertEqual(packet_trace.discovery_recovery_shortcut_action, "use_search_field")
        self.assertEqual(packet_trace.discovery_last_filter_type, "job_function")
        self.assertEqual(packet_trace.listing_urls_skipped_location, 2)
        self.assertEqual(packet_trace.browserless_runtime_unhealthy_count, 2)
        self.assertEqual(packet_trace.playwright_mcp_runtime_unhealthy_count, 1)
        self.assertEqual(packet_trace.validated_captures, 3)
        self.assertEqual(packet_trace.duplicate_skips, 1)
        self.assertEqual(packet_trace.duplicates_skipped_pre_detail, 1)
        self.assertEqual(packet_trace.planner_blocked_action_reason, "workday_detail_mode_board_navigation_blocked")
        self.assertEqual(packet_trace.planner_target_kind, "board_url")
        self.assertEqual(packet_trace.planner_repeated_target_count, 2)
        self.assertEqual(packet_trace.detail_fetch_attempted, 2)
        self.assertEqual(packet_trace.detail_fetch_succeeded, 1)
        self.assertEqual(packet_trace.detail_fetch_failed, 1)
        self.assertTrue(packet_trace.detail_enrichment_budget_exhausted)
        self.assertTrue(packet_trace.detail_salvage_attempted)
        self.assertTrue(packet_trace.detail_salvage_used)
        self.assertEqual(packet_trace.detail_salvage_source, "embedded_data")
        self.assertEqual(
            packet_trace.detail_navigation_targets_exhausted,
            ["https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"],
        )
        self.assertEqual(packet_trace.manual_validation_evidence_summary["final_surface_title"], "Join our team")
        self.assertEqual(packet_trace.manual_validation_query_observations[0]["result_state"], "no_visible_results")
        self.assertEqual(packet_trace.manual_validation_link_samples[0]["text"], "Why WSIB")
        self.assertEqual(packet_trace.manual_validation_action_samples[0]["target"], "Join our team")
        self.assertEqual(
            packet_trace.manual_validation_detail_signals["url"],
            "https://sanofi.wd3.myworkdayjobs.com/job/Toronto-ON/Senior-Product-Manager_R12345",
        )
        self.assertTrue(packet_trace.final_snapshot_persisted)
        self.assertEqual(
            packet_trace.final_snapshot_url,
            "https://sanofi.wd3.myworkdayjobs.com/job/Toronto-ON/Senior-Product-Manager_R12345",
        )
        self.assertEqual(packet_trace.final_snapshot_log_line, 42)
        self.assertTrue(packet_trace.zero_candidate_route_recovery_used)
        self.assertEqual(packet_trace.zero_candidate_route_recovery_strategy, "click_category_link")
        self.assertTrue(packet_trace.mcp_contention_retry_attempted)

    def test_merge_metrics_accumulates_new_llm_telemetry_fields(self) -> None:
        merged = _merge_metrics(
            [
                {
                    **_empty_metrics(),
                    "git_sha": "aaa111",
                    "planner_candidate_actions": [{"action": "extract", "target": "main"}],
                    "planner_phase_timings_ms": {"context_build": 10},
                    "planner_llm_calls": [{"phase": "planner", "step": 1, "prompt_tokens": 12, "output_tokens": 4, "backend": "ollama", "model": "your-local-curator-model"}],
                    "planner_blocked_action_reason": "workday_detail_mode_board_navigation_blocked",
                    "planner_target_kind": "board_url",
                    "planner_repeated_target_count": 1,
                    "detail_fetch_attempted": 1,
                    "detail_fetch_succeeded": 1,
                    "detail_surface_provider": "Ashby",
                    "detail_fallback_mode": "ats_api_browser_detail",
                    "detail_salvage_attempted": True,
                    "detail_salvage_used": True,
                    "detail_salvage_source": "visible_structured_region",
                    "detail_navigation_targets_exhausted": ["https://example.com/jobs/board"],
                    "manual_validation_evidence_summary": {"blocked_reason": "no_jobs_visible_on_surface"},
                    "manual_validation_query_observations": [{"query": "Product Manager", "result_state": "no_visible_results"}],
                    "manual_validation_link_samples": [{"text": "Why Example", "rejection_reason": "marketing_editorial_page"}],
                    "manual_validation_action_samples": [{"action": "click_category_link", "target": "Product", "outcome": "rejected_pre_llm"}],
                    "manual_validation_stagnation_samples": [{"before_url": "https://example.com/careers", "after_url": "https://example.com/careers"}],
                    "manual_validation_selected_listing": {"title": "Product Manager", "url": "https://example.com/jobs/1"},
                    "manual_validation_detail_signals": {"title_present": True},
                    "manual_validation_salvage_attempts": [{"source": "visible_structured_region", "candidate_count": 1, "used": True}],
                    "final_evidence_persisted": True,
                    "final_evidence_manifest_path": "/tmp/one-evidence.json",
                    "final_evidence_ref_hash": "bbbbaaaacc",
                    "final_evidence_capture_reason": "no_jobs_visible_on_surface",
                    "final_evidence_confirmation_attempted": True,
                    "final_evidence_confirmation_verdict": "confirmed_no_jobs_visible",
                    "final_evidence_confirmation_agrees": True,
                    "final_evidence_confirmation_contradiction": False,
                    "final_evidence_confirmation_recommended_action": "stop_with_no_jobs_visible_on_surface",
                    "final_snapshot_persisted": True,
                    "final_snapshot_path": "/tmp/one.jpg",
                    "final_snapshot_ref_hash": "aaaabbbbcc",
                    "final_snapshot_capture_reason": "no_jobs_visible_on_surface",
                    "final_snapshot_log_path": "/tmp/one.log",
                    "final_snapshot_log_line": 10,
                    "final_snapshot_log_ref": "/tmp/one.log:10",
                    "duplicates_skipped_pre_detail": 1,
                    "discovery_planner_candidate_actions": [{"action": "click_category_link", "target": "Product"}],
                    "discovery_planner_query_variants_tried": [{"query": "Product Manager", "type": "role"}],
                    "discovery_planner_llm_calls": [{"phase": "discovery_planner", "step": 1, "prompt_tokens": 9, "output_tokens": 3, "backend": "ollama", "model": "your-local-curator-model"}],
                    "discovery_planner_missed_opportunity_flags": ["visible_profile_matched_filter_unused"],
                    "discovery_candidate_rejection_breakdown_pre_llm": {"title_missing_profile_include": 2},
                    "discovery_phase_timings_ms": {"llm_invoke": 40},
                    "routed_surface_unused_matched_actions": ["job_function:Product"],
                    "discovery_replan_attempted": True,
                    "discovery_replan_trigger_reason": "target_rejected_by_policy",
                    "discovery_replan_planner_bypassed": True,
                    "discovery_replan_selected_action": "use_search_field",
                    "discovery_recovery_shortcut_used": True,
                    "discovery_recovery_shortcut_reason": "recovered_hub_search_visible_and_exhausted_categories",
                    "discovery_recovery_shortcut_action": "use_search_field",
                    "browserless_runtime_unhealthy_count": 1,
                    "playwright_mcp_runtime_unhealthy_count": 0,
                    "validated_captures": 1,
                    "duplicate_skips": 0,
                    "board_recovery_candidate_count": 1,
                    "board_recovery_candidate_snippet_available_count": 1,
                    "board_recovery_target_accepted": True,
                    "board_recovery_target_kind": "board_surface",
                    "board_recovery_llm_attempted": True,
                    "board_recovery_llm_invoked": True,
                    "board_recovery_llm_decision": "accept_candidate",
                    "board_recovery_llm_reason": "Canonical careers jobs page.",
                    "board_recovery_llm_selected_url": "https://example.com/careers/jobs",
                    "board_recovery_llm_candidate_count": 2,
                    "board_recovery_prefer_current_surface": False,
                    "routing_origin_url": "https://example.com/careers",
                    "routed_surface_restore_before_planner": True,
                    "routed_surface_restore_before_planner_reason": "marketing_editorial_page",
                    "routed_surface_restore_before_planner_url": "https://example.com/careers",
                },
                {
                    **_empty_metrics(),
                    "git_sha": "bbb222",
                    "planner_candidate_actions": [{"action": "snapshot", "target": ""}],
                    "planner_phase_timings_ms": {"llm_invoke": 20},
                    "planner_llm_calls": [{"phase": "planner", "step": 2, "prompt_tokens": 10, "output_tokens": 2, "backend": "ollama", "model": "your-local-curator-model"}],
                    "planner_repeated_target_count": 2,
                    "detail_fetch_attempted": 2,
                    "detail_fetch_failed": 2,
                    "detail_enrichment_budget_exhausted": True,
                    "detail_fallback_guard_triggered": True,
                    "detail_fallback_terminal_reason": "ats_detail_fallback_loop_blocked",
                    "detail_navigation_targets_exhausted": ["https://example.com/jobs/board", "https://example.com/jobs/detail"],
                    "manual_validation_evidence_summary": {"blocked_reason": "routed_search_exhausted_no_relevant_jobs"},
                    "manual_validation_query_observations": [{"query": "Product Manager CA", "result_state": "no_visible_results"}],
                    "manual_validation_link_samples": [{"text": "Careers Blog", "rejection_reason": "marketing_editorial_page"}],
                    "manual_validation_action_samples": [{"action": "use_search_field", "target": "Product Manager CA", "outcome": "ineffective"}],
                    "manual_validation_stagnation_samples": [{"before_url": "https://example.com/careers", "after_url": "https://example.com/careers/search"}],
                    "manual_validation_selected_listing": {"title": "Senior Product Manager", "url": "https://example.com/jobs/2"},
                    "manual_validation_detail_signals": {"location_present": True},
                    "manual_validation_salvage_attempts": [{"source": "embedded_data", "candidate_count": 2, "used": False}],
                    "final_evidence_persisted": False,
                    "final_evidence_ref_hash": "",
                    "final_evidence_capture_reason": "evidence_capture_unavailable",
                    "final_evidence_confirmation_attempted": False,
                    "final_evidence_confirmation_verdict": "",
                    "final_evidence_confirmation_agrees": False,
                    "final_evidence_confirmation_contradiction": False,
                    "final_evidence_confirmation_recommended_action": "",
                    "final_snapshot_persisted": False,
                    "final_snapshot_ref_hash": "",
                    "final_snapshot_capture_reason": "snapshot_capture_unavailable",
                    "final_snapshot_url": "https://example.com/careers/search",
                    "final_snapshot_title": "Example Search",
                    "final_snapshot_log_path": "",
                    "final_snapshot_log_line": 0,
                    "final_snapshot_log_ref": "",
                    "discovery_planner_candidate_actions": [{"action": "use_search_field", "target": "Product Manager CA"}],
                    "discovery_planner_query_variants_tried": [{"query": "Product Manager CA", "type": "location_augmented"}],
                    "discovery_planner_llm_calls": [{"phase": "discovery_planner", "step": 2, "prompt_tokens": 11, "output_tokens": 5, "backend": "ollama", "model": "your-local-curator-model"}],
                    "discovery_planner_missed_opportunity_flags": ["ats_target_detected_but_not_pivoted"],
                    "discovery_candidate_rejection_breakdown_pre_llm": {"title_excluded_by_profile": 1},
                    "discovery_phase_timings_ms": {"action_execute": 15},
                    "routed_surface_unused_matched_actions": ["search:Product Manager CA"],
                    "discovery_replan_attempted": True,
                    "discovery_replan_trigger_reason": "known_visited_routing_target",
                    "discovery_replan_selected_action": "scroll",
                    "browserless_runtime_unhealthy_count": 0,
                    "playwright_mcp_runtime_unhealthy_count": 2,
                    "validated_captures": 2,
                    "duplicate_skips": 1,
                    "provider_unavailable_detected": True,
                    "provider_unavailable_reason": "workday_maintenance_page",
                    "provider_unavailable_url": "https://community.workday.com/maintenance-page",
                    "board_recovery_candidate_count": 2,
                    "board_recovery_candidate_snippet_available_count": 1,
                    "board_recovery_llm_attempted": True,
                    "board_recovery_llm_candidate_count": 1,
                    "board_recovery_prefer_current_surface": True,
                },
            ]
        )

        self.assertEqual(len(merged["planner_candidate_actions"]), 2)
        self.assertEqual(merged["planner_phase_timings_ms"], {"context_build": 10, "llm_invoke": 20})
        self.assertEqual(len(merged["planner_llm_calls"]), 2)
        self.assertEqual(merged["planner_llm_calls"][0]["backend"], "ollama")
        self.assertEqual(merged["planner_blocked_action_reason"], "workday_detail_mode_board_navigation_blocked")
        self.assertEqual(merged["planner_target_kind"], "board_url")
        self.assertEqual(merged["git_sha"], "multiple")
        self.assertEqual(merged["detail_surface_provider"], "Ashby")
        self.assertEqual(merged["detail_fallback_mode"], "ats_api_browser_detail")
        self.assertTrue(merged["detail_fallback_guard_triggered"])
        self.assertEqual(merged["detail_fallback_terminal_reason"], "ats_detail_fallback_loop_blocked")
        self.assertTrue(merged["detail_salvage_attempted"])
        self.assertTrue(merged["detail_salvage_used"])
        self.assertEqual(merged["detail_salvage_source"], "visible_structured_region")
        self.assertEqual(
            merged["detail_navigation_targets_exhausted"],
            ["https://example.com/jobs/board", "https://example.com/jobs/detail"],
        )
        self.assertEqual(merged["manual_validation_evidence_summary"]["blocked_reason"], "routed_search_exhausted_no_relevant_jobs")
        self.assertEqual(len(merged["manual_validation_query_observations"]), 2)
        self.assertEqual(merged["manual_validation_link_samples"][0]["text"], "Why Example")
        self.assertEqual(merged["manual_validation_action_samples"][1]["action"], "use_search_field")
        self.assertEqual(len(merged["manual_validation_stagnation_samples"]), 2)
        self.assertEqual(merged["manual_validation_selected_listing"]["title"], "Senior Product Manager")
        self.assertTrue(merged["manual_validation_detail_signals"]["location_present"])
        self.assertEqual(len(merged["manual_validation_salvage_attempts"]), 2)
        self.assertTrue(merged["final_evidence_persisted"])
        self.assertEqual(merged["final_evidence_manifest_path"], "/tmp/one-evidence.json")
        self.assertEqual(merged["final_evidence_ref_hash"], "bbbbaaaacc")
        self.assertEqual(merged["final_evidence_confirmation_verdict"], "confirmed_no_jobs_visible")
        self.assertTrue(merged["final_evidence_confirmation_agrees"])
        self.assertEqual(
            merged["final_evidence_confirmation_recommended_action"],
            "stop_with_no_jobs_visible_on_surface",
        )
        self.assertTrue(merged["final_snapshot_persisted"])
        self.assertEqual(merged["final_snapshot_path"], "/tmp/one.jpg")
        self.assertEqual(merged["final_snapshot_ref_hash"], "aaaabbbbcc")
        self.assertEqual(merged["final_snapshot_capture_reason"], "snapshot_capture_unavailable")
        self.assertEqual(merged["final_snapshot_url"], "https://example.com/careers/search")
        self.assertEqual(merged["final_snapshot_title"], "Example Search")
        self.assertEqual(merged["final_snapshot_log_path"], "/tmp/one.log")
        self.assertEqual(merged["final_snapshot_log_line"], 10)
        self.assertEqual(merged["final_snapshot_log_ref"], "/tmp/one.log:10")
        self.assertTrue(merged["provider_unavailable_detected"])
        self.assertEqual(merged["provider_unavailable_reason"], "workday_maintenance_page")
        self.assertEqual(merged["board_recovery_candidate_count"], 3)
        self.assertEqual(merged["board_recovery_candidate_snippet_available_count"], 2)
        self.assertTrue(merged["board_recovery_llm_attempted"])
        self.assertTrue(merged["board_recovery_llm_invoked"])
        self.assertEqual(merged["board_recovery_llm_decision"], "accept_candidate")
        self.assertEqual(merged["board_recovery_llm_reason"], "Canonical careers jobs page.")
        self.assertEqual(merged["board_recovery_llm_selected_url"], "https://example.com/careers/jobs")
        self.assertEqual(merged["board_recovery_llm_candidate_count"], 3)
        self.assertTrue(merged["board_recovery_prefer_current_surface"])
        self.assertEqual(merged["routing_origin_url"], "https://example.com/careers")
        self.assertTrue(merged["routed_surface_restore_before_planner"])
        self.assertEqual(merged["routed_surface_restore_before_planner_reason"], "marketing_editorial_page")
        self.assertEqual(merged["routed_surface_restore_before_planner_url"], "https://example.com/careers")
        self.assertEqual(merged["planner_repeated_target_count"], 3)
        self.assertEqual(merged["detail_fetch_attempted"], 3)
        self.assertEqual(merged["detail_fetch_succeeded"], 1)
        self.assertEqual(merged["detail_fetch_failed"], 2)
        self.assertTrue(merged["detail_enrichment_budget_exhausted"])
        self.assertEqual(len(merged["discovery_planner_candidate_actions"]), 2)
        self.assertEqual(
            merged["discovery_planner_query_variants_tried"],
            [
                {"query": "Product Manager", "type": "role"},
                {"query": "Product Manager CA", "type": "location_augmented"},
            ],
        )
        self.assertIn("visible_profile_matched_filter_unused", merged["discovery_planner_missed_opportunity_flags"])
        self.assertEqual(
            merged["discovery_candidate_rejection_breakdown_pre_llm"],
            {"title_missing_profile_include": 2, "title_excluded_by_profile": 1},
        )
        self.assertEqual(merged["discovery_phase_timings_ms"], {"llm_invoke": 40, "action_execute": 15})
        self.assertEqual(len(merged["discovery_planner_llm_calls"]), 2)
        self.assertEqual(merged["discovery_planner_llm_calls"][1]["model"], "your-local-curator-model")
        self.assertEqual(
            merged["routed_surface_unused_matched_actions"],
            ["job_function:Product", "search:Product Manager CA"],
        )
        self.assertTrue(merged["discovery_replan_attempted"])
        self.assertEqual(merged["discovery_replan_trigger_reason"], "known_visited_routing_target")
        self.assertTrue(merged["discovery_replan_planner_bypassed"])
        self.assertEqual(merged["discovery_replan_selected_action"], "scroll")
        self.assertTrue(merged["discovery_recovery_shortcut_used"])
        self.assertEqual(
            merged["discovery_recovery_shortcut_reason"],
            "recovered_hub_search_visible_and_exhausted_categories",
        )
        self.assertEqual(merged["discovery_recovery_shortcut_action"], "use_search_field")
        self.assertEqual(merged["browserless_runtime_unhealthy_count"], 1)
        self.assertEqual(merged["playwright_mcp_runtime_unhealthy_count"], 2)
        self.assertEqual(merged["validated_captures"], 3)
        self.assertEqual(merged["duplicate_skips"], 1)
        self.assertEqual(merged["duplicates_skipped_pre_detail"], 1)

    def test_effective_surface_links_collect_same_origin_frame_items(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        class FramedSurfacePage:
            def run_code_text(self, code: str) -> str:
                if '"action":"links"' in code:
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "items": [
                                {
                                    "href": "https://erecruit.wsib.on.ca/job/123",
                                    "text": "Senior IT Project Manager (IT Infrastructure)",
                                    "surface_kind": "same_origin_frame",
                                    "frame_url": "https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL",
                                }
                            ],
                        }
                    )
                return ""

        items = backend._effective_surface_links(FramedSurfacePage(), metrics=metrics, limit=20)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "Senior IT Project Manager (IT Infrastructure)")
        self.assertEqual(metrics["effective_surface_mode"], "same_origin_frame")
        self.assertEqual(metrics["effective_surface_frame_count"], 1)

    def test_effective_surface_links_record_smart_link_metrics(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        class SmartLinksPage:
            def run_code_text(self, code: str) -> str:
                if '"action":"links"' in code:
                    return json.dumps(
                        {
                            "items": [
                                {
                                    "href": "https://jobs.example.com/pm",
                                    "text": "[Senior Product Manager] Apply",
                                    "surface_kind": "top_document",
                                }
                            ],
                            "generic_label_count": 3,
                            "context_enriched_count": 1,
                            "meaningful_link_count": 1,
                        }
                    )
                return ""

        items = backend._effective_surface_links(SmartLinksPage(), metrics=metrics, limit=20)

        self.assertEqual(items[0]["text"], "[Senior Product Manager] Apply")
        self.assertEqual(metrics["effective_surface_generic_label_count_last"], 3)
        self.assertEqual(metrics["effective_surface_context_enriched_count_last"], 1)
        self.assertEqual(metrics["effective_surface_meaningful_link_count_last"], 1)

    def test_routed_surface_preflight_click_exposes_listing_candidates(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["discovery_collection_mode"] = "routed_surface"
        packet = {"packet_id": "wsib-preflight", "packet_type": "career_page", "target_url": "https://erecruit.wsib.on.ca/PSHREXTP/start.html"}

        class RoutedPortalPage:
            def __init__(self) -> None:
                self.opened = False

            def run_code_text(self, code: str) -> str:
                if '"action":"signature"' in code:
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "visible_link_count": 0 if not self.opened else 1,
                            "has_job_container": self.opened,
                        }
                    )
                if '"action":"controls"' in code:
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "buttons": ["Search Jobs"],
                            "search_inputs": [],
                        }
                    )
                if '"action":"links"' in code and '"scoped_links"' not in code:
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "items": ([] if not self.opened else [
                                {
                                    "href": "https://erecruit.wsib.on.ca/job/123",
                                    "text": "Senior IT Project Manager (IT Infrastructure)",
                                    "surface_kind": "same_origin_frame",
                                    "frame_url": "https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL",
                                }
                            ]),
                        }
                    )
                if '"action":"scoped_links"' in code:
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "items": ([] if not self.opened else [
                                {
                                    "href": "https://erecruit.wsib.on.ca/job/123",
                                    "text": "Senior IT Project Manager (IT Infrastructure)",
                                    "surface_kind": "same_origin_frame",
                                    "frame_url": "https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL",
                                }
                            ]),
                        }
                    )
                if '"action":"click_text"' in code:
                    self.opened = True
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "clicked": True,
                            "target": "Search Jobs",
                            "surface_kind": "same_origin_frame",
                        }
                    )
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return "https://erecruit.wsib.on.ca/PSHREXTP/start.html"

            def title(self) -> str:
                return "Applicant Home"

        batch, stop_reason, collection_mode = backend._collect_career_page_listing_candidates(
            RoutedPortalPage(),
            packet,
            metrics=metrics,
            target_total=5,
            raw_seen_urls=set(),
            seen_listing_identities=set(),
            backend_name="browserless_v2",
        )

        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0].href, "https://erecruit.wsib.on.ca/job/123")
        self.assertEqual(collection_mode, "routed_surface")
        self.assertEqual(stop_reason, "collected")
        self.assertEqual(metrics["routed_surface_preflight_action"], "provider:click:Search Jobs")
        self.assertEqual(metrics["effective_surface_mode"], "same_origin_frame")
        self.assertEqual(metrics["frontend_provider"], "PeopleSoft")
        self.assertEqual(metrics["frontend_provider_strategy"], "peoplesoft_hcm_browser")

    def test_fragment_only_careers_home_is_rejected_as_landing_page_imposter(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        capture = ScrapedJobCapture(
            source="Wsib",
            external_id="careers#summerstudent",
            title="Careers at the WSIB",
            company="Wsib",
            location="",
            posted_date=None,
            job_url="https://www.wsib.ca/en/careers#summerstudent",
            raw_description=("Careers at the WSIB join us and learn about our workplace, benefits, and values. " * 30).strip(),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            priority=False,
            source_url="https://www.wsib.ca/en/careers",
        )

        quality = backend._validate_capture(
            capture,
            current_url=capture.job_url,
            notes=[],
            body_text=capture.raw_description,
            packet={"packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
        )

        self.assertFalse(quality.valid)
        self.assertIn("landing_page_impersonating_job", quality.errors)

    def test_collect_career_page_listing_candidates_attempts_zero_candidate_route_recovery(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "career-portal-zero-candidate",
            "packet_type": "career_page",
            "target_url": "https://example.com/careers",
        }
        metrics = _empty_metrics()
        metrics["discovery_collection_mode"] = "routed_surface"

        candidate = ListingCandidate(href="https://example.com/jobs/123", text="Senior Product Manager", identity="job-123")

        with patch.object(
            backend,
            "_collect_routed_surface_listing_candidates",
            side_effect=[([], "routed_surface"), ([candidate], "routed_surface")],
        ), patch.object(
            backend,
            "_attempt_zero_candidate_route_recovery",
            side_effect=lambda *args, **kwargs: metrics.update(
                {
                    "zero_candidate_route_recovery_attempted": True,
                    "zero_candidate_route_recovery_used": True,
                    "zero_candidate_route_recovery_outcome": "alternate_route",
                    "zero_candidate_route_recovery_strategy": "click_category_link",
                }
            )
            or True,
        ):
            batch, stop_reason, collection_mode = backend._collect_career_page_listing_candidates(
                object(),
                packet,
                metrics=metrics,
                target_total=5,
                raw_seen_urls=set(),
                seen_listing_identities=set(),
                backend_name="browserless_v2",
            )

        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0].href, "https://example.com/jobs/123")
        self.assertEqual(stop_reason, "collected")
        self.assertEqual(collection_mode, "routed_surface")
        self.assertTrue(metrics["zero_candidate_route_recovery_attempted"])
        self.assertTrue(metrics["zero_candidate_route_recovery_used"])
        self.assertEqual(metrics["zero_candidate_route_recovery_outcome"], "alternate_route")
        self.assertEqual(metrics["zero_candidate_route_recovery_strategy"], "click_category_link")

    def test_zero_candidate_route_recovery_prefers_peoplesoft_search_jobs(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "wsib-zero-recovery",
            "packet_type": "career_page",
            "target_url": "https://www.wsib.ca/en/careers",
        }
        metrics = _empty_metrics()

        class RoutedPortalPage:
            def current_url(self) -> str:
                return "https://erecruit.wsib.on.ca/PSHREXTP/start.html"

            def frame_urls(self) -> list[str]:
                return ["https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL"]

            def run_code_text(self, code: str) -> str:
                if '"action":"click_text"' in code:
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "clicked": True,
                            "target": "Search Jobs",
                            "surface_kind": "same_origin_frame",
                        }
                    )
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

        used = backend._attempt_zero_candidate_route_recovery(
            RoutedPortalPage(),
            packet,
            metrics=metrics,
            backend_name="browserless_v2",
        )

        self.assertTrue(used)
        self.assertTrue(metrics["zero_candidate_route_recovery_attempted"])
        self.assertTrue(metrics["zero_candidate_route_recovery_used"])
        self.assertEqual(metrics["zero_candidate_route_recovery_outcome"], "provider_routed_surface")
        self.assertEqual(metrics["zero_candidate_route_recovery_strategy"], "provider_open_search_jobs")
        self.assertEqual(metrics["frontend_provider"], "PeopleSoft")
        self.assertEqual(metrics["frontend_provider_strategy"], "peoplesoft_hcm_browser")
        self.assertTrue(metrics["provider_frame_detected"])
        self.assertTrue(metrics["provider_frame_switch_used"])
        self.assertTrue(metrics["provider_open_search_used"])
        self.assertEqual(metrics["provider_open_search_outcome"], "click_text")

    def test_peoplesoft_applicant_home_does_not_fallback_to_blank_search_submit(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "wsib-applicant-home",
            "packet_type": "career_page",
            "target_url": "https://www.wsib.ca/en/careers",
        }
        metrics = _empty_metrics()
        metrics["discovery_collection_mode"] = "routed_surface"

        class ApplicantHomePage:
            def current_url(self) -> str:
                return "https://erecruit.wsib.on.ca/PSHREXTP/start.html"

            def frame_urls(self) -> list[str]:
                return ["https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL"]

            def title(self) -> str:
                return "Applicant Home"

            def body_text(self) -> str:
                return "Applicant Home Search Jobs My Applications"

            def run_code_text(self, code: str) -> str:
                if '"action":"signature"' in code:
                    return json.dumps(
                        {
                            "effective_surface_mode": "same_origin_frame",
                            "effective_surface_frame_count": 1,
                            "visible_link_count": 0,
                            "meaningful_link_count": 0,
                            "has_job_container": False,
                        }
                    )
                if '"action":"click_text"' in code:
                    return json.dumps({"clicked": False, "target": "Search Jobs"})
                if '"action":"peoplesoft_open_search"' in code:
                    return json.dumps({"clicked": False, "target": "Search Jobs", "method": ""})
                if '"action":"search_submit"' in code:
                    raise AssertionError("blank provider search submit should not run on Applicant Home")
                if '"action":"controls"' in code:
                    return json.dumps({"buttons": ["Search Jobs"], "search_inputs": []})
                if '"action":"links"' in code or '"action":"scoped_links"' in code:
                    return json.dumps({"items": []})
                return ""

        used = backend._attempt_zero_candidate_route_recovery(
            ApplicantHomePage(),
            packet,
            metrics=metrics,
            backend_name="browserless_v2",
        )

        self.assertFalse(used)
        self.assertEqual(metrics["provider_landing_state"], "applicant_home")
        self.assertEqual(metrics["provider_open_results_outcome"], "landing_state_requires_open_results")
        self.assertEqual(metrics["provider_open_search_outcome"], "landing_state_requires_open_results")

    def test_collect_peoplesoft_listing_candidates_builds_actionable_controls(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "wsib-peoplesoft-candidates",
            "packet_type": "career_page",
            "target_url": "https://www.wsib.ca/en/careers",
        }
        metrics = _empty_metrics()
        metrics["frontend_provider"] = "PeopleSoft"
        metrics["frontend_provider_strategy"] = "peoplesoft_hcm_browser"

        class PeopleSoftResultsPage:
            def current_url(self) -> str:
                return "https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL"

            def run_code_text(self, code: str) -> str:
                if '"action":"peoplesoft_candidates"' in code:
                    return json.dumps(
                        [
                            {
                                "text": "Market Access Manager",
                                "control_id": "SCH_JOB_TITLE$0",
                                "href": "",
                            }
                        ]
                    )
                return ""

        batch = backend._collect_peoplesoft_listing_candidates(
            PeopleSoftResultsPage(),
            packet,
            metrics=metrics,
            max_urls=5,
            seen_urls=set(),
            seen_identities=set(),
        )

        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0].text, "Market Access Manager")
        self.assertTrue(batch[0].href.startswith("peoplesoft-action://"))
        self.assertEqual(metrics["provider_candidate_mode"], "action_controls")

    def test_collect_peoplesoft_listing_candidates_falls_back_to_effective_surface_links(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "wsib-peoplesoft-link-fallback",
            "packet_type": "career_page",
            "target_url": "https://www.wsib.ca/en/careers",
        }
        metrics = _empty_metrics()
        metrics["frontend_provider"] = "PeopleSoft"
        metrics["frontend_provider_strategy"] = "peoplesoft_hcm_browser"

        class PeopleSoftResultsPage:
            def current_url(self) -> str:
                return "https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL"

            def run_code_text(self, code: str) -> str:
                if '"action":"peoplesoft_candidates"' in code:
                    return json.dumps([])
                return ""

        with patch.object(
            backend,
            "_effective_surface_links",
            return_value=[
                {
                    "href": "https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL?Page=HRS_APP_JBPST&PostingSeq=1",
                    "text": "Market Access Manager",
                }
            ],
        ):
            batch = backend._collect_peoplesoft_listing_candidates(
                PeopleSoftResultsPage(),
                packet,
                metrics=metrics,
                max_urls=5,
                seen_urls=set(),
                seen_identities=set(),
            )

        self.assertEqual(len(batch), 1)
        self.assertEqual(
            batch[0].href,
            "https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL?Page=HRS_APP_JBPST&PostingSeq=1",
        )

    def test_peoplesoft_surface_requires_strong_signals_even_if_metrics_are_polluted(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["frontend_provider"] = "PeopleSoft"
        metrics["frontend_provider_strategy"] = "peoplesoft_hcm_browser"

        class VeevaPage:
            def current_url(self) -> str:
                return "https://careers.veeva.com/job-search-results/"

            def frame_urls(self) -> list[str]:
                return []

            def html_text(self) -> str:
                return "<html><body><h1>Search Jobs</h1></body></html>"

        self.assertFalse(backend._looks_like_peoplesoft_hcm_surface(VeevaPage(), metrics=metrics))

    def test_attempt_listing_capture_supports_peoplesoft_action_candidates(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "wsib-peoplesoft-detail",
            "packet_type": "career_page",
            "target_url": "https://www.wsib.ca/en/careers",
        }
        metrics = _empty_metrics()
        candidate = ListingCandidate(
            href="peoplesoft-action://SCH_JOB_TITLE%240?source_url=https://erecruit.wsib.on.ca/PSHREXTP/start.html",
            text="Market Access Manager",
            identity="ps-job-0",
        )

        class FakeDetailPage:
            def __init__(self) -> None:
                self.navigated = []

            def navigate(self, url: str) -> None:
                self.navigated.append(url)

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def run_code_text(self, code: str) -> str:
                return json.dumps({"clicked": True})

            def close(self) -> None:
                return None

        class FakeRuntime:
            def __init__(self) -> None:
                self.page = FakeDetailPage()

            def new_page(self):
                return self.page

        capture = ScrapedJobCapture(
            source="Wsib",
            external_id="123",
            title="Market Access Manager",
            company="Wsib",
            location="Toronto, ON",
            posted_date=None,
            job_url="https://erecruit.wsib.on.ca/job/123",
            raw_description=("Responsibilities " * 120).strip(),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            priority=False,
            source_url=packet["target_url"],
        )

        with patch.object(backend, "_extract_from_current_page", return_value=(capture, None)):
            result_capture, blocked_reason = backend._attempt_listing_capture(
                candidate,
                index=1,
                browser=FakeRuntime(),
                packet=packet,
                metrics=metrics,
                backend_name="browserless_v2",
                detail_runtime=None,
                detail_backend_name=None,
                fallback_retry=0,
            )

        self.assertIsNotNone(result_capture)
        self.assertIsNone(blocked_reason)
        self.assertTrue(metrics["peoplesoft_action_navigation_used"])

    def test_execute_navigation_decision_rejects_self_navigation(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class SelfNavigationPage:
            def current_url(self) -> str:
                return "https://example.com/jobs/1/"

            def navigate(self, url: str) -> None:
                raise AssertionError("navigate should not be called for self-navigation")

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

        outcome = backend._execute_navigation_decision(
            SelfNavigationPage(),
            NavigationDecision(action="navigate", target="https://example.com/jobs/1", reason="retry", done=False, confidence=0.2),
            [],
            backend_name="playwright_mcp",
            step=1,
            packet={"packet_type": "manual_url", "target_url": "https://example.com/jobs/1/"},
            known_title="",
            known_company="",
            known_location="",
            search_recovery_attempts=0,
            metrics=_empty_metrics(),
        )

        self.assertEqual(outcome["status"], "invalid")
        self.assertEqual(outcome["reason"], "planner_attempted_self_navigation")

    def test_execute_navigation_decision_blocks_workday_detail_board_navigation(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class WorkdayDetailPage:
            def current_url(self) -> str:
                return "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

            def navigate(self, url: str) -> None:
                raise AssertionError("navigate should not be called for blocked Workday board navigation")

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

        metrics = _empty_metrics()
        metrics["planner_detail_mode"] = "workday_session_detail"
        metrics["planner_detail_board_url"] = "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"
        metrics["planner_detail_job_url"] = "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

        first = backend._execute_navigation_decision(
            WorkdayDetailPage(),
            NavigationDecision(action="navigate", target="https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers", reason="retry", done=False, confidence=1.0),
            [],
            backend_name="playwright_mcp",
            step=1,
            packet={"packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
            known_title="Senior Product Manager",
            known_company="Sanofi",
            known_location="Toronto, ON",
            search_recovery_attempts=0,
            metrics=metrics,
        )
        second = backend._execute_navigation_decision(
            WorkdayDetailPage(),
            NavigationDecision(action="navigate", target="https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers", reason="retry", done=False, confidence=1.0),
            [],
            backend_name="playwright_mcp",
            step=2,
            packet={"packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
            known_title="Senior Product Manager",
            known_company="Sanofi",
            known_location="Toronto, ON",
            search_recovery_attempts=0,
            metrics=metrics,
        )

        self.assertEqual(first["status"], "invalid")
        self.assertEqual(second["status"], "blocked")
        self.assertEqual(second["reason"], "repeated_board_navigation_during_detail")
        self.assertEqual(metrics["planner_blocked_action_reason"], "workday_detail_mode_board_navigation_blocked")
        self.assertEqual(metrics["planner_target_kind"], "board_url")
        self.assertIn(
            "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            metrics["detail_navigation_targets_exhausted"],
        )

    def test_execute_navigation_decision_blocks_ats_detail_fallback_board_navigation(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class AshbyDetailPage:
            def current_url(self) -> str:
                return "https://jobs.ashbyhq.com/1password/28a9a7e5-f8e7-4ce8-bbb6-1ccb59e6ac03"

            def navigate(self, url: str) -> None:
                raise AssertionError("navigate should not be called for blocked ATS detail fallback navigation")

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

        metrics = _empty_metrics()
        metrics["detail_fallback_mode"] = "ats_api_browser_detail"
        metrics["detail_surface_provider"] = "Ashby"
        metrics["planner_detail_board_url"] = "https://jobs.ashbyhq.com/1password"
        metrics["planner_detail_job_url"] = "https://jobs.ashbyhq.com/1password/28a9a7e5-f8e7-4ce8-bbb6-1ccb59e6ac03"

        with patch.object(backend, "_current_surface_detail_like", return_value=True):
            outcome = backend._execute_navigation_decision(
                AshbyDetailPage(),
                NavigationDecision(action="navigate", target="https://jobs.ashbyhq.com/1password", reason="retry", done=False, confidence=1.0),
                [],
                backend_name="playwright_mcp",
                step=1,
                packet={"packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password"},
                known_title="Partner Alliance Analyst",
                known_company="1Password",
                known_location="Remote",
                search_recovery_attempts=0,
                metrics=metrics,
            )

        self.assertEqual(outcome["status"], "blocked")
        self.assertEqual(outcome["reason"], "ats_detail_fallback_loop_blocked")
        self.assertTrue(metrics["detail_fallback_guard_triggered"])
        self.assertEqual(metrics["detail_fallback_terminal_reason"], "ats_detail_fallback_loop_blocked")
        self.assertEqual(metrics["planner_blocked_action_reason"], "ats_detail_fallback_board_navigation_blocked")

    def test_execute_navigation_decision_allows_in_page_click_during_ats_detail_fallback(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class AshbyDetailPage:
            def click_first_visible(self, selectors, timeout_ms: int):
                return selectors[0]

        metrics = _empty_metrics()
        metrics["detail_fallback_mode"] = "ats_api_browser_detail"
        metrics["detail_surface_provider"] = "Ashby"

        with patch.object(backend, "_planner_state_fingerprint", side_effect=["before", "after"]):
            outcome = backend._execute_navigation_decision(
                AshbyDetailPage(),
                NavigationDecision(action="click", target="button:has-text('Show more')", reason="expand", done=False, confidence=0.8),
                [],
                backend_name="playwright_mcp",
                step=1,
                packet={"packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/1password"},
                known_title="Partner Alliance Analyst",
                known_company="1Password",
                known_location="Remote",
                search_recovery_attempts=0,
                metrics=metrics,
            )

        self.assertEqual(outcome["status"], "ok")
        self.assertTrue(outcome["state_changed"])

    def test_run_navigation_planner_blocks_repeated_workday_board_navigation_from_llm(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class WorkdayDetailPage:
            def current_url(self) -> str:
                return "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

            def title(self) -> str:
                return "Senior Product Manager"

            def snapshot_text(self, max_chars: int) -> str:
                return "Senior Product Manager Sanofi Toronto, ON"

            def body_text(self) -> str:
                return "Responsibilities and qualifications"

            def navigate(self, url: str) -> None:
                raise AssertionError("planner should block board-root navigation before navigate() is called")

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

        context = NavigationContext(
            packet_id="workday-detail-loop",
            packet_type="career_page",
            target_url="https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            current_url="https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
            page_title="Senior Product Manager",
            snapshot_text="Senior Product Manager",
            header_text="Senior Product Manager",
            body_excerpt="Responsibilities and qualifications",
            known_title="Senior Product Manager",
            known_company="Sanofi",
            known_location="Toronto, ON",
            description_selector="main",
            surface_belief="detail_like",
            visible_evidence_summary={"detail_like_url": 1},
        )
        metrics = _empty_metrics()
        metrics["planner_detail_mode"] = "workday_session_detail"
        metrics["planner_detail_board_url"] = "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"
        metrics["planner_detail_job_url"] = context.current_url
        decision = NavigationDecision(
            action="navigate",
            target="https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            reason="return to the board and try again",
            done=False,
            confidence=1.0,
        )

        with patch.object(backend, "_check_bot_detection", return_value={"detected": False, "reason": "", "signals": []}), patch.object(
            backend,
            "_build_navigation_context",
            return_value=context,
        ), patch.object(
            backend,
            "_plan_navigation",
            side_effect=[
                Mock(decision=decision, failure_reason="", llm_invoked=True),
                Mock(decision=decision, failure_reason="", llm_invoked=True),
            ],
        ):
            result = backend._run_navigation_planner(
                WorkdayDetailPage(),
                {"packet_id": "workday-detail-loop", "packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
                notes=[],
                known_title="Senior Product Manager",
                known_company="Sanofi",
                known_location="Toronto, ON",
                description_selector="main",
                metrics=metrics,
                backend_name="playwright_mcp",
                fallback_retry=0,
                failure_reasons=["missing_or_short_description"],
            )

        self.assertIsNone(result["blocked_reason"])
        self.assertEqual(result["stop_reason"], "exhausted_navigation_target")
        self.assertEqual(metrics["planner_steps"], 2)
        self.assertEqual(metrics["planner_stop_reason"], "exhausted_navigation_target")
        self.assertEqual(metrics["planner_stop_reason_detail"], "detail_navigation_target_exhausted")
        self.assertEqual(metrics["planner_blocked_action_reason"], "detail_navigation_target_exhausted")
        self.assertEqual(metrics["planner_target_kind"], "board_url")
        self.assertEqual(metrics["planner_repeated_target_count"], 1)
        self.assertIn(
            "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            metrics["detail_navigation_targets_exhausted"],
        )
        self.assertEqual(
            metrics["planner_actions"],
            [
                {
                    "action": "navigate",
                    "target": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
                    "reason": "return to the board and try again",
                },
                {
                    "action": "navigate",
                    "target": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
                    "reason": "return to the board and try again",
                },
            ],
        )

    def test_extract_from_current_page_uses_detail_only_planner_for_workday_detail_mode(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["workday_detail_force_deterministic_only"] = True
        metrics["detail_surface_provider"] = "Workday"

        class SparseWorkdayDetailPage:
            def click_first_visible(self, selectors, timeout_ms):
                return None

            def extract_text_candidates(self, selectors):
                return []

            def body_text(self):
                return "Apply now"

            def current_url(self):
                return "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

            def title(self):
                return "Senior Product Manager"

            def first_text(self, selectors, timeout_ms=500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first:
                    return "Sanofi"
                return ""

            def read_text(self, selector, timeout_ms=750):
                return None

            def snapshot_text(self, max_chars):
                return "Apply now"

            def run_code_text(self, code):
                return json.dumps([])

        def fake_detail_planner(*args, **kwargs):
            planner_metrics = kwargs["metrics"]
            planner_metrics["planner_attempted"] = True
            planner_metrics["planner_invoked"] = True
            planner_metrics["planner_stop_reason"] = "repeated_action"
            planner_metrics["planner_stop_reason_detail"] = "planner_repeated_action"
            return {"blocked_reason": None, "candidates": [], "stop_reason": "repeated_action"}

        with patch.object(
            backend,
            "_run_navigation_planner",
            side_effect=fake_detail_planner,
        ):
            capture, blocked_reason = backend._extract_from_current_page(
                SparseWorkdayDetailPage(),
                {"packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
                fallback_url=None,
                metrics=metrics,
                backend_name="playwright_mcp",
                fallback_retry=0,
            )

        self.assertIsNone(capture)
        self.assertEqual(blocked_reason, "detail_page_loaded_but_content_missing")
        self.assertTrue(metrics["detail_planner_allowed"])
        self.assertTrue(metrics["detail_planner_invoked"])
        self.assertEqual(metrics["detail_planner_stop_reason"], "planner_repeated_action")
        self.assertTrue(metrics["detail_fallback_page_loaded_but_content_missing"])
        self.assertFalse(metrics["detail_fallback_description_ready"])
        self.assertEqual(metrics["detail_fallback_terminal_reason"], "detail_page_loaded_but_planner_exhausted")
        self.assertEqual(metrics["detail_fallback_degraded_reason"], "description_not_ready_after_hydration")
        self.assertEqual(
            metrics["manual_validation_selected_listing"]["title"],
            "Senior Product Manager",
        )
        self.assertEqual(
            metrics["manual_validation_detail_signals"]["url"],
            "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
        )

    def test_extract_from_current_page_bypasses_planner_for_workday_api_browser_detail_failure(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["detail_surface_provider"] = "Workday"
        metrics["detail_fallback_mode"] = "ats_api_browser_detail"

        class SparseWorkdayDetailPage:
            def click_first_visible(self, selectors, timeout_ms):
                return None

            def extract_text_candidates(self, selectors):
                return []

            def body_text(self):
                return "Apply now"

            def current_url(self):
                return "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

            def title(self):
                return "Senior Product Manager"

            def first_text(self, selectors, timeout_ms=500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first:
                    return "Sanofi"
                if "location" in first:
                    return "Toronto, ON"
                return ""

            def read_text(self, selector, timeout_ms=750):
                return None

            def snapshot_text(self, max_chars):
                return "Apply now"

            def run_code_text(self, code):
                return json.dumps([])

        with patch.object(
            LocalCuratorBackend,
            "_run_navigation_planner",
            side_effect=AssertionError("planner should not be invoked for Workday ATS browser-detail deterministic failure"),
        ):
            capture, blocked_reason = backend._extract_from_current_page(
                SparseWorkdayDetailPage(),
                {"packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
                fallback_url=None,
                metrics=metrics,
                backend_name="playwright_mcp",
                fallback_retry=0,
            )

        self.assertIsNone(capture)
        self.assertEqual(blocked_reason, "detail_page_loaded_but_content_missing")
        self.assertTrue(metrics["detail_salvage_attempted"])
        self.assertFalse(metrics["detail_salvage_used"])
        self.assertTrue(metrics["workday_detail_planner_bypassed"])
        self.assertFalse(metrics["detail_planner_invoked"])
        self.assertFalse(metrics["detail_fallback_description_ready"])
        self.assertEqual(metrics["detail_fallback_degraded_reason"], "description_not_ready_after_hydration")
        self.assertEqual(
            metrics["manual_validation_selected_listing"]["title"],
            "Senior Product Manager",
        )
        self.assertEqual(
            metrics["manual_validation_detail_signals"]["url"],
            "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
        )
        self.assertEqual(
            metrics["manual_validation_salvage_attempts"][0]["source"],
            "no_candidates",
        )

    def test_extract_from_current_page_salvages_workday_detail_before_planner_navigation(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["workday_detail_force_deterministic_only"] = True
        metrics["detail_surface_provider"] = "Workday"

        class SparseWorkdayDetailPage:
            def click_first_visible(self, selectors, timeout_ms):
                return None

            def extract_text_candidates(self, selectors):
                return []

            def body_text(self):
                return "Apply now"

            def current_url(self):
                return "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

            def title(self):
                return "Senior Product Manager"

            def first_text(self, selectors, timeout_ms=500):
                rendered = " ".join(str(item) for item in selectors)
                if "company" in rendered:
                    return "Sanofi"
                if "location" in rendered:
                    return "Toronto, ON"
                return None

            def read_text(self, selector, timeout_ms=750):
                return None

            def snapshot_text(self, max_chars):
                return "Apply now"

            def run_code_text(self, code):
                if "lines.join" in code:
                    return "Senior Product Manager\nSanofi\nToronto, ON"
                return json.dumps([])

        with patch.object(
            LocalCuratorBackend,
            "_run_navigation_planner",
            side_effect=AssertionError("planner should not be invoked when Workday salvage succeeds"),
        ), patch.object(
            LocalCuratorBackend,
            "_workday_detail_salvage_candidates",
            return_value=[
                {
                    "selector": "workday_embedded_data:description",
                    "text": "Responsibilities\n" + ("Lead product strategy across platform experiences. " * 40),
                }
            ],
        ):
            capture, blocked_reason = backend._extract_from_current_page(
                SparseWorkdayDetailPage(),
                {"packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
                fallback_url=None,
                metrics=metrics,
                backend_name="playwright_mcp",
                fallback_retry=0,
            )

        self.assertIsNotNone(capture)
        assert capture is not None
        self.assertIsNone(blocked_reason)
        self.assertTrue(metrics["detail_salvage_attempted"])
        self.assertTrue(metrics["detail_salvage_used"])
        self.assertEqual(metrics["detail_salvage_source"], "embedded_data")
        self.assertTrue(metrics["workday_detail_planner_bypassed"])
        self.assertFalse(metrics["detail_planner_invoked"])
        self.assertEqual(
            metrics["manual_validation_salvage_attempts"][0]["source"],
            "embedded_data",
        )

    def test_extract_from_current_page_bypasses_planner_after_insufficient_workday_salvage(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["detail_surface_provider"] = "Workday"
        metrics["detail_fallback_mode"] = "ats_api_browser_detail"

        class SparseWorkdayDetailPage:
            def click_first_visible(self, selectors, timeout_ms):
                return None

            def extract_text_candidates(self, selectors):
                return []

            def body_text(self):
                return "Apply now"

            def current_url(self):
                return "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

            def title(self):
                return "Senior Product Manager"

            def first_text(self, selectors, timeout_ms=500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first:
                    return "Sanofi"
                if "location" in first:
                    return "Toronto, ON"
                return ""

            def read_text(self, selector, timeout_ms=750):
                return None

            def snapshot_text(self, max_chars):
                return "Apply now"

            def run_code_text(self, code):
                return json.dumps([])

        with patch.object(
            LocalCuratorBackend,
            "_run_navigation_planner",
            side_effect=AssertionError("planner should not be invoked after insufficient Workday salvage on ATS browser-detail fallback"),
        ), patch.object(
            LocalCuratorBackend,
            "_workday_detail_salvage_candidates",
            return_value=[
                {
                    "selector": "workday_embedded_data:description",
                    "text": "Short summary only",
                }
            ],
        ):
            capture, blocked_reason = backend._extract_from_current_page(
                SparseWorkdayDetailPage(),
                {"packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
                fallback_url=None,
                metrics=metrics,
                backend_name="playwright_mcp",
                fallback_retry=0,
            )

        self.assertIsNone(capture)
        self.assertEqual(blocked_reason, "detail_page_loaded_but_content_missing")
        self.assertTrue(metrics["detail_salvage_attempted"])
        self.assertFalse(metrics["detail_salvage_used"])
        self.assertTrue(metrics["workday_detail_planner_bypassed"])
        self.assertFalse(metrics["detail_planner_invoked"])
        self.assertEqual(
            metrics["manual_validation_salvage_attempts"][0]["source"],
            "embedded_data",
        )

    def test_extract_from_current_page_bypasses_planner_for_workday_board_to_detail_fallback_without_mode_metadata(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        class SparseWorkdayDetailPage:
            def click_first_visible(self, selectors, timeout_ms):
                return None

            def extract_text_candidates(self, selectors):
                return []

            def body_text(self):
                return "Apply now"

            def current_url(self):
                return "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

            def title(self):
                return "Senior Product Manager"

            def first_text(self, selectors, timeout_ms=500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior Product Manager"
                if "company" in first:
                    return "Sanofi"
                if "location" in first:
                    return "Toronto, ON"
                return ""

            def read_text(self, selector, timeout_ms=750):
                return None

            def snapshot_text(self, max_chars):
                return "Apply now"

            def run_code_text(self, code):
                return json.dumps([])

        with patch.object(
            LocalCuratorBackend,
            "_run_navigation_planner",
            side_effect=AssertionError("planner should not be invoked for Workday board-to-detail fallback without propagated mode metadata"),
        ):
            capture, blocked_reason = backend._extract_from_current_page(
                SparseWorkdayDetailPage(),
                {"packet_type": "career_page", "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers"},
                fallback_url=None,
                metrics=metrics,
                backend_name="playwright_mcp",
                fallback_retry=0,
            )

        self.assertIsNone(capture)
        self.assertEqual(blocked_reason, "detail_page_loaded_but_content_missing")
        self.assertTrue(metrics["workday_detail_planner_bypassed"])
        self.assertFalse(metrics["detail_planner_invoked"])

    def test_should_attempt_workday_detail_salvage_when_hydration_never_makes_description_ready(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["detail_surface_provider"] = "Workday"
        metrics["detail_fallback_description_ready"] = False
        metrics["detail_fallback_degraded_reason"] = "description_not_ready_after_hydration"

        self.assertTrue(backend._should_attempt_workday_detail_salvage(metrics, []))

    def test_workday_request_headers_accept_text_plain(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        headers = backend._workday_request_headers(
            AtsRouteResult(
                ats_platform="Workday",
                target_url="https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
                frontend_url="https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            )
        )

        self.assertEqual(headers["Accept"], "application/json, text/plain, */*")

    def test_process_api_job_results_accepts_degraded_workday_structured_capture(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "workday-degraded",
            "packet_type": "career_page",
            "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            "company": "Sanofi",
        }
        route = AtsRouteResult(
            ats_platform="Workday",
            strategy="workday_session_api",
            target_url=packet["target_url"],
            frontend_url=packet["target_url"],
            detail_mode="workday_session_detail",
            detail_api_template="https://sanofi.wd3.myworkdayjobs.com/wday/cxs/sanofi/SanofiCareers/job/{external_path}",
        )
        api_job = {
            "title": "Market Access Manager",
            "job_url": "https://sanofi.wd3.myworkdayjobs.com/job/Toronto/Market-Access-Manager_R12345",
            "location": "Toronto, ON",
            "external_id": "R12345",
            "raw_description": "",
            "raw_description_source": "employer_api",
            "_ats_platform": "Workday",
            "_ats_target_url": packet["target_url"],
            "_ats_router_stage": "url",
            "_ats_strategy": "workday_session_api",
            "_ats_router_match_reason": "workday_hostname",
            "_ats_detail_external_path": "job/Toronto/Market-Access-Manager_R12345",
        }
        degraded_quality = ExtractionQualitySummary(
            valid=False,
            errors=["description_too_short"],
            warnings=[],
            description_chars=0,
            boilerplate_tail_detected=False,
            location_recoverable=False,
            company_inferred=False,
            detail_signal_present=True,
            detail_signals=["detail_url", "external_id", "role_title", "title_company_location"],
        )

        with patch.object(backend, "_resolve_ats_route", return_value=route), patch.object(
            backend,
            "_rank_api_jobs_for_profile",
            return_value=[{"index": 1, "score": 10.0, "job": dict(api_job)}],
        ), patch.object(
            backend,
            "_strong_duplicate_precheck",
            return_value={"status": "capture", "decision": "new", "identity": {}, "matched_key": None},
        ), patch.object(
            backend,
            "_ats_detail_api_fetch",
            return_value=None,
        ), patch.object(
            backend,
            "_validate_capture",
            return_value=degraded_quality,
        ):
            result = backend._process_api_job_results([api_job], packet, detail_runtime=None)

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["captures"]), 1)
        self.assertTrue(result["metrics"]["workday_detail_degraded_capture_used"])
        self.assertFalse(result["metrics"]["detail_fallback_description_ready"])
        self.assertEqual(
            result["metrics"]["detail_fallback_degraded_reason"],
            "seeded_capture_without_recovered_description",
        )

    def test_validate_capture_allows_manual_external_detail_url(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        capture = ScrapedJobCapture(
            source="LinkedIn",
            external_id="4361321748",
            title="Staff Software Engineer",
            company="Example Company",
            location="Mountain View, CA",
            posted_date=None,
            job_url="https://www.linkedin.com/jobs/view/staff-software-engineer-applications-at-linkedin-4361321748/",
            raw_description=("Responsibilities Build distributed systems. Qualifications 8+ years experience. Apply now. " * 20),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            priority=False,
            source_url="https://www.linkedin.com/jobs/view/staff-software-engineer-applications-at-linkedin-4361321748/",
        )

        quality = backend._validate_capture(
            capture,
            current_url=capture.job_url,
            notes=[],
            body_text=capture.raw_description,
            packet={"packet_type": "manual_url", "target_url": capture.job_url},
        )

        self.assertTrue(quality.valid)
        self.assertNotIn("external_non_employer_link", quality.errors)

    def test_validate_capture_allows_shorter_api_description_than_browser_capture(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        api_capture = ScrapedJobCapture(
            source="Ashby",
            external_id="job-123",
            title="Senior Product Manager",
            company="Example Company",
            location="Toronto, ON",
            posted_date=None,
            job_url="https://jobs.ashbyhq.com/example/job-123",
            raw_description=("Responsibilities own roadmap and partner with design and engineering. " * 6).strip(),
            raw_description_source="employer_api",
            raw_description_capture_notes="ats_api_list_response",
            application_type="external",
            priority=False,
            source_url="https://jobs.ashbyhq.com/example",
        )
        browser_capture = (
            api_capture.model_copy(update={"raw_description_source": "browser_dom"})
            if hasattr(api_capture, "model_copy")
            else api_capture.copy(update={"raw_description_source": "browser_dom"})
        )

        api_quality = backend._validate_capture(
            api_capture,
            current_url=api_capture.job_url,
            notes=[],
            body_text=api_capture.raw_description,
            packet={"packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/example"},
        )
        browser_quality = backend._validate_capture(
            browser_capture,
            current_url=browser_capture.job_url,
            notes=[],
            body_text=browser_capture.raw_description,
            packet={"packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/example"},
        )

        self.assertTrue(api_quality.valid)
        self.assertFalse(browser_quality.valid)
        self.assertIn("description_too_short", browser_quality.errors)

    def test_extract_company_prefers_ashby_page_title_over_header_title_noise(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class AshbyDetailPage:
            def title(self) -> str:
                return "Partner Alliance Analyst @ 1Password"

        with patch.object(backend, "_first_text", return_value=""), patch.object(
            backend,
            "_header_text",
            return_value="Partner Alliance Analyst\nRemote (United States | Canada)",
        ):
            notes: list[str] = []
            company = backend._extract_company(
                AshbyDetailPage(),
                "https://jobs.ashbyhq.com/1password/28a9a7e5-f8e7-4ce8-bbb6-1ccb59e6ac03",
                notes,
                known_title="Partner Alliance Analyst",
            )

        self.assertEqual(company, "1Password")
        self.assertIn("company_inferred_from_page_title", notes)
        self.assertNotIn("company_inferred_from_header", notes)

    def test_infer_company_from_url_uses_ashby_route_company(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        inferred = backend._infer_company_from_url("https://jobs.ashbyhq.com/1password/28a9a7e5-f8e7-4ce8-bbb6-1ccb59e6ac03")

        self.assertEqual(inferred, "1Password")

    def test_validate_capture_downgrades_api_boilerplate_tail_to_warning(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        api_capture = ScrapedJobCapture(
            source="Ashby",
            external_id="job-124",
            title="Senior Product Manager",
            company="Example Company",
            location="Toronto, ON",
            posted_date=None,
            job_url="https://jobs.ashbyhq.com/example/job-124",
            raw_description=(("Responsibilities own roadmap and define product requirements. " * 8).strip() + " Privacy notice"),
            raw_description_source="employer_api",
            raw_description_capture_notes="ats_api_list_response",
            application_type="external",
            priority=False,
            source_url="https://jobs.ashbyhq.com/example",
        )
        browser_capture = (
            api_capture.model_copy(update={"raw_description_source": "browser_dom"})
            if hasattr(api_capture, "model_copy")
            else api_capture.copy(update={"raw_description_source": "browser_dom"})
        )

        api_quality = backend._validate_capture(
            api_capture,
            current_url=api_capture.job_url,
            notes=[],
            body_text=api_capture.raw_description,
            packet={"packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/example"},
        )
        browser_quality = backend._validate_capture(
            browser_capture,
            current_url=browser_capture.job_url,
            notes=[],
            body_text=browser_capture.raw_description,
            packet={"packet_type": "career_page", "target_url": "https://jobs.ashbyhq.com/example"},
        )

        self.assertTrue(api_quality.valid)
        self.assertIn("boilerplate_tail_detected", api_quality.warnings)
        self.assertFalse(browser_quality.valid)
        self.assertIn("boilerplate_tail_detected", browser_quality.errors)

    def test_hidden_ats_target_can_pivot_to_api_result(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class HiddenAtsPage:
            def navigate(self, url: str) -> None:
                return None

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return "https://example.com/careers"

            def title(self) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Explore careers at Example"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Careers"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return '<script>window.__BOOTSTRAP__={"greenhouse_board_token":"exampleco"}</script>'

            def frame_urls(self) -> list[str]:
                return []

        with patch.object(LocalCuratorBackend, "_try_ats_api_fetch_for_target", return_value=[{"title": "Product Manager", "job_url": "https://boards.greenhouse.io/exampleco/jobs/1", "location": "Toronto, ON", "raw_description": "Responsibilities " * 100, "external_id": "1", "raw_description_source": "employer_api"}]), patch.object(
            LocalCuratorBackend,
            "_process_api_job_results",
            return_value={"status": "completed", "captures": [{"title": "Product Manager"}], "metrics": _empty_metrics()},
        ) as process_mock:
            result = backend._prepare_career_page_surface(
                HiddenAtsPage(),
                {"packet_id": "hidden-ats", "packet_type": "career_page", "target_url": "https://example.com/careers"},
                metrics=_empty_metrics(),
                backend_name="playwright_mcp",
                detail_runtime=None,
                detail_backend_name=None,
            )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["status"], "completed")
        self.assertTrue(process_mock.called)

    def test_waf_blocked_career_page_can_recover_board_target_via_searxng(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class BlockedPage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Just a moment..."

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Please wait"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Blocked"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><title>Just a moment...</title></html>"

            def frame_urls(self) -> list[str]:
                return []

        page = BlockedPage()
        metrics = _empty_metrics()
        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=[{"url": "https://example.com/jobs", "title": "Example Jobs"}]):
            result = backend._prepare_career_page_surface(
                page,
                {"packet_id": "blocked-career", "packet_type": "career_page", "target_url": "https://example.com/careers", "company": "Example"},
                metrics=metrics,
                backend_name="playwright_mcp",
                detail_runtime=None,
                detail_backend_name=None,
            )

        self.assertIsNone(result)
        self.assertEqual(page.current_url(), "https://example.com/jobs")
        self.assertTrue(metrics["board_recovery_used"])
        self.assertTrue(metrics["board_recovery_success"])

    def test_board_recovery_rejects_third_party_apply_target_and_prefers_employer_board(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-board-recovery",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

        with patch.object(
            LocalCuratorBackend,
            "_search_provider_search",
            return_value=[
                {
                    "url": "https://hcmportal.wd5.myworkdayjobs.com/en-US/search/job/IN---TDC-1-IN110/Intermediate-Application-Developer---eCommerce--Shopify--Platform-Support_R26002516/apply/autofillWithResume",
                    "title": "Apply now",
                },
                {
                    "url": "https://www.shopify.com/careers/jobs",
                    "title": "Shopify Jobs",
                },
            ],
        ):
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "https://www.shopify.com/careers/jobs")
        self.assertEqual(metrics["board_recovery_candidate_count"], 2)
        self.assertTrue(metrics["board_recovery_target_accepted"])
        self.assertEqual(metrics["board_recovery_target_kind"], "board_surface")
        self.assertEqual(metrics["board_recovery_candidate_snippet_available_count"], 0)

    def test_board_recovery_target_kind_treats_cross_employer_ashby_detail_as_detail_surface(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        kind = backend._board_recovery_target_kind("https://jobs.ashbyhq.com/lazer/fe05e0fd-9b33-4d54-baa3-78c448de20c2")

        self.assertEqual(kind, "detail_surface")

    def test_search_provider_search_parses_snippet_fields(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        backend.search_provider = "searxng"
        backend.searxng_base_url = "https://search.example/search"

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                return json.dumps(
                    {
                        "results": [
                            {"url": "https://example.com/careers", "title": "Careers", "content": " View our open roles "},
                            {"url": "https://example.com/jobs", "title": "Jobs", "snippet": "Browse jobs"},
                            {"url": "https://example.com/openings", "title": "Openings", "description": "Current openings"},
                        ]
                    }
                ).encode("utf-8")

        with patch("career_agent.local_curator.urllib.request.urlopen", return_value=FakeResponse()):
            results = backend._search_provider_search("example careers")

        self.assertEqual(
            results,
            [
                {"url": "https://example.com/careers", "title": "Careers", "snippet": "View our open roles", "source": ""},
                {"url": "https://example.com/jobs", "title": "Jobs", "snippet": "Browse jobs", "source": ""},
                {"url": "https://example.com/openings", "title": "Openings", "snippet": "Current openings", "source": ""},
            ],
        )

    def test_board_recovery_llm_low_confidence_prefers_current_surface(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-lazer-low-confidence",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

            def title(self) -> str:
                return "Shopify Product Careers"

        search_results = [
            {
                "url": "https://jobs.ashbyhq.com/shopify/fe05e0fd-9b33-4d54-baa3-78c448de20c2",
                "title": "Senior Full Stack Engineer at Shopify",
                "snippet": "Join Shopify and explore open engineering roles.",
            },
            {
                "url": "https://www.shopify.com/news/hiring",
                "title": "Shopify is hiring",
                "snippet": "Read about hiring momentum at Shopify.",
            },
        ]
        low_confidence_response = {
            "text": json.dumps(
                {
                    "chain_of_thought": "The Ashby link mentions Shopify but the slug looks unrelated.",
                    "target_key": "https://jobs.ashbyhq.com/shopify/fe05e0fd-9b33-4d54-baa3-78c448de20c2",
                    "action": "accept_candidate",
                    "confidence": 0.6,
                    "reason": "Weak trust in candidate.",
                }
            ),
            "metadata": {},
        }

        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=low_confidence_response,
        ):
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "")
        self.assertTrue(metrics["board_recovery_llm_attempted"])
        self.assertTrue(metrics["board_recovery_llm_invoked"])
        self.assertEqual(metrics["board_recovery_llm_decision"], "prefer_current_surface")
        self.assertEqual(metrics["board_recovery_llm_reason"], "low_confidence")
        self.assertTrue(metrics["board_recovery_prefer_current_surface"])
        self.assertFalse(metrics["board_recovery_target_accepted"])

    def test_board_recovery_llm_exception_captures_specific_reason(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-lazer-llm-error",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

            def title(self) -> str:
                return "Shopify Product Careers"

        search_results = [
            {
                "url": "https://jobs.ashbyhq.com/shopify/fe05e0fd-9b33-4d54-baa3-78c448de20c2",
                "title": "Senior Full Stack Engineer at Shopify",
                "snippet": "Join Shopify and explore open engineering roles.",
            },
            {
                "url": "https://www.shopify.com/news/hiring",
                "title": "Shopify is hiring",
                "snippet": "Read about hiring momentum at Shopify.",
            },
        ]

        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            side_effect=RuntimeError("connection refused"),
        ):
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "")
        self.assertTrue(metrics["board_recovery_llm_attempted"])
        self.assertFalse(metrics["board_recovery_llm_invoked"])
        self.assertEqual(metrics["board_recovery_llm_decision"], "prefer_current_surface")
        self.assertEqual(metrics["board_recovery_llm_reason"], "llm_error:RuntimeError:connection refused")
        self.assertTrue(metrics["board_recovery_prefer_current_surface"])
        self.assertFalse(metrics["board_recovery_target_accepted"])

    def test_board_recovery_llm_accepts_trustworthy_candidate(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-board-recovery-llm",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

            def title(self) -> str:
                return "Shopify Product Careers"

        search_results = [
            {
                "url": "https://www.shopify.com/careers/jobs",
                "title": "Shopify Jobs",
                "snippet": "View open roles across engineering, product, and operations.",
            },
            {
                "url": "https://www.shopify.com/careers",
                "title": "Shopify Careers",
                "snippet": "Learn about life at Shopify and explore opportunities.",
            },
        ]
        accept_response = {
            "text": json.dumps(
                {
                    "chain_of_thought": "The canonical careers jobs URL is the safest board surface.",
                    "target_key": "https://www.shopify.com/careers/jobs",
                    "action": "accept_candidate",
                    "confidence": 0.92,
                    "reason": "Canonical careers jobs page.",
                }
            ),
            "metadata": {},
        }

        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=accept_response,
        ):
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "https://www.shopify.com/careers/jobs")
        self.assertTrue(metrics["board_recovery_success"])
        self.assertTrue(metrics["board_recovery_target_accepted"])
        self.assertTrue(metrics["board_recovery_llm_attempted"])
        self.assertTrue(metrics["board_recovery_llm_invoked"])
        self.assertEqual(metrics["board_recovery_llm_selected_url"], "https://www.shopify.com/careers/jobs")
        self.assertEqual(metrics["board_recovery_llm_reason"], "Canonical careers jobs page.")

    def test_board_recovery_llm_accepts_bare_url_output_when_candidate_matches(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-board-recovery-bare-url",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

            def title(self) -> str:
                return "Shopify Product Careers"

        search_results = [
            {
                "url": "https://www.shopify.com/careers/faq",
                "title": "Shopify Careers FAQ",
                "snippet": "Learn more about the interview process.",
            },
            {
                "url": "https://www.shopify.com/careers",
                "title": "Shopify Careers",
                "snippet": "Careers at Shopify. Find a Remote Job at Shopify.",
            },
        ]
        bare_url_response = {
            "text": "https://www.shopify.com/careers",
            "metadata": {},
        }

        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=bare_url_response,
        ):
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "https://www.shopify.com/careers")
        self.assertTrue(metrics["board_recovery_success"])
        self.assertTrue(metrics["board_recovery_target_accepted"])
        self.assertEqual(metrics["board_recovery_llm_reason"], "bare_url_output")

    def test_board_recovery_llm_accepts_embedded_candidate_url_output(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-board-recovery-embedded-url",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

            def title(self) -> str:
                return "Shopify Product Careers"

        search_results = [
            {
                "url": "https://www.shopify.com/careers/disciplines/product",
                "title": "Shopify Product Careers",
                "snippet": "Product at Shopify.",
            },
            {
                "url": "https://www.shopify.com/careers",
                "title": "Shopify Careers",
                "snippet": "Careers at Shopify. Find a Remote Job at Shopify.",
            },
        ]
        embedded_url_response = {
            "text": "The canonical hub is https://www.shopify.com/careers because it is the root board.",
            "metadata": {},
        }

        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=embedded_url_response,
        ):
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "https://www.shopify.com/careers")
        self.assertTrue(metrics["board_recovery_success"])
        self.assertTrue(metrics["board_recovery_target_accepted"])
        self.assertEqual(metrics["board_recovery_llm_reason"], "embedded_url_output")

    def test_board_recovery_llm_accepts_route_alias_with_target_url(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-board-recovery-route-alias",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

            def title(self) -> str:
                return "Shopify Product Careers"

        search_results = [
            {
                "url": "https://www.shopify.com/careers/disciplines/product",
                "title": "Shopify Product Careers",
                "snippet": "Product at Shopify.",
            },
            {
                "url": "https://www.shopify.com/careers",
                "title": "Shopify Careers",
                "snippet": "Careers at Shopify. Find a Remote Job at Shopify.",
            },
        ]
        route_alias_response = {
            "text": json.dumps(
                {
                    "action": "route",
                    "target_url": "https://www.shopify.com/careers",
                }
            ),
            "metadata": {},
        }

        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=route_alias_response,
        ):
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "https://www.shopify.com/careers")
        self.assertTrue(metrics["board_recovery_success"])
        self.assertTrue(metrics["board_recovery_target_accepted"])
        self.assertEqual(metrics["board_recovery_llm_reason"], "route_alias_output")

    def test_board_recovery_llm_uses_extended_timeout_budget(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        packet = {
            "packet_id": "shopify-board-recovery-timeout",
            "packet_type": "career_page",
            "target_url": "https://www.shopify.com/careers",
            "company": "Shopify",
        }

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers/disciplines/product"

            def title(self) -> str:
                return "Shopify Product Careers"

        search_results = [
            {
                "url": "https://www.shopify.com/careers/jobs",
                "title": "Shopify Jobs",
                "snippet": "View open roles across engineering, product, and operations.",
            },
            {
                "url": "https://www.shopify.com/careers",
                "title": "Shopify Careers",
                "snippet": "Learn about life at Shopify and explore opportunities.",
            },
        ]
        accept_response = {
            "text": json.dumps(
                {
                    "target_key": "https://www.shopify.com/careers/jobs",
                    "action": "accept_candidate",
                    "confidence": 0.92,
                    "reason": "Canonical careers jobs page.",
                }
            ),
            "metadata": {},
        }

        with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
            "career_agent.local_curator.invoke_backend_with_metadata",
            return_value=accept_response,
        ) as invoke_mock:
            recovered = backend._recover_board_target_via_search(
                CareersPage(),
                packet,
                metrics=metrics,
                backend_name="browserless_v2",
            )

        self.assertEqual(recovered, "https://www.shopify.com/careers/jobs")
        self.assertTrue(metrics["board_recovery_llm_attempted"])
        self.assertTrue(metrics["board_recovery_llm_invoked"])
        self.assertEqual(invoke_mock.call_args.args[4], 120)

    def test_board_recovery_prompt_includes_strict_json_examples(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        system_prompt, user_message = backend._board_recovery_llm_prompt(
            target_employer="Shopify",
            original_target_url="https://www.shopify.com/careers",
            current_routed_url="https://www.shopify.com/careers/disciplines/product",
            current_page_title="Product",
            frontend_provider="",
            frontend_provider_strategy="generic_browser",
            routed_surface_state="",
            candidates=[
                {
                    "target_key": "https://www.shopify.com/careers",
                    "url": "https://www.shopify.com/careers",
                    "hostname": "shopify.com",
                    "title": "Shopify Careers",
                    "snippet": "Careers at Shopify.",
                    "kind": "board_surface",
                }
            ],
        )

        self.assertIn('Do not use markdown fences.', system_prompt)
        self.assertIn('"action":"accept_candidate"', system_prompt)
        self.assertIn('"action":"prefer_current_surface"', system_prompt)
        self.assertIn('"target_key":"https://www.shopify.com/careers"', system_prompt)
        self.assertIn('candidate trust is insufficient', system_prompt)
        self.assertIn('"target_employer": "Shopify"', user_message)

    def test_board_recovery_backend_error_writes_debug_row_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config["curator_llm"]["debug_capture_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06", trace_label="debug-recovery")
            metrics = _empty_metrics()
            packet = {
                "packet_id": "shopify-board-recovery-debug",
                "packet_type": "career_page",
                "target_url": "https://www.shopify.com/careers",
                "company": "Shopify",
            }

            class CareersPage:
                def current_url(self) -> str:
                    return "https://www.shopify.com/careers/disciplines/product"

                def title(self) -> str:
                    return "Shopify Product Careers"

            with patch.object(
                LocalCuratorBackend,
                "_search_provider_search",
                return_value=[
                    {
                        "url": "https://jobs.ashbyhq.com/lazer/123",
                        "title": "Senior Product Manager - Shopify",
                        "snippet": "Shopify Senior Product Manager role on an ATS detail page.",
                    }
                ],
            ), patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                side_effect=RuntimeError("connection refused"),
            ):
                recovered = backend._recover_board_target_via_search(
                    CareersPage(),
                    packet,
                    metrics=metrics,
                    backend_name="browserless_v2",
                )

            self.assertEqual(recovered, "")
            self.assertTrue(metrics["llm_debug_capture_recorded"])
            record = json.loads(Path(metrics["llm_debug_capture_path"]).read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(record["stage"], "board_recovery")
            self.assertEqual(record["packet_type"], "career_page")
            self.assertEqual(record["failure_reason"], "llm_error:RuntimeError:connection refused")

    def test_board_recovery_invalid_output_debug_capture_includes_raw_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            config["curator_llm"]["debug_capture_enabled"] = True
            backend = LocalCuratorBackend(config, run_date="2026-04-06", trace_label="board-recovery-invalid")
            metrics = _empty_metrics()
            packet = {
                "packet_id": "shopify-board-recovery-invalid-output",
                "packet_type": "career_page",
                "target_url": "https://www.shopify.com/careers",
                "company": "Shopify",
            }

            class CareersPage:
                def current_url(self) -> str:
                    return "https://www.shopify.com/careers/disciplines/product"

                def title(self) -> str:
                    return "Shopify Product Careers"

            search_results = [
                {
                    "url": "https://www.shopify.com/careers",
                    "title": "Shopify Careers",
                    "snippet": "Careers at Shopify. Find a Remote Job at Shopify.",
                },
                {
                    "url": "https://www.shopify.com/careers/faq",
                    "title": "Shopify Careers FAQ",
                    "snippet": "Learn more about the interview process.",
                },
            ]
            invalid_response = {
                "text": "",
                "metadata": {
                    "raw_payload": {
                        "message": {
                            "content": "",
                            "thinking": "The root board is https://www.shopify.com/careers",
                        }
                    }
                },
            }

            with patch.object(LocalCuratorBackend, "_search_provider_search", return_value=search_results), patch(
                "career_agent.local_curator.invoke_backend_with_metadata",
                return_value=invalid_response,
            ):
                recovered = backend._recover_board_target_via_search(
                    CareersPage(),
                    packet,
                    metrics=metrics,
                    backend_name="browserless_v2",
                )

            self.assertEqual(recovered, "")
            self.assertTrue(metrics["llm_debug_capture_recorded"])
            record = json.loads(Path(metrics["llm_debug_capture_path"]).read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(record["failure_reason"], "invalid_output")
            self.assertIn("\"thinking\":", record["response_payload_json"])

    def test_planner_blocked_career_page_can_apply_recovery_override(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class FakePage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Blocked by security challenge"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Blocked"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Blocked</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        class FakeRuntime:
            def new_page(self):
                return FakePage()

            def close(self) -> None:
                return None

        packet = {
            "packet_id": "blocked-recovery",
            "packet_type": "career_page",
            "target_url": "https://example.com/careers",
        }

        def fake_extract(page, packet, **kwargs):
            kwargs["metrics"]["planner_stop_reason"] = "blocked"
            return None, "cloudflare_challenge"

        with patch.object(LocalCuratorBackend, "_current_surface_detail_like", return_value=True), patch.object(
            LocalCuratorBackend,
            "_extract_from_current_page",
            side_effect=fake_extract,
        ), patch.object(
            LocalCuratorBackend,
            "_recover_planner_blocked_career_page",
            return_value={"status": "completed", "captures": [{"title": "Recovered"}], "metrics": _empty_metrics()},
        ) as recover_mock:
            result = backend.process_packet(
                FakeRuntime(),
                packet,
                backend_name="playwright_mcp",
                primary_backend="playwright_mcp",
                fallback_retry=0,
            )

        self.assertTrue(recover_mock.called)
        self.assertEqual(result["status"], "completed")

    def test_process_packet_short_circuits_provider_unavailable_page(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "okta-maintenance",
            "packet_type": "career_page",
            "target_url": "https://okta.wd1.myworkdayjobs.com/OktaCareers",
        }

        class MaintenancePage:
            def __init__(self) -> None:
                self.url = "https://okta.wd1.myworkdayjobs.com/OktaCareers"

            def navigate(self, url: str) -> None:
                self.url = "https://community.workday.com/maintenance-page"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Workday is currently unavailable."

            def close(self) -> None:
                return None

            def body_text(self) -> str:
                return "Workday is currently unavailable due to scheduled maintenance."

        class MaintenanceRuntime:
            def new_page(self):
                return MaintenancePage()

        with patch.object(LocalCuratorBackend, "_try_ats_api_fetch", return_value=None), patch.object(
            LocalCuratorBackend, "_check_linkedin_session", return_value={}
        ), patch.object(LocalCuratorBackend, "_check_bot_detection", return_value={"detected": False}):
            result = backend.process_packet(
                MaintenanceRuntime(),
                packet,
                backend_name="browserless_v2",
                primary_backend="browserless_v2",
            )

        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "source_temporarily_unavailable")
        self.assertTrue(result["metrics"]["provider_unavailable_detected"])
        self.assertEqual(result["metrics"]["provider_unavailable_reason"], "workday_maintenance_page")

    def test_process_packet_short_circuits_auth_surface(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_id": "okta-sign-in",
            "packet_type": "career_page",
            "target_url": "https://careers.okta.com/",
        }

        class AuthPage:
            def __init__(self) -> None:
                self.url = "https://careers.okta.com/"

            def navigate(self, url: str) -> None:
                self.url = "https://login.okta.com/signin"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Sign In"

            def close(self) -> None:
                return None

            def body_text(self) -> str:
                return "Sign In continue with SSO or enter your email address"

            def run_code_text(self, code: str) -> str:
                return json.dumps(
                    {
                        "has_password_input": True,
                        "has_email_input": True,
                        "has_auth_submit": True,
                    }
                )

        class AuthRuntime:
            def new_page(self):
                return AuthPage()

        with patch.object(LocalCuratorBackend, "_try_ats_api_fetch", return_value=None), patch.object(
            LocalCuratorBackend, "_check_linkedin_session", return_value={}
        ), patch.object(LocalCuratorBackend, "_check_bot_detection", return_value={"detected": False}):
            result = backend.process_packet(
                AuthRuntime(),
                packet,
                backend_name="browserless_v2",
                primary_backend="browserless_v2",
            )

        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "source_auth_required")
        self.assertTrue(result["metrics"]["auth_surface_detected"])
        self.assertEqual(result["metrics"]["auth_surface_reason"], "auth_sign_in_surface")

    def test_auth_surface_ignores_public_careers_page_with_incidental_sign_in_copy(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class PublicCareersPage:
            def current_url(self) -> str:
                return "https://www.wsib.ca/en/careers"

            def title(self) -> str:
                return "Careers"

            def body_text(self) -> str:
                return "Careers Sign in to job alerts and Search Jobs"

            def run_code_text(self, code: str) -> str:
                return json.dumps(
                    {
                        "has_password_input": False,
                        "has_email_input": False,
                        "has_auth_submit": False,
                    }
                )

        self.assertEqual(backend._auth_surface_status(PublicCareersPage()), {})

    def test_listing_round_planner_blocked_career_page_can_apply_recovery_override(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class FakePage:
            def __init__(self) -> None:
                self.url = "https://example.com/jobs"

            def navigate(self, url: str) -> None:
                self.url = url

            def close(self) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Jobs"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def collect_links(self) -> list[dict]:
                return []

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def body_text(self) -> str:
                return "Open roles"

            def extract_text_candidates(self, selectors):
                return []

            def first_text(self, selectors, timeout_ms: int = 500):
                return None

            def read_text(self, selector: str, timeout_ms: int = 750):
                return None

            def snapshot_text(self, max_chars: int) -> str:
                return "Jobs"

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": [], "search_inputs": []})
                return ""

            def html_text(self) -> str:
                return "<html><body>Jobs</body></html>"

            def frame_urls(self) -> list[str]:
                return []

        class FakeRuntime:
            def new_page(self):
                return FakePage()

            def close(self) -> None:
                return None

        packet = {
            "packet_id": "blocked-recovery-listing",
            "packet_type": "career_page",
            "target_url": "https://example.com/jobs",
        }

        def fake_listing_rounds(page, browser, packet, metrics, **kwargs):
            metrics["planner_stop_reason"] = "blocked"
            return [], "cloudflare_challenge"

        with patch.object(LocalCuratorBackend, "_prepare_career_page_surface", return_value=None), patch.object(
            LocalCuratorBackend,
            "_process_career_page_listing_rounds",
            side_effect=fake_listing_rounds,
        ), patch.object(
            LocalCuratorBackend,
            "_recover_planner_blocked_career_page",
            return_value={"status": "completed", "captures": [{"title": "Recovered from listing rounds"}], "metrics": _empty_metrics()},
        ) as recover_mock:
            result = backend.process_packet(
                FakeRuntime(),
                packet,
                backend_name="playwright_mcp",
                primary_backend="playwright_mcp",
                fallback_retry=0,
            )

        self.assertTrue(recover_mock.called)
        self.assertEqual(result["status"], "completed")

    def test_listing_candidate_dedupe_keeps_same_url_distinct_titles(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        seen_urls: set[str] = set()
        seen_identities: set[str] = set()
        items = backend._filter_listing_items(
            [
                {"href": "https://example.com/jobs#req-1", "text": "Product Manager"},
                {"href": "https://example.com/jobs#req-2", "text": "Senior Product Manager"},
                {"href": "https://example.com/jobs", "text": "Platform Product Manager"},
                {"href": "https://example.com/jobs", "text": "Technical Product Manager"},
            ],
            {"packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=None,
            max_urls=10,
            seen_urls=seen_urls,
            seen_identities=seen_identities,
        )

        self.assertEqual(len(items), 4)

    def test_program_page_fails_stronger_structural_authenticator(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        capture = ScrapedJobCapture(
            source="Example",
            external_id=None,
            title="Learn more about our APM Program",
            company="Example Company",
            location="Toronto, ON",
            job_url="https://example.com/program/apm",
            raw_description=("Responsibilities mentorship and growth. Qualifications curiosity and learning. " * 40).strip(),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            source_url="https://example.com/careers",
        )

        quality = backend._validate_capture(
            capture,
            current_url=capture.job_url,
            notes=[],
            body_text=capture.raw_description,
        )

        self.assertFalse(quality.valid)
        self.assertIn("marketing_editorial_page", quality.errors)

    def test_career_page_underperforming_irrelevant_round_can_trigger_llm_navigation(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_description = ("Responsibilities build product strategy and own roadmap. " * 40).strip()

        class CategoryPage:
            def __init__(self) -> None:
                self.clicked_category = False
                self.url = "https://example.com/careers"

            def collect_links(self):
                if self.clicked_category:
                    return [{"href": "https://example.com/jobs/pm-2", "text": "Senior Product Manager"}]
                links = [
                    {"href": f"https://example.com/jobs/irrelevant-{index}", "text": f"Lead Marketer {index}"}
                    for index in range(1, 11)
                ]
                links.append({"href": "https://example.com/careers/product", "text": "Product"})
                return links

            def click_first_visible(self, selectors, timeout_ms: int):
                selector_text = " ".join(str(item) for item in selectors)
                if "Product" in selector_text:
                    self.clicked_category = True
                    return "a:has-text(\"Product\")"
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": ["Product"], "search_inputs": []})
                if "window.scrollBy" in code:
                    return "scrolled"
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Careers categories"

        page = CategoryPage()
        packet = {"packet_type": "career_page", "packet_id": "career-underperforming", "target_url": "https://example.com/careers"}
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(
                action="click_category_link",
                target="Product",
                reason="product_category_visible",
                confidence=0.91,
            ),
        ) as planner_mock, patch.object(
            LocalCuratorBackend,
            "_attempt_listing_capture",
            return_value=(
                ScrapedJobCapture(
                    source="Example",
                    external_id="pm-2",
                    title="Senior Product Manager",
                    company="Example Company",
                    location="Toronto, ON",
                    job_url="https://example.com/jobs/pm-2",
                    raw_description=long_description,
                    raw_description_source="browser_dom",
                    raw_description_capture_notes="dom_capture",
                    application_type="external",
                    priority=False,
                    source_url="https://example.com/careers",
                ),
                None,
            ),
        ):
            captures, blocked_reason, _ = backend._process_career_page_listing_rounds(
                page,
                browser=object(),
                packet=packet,
                metrics=metrics,
                backend_name="playwright_mcp",
                detail_runtime=None,
                detail_backend_name=None,
                fallback_retry=0,
                listing_limit=10,
                stop_after_first_valid_capture=True,
            )

        self.assertEqual(blocked_reason, "")
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0]["title"], "Senior Product Manager")
        self.assertTrue(planner_mock.called)
        self.assertTrue(metrics["discovery_planner_actions"])
        self.assertEqual(metrics["discovery_planner_actions"][0]["action"], "click_category_link")

    def test_underperforming_llm_navigation_beats_generic_load_more(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        class MixedControlPage:
            def __init__(self) -> None:
                self.url = "https://example.com/careers"

            def collect_links(self):
                return [
                    {"href": "https://example.com/jobs/irrelevant-1", "text": "Lead Marketer"},
                    {"href": "https://example.com/careers/product", "text": "Product"},
                ]

            def click_first_visible(self, selectors, timeout_ms: int):
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": ["Load more", "Product"], "search_inputs": ["Search jobs"]})
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Careers categories with search and load more"

        decision = backend._choose_career_page_discovery_action(
            MixedControlPage(),
            {"packet_type": "career_page", "packet_id": "career-mixed", "target_url": "https://example.com/careers"},
            metrics=_empty_metrics(),
            raw_seen_urls=set(),
            discovery_round=1,
            budget_target=10,
            action_budget_remaining=3,
            underperforming=True,
        )

        self.assertIsNotNone(decision)
        with patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(
                action="click_category_link",
                target="Product",
                reason="product_category_better_than_load_more",
                confidence=0.92,
            ),
        ):
            decision = backend._choose_career_page_discovery_action(
                MixedControlPage(),
                {"packet_type": "career_page", "packet_id": "career-mixed", "target_url": "https://example.com/careers"},
                metrics=_empty_metrics(),
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        self.assertEqual(decision.action, "click_category_link")
        self.assertEqual(decision.target, "Product")

    def test_choose_discovery_action_does_not_stop_for_current_ats_target(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {"packet_type": "career_page", "packet_id": "career-workday", "target_url": "https://www.ontariohealth.ca/careers"}
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="career-workday",
                packet_type="career_page",
                target_url="https://www.ontariohealth.ca/careers",
                current_url="https://oh.wd3.myworkdayjobs.com/OH",
                page_title="Careers",
                snapshot_text="Workday job search",
                surface_kind="board_page",
                candidate_surface_quality="mixed",
                board_entry_controls=[],
                ats_targets=["https://oh.wd3.myworkdayjobs.com/OH"],
                visible_links=[],
                visible_buttons=[],
                search_inputs=["keywords"],
                profile_queries=["Business Systems Analyst", "Implementation Lead"],
                profile_include_terms=[],
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=[],
                failed_routing_targets=[],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=False,
                routing_handoff_result="",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(LocalCuratorBackend, "_plan_discovery_navigation_with_llm", return_value=None):
            decision = backend._choose_career_page_discovery_action(
                page=object(),
                packet=packet,
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

    def test_build_discovery_context_includes_filter_groups_and_location_guidance(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()

        class FilterPage:
            def current_url(self) -> str:
                return "https://example.com/careers"

            def title(self) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Product and Canada filters visible"

            def collect_links(self) -> list[dict]:
                return []

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": ["Product", "Canada"], "search_inputs": ["Search jobs"]})
                return ""

        with patch.object(
            LocalCuratorBackend,
            "_effective_surface_links",
            return_value=[
                {"href": "https://example.com/careers/disciplines/product", "text": "Product"},
                {"href": "https://example.com/careers/locations/canada", "text": "Canada"},
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_visible_listing_items",
            return_value=[],
        ), patch.object(
            LocalCuratorBackend,
            "_board_entry_candidates",
            return_value=[],
        ), patch.object(
            LocalCuratorBackend,
            "_discovered_ats_targets",
            return_value=[],
        ):
            context = backend._build_discovery_navigation_context(
                FilterPage(),
                {"packet_type": "career_page", "packet_id": "filter-context", "target_url": "https://example.com/careers"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            )

        self.assertEqual(context.preferred_geography_summary, "Prefer CA when a location filter is available.")
        self.assertEqual(
            context.disallowed_onsite_geography_summary,
            "Avoid onsite or hybrid roles outside CA.",
        )
        self.assertTrue(any(group["type"] == "job_function" for group in context.visible_filter_groups))
        self.assertTrue(any(group["type"] == "location" for group in context.visible_filter_groups))
        self.assertEqual(context.surface_belief, "board_page")
        self.assertEqual(context.visible_evidence_summary["profile_matched_filter_groups"], 2)
        self.assertTrue(any(item["quality"] == "strong" for item in context.filter_match_quality))
        self.assertTrue(metrics["discovery_visible_filter_groups"])
        self.assertEqual(metrics["discovery_visible_evidence_summary"]["search_inputs"], 1)

    def test_choose_discovery_action_prefers_profile_matched_visible_filter(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="filter-action",
                packet_type="career_page",
                target_url="https://example.com/careers",
                current_url="https://example.com/careers",
                page_title="Example Careers",
                snapshot_text="Product and Canada filters visible",
                surface_kind="board_page",
                candidate_surface_quality="mixed",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=["Search jobs"],
                visible_filter_groups=[
                    {"type": "job_function", "mode": "facet_link", "values": ["Product", "Engineering"]},
                    {"type": "location", "mode": "facet_link", "values": ["Canada", "United States"]},
                ],
                profile_queries=["Product Manager", "Technical Product Manager", "Product Manager CA"],
                profile_include_terms=["Product Manager"],
                profile_function_hints=["Product Manager", "Technical Product Manager"],
                preferred_geography_summary="Prefer CA when a location filter is available.",
                disallowed_onsite_geography_summary="Avoid onsite or hybrid roles outside CA.",
                remote_unknown_tolerance_summary="Remote or unknown location is acceptable.",
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=[],
                failed_routing_targets=[],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=False,
                routing_handoff_result="",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(LocalCuratorBackend, "_plan_discovery_navigation_with_llm", return_value=None):
            decision = backend._choose_career_page_discovery_action(
                page=object(),
                packet={"packet_type": "career_page", "packet_id": "filter-action", "target_url": "https://example.com/careers"},
                metrics=_empty_metrics(),
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "click_category_link")
        self.assertEqual(decision.target, "Product")

    def test_choose_discovery_action_skips_profile_filter_that_maps_to_visited_route(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()
        metrics["visited_routing_urls"] = ["https://www.shopify.com/careers/disciplines/product"]

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers"

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="visited-filter",
                packet_type="career_page",
                target_url="https://www.shopify.com/careers",
                current_url="https://www.shopify.com/careers",
                page_title="Shopify Careers",
                snapshot_text="Product filters and search are visible",
                surface_kind="board_page",
                candidate_surface_quality="mixed",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=["Search by title or location..."],
                visible_filter_groups=[
                    {"type": "job_function", "mode": "facet_link", "values": ["Product", "Engineering"]},
                ],
                profile_queries=["Product Manager"],
                profile_include_terms=["Product Manager"],
                profile_function_hints=["Product Manager"],
                preferred_geography_summary="Prefer CA when a location filter is available.",
                disallowed_onsite_geography_summary="Avoid onsite or hybrid roles outside CA.",
                remote_unknown_tolerance_summary="Remote or unknown location is acceptable.",
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=["https://www.shopify.com/careers/disciplines/product"],
                failed_routing_targets=[],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=False,
                routing_handoff_result="",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(LocalCuratorBackend, "_plan_discovery_navigation_with_llm", return_value=None), patch.object(
            LocalCuratorBackend,
            "_board_entry_candidates",
            return_value=[
                {
                    "text": "Product",
                    "href": "/careers/disciplines/product",
                    "resolved_href": "https://www.shopify.com/careers/disciplines/product",
                }
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_routing_target_key",
            return_value="https://www.shopify.com/careers/disciplines/product",
        ):
            decision = backend._choose_career_page_discovery_action(
                page=CareersPage(),
                packet={"packet_type": "career_page", "packet_id": "visited-filter", "target_url": "https://www.shopify.com/careers"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "use_search_field")
        self.assertEqual(decision.target, "Product Manager")

    def test_choose_discovery_action_skips_profile_filter_that_maps_to_failed_route(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()
        metrics["failed_routing_targets"] = ["https://www.shopify.com/careers/disciplines/product"]

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers"

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="failed-filter",
                packet_type="career_page",
                target_url="https://www.shopify.com/careers",
                current_url="https://www.shopify.com/careers",
                page_title="Shopify Careers",
                snapshot_text="Product filters and search are visible",
                surface_kind="board_page",
                candidate_surface_quality="mixed",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=["Search by title or location..."],
                visible_filter_groups=[
                    {"type": "job_function", "mode": "facet_link", "values": ["Product", "Engineering"]},
                ],
                profile_queries=["Product Manager"],
                profile_include_terms=["Product Manager"],
                profile_function_hints=["Product Manager"],
                preferred_geography_summary="Prefer CA when a location filter is available.",
                disallowed_onsite_geography_summary="Avoid onsite or hybrid roles outside CA.",
                remote_unknown_tolerance_summary="Remote or unknown location is acceptable.",
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=[],
                failed_routing_targets=["https://www.shopify.com/careers/disciplines/product"],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=False,
                routing_handoff_result="",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(LocalCuratorBackend, "_plan_discovery_navigation_with_llm", return_value=None), patch.object(
            LocalCuratorBackend,
            "_board_entry_candidates",
            return_value=[
                {
                    "text": "Product",
                    "href": "/careers/disciplines/product",
                    "resolved_href": "https://www.shopify.com/careers/disciplines/product",
                }
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_routing_target_key",
            return_value="https://www.shopify.com/careers/disciplines/product",
        ):
            decision = backend._choose_career_page_discovery_action(
                page=CareersPage(),
                packet={"packet_type": "career_page", "packet_id": "failed-filter", "target_url": "https://www.shopify.com/careers"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "use_search_field")
        self.assertEqual(decision.target, "Product Manager")

    def test_choose_discovery_action_uses_recovered_hub_search_shortcut_before_planner(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()
        metrics["zero_candidate_route_recovery_used"] = True
        metrics["routing_origin_url"] = "https://www.shopify.com/careers"

        class CareersPage:
            def current_url(self) -> str:
                return "https://www.shopify.com/careers"

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="shortcut-filter",
                packet_type="career_page",
                target_url="https://www.shopify.com/careers",
                current_url="https://www.shopify.com/careers",
                page_title="Shopify Careers",
                snapshot_text="Product filters and search are visible",
                surface_kind="board_page",
                candidate_surface_quality="mixed",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=["Search by title or location..."],
                visible_filter_groups=[
                    {"type": "job_function", "mode": "facet_link", "values": ["Product", "Engineering"]},
                ],
                visible_evidence_summary={"visible_job_cards": 0, "search_inputs": 1, "profile_matched_filter_groups": 1},
                profile_queries=["Product Manager"],
                profile_include_terms=["Product Manager"],
                profile_function_hints=["Product Manager"],
                preferred_geography_summary="Prefer CA when a location filter is available.",
                disallowed_onsite_geography_summary="Avoid onsite or hybrid roles outside CA.",
                remote_unknown_tolerance_summary="Remote or unknown location is acceptable.",
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=["https://www.shopify.com/careers/disciplines/product"],
                failed_routing_targets=[],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=False,
                routing_handoff_result="",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            side_effect=AssertionError("planner should not be invoked for the recovered-hub search shortcut"),
        ), patch.object(
            LocalCuratorBackend,
            "_board_entry_candidates",
            return_value=[
                {
                    "text": "Product",
                    "href": "/careers/disciplines/product",
                    "resolved_href": "https://www.shopify.com/careers/disciplines/product",
                }
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_routing_target_key",
            return_value="https://www.shopify.com/careers/disciplines/product",
        ):
            decision = backend._choose_career_page_discovery_action(
                page=CareersPage(),
                packet={"packet_type": "career_page", "packet_id": "shortcut-filter", "target_url": "https://www.shopify.com/careers"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "use_search_field")
        self.assertEqual(decision.target, "Product Manager")
        self.assertTrue(metrics["discovery_recovery_shortcut_used"])
        self.assertEqual(
            metrics["discovery_recovery_shortcut_reason"],
            "recovered_hub_search_visible_and_exhausted_categories",
        )
        self.assertEqual(metrics["discovery_recovery_shortcut_action"], "use_search_field")

    def test_choose_discovery_action_records_candidate_actions_and_missed_opportunities(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="missed-filter",
                packet_type="career_page",
                target_url="https://example.com/careers",
                current_url="https://example.com/careers",
                page_title="Example Careers",
                snapshot_text="filters visible",
                surface_kind="board_page",
                candidate_surface_quality="mixed",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=["Next"],
                search_inputs=["Search jobs"],
                visible_filter_groups=[{"type": "job_function", "mode": "facet_link", "values": ["Product"]}],
                visible_evidence_summary={"visible_job_cards": 2, "profile_matched_filter_groups": 1, "search_inputs": 1, "pagination_controls": 1},
                filter_match_quality=[{"type": "job_function", "value": "Product", "quality": "strong"}],
                profile_queries=["Product Manager"],
                profile_include_terms=["Product Manager"],
                profile_function_hints=["Product Manager"],
                preferred_geography_summary="",
                disallowed_onsite_geography_summary="",
                remote_unknown_tolerance_summary="",
                surface_belief="search_results",
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=[],
                failed_routing_targets=[],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=False,
                routing_handoff_result="",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(action="scroll", target="", reason="keep scanning", confidence=0.5),
        ):
            decision = backend._choose_career_page_discovery_action(
                page=object(),
                packet={"packet_type": "career_page", "packet_id": "missed-filter", "target_url": "https://example.com/careers"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "scroll")

    def test_underperforming_surface_stagnated_returns_true_when_no_actions_remain(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="stagnated",
                packet_type="career_page",
                target_url="https://www.wsib.ca/en/careers",
                current_url="https://www.wsib.ca/en/careers",
                page_title="WSIB Careers",
                snapshot_text="No jobs visible",
                surface_kind="board_page",
                candidate_surface_quality="weak",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=[],
                visible_filter_groups=[],
                visible_evidence_summary={"visible_job_cards": 0, "search_inputs": 0, "pagination_controls": 0, "visible_links": 0},
                profile_queries=["Product Manager"],
                profile_include_terms=["Product Manager"],
                profile_function_hints=["Product Manager"],
                preferred_geography_summary="",
                disallowed_onsite_geography_summary="",
                remote_unknown_tolerance_summary="",
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=[],
                failed_routing_targets=[],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=False,
                routing_handoff_result="",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=0,
            ),
        ):
            stagnated = backend._underperforming_surface_stagnated(
                page=object(),
                packet={"packet_type": "career_page", "packet_id": "stagnated", "target_url": "https://www.wsib.ca/en/careers"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
            )

        self.assertTrue(stagnated)

    def test_choose_discovery_action_stops_before_llm_when_underperforming_surface_is_stagnated(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()

        stagnant_context = DiscoveryNavigationContext(
            packet_id="wsib-stagnated",
            packet_type="career_page",
            target_url="https://www.wsib.ca/en/careers",
            current_url="https://www.wsib.ca/en/careers",
            page_title="WSIB Careers",
            snapshot_text="No jobs visible",
            surface_kind="board_page",
            candidate_surface_quality="weak",
            board_entry_controls=[],
            ats_targets=[],
            visible_links=[{"text": "Work with us!", "href": "#work"}],
            visible_buttons=[],
            search_inputs=[],
            visible_filter_groups=[],
            visible_evidence_summary={"visible_job_cards": 0, "search_inputs": 0, "pagination_controls": 0, "visible_links": 1},
            profile_queries=["Product Manager"],
            profile_include_terms=["Product Manager"],
            profile_function_hints=["Product Manager"],
            preferred_geography_summary="",
            disallowed_onsite_geography_summary="",
            remote_unknown_tolerance_summary="",
            routing_category_regexes=[],
            seen_candidate_urls=[],
            seen_candidate_titles=[],
            visited_routing_urls=[],
            failed_routing_targets=[],
            failed_discovery_actions=[],
            routing_score_reasons=[],
            routing_selected_candidate_reasons=[],
            routing_scope_override_applied=False,
            routing_surface_changed=False,
            routing_handoff_result="",
            effective_surface_mode="top_document",
            effective_surface_frame_count=0,
            discovery_round=1,
            budget_target=10,
            action_budget_remaining=3,
        )

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=stagnant_context,
        ), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            side_effect=AssertionError("discovery planner should not run once the underperforming surface is already stagnated"),
        ):
            decision = backend._choose_career_page_discovery_action(
                page=object(),
                packet={"packet_type": "career_page", "packet_id": "wsib-stagnated", "target_url": "https://www.wsib.ca/en/careers"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "stop")
        self.assertEqual(decision.reason, "underperforming_surface_stagnated")

    def test_choose_discovery_action_uses_search_shortcut_on_routed_search_surface(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()
        metrics["zero_candidate_route_recovery_used"] = True
        metrics["routing_origin_url"] = "https://careers.veeva.com/"

        class RoutedSearchPage:
            def current_url(self) -> str:
                return "https://careers.veeva.com/job-search-results/"

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="veeva-shortcut",
                packet_type="career_page",
                target_url="https://careers.veeva.com/",
                current_url="https://careers.veeva.com/job-search-results/",
                page_title="Job Search Results",
                snapshot_text="Search and filters are visible",
                surface_kind="board_page",
                candidate_surface_quality="mixed",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=["Search jobs"],
                visible_filter_groups=[{"type": "job_function", "mode": "facet_link", "values": ["Product"]}],
                visible_evidence_summary={"visible_job_cards": 0, "search_inputs": 1, "profile_matched_filter_groups": 1},
                profile_queries=["Product Manager"],
                profile_include_terms=["Product Manager"],
                profile_function_hints=["Product Manager"],
                preferred_geography_summary="",
                disallowed_onsite_geography_summary="",
                remote_unknown_tolerance_summary="",
                surface_belief="search_results",
                routing_category_regexes=[],
                seen_candidate_urls=[],
                seen_candidate_titles=[],
                visited_routing_urls=["https://careers.veeva.com/job-search-results/?job_function=product"],
                failed_routing_targets=[],
                failed_discovery_actions=[],
                routing_score_reasons=[],
                routing_selected_candidate_reasons=[],
                routing_scope_override_applied=False,
                routing_surface_changed=True,
                routing_handoff_result="navigated",
                effective_surface_mode="top_document",
                effective_surface_frame_count=0,
                routed_surface_state="generic_routed_search_page",
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            side_effect=AssertionError("planner should not be invoked for exhausted routed search surfaces with visible search"),
        ), patch.object(
            LocalCuratorBackend,
            "_board_entry_candidates",
            return_value=[
                {
                    "text": "Product",
                    "href": "/job-search-results/?job_function=product",
                    "resolved_href": "https://careers.veeva.com/job-search-results/?job_function=product",
                }
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_routing_target_key",
            return_value="https://careers.veeva.com/job-search-results/?job_function=product",
        ):
            decision = backend._choose_career_page_discovery_action(
                page=RoutedSearchPage(),
                packet={"packet_type": "career_page", "packet_id": "veeva-shortcut", "target_url": "https://careers.veeva.com/"},
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "use_search_field")
        self.assertEqual(decision.target, "Product Manager")
        self.assertTrue(metrics["discovery_recovery_shortcut_used"])

    def test_discovery_click_target_allowed_rejects_same_page_generic_prompt(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        class GenericPromptPage:
            def current_url(self) -> str:
                return "https://www.wsib.ca/en/careers"

        with patch.object(
            LocalCuratorBackend,
            "_career_page_route_nodes",
            return_value=[
                {
                    "text": "Find what you're looking for",
                    "href": "#open-roles",
                    "resolved_href": "https://www.wsib.ca/en/careers#open-roles",
                    "career_context": True,
                    "nav_like": False,
                }
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_resolve_routing_target_url",
            return_value="https://www.wsib.ca/en/careers#open-roles",
        ):
            allowed = backend._discovery_click_target_allowed(
                GenericPromptPage(),
                {"packet_type": "career_page", "target_url": "https://www.wsib.ca/en/careers"},
                "Find what you're looking for",
            )

        self.assertFalse(allowed)

    def test_choose_discovery_action_restores_original_routed_surface_before_forced_planner(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["_force_discovery_planner"] = True
        metrics["discovery_collection_mode"] = "routed_surface"
        metrics["routing_origin_url"] = "https://example.com/careers"

        class RoutedSurfacePage:
            def __init__(self) -> None:
                self.url = "https://example.com/privacy-policy"
                self.page_title = "Privacy Policy"
                self.navigations: list[str] = []

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return self.page_title

            def navigate(self, url: str) -> None:
                self.navigations.append(url)
                self.url = url
                self.page_title = "Example Careers"

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

        page = RoutedSurfacePage()
        seen_urls: list[str] = []

        def build_context(
            current_page,
            packet,
            *,
            metrics,
            raw_seen_urls,
            discovery_round,
            budget_target,
            action_budget_remaining,
            previous_visual_snapshot=None,
            previous_visual_summary="",
        ) -> DiscoveryNavigationContext:
            seen_urls.append(current_page.current_url())
            return DiscoveryNavigationContext(
                packet_id="restore-before-planner",
                packet_type="career_page",
                target_url="https://example.com/careers",
                current_url=current_page.current_url(),
                page_title=current_page.title(),
                snapshot_text="Example Careers",
                surface_kind="landing_page",
                candidate_surface_quality="mixed",
                visible_links=[{"href": "https://example.com/jobs", "text": "Jobs"}],
                surface_belief="landing_page",
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            )

        with patch.object(LocalCuratorBackend, "_build_discovery_navigation_context", side_effect=build_context), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(action="scroll", reason="reassess_on_origin_surface", confidence=0.8),
        ):
            decision = backend._choose_career_page_discovery_action(
                page=page,
                packet={
                    "packet_type": "career_page",
                    "packet_id": "restore-before-planner",
                    "target_url": "https://example.com/careers",
                },
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "scroll")
        self.assertEqual(page.navigations, ["https://example.com/careers"])
        self.assertEqual(seen_urls, ["https://example.com/careers"])
        self.assertTrue(metrics["routed_surface_restore_before_planner"])
        self.assertEqual(metrics["routed_surface_restore_before_planner_reason"], "disallowed_meta_target")
        self.assertEqual(metrics["routed_surface_restore_before_planner_url"], "https://example.com/careers")

    def test_choose_discovery_action_keeps_valid_detail_surface_before_forced_planner(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        metrics = _empty_metrics()
        metrics["_force_discovery_planner"] = True
        metrics["discovery_collection_mode"] = "routed_surface"
        metrics["routing_origin_url"] = "https://example.com/careers"

        class DetailSurfacePage:
            def __init__(self) -> None:
                self.url = "https://example.com/jobs/senior-product-manager"
                self.page_title = "Senior Product Manager"
                self.navigations: list[str] = []

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return self.page_title

            def navigate(self, url: str) -> None:
                self.navigations.append(url)
                self.url = url

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

        page = DetailSurfacePage()
        seen_urls: list[str] = []

        def build_context(
            current_page,
            packet,
            *,
            metrics,
            raw_seen_urls,
            discovery_round,
            budget_target,
            action_budget_remaining,
            previous_visual_snapshot=None,
            previous_visual_summary="",
        ) -> DiscoveryNavigationContext:
            seen_urls.append(current_page.current_url())
            return DiscoveryNavigationContext(
                packet_id="keep-detail-before-planner",
                packet_type="career_page",
                target_url="https://example.com/careers",
                current_url=current_page.current_url(),
                page_title=current_page.title(),
                snapshot_text="Senior Product Manager",
                surface_kind="detail_page",
                candidate_surface_quality="detail_ready",
                surface_belief="detail_page",
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            )

        with patch.object(LocalCuratorBackend, "_build_discovery_navigation_context", side_effect=build_context), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(action="scroll", reason="detail_planner_context", confidence=0.7),
        ):
            decision = backend._choose_career_page_discovery_action(
                page=page,
                packet={
                    "packet_type": "career_page",
                    "packet_id": "keep-detail-before-planner",
                    "target_url": "https://example.com/careers",
                },
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "scroll")
        self.assertEqual(page.navigations, [])
        self.assertEqual(seen_urls, ["https://example.com/jobs/senior-product-manager"])
        self.assertFalse(metrics["routed_surface_restore_before_planner"])
        self.assertEqual(metrics["routed_surface_restore_before_planner_reason"], "")
        self.assertEqual(metrics["routed_surface_restore_before_planner_url"], "")

    def test_choose_discovery_action_does_not_stop_on_routed_surface_with_unused_matched_actions(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {"packet_type": "career_page", "packet_id": "career-routed-stop", "target_url": "https://jobs.example.com/search"}
        metrics = _empty_metrics()
        metrics["discovery_collection_mode"] = "routed_surface"

        with patch.object(
            LocalCuratorBackend,
            "_build_discovery_navigation_context",
            return_value=DiscoveryNavigationContext(
                packet_id="career-routed-stop",
                packet_type="career_page",
                target_url="https://jobs.example.com/search",
                current_url="https://jobs.example.com/search",
                page_title="Search Jobs",
                snapshot_text="Product roles",
                surface_kind="search_results",
                candidate_surface_quality="results_dominant",
                board_entry_controls=[],
                ats_targets=[],
                visible_links=[],
                visible_buttons=[],
                search_inputs=["keywords"],
                visible_filter_groups=[{"type": "job_function", "mode": "facet_link", "values": ["Product"]}],
                profile_queries=["Product Manager"],
                profile_function_hints=["Product Manager"],
                surface_belief="search_results",
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
            ),
        ), patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(action="stop", reason="done", confidence=0.4),
        ):
            decision = backend._choose_career_page_discovery_action(
                page=object(),
                packet=packet,
                metrics=metrics,
                raw_seen_urls=set(),
                discovery_round=1,
                budget_target=10,
                action_budget_remaining=3,
                underperforming=True,
            )

        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual(decision.action, "click_category_link")
        self.assertEqual(decision.target, "Product")
        self.assertEqual(metrics["discovery_override_reason"], "routed_surface_unused_matched_actions")
        self.assertIn("job_function:Product", metrics["routed_surface_unused_matched_actions"])
        self.assertTrue(metrics["discovery_planner_candidate_actions"])
        self.assertEqual(metrics["discovery_planner_surface_belief"], "search_results")

    def test_record_discovery_action_result_tracks_query_variant_type(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()

        backend._record_discovery_action_result(
            packet={"packet_id": "query-variant", "packet_type": "career_page", "target_url": "https://example.com/careers"},
            metrics=metrics,
            backend_name="browserless_v2",
            decision=DiscoveryNavigationDecision(action="use_search_field", target="Product Manager", reason="visible_search_field", confidence=0.8),
            outcome="ineffective",
            surface_changed=False,
            candidate_title_overlap=0.0,
            submission_method="",
            target="Product Manager",
            collection_mode="global_fallback",
            preflight_used=False,
            preflight_replanned=False,
        )

        self.assertEqual(metrics["discovery_planner_query_variants_tried"][0]["query"], "Product Manager")
        self.assertEqual(metrics["discovery_planner_query_variants_tried"][0]["type"], "function")

    def test_preflight_reveal_click_can_unblock_category_action(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_description = ("Responsibilities build product strategy and own roadmap. " * 40).strip()

        class RevealCategoryPage:
            def __init__(self) -> None:
                self.revealed = False
                self.clicked_category = False
                self.url = "https://example.com/careers"

            def collect_links(self):
                if self.clicked_category:
                    return [{"href": "https://example.com/jobs/pm-3", "text": "Senior Product Manager"}]
                links = [{"href": f"https://example.com/jobs/irrelevant-{index}", "text": f"Lead Marketer {index}"} for index in range(1, 11)]
                if self.revealed:
                    links.append({"href": "https://example.com/careers/product", "text": "Product"})
                return links

            def click_first_visible(self, selectors, timeout_ms: int):
                selector_text = " ".join(str(item) for item in selectors)
                if "See more" in selector_text and not self.revealed:
                    self.revealed = True
                    return "button:has-text(\"See more\")"
                if "Product" in selector_text and self.revealed:
                    self.clicked_category = True
                    return "a:has-text(\"Product\")"
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    buttons = ["See more"]
                    if self.revealed:
                        buttons.append("Product")
                    return json.dumps({"buttons": buttons, "search_inputs": []})
                if "window.scrollBy" in code:
                    return "scrolled"
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Careers categories"

        page = RevealCategoryPage()
        packet = {"packet_type": "career_page", "packet_id": "career-preflight", "target_url": "https://example.com/careers"}
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            return_value=DiscoveryNavigationDecision(
                action="click_category_link",
                target="Product",
                reason="product_category_visible",
                confidence=0.9,
            ),
        ), patch.object(
            LocalCuratorBackend,
            "_attempt_listing_capture",
            return_value=(
                ScrapedJobCapture(
                    source="Example",
                    external_id="pm-3",
                    title="Senior Product Manager",
                    company="Example Company",
                    location="Toronto, ON",
                    job_url="https://example.com/jobs/pm-3",
                    raw_description=long_description,
                    raw_description_source="browser_dom",
                    raw_description_capture_notes="dom_capture",
                    application_type="external",
                    priority=False,
                    source_url="https://example.com/careers",
                ),
                None,
            ),
        ):
            captures, blocked_reason, _ = backend._process_career_page_listing_rounds(
                page,
                browser=object(),
                packet=packet,
                metrics=metrics,
                backend_name="playwright_mcp",
                detail_runtime=None,
                detail_backend_name=None,
                fallback_retry=0,
                listing_limit=10,
                stop_after_first_valid_capture=True,
            )

        self.assertEqual(blocked_reason, "")
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0]["title"], "Senior Product Manager")
        self.assertEqual(metrics["discovery_preflight_reveal_clicks"], 1)
        self.assertGreaterEqual(metrics["discovery_preflight_steps"], 1)
        self.assertTrue(metrics["discovery_preflight_replanned"])

    def test_ineffective_search_falls_back_before_round_expansion(self) -> None:
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_description = ("Responsibilities build product strategy and own roadmap. " * 40).strip()

        class SearchThenCategoryPage:
            def __init__(self) -> None:
                self.clicked_category = False
                self.searches = []
                self.url = "https://example.com/careers"

            def collect_links(self):
                if self.clicked_category:
                    return [{"href": "https://example.com/jobs/pm-4", "text": "Senior Product Manager"}]
                links = [{"href": f"https://example.com/jobs/irrelevant-{index}", "text": f"Lead Marketer {index}"} for index in range(1, 11)]
                links.append({"href": "https://example.com/careers/product", "text": "Product"})
                return links

            def click_first_visible(self, selectors, timeout_ms: int):
                selector_text = " ".join(str(item) for item in selectors)
                if "Product" in selector_text:
                    self.clicked_category = True
                    return "a:has-text(\"Product\")"
                return None

            def run_code_text(self, code: str) -> str:
                if "search_inputs" in code:
                    return json.dumps({"buttons": ["Product", "Search"], "search_inputs": ["Search jobs"]})
                if "queryText" in code:
                    marker = "const query = "
                    start = code.index(marker) + len(marker)
                    end = code.index(";", start)
                    self.searches.append(json.loads(code[start:end]))
                    return "submitted_enter"
                if "window.scrollBy" in code:
                    return "scrolled"
                return ""

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def current_url(self) -> str:
                return self.url

            def title(self) -> str:
                return "Example Careers"

            def snapshot_text(self, max_chars: int) -> str:
                return "Careers search and categories"

        page = SearchThenCategoryPage()
        packet = {"packet_type": "career_page", "packet_id": "career-fallback", "target_url": "https://example.com/careers"}
        metrics = _empty_metrics()

        with patch.object(
            LocalCuratorBackend,
            "_plan_discovery_navigation_with_llm",
            side_effect=[
                DiscoveryNavigationDecision(action="use_search_field", target="Product Manager", reason="search_first", confidence=0.9),
                DiscoveryNavigationDecision(action="click_category_link", target="Product", reason="fallback_category", confidence=0.9),
            ],
        ), patch.object(
            LocalCuratorBackend,
            "_attempt_listing_capture",
            return_value=(
                ScrapedJobCapture(
                    source="Example",
                    external_id="pm-4",
                    title="Senior Product Manager",
                    company="Example Company",
                    location="Toronto, ON",
                    job_url="https://example.com/jobs/pm-4",
                    raw_description=long_description,
                    raw_description_source="browser_dom",
                    raw_description_capture_notes="dom_capture",
                    application_type="external",
                    priority=False,
                    source_url="https://example.com/careers",
                ),
                None,
            ),
        ):
            captures, blocked_reason, _ = backend._process_career_page_listing_rounds(
                page,
                browser=object(),
                packet=packet,
                metrics=metrics,
                backend_name="playwright_mcp",
                detail_runtime=None,
                detail_backend_name=None,
                fallback_retry=0,
                listing_limit=10,
                stop_after_first_valid_capture=True,
            )

        self.assertEqual(blocked_reason, "")
        self.assertEqual(len(captures), 1)
        self.assertEqual(captures[0]["title"], "Senior Product Manager")
        self.assertEqual(metrics["listing_discovery_rounds"], 1)
        self.assertEqual(metrics["discovery_actions_ineffective"], 1)
        self.assertEqual(metrics["discovery_search_queries"][0], "Product Manager")
        self.assertEqual(metrics["discovery_planner_actions"][0]["outcome"], "ineffective")
        self.assertEqual(metrics["discovery_planner_actions"][1]["action"], "click_category_link")

    def test_direct_job_link_ats_pivot_uses_api_when_route_is_reconstructable(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_type": "career_page",
            "packet_id": "direct-job-link",
            "target_url": "https://careers.example.com",
        }
        metrics = _empty_metrics()
        candidates = [
            ListingCandidate(
                href="https://jobs.lever.co/veeva/88077c95-4672-4011-aaaa-bbbbbbbbbbbb",
                text="Senior Product Manager",
                identity="career_page",
            )
        ]

        with patch.object(LocalCuratorBackend, "_try_ats_api_fetch_for_route", return_value=[{"title": "Senior Product Manager"}]), patch.object(
            LocalCuratorBackend,
            "_process_api_job_results",
            return_value={"status": "completed", "captures": [{"title": "Senior Product Manager"}]},
        ) as process_api:
            result = backend._try_direct_job_link_ats_pivot(
                candidates,
                packet,
                metrics=metrics,
                detail_runtime=None,
                detail_backend_name=None,
            )

        self.assertIsNotNone(result)
        self.assertTrue(metrics["direct_job_link_ats_attempted"])
        self.assertTrue(metrics["direct_job_link_ats_used"])
        self.assertEqual(metrics["direct_job_link_ats_platform"], "Lever")
        process_api.assert_called_once()

    def test_direct_job_link_partial_detection_refreshes_hint_without_forcing_api(self) -> None:
        backend = LocalCuratorBackend(load_config(REPO_ROOT))
        packet = {
            "packet_type": "career_page",
            "packet_id": "direct-job-link-partial",
            "target_url": "https://careers.example.com",
        }
        metrics = _empty_metrics()
        candidates = [
            ListingCandidate(
                href="https://careers.example.com/apply/product-manager",
                text="Product Manager",
                identity="career_page",
            )
        ]
        partial_detection = UnifiedDetectionResult(
            ats_platform="Lever",
            ats_match_stage="direct_job_link",
            slug="veeva",
            slug_normalized="veeva",
            slug_source="embedded_url",
            direct_api_candidate=False,
            route=AtsRouteResult(
                ats_platform="Lever",
                match_stage="direct_job_link",
                strategy="browser",
                target_url="https://jobs.lever.co/veeva",
                slug="veeva",
                api_url="https://api.lever.co/v0/postings/veeva?mode=json",
                detail_mode="inline_firehose",
                match_reason="lever_direct_job_link",
            ),
        )

        with patch.object(LocalCuratorBackend, "_detect_site_state", return_value=partial_detection), patch.object(
            LocalCuratorBackend, "_refresh_ats_hint_cache"
        ) as refresh_cache, patch.object(LocalCuratorBackend, "_try_ats_api_fetch_for_route") as api_fetch:
            result = backend._try_direct_job_link_ats_pivot(
                candidates,
                packet,
                metrics=metrics,
                detail_runtime=None,
                detail_backend_name=None,
            )

        self.assertIsNone(result)
        self.assertTrue(metrics["direct_job_link_ats_attempted"])
        self.assertFalse(metrics["direct_job_link_ats_used"])
        refresh_cache.assert_called_once()
        api_fetch.assert_not_called()

    def test_routed_surface_marks_planner_escalation_before_forcing_stop(self) -> None:
        config = load_config(REPO_ROOT)
        backend = LocalCuratorBackend(config)
        packet = {
            "packet_type": "career_page",
            "packet_id": "early-escalate",
            "target_url": "https://careers.example.com",
        }
        metrics = _empty_metrics()
        metrics["zero_candidate_route_recovery_attempted"] = True
        metrics["routing_surface_changed"] = True
        metrics["discovery_collection_mode"] = "routed_surface"
        invalid_action = DiscoveryActionResult(
            attempted=True,
            outcome="invalid",
            action="click_category_link",
            target="Remote",
            reason="no_safe_target",
            surface_changed=False,
        )

        should_stop = backend._should_early_stop_underperforming_routed_surface(
            packet,
            metrics=metrics,
            action_result=invalid_action,
        )

        self.assertFalse(should_stop)
        self.assertTrue(metrics["career_page_early_planner_escalation"])
        self.assertEqual(
            metrics["career_page_early_planner_reason"],
            "routed_surface_underperforming_after_zero_candidate_recovery",
        )
        self.assertTrue(metrics["routed_surface_planner_eligible"])
        self.assertEqual(
            metrics["routed_surface_planner_trigger"],
            "routed_surface_underperforming_after_zero_candidate_recovery",
        )
        self.assertTrue(metrics["_force_discovery_planner"])

        metrics["discovery_planner_attempted"] = True
        self.assertTrue(
            backend._should_early_stop_underperforming_routed_surface(
                packet,
                metrics=metrics,
                action_result=invalid_action,
            )
        )

    def test_peoplesoft_routed_surface_escalates_with_family_specific_reason(self) -> None:
        config = load_config(REPO_ROOT)
        backend = LocalCuratorBackend(config)
        packet = {
            "packet_type": "career_page",
            "packet_id": "peoplesoft-early-escalate",
            "target_url": "https://www.wsib.ca/en/careers",
        }
        metrics = _empty_metrics()
        metrics["zero_candidate_route_recovery_attempted"] = True
        metrics["routing_surface_changed"] = True
        metrics["discovery_collection_mode"] = "routed_surface"
        metrics["frontend_provider"] = "PeopleSoft"
        metrics["frontend_provider_strategy"] = "peoplesoft_hcm_browser"

        invalid_action = DiscoveryActionResult(
            attempted=True,
            outcome="invalid",
            action="click_category_link",
            target="Remote",
            reason="no_safe_target",
            surface_changed=False,
        )

        self.assertFalse(
            backend._should_early_stop_underperforming_routed_surface(
                packet,
                metrics=metrics,
                action_result=invalid_action,
            )
        )
        self.assertTrue(metrics["career_page_early_planner_escalation"])
        self.assertEqual(
            metrics["career_page_early_planner_reason"],
            "peoplesoft_hcm_underperforming_after_zero_candidate_recovery",
        )
        self.assertTrue(metrics["_force_discovery_planner"])


class AtsApiExtractionTest(unittest.TestCase):
    """Tests for the three-tier portal extraction strategy (v3.0)."""

    # ------------------------------------------------------------------ helpers

    def _make_backend(self, extra_browser_cfg=None):
        config = load_config(REPO_ROOT)
        config["browser"]["ats_api_extraction_enabled"] = True
        config["browser"]["career_page_hybrid_extraction"] = True
        if extra_browser_cfg:
            config["browser"].update(extra_browser_cfg)
        return LocalCuratorBackend(config)

    def _long_desc(self):
        return (
            "About the role Responsibilities Build product strategy and own roadmap. "
            "Requirements 7+ years in product, experimentation, and stakeholder alignment. "
        ) * 20

    # ------------------------------------------------------------------ slug extraction

    def test_extract_ats_slug_from_greenhouse_path(self):
        from career_agent.local_curator import _extract_ats_slug
        self.assertEqual(_extract_ats_slug("https://boards.greenhouse.io/examplecorp", "Greenhouse"), "examplecorp")

    def test_extract_ats_slug_from_lever_path(self):
        from career_agent.local_curator import _extract_ats_slug
        self.assertEqual(_extract_ats_slug("https://jobs.lever.co/examplecorp", "Lever"), "examplecorp")

    def test_extract_ats_slug_from_ashby_path(self):
        from career_agent.local_curator import _extract_ats_slug
        self.assertEqual(_extract_ats_slug("https://jobs.ashbyhq.com/examplecorp", "Ashby"), "examplecorp")

    def test_extract_ats_slug_from_greenhouse_embed_query_param(self):
        from career_agent.local_curator import _extract_ats_slug
        slug = _extract_ats_slug("https://boards.greenhouse.io/embed/job_board?for=examplecorp", "Greenhouse")
        self.assertEqual(slug, "examplecorp")

    def test_extract_ats_slug_returns_none_for_empty_url(self):
        from career_agent.local_curator import _extract_ats_slug
        self.assertIsNone(_extract_ats_slug("", "Greenhouse"))

    # ------------------------------------------------------------------ HTML stripper

    def test_strip_html_removes_tags(self):
        from career_agent.local_curator import _strip_html
        self.assertEqual(_strip_html("<p>Hello <b>world</b></p>"), "Hello world")

    def test_strip_html_decodes_entities(self):
        from career_agent.local_curator import _strip_html
        # &nbsp; → space; trailing re.sub collapses consecutive whitespace to one space
        self.assertEqual(_strip_html("&amp; &lt;b&gt; &quot;foo&quot; &nbsp;bar"), "& <b> \"foo\" bar")

    def test_strip_html_empty_string(self):
        from career_agent.local_curator import _strip_html
        self.assertEqual(_strip_html(""), "")

    # ------------------------------------------------------------------ response normalizer

    def test_parse_ats_api_response_greenhouse(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = {
            "jobs": [
                {"id": 123, "title": "PM", "absolute_url": "https://greenhouse.io/job/123",
                 "location": {"name": "Toronto"}, "content": "<p>Job desc</p>"},
                {"id": 456, "title": "", "absolute_url": "https://greenhouse.io/job/456",
                 "location": {"name": "Toronto"}, "content": ""},  # should be filtered (no title)
            ]
        }
        jobs = _parse_ats_api_response(data, "Greenhouse")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "PM")
        self.assertEqual(jobs[0]["external_id"], "123")
        self.assertEqual(jobs[0]["location"], "Toronto")
        self.assertEqual(jobs[0]["raw_description"], "")
        self.assertEqual(jobs[0]["raw_description_source"], "")
        self.assertEqual(jobs[0]["_ats_inline_detail_html"], "<p>Job desc</p>")

    def test_parse_ats_api_response_lever_includes_description(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = [
            {"id": "abc-123", "text": "Engineer", "hostedUrl": "https://jobs.lever.co/co/abc-123",
             "categories": {"location": "Remote"}, "descriptionBody": "<p>Build things.</p>"},
        ]
        jobs = _parse_ats_api_response(data, "Lever")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Engineer")
        self.assertEqual(jobs[0]["raw_description"], "")
        self.assertEqual(jobs[0]["raw_description_source"], "")
        self.assertEqual(jobs[0]["_ats_inline_detail_html"], "<p>Build things.</p>")

    def test_parse_ats_api_response_lever_recovers_nested_location(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = [
            {
                "id": "abc-124",
                "text": "Engineer",
                "hostedUrl": "https://jobs.lever.co/co/abc-124",
                "location": {"city": "Toronto", "country": "Canada"},
                "descriptionBody": "<p>Build things.</p>",
            },
        ]
        jobs = _parse_ats_api_response(data, "Lever")
        self.assertEqual(jobs[0]["location"], "Toronto, Canada")

    def test_parse_ats_api_response_lever_appends_remote_hint_when_helpful(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = [
            {
                "id": "abc-125",
                "text": "Engineer",
                "hostedUrl": "https://jobs.lever.co/co/abc-125",
                "categories": {"location": "Canada", "commitment": "Remote"},
                "descriptionBody": "<p>Build things.</p>",
            },
        ]
        jobs = _parse_ats_api_response(data, "Lever")
        self.assertEqual(jobs[0]["location"], "Canada (Remote)")

    def test_parse_ats_api_response_ashby_includes_description(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = {
            "jobs": [
                {"id": "xyz", "title": "Designer", "jobUrl": "https://jobs.ashbyhq.com/co/xyz",
                 "primaryLocation": {"locationStr": "NYC"}, "descriptionHtml": "<p>Design stuff.</p>"},
            ]
        }
        jobs = _parse_ats_api_response(data, "Ashby")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Designer")
        self.assertEqual(jobs[0]["location"], "NYC")
        self.assertEqual(jobs[0]["raw_description"], "")

    def test_parse_ats_api_response_ashby_infers_company_from_route(self):
        from career_agent.ats_router import classify_ats_route
        from career_agent.local_curator import _parse_ats_api_response

        route = classify_ats_route("https://jobs.ashbyhq.com/1password")
        data = {
            "jobs": [
                {
                    "id": "xyz",
                    "title": "Designer",
                    "jobUrl": "https://jobs.ashbyhq.com/1password/xyz",
                    "primaryLocation": {"locationStr": "NYC"},
                },
            ]
        }

        jobs = _parse_ats_api_response(data, "Ashby", route)

        self.assertEqual(jobs[0]["company"], "1Password")

    def test_parse_ats_api_response_ashby_prefers_top_level_location(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = {
            "jobs": [
                {
                    "id": "xyz",
                    "title": "Designer",
                    "jobUrl": "https://jobs.ashbyhq.com/co/xyz",
                    "location": "Remote (Canada)",
                    "primaryLocation": None,
                    "descriptionHtml": "<p>Design stuff.</p>",
                },
            ]
        }
        jobs = _parse_ats_api_response(data, "Ashby")
        self.assertEqual(jobs[0]["location"], "Remote (Canada)")

    def test_parse_ats_api_response_ashby_recovers_address_location(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = {
            "jobs": [
                {
                    "id": "xyz",
                    "title": "Designer",
                    "jobUrl": "https://jobs.ashbyhq.com/co/xyz",
                    "location": "",
                    "address": {
                        "postalAddress": {
                            "addressLocality": "Toronto",
                            "addressRegion": "ON",
                            "addressCountry": "CA",
                        }
                    },
                    "descriptionHtml": "<p>Design stuff.</p>",
                },
            ]
        }
        jobs = _parse_ats_api_response(data, "Ashby")
        self.assertEqual(jobs[0]["location"], "Toronto, ON, CA")

    def test_parse_ats_api_response_ashby_recovers_locations_array(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = {
            "jobs": [
                {
                    "id": "xyz",
                    "title": "Designer",
                    "jobUrl": "https://jobs.ashbyhq.com/co/xyz",
                    "locations": [
                        {"locationName": "Toronto, ON"},
                        {"locationStr": "Remote - Canada"},
                    ],
                    "descriptionHtml": "<p>Design stuff.</p>",
                },
            ]
        }
        jobs = _parse_ats_api_response(data, "Ashby")
        self.assertEqual(jobs[0]["location"], "Toronto, ON | Remote - Canada")

    def test_parse_ats_api_response_filters_jobs_without_url(self):
        from career_agent.local_curator import _parse_ats_api_response
        data = {"jobs": [{"id": 1, "title": "No URL job", "absolute_url": "", "location": {"name": ""}, "content": "x"}]}
        jobs = _parse_ats_api_response(data, "Greenhouse")
        self.assertEqual(len(jobs), 0)

    def test_parse_ats_api_response_workday_normalizes_relative_urls(self):
        from career_agent.ats_router import classify_ats_route
        from career_agent.local_curator import _parse_ats_api_response

        route = classify_ats_route("https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers")
        data = {
            "jobPostings": [
                {
                    "title": "Senior Product Manager",
                    "externalPath": "/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
                    "locationsText": "Toronto, ON",
                    "postedOn": "Posted Today",
                    "bulletFields": ["R12345"],
                }
            ]
        }

        jobs = _parse_ats_api_response(data, "Workday", route)

        self.assertEqual(len(jobs), 1)
        self.assertEqual(
            jobs[0]["job_url"],
            "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
        )
        self.assertEqual(jobs[0]["location"], "Toronto, ON")
        self.assertEqual(jobs[0]["external_id"], "R12345")

    def test_parse_ats_api_response_workday_short_external_path_keeps_portal_scope(self):
        from career_agent.ats_router import classify_ats_route
        from career_agent.local_curator import _parse_ats_api_response

        route = classify_ats_route("https://sanofi.wd3.myworkdayjobs.com/SanofiCareers")
        data = {
            "jobPostings": [
                {
                    "title": "Market Access Manager",
                    "externalPath": "/job/Ningbo/Market-Access-Manager_R12345",
                    "locationsText": "Ningbo",
                    "postedOn": "Posted Today",
                    "bulletFields": ["R12345"],
                }
            ]
        }

        jobs = _parse_ats_api_response(data, "Workday", route)

        self.assertEqual(len(jobs), 1)
        self.assertEqual(
            jobs[0]["job_url"],
            "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers/job/Ningbo/Market-Access-Manager_R12345",
        )
        self.assertEqual(jobs[0]["company"], "Sanofi")
        self.assertEqual(jobs[0]["_ats_detail_external_path"], "job/Ningbo/Market-Access-Manager_R12345")

    def test_parse_ats_api_response_smartrecruiters_normalizes_content(self):
        from career_agent.local_curator import _parse_ats_api_response

        data = {
            "content": [
                {
                    "id": "sr-1",
                    "name": "Product Manager",
                    "ref": "https://jobs.smartrecruiters.com/examplecorp/product-manager",
                    "location": {"city": "Toronto", "country": "Canada"},
                    "releasedDate": "2026-04-01T00:00:00Z",
                }
            ]
        }

        jobs = _parse_ats_api_response(data, "SmartRecruiters")

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Product Manager")
        self.assertEqual(jobs[0]["location"], "Toronto, Canada")
        self.assertEqual(jobs[0]["external_id"], "sr-1")

    def test_strong_duplicate_precheck_requires_strong_identity_not_title(self):
        backend = self._make_backend()
        packet = {
            "packet_id": "career-dup-no-strong-identity",
            "packet_type": "career_page",
            "company": "Example Corp",
            "target_url": "https://jobs.example.com",
        }
        job = {
            "title": "Senior Product Manager",
            "job_url": "",
            "location": "Toronto, ON",
            "external_id": "",
        }

        result = backend._strong_duplicate_precheck(job, packet)

        self.assertEqual(result["status"], "capture")
        self.assertEqual(result["decision"], "capture")

    # ------------------------------------------------------------------ config predicates

    def test_ats_api_enabled_respects_config_flag(self):
        backend_on = self._make_backend({"ats_api_extraction_enabled": True})
        backend_off = self._make_backend({"ats_api_extraction_enabled": False})
        self.assertTrue(backend_on._ats_api_enabled())
        self.assertFalse(backend_off._ats_api_enabled())

    def test_career_page_hybrid_enabled_respects_config_flag(self):
        backend_on = self._make_backend({"career_page_hybrid_extraction": True})
        backend_off = self._make_backend({"career_page_hybrid_extraction": False})
        self.assertTrue(backend_on._career_page_hybrid_enabled())
        self.assertFalse(backend_off._career_page_hybrid_enabled())

    # ------------------------------------------------------------------ API fetch → process_api_job_results (Lever/Ashby - full desc)

    def test_career_page_packet_uses_api_when_lever_api_returns_jobs(self):
        """When the Lever API returns jobs with descriptions, captures use employer_api source."""
        long_desc = self._long_desc()
        # _try_ats_api_fetch returns already-normalized dicts (output of _parse_ats_api_response)
        normalized_api_jobs = [
            {
                "title": "Senior PM",
                "job_url": "https://jobs.lever.co/co/abc",
                "location": "Toronto",
                "raw_description": long_desc,
                "external_id": "abc",
                "raw_description_source": "employer_api",
            }
        ]

        backend = self._make_backend()
        context = {
            "source_packets": [
                {
                    "packet_id": "career-1b-examplecorp",
                    "packet_type": "career_page",
                    "company": "Example Corp",
                    "ats_platform": "Lever",
                    "target_url": "https://jobs.lever.co/examplecorp",
                    "tier": "1B",
                }
            ]
        }

        with patch.object(
            LocalCuratorBackend, "_try_ats_api_fetch", return_value=normalized_api_jobs
        ), patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=unittest.mock.MagicMock()):
            results = backend.run_context(context)

        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["captures"]), 1)
        cap = result["captures"][0]
        self.assertEqual(cap["title"], "Senior PM")
        self.assertEqual(cap["company"], "Example Corp")
        self.assertEqual(cap["raw_description_source"], "employer_api")
        self.assertIn("Build product", cap["raw_description"])
        self.assertTrue(result["metrics"]["ats_api_extraction_used"])

    def test_ashby_api_capture_trims_boilerplate_tail_before_validation(self):
        backend = self._make_backend()
        context = {
            "source_packets": [
                {
                    "packet_id": "career-1password",
                    "packet_type": "career_page",
                    "company": "1Password",
                    "ats_platform": "Ashby",
                    "target_url": "https://jobs.ashbyhq.com/1password",
                    "tier": "1B",
                }
            ]
        }
        raw_description = (
            "About the role Responsibilities Build secure product experiences. Qualifications 8+ years of product management. "
            * 10
        ) + " Equal opportunity employer. Privacy notice."
        normalized_api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/1password/abcd",
                "location": "Remote (United States | Canada)",
                "raw_description": raw_description,
                "external_id": "abcd",
                "raw_description_source": "employer_api",
            }
        ]

        with patch.object(LocalCuratorBackend, "_try_ats_api_fetch", return_value=normalized_api_jobs), patch.object(
            LocalCuratorBackend, "_load_browser_runtime", return_value=unittest.mock.MagicMock()
        ):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        capture = results[0]["captures"][0]
        self.assertEqual(capture["location"], "Remote (United States | Canada)")
        self.assertNotIn("Equal opportunity employer", capture["raw_description"])

    def test_process_api_job_results_ranks_by_profile_relevance_before_writing(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_desc = self._long_desc()
        packet = {
            "packet_id": "career-api-rank",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Lead Marketer",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/1",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "1",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/2",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "2",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/3",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "3",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Recovery Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/4",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "4",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Technical Roadmap",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/5",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "5",
                "raw_description_source": "employer_api",
            },
        ]

        result = backend._process_api_job_results(api_jobs, packet, backend_name="ats_api")

        self.assertEqual(result["status"], "completed")
        self.assertEqual([capture["title"] for capture in result["captures"]], ["Senior Product Manager", "Product Manager"])
        self.assertEqual(len(result["metrics"]["listing_relevance_decisions"]), 5)
        self.assertEqual(result["metrics"]["listing_urls_skipped_relevance"], 3)

    def test_process_api_job_results_skips_hard_excludes_before_validation(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_desc = self._long_desc()
        packet = {
            "packet_id": "career-api-skip",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 10,
        }
        api_jobs = [
            {
                "title": "Lead Marketer",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/1",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "1",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/2",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "2",
                "raw_description_source": "employer_api",
            },
        ]

        with patch.object(backend, "_validate_capture", wraps=backend._validate_capture) as validate_mock:
            result = backend._process_api_job_results(api_jobs, packet, backend_name="ats_api")

        self.assertEqual(result["status"], "completed")
        self.assertEqual([capture["title"] for capture in result["captures"]], ["Senior Product Manager"])
        self.assertEqual(validate_mock.call_count, 1)

    def test_process_api_job_results_preserves_api_order_for_relevance_ties(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_desc = self._long_desc()
        packet = {
            "packet_id": "career-api-tie",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/first",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "first",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/second",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "second",
                "raw_description_source": "employer_api",
            },
        ]

        result = backend._process_api_job_results(api_jobs, packet, backend_name="ats_api")

        self.assertEqual([capture["external_id"] for capture in result["captures"]], ["first", "second"])

    def test_process_api_job_results_still_applies_structural_validation_after_ranking(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_desc = self._long_desc()
        packet = {
            "packet_id": "career-api-validation",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/top-invalid",
                "location": "",
                "raw_description": long_desc,
                "external_id": "top-invalid",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/valid",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "valid",
                "raw_description_source": "employer_api",
            },
        ]

        original_validate_capture = backend._validate_capture

        def validate_side_effect(capture, current_url, notes, body_text, packet):
            quality = original_validate_capture(capture, current_url=current_url, notes=notes, body_text=body_text, packet=packet)
            if capture.external_id == "top-invalid":
                quality.valid = False
                quality.errors = ["synthetic_invalid_for_test"]
            return quality

        with patch.object(backend, "_validate_capture", side_effect=validate_side_effect):
            result = backend._process_api_job_results(api_jobs, packet, backend_name="ats_api")

        self.assertEqual(result["status"], "completed")
        self.assertEqual([capture["external_id"] for capture in result["captures"]], ["valid"])

    def test_process_api_job_results_hybrid_enriches_short_api_description(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        packet = {
            "packet_id": "career-api-hybrid-short",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/short",
                "location": "Toronto, ON",
                "raw_description": "Responsibilities own roadmap.",
                "external_id": "short",
                "raw_description_source": "employer_api",
            },
        ]
        browser_capture = ScrapedJobCapture(
            source="Ashby",
            external_id="short",
            title="Senior Product Manager",
            company="Example Corp",
            location="Toronto, ON",
            posted_date=None,
            job_url="https://jobs.ashbyhq.com/examplecorp/short",
            raw_description=("Responsibilities own roadmap and drive execution. " * 30).strip(),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            priority=False,
            source_url="https://jobs.ashbyhq.com/examplecorp",
        )

        class FakePage:
            def navigate(self, url: str) -> None:
                self.url = url

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def close(self) -> None:
                return None

        class FakeRuntime:
            def new_page(self):
                return FakePage()

        with patch.object(backend, "_extract_from_current_page", return_value=(browser_capture, None)):
            result = backend._process_api_job_results(
                api_jobs,
                packet,
                backend_name="ats_api",
                detail_runtime=FakeRuntime(),
                detail_backend_name="playwright_mcp",
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["captures"][0]["external_id"], "short")
        self.assertEqual(result["captures"][0]["raw_description_source"], "browser_dom")
        self.assertEqual(result["metrics"]["ats_api_hybrid_attempted"], 1)
        self.assertEqual(result["metrics"]["ats_api_hybrid_succeeded"], 1)
        self.assertEqual(result["metrics"]["ats_api_hybrid_salvaged_captures"], 1)

    def test_process_api_job_results_skips_duplicate_before_detail_fetch(self):
        backend = self._make_backend()
        packet = {
            "packet_id": "career-api-dup-precheck",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Workday",
            "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
                "location": "Toronto, ON",
                "raw_description": "",
                "external_id": "R12345",
                "_ats_detail_external_path": "en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
            },
        ]

        with patch.object(
            backend,
            "_strong_duplicate_precheck",
            return_value={"status": "skip", "decision": "duplicate_skip"},
        ), patch.object(
            backend,
            "_ats_detail_api_fetch",
            side_effect=AssertionError("detail fetch should not run after duplicate precheck"),
        ):
            result = backend._process_api_job_results(api_jobs, packet, backend_name="ats_api")

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["reason"], "duplicate_only_no_new_records")
        self.assertEqual(result["metrics"]["duplicate_skips"], 1)
        self.assertEqual(result["metrics"]["duplicates_skipped_pre_detail"], 1)
        self.assertEqual(result["metrics"]["detail_fetch_attempted"], 0)

    def test_process_api_job_results_uses_workday_detail_api_before_browser_fallback(self):
        backend = self._make_backend()
        packet = {
            "packet_id": "career-api-workday-detail",
            "packet_type": "career_page",
            "company": "",
            "ats_platform": "Workday",
            "target_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
                "location": "Toronto, ON",
                "raw_description": "",
                "external_id": "R12345",
                "_ats_detail_external_path": "en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345",
            },
        ]
        enriched = dict(api_jobs[0])
        enriched["raw_description"] = self._long_desc()
        enriched["raw_description_source"] = "employer_api"
        enriched["_ats_detail_source"] = "workday_session_detail"
        enriched["_ats_detail_endpoint"] = "https://sanofi.wd3.myworkdayjobs.com/wday/cxs/sanofi/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"

        with patch.object(backend, "_ats_detail_api_fetch", return_value=enriched) as detail_fetch_mock, patch.object(
            backend,
            "_extract_from_current_page",
            side_effect=AssertionError("browser fallback should not run after successful Workday detail API fetch"),
        ):
            result = backend._process_api_job_results(
                api_jobs,
                packet,
                backend_name="ats_api",
                detail_runtime=object(),
                detail_backend_name="playwright_mcp",
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["captures"][0]["external_id"], "R12345")
        self.assertEqual(result["captures"][0]["company"], "Sanofi")
        self.assertEqual(result["captures"][0]["raw_description_source"], "employer_api")
        self.assertEqual(result["captures"][0]["artifacts"]["ats_detail_fetch"]["detail_source"], "workday_session_detail")
        self.assertEqual(detail_fetch_mock.call_count, 1)

    def test_workday_detail_api_fetch_strips_short_job_prefix_from_external_path(self):
        backend = self._make_backend()
        packet = {
            "packet_id": "career-api-workday-detail-short-path",
            "packet_type": "career_page",
            "company": "",
            "ats_platform": "Workday",
            "target_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers",
        }
        route = classify_ats_route(packet["target_url"])
        metrics = _empty_metrics()
        job = {
            "title": "Market Access Manager",
            "job_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers/job/Ningbo/Market-Access-Manager_R12345",
            "_ats_detail_external_path": "job/Ningbo/Market-Access-Manager_R12345",
        }

        class _FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return json.dumps(
                    {
                        "jobPostingInfo": {
                            "jobDescription": "<p>" + ("Responsibilities " * 20) + "</p>",
                            "externalUrl": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers/job/Ningbo/Market-Access-Manager_R12345",
                        }
                    }
                ).encode("utf-8")

        class _FakeOpener:
            def __init__(self):
                self.urls = []

            def open(self, req, timeout=15):
                self.urls.append(req.full_url)
                return _FakeResponse()

        opener = _FakeOpener()

        with patch.object(backend, "_get_or_create_workday_session_opener", return_value=opener):
            enriched = backend._workday_detail_api_fetch(route, job, packet, metrics=metrics)

        self.assertIsNotNone(enriched)
        self.assertEqual(
            opener.urls,
            ["https://sanofi.wd3.myworkdayjobs.com/wday/cxs/sanofi/SanofiCareers/job/Ningbo/Market-Access-Manager_R12345"],
        )
        self.assertEqual(
            enriched["_ats_detail_endpoint"],
            "https://sanofi.wd3.myworkdayjobs.com/wday/cxs/sanofi/SanofiCareers/job/Ningbo/Market-Access-Manager_R12345",
        )
        self.assertEqual(enriched["company"], "Sanofi")
        self.assertEqual(enriched["raw_description_source"], "employer_api")

    def test_process_api_job_results_hybrid_enriches_missing_recoverable_location(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_desc = ("Responsibilities own roadmap in Toronto, ON and partner with design and engineering. " * 12).strip()
        packet = {
            "packet_id": "career-api-hybrid-location",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/missing-location",
                "location": "",
                "raw_description": long_desc,
                "external_id": "missing-location",
                "raw_description_source": "employer_api",
            },
        ]
        browser_capture = ScrapedJobCapture(
            source="Ashby",
            external_id="missing-location",
            title="Senior Product Manager",
            company="Example Corp",
            location="Toronto, ON",
            posted_date=None,
            job_url="https://jobs.ashbyhq.com/examplecorp/missing-location",
            raw_description=("Responsibilities own roadmap and drive execution. " * 30).strip(),
            raw_description_source="browser_dom",
            raw_description_capture_notes="dom_capture",
            application_type="external",
            priority=False,
            source_url="https://jobs.ashbyhq.com/examplecorp",
        )

        class FakePage:
            def navigate(self, url: str) -> None:
                self.url = url

            def wait_for_timeout(self, timeout_ms: int) -> None:
                return None

            def close(self) -> None:
                return None

        class FakeRuntime:
            def new_page(self):
                return FakePage()

        with patch.object(backend, "_extract_from_current_page", return_value=(browser_capture, None)):
            result = backend._process_api_job_results(
                api_jobs,
                packet,
                backend_name="ats_api",
                detail_runtime=FakeRuntime(),
                detail_backend_name="playwright_mcp",
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["captures"][0]["location"], "Toronto, ON")
        self.assertEqual(result["metrics"]["ats_api_hybrid_attempted"], 1)
        self.assertEqual(result["metrics"]["ats_api_hybrid_succeeded"], 1)

    def test_process_api_job_results_does_not_hybrid_retry_nonrecoverable_error(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_desc = self._long_desc()
        packet = {
            "packet_id": "career-api-no-hybrid",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 2,
        }
        api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/nonrecoverable",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "nonrecoverable",
                "raw_description_source": "employer_api",
            },
        ]

        def invalid_quality(*args, **kwargs):
            return ExtractionQualitySummary(
                valid=False,
                errors=["synthetic_invalid_for_test"],
                warnings=[],
                description_chars=len(long_desc),
                boilerplate_tail_detected=False,
                location_recoverable=False,
                company_inferred=False,
                detail_signal_present=True,
                detail_signals=["detail_url", "role_title", "title_company_location"],
            )

        with patch.object(backend, "_validate_capture", side_effect=invalid_quality), patch.object(
            backend,
            "_extract_from_current_page",
            side_effect=AssertionError("hybrid enrichment should not run for nonrecoverable errors"),
        ):
            result = backend._process_api_job_results(
                api_jobs,
                packet,
                backend_name="ats_api",
                detail_runtime=object(),
                detail_backend_name="playwright_mcp",
            )

        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["metrics"]["ats_api_hybrid_attempted"], 0)
        self.assertEqual(result["reason"], "synthetic_invalid_for_test")

    def test_rank_api_jobs_skips_explicit_hybrid_outside_allowed_country(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        metrics = _empty_metrics()

        ranked = backend._rank_api_jobs_for_profile(
            [
                {
                    "title": "Senior Product Manager",
                    "job_url": "https://jobs.example.com/outside",
                    "location": "New York, United States (Hybrid)",
                },
                {
                    "title": "Senior Product Manager",
                    "job_url": "https://jobs.example.com/remote",
                    "location": "Remote",
                },
            ],
            {"packet_type": "career_page", "target_url": "https://jobs.example.com"},
            metrics,
            backend_name="ats_api",
        )

        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["job"]["job_url"], "https://jobs.example.com/remote")
        self.assertEqual(metrics["listing_urls_skipped_location"], 1)
        self.assertEqual(metrics["listing_location_reason_counts"]["hybrid_outside_CA"], 1)

    def test_synthesize_blocked_reason_uses_routed_surface_and_ats_context(self):
        backend = LocalCuratorBackend(load_config(REPO_ROOT))

        self.assertEqual(
            backend._synthesize_blocked_reason(
                {"packet_type": "career_page"},
                {"routing_handoff_result": "navigated", "listing_discovery_stop_reason": "source_exhausted"},
                "",
            ),
            "no_jobs_visible_on_surface",
        )
        self.assertEqual(
            backend._synthesize_blocked_reason(
                {"packet_type": "career_page"},
                {"post_route_ats_pivot_reason": "workday_target", "listing_discovery_stop_reason": "source_exhausted"},
                "",
            ),
            "ats_target_recovery_failed",
        )
        self.assertEqual(
            backend._synthesize_blocked_reason(
                {"packet_type": "career_page"},
                {"listing_discovery_stop_reason": "underperforming_surface_stagnated"},
                "",
            ),
            "no_jobs_visible_on_surface",
        )
        self.assertEqual(
            backend._synthesize_blocked_reason(
                {"packet_type": "career_page"},
                {
                    "listing_discovery_stop_reason": "underperforming_surface_stagnated",
                    "discovery_search_queries": ["Product Manager"],
                },
                "",
            ),
            "routed_search_exhausted_no_relevant_jobs",
        )
        self.assertEqual(
            backend._synthesize_blocked_reason(
                {"packet_type": "career_page"},
                {
                    "listing_discovery_stop_reason": "underperforming_surface_stagnated",
                    "listing_urls_skipped_relevance": 4,
                },
                "",
            ),
            "no_relevant_listing_candidates",
        )
        self.assertEqual(
            backend._synthesize_blocked_reason(
                {"packet_type": "career_page"},
                {},
                "workday_detail_page_loaded_but_content_missing",
            ),
            "detail_page_loaded_but_content_missing",
        )

    def test_process_api_job_results_stop_after_first_valid_capture_uses_ranked_order(self):
        config = load_config(REPO_ROOT)
        config["profiles"]["default_profile"] = "default"
        backend = LocalCuratorBackend(config)
        long_desc = self._long_desc()
        packet = {
            "packet_id": "career-api-stop",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Ashby",
            "target_url": "https://jobs.ashbyhq.com/examplecorp",
            "max_listing_candidates": 10,
            "stop_after_first_valid_capture": True,
        }
        api_jobs = [
            {
                "title": "Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/lower",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "lower",
                "raw_description_source": "employer_api",
            },
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.ashbyhq.com/examplecorp/higher",
                "location": "Toronto, ON",
                "raw_description": long_desc,
                "external_id": "higher",
                "raw_description_source": "employer_api",
            },
        ]

        result = backend._process_api_job_results(api_jobs, packet, backend_name="ats_api")

        self.assertEqual(len(result["captures"]), 1)
        self.assertEqual(result["captures"][0]["external_id"], "higher")
        self.assertEqual(result["metrics"]["listing_urls_attempted"], 1)

    def test_process_api_job_results_persists_compact_ats_api_snapshot(self):
        backend = self._make_backend()
        packet = {
            "packet_id": "career-api-artifact",
            "packet_type": "career_page",
            "company": "Example Corp",
            "ats_platform": "Lever",
            "target_url": "https://jobs.lever.co/examplecorp",
        }
        api_jobs = [
            {
                "title": "Senior Product Manager",
                "job_url": "https://jobs.lever.co/examplecorp/abc",
                "location": "Toronto, ON",
                "raw_description": self._long_desc(),
                "external_id": "abc",
                "raw_description_source": "employer_api",
                "_ats_platform": "Lever",
                "_ats_strategy": "api",
                "_ats_target_url": "https://jobs.lever.co/examplecorp",
                "_ats_router_stage": "url",
                "_ats_router_match_reason": "lever_hostname",
                "_ats_api_endpoint": "https://api.lever.co/v0/postings/examplecorp?mode=json",
                "_ats_api_query": "",
                "_ats_api_offset": 0,
                "_ats_api_limit": 0,
                "_ats_api_snapshot_mode": "ats_api",
                "_raw_api_fragment": {"id": "abc", "text": "Senior Product Manager", "hostedUrl": "https://jobs.lever.co/examplecorp/abc"},
            }
        ]

        result = backend._process_api_job_results(api_jobs, packet, backend_name="ats_api")

        capture = result["captures"][0]
        self.assertIn("artifacts", capture)
        self.assertIn("ats_api_response", capture["artifacts"])
        self.assertEqual(capture["artifacts"]["ats_api_response"]["ats_platform"], "Lever")
        self.assertTrue(result["metrics"]["ats_api_response_snapshot_persisted"])
        self.assertGreater(result["metrics"]["ats_api_response_snapshot_bytes"], 0)

    def test_career_page_packet_falls_back_to_browser_when_api_returns_none(self):
        """When _try_ats_api_fetch returns None the browser path is used unchanged."""
        long_desc = self._long_desc()

        class FakePage:
            def __init__(self):
                self.url = ""
            def navigate(self, url):
                self.url = url
            def close(self):
                pass
            def current_url(self):
                return self.url
            def title(self):
                return "PM Role - Example Corp Careers"
            def wait_for_timeout(self, ms):
                pass
            def collect_links(self):
                return [{"href": "https://jobs.lever.co/examplecorp/abc"}]
            def click_first_visible(self, selectors, timeout_ms):
                return None
            def body_text(self):
                return long_desc
            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": long_desc}]
            def first_text(self, selectors, timeout_ms=500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior PM"
                if "company" in first:
                    return "Example Corp"
                return "Toronto, ON"
            def read_text(self, selector, timeout_ms=750):
                return None
            def snapshot_text(self, max_chars):
                return "snapshot"
            def run_code_text(self, code):
                if "section_heading" in code or "headingPatterns" in code:
                    return json.dumps([{"selector": "section", "text": long_desc}])
                return ""

        class FakeRuntime:
            def new_page(self):
                return FakePage()
            def close(self):
                pass

        backend = self._make_backend()
        context = {
            "source_packets": [
                {
                    "packet_id": "career-1b-examplecorp",
                    "packet_type": "career_page",
                    "company": "Example Corp",
                    "ats_platform": "Lever",
                    "target_url": "https://jobs.lever.co/examplecorp",
                    "tier": "1B",
                }
            ]
        }

        with patch.object(LocalCuratorBackend, "_try_ats_api_fetch", return_value=None), \
             patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=FakeRuntime()):
            results = backend.run_context(context)

        self.assertEqual(results[0]["status"], "completed")
        self.assertFalse(results[0]["metrics"]["ats_api_extraction_used"])
        self.assertFalse(results[0]["metrics"]["planner_invoked"])

    # ------------------------------------------------------------------ hybrid Browserless+MCP loop

    def test_hybrid_extraction_uses_mcp_runtime_for_detail_pages(self):
        """career_page + career_page_hybrid_extraction → MCP handles detail pages."""
        long_desc = self._long_desc()

        class FakeSearchPage:
            """Browserless search page: returns listing URLs."""
            def __init__(self):
                self.url = ""
            def navigate(self, url):
                self.url = url
            def close(self):
                pass
            def current_url(self):
                return self.url
            def title(self):
                return "Example Corp Careers"
            def wait_for_timeout(self, ms):
                pass
            def collect_links(self):
                return [{"href": "https://jobs.lever.co/examplecorp/abc"}]
            def click_first_visible(self, selectors, timeout_ms):
                return None
            def body_text(self):
                return "careers page"
            def extract_text_candidates(self, selectors):
                return []
            def first_text(self, selectors, timeout_ms=500):
                return None
            def read_text(self, selector, timeout_ms=750):
                return None
            def snapshot_text(self, max_chars):
                return "careers"
            def run_code_text(self, code):
                return ""

        class FakeDetailPage:
            """MCP detail page: returns full JD."""
            def __init__(self):
                self.url = ""
            def navigate(self, url):
                self.url = url
            def close(self):
                pass
            def current_url(self):
                return self.url
            def title(self):
                return "Senior PM - Example Corp"
            def wait_for_timeout(self, ms):
                pass
            def collect_links(self):
                return []
            def click_first_visible(self, selectors, timeout_ms):
                return None
            def body_text(self):
                return long_desc
            def extract_text_candidates(self, selectors):
                return [{"selector": "main", "text": long_desc}]
            def first_text(self, selectors, timeout_ms=500):
                first = list(selectors)[0]
                if "h1" in first:
                    return "Senior PM"
                if "company" in first:
                    return "Example Corp"
                return "Toronto, ON"
            def read_text(self, selector, timeout_ms=750):
                return None
            def snapshot_text(self, max_chars):
                return "snapshot"
            def run_code_text(self, code):
                if "section_heading" in code or "headingPatterns" in code:
                    return json.dumps([{"selector": "section", "text": long_desc}])
                return ""

        class FakeBrowserlessRuntime:
            def new_page(self):
                return FakeSearchPage()
            def close(self):
                pass

        class FakeMcpRuntime:
            def new_page(self):
                return FakeDetailPage()
            def close(self):
                pass

        # API fetch returns None → forces browser path; MCP runtime injected as detail_runtime
        backend = self._make_backend({"ats_api_extraction_enabled": False, "career_page_hybrid_extraction": True})
        context = {
            "source_packets": [
                {
                    "packet_id": "career-1a-examplecorp",
                    "packet_type": "career_page",
                    "company": "Example Corp",
                    "ats_platform": "Lever",
                    "target_url": "https://jobs.lever.co/examplecorp",
                    "tier": "1A",
                }
            ]
        }

        browserless_rt = FakeBrowserlessRuntime()
        mcp_rt = FakeMcpRuntime()

        def fake_get_cached_runtime(runtimes, backend_name):
            if backend_name == "browserless_v2":
                return browserless_rt
            if backend_name == "playwright_mcp":
                return mcp_rt
            raise RuntimeError(f"unexpected backend: {backend_name}")

        with patch.object(LocalCuratorBackend, "_get_cached_runtime", side_effect=fake_get_cached_runtime), \
             patch.object(LocalCuratorBackend, "_load_browser_runtime", return_value=browserless_rt):
            results = backend.run_context(context)

        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["captures"]), 1)
        cap = result["captures"][0]
        self.assertEqual(cap["title"], "Senior PM")
        self.assertTrue(result["metrics"]["career_page_hybrid_extraction_used"])
        self.assertFalse(result["metrics"]["ats_api_extraction_used"])

    # ------------------------------------------------------------------ new metrics in _empty_metrics

    def test_empty_metrics_contains_new_keys(self):
        from career_agent.local_curator import _empty_metrics
        m = _empty_metrics()
        self.assertIn("ats_api_extraction_used", m)
        self.assertIn("career_page_hybrid_extraction_used", m)
        self.assertIn("llm_usage_available", m)
        self.assertIn("llm_usage_source", m)
        self.assertIn("routing_handoff_result", m)
        self.assertIn("routing_surface_changed", m)
        self.assertIn("routing_origin_url", m)
        self.assertIn("routing_post_navigation_url", m)
        self.assertIn("routing_selected_candidate_reasons", m)
        self.assertIn("routed_surface_restore_before_planner", m)
        self.assertIn("routed_surface_restore_before_planner_reason", m)
        self.assertIn("routed_surface_restore_before_planner_url", m)
        self.assertIn("effective_surface_mode", m)
        self.assertIn("effective_surface_frame_count", m)
        self.assertIn("routed_surface_preflight_action", m)
        self.assertIn("ats_cache_lookup_attempted", m)
        self.assertIn("ats_cache_hit", m)
        self.assertIn("ats_cache_refreshed", m)
        self.assertIn("first_job_ats_pivot_attempted", m)
        self.assertIn("first_job_ats_pivot_used", m)
        self.assertIn("frontend_provider", m)
        self.assertIn("slug", m)
        self.assertIn("direct_api_pivot_attempted", m)
        self.assertIn("direct_job_link_ats_attempted", m)
        self.assertIn("network_detection_attempted", m)
        self.assertIn("career_page_early_planner_escalation", m)
        self.assertIn("git_sha", m)
        self.assertIn("packet_result_class", m)
        self.assertIn("zero_candidate_route_recovery_attempted", m)
        self.assertIn("zero_candidate_route_recovery_outcome", m)
        self.assertIn("discovery_decision_overridden", m)
        self.assertIn("discovery_override_reason", m)
        self.assertIn("discovery_replan_attempted", m)
        self.assertIn("discovery_replan_trigger_reason", m)
        self.assertIn("discovery_replan_planner_bypassed", m)
        self.assertIn("discovery_replan_selected_action", m)
        self.assertIn("detail_salvage_attempted", m)
        self.assertIn("detail_salvage_used", m)
        self.assertIn("detail_salvage_source", m)
        self.assertIn("detail_navigation_targets_exhausted", m)
        self.assertIn("manual_validation_evidence_summary", m)
        self.assertIn("manual_validation_query_observations", m)
        self.assertIn("manual_validation_link_samples", m)
        self.assertIn("manual_validation_action_samples", m)
        self.assertIn("manual_validation_stagnation_samples", m)
        self.assertIn("manual_validation_selected_listing", m)
        self.assertIn("manual_validation_detail_signals", m)
        self.assertIn("manual_validation_salvage_attempts", m)
        self.assertIn("final_evidence_persisted", m)
        self.assertIn("final_evidence_manifest_path", m)
        self.assertIn("final_evidence_html_path", m)
        self.assertIn("final_evidence_text_path", m)
        self.assertIn("final_evidence_ref_hash", m)
        self.assertIn("final_evidence_capture_reason", m)
        self.assertIn("final_evidence_url", m)
        self.assertIn("final_evidence_title", m)
        self.assertIn("final_evidence_log_path", m)
        self.assertIn("final_evidence_log_line", m)
        self.assertIn("final_evidence_log_ref", m)
        self.assertIn("final_evidence_confirmation_attempted", m)
        self.assertIn("final_evidence_confirmation_verdict", m)
        self.assertIn("final_evidence_confirmation_agrees", m)
        self.assertIn("final_evidence_confirmation_contradiction", m)
        self.assertIn("final_evidence_confirmation_recommended_action", m)
        self.assertIn("final_evidence_confirmation_reason", m)
        self.assertIn("final_evidence_confirmation_confidence", m)
        self.assertIn("final_evidence_confirmation_log_path", m)
        self.assertIn("final_evidence_confirmation_log_line", m)
        self.assertIn("final_evidence_confirmation_log_ref", m)
        self.assertIn("final_snapshot_persisted", m)
        self.assertIn("final_snapshot_path", m)
        self.assertIn("final_snapshot_ref_hash", m)
        self.assertIn("final_snapshot_capture_reason", m)
        self.assertIn("final_snapshot_url", m)
        self.assertIn("final_snapshot_title", m)
        self.assertIn("final_snapshot_log_path", m)
        self.assertIn("final_snapshot_log_line", m)
        self.assertIn("final_snapshot_log_ref", m)
        self.assertIn("discovery_recovery_shortcut_used", m)
        self.assertIn("discovery_recovery_shortcut_reason", m)
        self.assertIn("discovery_recovery_shortcut_action", m)
        self.assertFalse(m["ats_api_extraction_used"])
        self.assertFalse(m["career_page_hybrid_extraction_used"])
        self.assertFalse(m["llm_usage_available"])
        self.assertFalse(m["routing_surface_changed"])
        self.assertFalse(m["direct_api_pivot_attempted"])
        self.assertFalse(m["career_page_early_planner_escalation"])
        self.assertEqual(m["git_sha"], _current_app_git_sha())
        self.assertFalse(m["discovery_decision_overridden"])
        self.assertFalse(m["discovery_replan_attempted"])
        self.assertFalse(m["discovery_replan_planner_bypassed"])
        self.assertEqual(m["discovery_replan_trigger_reason"], "")
        self.assertEqual(m["discovery_replan_selected_action"], "")
        self.assertFalse(m["detail_salvage_attempted"])
        self.assertFalse(m["detail_salvage_used"])
        self.assertEqual(m["detail_salvage_source"], "")
        self.assertEqual(m["detail_navigation_targets_exhausted"], [])
        self.assertEqual(m["manual_validation_evidence_summary"], {})
        self.assertEqual(m["manual_validation_query_observations"], [])
        self.assertEqual(m["manual_validation_link_samples"], [])
        self.assertEqual(m["manual_validation_action_samples"], [])
        self.assertEqual(m["manual_validation_stagnation_samples"], [])
        self.assertEqual(m["manual_validation_selected_listing"], {})
        self.assertEqual(m["manual_validation_detail_signals"], {})
        self.assertEqual(m["manual_validation_salvage_attempts"], [])
        self.assertFalse(m["final_evidence_persisted"])
        self.assertEqual(m["final_evidence_manifest_path"], "")
        self.assertEqual(m["final_evidence_html_path"], "")
        self.assertEqual(m["final_evidence_text_path"], "")
        self.assertEqual(m["final_evidence_ref_hash"], "")
        self.assertEqual(m["final_evidence_capture_reason"], "")
        self.assertEqual(m["final_evidence_url"], "")
        self.assertEqual(m["final_evidence_title"], "")
        self.assertEqual(m["final_evidence_log_path"], "")
        self.assertEqual(m["final_evidence_log_line"], 0)
        self.assertEqual(m["final_evidence_log_ref"], "")
        self.assertFalse(m["final_evidence_confirmation_attempted"])
        self.assertEqual(m["final_evidence_confirmation_verdict"], "")
        self.assertFalse(m["final_evidence_confirmation_agrees"])
        self.assertFalse(m["final_evidence_confirmation_contradiction"])
        self.assertEqual(m["final_evidence_confirmation_recommended_action"], "")
        self.assertEqual(m["final_evidence_confirmation_reason"], "")
        self.assertEqual(m["final_evidence_confirmation_confidence"], 0.0)
        self.assertEqual(m["final_evidence_confirmation_log_path"], "")
        self.assertEqual(m["final_evidence_confirmation_log_line"], 0)
        self.assertEqual(m["final_evidence_confirmation_log_ref"], "")
        self.assertFalse(m["final_snapshot_persisted"])
        self.assertEqual(m["final_snapshot_path"], "")
        self.assertEqual(m["final_snapshot_ref_hash"], "")
        self.assertEqual(m["final_snapshot_capture_reason"], "")
        self.assertEqual(m["final_snapshot_url"], "")
        self.assertEqual(m["final_snapshot_title"], "")
        self.assertEqual(m["final_snapshot_log_path"], "")
        self.assertEqual(m["final_snapshot_log_line"], 0)
        self.assertEqual(m["final_snapshot_log_ref"], "")
        self.assertFalse(m["discovery_recovery_shortcut_used"])
        self.assertEqual(m["discovery_recovery_shortcut_reason"], "")
        self.assertEqual(m["discovery_recovery_shortcut_action"], "")

    def test_local_curator_facade_reexports_split_symbols(self) -> None:
        import career_agent.local_curator as local_curator_module

        expected_symbols = [
            "DescriptionCandidate",
            "DiscoveryNavigationContext",
            "LocalCuratorBackend",
            "run_local_curator",
            "_empty_metrics",
            "_merge_metrics",
            "_trace_from_packet_result",
            "_packet_trace_from_packet_result",
            "choose_best_description_candidate",
            "_extract_ats_slug",
            "_strip_html",
            "_parse_ats_api_response",
        ]

        for symbol in expected_symbols:
            self.assertTrue(hasattr(local_curator_module, symbol), msg=f"missing local_curator export: {symbol}")


if __name__ == "__main__":
    unittest.main()
