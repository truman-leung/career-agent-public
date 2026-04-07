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

import json
import random
import re
import resource
import subprocess
import threading
import time
import unicodedata
import uuid
import http.cookiejar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, quote, unquote, urldefrag, urljoin, urlparse, urlencode, urlunparse
import urllib.request
from urllib import error as urllib_error

from pydantic import BaseModel, Field

from . import __version__ as APP_VERSION
from .browser_auth import bot_detection_probe, is_linkedin_url, linkedin_session_probe
from .browser_browserless import BrowserlessBrowserRuntime
from .browser_mcp import (
    BrowserBackendError,
    BrowserRuntime,
    BrowserSession,
    GENERIC_LINK_LABELS,
    PlaywrightMcpBrowserRuntime,
)
from .ats_router import AtsRouteResult, classify_ats_route, probe_ats_route
from .ats_cache import cached_route_for_source, lookup_ats_hint, refresh_ats_hint
from .career_logic import load_machine_l0_rules
from .curator_context import build_curator_context, write_curator_context, curator_context_path
from .curator_identity import build_identity
from .curator_persistence import (
    append_curator_progress_log,
    curator_text_log_path,
    finalize_curator_run,
    prepare_persist_result,
    write_curator_profile_run_summary,
)
from .curator_registry import build_registry_indexes, has_identity_collision, is_repost, load_registry
from .llm import (
    backend_supports_multimodal,
    invoke_backend_with_metadata,
    invoke_multimodal_backend_with_metadata,
    resolve_runtime_settings,
)
from .profiles import resolve_profile_output_dir, resolve_profile_output_file
from .contracts import utc_now_iso
from .site_detection import (
    UnifiedDetectionResult,
    detect_site,
    direct_api_pivot_route,
    normalize_slug,
    route_supports_direct_api_pivot,
)

from . import local_curator_helpers as _local_curator_helpers
from . import local_curator_models as _local_curator_models
from . import local_curator_traces as _local_curator_traces
from .local_curator_components.facade import install_local_curator_exports
from .local_curator_discovery import LocalCuratorDiscoveryMixin
from .local_curator_recovery import LocalCuratorRecoveryMixin
from .local_curator_routing import LocalCuratorRoutingMixin
from .local_curator_runtime import LocalCuratorRuntimeMixin

install_local_curator_exports(
    globals(),
    _local_curator_models,
    _local_curator_helpers,
    _local_curator_traces,
)


class LocalCuratorBackend(
    LocalCuratorRuntimeMixin,
    LocalCuratorDiscoveryMixin,
    LocalCuratorRecoveryMixin,
    LocalCuratorRoutingMixin,
):
    """Combine the Curator mixins behind one stable backend class [facade type]."""

    pass

def _ensure_context(
    config: Dict[str, Any],
    run_date: str,
    *,
    mode: str,
    sources: str,
    timeframe: str,
    url: str | None,
    priority: bool,
    tiers: Iterable[str] | None,
    manual_packet_type: str | None = None,
    run_id: str | None = None,
    context_override: Dict[str, Any] | None = None,
    context_label: str | None = None,
) -> tuple[Path, Dict[str, Any]]:
    """Build and save the exact Curator context bundle [run context] that a local run should consume."""

    payload = context_override or build_curator_context(
        config,
        run_date,
        mode=mode,
        sources=sources,
        timeframe=timeframe,
        url=url,
        priority=priority,
        tiers=tiers,
        manual_packet_type=manual_packet_type,
        run_id=run_id,
    )
    path = curator_context_path(resolve_profile_output_dir(config, "staging_dir"), run_date, label=context_label)
    return write_curator_context(path, payload), payload

