from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .config import resolve_path
from .career_logic import load_profile_career_logic
from .contracts import (
    blank_evaluation,
    is_canonical_batch,
    load_json,
    make_batch,
    normalize_legacy_filtered_batches,
    utc_now_iso,
    write_json,
)
from .evidence import build_evidence_pack, build_rules_pack
from .evidence_selection import (
    build_job_evidence_context,
    resolve_evidence_budget_chars,
    select_evidence_for_record,
)
from .llm import invoke_backend
from .manifest import update_manifest
from .prompting import (
    build_input_record,
    build_manual_prompt,
    build_record_response_template,
    build_record_user_message,
    build_strategist_system_prompt,
    strip_json_fences,
)
from .profiles import (
    active_profile,
    apply_profile_run_metadata,
    load_profile_strategist_config,
    resolve_profile_contract_path,
    resolve_profile_output_dir,
    with_profile_metadata,
)
from .ranker import build_canonical_workset, materialize_evaluated_batch, queue_counts
from .reporting import write_reports
from .validation import (
    validate_canonical_batch,
    validate_strategist_payload,
    validate_strategist_record_payload,
)


def _load_filtered_batch(config: Dict[str, Any], run_date: str) -> Dict[str, Any]:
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


def _strategist_run_dir(config: Dict[str, Any], run_date: str) -> Path:
    staging_dir = resolve_profile_output_dir(config, "staging_dir")
    return staging_dir / f"{run_date}_strategist"


def _queue_path(run_dir: Path) -> Path:
    return run_dir / "queue.json"


def _shared_paths(run_dir: Path) -> Dict[str, Path]:
    return {
        "system_prompt": run_dir / "system_prompt.md",
        "evidence_pack": run_dir / "evidence_pack.json",
        "rules_pack": run_dir / "rules_pack.json",
    }


def _force_rerun_backup_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _archive_strategist_run_dir(run_dir: Path, force_rerun: bool) -> Path | None:
    if not force_rerun or not run_dir.exists():
        return None

    stamp = _force_rerun_backup_stamp()
    candidate = run_dir.with_name(f"{run_dir.name}.bak.{stamp}")
    suffix = 2
    while candidate.exists():
        candidate = run_dir.with_name(f"{run_dir.name}.bak.{stamp}-{suffix}")
        suffix += 1
    run_dir.rename(candidate)
    return candidate


def _load_json_if_exists(path: Path) -> Dict[str, Any] | None:
    if not path.exists():
        return None
    return load_json(path)


def _slugify(text: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:80] or fallback


def _job_paths(run_dir: Path, index: int, record: Dict[str, Any]) -> Dict[str, Path]:
    company = _slugify(str(record.get("job", {}).get("company") or ""), "company")
    title = _slugify(str(record.get("job", {}).get("title") or ""), "role")
    job_dir = run_dir / "jobs" / f"{index:02d}_{company}_{title}_{record['record_id'][:8]}"
    return {
        "job_dir": job_dir,
        "input_record": job_dir / "input_record.json",
        "selected_evidence": job_dir / "selected_evidence.json",
        "prompt": job_dir / "prompt.md",
        "response_template": job_dir / "response_template.json",
        "evaluation": job_dir / "evaluation.json",
        "validation_errors": job_dir / "validation_errors.json",
    }


def _queue_payload(run_date: str, filtered_batch: Dict[str, Any], records: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "schema_version": "2.0",
        "batch_type": "strategist_queue_v1",
        "run": {
            "date": run_date,
            "generated_at": utc_now_iso(),
            "source_files": list(filtered_batch.get("run", {}).get("source_files", [])),
            "profile_slug": filtered_batch.get("run", {}).get("profile_slug"),
            "profile_display_name": filtered_batch.get("run", {}).get("profile_display_name"),
        },
        "records": records,
    }


