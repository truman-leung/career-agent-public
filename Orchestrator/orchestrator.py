#!/usr/bin/env python3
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

"""
Expose a historical public stub [deprecated orchestrator] instead of shipping
the full private monolithic orchestrator implementation.
"""

MESSAGE = (
    "The legacy monolithic orchestrator is deprecated and is not part of the "
    "supported public runtime. Use `python -m career_agent.cli --help` or "
    "`./career-agent --help` for the active commands, and see the public "
    "summary docs for the supported architecture."
)


def main() -> int:
    """Explain the deprecation [historical stub] when someone runs the public stub."""

    print(MESSAGE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
