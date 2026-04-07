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

import copy
import json
from pathlib import Path
from typing import Any, Dict


DEFAULT_CONFIG: Dict[str, Any] = {
    "paths": {
        "data_dir": "data",
        "raw_dir": "data/raw",
        "jds_dir": "data/raw/jds",
        "processed_ids_path": "data/processed_ids.json",
        "fresh_keys_path": "data/fresh_keys.json",
        "filtered_dir": "data/filtered",
        "reports_dir": "data/reports",
        "staging_dir": "data/staging",
        "contracts_dir": "data/contracts",
        "quarantine_dir": "data/quarantine",
        "manifests_dir": "data/manifests",
        "logs_dir": "logs",
        "ats_hint_cache_path": "data/staging/ats_hint_cache.json",
        "context_dir": "Profiles/default",
        "profiles_dir": "Profiles",
        "strategy_dir": "Strategy Agent",
    },
    "profiles": {
        "default_profile": "default",
    },
    "contracts": {
        "schema_version": "2.0",
        "write_legacy_files": True,
    },
    "curator": {
        "backend": "external_agent",
        "workflow": "docs/public_placeholders/curator_workflow.md",
        "build_skip_list": True,
        "validate_environment": True,
        "final_snapshot_debug_enabled": False,
        "final_evidence_debug_enabled": False,
        "final_evidence_confirmation_enabled": False,
    },
    "curator_llm": {
        "backend": "ollama",
        "base_url": "http://YOUR-OLLAMA-HOST:11434",
        "api_key": "local",
        "model": "your-local-curator-model",
        "context_window_tokens": 16384,
        "flash_attention": True,
        "kv_cache_type": "q4_0",
        "top_p": None,
        "top_k": None,
        "seed": None,
        "temperature": 0.1,
        "max_output_tokens": 4096,
        "timeout_seconds": 120,
        "max_retries": 2,
        "debug_capture_enabled": False,
        "debug_capture_scope": "failures_only",
        "debug_capture_detail": "sanitized_raw",
        "debug_capture_max_chars": 12000,
    },
    "strategist": {
        "mode_default": "manual",
        "backend": "manual_chat",
        "model": "manual-chat",
        "temperature": 0.3,
        "max_output_tokens": 16384,
        "timeout_seconds": 600,
        "prompt_file": "docs/public_placeholders/strategist_prompt.md",
        "evidence_selection": {
            "default_budget_chars": 4500,
            "soft_overflow_chars": 400,
            "coverage_retry_extra_chars": 800,
            "budget_by_backend": {
                "manual_chat": 4500,
                "claude_cli": 6000,
                "anthropic": 6000,
                "gemini": 5000,
                "ollama": 3500,
                "openai_compatible": 5500,
            },
            "budget_by_model": {
                "gpt-5.4": 6500,
                "claude-opus-4-1": 7000,
                "claude-sonnet-4-6": 6000,
                "gemini-3-pro": 5500,
            },
            "budget_by_family": {
                "gpt": 6500,
                "claude-opus": 7000,
                "claude-sonnet": 6000,
                "gemini-pro": 5500,
            },
            "budget_by_family_band": {
                "qwen2.5": {"<=8b": 3500, "9-14b": 4500, "15b+": 5500},
                "qwen3": {"<=8b": 3500, "9-14b": 5000, "15b+": 6000},
                "gemma3": {"<=8b": 3200, "9-14b": 4200, "15b+": 5200},
                "deepseek-r1": {"<=8b": 3000, "9-14b": 3800, "15b+": 4800},
            },
        },
    },
    "strategist_llm": {
        "backend": "ollama",
        "base_url": "http://YOUR-OLLAMA-HOST:11434",
        "api_key": "local",
        "model": "your-local-curator-model",
        "context_window_tokens": 16384,
        "flash_attention": True,
        "kv_cache_type": "q4_0",
        "top_p": None,
        "top_k": None,
        "seed": None,
        "temperature": 0.3,
        "max_output_tokens": 16384,
        "timeout_seconds": 600,
        "structured_output_mode": "json_schema",
        "max_retries": 2,
    },
    "browser": {
        "backend": "playwright_mcp",
        "mcp_url": "http://YOUR-MCP-HOST:8931/mcp",
        "direct_detail_backend": "playwright_mcp",
        "navigation_backend": "browserless_v2",
        "mcp_fallback_enabled": True,
        "max_backend_fallback_attempts": 2,
        "browserless_ws_url_base": "",
        "browserless_ws_url": "",
        "browserless_token": "",
        "browserless_connect_mode": "native",
        "browserless_profile_path": "/data/shared-profile",
        "browserless_stealth": True,
        "browserless_fallback_enabled": True,
        "allow_cross_origin_iframe_access": True,
        "timeout_seconds": 30,
        "snapshot_mode": "text",
        "planner_snapshot_format": "jpeg",
        "planner_snapshot_quality": 60,
        "recent_network_capture_enabled": True,
        "recent_network_capture_max_events": 30,
        "recent_network_capture_body_chars": 400,
        "allowed_hosts": "*",
        "auth_mode": "persistent_profile",
        "linkedin_session_required": True,
        "linkedin_session_check_url": "https://www.linkedin.com/jobs/",
        "session_verification_timeout_seconds": 15,
        "shared_browser_context": True,
    },
    "scraper": {
        "headless": True,
        "concurrency": 1,
        "max_pages": 5,
        "max_jobs_per_source": 10,
        "career_page_extended_discovery_enabled": True,
        "career_page_extended_discovery_rounds": 3,
        "career_page_extended_discovery_step": 10,
        "career_page_extended_discovery_navigation_step_cap": 4,
        "career_page_extended_discovery_search_query_cap": 3,
        "popup_timeout_ms": 2500,
        "dom_stability_timeout_ms": 1500,
        "gemma_planner_max_steps": 4,
        "planner_multimodal_enabled": True,
        "discovery_planner_multimodal_enabled": False,
        "planner_multimodal_include_previous": True,
        "planner_multimodal_max_images": 2,
        "planner_multimodal_image_max_bytes": 524288,
        "search_recovery_max_attempts": 2,
        "search_provider": "searxng",
        "searxng_base_url": "",
        "searxng_timeout_seconds": 15,
        "searxng_max_attempts": 2,
        "searxng_rate_limit_enabled": True,
        "searxng_min_delay_seconds": 2,
        "searxng_max_delay_seconds": 5,
        "linkedin_min_sleep_ms": 1200,
        "linkedin_max_sleep_ms": 2400,
        "adapters": {
            "generic": True,
            "linkedin": True,
            "workday": True,
            "greenhouse": True,
            "lever": True,
            "ashby": True,
        },
        "linkedin": {
            "enabled": True,
        },
    },
    "reporting": {
        "markdown_enabled": True,
        "html_enabled": True,
        "template": "templates/email_template.html",
    },
    "execution": {
        "default_mode": "manual",
        "start_step": "compile",
    },
}


