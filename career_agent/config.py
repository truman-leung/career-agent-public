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
        "context_dir": "Context",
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
        "workflow": ".agent/workflows/run-curator.md",
        "build_skip_list": True,
        "validate_environment": True,
    },
    "strategist": {
        "mode_default": "manual",
        "backend": "manual_chat",
        "model": "manual-chat",
        "temperature": 0.3,
        "max_output_tokens": 16384,
        "timeout_seconds": 600,
        "prompt_file": "Strategy Agent/cynical_hiring_manager.md",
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
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(repo_root: Path, config_path: str | None = None) -> Dict[str, Any]:
    path = repo_root / (config_path or "career-agent.yaml")
    config = copy.deepcopy(DEFAULT_CONFIG)
    if path.exists():
        override = _parse_simple_yaml(path.read_text(encoding="utf-8"))
        config = _deep_merge(config, override)

    config["_repo_root"] = str(repo_root)
    return config


def resolve_path(config: Dict[str, Any], key: str) -> Path:
    repo_root = Path(config["_repo_root"])
    rel = config["paths"][key]
    return (repo_root / rel).resolve()


def config_snapshot(config: Dict[str, Any]) -> Dict[str, Any]:
    snapshot = copy.deepcopy(config)
    snapshot.pop("_repo_root", None)
    return snapshot


def config_hash(config: Dict[str, Any]) -> str:
    snapshot = json.dumps(config_snapshot(config), sort_keys=True, separators=(",", ":"))
    import hashlib

    return hashlib.sha256(snapshot.encode("utf-8")).hexdigest()
