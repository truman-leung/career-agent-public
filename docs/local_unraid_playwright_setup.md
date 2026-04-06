# Ollama + Browser Runtimes On Unraid

> **Version:** 0.1.24
> **Updated in v0.1.24:** Runtime/operator guidance now also reflects the Ashby employer-signal precedence fix:
> - Ashby ATS list jobs now inherit company branding from route context like `jobs.ashbyhq.com/1password` when the public job-board payload omits a dedicated employer field
> - browser detail extraction on hosted Ashby pages now prefers `Role @ Company` page-title evidence and ATS route context before short header heuristics, preventing `company_matches_title` failures on pages where the visible header repeats the role title
> - mixed-case brand names such as `1Password` are preserved as-is when recovered from the hosted page title
> **Updated in v0.1.23:** Runtime/operator guidance now also reflects the Workday employer-branding backfill fix:
> - when a hosted Workday job/detail URL hides the employer name and the packet itself has no company, Curator now backfills employer branding from explicit payload fields or the resolved route context such as `SanofiCareers` / `sanofi`
> - successful Workday ATS captures therefore no longer fail `missing_company` simply because `myworkdayjobs.com` obscures the employer in the hostname
> - the resolved employer name now also feeds duplicate precheck identity and degraded Workday capture eligibility, so the same packet stays consistent through validation/recovery
> **Updated in v0.1.22:** Runtime/operator guidance now also reflects the Workday short-path fix:
> - short Workday `externalPath` values like `/job/Ningbo/...` now keep the board portal in browser fallback URLs instead of collapsing to the hostname root
> - Workday detail API fetches now strip the duplicated leading `job/` segment before formatting `.../wday/cxs/<tenant>/<portal>/job/{external_path}`, so Curator no longer hits malformed `/job/job/...` endpoints
> - Workday detail API parsing now accepts the common nested `jobPostingInfo.jobDescription` payload shape instead of treating that response as empty detail content
> **Updated in v0.1.21:** Runtime/operator guidance now also reflects that evidence-only confirmation failures are still operator-visible:
> - `CURATOR_PROGRESS final_evidence_confirmation verdict=invalid_output|llm_unavailable ...` is now written whenever confirmation was attempted, even if the LLM fails closed
> - the same failure-state confirmation record is also written into the final evidence manifest with the matching log backlink
> **Updated in v0.1.20:** Runtime/operator guidance now also reflects the final evidence bundle and the evidence-only LLM confirmation pass:
> - `curator.final_evidence_debug_enabled` / `--final-evidence-debug` now persist one bounded manifest + `.html` + `.txt` evidence bundle under `logs/debug/final_evidence/`, with a shared `final_evidence_ref_hash` / `evidence_ref=<hash>` linkage back to the saved-file log line
> - `curator.final_evidence_confirmation_enabled` / `--final-evidence-confirmation` now run one evidence-only LLM confirmation pass, record `final_evidence_confirmation_*` fields in summaries/traces/benchmark rows, and write a `CURATOR_PROGRESS final_evidence_confirmation ...` line with a log backlink
> - the confirmation recommendation is logged but not executed in this pass, and `final_evidence_confirmation_contradiction=true` also captures the case where the LLM says it agrees while still recommending more planner work
> **Updated in v0.1.19:** Runtime/operator guidance now also reflects the shorter final-snapshot filenames and shared reference hash:
> - persisted final snapshots now use the compact `YYYY-MM-DD_fs_<reason>_<hash>.jpg` naming pattern
> - summaries, traces, and benchmark rows now carry `final_snapshot_ref_hash`
> - the matching `CURATOR_PROGRESS final_snapshot_saved ...` line includes the same `snapshot_ref=<hash>` token for quick cross-checking
> **Updated in v0.1.18:** Runtime/operator guidance now also reflects the two remaining standalone-stability fixes:
> - zero-candidate underperforming discovery surfaces now stop deterministically before the discovery planner when no admissible same-surface action remains, so `wsib`-style pages exit as explicit no-job/no-relevant outcomes instead of silently stalling
> - Workday ATS API browser-detail fallback now fails closed as `detail_page_loaded_but_content_missing` after deterministic extraction/salvage when the description never becomes ready, instead of escalating into another detail-planner pass on the same surface
> **Updated in v0.1.17:** Runtime/operator guidance now also reflects the new final-snapshot log backlink:
> - persisted final snapshots now live under `logs/debug/final_snapshots/`
> - when Curator saves one, it also writes a `CURATOR_PROGRESS final_snapshot_saved ...` line and records `final_snapshot_log_path`, `final_snapshot_log_line`, and `final_snapshot_log_ref` so operators can jump directly from the summary/trace metadata into the run log
> - the binary image still stays outside the log file itself
> **Updated in v0.1.16:** Runtime/operator guidance now also reflects Curator’s manual-validation evidence and optional final snapshot path:
> - terminal no-job/no-relevant/detail-content-missing outcomes now stay distinct from runtime failures
> - packet summaries, packet traces, and benchmark rows now retain compact evidence for final URL/title, attempted queries, rejected visible controls/links, stagnation proof, and detail-salvage attempts
> - `curator.final_snapshot_debug_enabled` and `--final-snapshot-debug` can persist one debug-only viewport snapshot under profile-scoped `logs/debug/` for eligible terminal outcomes
> **Updated in v0.1.15:** Operator guidance now also reflects the final live-loop glyph choices:
> - the sleeping cat heartbeat now animates by moving the capital `Z` through `Zzzzzz -> zZzzzz -> zzZzzz -> ...` instead of pulsing a heart
> - stacked diversity-loop breadcrumb lines now carry `| / - \` while a step is live, `Y` for completed steps, and `X` for failed/terminated ones
> - when a packet summary appears, the wrapper adds an inline packet-status breadcrumb so operators can see the packet outcome immediately in the live display
> - the final cat/termination state still keeps the breadcrumb stack in order with `health/result` underneath
> **Updated in v0.1.14:** Operator guidance now also reflects breadcrumb-level heartbeat status:
> - stacked diversity-loop breadcrumb lines now carry a one-character status marker: animated loader for the current live step, `v` for completed steps, and `x` for failed/terminated ones
> **Updated in v0.1.13:** Operator guidance now also reflects the interactive diversity-loop heartbeat view:
> - `run_curator_profile_diversity_loop.sh` now keeps high-signal wrapper/breadcrumb lines stacked above a sleeping heartbeat cat when stdout is a TTY
> - the cat flips to a tired awake pose with `tests completed` on successful exit, while `health/result` remains visible underneath with the current state or final verdict
> - set `CURATOR_TTY_CAT_ANIMATION=0` to disable the heartbeat view and keep plain line-by-line wrapper output
> **Updated in v0.1.12:** Runtime/operator guidance now also reflects the latest live-loop reliability fixes:
> - diversity-loop wrapper runs now contain both pre-bootstrap and post-bootstrap stalls, preserving packet outcomes when a child lingers after summary write and surfacing those cases via wrapper timeout telemetry
> - recovered employer hubs and routed search pages now skip generic prompt/CTA clicks and jump straight to site search when search is visible and routed categories are already exhausted
> - Workday detail fallback now performs deterministic salvage on the current page before planner navigation and suppresses repeated same-target detail loops
> **Updated in v0.1.11:** Runtime/operator guidance now also records the safe Curator internal-boundary refactor:
> - the large `local_curator_*` flat modules remain the stable operator and test-facing import paths
> - their implementation now lives under `career_agent/local_curator_components/` so future Curator-only refactors can stay behind compatibility façades
> - this is a structure-only documentation update; browser runtime behavior, CLI commands, and emitted run artifacts are unchanged
> **Updated in v0.1.10:** Runtime guidance now also reflects:
> - diversity-loop wrapper runs now enforce a per-target startup timeout, record `curator_startup_timeout_before_first_packet`, and rely on early `curator_target_accepted`, `curator_lock_created`, and `packet_bootstrap_started` progress lines for operator triage
> - recovered employer hubs can now skip discovery-planner LLM work entirely when search is visible, no job cards are present, and all profile-matched routed categories are already exhausted
> - Workday detail fallback now attempts deterministic salvage before planner navigation and suppresses repeated same-target detail navigation with `detail_salvage_*` and `detail_navigation_targets_exhausted` telemetry
>
> **Updated in v0.1.9:** Runtime guidance now also reflects:
> - after zero-candidate board recovery, routed-surface discovery treats category actions that resolve back to `visited_routing_urls` or `failed_routing_targets` as exhausted
> - invalid exhausted-category actions now trigger one bounded deterministic replan before Curator makes another discovery-planner LLM call
> - `discovery_replan_*` metrics and progress lines expose that immediate replan path in live runs and traces
>
> **Updated in v0.1.8:** Runtime guidance now also reflects:
> - board-recovery judge prompts now include minimal strict-JSON examples and explicit no-fences/no-prose/no-extra-keys instructions for better Gemma/Ollama schema adherence
>
> **Updated in v0.1.7:** Runtime guidance now also reflects:
> - invalid-output debug capture now preserves a sanitized raw Ollama response payload so operator review can distinguish empty `message.content` from other nonconforming response shapes
> - board recovery can now salvage a uniquely embedded candidate URL from free-text Ollama output instead of treating that case as invalid output
>
> **Updated in v0.1.6:** Runtime guidance now also reflects:
> - Curator now normalizes Ollama chat responses when `message.content` arrives as either a plain string or text blocks
> - board recovery can safely accept a matched bare candidate URL or `route/target_url` alias from Ollama instead of treating that response as invalid output
>
> **Updated in v0.1.5:** Runtime guidance now also reflects:
> - routed-surface discovery-planner multimodal is now off by default
> - the default operator path is text-only discovery planning unless `scraper.discovery_planner_multimodal_enabled` is explicitly re-enabled
>
> **Updated in v0.1.4:** Runtime guidance now also reflects:
> - board-recovery LLM judgment now uses a `120s` timeout instead of `15s` so staged recovery can tolerate Ollama model warm-up and slower local inference
> - this does not change the multimodal discovery-planner timeout, which remains a separate operator concern
>
> **Updated in v0.1.3:** Runtime guidance now also reflects:
> - the shared Curator Ollama default is now `your-local-curator-model` instead of `your-local-strategist-model`
> - this is an operator default aimed at reducing live routing/recovery timeout pressure; `curator_llm.model` can still be overridden per environment
>
> **Updated in v0.1.2:** Runtime guidance now also reflects:
> - Curator-only LLM failure capture can be enabled with `curator_llm.debug_capture_*` config or the one-shot `--llm-debug-capture` CLI flag
> - sanitized prompt/response failure records are written to profile-scoped `..._curator_llm_debug*.jsonl` logs for operator debugging
> - multimodal debug capture stores image metadata only; raw screenshots and image bytes remain transient
>
> **Updated in v0.1.1:** Runtime guidance now also reflects:
> - board-recovery LLM failures now preserve specific exception detail in `board_recovery_llm_reason`
> - main planner backend failures now preserve specific backend error detail in `planner_failure_reason`
> - discovery-planner backend invoke failures now surface in `discovery_planner_stop_reason_detail` for routed-surface debugging
>
> **Updated in v3.4:** Runtime guidance now also reflects:
> - `career_page` discovery now filters fragment links, social/external links, taxonomy/category pages, and editorial careers content before detail capture
> - discovered pages still need concrete detail-page signals after navigation; long text alone should not become a persisted job
> - packet and benchmark traces expose listing-filter counts and rejection reasons for Shopify-style debugging
>
> **Updated in v3.3:** Runtime guidance now also reflects:
> - browser-backed Curator commands are protected by a profile-scoped active-run lock to avoid shared browser/profile collisions
> - `prepare-curator-run` warns about live conflicting runs, while browser-backed execution fails fast with `curator_run_in_progress`
> - stale locks are replaced automatically when the recorded PID is no longer alive
> - `--force-run-lock-bypass` is reserved for deliberate operator recovery/debug work
>
> **Updated in v3.2:** Runtime guidance now also reflects:
> - one-off ATS/API or hybrid benchmarks must use a true `career_page` packet rather than `manual_url`
> - planner observability distinguishes planner-path entry, successful LLM invocation, and specific failure reasons
> - deterministic capture rejects careers landing or marketing pages that lack real detail-page signals
> - `career_page` routing is MCP-first by default, with Browserless escalation only on explicit failure signals
>
> **Updated in v3.0:** Planner gating and telemetry guidance now also reflect:
> - `career_page` detail pages are API/hybrid-first and should not automatically invoke Gemma once deterministic extraction already has a canonical detail URL, complete title/company metadata, and a valid full description
> - missing location alone does not justify planner work unless visible text exposes recoverable location signals
> - recovered detail URLs become the authoritative persisted `job_url`
> - token telemetry is exact-or-unknown across backends, and benchmark summaries expose coverage rather than folding unavailable usage into zero-cost rows
>
> **Updated in v2.9:** Runtime observability and benchmark guidance now also reflect:
> - `CURATOR_PROGRESS` lines in the normal Curator run log during live `curate-local` and benchmark runs
> - `step_cap` included in packet and Gemma trace rows so repeated benchmark runs stay traceable
> - `benchmark-curator-search-steps` accepts one supported platform for debugging, while the recommended official run still includes both LinkedIn and Indeed
>
> **Updated in v2.8:** Browser runtime guidance now reflects the split Curator browser policy:
> - Playwright MCP is primary for direct job-detail links
> - Browserless v2 is primary for navigation-heavy flows such as LinkedIn and employer search traversal
> - Browserless uses the persisted profile path `/data/shared-profile`
> - backend fallback may retry twice on the alternate browser runtime for browser/runtime failures
> - Google fallback is bounded to two employer-discovery queries per packet
> - benchmark and packet traces now log backend, fallback, Google fallback, and bot-detection signals

This project supports a remote-browser Curator path through `career-agent curate-local`.

The important deployment rule is simple:

- browser automation does not belong inside the Ollama container.
- Ollama is the model runtime.
- Playwright MCP is a supported browser runtime.
- Browserless v2 is also a supported browser runtime.
- The Curator only needs network access to both services.

## Recommended Topology

Recommended Unraid layout:

1. Run `Ollama` in one container or host runtime.
2. Run `Playwright MCP` in a separate container for direct job-detail URLs and as the fallback browser runtime.
3. Run `Browserless v2` for LinkedIn, employer search/results navigation, and corporate traversal flows.
4. Keep your repo and CLI on your Mac or another control machine.
5. Point the repo at the browser runtime(s) you actually use:
   - Ollama: `http://YOUR-OLLAMA-HOST:11434`
   - Playwright MCP: `http://YOUR-MCP-HOST:8931/mcp`
   - Browserless v2: `ws://YOUR-BROWSERLESS-HOST:3012/chromium`

