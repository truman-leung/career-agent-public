import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from career_agent.browser_browserless import browserless_connection_summary
from career_agent.runtime_preflight import check_curator_runtime
from tests.public_test_helpers import make_public_test_config


class CuratorRuntimePreflightTest(unittest.TestCase):
    def test_browserless_native_profile_uses_user_data_dir_query(self) -> None:
        config = make_public_test_config(Path("."))
        browser_cfg = dict(config["browser"])
        browser_cfg["browserless_ws_url_base"] = "ws://YOUR-BROWSERLESS-HOST:3012/playwright/chromium"
        browser_cfg["browserless_token"] = "secret-token"
        browser_cfg["browserless_connect_mode"] = "native"
        browser_cfg["browserless_profile_path"] = "/data/shared-profile"

        payload = browserless_connection_summary(browser_cfg)

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["user_data_dir"], "/data/shared-profile")
        self.assertEqual(
            payload["launch_payload"],
            '{"userDataDir":"/data/shared-profile","args":["--disable-web-security","--disable-site-isolation-trials"]}',
        )
        parsed = urlparse(payload["resolved_ws_url"])
        query = parse_qs(parsed.query)
        self.assertEqual(
            query.get("launch"),
            ['{"userDataDir":"/data/shared-profile","args":["--disable-web-security","--disable-site-isolation-trials"]}'],
        )
        self.assertEqual(query.get("token"), ["secret-token"])
        self.assertEqual(query.get("stealth"), ["true"])

    def test_browserless_cdp_profile_includes_iframe_flags_in_launch_query(self) -> None:
        config = make_public_test_config(Path("."))
        browser_cfg = dict(config["browser"])
        browser_cfg["browserless_ws_url_base"] = "ws://YOUR-BROWSERLESS-HOST:3012/chromium"
        browser_cfg["browserless_token"] = "secret-token"
        browser_cfg["browserless_connect_mode"] = "cdp"
        browser_cfg["browserless_profile_path"] = "/data/shared-profile"

        payload = browserless_connection_summary(browser_cfg)

        self.assertTrue(payload["ok"])
        self.assertEqual(
            payload["launch_payload"],
            '{"args":["--user-data-dir=/data/shared-profile","--disable-web-security","--disable-site-isolation-trials"]}',
        )
        parsed = urlparse(payload["resolved_ws_url"])
        query = parse_qs(parsed.query)
        self.assertEqual(
            query.get("launch"),
            ['{"args":["--user-data-dir=/data/shared-profile","--disable-web-security","--disable-site-isolation-trials"]}'],
        )

    def test_check_curator_runtime_reports_unsupported_python(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            with patch("career_agent.runtime_preflight.python_version_supported", return_value=False), patch(
                "career_agent.runtime_preflight.format_python_version", return_value="3.9.6"
            ), patch(
                "career_agent.runtime_preflight._dependency_available", return_value=True
            ), patch(
                "career_agent.runtime_preflight._check_ollama", return_value={"ok": True, "warning": "", "error": "", "model_present": True}
            ), patch(
                "career_agent.runtime_preflight.probe_playwright_mcp_http_endpoint",
                return_value={"reachable": True, "streamable_http": True, "status_code": 400, "detail": "Invalid request"},
            ), patch(
                "career_agent.runtime_preflight._check_playwright_mcp_sdk", return_value={"ok": True, "error": ""}
            ), patch(
                "career_agent.runtime_preflight._check_browserless_sdk", return_value={"ok": True, "error": ""}
            ):
                payload = check_curator_runtime(config)

        self.assertFalse(payload["python_ok"])
        self.assertTrue(payload["fatal_errors"])
        self.assertIn("Python >= 3.10", " ".join(payload["fatal_errors"]))

    def test_check_curator_runtime_reports_clean_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            with patch("career_agent.runtime_preflight.python_version_supported", return_value=True), patch(
                "career_agent.runtime_preflight.format_python_version", return_value="3.11.9"
            ), patch(
                "career_agent.runtime_preflight._dependency_available", return_value=True
            ), patch(
                "career_agent.runtime_preflight._check_ollama", return_value={"ok": True, "warning": "", "error": "", "model_present": True}
            ), patch(
                "career_agent.runtime_preflight.probe_playwright_mcp_http_endpoint",
                return_value={"reachable": True, "streamable_http": True, "status_code": 400, "detail": "Invalid request"},
            ), patch(
                "career_agent.runtime_preflight._check_playwright_mcp_sdk", return_value={"ok": True, "error": ""}
            ), patch(
                "career_agent.runtime_preflight._check_browserless_sdk", return_value={"ok": True, "error": ""}
            ):
                payload = check_curator_runtime(config)

        self.assertTrue(payload["python_ok"])
        self.assertTrue(payload["dependencies_ok"])
        self.assertTrue(payload["ollama_ok"])
        self.assertTrue(payload["playwright_mcp_http_ok"])
        self.assertTrue(payload["playwright_mcp_sdk_ok"])
        self.assertEqual(payload["configured_direct_detail_backend"], "playwright_mcp")
        self.assertEqual(payload["configured_navigation_backend"], "browserless_v2")
        self.assertEqual(payload["fatal_errors"], [])

    def test_check_curator_runtime_reports_linkedin_session_failure_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            with patch("career_agent.runtime_preflight.python_version_supported", return_value=True), patch(
                "career_agent.runtime_preflight.format_python_version", return_value="3.11.9"
            ), patch(
                "career_agent.runtime_preflight._dependency_available", return_value=True
            ), patch(
                "career_agent.runtime_preflight._check_ollama", return_value={"ok": True, "warning": "", "error": "", "model_present": True}
            ), patch(
                "career_agent.runtime_preflight.probe_playwright_mcp_http_endpoint",
                return_value={"reachable": True, "streamable_http": True, "status_code": 400, "detail": "Invalid request"},
            ), patch(
                "career_agent.runtime_preflight._check_playwright_mcp_sdk", return_value={"ok": True, "error": ""}
            ), patch(
                "career_agent.runtime_preflight._check_browserless_sdk", return_value={"ok": True, "error": ""}
            ), patch(
                "career_agent.runtime_preflight._check_linkedin_session", return_value={"ok": False, "error": "linkedin_session_missing"}
            ):
                payload = check_curator_runtime(config, check_linkedin_session=True)

        self.assertFalse(payload["linkedin_session_check_ok"])
        self.assertEqual(payload["linkedin_session_check_reason"], "linkedin_session_missing")
        self.assertIn("LinkedIn session check failed", " ".join(payload["fatal_errors"]))

    def test_check_curator_runtime_checks_browserless_for_linkedin_when_configured(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            config["browser"]["browserless_ws_url_base"] = "wss://browserless.example.com/playwright/chromium"
            with patch("career_agent.runtime_preflight.python_version_supported", return_value=True), patch(
                "career_agent.runtime_preflight.format_python_version", return_value="3.11.9"
            ), patch(
                "career_agent.runtime_preflight._dependency_available", return_value=True
            ), patch(
                "career_agent.runtime_preflight._check_ollama", return_value={"ok": True, "warning": "", "error": "", "model_present": True}
            ), patch(
                "career_agent.runtime_preflight.probe_playwright_mcp_http_endpoint",
                return_value={"reachable": True, "streamable_http": True, "status_code": 400, "detail": "Invalid request"},
            ), patch(
                "career_agent.runtime_preflight._check_playwright_mcp_sdk", return_value={"ok": True, "error": ""}
            ), patch(
                "career_agent.runtime_preflight._check_browserless_sdk", return_value={"ok": True, "error": ""}
            ), patch(
                "career_agent.runtime_preflight._check_linkedin_session", return_value={"ok": True, "error": ""}
            ):
                payload = check_curator_runtime(config, check_linkedin_session=True)

        self.assertEqual(payload["configured_browser_backend"], "playwright_mcp")
        self.assertEqual(payload["configured_linkedin_backend"], "browserless_v2")
        self.assertEqual(payload["configured_browserless_ws_url_base"], "wss://browserless.example.com/playwright/chromium")
        self.assertTrue(payload["browserless_sdk_ok"])

    def test_check_curator_runtime_reports_active_curator_lock(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = make_public_test_config(Path(temp_dir))
            active_lock = {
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
            }
            with patch("career_agent.runtime_preflight.inspect_curator_run_lock", return_value=active_lock), patch(
                "career_agent.runtime_preflight.python_version_supported", return_value=True
            ), patch(
                "career_agent.runtime_preflight.format_python_version", return_value="3.11.9"
            ), patch(
                "career_agent.runtime_preflight._dependency_available", return_value=True
            ), patch(
                "career_agent.runtime_preflight._check_ollama", return_value={"ok": True, "warning": "", "error": "", "model_present": True}
            ), patch(
                "career_agent.runtime_preflight.probe_playwright_mcp_http_endpoint",
                return_value={"reachable": True, "streamable_http": True, "status_code": 400, "detail": "Invalid request"},
            ), patch(
                "career_agent.runtime_preflight._check_playwright_mcp_sdk", return_value={"ok": True, "error": ""}
            ), patch(
                "career_agent.runtime_preflight._check_browserless_sdk", return_value={"ok": True, "error": ""}
            ):
                payload = check_curator_runtime(config)

        self.assertTrue(payload["active_curator_lock"])
        self.assertIn("Another browser-backed Curator run is already active", " ".join(payload["fatal_errors"]))


if __name__ == "__main__":
    unittest.main()