def _load_record_payload(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    return json.loads(strip_json_fences(text))


def _queue_entry_payload_errors(entry: Dict[str, Any], payload: Dict[str, Any]) -> List[str]:
    return validate_strategist_record_payload(
        payload,
        entry["canonical_record_id"],
        entry["normalized_job_key"],
        list(entry.get("alias_record_ids", [])),
    )


def _existing_valid_payload(entry: Dict[str, Any]) -> Dict[str, Any] | None:
    output_path = Path(entry["output_path"])
    if not output_path.exists():
        return None
    try:
        payload = _load_record_payload(output_path)
    except Exception:
        return None
    if _queue_entry_payload_errors(entry, payload):
        return None
    return payload


def _merge_queue_records(prepared_records: List[Dict[str, Any]], existing_queue: Dict[str, Any] | None) -> List[Dict[str, Any]]:
    existing_index = {
        entry.get("canonical_record_id"): entry
        for entry in (existing_queue or {}).get("records", [])
        if entry.get("canonical_record_id")
    }
    merged: List[Dict[str, Any]] = []
    for record in prepared_records:
        current = copy.deepcopy(record)
        existing = existing_index.get(record["canonical_record_id"])
        if existing:
            current["attempt_count"] = int(existing.get("attempt_count", 0) or 0)
            current["last_validated_at"] = existing.get("last_validated_at")
        if _existing_valid_payload(current):
            current["status"] = "completed"
        elif existing and existing.get("status") == "in_progress":
            current["status"] = "in_progress"
        elif existing and existing.get("status") == "invalid":
            current["status"] = "invalid"
        else:
            current["status"] = "pending"
        merged.append(current)
    return merged


def _write_prepared_run(prepared: Dict[str, Any]) -> Dict[str, Any]:
    run_dir = prepared["run_dir"]
    run_dir.mkdir(parents=True, exist_ok=True)
    shared_paths = _shared_paths(run_dir)
    shared_paths["system_prompt"].write_text(prepared["system_prompt"], encoding="utf-8")
    write_json(shared_paths["evidence_pack"], prepared["evidence_pack"])
    write_json(shared_paths["rules_pack"], prepared["rules_pack"])

    existing_queue = _load_json_if_exists(_queue_path(run_dir))
    queue_records = _merge_queue_records(prepared["queue_records"], existing_queue)

    for job in prepared["jobs"]:
        paths = job["paths"]
        paths["job_dir"].mkdir(parents=True, exist_ok=True)
        write_json(paths["input_record"], job["input_record"])
        write_json(paths["selected_evidence"], job["selected_evidence"])
        write_json(paths["response_template"], job["response_template"])
        paths["prompt"].write_text(job["manual_prompt"], encoding="utf-8")

    queue_payload = _queue_payload(prepared["run_date"], prepared["filtered_batch"], queue_records)
    write_json(_queue_path(run_dir), queue_payload)
    return queue_payload


def _queue_metadata(
    queue_payload: Dict[str, Any],
    mode: str,
    queue_path: Path,
    *,
    force_rerun: bool = False,
    archived_run_dir: Path | None = None,
) -> Dict[str, Any]:
    metadata = {
        "mode": mode,
        "queue_path": str(queue_path),
        "queue_counts": queue_counts(queue_payload),
        "force_rerun": bool(force_rerun),
        "profile_slug": queue_payload.get("run", {}).get("profile_slug"),
        "profile_display_name": queue_payload.get("run", {}).get("profile_display_name"),
    }
    if archived_run_dir is not None:
        metadata["archived_run_dir"] = str(archived_run_dir)
    return metadata


def _update_queue_manifest(
    config: Dict[str, Any],
    run_date: str,
    queue_payload: Dict[str, Any],
    mode: str,
    *,
    force_rerun: bool = False,
    archived_run_dir: Path | None = None,
) -> None:
    manifests_dir = resolve_profile_output_dir(config, "manifests_dir")
    queue_path = _queue_path(_strategist_run_dir(config, run_date))
    shared_paths = _shared_paths(_strategist_run_dir(config, run_date))
    outputs = [queue_path, shared_paths["system_prompt"], shared_paths["rules_pack"], shared_paths["evidence_pack"]]
    update_manifest(
        manifests_dir,
        run_date,
        "strategist",
        "awaiting_strategist",
        inputs=[],
        outputs=outputs,
        metadata=_queue_metadata(
            queue_payload,
            mode,
            queue_path,
            force_rerun=force_rerun,
            archived_run_dir=archived_run_dir,
        ),
    )


def _find_queue_entry(queue_payload: Dict[str, Any], status: str) -> Dict[str, Any] | None:
    return next((entry for entry in queue_payload.get("records", []) if entry.get("status") == status), None)


def _load_queue_from_input(input_path: Path) -> Dict[str, Any]:
    candidate = input_path
    if candidate.is_dir():
        candidate = candidate / "queue.json"
    payload = load_json(candidate)
    if payload.get("batch_type") != "strategist_queue_v1":
        raise ValueError(f"Expected strategist_queue_v1 at {candidate}")
    return payload


def prepare_strategist_input(
    config: Dict[str, Any],
    run_date: str,
    backend: str | None = None,
    model_name: str | None = None,
    evidence_prompt_mode: str = "selected",
    budget_override_chars: int | None = None,
) -> Dict[str, Any]:
    filtered_batch = _load_filtered_batch(config, run_date)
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
    run_dir = _strategist_run_dir(config, run_date)
    resolved_backend = backend or config["strategist"]["backend"]
    resolved_model_name = model_name or config["strategist"]["model"]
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
        paths = _job_paths(run_dir, index, canonical_record)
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
        "budget_info": budget_info,
        "profile": profile,
        "strategist_config": strategist_config,
        "career_logic": career_logic,
        "jobs": jobs,
        "jobs_by_id": {job["canonical_record_id"]: job for job in jobs},
        "queue_records": queue_records,
    }