This keeps model serving and browser automation isolated while preserving the helper-driven Curator pipeline.

Internal module-boundary note:

- continue using the existing flat Curator import paths and CLI entrypoints from operator scripts
- the internal extraction target is now `career_agent/local_curator_components/`, but that package is not an operator-facing interface
- log paths, packet traces, benchmark summaries, and live run behavior are unchanged by this structure-only refactor

Benchmark note:

- If you are validating ATS/API or hybrid `career_page` behavior with a one-off URL, use `--manual-packet-type career_page`. A plain `--mode manual --url ...` run still exercises the `manual_url` path.
- If another live browser-backed Curator run is already using the same profile, stop it or wait for it to finish before launching the benchmark. `prepare-curator-run` warns; `curate-local` and the benchmark commands block by default.
- If you want the raw terminal evidence bundle for manual validation, add `--final-evidence-debug`; Curator will store one manifest plus bounded `.html` and `.txt` captures under the profile-scoped `logs/debug/final_evidence/` directory, keep the raw bytes out of summaries/traces, and record the short `final_evidence_ref_hash`, metadata paths, and a `path:line` log backlink.
- If you also want the evidence-only LLM confirmation, add `--final-evidence-confirmation`; it implies the evidence bundle, logs `final_evidence_confirmation verdict=... agrees=... contradiction=... recommended_next_action=...`, and never acts on the recommendation in this pass.
- If you want a final visual for manual review of an eligible terminal packet, add `--final-snapshot-debug`; Curator will store at most one final viewport image under the profile-scoped `logs/debug/final_snapshots/` directory, keep the binary out of the log file itself, and record the short `final_snapshot_ref_hash`, the snapshot metadata/path, and a `path:line` log backlink in summaries and traces.

