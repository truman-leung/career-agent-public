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

"""Build canonical strategist inputs without coupling preparation to queue execution details."""

from pathlib import Path
from typing import Any, Dict, List

from .career_logic import load_profile_career_logic
from .config import resolve_path
from .contracts import (
    is_canonical_batch,
    load_json,
    normalize_legacy_filtered_batches,
    write_json,
)
from .evidence import build_evidence_pack, build_rules_pack
from .evidence_selection import (
    build_job_evidence_context,
    resolve_evidence_budget_chars,
    select_evidence_for_record,
)
from .llm import resolve_runtime_settings
from .profiles import (
    active_profile,
    apply_profile_run_metadata,
    load_profile_strategist_config,
    resolve_profile_contract_path,
    resolve_profile_output_dir,
)
from .prompting import (
    build_input_record,
    build_manual_prompt,
    build_record_response_template,
    build_record_user_message,
    build_strategist_system_prompt,
)
from .ranker import build_canonical_workset
from .strategist_queue_store import job_paths, strategist_run_dir


def load_filtered_batch(config: Dict[str, Any], run_date: str) -> Dict[str, Any]:
    """Resolve strategist input to one canonical filtered batch so every strategist mode starts from the same contract."""
    canonical_path = resolve_profile_contract_path(
        config,
        f"{run_date}_filtered_batch_v2.json",
        legacy_read_fallback=True,
    )
    if canonical_path.exists():
        batch = load_json(canonical_path)
        if is_canonical_batch(batch, "filtered_batch_v2"):
            apply_profile_run_metadata(batch, config)
            return batch

    filtered_dir = resolve_profile_output_dir(config, "filtered_dir")
    survivors_path = filtered_dir / f"{run_date}_l0_survivors.json"
    discarded_path = filtered_dir / f"{run_date}_l0_discarded.json"
    profile = active_profile(config)
    if profile["slug"] == "default" and not survivors_path.exists():
        legacy_filtered_dir = resolve_path(config, "filtered_dir")
        legacy_survivors = legacy_filtered_dir / f"{run_date}_l0_survivors.json"
        legacy_discarded = legacy_filtered_dir / f"{run_date}_l0_discarded.json"
        if legacy_survivors.exists():
            survivors_path = legacy_survivors
            discarded_path = legacy_discarded
    if survivors_path.exists():
        survivors = load_json(survivors_path)
        discarded = load_json(discarded_path) if discarded_path.exists() else None
        batch = normalize_legacy_filtered_batches(
            survivors,
            discarded,
            run_date,
            [str(path) for path in [survivors_path, discarded_path] if path.exists()],
        )
        apply_profile_run_metadata(batch, config)
        profile_contract_path = resolve_profile_contract_path(config, f"{run_date}_filtered_batch_v2.json")
        write_json(profile_contract_path, batch)
        return batch

    raise FileNotFoundError(f"Filtered input not found for {run_date}: {canonical_path}")