def _parse_scalar(value: str) -> Any:
    """Turn a simple text value into a typed value [scalar parsing] so the lightweight config loader stays useful."""

    value = value.strip()
    if not value:
        return ""
    if value.startswith(("'", '"')) and value.endswith(("'", '"')):
        return value[1:-1]
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value.lower() in {"null", "none"}:
        return None
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def _parse_simple_yaml(text: str) -> Dict[str, Any]:
    """Parse the repo's limited YAML format [simple YAML] without depending on PyYAML at runtime."""

    root: Dict[str, Any] = {}
    stack: list[tuple[int, Dict[str, Any]]] = [(-1, root)]

    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        if "\t" in raw_line:
            raise ValueError("Tabs are not supported in career-agent.yaml")

        indent = len(raw_line) - len(raw_line.lstrip(" "))
        line = raw_line.strip()

        if line.startswith("- "):
            raise ValueError("List syntax is not supported in career-agent.yaml")
        if ":" not in line:
            raise ValueError(f"Invalid line in config: {raw_line}")

        key, raw_value = line.split(":", 1)
        key = key.strip()
        value = raw_value.strip()

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()

        parent = stack[-1][1]
        if not value:
            child: Dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
            continue

        parent[key] = _parse_scalar(value)

    return root


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Merge config layers [deep merge] while keeping nested settings already in use."""

    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(repo_root: Path, config_path: str | None = None) -> Dict[str, Any]:
    """Load repo config and attach repo-root details [runtime metadata] used by helper code."""

    path = repo_root / (config_path or "career-agent.yaml")
    config = copy.deepcopy(DEFAULT_CONFIG)
    if path.exists():
        text = path.read_text(encoding="utf-8")
        stripped = text.lstrip()
        if stripped.startswith("{"):
            override = json.loads(text)
        else:
            override = _parse_simple_yaml(text)
        config = _deep_merge(config, override)

    config["_repo_root"] = str(repo_root)
    return config


def resolve_path(config: Dict[str, Any], key: str) -> Path:
    """Turn a configured relative path [config path] into an absolute repo path."""

    repo_root = Path(config["_repo_root"])
    rel = config["paths"][key]
    return (repo_root / rel).resolve()


def config_snapshot(config: Dict[str, Any]) -> Dict[str, Any]:
    """Remove temporary internal fields [snapshot cleanup] so config snapshots stay stable."""

    snapshot = copy.deepcopy(config)
    snapshot.pop("_repo_root", None)
    return snapshot


def config_hash(config: Dict[str, Any]) -> str:
    """Build a stable hash [config fingerprint] for manifests and debug telemetry."""

    snapshot = json.dumps(config_snapshot(config), sort_keys=True, separators=(",", ":"))
    import hashlib

    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()