## Manual Validation of “No Jobs” Outcomes

When Curator stops on a surface that may genuinely have no jobs, treat the summary/trace bundle as the primary review surface before replaying the run.

Check these fields together:

- `manual_validation_evidence_summary`
- `manual_validation_query_observations`
- `manual_validation_link_samples`
- `manual_validation_action_samples`
- `manual_validation_stagnation_samples`
- `manual_validation_selected_listing`
- `manual_validation_detail_signals`
- `manual_validation_salvage_attempts`
- `final_evidence_manifest_path`
- `final_evidence_html_path`
- `final_evidence_text_path`
- `final_evidence_log_ref`
- `final_evidence_confirmation_verdict`
- `final_evidence_confirmation_agrees`
- `final_evidence_confirmation_contradiction`
- `final_evidence_confirmation_recommended_action`
- `final_evidence_confirmation_reason`
- `final_evidence_confirmation_log_ref`

Interpret the terminal reason this way:

- `no_jobs_visible_on_surface`
  Curator found no visible job cards and no admissible next action remained on that surface.
- `no_relevant_listing_candidates`
  Curator saw listings, but profile/location/relevance filtering eliminated them.
- `routed_search_exhausted_no_relevant_jobs`
  Curator proved a routed search surface through bounded valid search attempts and still saw no relevant visible results.