def export_manual_bundle(
    config: Dict[str, Any],
    run_date: str,
    backend: str | None = None,
    model_name: str | None = None,
    force_rerun: bool = False,
) -> Dict[str, Path]:
    archived_run_dir = _archive_strategist_run_dir(_strategist_run_dir(config, run_date), force_rerun)
    prepared = prepare_strategist_input(config, run_date, backend=backend, model_name=model_name)
    queue_payload = _write_prepared_run(prepared)
    _update_queue_manifest(
        config,
        run_date,
        queue_payload,
        "manual_export",
        force_rerun=force_rerun,
        archived_run_dir=archived_run_dir,
    )
    run_dir = prepared["run_dir"]
    results = {
        "run_dir": run_dir,
        "queue": _queue_path(run_dir),
        "system_prompt": _shared_paths(run_dir)["system_prompt"],
        "evidence_pack": _shared_paths(run_dir)["evidence_pack"],
        "rules_pack": _shared_paths(run_dir)["rules_pack"],
    }
    if archived_run_dir is not None:
        results["archived_run"] = archived_run_dir
    return results


def strategize_next(
    config: Dict[str, Any],
    run_date: str,
    backend: str | None = None,
    model_name: str | None = None,
) -> Dict[str, Any]:
    prepared = prepare_strategist_input(config, run_date, backend=backend, model_name=model_name)
    queue_payload = _write_prepared_run(prepared)
    queue_path = _queue_path(prepared["run_dir"])
    in_progress = _find_queue_entry(queue_payload, "in_progress")
    already_in_progress = in_progress is not None
    if in_progress is None:
        for entry in queue_payload.get("records", []):
            if entry.get("status") == "pending":
                entry["status"] = "in_progress"
                in_progress = entry
                break
        write_json(queue_path, queue_payload)
    _update_queue_manifest(config, run_date, queue_payload, "manual_queue")
    return {
        "queue_path": queue_path,
        "queue_counts": queue_counts(queue_payload),
        "entry": in_progress,
        "already_in_progress": already_in_progress,
        "ready_to_materialize": bool(queue_payload.get("records")) and queue_counts(queue_payload)["pending"] == 0 and queue_counts(queue_payload)["invalid"] == 0 and in_progress is None,
    }


