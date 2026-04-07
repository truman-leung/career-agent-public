# ==============================================================================
# Copyright (c) 2026 Truman Chi Yau Leung. All rights reserved.
# PROPRIETARY COMPILATION & ARCHITECTURE NOTICE
#
# This file is part of a system governed by the PolyForm Noncommercial 1.0.0
# License and the project Terms of Service.
#
# While the raw syntax may be AI-generated, the architectural compilation,
# API integrations, and systems design are proprietary.
#
# Execution requires an active, authenticated API connection to the backend
# service. Commercial use (including enterprise integration, revenue
# generation, or SaaS deployment) is strictly prohibited without a paid
# commercial agreement.
#
# See TERMS_OF_SERVICE.md and LICENSE.md for details.
# ==============================================================================
from __future__ import annotations

import importlib
import json
import sys
from typing import Any, Dict, List
from urllib import error as urllib_error
from urllib import request as urllib_request
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .browser_auth import DEFAULT_LINKEDIN_SESSION_CHECK_URL, linkedin_session_probe
from .browser_browserless import BrowserlessBrowserRuntime, browserless_connection_summary
from .browser_mcp import (
    RECOMMENDED_PYTHON,
    PlaywrightMcpBrowserRuntime,
    PlaywrightMcpClient,
    format_python_version,
    probe_playwright_mcp_http_endpoint,
    python_version_supported,
)
from .curator_persistence import inspect_curator_run_lock
from .llm import resolve_runtime_settings


RECOMMENDED_COMMAND_PREFIX = ".venv-curator/bin/python -m career_agent.cli"


def _redact_browserless_url(url: str) -> str:
    """Remove secrets from Browserless connection URLs [redaction] before they reach logs or summaries."""

    parsed = urlparse(str(url or ""))
    if not parsed.scheme:
        return ""
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if "token" in query:
        query["token"] = "REDACTED"
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", urlencode(query), ""))


def _dependency_available(name: str) -> bool:
    """Check whether an optional package is installed [dependency check] without crashing preflight imports."""

    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _fetch_json(url: str, timeout_seconds: int) -> Dict[str, Any]:
    """Fetch the small JSON health payload [health payload] used by runtime connectivity checks."""

    request = urllib_request.Request(url, headers={"accept": "application/json"})
    with urllib_request.urlopen(request, timeout=timeout_seconds) as response:
        payload = response.read().decode("utf-8", "replace")
    return json.loads(payload)


def _check_ollama(runtime: Dict[str, Any], timeout_seconds: int) -> Dict[str, Any]:
    """Verify the configured Ollama backend [LLM backend] is reachable and serving the requested model."""

    result = {
        "ok": False,
        "warning": "",
        "error": "",
        "model_present": False,
    }
    if str(runtime.get("backend") or "") != "ollama":
        result["ok"] = True
        result["warning"] = "curator backend is not ollama; skipped Ollama-specific preflight"
        return result
    base_url = str(runtime.get("base_url") or "").rstrip("/")
    model_name = str(runtime.get("model") or "")
    if not base_url:
        result["error"] = "curator_llm.base_url is not configured"
        return result
    try:
        payload = _fetch_json(f"{base_url}/api/tags", timeout_seconds)
    except urllib_error.URLError as exc:
        result["error"] = f"could not reach Ollama at {base_url}: {getattr(exc, 'reason', exc)}"
        return result
    except Exception as exc:
        result["error"] = f"failed to read Ollama model tags from {base_url}: {exc}"
        return result
    models = payload.get("models") or []
    names = {
        str(item.get("name") or "")
        for item in models
        if isinstance(item, dict)
    }
    result["model_present"] = model_name in names if model_name else False
    result["ok"] = bool(base_url and (not model_name or result["model_present"]))
    if model_name and not result["model_present"]:
        result["error"] = f"configured curator model {model_name!r} was not listed by Ollama at {base_url}"
    return result