- `detail_page_loaded_but_content_missing`
  Curator identified a real detail page, recorded visible detail signals, attempted deterministic salvage, and still could not recover description-quality content.

Interpret the evidence-only LLM confirmation this way:

- if `final_evidence_confirmation_attempted=false`, rely on the structured evidence bundle only
- if `final_evidence_confirmation_agrees=true` and `final_evidence_confirmation_contradiction=false`, the evidence-only reviewer agrees that Curator should stop
- if `final_evidence_confirmation_contradiction=true`, note the contradiction in operator review:
  - either the reviewer disagreed with the terminal conclusion
  - or it claimed to agree while still recommending non-terminal follow-up work
- `final_evidence_confirmation_recommended_action` is preserved for operator review only and is not executed in this pass

### Review Sequence

```mermaid
flowchart TD
    A["Summary or trace row"] --> B["Read blocked_reason"]
    B --> C{"No-job family or failure?"}
    C -- "No-job family" --> D["Review manual_validation_* fields"]
    C -- "Runtime/provider failure" --> E["Treat as operational issue"]
    D --> F["Check final URL/title and visible result counts"]
    F --> G["Check search queries, rejected controls, and stagnation proof"]
    G --> H{"Need a screenshot?"}
    H -- Yes --> I["Open final_snapshot_path if persisted"]
    H -- No --> J["Outcome is manually validated from structured evidence"]
```

Revision history:

