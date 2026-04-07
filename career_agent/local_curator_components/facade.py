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
"""Shared helpers for Curator compatibility facades and component modules."""

from __future__ import annotations

import sys
from typing import Any


def install_local_curator_exports(namespace: dict[str, Any], *modules: object) -> None:
    """Copy non-dunder attributes from component modules into a facade namespace."""

    for module in modules:
        for name, value in vars(module).items():
            if name.startswith("__"):
                continue
            namespace[name] = value


def local_curator_facade_attr(name: str, default: Any) -> Any:
    """Resolve a stable `career_agent.local_curator` patch point when present."""

    facade = sys.modules.get("career_agent.local_curator")
    if facade is None:
        return default
    return getattr(facade, name, default)
