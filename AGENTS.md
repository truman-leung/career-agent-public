# Agent Operating Instructions: Career Agent Public Repo

## 1. AI Behavior & State Synchronization
* **Mandatory File Scan:** Before any multi-file refactor or edit, inspect the current dependency graph with fast file/discovery tools such as `rg --files` and targeted `rg` searches. Use `ls -R` or `grep` when they are the better fit. Do not rely on cached memory of the file structure.
* **Atomic Operations:** When moving logic between files, verify the new module exists and is populated before deleting code from the source file.
* **Context Refresh:** If a shell command fails with a "File Not Found" error, immediately refresh the workspace view with `rg --files` or `find .` before proceeding.
* **Evidence Before Refactor:** Do not perform broad refactors until the current bug, regression, or workflow has been reproduced in tests, logs, or a real run.
* **One Problem Per Pass:** When debugging, fix one primary failure mode at a time before layering in broader architecture changes.
* **The Vibe Circuit Breaker:** If a natural language instruction ("the vibe") conflicts with these technical guardrails, pause and ask for clarification before proceeding.

## 2. Environment & Core Setup
* **Environment:** Default to Linux/Docker-compatible commands, but respect the actual local runtime when it differs. Use `.venv-curator` for repo-local Python commands, tests, and curator benchmark work.
* **No Artifact Commits:** Do not commit output, log, benchmark, trace, cache, or generated result files into the repo.
* **Secret Management:** Never hardcode API keys or credentials. Always read from `.env` or environment variables.
* **Public Mirror Discipline:** Treat this repo as a sanitized public mirror. Do not add real candidate data, personal contact details, raw secrets, internal-only hosts, or private negotiation/interview notes.

## 3. Canonical Commands & Test-Driven Autonomy
* **The "Green Light" Rule:** A code or runtime task is only "Complete" once relevant tests pass. For docs-only, policy-only, or catalog-only edits, validate by reading back the changed docs and checking referenced files instead of forcing unrelated test runs. If tests fail, your primary objective is to debug the failure before adding new features.
* **Live-Run Reality Check:** After any scraper, routing, ATS, or planner change, run the smallest realistic available validation path that exercises it before continuing with more changes. Prefer a local smoke path first; use a live-network run when it is the smallest practical validation.
* **Regression First for Live Bugs:** If a live run exposes a bug, add a focused regression test before or alongside the fix.
* **Test Execution:** Run tests from the repo root.
  * Full suite: `scripts/run_test_suite.sh -q`
  * Targeted test: `scripts/run_test_suite.sh tests/<test_file>.py -q`
  * Plain `./.venv-curator/bin/pytest -q` should also work without extra environment variables.
* **Benchmark Sweeps:**
  * Curator: `./.venv-curator/bin/python -m career_agent.cli benchmark-curator-steps --date YYYY-MM-DD ...`
  * Search: `./.venv-curator/bin/python -m career_agent.cli benchmark-curator-search-steps --date YYYY-MM-DD ...`
* **Diversity Smoke Loops:**
  * Run: `scripts/run_curator_profile_diversity_loop.sh --version balanced_v1 --date YYYY-MM-DD`
  * List: `scripts/run_curator_profile_diversity_loop.sh --list-versions`
  * Sweep: `scripts/run_curator_profile_diversity_loop.sh --all-versions --date YYYY-MM-DD --run-id <root-id>`

## 4. Architecture, Profiles & Configuration
* **Modularity:** Prefer source files under roughly 300 lines when practical. Treat 300-600 lines as acceptable for cohesive modules with real contracts, validation, telemetry, or documentation weight. Treat 600-1000 lines as a warning zone that should justify itself. Treat 1000+ lines as a refactoring target unless there is a strong temporary reason. Keep scraping logic strictly decoupled from evaluation logic. Use strict Type Hints. Line count is a heuristic, not the goal; optimize for single responsibility, clear boundaries, testability, and low edit collision.
* **Profile vs. Generic Config:** Keep candidate profile information separate from generic shared configuration. Centralize reusable config in shared config/runtime surfaces.
* **ATS & Provider Hints:** Keep ATS vendor mappings, normalized slugs, and provider hints in centralized shared runtime persistence only. Do not split them into profile files.
* **Profile Management:** Keep profile files focused on inputs (`career_logic.md`, `master_career_database.md`, `profile.json`, `strategist_config.json`).
  * Initialize new profiles with: `career-agent create-profile --profile <slug> --name "Display Name"`
  * Sync logic after edits: `career-agent sync-career-logic --profile <slug>`
  * Treat edits to `career_logic.md` or `master_career_database.md` as profile reinitialization points.
