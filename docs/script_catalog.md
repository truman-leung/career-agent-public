# Script Catalog

> **Version:** 0.1.4
> **Purpose:** Maintained inventory of repo entrypoint scripts and script-level utilities.

Maintenance note:

- When a change adds, renames, or removes an entrypoint or script-level utility in this catalog's scope, update this file in the same change.
- This catalog is intentionally limited to `career_agent/cli.py`, top-level shims, `Orchestrator/orchestrator.py`, and maintained files under `scripts/`.

Revision history:

- **v0.1.4:** Removed the internal public-mirror export helpers from the public repo catalog because the repo no longer ships scrubber tooling.
- **v0.1.3:** Added dedicated `run_curator_test_suite.sh` and `run_strategist_test_suite.sh` wrappers and documented the new domain-specific test-suite entrypoints.
- **v0.1.2:** Clarified that maintained Python script entrypoints are thin compatibility wrappers around package-owned modules and that repo hygiene blocks tracked runtime artifacts under `data/` and `logs/`.
- **v0.1.1:** Clarified that legacy state-writing migration/staging scripts are manual-recovery tools only and are not part of the supported runtime path.
- **v0.1.0:** Introduced the maintained repo entrypoint and script-utility catalog.

| Path | Kind | How to run | What it does |
| --- | --- | --- | --- |
| `career_agent/cli.py` | Python module CLI | `./.venv-curator/bin/python -m career_agent.cli --help` | Thin unified CLI bootstrap that delegates Curator, strategist, report, profile, and pipeline commands into package-owned modules. |
| `Orchestrator/orchestrator.py` | Deprecated Python CLI | `./.venv-curator/bin/python Orchestrator/orchestrator.py --help` | Legacy monolithic pipeline orchestrator kept for compatibility/reference rather than new runs. |
| `run_curator.py` | Python validator script | `./.venv-curator/bin/python run_curator.py` | Read-only environment validator for Curator directories, workflow files, and helper-command prerequisites. |
| `scripts/assemble_report.py` | Python compatibility shim | `./.venv-curator/bin/python scripts/assemble_report.py --date YYYY-MM-DD` | Legacy wrapper that forwards to `career_agent.cli render-report`. |
| `scripts/bootstrap_curator_runtime.sh` | Shell bootstrap script | `bash scripts/bootstrap_curator_runtime.sh` | Creates `.venv-curator`, installs the baseline Curator runtime dependencies, and prints follow-up validation commands. |
| `scripts/build_historical_filtered_batch.py` | Python utility | `./.venv-curator/bin/python scripts/build_historical_filtered_batch.py --date YYYY-MM-DD` | Merges all canonical filtered batches into one synthetic filtered batch for one-off strategist runs across historical data. |
| `scripts/build_skip_list.py` | Python utility | `./.venv-curator/bin/python scripts/build_skip_list.py [--freshness-days N --prune-days N]` | Builds the freshness skip list and prunes stale processed-id registry entries before Curator ingestion. |
| `scripts/check_repo_hygiene.py` | Python utility | `./.venv-curator/bin/python scripts/check_repo_hygiene.py` | Fails when tracked runtime artifacts under `data/` or `logs/`, or tracked local-environment paths, are present in Git. |
| `scripts/compile_raw.py` | Python pipeline stage | `./.venv-curator/bin/python scripts/compile_raw.py [--date YYYY-MM-DD]` | Thin compatibility wrapper around the package-owned raw compilation stage that writes canonical raw, quarantine, duplicate, and recuration outputs. |
| `scripts/l0_filter.py` | Python pipeline stage | `./.venv-curator/bin/python scripts/l0_filter.py [--date YYYY-MM-DD --profile <slug>]` | Thin compatibility wrapper around the package-owned deterministic L0 filter stage. |
| `scripts/migrate_to_hld.py` | Deprecated Python migration utility | `./.venv-curator/bin/python scripts/migrate_to_hld.py` | Deprecated manual-recovery migrator for older raw records. It rewrites shared persisted state and is not part of the supported day-to-day Curator runtime or CLI flow. |
| `scripts/process_staged_jobs.py` | Deprecated Python staging utility | `./.venv-curator/bin/python scripts/process_staged_jobs.py` | Deprecated manual-recovery staging merger that mutates shared raw/quarantine/registry state. It is retained for compatibility and recovery only, not as a supported normal runtime path. |
| `scripts/rebuild_processed_ids.py` | Python utility | `./.venv-curator/bin/python scripts/rebuild_processed_ids.py` | Rebuilds `data/processed_ids.json` from raw JD files using the current identity and registry normalization rules. |
| `scripts/render_gpt54_second_pass.py` | Python one-off renderer | `./.venv-curator/bin/python scripts/render_gpt54_second_pass.py` | Renders the hard-coded GPT-5.4 second-pass assessment bundle into markdown and JSON report artifacts. |
| `scripts/repo_hygiene.py` | Python helper module | `Imported by scripts/check_repo_hygiene.py` | Shared helper for repo-hygiene path checks; not intended as a standalone CLI. |
| `scripts/run_curator_profile_diversity_loop.sh` | Shell benchmark wrapper | `bash scripts/run_curator_profile_diversity_loop.sh --version balanced_v1 --date YYYY-MM-DD` | Runs Curator smoke-loop packets across the centralized diversity matrix and evaluates run health per version. |
| `scripts/run_curator_test_suite.sh` | Shell test wrapper | `bash scripts/run_curator_test_suite.sh [pytest args...]` | Runs the curator-only domain test suite under `tests/curator/` through `.venv-curator`. Shared cross-pipeline tests remain under the top-level `tests/` tree. |
| `scripts/run_pipeline.sh` | Shell compatibility wrapper | `bash scripts/run_pipeline.sh --date YYYY-MM-DD [--mode ...]` | Legacy wrapper around the unified `career-agent run` pipeline command. |
| `scripts/run_strategist_test_suite.sh` | Shell test wrapper | `bash scripts/run_strategist_test_suite.sh [pytest args...]` | Runs the strategist-only domain test suite under `tests/strategist/` through `.venv-curator`. Shared cross-pipeline tests remain under the top-level `tests/` tree. |
| `scripts/run_test_suite.sh` | Shell test wrapper | `bash scripts/run_test_suite.sh [pytest args...]` | Runs repo-root pytest through `.venv-curator`. |
| `strategist.py` | Python compatibility shim | `./.venv-curator/bin/python strategist.py --date YYYY-MM-DD` | Legacy wrapper that runs `career_agent.cli strategize` in automated Claude CLI mode. |
| `strategist_ag.py` | Python compatibility shim | `./.venv-curator/bin/python strategist_ag.py --date YYYY-MM-DD [--model ...]` | Legacy strategist wrapper that supports backend selection or dry-run export. |