def prepare_strategist_input(
    config: Dict[str, Any],
    run_date: str,
    backend: str | None = None,
    model_name: str | None = None,
    evidence_prompt_mode: str = "selected",
    budget_override_chars: int | None = None,
) -> Dict[str, Any]:
    """Assemble the one-job-at-a-time strategist queue and prompt artifacts from canonical filtered output."""
    filtered_batch = load_filtered_batch(config, run_date)
    workset = build_canonical_workset(filtered_batch)
    profile = active_profile(config)
    strategist_config = load_profile_strategist_config(config)
    career_logic = load_profile_career_logic(config)
    evidence_pack = build_evidence_pack(Path(profile["master_career_database_path"]), strategist_config)
    rules_pack = build_rules_pack(
        profile=profile,
        strategist_config=strategist_config,
        career_logic_rules=career_logic.get("machine_l0_rules"),
        candidate_profile=career_logic.get("candidate_profile"),
    )
    prompt_file = Path(config["_repo_root"]) / config["strategist"]["prompt_file"]
    system_prompt = build_strategist_system_prompt(prompt_file)
    run_dir = strategist_run_dir(config, run_date)
    runtime = resolve_runtime_settings(config, "strategist", backend, model_name)
    resolved_backend = runtime["backend"]
    resolved_model_name = runtime["model"]
    budget_info = resolve_evidence_budget_chars(config, resolved_backend, resolved_model_name)
    selection_cfg = config.get("strategist", {}).get("evidence_selection", {})
    soft_overflow_chars = int(selection_cfg.get("soft_overflow_chars", 400))
    coverage_retry_extra_chars = int(selection_cfg.get("coverage_retry_extra_chars", 800))
    resolved_budget_chars = int(budget_override_chars) if budget_override_chars is not None else int(budget_info["budget_chars"])

    jobs: List[Dict[str, Any]] = []
    queue_records: List[Dict[str, Any]] = []
    index = 0
    for item in workset:
        canonical_record = item["canonical_record"]
        if canonical_record.get("l0", {}).get("result") not in {"PASS", "FLAG"}:
            continue
        index += 1
        paths = job_paths(run_dir, index, canonical_record)
        input_record = build_input_record(
            canonical_record,
            normalized_job_key=item["normalized_job_key"],
            alias_record_ids=item["alias_record_ids"],
        )
        response_template = build_record_response_template(
            canonical_record["record_id"],
            item["normalized_job_key"],
            item["alias_record_ids"],
        )
        selected_evidence = select_evidence_for_record(
            evidence_pack,
            input_record,
            resolved_budget_chars,
            selector_config=strategist_config,
            soft_overflow_chars=soft_overflow_chars,
            coverage_retry_extra_chars=coverage_retry_extra_chars,
        )
        selected_evidence.update(
            {
                "canonical_record_id": canonical_record["record_id"],
                "normalized_job_key": item["normalized_job_key"],
                "backend": resolved_backend,
                "model_name": resolved_model_name,
                "budget_source": budget_info["budget_source"] if budget_override_chars is None else f"override:{resolved_budget_chars}",
                "normalized_model_family": budget_info["normalized_model_family"],
                "normalized_parameter_band": budget_info["normalized_parameter_band"],
                "profile_slug": profile["slug"],
                "profile_display_name": profile["display_name"],
            }
        )
        if evidence_prompt_mode == "full":
            prompt_evidence = evidence_pack
            evidence_label = "Evidence Pack"
            prompt_budget_info = {
                "mode": "full",
                "resolved_budget_chars": None,
                "budget_source": "full_evidence_pack",
            }
        else:
            prompt_evidence = build_job_evidence_context(evidence_pack, selected_evidence)
            evidence_label = "Job Evidence Context"
            prompt_budget_info = {
                "mode": "selected",
                "resolved_budget_chars": selected_evidence["resolved_budget_chars"],
                "budget_source": selected_evidence["budget_source"],
            }
        user_message = build_record_user_message(
            prompt_evidence,
            rules_pack,
            input_record,
            response_template,
            evidence_label=evidence_label,
        )
        manual_prompt = build_manual_prompt(system_prompt, user_message)
        queue_record = {
            "canonical_record_id": canonical_record["record_id"],
            "normalized_job_key": item["normalized_job_key"],
            "alias_record_ids": list(item["alias_record_ids"]),
            "company": canonical_record.get("job", {}).get("company"),
            "title": canonical_record.get("job", {}).get("title"),
            "status": "pending",
            "input_path": str(paths["input_record"]),
            "selected_evidence_path": str(paths["selected_evidence"]),
            "prompt_path": str(paths["prompt"]),
            "response_template_path": str(paths["response_template"]),
            "output_path": str(paths["evaluation"]),
            "validation_errors_path": str(paths["validation_errors"]),
            "attempt_count": 0,
            "last_validated_at": None,
            "evidence_prompt_mode": prompt_budget_info["mode"],
            "evidence_budget_chars": prompt_budget_info["resolved_budget_chars"],
            "evidence_budget_source": prompt_budget_info["budget_source"],
        }
        queue_records.append(queue_record)
        jobs.append(
            {
                **queue_record,
                "input_record": input_record,
                "selected_evidence": selected_evidence,
                "prompt_evidence": prompt_evidence,
                "response_template": response_template,
                "user_message": user_message,
                "manual_prompt": manual_prompt,
                "paths": paths,
            }
        )

    return {
        "run_date": run_date,
        "run_dir": run_dir,
        "filtered_batch": filtered_batch,
        "evidence_pack": evidence_pack,
        "rules_pack": rules_pack,
        "system_prompt": system_prompt,
        "prompt_file": prompt_file,
        "backend": resolved_backend,
        "model_name": resolved_model_name,
        "runtime": runtime,
        "budget_info": budget_info,
        "profile": profile,
        "strategist_config": strategist_config,
        "career_logic": career_logic,
        "jobs": jobs,
        "jobs_by_id": {job["canonical_record_id"]: job for job in jobs},
        "queue_records": queue_records,
    }