def submit_strategist_job(config: Dict[str, Any], run_date: str, input_path: Path) -> Dict[str, Any]:
    queue_path = _queue_path(_strategist_run_dir(config, run_date))
    if not queue_path.exists():
        raise FileNotFoundError(f"Strategist queue not found for {run_date}: {queue_path}")
    queue_payload = load_json(queue_path)
    entry = _find_queue_entry(queue_payload, "in_progress")
    if not entry:
        raise ValueError("No strategist job is currently in_progress. Run strategize-next first.")

    now = utc_now_iso()
    entry["attempt_count"] = int(entry.get("attempt_count", 0) or 0) + 1
    payload = _load_record_payload(input_path)
    errors = _queue_entry_payload_errors(entry, payload)
    entry["last_validated_at"] = now
    errors_path = Path(entry["validation_errors_path"])
    output_path = Path(entry["output_path"])

    if errors:
        entry["status"] = "invalid"
        write_json(errors_path, {"validated_at": now, "errors": errors})
        write_json(queue_path, queue_payload)
        _update_queue_manifest(config, run_date, queue_payload, "manual_queue")
        return {
            "status": "invalid",
            "queue_path": queue_path,
            "queue_counts": queue_counts(queue_payload),
            "entry": entry,
            "errors": errors,
            "validation_errors_path": errors_path,
        }

    entry["status"] = "completed"
    write_json(output_path, payload)
    if errors_path.exists():
        errors_path.unlink()
    write_json(queue_path, queue_payload)
    _update_queue_manifest(config, run_date, queue_payload, "manual_queue")
    return {
        "status": "completed",
        "queue_path": queue_path,
        "queue_counts": queue_counts(queue_payload),
        "entry": entry,
        "output_path": output_path,
    }