def run_local_curator(
    config: Dict[str, Any],
    run_date: str,
    *,
    mode: str,
    sources: str,
    timeframe: str,
    url: str | None = None,
    priority: bool = False,
    tiers: Iterable[str] | None = None,
    manual_packet_type: str | None = None,
    dry_run: bool = False,
    persist_results: bool = True,
    trace_label: str | None = None,
    run_id: str | None = None,
    context_override: Dict[str, Any] | None = None,
    context_label: str | None = None,
) -> Dict[str, Any]:
    """Run Curator locally while preserving the stable result shape [result contract] used by tests and tooling."""

    context_path, context = _ensure_context(
        config,
        run_date,
        mode=mode,
        sources=sources,
        timeframe=timeframe,
        url=url,
        priority=priority,
        tiers=tiers,
        manual_packet_type=manual_packet_type,
        run_id=run_id,
        context_override=context_override,
        context_label=context_label,
    )
    effective_run_id = str(context.get("run", {}).get("curator_run_id") or run_id or "").strip() or None
    source_packets = [dict(packet) for packet in context.get("source_packets", []) if isinstance(packet, dict)]
    first_packet = source_packets[0] if source_packets else {}
    append_curator_progress_log(
        config,
        run_date,
        run_id=effective_run_id,
        message=(
            f"curator_target_accepted target={str(first_packet.get('target_url') or url or '')[:200]} "
            f"packets={len(source_packets)} mode={mode}"
        ).strip(),
        packet={
            "packet_id": str(first_packet.get("packet_id") or ""),
            "packet_type": str(first_packet.get("packet_type") or manual_packet_type or ""),
        },
    )
    if dry_run:
        result = LocalCuratorResult(
            context_path=str(context_path),
            mode=mode,
            packet_count=len(context.get("source_packets", [])),
            processed_packets=0,
            captures_attempted=0,
            records_written=0,
            skipped=0,
            blocked=0,
            dry_run=True,
            packets=[
                {
                    "packet_id": packet.get("packet_id"),
                    "packet_type": packet.get("packet_type"),
                    "target_url": packet.get("target_url"),
                }
                for packet in context.get("source_packets", [])
            ],
        )
        return _model_dump(result)

    backend = LocalCuratorBackend(config, run_date=run_date, trace_label=trace_label)
    packet_results = [backend._finalize_packet_result(packet_result) for packet_result in backend.run_context(context)]
    effective_step_cap = int(config.get("scraper", {}).get("gemma_planner_max_steps", DEFAULT_PLANNER_MAX_STEPS) or DEFAULT_PLANNER_MAX_STEPS)
    captures_attempted = 0
    records_written = 0
    skipped = 0
    blocked = 0
    validated_captures = 0
    duplicate_skips = 0

    for packet_result in packet_results:
        packet_metrics = packet_result.setdefault("metrics", {})
        if isinstance(packet_metrics, dict):
            packet_metrics.setdefault("step_cap", effective_step_cap)
            packet_metrics.setdefault("git_sha", _current_app_git_sha())
        packet_id = packet_result.get("packet_id")
        packet_captures_attempted = 0
        packet_records_written = 0
        packet_skipped = int(packet_metrics.get("skipped", 0) or 0) if isinstance(packet_metrics, dict) else 0
        packet_validated_captures = len(packet_result.get("captures", []))
        packet_duplicate_skips = int(packet_metrics.get("duplicate_skips", 0) or 0) if isinstance(packet_metrics, dict) else 0
        packet_duplicates_skipped_pre_detail = (
            int(packet_metrics.get("duplicates_skipped_pre_detail", 0) or 0) if isinstance(packet_metrics, dict) else 0
        )
        if packet_result.get("status") == "blocked":
            blocked += 1
        for capture in packet_result.get("captures", []):
            captures_attempted += 1
            packet_captures_attempted += 1
            validated_captures += 1
            if not persist_results:
                continue
            persisted = prepare_persist_result(
                config,
                run_date,
                capture,
                mode=mode,
                packet_id=str(packet_id) if packet_id else None,
            )
            if persisted.get("status") == "written":
                records_written += 1
                packet_records_written += 1
            elif persisted.get("status") == "skipped":
                skipped += 1
                packet_skipped += 1
                if str(persisted.get("decision") or "").startswith("duplicate_skip"):
                    duplicate_skips += 1
                    packet_duplicate_skips += 1
        skipped += packet_duplicates_skipped_pre_detail
        duplicate_skips += packet_duplicates_skipped_pre_detail
        if isinstance(packet_metrics, dict):
            packet_metrics["captures_attempted"] = packet_captures_attempted
            packet_metrics["records_written"] = packet_records_written
            packet_metrics["skipped"] = packet_skipped
            packet_metrics["validated_captures"] = packet_validated_captures
            packet_metrics["duplicate_skips"] = packet_duplicate_skips
        backend._finalize_packet_result(packet_result)

    trace_path = _write_gemma_traces(config, run_date, packet_results, trace_label=trace_label)
    packet_trace_path = _write_packet_traces(config, run_date, packet_results, trace_label=trace_label)
    aggregate_metrics = _merge_metrics(
        packet_result.get("metrics", {})
        for packet_result in packet_results
        if isinstance(packet_result.get("metrics"), dict)
    )
    result = LocalCuratorResult(
        context_path=str(context_path),
        mode=mode,
        packet_count=len(context.get("source_packets", [])),
        processed_packets=len(packet_results),
        captures_attempted=captures_attempted,
        records_written=records_written,
        skipped=skipped,
        blocked=blocked,
        packets=packet_results,
        metrics=aggregate_metrics,
    )
    payload = _model_dump(result)
    payload["validated_captures"] = validated_captures
    payload["duplicate_skips"] = duplicate_skips
    if trace_path is not None:
        payload["trace_path"] = str(trace_path)
    if packet_trace_path is not None:
        payload["packet_trace_path"] = str(packet_trace_path)
    payload["persisted"] = bool(persist_results)
    summary_run_id = str(context.get("run", {}).get("curator_run_id") or run_id or "")
    if summary_run_id:
        summary_path = write_curator_profile_run_summary(config, run_date, summary_run_id, payload)
        payload["run_summary_path"] = str(summary_path)
    if persist_results:
        finalize_curator_run(config, run_date, status="completed", run_id=summary_run_id or None)
    return payload
