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

"""Validate strategist outputs and materialize canonical evaluated batches plus rendered reports."""

import copy
from pathlib import Path
from typing import Any, Dict, List

from .career_logic import load_profile_career_logic
from .contracts import blank_evaluation, load_json, make_batch, write_json
from .evidence import build_rules_pack
from .manifest import update_manifest
from .profiles import (
    active_profile,
    apply_profile_run_metadata,
    load_profile_strategist_config,
    resolve_profile_output_dir,
    with_profile_metadata,
)
from .ranker import build_canonical_workset, materialize_evaluated_batch
from .reporting import write_reports
from .strategist_preparation import load_filtered_batch
from .strategist_queue_store import (
    load_queue_from_input,
    load_record_payload,
    queue_entry_payload_errors,
    queue_metadata,
    queue_path,
    strategist_run_dir,
)
from .validation import (
    validate_canonical_batch,
    validate_strategist_payload,
)


def merge_legacy_payload(filtered_batch: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    """Adapt historical whole-batch strategist payloads into canonical evaluated batches for explicit manual imports."""
    merged_records = [copy.deepcopy(record) for record in filtered_batch["records"]]
    response_index = {record["record_id"]: record.get("evaluation", {}) for record in payload["records"]}
    for record in merged_records:
        if record["record_id"] in response_index:
            evaluation = blank_evaluation()
            evaluation.update(response_index[record["record_id"]])
            record["evaluation"] = evaluation
            record["evaluation"]["status"] = "evaluated"
    return make_batch("evaluated_batch_v2", filtered_batch["run"]["date"], merged_records, filtered_batch["run"].get("source_files", []))


def write_materialized_outputs(
    config: Dict[str, Any],
    run_date: str,
    evaluated_batch: Dict[str, Any],
    *,
    strategist_inputs: List[Path],
    strategist_metadata: Dict[str, Any],
) -> Dict[str, Path]:
    """Persist canonical evaluated output once so legacy and active strategist inputs share the same finalization path."""
    contracts_dir = resolve_profile_output_dir(config, "contracts_dir")
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    reports_dir = resolve_profile_output_dir(config, "reports_dir")
    template_path = Path(config["_repo_root"]) / config["reporting"]["template"]

    contracts_dir.mkdir(parents=True, exist_ok=True)
    canonical_contract_path = contracts_dir / f"{run_date}_evaluated_batch_v2.json"
    apply_profile_run_metadata(evaluated_batch, config)
    write_json(canonical_contract_path, evaluated_batch)
    report_paths = write_reports(
        evaluated_batch,
        run_date,
        reports_dir,
        template_path,
        write_legacy_files=config["contracts"]["write_legacy_files"],
    )

    update_manifest(
        manifests_dir,
        run_date,
        "strategist",
        "validated",
        inputs=strategist_inputs,
        outputs=[canonical_contract_path, report_paths["legacy_json"]],
        metadata=strategist_metadata,
    )
    update_manifest(
        manifests_dir,
        run_date,
        "render",
        "rendered",
        inputs=[canonical_contract_path],
        outputs=[report_paths["markdown"], report_paths["html"]],
        metadata=with_profile_metadata(config, {"template": str(template_path)}),
    )
    return {"canonical": canonical_contract_path, **report_paths}


def validate_and_materialize_legacy(config: Dict[str, Any], run_date: str, input_path: Path) -> Dict[str, Path]:
    """Retain explicit manual-import compatibility for historical whole-batch strategist payloads."""
    filtered_batch = load_filtered_batch(config, run_date)
    payload = load_json(input_path)
    expected_record_ids = [
        record["record_id"]
        for record in filtered_batch["records"]
        if record.get("l0", {}).get("result") in {"PASS", "FLAG"}
    ]
    errors = validate_strategist_payload(payload, expected_record_ids)
    if errors:
        raise ValueError("Invalid strategist payload:\n- " + "\n- ".join(errors))

    evaluated_batch = merge_legacy_payload(filtered_batch, payload)
    batch_errors = validate_canonical_batch(evaluated_batch, "evaluated_batch_v2")
    if batch_errors:
        raise ValueError("Invalid evaluated batch:\n- " + "\n- ".join(batch_errors))

    return write_materialized_outputs(
        config,
        run_date,
        evaluated_batch,
        strategist_inputs=[input_path],
        strategist_metadata=with_profile_metadata(config, {"mode": "legacy_batch_manual_import"}),
    )


def collect_queue_evaluations(queue_payload: Dict[str, Any], expected_ids: List[str]) -> tuple[List[Dict[str, Any]], List[str]]:
    """Gather one validated evaluator payload per expected canonical job before deterministic ranking runs."""
    queue_index = {entry["canonical_record_id"]: entry for entry in queue_payload.get("records", [])}
    queue_ids = set(queue_index)

    errors: List[str] = []
    missing_ids = sorted(set(expected_ids) - queue_ids)
    extra_ids = sorted(queue_ids - set(expected_ids))
    if missing_ids:
        errors.append("Queue missing canonical_record_ids: " + ", ".join(missing_ids))
    if extra_ids:
        errors.append("Queue contains unknown canonical_record_ids: " + ", ".join(extra_ids))

    evaluation_payloads: List[Dict[str, Any]] = []
    for canonical_record_id in expected_ids:
        entry = queue_index.get(canonical_record_id)
        if not entry:
            continue
        if entry.get("status") != "completed":
            errors.append(f"{canonical_record_id} is not completed (status={entry.get('status')}).")
            continue
        output_path = Path(entry["output_path"])
        if not output_path.exists():
            errors.append(f"{canonical_record_id} is missing evaluation output: {output_path}")
            continue
        try:
            payload = load_record_payload(output_path)
        except Exception as exc:
            errors.append(f"{canonical_record_id} could not be parsed: {exc}")
            continue
        payload_errors = queue_entry_payload_errors(entry, payload)
        if payload_errors:
            errors.append(f"{canonical_record_id} has invalid evaluation payload.")
            errors.extend([f"{canonical_record_id}: {error}" for error in payload_errors])
            continue
        evaluation_payloads.append(payload)
    return evaluation_payloads, errors


def validate_and_materialize(config: Dict[str, Any], run_date: str, input_path: Path | None = None) -> Dict[str, Path]:
    """Validate either the active strategist queue or an explicit legacy batch before rendering canonical outputs."""
    if input_path and input_path.is_file():
        try:
            maybe_payload = load_json(input_path)
        except Exception:
            maybe_payload = None
        if isinstance(maybe_payload, dict) and maybe_payload.get("batch_type") == "strategist_response_v2":
            return validate_and_materialize_legacy(config, run_date, input_path)

    filtered_batch = load_filtered_batch(config, run_date)
    workset = build_canonical_workset(filtered_batch)
    expected_ids = sorted(
        item["canonical_record"]["record_id"]
        for item in workset
        if item["canonical_record"].get("l0", {}).get("result") in {"PASS", "FLAG"}
    )

    run_input = input_path or queue_path(strategist_run_dir(config, run_date))
    queue_payload = load_queue_from_input(run_input)
    evaluation_payloads, errors = collect_queue_evaluations(queue_payload, expected_ids)
    if errors:
        raise ValueError("Invalid strategist run:\n- " + "\n- ".join(errors))

    profile = active_profile(config)
    strategist_config = load_profile_strategist_config(config)
    career_logic = load_profile_career_logic(config)
    rules_pack = build_rules_pack(
        profile=profile,
        strategist_config=strategist_config,
        career_logic_rules=career_logic.get("machine_l0_rules"),
        candidate_profile=career_logic.get("candidate_profile"),
    )
    evaluated_batch = materialize_evaluated_batch(filtered_batch, evaluation_payloads, rules_pack)
    batch_errors = validate_canonical_batch(evaluated_batch, "evaluated_batch_v2")
    if batch_errors:
        raise ValueError("Invalid evaluated batch:\n- " + "\n- ".join(batch_errors))

    default_queue_path = queue_path(strategist_run_dir(config, run_date))
    return write_materialized_outputs(
        config,
        run_date,
        evaluated_batch,
        strategist_inputs=[default_queue_path],
        strategist_metadata=queue_metadata(queue_payload, "manual_or_automated", default_queue_path),
    )