- **v0.1.24:** Added Ashby employer inference from ATS route context and hosted page titles so hosted-board browser/detail captures no longer fail `company_matches_title` when the API omits a dedicated company field.
- **v0.1.23:** Backfilled Workday employer names from explicit payload fields or resolved route context so successful ATS captures no longer fail `missing_company` just because hosted Workday domains hide the employer in the hostname.
- **v0.1.22:** Normalized Workday short-form `externalPath` handling so detail API fetches no longer duplicate `/job/`, browser fallbacks preserve the portal-scoped detail URL instead of dropping to the hostname root, and nested `jobPostingInfo` detail payloads no longer fail as empty content.
- **v0.1.21:** Logged and persisted failed evidence-only confirmation outcomes (`invalid_output`, `llm_unavailable`) so every attempted confirmation has a run-log backlink and manifest record.
- **v0.1.20:** Added the opt-in final evidence bundle under `logs/debug/final_evidence/`, evidence/log hash linkage, and the evidence-only LLM confirmation log/telemetry path that records contradictions without acting on the recommendation.
- **v0.1.19:** Shortened final debug snapshot filenames and added the shared `final_snapshot_ref_hash` / `snapshot_ref=` linkage across summaries, traces, benchmark rows, and the saved-file log line.
- **v0.1.18:** Added deterministic pre-LLM stagnation stopping for zero-candidate discovery surfaces and fail-closed Workday ATS browser-detail termination after deterministic extraction/salvage still leaves the description missing or too short.
- **v0.1.17:** Moved final debug snapshots into `logs/debug/final_snapshots/` and added machine-readable log-line backreferences for the saved snapshot announcement.
- **v0.1.16:** Added explicit no-jobs/no-relevant/detail-content-missing terminal guidance, operator review evidence fields, and the opt-in final snapshot debug path.
- **v0.1.15:** Switched the TTY heartbeat cat from heart pulses to a moving-`Z` sleep animation and finalized breadcrumb glyphs as `| / - \`, `Y`, and `X`.
- **v0.1.14:** Added per-breadcrumb status markers to the TTY heartbeat view plus inline packet-status breadcrumbs when packet summaries appear.
- **v0.1.13:** Added the TTY-only diversity-loop heartbeat cat, stacked breadcrumb rendering, live `health/result` status line, and the `CURATOR_TTY_CAT_ANIMATION=0` operator override.
- **v0.1.12:** Added post-bootstrap diversity-loop timeout containment guidance, recovered-surface CTA/category hygiene notes, and Workday detail-salvage / exhausted-navigation operator flow updates.
- **v0.1.11:** Recorded the Curator internal component-boundary refactor while keeping the flat runtime modules as operator-stable compatibility façades.
- **v0.1.10:** Added diversity-loop startup-timeout containment guidance plus bootstrap breadcrumbs, recovered-hub deterministic search shortcut guidance, and Workday detail-salvage / exhausted-navigation notes.
- **v0.1.9:** Added post-recovery invalid-action replan bypass guidance, exhausted routed-category handling, and the new `discovery_replan_*` observability fields.
- **v0.1.6:** Normalized Ollama text extraction and allowed board recovery to accept matched bare-URL or `route/target_url` outputs from the recovery judge.
- **v0.1.5:** Disabled discovery-planner multimodal by default so routed-surface planner calls stay text-only unless operators explicitly re-enable planner images.
- **v0.1.4:** Increased the board-recovery LLM timeout from `15s` to `120s` so staged recovery can tolerate local model warm-up and slower inference.
- **v0.1.3:** Switched the shared Curator Ollama default from `your-local-strategist-model` to `your-local-curator-model` and documented the operator intent behind that change.
- **v0.1.2:** Added guarded Curator LLM failure-capture guidance, config keys, and CLI flag notes for operator debugging.
- **v0.1.1:** Added specific planner and board-recovery LLM backend-error telemetry guidance for operator debugging.
- **v3.4:** Added listing sanitization guidance for `career_page` discovery plus listing-filter observability notes for debugging false positives.
- **v3.3:** Added active-run lock guidance, warning-vs-blocking concurrency behavior, stale-lock recovery, and emergency bypass notes for browser-backed Curator commands.
- **v3.2:** Added benchmark packet-type guidance, planner failure observability notes, landing-page rejection guidance, and MCP-first `career_page` routing notes.
- **v3.0:** Added conditional planner-escalation guidance, recovered canonical `job_url` persistence notes, and exact-or-unknown telemetry coverage semantics.
- **v2.9:** Added live `CURATOR_PROGRESS` monitoring guidance, `step_cap` traceability notes, and single-platform debug support for search benchmarks while preserving the full two-platform search sweep as the recommended default.
- **v2.8:** Added split browser policy, Browserless persistent-profile guidance, backend fallback budgets, Google fallback limits, and benchmark/logging implications.

Default Curator note:

- `scraper.gemma_planner_max_steps` now defaults to `4`
- this is intentional for the split browser policy, where direct detail pages, navigation-heavy flows, and recovery paths share the same bounded planner default
- the planner should remain conditional on real extraction failure; a `career_page` detail page with a canonical detail URL, complete title/company metadata, and a valid full description should not spend planner tokens
- benchmark and tune the step cap when measuring specific site families or search/navigation workloads

## Repo Host Dependencies

The machine running `career-agent` needs the Ollama client dependencies, the Python MCP client dependencies, and the Playwright Python package if Browserless v2 is enabled.

Supported local Curator runtime:

- minimum Python: `3.10`
- recommended Python: `3.11+`
- recommended local environment: `.venv-curator`
- do not assume the repo's default `venv` is suitable for MCP-backed Curator commands

Install at least:

```bash
pip install requests httpx mcp playwright
```

Recommended bootstrap:

```bash
bash scripts/bootstrap_curator_runtime.sh
```

Recommended repo-local test command:

```bash
scripts/run_test_suite.sh -q
```

Documentation and observability note:

- Code changes and doc changes should land together.
- Update the relevant PRD/PDR and HLD/HLR docs when runtime behavior, operator workflow, or system boundaries change.
- Refresh diagrams when those docs would otherwise describe a stale flow or component relationship.
- Runtime changes that affect routing, fallback, planner behavior, recovery, or operator debugging should also update structured telemetry and progress logging where appropriate.

## Manual Ollama Setup

This repo does not download or start models for you. Treat model setup as a manual prerequisite.

Suggested manual flow:

1. Install or run Ollama on your Unraid machine with:
   - `OLLAMA_CONTEXT_LENGTH=16384`
   - `OLLAMA_FLASH_ATTENTION=1`
   - `OLLAMA_KV_CACHE_TYPE=q4_0`
2. Pull your chosen local model in Ollama. The shared Curator default is currently `your-local-curator-model`; private-runtime overrides are still allowed when you intentionally want a different model.
3. Expose the Ollama API on port `11434`.
4. Verify the endpoint and loaded model before running the Curator.

This repo treats `q4_0` as the configured Ollama KV cache setting for local runtime operation.

Example verification:

```bash
curl http://localhost:11434/api/tags
ollama ps
```

## Playwright MCP Setup

Run Playwright MCP as a separate browser service.

For the split-browser Curator policy, Playwright MCP is the direct-detail runtime and fallback browser service. LinkedIn-authenticated work should use Browserless instead of relying on a LinkedIn-authenticated MCP profile.

Example Docker shape:

```bash
docker run -d \
  --name playwright-mcp \
  --restart unless-stopped \
  --init \
  -p 8931:8931 \
  mcr.microsoft.com/playwright/mcp \
  --headless \
  --browser chromium \
  --no-sandbox \
  --host 0.0.0.0 \
  --port 8931 \
  --allowed-hosts '*'
