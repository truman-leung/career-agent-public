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

"""Preserve the public strategist import surface while delegating work to focused runtime modules."""

from pathlib import Path
from typing import Any, Dict

from .strategist_execution import run_automated_strategist as _run_automated_strategist
from .strategist_materialization import validate_and_materialize as _validate_and_materialize
from .strategist_preparation import prepare_strategist_input as _prepare_strategist_input
from .strategist_queue import (
    export_manual_bundle as _export_manual_bundle,
    strategize_next as _strategize_next,
    submit_strategist_job as _submit_strategist_job,
)
from .strategist_queue_store import default_force_rerun_backup_stamp as _default_force_rerun_backup_stamp


def _force_rerun_backup_stamp() -> str:
    """Keep the historical strategist force-rerun archive hook stable while internals move behind this facade."""
    return _default_force_rerun_backup_stamp()


def prepare_strategist_input(
    config: Dict[str, Any],
    run_date: str,
    backend: str | None = None,
    model_name: str | None = None,
    evidence_prompt_mode: str = "selected",
    budget_override_chars: int | None = None,
) -> Dict[str, Any]:
    """Expose strategist preparation through the stable public module used by CLI commands and tests."""
    return _prepare_strategist_input(
        config,
        run_date,
        backend=backend,
        model_name=model_name,
        evidence_prompt_mode=evidence_prompt_mode,
        budget_override_chars=budget_override_chars,
    )


def export_manual_bundle(
    config: Dict[str, Any],
    run_date: str,
    backend: str | None = None,
    model_name: str | None = None,
    force_rerun: bool = False,
) -> Dict[str, Path]:
    """Keep manual strategist export stable while the queue implementation lives in a focused module."""
    return _export_manual_bundle(
        config,
        run_date,
        prepare_fn=prepare_strategist_input,
        backend=backend,
        model_name=model_name,
        force_rerun=force_rerun,
        stamp_fn=_force_rerun_backup_stamp,
    )


def strategize_next(
    config: Dict[str, Any],
    run_date: str,
    backend: str | None = None,
    model_name: str | None = None,
) -> Dict[str, Any]:
    """Keep manual queue advancement on the stable strategist facade used by callers and tests."""
    return _strategize_next(
        config,
        run_date,
        prepare_fn=prepare_strategist_input,
        backend=backend,
        model_name=model_name,
    )


def submit_strategist_job(config: Dict[str, Any], run_date: str, input_path: Path) -> Dict[str, Any]:
    """Keep manual job submission imports stable while validation and queue logic live elsewhere."""
    return _submit_strategist_job(config, run_date, input_path)


def validate_and_materialize(config: Dict[str, Any], run_date: str, input_path: Path | None = None) -> Dict[str, Path]:
    """Preserve the public strategist validation entrypoint while materialization logic stays isolated."""
    return _validate_and_materialize(config, run_date, input_path)


def run_automated_strategist(
    config: Dict[str, Any],
    run_date: str,
    backend: str,
    model_name: str,
    force_rerun: bool = False,
) -> Dict[str, Path]:
    """Expose automated strategist execution through the historical facade import path."""
    return _run_automated_strategist(
        config,
        run_date,
        backend,
        model_name,
        prepare_fn=prepare_strategist_input,
        validate_fn=validate_and_materialize,
        force_rerun=force_rerun,
        stamp_fn=_force_rerun_backup_stamp,
    )


__all__ = [
    "_force_rerun_backup_stamp",
    "export_manual_bundle",
    "prepare_strategist_input",
    "run_automated_strategist",
    "strategize_next",
    "submit_strategist_job",
    "validate_and_materialize",
]