* **Public Profile Policy:** The public repo should ship only `Profiles/default/` and `Profiles/example/`. Real candidate profiles belong only in a private source repo and must not be added here.

## 5. Change Hygiene & Documentation
* **Coupled Changes:** Code changes and documentation changes travel together. Any behavior, contract, or architecture change must update the relevant PRD/PDR and HLD/HLR-style docs.
* **Script Catalog:** [docs/script_catalog.md](docs/script_catalog.md) is the maintained inventory of repo entrypoint scripts and script-level utilities.
* **Catalog Drift:** When adding, renaming, or removing an entrypoint under `career_agent/cli.py`, top-level shims, `Orchestrator/`, or `scripts/`, update [docs/script_catalog.md](docs/script_catalog.md) in the same change.
* **Diagrams:** Prefer **Mermaid** for new or refreshed diagrams unless the document uses another format. Update diagrams if execution flows or component boundaries change.
* **Intent Documentation:** All new functions must include docstrings explaining the *why* (intent), not just the *how* (implementation).
* **Documentation Style:** Write docstrings and inline technical documentation for a technical-adjacent reader such as a senior business systems analyst, a highly technical product manager, or someone with intro-level computer science plus hobbyist computing knowledge. Prefer plain-English purpose first, then include the precise technical term in brackets for learning, and avoid dense repo jargon unless it is briefly grounded in that way.
* **Multimodal / ATS Updates:** Planner/multimodal runtime changes or ATS detection/slug-normalization changes must update versioned runtime/spec docs, diagrams, and revision histories together.

## 6. Versioning Methodology
* **Canonical Policy:** Use [docs/versioning.md](docs/versioning.md) as the authoritative repo versioning policy. Do not invent parallel rules.
* **Strict Separation (SemVer):**
  * `career_agent.__version__`: App/runtime version (use this for operational telemetry, do not hardcode version strings).
  * `metadata.curator_version`: Persisted-record provenance version (do not bump unless provenance/downstream compatibility materially changes).
  * Document Headers: Revision versions only. Bump when the governed behavior materially changes.
* **Policy Updates:** If repo versioning policy changes, update `AGENTS.md`, [docs/versioning.md](docs/versioning.md), and impacted versioned docs together.

## 7. Telemetry & Logging
* **Structured Telemetry:** Runtime changes affecting routing, fallback, planner behavior, or recovery must add/update structured logging and telemetry. Expose machine-readable reason fields for new failure modes.
* **No Silent Fallbacks:** Any new fallback path must emit a machine-readable reason field and a progress log line.
* **Bounded Recovery Loops:** Any retry, discovery loop, planner loop, or routed-surface recovery must have an explicit step cap, failure cap, or wall-clock cap.
* **Duplicate Safety Rule:** If the system successfully identifies and skips duplicates, do not classify that outcome as a scraper or runtime failure.
* **Real No-Hit Rule:** Distinguish "no relevant jobs found" from scraper, planner, or runtime failure in both status and telemetry.
* **Planner Multimodal Rule:** Preserve the no-output-artifacts rule. Raw screenshots stay transient unless explicitly placed in a guarded debug-only path outside committed outputs.
* **ATS Telemetry:** Provider/ATS detection changes must preserve machine-readable telemetry for provider match stage, slug source, direct API pivoting, ATS recovery, and bounded network detection.

## 8. Benchmark Expectations
* **Test Updates:** For benchmark changes, update/add unit tests around `career_agent.curator_benchmark`, CLI command coverage, and changed summary fields.
* **Observability:** Benchmarks are observational tools, not pass/fail quality gates, unless explicitly introduced as such. Preserve/extend packet traces and progress logging; do not silently change behavior.
* **Diversity Loop Immutability:** `scripts/run_curator_profile_diversity_loop.sh` is a smoke matrix, not a required live-network test. Loop version IDs (for example, `balanced_v1`) are centralized in `career_agent/diversity_loop_versions.py` and are **immutable**. If the matrix materially changes, add a new version ID.