```

### Persistent Browser Profile For LinkedIn

If you want LinkedIn detail or search benchmarks to behave like a real logged-in browser session, do not rely on an ephemeral container browser profile.

Manual setup checklist on Unraid:

1. Reconfigure the Browserless v2 container so the Chromium profile path `/data/shared-profile` is backed by persistent appdata storage.
2. Restart the container and confirm that the same Browserless profile survives restart.
3. Open that persisted Browserless browser environment and log into LinkedIn manually.
4. Complete any cookie banners, MFA, email verification, or security prompts in that same persisted Browserless profile.
5. Open a LinkedIn jobs page in that same Browserless profile and confirm you do not see a login wall.
6. Do not rebuild the container or replace the persisted browser-profile volume before running LinkedIn benchmarks.
7. If the LinkedIn session expires later, log in again in the same persisted Browserless profile.

The repo never stores LinkedIn cookies, storage state, or credentials. Authentication lives entirely in the persisted Browserless profile on Unraid.

## Browserless v2 Setup For LinkedIn

Browserless v2 is the recommended browser runtime for authenticated LinkedIn detail and search work because it provides a cleaner path for live-debug login and persisted browser state than the bare Playwright MCP container.

Recommended operating model:

1. Keep `playwright_mcp` available for direct detail-page URLs and as the fallback browser runtime.
2. Configure Browserless v2 for LinkedIn, search/result traversal, and employer-site navigation work.
3. Use the Browserless-managed session or persisted state for LinkedIn login.

Manual Browserless setup checklist:

1. Create or provision your Browserless v2 deployment.
2. Obtain the Browserless WebSocket URL and token.
3. Open the Browserless live debugger or equivalent interactive browser session.
4. Log into LinkedIn in that Browserless-managed browser session.
5. Complete any MFA, email verification, or security prompts there.
6. Verify a LinkedIn jobs page renders as an authenticated user in that same Browserless session.
7. Keep the Browserless session or persisted state alive long enough for LinkedIn benchmarks and LinkedIn runs.

Example verification:

```bash
curl http://localhost:8931/mcp
```

Expected behavior:

- a plain `GET` to `/mcp` may return `400 Invalid request`
- a `POST` without a valid JSON-RPC payload may return a JSON parse error
- those responses still indicate the MCP endpoint is alive

## Repo Config

This repo is now designed to run Curator and Strategist against Ollama, while browser execution is delegated to Playwright MCP and/or Browserless v2.

Example config snippet:

```yaml
curator_llm:
  backend: ollama
  base_url: http://YOUR-OLLAMA-HOST:11434
  model: your-local-curator-model
  context_window_tokens: 16384
  flash_attention: true
  kv_cache_type: q4_0
  timeout_seconds: 120
  debug_capture_enabled: false
  debug_capture_scope: failures_only
  debug_capture_detail: sanitized_raw
  debug_capture_max_chars: 12000

