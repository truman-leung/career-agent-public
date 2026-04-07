#!/bin/bash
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
# Career Agent Pipeline — Compatibility wrapper for the unified CLI
#
# Usage:
#   ./scripts/run_pipeline.sh --date 2026-03-31
#   ./scripts/run_pipeline.sh --date 2026-03-31 --mode manual
#   ./scripts/run_pipeline.sh --date 2026-03-31 --mode automated --backend anthropic --model claude-sonnet-4-20250514

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(dirname "$SCRIPT_DIR")"

DATE=$(date +%Y-%m-%d)
MODE="manual"
BACKEND=""
MODEL=""

while [[ $# -gt 0 ]]; do
    case $1 in
        --date) DATE="$2"; shift 2 ;;
        --mode) MODE="$2"; shift 2 ;;
        --backend) BACKEND="$2"; shift 2 ;;
        --model) MODEL="$2"; shift 2 ;;
        *) echo "Unknown argument: $1"; exit 1 ;;
    esac
done

echo "========================================"
echo "Career Agent Pipeline"
echo "Date: $DATE"
echo "Mode: $MODE"
echo "========================================"
echo ""

CMD=(python3 "$BASE_DIR/career-agent" run --date "$DATE" --mode "$MODE")
if [[ -n "$BACKEND" ]]; then
    CMD+=(--backend "$BACKEND")
fi
if [[ -n "$MODEL" ]]; then
    CMD+=(--model "$MODEL")
fi

"${CMD[@]}"

echo "========================================"
echo "Pipeline complete for $DATE"
echo "========================================"