def _check_playwright_mcp_sdk(mcp_url: str, timeout_seconds: int) -> Dict[str, Any]:
    """Prove the Playwright MCP SDK [browser session layer] can open and close a real session before Curator starts."""

    result = {
        "ok": False,
        "error": "",
    }
    if not python_version_supported():
        result["error"] = (
            f"Playwright MCP support requires Python >= 3.10; current runtime is {format_python_version()}."
        )
        return result
    if not (_dependency_available("mcp") and _dependency_available("httpx")):
        result["error"] = "missing required packages for Playwright MCP SDK: mcp and/or httpx"
        return result
    client = PlaywrightMcpClient(mcp_url, timeout_seconds=max(1, min(timeout_seconds, 10)))
    try:
        client.start()
    except Exception as exc:
        result["error"] = str(exc)
        return result
    try:
        result["ok"] = True
        return result
    finally:
        client.close()


def _check_browserless_sdk(browser_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Verify Browserless runtime setup [browser backend setup] before a run depends on it."""

    result = {
        "ok": False,
        "error": "",
    }
    if not python_version_supported():
        result["error"] = (
            f"Browserless v2 support requires Python >= 3.10; current runtime is {format_python_version()}."
        )
        return result
    if not _dependency_available("playwright"):
        result["error"] = "missing required package for Browserless v2: playwright"
        return result
    runtime: BrowserlessBrowserRuntime | None = None
    try:
        runtime = BrowserlessBrowserRuntime({"browser": browser_cfg})
        result["ok"] = True
        return result
    except Exception as exc:
        result["error"] = str(exc)
        return result
    finally:
        if runtime is not None:
            runtime.close()


def _check_linkedin_session(browser_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Confirm the chosen browser backend [browser backend] can reach LinkedIn with an authenticated session."""

    result = {
        "ok": False,
        "error": "",
    }
    check_url = str(browser_cfg.get("linkedin_session_check_url") or DEFAULT_LINKEDIN_SESSION_CHECK_URL)
    backend = str(browser_cfg.get("backend") or "playwright_mcp")
    runtime = None
    page = None
    try:
        if backend == "browserless_v2":
            if not _dependency_available("playwright"):
                result["error"] = "missing required package for Browserless v2: playwright"
                return result
            runtime = BrowserlessBrowserRuntime({"browser": browser_cfg})
        else:
            mcp_url = str(browser_cfg.get("mcp_url") or "").strip()
            if not mcp_url:
                result["error"] = "browser.mcp_url is not configured"
                return result
            if not python_version_supported():
                result["error"] = (
                    f"Playwright MCP support requires Python >= 3.10; current runtime is {format_python_version()}."
                )
                return result
            if not (_dependency_available("mcp") and _dependency_available("httpx")):
                result["error"] = "missing required packages for Playwright MCP SDK: mcp and/or httpx"
                return result
            runtime = PlaywrightMcpBrowserRuntime({"browser": browser_cfg})
        page = runtime.new_page()
        page.navigate(check_url)
        page.wait_for_timeout(int(browser_cfg.get("session_verification_timeout_seconds", 15) or 15) * 1000)
        probe = linkedin_session_probe(page)
        result["ok"] = bool(probe.get("auth_detected"))
        if not result["ok"]:
            result["error"] = str(probe.get("auth_block_reason") or "linkedin session missing")
        return result
    except Exception as exc:
        result["error"] = str(exc)
        return result
    finally:
        try:
            if page is not None:
                page.close()
        finally:
            if runtime is not None:
                runtime.close()


def _browserless_configured(browser_cfg: Dict[str, Any]) -> bool:
    """Tell preflight whether Browserless has enough configuration [backend readiness] to be usable."""

    return bool(
        str(browser_cfg.get("browserless_ws_url_base") or "").strip()
        or str(browser_cfg.get("browserless_ws_url") or "").strip()
    )


def _direct_detail_backend(browser_cfg: Dict[str, Any]) -> str:
    """Resolve which browser backend [detail backend] Curator will use for job-detail checks."""

    return str(browser_cfg.get("direct_detail_backend") or browser_cfg.get("backend") or "playwright_mcp")


def _navigation_backend(browser_cfg: Dict[str, Any]) -> str:
    """Resolve which browser backend [navigation backend] Curator will use for routed navigation and recovery."""

    configured = str(browser_cfg.get("navigation_backend") or "").strip()
    if configured:
        return configured
    if _browserless_configured(browser_cfg):
        return "browserless_v2"
    return _direct_detail_backend(browser_cfg)


def _browser_cfg_for_backend(browser_cfg: Dict[str, Any], backend: str) -> Dict[str, Any]:
    """Project shared browser config [config projection] onto one concrete backend for validation."""

    payload = dict(browser_cfg)
    payload["backend"] = backend
    return payload


def check_curator_runtime(
    config: Dict[str, Any],
    *,
    check_linkedin_session: bool = False,
    ignore_active_run_lock: bool = False,
) -> Dict[str, Any]:
    """Run the browser and LLM preflight checks [runtime preflight] that gate live Curator execution."""

    warnings: List[str] = []
    fatal_errors: List[str] = []
    browser_cfg = dict(config.get("browser", {}))
    curator_runtime = resolve_runtime_settings(config, "curator")
    lock_status = inspect_curator_run_lock(config)
    python_ok = python_version_supported()
    if not python_ok:
        fatal_errors.append(
            f"Python >= 3.10 is required for the browser-backed Curator; current runtime is {format_python_version()}."
        )
    if lock_status.get("active_curator_lock_stale"):
        warnings.append(
            f"Found a stale active-curator lock at {lock_status.get('active_curator_lock_path')}; it will be replaced on the next run."
        )
    elif lock_status.get("active_curator_lock") and not ignore_active_run_lock:
        fatal_errors.append(
            "Another browser-backed Curator run is already active "
            f"(pid={lock_status.get('active_curator_pid')}, profile={lock_status.get('active_curator_profile')}, "
            f"date={lock_status.get('active_curator_run_date')})."
        )
    primary_backend = str(browser_cfg.get("backend") or "playwright_mcp")
    direct_detail_backend = _direct_detail_backend(browser_cfg)
    navigation_backend = _navigation_backend(browser_cfg)
    linkedin_backend = navigation_backend
    linkedin_browser_cfg = _browser_cfg_for_backend(browser_cfg, linkedin_backend)
    required_deps = ["requests"]
    if direct_detail_backend == "playwright_mcp" or (navigation_backend == "playwright_mcp"):
        required_deps.extend(["mcp", "httpx"])
    if navigation_backend == "browserless_v2" or direct_detail_backend == "browserless_v2" or (check_linkedin_session and linkedin_backend == "browserless_v2"):
        required_deps.append("playwright")
    missing = [name for name in required_deps if not _dependency_available(name)]
    dependencies_ok = not missing
    if missing:
        fatal_errors.append(f"Missing required Python packages: {', '.join(missing)}")

    ollama_status = _check_ollama(curator_runtime, int(curator_runtime.get("timeout_seconds", 10) or 10))
    if ollama_status["warning"]:
        warnings.append(str(ollama_status["warning"]))
    if not ollama_status["ok"]:
        fatal_errors.append(str(ollama_status["error"]))

    mcp_url = str(browser_cfg.get("mcp_url") or "").strip()
    http_probe = probe_playwright_mcp_http_endpoint(mcp_url, timeout_seconds=int(browser_cfg.get("timeout_seconds", 5) or 5)) if mcp_url else {
        "reachable": False,
        "streamable_http": False,
        "status_code": 0,
        "detail": "browser.mcp_url is not configured",
    }
    needs_mcp = direct_detail_backend == "playwright_mcp" or navigation_backend == "playwright_mcp"
    playwright_mcp_http_ok = bool(http_probe.get("reachable") and http_probe.get("streamable_http")) if needs_mcp else True
    if needs_mcp and not playwright_mcp_http_ok:
        fatal_errors.append(
            f"Playwright MCP HTTP preflight failed for {mcp_url or 'unconfigured endpoint'}: "
            f"{http_probe.get('detail') or 'unexpected response'}"
        )

    if needs_mcp and mcp_url and python_ok and dependencies_ok and playwright_mcp_http_ok:
        sdk_status = _check_playwright_mcp_sdk(mcp_url, int(browser_cfg.get("timeout_seconds", 30) or 30))
    else:
        sdk_status = {
            "ok": not needs_mcp,
            "error": (
                "Playwright MCP SDK preflight skipped because Python, dependency, or HTTP-level checks failed"
                if mcp_url
                else "browser.mcp_url is not configured"
            ),
        }
    playwright_mcp_sdk_ok = bool(sdk_status.get("ok"))
    if needs_mcp and not playwright_mcp_sdk_ok and python_ok and dependencies_ok and playwright_mcp_http_ok:
        fatal_errors.append(str(sdk_status.get("error") or "Playwright MCP SDK preflight failed"))

    browserless_browser_cfg = _browser_cfg_for_backend(browser_cfg, "browserless_v2")
    browserless_summary = browserless_connection_summary(browserless_browser_cfg)
    needs_browserless = navigation_backend == "browserless_v2" or direct_detail_backend == "browserless_v2" or (check_linkedin_session and linkedin_backend == "browserless_v2")
    if needs_browserless:
        browserless_sdk_status = _check_browserless_sdk(browserless_browser_cfg)
    else:
        browserless_sdk_status = {"ok": True, "error": "browserless preflight not required"}
    browserless_sdk_ok = bool(browserless_sdk_status.get("ok"))
    if needs_browserless and not browserless_sdk_ok:
        fatal_errors.append(str(browserless_sdk_status.get("error") or "Browserless v2 SDK preflight failed"))

    linkedin_session_status = {
        "ok": False,
        "error": "linkedin session check not requested",
    }
    if check_linkedin_session and python_ok and dependencies_ok:
        if linkedin_backend == "browserless_v2":
            ready_for_linkedin = browserless_sdk_ok
            linkedin_session_status = _check_linkedin_session(linkedin_browser_cfg) if ready_for_linkedin else {
                "ok": False,
                "error": str(browserless_sdk_status.get("error") or "Browserless v2 SDK preflight failed"),
            }
        else:
            ready_for_linkedin = playwright_mcp_http_ok and playwright_mcp_sdk_ok
            linkedin_session_status = _check_linkedin_session(browser_cfg) if ready_for_linkedin else {
                "ok": False,
                "error": str(sdk_status.get("error") or "Playwright MCP SDK preflight failed"),
            }
        if not linkedin_session_status["ok"]:
            fatal_errors.append(
                f"LinkedIn session check failed: {linkedin_session_status['error']}"
            )

    return {
        "python_ok": python_ok,
        "python_version": format_python_version(),
        "dependencies_ok": dependencies_ok,
        "missing_dependencies": missing,
        "ollama_ok": bool(ollama_status["ok"]),
        "playwright_mcp_http_ok": playwright_mcp_http_ok,
        "playwright_mcp_sdk_ok": playwright_mcp_sdk_ok,
        "browserless_sdk_ok": browserless_sdk_ok,
        "linkedin_session_check_ok": bool(linkedin_session_status["ok"]),
        "linkedin_session_check_reason": str(linkedin_session_status.get("error") or ""),
        "fatal_errors": list(dict.fromkeys(error for error in fatal_errors if error)),
        "warnings": list(dict.fromkeys(warning for warning in warnings if warning)),
        "recommended_python": RECOMMENDED_PYTHON,
        "recommended_command_prefix": RECOMMENDED_COMMAND_PREFIX,
        "configured_curator_backend": str(curator_runtime.get("backend") or ""),
        "configured_curator_model": str(curator_runtime.get("model") or ""),
        "configured_ollama_base_url": str(curator_runtime.get("base_url") or ""),
        "configured_mcp_url": mcp_url,
        "configured_browser_backend": primary_backend,
        "configured_direct_detail_backend": direct_detail_backend,
        "configured_navigation_backend": navigation_backend,
        "configured_linkedin_backend": linkedin_backend,
        "configured_browserless_ws_url": str(browser_cfg.get("browserless_ws_url") or ""),
        "configured_browserless_ws_url_base": str(browser_cfg.get("browserless_ws_url_base") or ""),
        "configured_browserless_profile_path": str(browser_cfg.get("browserless_profile_path") or ""),
        "configured_max_backend_fallback_attempts": int(browser_cfg.get("max_backend_fallback_attempts", 0) or 0),
        "mcp_fallback_available": bool(browser_cfg.get("mcp_fallback_enabled", False)),
        "browserless_connection_url": _redact_browserless_url(str(browserless_summary.get("resolved_ws_url") or "")),
        "playwright_mcp_http_status_code": int(http_probe.get("status_code", 0) or 0),
        "playwright_mcp_http_detail": str(http_probe.get("detail") or ""),
        **lock_status,
    }