strategist_llm:
  backend: ollama
  base_url: http://YOUR-OLLAMA-HOST:11434
  model: your-local-strategist-model
  context_window_tokens: 16384
  flash_attention: true
  kv_cache_type: q4_0
  timeout_seconds: 600

browser:
  backend: playwright_mcp
  mcp_url: http://YOUR-MCP-HOST:8931/mcp
  direct_detail_backend: playwright_mcp
  navigation_backend: browserless_v2
  mcp_fallback_enabled: true
  max_backend_fallback_attempts: 2
  browserless_ws_url_base: ws://YOUR-BROWSERLESS-HOST:3012/chromium
  browserless_token: YOUR_BROWSERLESS_TOKEN
  browserless_connect_mode: cdp
  browserless_profile_path: /data/shared-profile
  browserless_stealth: true
  browserless_fallback_enabled: true
  timeout_seconds: 30
  snapshot_mode: text
  allowed_hosts: '*'
  auth_mode: persistent_profile
  linkedin_session_required: true
  linkedin_session_check_url: https://www.linkedin.com/jobs/
  session_verification_timeout_seconds: 15
  shared_browser_context: true
```

The config surface now separates:

- `curator_llm.*`
- `strategist_llm.*`
- `browser.*`
- `scraper.*`

Split browser policy note:

- direct JD/detail URLs start on `playwright_mcp`
- LinkedIn, search-result packets, and employer-site traversal start on `browserless_v2`
- eligible browser/runtime failures may retry on the alternate backend up to two times
- Browserless must keep its persisted profile at `/data/shared-profile`
- the validated self-hosted Browserless path is the CDP endpoint shape `ws://HOST:3012/chromium` with `browserless_connect_mode: cdp`
- recovered employer hubs do not need planner latency when the best next step is already obvious; Curator now shortcuts directly to site search when routed categories are exhausted and search is visible
- underperforming zero-candidate surfaces now stop before the discovery LLM when no admissible same-surface action remains, rather than stalling in planner-eligible landing/search pages that still have visible chrome but no usable next step
- Workday detail fallback now prefers deterministic extraction/salvage on the current page before allowing planner navigation back to the same board/detail surface, ATS API browser-detail fallback now terminates on-page if the Workday description never becomes ready after that deterministic pass, short Workday `externalPath` values now normalize into portal-scoped browser URLs plus non-duplicated detail API requests, nested `jobPostingInfo` detail payloads now hydrate the ATS detail description instead of falling through as empty, and successful Workday ATS captures now backfill employer branding from route/payload context before validation

Benchmark/monitoring note:

- `curate-local`, `benchmark-curator-steps`, and `benchmark-curator-search-steps` now emit `CURATOR_PROGRESS` lines into the normal profile-scoped Curator run log
- packet trace rows and Gemma trace rows now include `step_cap`
- `benchmark-curator-search-steps` supports single-platform debug runs, but the recommended official sweep still includes both `linkedin_search` and `indeed_search`
- add `--llm-debug-capture` only for deliberate live debugging when you need a dedicated sanitized Curator LLM failure log under `logs/<profile_slug>/`
- `scripts/run_curator_profile_diversity_loop.sh` now waits for `packet_bootstrap_started` before treating a target as live work; if that never appears, the wrapper records `curator_startup_timeout_before_first_packet` and moves on to later targets
- early operator breadcrumbs now appear in order as `curator_target_accepted`, `curator_lock_created`, and `packet_bootstrap_started`
- `CURATOR_STARTUP_TIMEOUT_SECONDS`, `CURATOR_STARTUP_POLL_INTERVAL_SECONDS`, `CURATOR_TARGET_TIMEOUT_SECONDS`, and `CURATOR_POST_SUMMARY_GRACE_SECONDS` let operators tune both startup and post-bootstrap wrapper containment without editing the script
- when stdout is a TTY, those high-signal wrapper/breadcrumb lines now stay stacked above a sleeping heartbeat cat instead of making long waits look frozen
- each stacked breadcrumb now shows a one-character status marker: `| / - \` for the current live step, `Y` for completed breadcrumbs, and `X` for failed/terminated ones
- when a packet summary appears, the wrapper adds an inline packet-status breadcrumb before the final health verdict block
- `health/result` stays visible under the cat while the loop runs and after each per-version health verdict; set `CURATOR_TTY_CAT_ANIMATION=0` to disable the heartbeat view explicitly
- if a packet summary already exists when the wrapper intervenes, the packet outcome is preserved and the run summary records wrapper timeout annotations instead of replacing the packet’s own blocked reason

Gemma 4 best-practice note:

- use the instruction-tuned model through native chat messages
- keep system instructions in the `system` role
- do not manually wrap prompts with legacy Gemma control tokens
- keep Curator prompts narrow and structured while browser execution stays split between MCP and Browserless

```mermaid
flowchart TD
    A["Diversity-loop target starts"] --> B["curator_target_accepted"]
    B --> C["curator_lock_created"]
    C --> D["packet_bootstrap_started"]
    D --> D1["TTY heartbeat cat redraws under stacked breadcrumbs with | / - \\ , Y, and X status"]
    D --> E["Normal Curator packet execution"]
    C --> F{"Bootstrap missing before timeout?"}
    F -- Yes --> G["Record curator_startup_timeout_before_first_packet and continue loop"]
    E --> E1{"Summary exists but child still alive past grace?"}
    E1 -- Yes --> E2["Record curator_target_timeout_after_bootstrap and preserve packet result"]
    E1 -- No --> H{"Recovered employer hub with visible search and only exhausted categories?"}
    H -- Yes --> I["Skip discovery planner / CTA noise and use_search_field(profile_query)"]
    H -- No --> J{"Zero-candidate surface has no admissible same-surface actions?"}
    J -- Yes --> J1["Stop as no_jobs_visible_on_surface / no_relevant_listing_candidates"]
    J -- No --> K["Normal routed-surface discovery / planner path"]
    K --> L{"Workday detail page loaded but description weak?"}
    L -- Yes --> M["Attempt deterministic detail salvage before planner navigation"]
    M --> N{"ATS browser-detail fallback still missing description?"}
    N -- Yes --> O["Stop as detail_page_loaded_but_content_missing"]