def _merge_payload(filtered_batch: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    merged_records = [copy.deepcopy(record) for record in filtered_batch["records"]]
    response_index = {record["record_id"]: record.get("evaluation", {}) for record in payload["records"]}
    for record in merged_records:
        if record["record_id"] in response_index:
            evaluation = blank_evaluation()
            evaluation.update(response_index[record["record_id"]])
            record["evaluation"] = evaluation
            record["evaluation"]["status"] = "evaluated"
    return make_batch("evaluated_batch_v2", filtered_batch["run"]["date"], merged_records, filtered_batch["run"].get("source_files", []))


def _validate_and_materialize_legacy(config: Dict[str, Any], run_date: str, input_path: Path) -> Dict[str, Path]:
    filtered_batch = _load_filtered_batch(config, run_date)
    payload = load_json(input_path)
    expected_record_ids = [
        record["record_id"]
        for record in filtered_batch["records"]
        if record.get("l0", {}).get("result") in {"PASS", "FLAG"}
    ]
    errors = validate_strategist_payload(payload, expected_record_ids)
    if errors:
        raise ValueError("Invalid strategist payload:\n- " + "\n- ".join(errors))

    evaluated_batch = _merge_payload(filtered_batch, payload)
    batch_errors = validate_canonical_batch(evaluated_batch, "evaluated_batch_v2")
    if batch_errors:
        raise ValueError("Invalid evaluated batch:\n- " + "\n- ".join(batch_errors))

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
        inputs=[input_path],
        outputs=[canonical_contract_path, report_paths["legacy_json"]],
        metadata=with_profile_metadata(config, {"mode": "legacy_manual_or_automated"}),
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


def validate_and_materialize(config: Dict[str, Any], run_date: str, input_path: Path | None = None) -> Dict[str, Path]:
    if input_path and input_path.is_file():
        try:
            maybe_payload = load_json(input_path)
        except Exception:
            maybe_payload = None
        if isinstance(maybe_payload, dict) and maybe_payload.get("batch_type") == "strategist_response_v2":
            return _validate_and_materialize_legacy(config, run_date, input_path)

    filtered_batch = _load_filtered_batch(config, run_date)
    workset = build_canonical_workset(filtered_batch)
    expected_ids = {
        item["canonical_record"]["record_id"]
        for item in workset
        if item["canonical_record"].get("l0", {}).get("result") in {"PASS", "FLAG"}
    }

    run_input = input_path or _queue_path(_strategist_run_dir(config, run_date))
    queue_payload = _load_queue_from_input(run_input)
    queue_index = {entry["canonical_record_id"]: entry for entry in queue_payload.get("records", [])}
    queue_ids = set(queue_index)

    errors: List[str] = []
    missing_ids = sorted(expected_ids - queue_ids)
    extra_ids = sorted(queue_ids - expected_ids)
    if missing_ids:
        errors.append("Queue missing canonical_record_ids: " + ", ".join(missing_ids))
    if extra_ids:
        errors.append("Queue contains unknown canonical_record_ids: " + ", ".join(extra_ids))

    evaluation_payloads: List[Dict[str, Any]] = []
    for canonical_record_id in sorted(expected_ids):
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
            payload = _load_record_payload(output_path)
        except Exception as exc:
            errors.append(f"{canonical_record_id} could not be parsed: {exc}")
            continue
        payload_errors = _queue_entry_payload_errors(entry, payload)
        if payload_errors:
            errors.append(f"{canonical_record_id} has invalid evaluation payload.")
            errors.extend([f"{canonical_record_id}: {error}" for error in payload_errors])
            continue
        evaluation_payloads.append(payload)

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
        inputs=[_queue_path(_strategist_run_dir(config, run_date))],
        outputs=[canonical_contract_path, report_paths["legacy_json"]],
        metadata=_queue_metadata(queue_payload, "manual_or_automated", _queue_path(_strategist_run_dir(config, run_date))),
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


def run_automated_strategist(
    config: Dict[str, Any],
    run_date: str,
    backend: str,
    model_name: str,
    force_rerun: bool = False,
) -> Dict[str, Path]:
    archived_run_dir = _archive_strategist_run_dir(_strategist_run_dir(config, run_date), force_rerun)
    prepared = prepare_strategist_input(config, run_date, backend=backend, model_name=model_name)
    queue_payload = _write_prepared_run(prepared)
    queue_path = _queue_path(prepared["run_dir"])
    _update_queue_manifest(
        config,
        run_date,
        queue_payload,
        "automated_queue",
        force_rerun=force_rerun,
        archived_run_dir=archived_run_dir,
    )

    for entry in queue_payload.get("records", []):
        if entry.get("status") == "completed" and _existing_valid_payload(entry):
            continue
        entry["status"] = "in_progress"
        write_json(queue_path, queue_payload)
        _update_queue_manifest(config, run_date, queue_payload, "automated_queue")

        job = prepared["jobs_by_id"][entry["canonical_record_id"]]
        response_text = invoke_backend(
            backend,
            model_name,
            prepared["system_prompt"],
            job["user_message"],
            timeout_seconds=int(config["strategist"]["timeout_seconds"]),
            max_output_tokens=int(config["strategist"]["max_output_tokens"]),
            temperature=float(config["strategist"]["temperature"]),
        )

        entry["attempt_count"] = int(entry.get("attempt_count", 0) or 0) + 1
        now = utc_now_iso()
        entry["last_validated_at"] = now
        payload = json.loads(strip_json_fences(response_text))
        errors = _queue_entry_payload_errors(entry, payload)
        validation_errors_path = Path(entry["validation_errors_path"])
        output_path = Path(entry["output_path"])
        if errors:
            entry["status"] = "invalid"
            write_json(validation_errors_path, {"validated_at": now, "errors": errors, "raw_response": response_text})
            write_json(queue_path, queue_payload)
            _update_queue_manifest(config, run_date, queue_payload, "automated_queue")
            raise ValueError("Invalid strategist evaluator payload:\n- " + "\n- ".join(errors))

        entry["status"] = "completed"
        write_json(output_path, payload)
        if validation_errors_path.exists():
            validation_errors_path.unlink()
        write_json(queue_path, queue_payload)
        _update_queue_manifest(config, run_date, queue_payload, "automated_queue")

    results = validate_and_materialize(config, run_date, queue_path)
    if archived_run_dir is not None:
        results["archived_run"] = archived_run_dir
    return results
