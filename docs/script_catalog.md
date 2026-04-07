# Script Catalog

> **Version:** 0.2.0
> **Purpose:** Maintained inventory of the intentionally public entrypoint scripts and script-level utilities.

Maintenance note:

- When a change adds, renames, or removes an entrypoint or script-level utility in this catalog's public scope, update this file in the same change.
- This catalog is intentionally limited to the shipped public CLI, the historical orchestrator stub, and the public script set under `scripts/`.

Revision history:

- **v0.2.0:** Reduced the shipped script surface to the public workflow, validation, and hygiene utilities while removing more reconstructive private-operator wrappers from the public mirror.
- **v0.1.7:** Removed the private export/publish helpers from the shipped public catalog while keeping the public runtime and demo surfaces intact.

| Path | Kind | How to run | What it does |
| --- | --- | --- | --- |
| `career_agent/cli.py` | Python module CLI | `./.venv-curator/bin/python -m career_agent.cli --help` | Unified public CLI bootstrap for profile creation, deterministic pipeline stages, structured review, reporting, and the public-safe end-to-end workflow. |
| `Orchestrator/orchestrator.py` | Deprecated Python CLI | `./.venv-curator/bin/python Orchestrator/orchestrator.py --help` | Historical stub kept for context; not part of the supported public runtime. |
| `scripts/assemble_report.py` | Python compatibility shim | `./.venv-curator/bin/python scripts/assemble_report.py --date YYYY-MM-DD` | Legacy wrapper that forwards to `career_agent.cli report`. |
| `scripts/check_repo_hygiene.py` | Python utility | `./.venv-curator/bin/python scripts/check_repo_hygiene.py` | Fails when tracked runtime artifacts under `data/` or `logs/`, or tracked local-environment paths, are present in Git. |
| `scripts/compile_raw.py` | Python pipeline stage | `./.venv-curator/bin/python scripts/compile_raw.py [--date YYYY-MM-DD]` | Thin compatibility wrapper around the package-owned raw compilation stage. |
| `scripts/l0_filter.py` | Python pipeline stage | `./.venv-curator/bin/python scripts/l0_filter.py [--date YYYY-MM-DD --profile <slug>]` | Thin compatibility wrapper around the package-owned deterministic screening stage. |
| `scripts/repo_hygiene.py` | Python helper module | `Imported by scripts/check_repo_hygiene.py` | Shared helper for repo-hygiene path checks; not intended as a standalone CLI. |
| `scripts/run_pipeline.sh` | Shell compatibility wrapper | `bash scripts/run_pipeline.sh --date YYYY-MM-DD [--mode ...]` | Legacy wrapper around the unified `career-agent run` pipeline command. |
| `scripts/run_test_suite.sh` | Shell test wrapper | `bash scripts/run_test_suite.sh [pytest args...]` | Runs the shipped public pytest slice through `.venv-curator`. |

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