```

## Running The CLI

Once Ollama and your browser runtime(s) are reachable, run the Curator from your repo host:

```bash
.venv-curator/bin/python -m career_agent.cli check-curator-runtime
```

Before any LinkedIn benchmark or LinkedIn live scrape, also verify that the active LinkedIn browser session is authenticated:

```bash
.venv-curator/bin/python -m career_agent.cli check-curator-runtime --check-linkedin-session
```

Then run the Curator from your repo host:

```bash
.venv-curator/bin/python -m career_agent.cli curate-local \
  --date 2026-04-03 \
  --mode scheduled \
  --sources all \
  --dry-run
```

To capture sanitized Curator LLM failure prompts/responses for a single live debug run, add:

```bash
.venv-curator/bin/python -m career_agent.cli curate-local \
  --date 2026-04-03 \
  --mode manual \
  --url "https://www.shopify.com/careers" \
  --manual-packet-type career_page \
  --llm-debug-capture
```

Then run a live capture:

```bash
.venv-curator/bin/python -m career_agent.cli curate-local \
  --date 2026-04-03 \
  --mode manual \
  --url https://www.linkedin.com/jobs/view/4373017775/
```

## Verification

Verify Ollama:

```bash
curl http://YOUR-OLLAMA-HOST:11434/api/tags
ollama ps
```

Verify Playwright MCP:

```bash
curl http://YOUR-MCP-HOST:8931/mcp
```

Verify the repo-side dry run:

```bash
.venv-curator/bin/python -m career_agent.cli curate-local \
  --date 2026-04-03 \
  --mode scheduled \
  --sources all \
  --dry-run
```

Verify the local runtime before any benchmark:

```bash
.venv-curator/bin/python -m career_agent.cli check-curator-runtime
```

Verify the LinkedIn session before any LinkedIn benchmark:

```bash
.venv-curator/bin/python -m career_agent.cli check-curator-runtime --check-linkedin-session
```

Important distinction:

- MCP endpoint reachable: the server is up
- Browserless endpoint reachable: the Browserless connection settings are valid
- LinkedIn browser authenticated: the active LinkedIn browser session is logged in, whether that session lives in Playwright MCP or Browserless
- LinkedIn benchmark-ready: both of the above are true

## vLLM Note

If you prefer `vLLM`, the architecture stays the same:

- model serving stays separate from browser execution
- Playwright MCP remains the browser runtime
- the Curator only needs network access to the model endpoint and the MCP endpoint

This document is intentionally Ollama-primary, so it does not provide a full vLLM setup path.

## Operational Notes

- Keep LinkedIn concurrency low.
- Prefer ATS and direct career pages for reliability.
- If the Curator is blocked by auth or anti-bot friction, let it fail that packet rather than guessing.
- Runtime artifacts belong under `data/` and `logs/`; do not commit them.

## Troubleshooting

- If `check-curator-runtime --check-linkedin-session` fails while plain MCP connectivity succeeds, your public-site browser runtime may be healthy while the active LinkedIn session is still unauthenticated.
- If LinkedIn starts showing a login wall again, the active LinkedIn browser session likely expired and needs a fresh manual login.
- If Browserless is enabled for LinkedIn, re-authenticate in the Browserless-managed session instead of the Playwright MCP browser profile.
- If the problem starts after recreating the container, verify that the browser profile persisted across the rebuild and was not replaced by a fresh empty profile.
- Do not benchmark LinkedIn while logged out and expect the step-cap results to represent your intended real browsing flow.

- Python `3.9` is not supported for the browser-backed local Curator runtime.
- If `check-curator-runtime` reports that the Playwright MCP server is reachable but SDK initialization fails, treat that differently from a server-down error. The endpoint may be alive while the local runtime or client session setup is still incompatible.
