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

"""Run the active one-job-at-a-time strategist backend while keeping validation deterministic in Python."""

import json
from pathlib import Path
from typing import Any, Callable, Dict

from .contracts import utc_now_iso, write_json
from .llm import invoke_backend
from .prompting import strip_json_fences
from .strategist_queue_store import (
    archive_strategist_run_dir,
    existing_valid_payload,
    queue_entry_payload_errors,
    queue_path,
    strategist_run_dir,
    update_queue_manifest,
    write_prepared_run,
)


def runtime_extra_body(runtime: Dict[str, Any], job: Dict[str, Any]) -> Dict[str, Any] | None:
    """Translate strategist runtime settings into backend-specific extras without leaking that policy into callers."""
    backend = str(runtime.get("backend") or "")
    if backend == "openai_compatible" and runtime.get("structured_output_mode") in {"json_schema", "guided_json"}:
        return {"guided_json": job["response_template"]}
    if backend != "ollama":
        return None

    options: Dict[str, Any] = {}
    for key in ("context_window_tokens", "flash_attention", "kv_cache_type", "top_p", "top_k", "seed"):
        if runtime.get(key) is not None:
            options[key] = runtime.get(key)
    return options or None


def run_automated_strategist(
    config: Dict[str, Any],
    run_date: str,
    backend: str,
    model_name: str,
    *,
    prepare_fn: Callable[..., Dict[str, Any]],
    validate_fn: Callable[[Dict[str, Any], str, Path | None], Dict[str, Path]],
    force_rerun: bool = False,
    stamp_fn: Callable[[], str],
) -> Dict[str, Path]:
    """Execute the active strategist contract one queued canonical job at a time with immediate validation."""
    run_dir = strategist_run_dir(config, run_date)
    archived_run_dir = archive_strategist_run_dir(run_dir, force_rerun, stamp_fn=stamp_fn)
    prepared = prepare_fn(config, run_date, backend=backend, model_name=model_name)
    runtime = prepared["runtime"]
    payload = write_prepared_run(prepared)
    payload_path = queue_path(prepared["run_dir"])
    update_queue_manifest(
        config,
        run_date,
        payload,
        "automated_queue",
        force_rerun=force_rerun,
        archived_run_dir=archived_run_dir,
    )

    for entry in payload.get("records", []):
        if entry.get("status") == "completed" and existing_valid_payload(entry):
            continue
        entry["status"] = "in_progress"
        write_json(payload_path, payload)
        update_queue_manifest(config, run_date, payload, "automated_queue")

        job = prepared["jobs_by_id"][entry["canonical_record_id"]]
        response_text = invoke_backend(
            backend,
            model_name,
            prepared["system_prompt"],
            job["user_message"],
            timeout_seconds=int(runtime.get("timeout_seconds", config["strategist"]["timeout_seconds"])),
            max_output_tokens=int(runtime.get("max_output_tokens", config["strategist"]["max_output_tokens"])),
            temperature=float(runtime.get("temperature", config["strategist"]["temperature"])),
            base_url=str(runtime.get("base_url") or ""),
            api_key=str(runtime.get("api_key") or ""),
            response_format={"type": "json_object"} if runtime.get("backend") == "openai_compatible" else None,
            extra_body=runtime_extra_body(runtime, job),
        )

        entry["attempt_count"] = int(entry.get("attempt_count", 0) or 0) + 1
        now = utc_now_iso()
        entry["last_validated_at"] = now
        submission = json.loads(strip_json_fences(response_text))
        errors = queue_entry_payload_errors(entry, submission)
        validation_errors_path = Path(entry["validation_errors_path"])
        output_path = Path(entry["output_path"])
        if errors:
            entry["status"] = "invalid"
            write_json(validation_errors_path, {"validated_at": now, "errors": errors, "raw_response": response_text})
            write_json(payload_path, payload)
            update_queue_manifest(config, run_date, payload, "automated_queue")
            raise ValueError("Invalid strategist evaluator payload:\n- " + "\n- ".join(errors))

        entry["status"] = "completed"
        write_json(output_path, submission)
        if validation_errors_path.exists():
            validation_errors_path.unlink()
        write_json(payload_path, payload)
        update_queue_manifest(config, run_date, payload, "automated_queue")

    results = validate_fn(config, run_date, payload_path)
    if archived_run_dir is not None:
        results["archived_run"] = archived_run_dir
    return results
