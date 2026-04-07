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

from pathlib import Path

from career_agent.legal_assets import DOC_NOTICE_MARKDOWN, has_source_header


REPO_ROOT = Path(__file__).resolve().parent.parent

DOCS_WITH_NOTICE = {
    Path("README.md"),
    Path("docs/profiles.md"),
    Path("docs/public_architecture_summary.md"),
    Path("docs/public_curator_summary.md"),
    Path("docs/public_strategist_summary.md"),
    Path("docs/script_catalog.md"),
    Path("docs/versioning.md"),
    Path("examples/demo/README.md"),
    Path("Orchestrator/README.md"),
}

DOCS_WITH_VERSION_METADATA = {
    Path("README.md"),
    Path("docs/profiles.md"),
    Path("docs/public_architecture_summary.md"),
    Path("docs/public_curator_summary.md"),
    Path("docs/public_strategist_summary.md"),
    Path("docs/script_catalog.md"),
    Path("docs/versioning.md"),
    Path("examples/demo/README.md"),
    Path("Orchestrator/README.md"),
}


def _header_target_paths() -> list[Path]:
    targets: set[Path] = set(REPO_ROOT.joinpath("career_agent").rglob("*.py"))
    targets.update(path for path in REPO_ROOT.joinpath("scripts").rglob("*.py"))
    targets.update(path for path in REPO_ROOT.joinpath("scripts").rglob("*.sh"))
    targets.update(path for path in REPO_ROOT.joinpath("Orchestrator").rglob("*.py"))
    targets.update(path for path in REPO_ROOT.joinpath("Orchestrator").rglob("*.plist"))
    targets.update(
        {
            REPO_ROOT / "career-agent",
            REPO_ROOT / "career-agent.yaml",
        }
    )
    return sorted(targets)


def test_docs_include_exact_legal_notice() -> None:
    for relative_path in DOCS_WITH_NOTICE:
        text = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
        assert DOC_NOTICE_MARKDOWN in text, relative_path


def test_touched_docs_include_version_and_revision_metadata() -> None:
    for relative_path in DOCS_WITH_VERSION_METADATA:
        text = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
        assert "> **Version:**" in text, relative_path
        assert "Revision history:" in text or "## Revision History" in text, relative_path


def test_shipped_comment_friendly_files_have_legal_header() -> None:
    for path in _header_target_paths():
        text = path.read_text(encoding="utf-8")
        assert has_source_header(text, path), path.relative_to(REPO_ROOT)
