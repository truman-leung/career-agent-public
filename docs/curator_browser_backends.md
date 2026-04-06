# Curator Browser Backends

> **Version:** 0.1.24
> **Updated in v0.1.24:** Hosted Ashby detail pages now resolve employer branding from stable route/title signals before noisy header fallbacks:
> - Ashby ATS API jobs now carry company branding from route context like `jobs.ashbyhq.com/1password` even though the public job-board payload has no separate `company` field
> - browser detail extraction now prefers hosted page titles like `Role @ 1Password` and ATS route context before short header heuristics, preventing `company_matches_title` failures when the header only repeats the job title
> - mixed-case branded names from hosted titles such as `1Password` are preserved instead of being normalized into `1 Password`
> **Updated in v0.1.23:** Successful Workday ATS captures now backfill employer branding from route/payload context before validation:
> - when hosted Workday job URLs omit employer branding and the packet itself has no company, Curator now derives the company from explicit payload fields or the resolved route context such as `SanofiCareers` / `sanofi`
> - successful Workday detail API captures therefore no longer fail as `missing_company` purely because `myworkdayjobs.com` hides the employer name in the hostname
> - the same resolved employer name now also feeds duplicate precheck identity and degraded Workday capture eligibility instead of staying empty until validation
> **Updated in v0.1.22:** Workday short-form `externalPath` values now normalize into tenant-correct detail requests and browser fallbacks:
> - short Workday API paths like `/job/Ningbo/...` now keep the board portal in browser fallback URLs instead of collapsing to the hostname root and bouncing to `community.workday.com/invalid-url`
> - Workday detail API fetches now strip the duplicated leading `job/` segment before formatting `.../wday/cxs/<tenant>/<portal>/job/{external_path}`, so Curator no longer calls malformed `/job/job/...` endpoints
> - Workday detail API parsing now accepts the common nested `jobPostingInfo.jobDescription` payload shape instead of treating that response as empty detail content
> **Updated in v0.1.21:** Evidence-only LLM confirmation outcomes are now always written back to the normal run log and manifest, even when the confirmation fails closed:
> - `final_evidence_confirmation verdict=invalid_output|llm_unavailable ...` now always appears in the run log when confirmation was attempted
> - the same failure-state confirmation record is now also written into the final evidence manifest with the matching `final_evidence_confirmation_log_ref`
> **Updated in v0.1.20:** Curator can now persist a raw terminal evidence bundle and run an evidence-only LLM confirmation before accepting a no-job conclusion:
> - `curator.final_evidence_debug_enabled=true` or `--final-evidence-debug` now persists one compact manifest plus bounded `.html` and `.txt` captures under `logs/debug/final_evidence/`, with a shared `final_evidence_ref_hash` / `evidence_ref=<hash>` linkage back to the exact saved-file log line
> - `curator.final_evidence_confirmation_enabled=true` or `--final-evidence-confirmation` now runs one final LLM review using only the already-captured evidence, records `final_evidence_confirmation_*` fields in summaries/traces/benchmark rows, and writes a `CURATOR_PROGRESS final_evidence_confirmation ...` line with a log backlink
> - the confirmation may recommend a planner-style next action, but Curator does not execute it in this pass; `final_evidence_confirmation_contradiction=true` now also captures the case where the LLM says it agrees with the stop while still recommending non-terminal follow-up work
> **Updated in v0.1.19:** Final debug snapshots now use shorter operator-facing filenames plus a shared reference hash:
> - persisted snapshot files now use the compact `YYYY-MM-DD_fs_<reason>_<hash>.jpg` pattern instead of long descriptive packet-derived names
> - Curator records `final_snapshot_ref_hash` in summaries, traces, and benchmark rows, and the matching `CURATOR_PROGRESS final_snapshot_saved ...` line also includes `snapshot_ref=<hash>`
> - operators can now correlate the screenshot, the summary/trace metadata, and the exact log line with the same short hash without embedding image bytes into logs
> **Updated in v0.1.18:** Live validation closed two remaining standalone wedges without changing packet/summary contracts:
> - underperforming zero-candidate surfaces now stop deterministically before the discovery LLM when no admissible same-surface action remains, so `wsib`-style landings end as explicit no-job/no-relevant outcomes instead of stalling after `listing_urls_discovered=0`
> - Workday ATS API browser-detail fallbacks now fail closed as `detail_page_loaded_but_content_missing` after deterministic extraction/salvage when the description never becomes ready, instead of escalating into another detail-planner pass on the same surface
> **Updated in v0.1.17:** Final debug snapshots now carry an explicit log-line backlink:
> - persisted final snapshots now live under the dedicated profile-scoped `logs/debug/final_snapshots/` folder
> - Curator writes a `CURATOR_PROGRESS` line naming the saved snapshot file and records `final_snapshot_log_path`, `final_snapshot_log_line`, and `final_snapshot_log_ref` so operators can jump straight from summary/trace metadata to the exact log line that announced the file
> - snapshot bytes still stay out of logs; only the file path and log reference are serialized
> **Updated in v0.1.16:** Curator terminal outcomes now preserve explicit manual-validation evidence and an optional final snapshot path:
> - routed/search surfaces can now terminate as `no_jobs_visible_on_surface`, `no_relevant_listing_candidates`, or `routed_search_exhausted_no_relevant_jobs` instead of collapsing into generic routed-surface exhaustion
> - packet summaries, packet traces, and benchmark rows now preserve compact manual-validation evidence bundles so operators can confirm which queries, visible controls, rejected employer-domain links, and stagnation observations led to the terminal conclusion
> - eligible terminal outcomes may persist one debug-only final viewport snapshot when `curator.final_snapshot_debug_enabled=true` or `--final-snapshot-debug` is supplied; snapshot bytes stay under profile-scoped `logs/debug/` and summaries/traces record only metadata and the path
> **Updated in v0.1.15:** The interactive diversity-loop heartbeat view now uses the final operator-facing glyph set:
> - the sleeping cat heartbeat now animates by moving the capital `Z` through `Zzzzzz -> zZzzzz -> zzZzzz -> ...` instead of pulsing a heart
> - stacked breadcrumb lines now carry a one-character packet-progress marker: `| / - \` while a step is live, `Y` for completed steps, and `X` for failed/terminated ones
> - when a packet summary appears, the wrapper adds a packet-status breadcrumb so operators can see the packet outcome inline without waiting for the final health block
> - the final cat/termination view still preserves the full breadcrumb stack in order and keeps `health/result` current underneath
> **Updated in v0.1.14:** The interactive diversity-loop heartbeat view now exposes breadcrumb status directly:
> - stacked breadcrumb lines now carry a one-character packet-progress marker: animated loader for the current live step, `v` for completed steps, and `x` for failed/terminated ones
> **Updated in v0.1.13:** The interactive diversity-loop wrapper now exposes a TTY heartbeat view for long-running live sweeps:
> - `run_curator_profile_diversity_loop.sh` now keeps high-signal wrapper/breadcrumb lines stacked above an animated sleeping cat heartbeat while a target is still running
> - the heartbeat view stays TTY-only, leaves non-interactive output unchanged, and flips to a tired awake cat with `tests completed` when the loop exits successfully
> - `health/result` stays visible under the cat and tracks the current target or final version-health verdict; set `CURATOR_TTY_CAT_ANIMATION=0` to disable the heartbeat view explicitly
> **Updated in v0.1.12:** Live-loop reliability and routed/detail fallback now cover the remaining post-refactor benchmark wedges:
> - `run_curator_profile_diversity_loop.sh` now contains both pre-bootstrap and post-bootstrap stalls, preserving existing packet results when a child lingers after summary write and annotating those runs with wrapper timeout telemetry
> - recovered employer hubs and routed search pages now reject obvious same-page prompt/CTA noise and shortcut directly to `use_search_field(profile_query)` when search is visible and all profile-matched routed categories are already exhausted
> - Workday detail fallback now performs deterministic salvage before planner navigation and suppresses repeated same-target detail loops with explicit exhaustion telemetry
> **Updated in v0.1.11:** Curator’s oversized flat modules now delegate into an internal `career_agent/local_curator_components/` package:
> - `local_curator_runtime.py`, `local_curator_discovery.py`, `local_curator_routing.py`, `local_curator_recovery.py`, and `local_curator_traces.py` remain the stable compatibility façades for imports, tests, and operator references
> - `career_agent.local_curator` remains the stable patch-point surface for Curator hooks such as `run_local_curator`, `LocalCuratorBackend`, and the existing helper/trace exports
> - trace shapes, run-summary keys, benchmark output fields, and CLI contracts are unchanged; this revision records the internal ownership-boundary refactor only
> **Updated in v0.1.10:** Diversity-loop containment and deterministic fallback now cover three more live-run failure shapes:
> - `run_curator_profile_diversity_loop.sh` now enforces a per-target startup timeout, records `curator_startup_timeout_before_first_packet`, and relies on early `curator_target_accepted`, `curator_lock_created`, and `packet_bootstrap_started` progress lines to prove a run really started
> - after zero-candidate recovery back to an employer careers hub, Curator now bypasses the discovery planner entirely when search is visible, no job cards are present, and all profile-matched routed categories are already exhausted
> - Workday detail fallback now attempts deterministic detail salvage before planner navigation, and repeated same-target detail navigation is treated as exhausted instead of looping
>
> **Updated in v0.1.9:** Routed-surface discovery now bypasses the immediate second planner call after an invalid exhausted-category action:
> - discovery-planner decisions that map back to `visited_routing_urls` or `failed_routing_targets` are treated as exhausted
> - after an invalid post-recovery category action, Curator records that failed attempt, runs bounded preflight, and deterministically replans with search/load-more/next/scroll/stop before asking the planner again
> - new `discovery_replan_*` telemetry and progress lines make the immediate replan branch visible in packet traces and live operator logs
>
> **Updated in v0.1.8:** Board-recovery judgment now includes explicit minimal JSON examples in the prompt:
> - the prompt now shows one `accept_candidate` example and one `prefer_current_surface` example
> - the instructions now explicitly ban markdown fences, prose wrappers, and extra keys to improve local-model schema adherence
>
> **Updated in v0.1.7:** Board-recovery invalid-output debugging is now more actionable:
> - Curator debug-capture rows now persist a sanitized raw Ollama response payload on invalid-output cases so operators can inspect the actual `message` shape
> - board recovery can now accept a uniquely embedded candidate URL from free-text Ollama output instead of requiring the whole response to be only the URL
>
> **Updated in v0.1.6:** Board-recovery LLM handling is now more tolerant of valid-but-nonconforming Ollama outputs:
> - Ollama chat responses now normalize text from string or block-list `message.content` payloads
> - board recovery can safely coerce a matched bare candidate URL or `{\"action\":\"route\",\"target_url\":\"...\"}` alias into `accept_candidate`
> - unmatched or ambiguous non-JSON output still fails closed
>
> **Updated in v0.1.5:** Discovery-planner multimodal is now disabled by default. Routed-surface discovery planning stays enabled, but the default operator path now sends text-only planner prompts unless `scraper.discovery_planner_multimodal_enabled` is explicitly re-enabled.
>
> **Updated in v0.1.4:** Board-recovery LLM judgment now uses a `120s` timeout instead of `15s` so Curator can tolerate Ollama model warm-up and slower local inference during staged recovery. The recovery judge remains text-only and fail-closed.
>
> **Updated in v0.1.3:** The shared Curator Ollama default now targets `your-local-curator-model` instead of `your-local-strategist-model` to reduce live routing/recovery latency pressure; operators can still override `curator_llm.model` per environment.
>
> **Updated in v0.1.2:** Curator now supports guarded LLM failure capture for operator debugging:
> - `curator_llm.debug_capture_*` config keys and `--llm-debug-capture` enable failure-only sanitized prompt/response capture for Curator runs
> - captured prompt/response records are written to a dedicated profile-scoped `..._curator_llm_debug*.jsonl` file under `logs/`
> - raw screenshots and image bytes remain transient; debug records persist image metadata only
>
> **Updated in v0.1.1:** Planner and board-recovery LLM failure telemetry is now more specific:
> - `board_recovery_llm_reason` records the backend exception class/message when the recovery judge fails before a valid response
> - `planner_failure_reason` preserves specific backend-error detail instead of collapsing all invoke failures into a generic planner error
> - `discovery_planner_stop_reason_detail` records backend invoke failures for routed-surface discovery-planner debugging
>
> **Updated in v0.1.0:** Curator now uses unified agentic routing and snippet-aware board recovery:
> - on-page board-entry routing keeps stable action identity for duplicate-label SPA controls instead of collapsing them into one target
> - board recovery now uses staged ATS-aware SearXNG queries, normalized result snippets, deterministic hard rejects, and a fail-closed LLM judge that may prefer the current employer surface over weak third-party handoffs
> - runtime and versioned docs now use semver-style revisions starting at `0.1.0`

Revision history:

- **v0.1.24:** Added stable Ashby employer inference from ATS route context and hosted page titles so browser/detail captures no longer collapse the company field into the job title on boards like 1Password.
- **v0.1.23:** Backfilled Workday employer names from explicit payload fields or resolved route context so successful ATS captures no longer fail `missing_company` just because hosted Workday domains hide the employer in the hostname.
- **v0.1.22:** Normalized Workday short-form `externalPath` handling so detail API fetches no longer duplicate `/job/`, browser fallbacks preserve the portal-scoped detail URL instead of dropping to the hostname root, and nested `jobPostingInfo` detail payloads no longer fail as empty content.
- **v0.1.21:** Logged and persisted failed evidence-only confirmation outcomes (`invalid_output`, `llm_unavailable`) so every attempted confirmation has a run-log backlink and manifest record.
- **v0.1.20:** Added the opt-in final evidence bundle under `logs/debug/final_evidence/`, evidence/log hash linkage, and the evidence-only LLM confirmation log/telemetry path that records contradictions without acting on the recommendation.
- **v0.1.19:** Shortened final debug snapshot filenames and added the shared `final_snapshot_ref_hash` / `snapshot_ref=` linkage across summaries, traces, benchmark rows, and the saved-file log line.
- **v0.1.18:** Added deterministic pre-LLM stagnation stopping for zero-candidate discovery surfaces and fail-closed Workday ATS browser-detail termination after deterministic extraction/salvage still leaves the description missing or too short.
- **v0.1.17:** Moved final debug snapshots into `logs/debug/final_snapshots/` and added machine-readable log-line backreferences for the saved file announcement.
- **v0.1.16:** Added explicit no-jobs/no-relevant-jobs/detail-content-missing terminal semantics, operator-visible manual-validation evidence bundles in summaries/traces/benchmarks, and the opt-in final snapshot debug path.
- **v0.1.15:** Switched the TTY heartbeat cat from heart pulses to a moving-`Z` sleep animation and finalized breadcrumb glyphs as `| / - \`, `Y`, and `X`.
- **v0.1.14:** Added per-breadcrumb status markers to the TTY heartbeat view plus inline packet-status breadcrumbs when packet summaries appear.
- **v0.1.13:** Added the TTY-only diversity-loop heartbeat cat, stacked breadcrumb rendering, live `health/result` status line, and explicit `CURATOR_TTY_CAT_ANIMATION=0` operator override.
- **v0.1.12:** Added post-bootstrap diversity-loop timeout containment, recovered-surface CTA/category hygiene plus deterministic search shortcutting, and Workday detail-salvage / exhausted-navigation live-run guidance.
- **v0.1.11:** Recorded the Curator internal component-boundary refactor: the large `local_curator_*` files are now compatibility façades over `career_agent/local_curator_components/`, while the public import paths, traces, summaries, and patch points remain stable.
- **v0.1.10:** Added diversity-loop startup-timeout containment plus bootstrap breadcrumbs, recovered-hub deterministic search shortcut telemetry, and Workday detail-salvage / exhausted-navigation telemetry and control flow.
- **v0.1.9:** Bypassed the immediate second routed-surface planner call after invalid exhausted-category actions, treated exhausted category targets as deterministic replan ineligible, and added `discovery_replan_*` telemetry plus progress logging.
- **v0.1.8:** Added minimal board-recovery JSON-output examples plus explicit no-fences/no-prose/no-extra-keys instructions to improve local-model schema compliance.
- **v0.1.7:** Added sanitized raw Ollama payload capture for invalid-output debug rows and allowed board recovery to accept a uniquely embedded candidate URL in otherwise free-text output.
- **v0.1.6:** Normalized Ollama text extraction for string/list content payloads and allowed board recovery to accept matched bare-URL or `route/target_url` outputs while still failing closed on ambiguous output.
- **v0.1.5:** Disabled discovery-planner multimodal by default so routed-surface planner calls use text-only prompts unless operators explicitly opt back into planner images.
- **v0.1.4:** Increased the board-recovery LLM timeout from `15s` to `120s` so staged search recovery can tolerate model warm-up and slower Ollama inference.
- **v0.1.3:** Switched the shared Curator Ollama default from `your-local-strategist-model` to `your-local-curator-model` to reduce live routing/recovery timeout pressure.
- **v0.1.2:** Added guarded Curator-only LLM failure capture with sanitized prompt/response debug JSONL logs plus lightweight trace pointer fields.
- **v0.1.1:** Added specific planner and board-recovery LLM backend-error telemetry for operator debugging.
- **v0.1.0:** Reset this document to semver-style revisions and added unified agentic board-entry routing plus snippet-aware board recovery with staged search and fail-closed LLM judgment.
- **legacy v3.32:** Added routed-surface restore-before-planner behavior plus telemetry so planner handoff can recover the original employer surface after clear non-job-route detours.
- **v3.31:** Tightened PeopleSoft detection to strong portal/frame signals, narrowed auth-surface blocking to real auth walls, promoted planner-first escalation on ambiguous routed surfaces, and added detail-only planner fallback telemetry for Workday-style missing-content pages.
- **v3.30:** Added explicit PeopleSoft landing-state handling for `Applicant Home`, auth-surface blocking for sign-in pages, and clearer Workday detail-fallback description-readiness/degraded-outcome telemetry.
- **v3.29:** Added Workday hydration-aware detail fallback, PeopleSoft frame-priority and action-ID job recovery, iframe-link fallback for routed PeopleSoft portals, and the targeted post-fix validation matrix guidance.
- **v3.28:** Added ATS-detail fallback loop blocking, trusted vs rejected board-recovery target telemetry, Workday maintenance-page outage classification, and explicit mixed-version `git_sha=multiple` summary semantics.
- **v3.27:** Added reusable PeopleSoft / Oracle HCM routed-portal detection, provider-aware framed-surface recovery for `PSHREXTP` / `HRS_HRAM` portals, and family-specific early-escalation telemetry.
- **v3.26:** Added provider-aware ATS detection, centralized slug hints in the ATS cache, direct job-link ATS pivots, bounded Browserless network detection, and earlier routed-surface discovery-planner escalation.
- **v3.25:** Added deterministic Workday detail fallback, routed zero-candidate recovery, `git_sha` attribution in packet/run summaries, and explicit loop result classes for duplicate-only and no-new-record packets.
- **v3.24:** Standardized the shared versioning methodology and pointed runtime/operator docs at `docs/versioning.md` as the canonical policy.
- **v3.23:** Added package-level `app_version` telemetry to `CURATOR_PROGRESS`, packet traces, Gemma traces, and local Curator run payloads.
- **v3.22:** Added the vanity ATS inference ladder, centralized soft ATS hint cache behavior, first accepted listing-candidate ATS pivoting, and cache/pivot telemetry rules.
- **v3.21:** Added multimodal planner context for both planners, bounded current/previous viewport screenshots, backend capability fallback, and planner multimodal telemetry rules.
- **v3.20:** Added versioned diversity-loop catalog guidance, centralized loop registry expectations, per-version repeatability rules, and the related operator workflow diagram.
- **v3.19:** Added centralized ATS router/classifier flow, Workday two-step session API handling, vanity-domain probe detection, compact per-job ATS API-response snapshot persistence, router/workday telemetry fields, and ATS-family-specific browser fallback heuristics.
- **v3.16:** Added run-scoped Curator artifacts/summaries, post-routing ATS/detail rediscovery, routed-surface click guardrails, configurable MCP runtime scope with contention retry/cooldown, source-aware ATS API hybrid enrichment, and the related telemetry fields.
- **v3.15:** Added effective-surface routed portal discovery using the top document plus same-origin frames and open shadow roots, allowed one bounded routed-surface preflight activation, and extended routing/discovery trace serialization with effective-surface telemetry.
- **v3.13:** Added brand-matched employer recruiting-portal routing aliases, same-surface failed-route suppression with next-candidate retry, and stronger landing-page impostor rejection for fragment-only careers-home captures.
- **v3.12:** Added greedy front-door routing, explicit same-surface unlock thresholds, `visited_routing_urls` loop prevention, Section 14-driven routing inputs, planner-blocked recovery override, and scoped post-routing recollection.
- **v3.11:** Added WAF interception and alternate-board recovery, deterministic board-entry routing, ATS interception from discovered links and hidden page state, SPA/modal-safe dedupe identities, cross-origin iframe extraction flags, stronger non-job/article validation, SearXNG-only board recovery with provider jitter, Workday micro-WAF guarding, and exact-or-estimated token telemetry.
- **v3.10:** Added preflight visibility refresh, explicit `preflight` vs `invalid` vs `ineffective` semantics, action-effect validation, search-result-scoped recollection, and expanded discovery telemetry fields.
- **v3.9:** Added bounded extended `career_page` discovery, interleaved deterministic plus LLM navigation rules, explicit underperforming-page semantics, and discovery observability fields.
- **v3.8:** Clarified the real Curator -> L0 -> strategist -> ranker flow, made L0 seniority messaging profile-neutral, and documented native-or-unknown telemetry including Claude CLI JSON usage when available.
- **v3.7:** Tightened weighted relevance calibration so seniority requires include support, `balanced` now requires a positive score, expanded unsupported-family penalties, and moved `flagged_companies` out of L0 into downstream company-risk context.
- **v3.6:** Added deterministic weighted relevance scoring, explicit signal weights and thresholds, and per-listing score/reason provenance.
- **v3.5:** Added profile-driven relevance prefilter behavior, Section 14 JSON authority, `sync-career-logic`, and relevance-skip observability.
- **v3.4:** Added `career_page` listing sanitization rules for fragment links, social/external links, taxonomy/category pages, editorial careers pages, and new listing-filter observability fields.
- **v3.3:** Added active-run lock guidance for browser-backed Curator commands, stale-lock recovery, and the `--force-run-lock-bypass` emergency override.
- **v3.2:** Added MCP-first `career_page` routing, benchmark packet-type guidance, planner failure observability fields, and landing-page rejection rules.
- **v3.1:** Added conditional planner rules, recovered `job_url` requirements, and telemetry coverage guidance.
- **v3.0:** Documented the split MCP/Browserless backend policy and related fallback behavior.

## Backend Types

| Backend | Key | Use Case |
|---|---|---|
| Playwright MCP | `playwright_mcp` | Direct-detail public ATS pages and default `career_page` preflight |
| Browserless v2 | `browserless_v2` | Authenticated sessions: LinkedIn, Indeed search; escalated employer-site traversal |

## ATS Router Flow

```mermaid
flowchart TD
    A["Target URL"] --> B{"Direct ATS URL match?"}
    B -- Yes --> C["Central ATS route result"]
    B -- No --> C1["Soft ATS cache hint lookup"]
    C1 --> D["Frontend-provider fingerprint scan"]
    D --> D1{"PeopleSoft / Oracle HCM portal family?"}
    D1 -- Yes --> D2["Provider-aware iframe browser strategy"]
    D1 -- No --> E["Static ATS leak + slug extraction"]
    D2 --> O
    E --> F{"Resolved ATS + reconstructable slug?"}
    F -- Yes --> G["Attempt direct ATS API/session pivot"]
    G --> H{"Pivot succeeded?"}
    H -- Yes --> C
    H -- No --> I["Bounded browser routing and discovery"]
    F -- No --> J{"Provider suggests native frontend?"}
    J -- Yes --> K["Bounded Browserless network observation"]
    K --> L{"Network reveals ATS or slug?"}
    L -- Yes --> G
    L -- No --> I
    J -- No --> I
    I --> U{"Provider unavailable / maintenance page?"}
    U -- Yes --> V["Block as source_temporarily_unavailable"]
    U -- No --> M{"Post-route ATS target recovered?"}
    M -- Yes --> G
    M -- No --> N{"Direct job link reveals ATS + list/session route?"}
    N -- Yes --> G
    N -- No --> O{"Zero-candidate routed surface after one recovery pass?"}
    O -- Yes --> P["Stage ATS-aware SearXNG recovery queries"]
    P --> P1["Parse title + snippet and hard-reject weak results"]
    P1 --> P2{"One strong trusted board candidate?"}
    P2 -- Yes --> G
    P2 -- No --> P3["LLM recovery judge"]
    P3 --> P4{"accept or prefer current surface?"}
    P4 -- "accept_candidate" --> G
    P4 -- "prefer_current_surface" --> P5["Escalate to discovery planner on current/original employer surface"]
    O -- No --> Q{"First accepted listing candidate reveals ATS?"}
    P5 --> Q
    Q -- Yes --> G
    Q -- No --> R["Original browser curation fallback"]
    C --> S{"Strategy"}
    S -- "api" --> T["Greenhouse / Lever / Ashby / SmartRecruiters API"]
    S -- "workday_session_api" --> U["Workday frontend bootstrap + jobs POST"]
    S -- "browser" --> R
    T --> V["Normalize job rows"]
    U --> V
    V --> W["Persist compact ATS API snapshot in job artifact"]
```

The ATS hint cache is advisory only. Fresh URL, probe, direct-link, and network evidence always wins, cache-backed ATS API/session misses must fall through to live probe/browser behavior, and conflicting live evidence must refresh the cached mapping instead of trusting the old vendor hint.

Provider detection is triage, not truth. Frontend providers such as Phenom, Eightfold, Beamery, Paradox, Avature, SuccessFactors, and PeopleSoft / Oracle HCM portal families may expose the navigation skin while the ATS slug and direct API/session path still come from live ATS evidence.

PeopleSoft / Oracle HCM-style portals such as `PSHREXTP/start.html` and `HRS_HRAM.HRS_CE.GBL` are browser-first. Curator should treat them as routed provider surfaces with same-origin iframe discovery and one bounded `Search Jobs` activation, not as direct ATS API targets unless later direct-link or embedded ATS evidence proves otherwise.

When a PeopleSoft portal exposes `ptifrmtgtframe` or `SCH_JOB_TITLE` / `submitAction_win0(...)` controls, prioritize that effective frame first, recover actionable control IDs from the DOM, and treat iframe-emitted detail links as first-class listing candidates before falling back to generic routed-surface logic.

For loop reviews and regression analysis, use both `app_version` and `git_sha`. The `2026-04-05` diversity sweep demonstrated that long-running loops can span multiple pre-current code states even when the package version string does not change mid-run; when multiple SHAs are present in one run or profile summary, `git_sha` must be set to `multiple` and `git_shas` remains the authoritative list.

Duplicate-heavy ATS reruns should no longer be read as generic failures. Packet and aggregate summaries now distinguish:

- `completed_with_records`
- `completed_no_new_records`
- `duplicate_only`
- `blocked_runtime_or_logic`

## Terminal Validation Evidence

Curator now distinguishes three operator-meaningful terminal families for the “maybe there are simply no jobs here” cases:

- `no_jobs_visible_on_surface`
- `no_relevant_listing_candidates`
- `routed_search_exhausted_no_relevant_jobs`

Those outcomes should be read differently from true runtime failures such as `browser_runtime_exhausted` or provider outages.

For manual review, packet summaries and packet traces now preserve a compact evidence bundle near the terminal outcome:

- `manual_validation_evidence_summary`
  Contains final URL/title, packet type, blocked reason, visible job-card/search/pagination/link counts, and nearby listing-skip totals.
- `manual_validation_query_observations`
  Records the bounded search queries Curator actually tried and whether each ended with visible results or a no-results surface.
- `manual_validation_link_samples`
  Records sampled employer-domain links Curator inspected plus the rejection reason when they were not valid job/detail actions.
- `manual_validation_action_samples`
  Records sampled discovery actions and whether they were effective, ineffective, invalid, or rejected before planner use.
- `manual_validation_stagnation_samples`
  Records the before/after URL/title/result-card state for the bounded “nothing changed” proof path.
- `manual_validation_selected_listing`
  Records the chosen relevant listing title/URL when detail fallback was attempted.
- `manual_validation_detail_signals`
  Records visible detail-page evidence such as title/apply/location/description-signal presence.
- `manual_validation_salvage_attempts`
  Records deterministic detail-salvage sources attempted before planner fallback.

Use those fields to answer two separate operator questions:

1. Did Curator prove there were no visible or relevant jobs on the surface?
2. Or did Curator identify a relevant listing but fail to extract the detail page content?

### Operator Review Flow

```mermaid
flowchart TD
    A["Terminal packet outcome"] --> B{"Blocked reason family?"}
    B -- "no_jobs_visible_on_surface" --> C["Read manual_validation_evidence_summary"]
    B -- "no_relevant_listing_candidates" --> D["Inspect relevance skips + query observations"]
    B -- "routed_search_exhausted_no_relevant_jobs" --> E["Inspect routed-search queries, rejected controls, stagnation proof"]
    B -- "detail_page_loaded_but_content_missing" --> F["Inspect selected listing, detail signals, salvage attempts"]
    B -- "runtime/provider failure" --> G["Treat as operational failure, not proof of no jobs"]
    C --> H["Confirm final URL/title and visible job-card/search/pagination counts"]
    D --> I["Confirm relevant listings were filtered out rather than missed"]
    E --> J["Confirm bounded valid searches still showed no visible results"]
    F --> K["Confirm a real detail URL existed but content never met quality thresholds"]
    H --> L{"Need raw debug evidence?"}
    I --> L
    J --> L
    K --> L
    L -- Yes --> M["Open final_evidence_manifest/html/text if persisted"]
    L -- No --> N["Summary/trace evidence is sufficient"]
    M --> O["Read final_evidence_confirmation_* and note contradiction if present"]
    N --> O
    O --> P{"Need a visual?"}
    P -- Yes --> Q["Open optional final_snapshot_path"]
    P -- No --> R["Summary/trace/evidence is sufficient"]
```

## Optional Final Evidence Bundle

Curator may persist one compact raw-evidence bundle for manual review of an eligible terminal packet, but this path is debug-only and opt-in.

Enable it with either:

- `curator.final_evidence_debug_enabled: true`
- `career-agent curate-local ... --final-evidence-debug`
- the same `--final-evidence-debug` flag on `benchmark-curator-steps` and `benchmark-curator-search-steps`
- `--final-evidence-confirmation`, which implies `--final-evidence-debug`

Evidence-bundle rules:

- only for terminal outcomes in the no-job / no-relevant / detail-content-missing family
- stored under the profile-scoped `logs/debug/final_evidence/` area
- persists one compact manifest plus one bounded `.html` file and one bounded `.txt` file
- never embeds raw HTML/text bytes into summaries, traces, or benchmark JSON
- summaries, traces, and benchmark rows record only:
  - `final_evidence_persisted`
  - `final_evidence_manifest_path`
  - `final_evidence_html_path`
  - `final_evidence_text_path`
  - `final_evidence_ref_hash`
  - `final_evidence_capture_reason`
  - `final_evidence_url`
  - `final_evidence_title`
  - `final_evidence_log_path`
  - `final_evidence_log_line`
  - `final_evidence_log_ref`

When capture succeeds, Curator also writes a `CURATOR_PROGRESS final_evidence_saved ... evidence_ref=<hash>` line into the normal run log. `final_evidence_log_ref` points at that exact `path:line` location, and `final_evidence_ref_hash` matches the short hash embedded in both the saved filenames and the log line.

## Evidence-Only LLM Confirmation

Curator may also run one final LLM confirmation pass over the saved evidence bundle before accepting a no-job/no-relevant conclusion.

Enable it with either:

- `curator.final_evidence_confirmation_enabled: true`
- `career-agent curate-local ... --final-evidence-confirmation`
- the same `--final-evidence-confirmation` flag on `benchmark-curator-steps` and `benchmark-curator-search-steps`

Confirmation rules:

- only runs for `no_jobs_visible_on_surface`, `no_relevant_listing_candidates`, and `routed_search_exhausted_no_relevant_jobs`
- uses only the captured evidence bundle plus `manual_validation_*` fields already present in metrics
- does not navigate, retry, or inspect hidden state
- records only:
  - `final_evidence_confirmation_attempted`
  - `final_evidence_confirmation_verdict`
  - `final_evidence_confirmation_agrees`
  - `final_evidence_confirmation_contradiction`
  - `final_evidence_confirmation_recommended_action`
  - `final_evidence_confirmation_reason`
  - `final_evidence_confirmation_confidence`
  - `final_evidence_confirmation_log_path`
  - `final_evidence_confirmation_log_line`
  - `final_evidence_confirmation_log_ref`

Whenever confirmation is attempted, Curator writes a `CURATOR_PROGRESS final_evidence_confirmation ...` line into the normal run log, even if the LLM returns invalid output or is unavailable. The recommendation is preserved for operator review only and is not executed in this pass.

Treat `final_evidence_confirmation_contradiction=true` as meaning one of two things:

- the LLM explicitly disagreed with the terminal conclusion
- or it claimed to agree while still recommending non-terminal follow-up work such as another search, click, or retry

## Optional Final Snapshot

Curator may also persist exactly one final viewport snapshot for manual inspection, but this path is intentionally debug-only and opt-in.

Enable it with either:

- `curator.final_snapshot_debug_enabled: true`
- `career-agent curate-local ... --final-snapshot-debug`
- the same `--final-snapshot-debug` flag on `benchmark-curator-steps` and `benchmark-curator-search-steps`

Snapshot rules:

- only one final viewport image per eligible packet
- only for terminal outcomes in the no-job / no-relevant / detail-content-missing family
- stored under the profile-scoped `logs/debug/final_snapshots/` area
- never embedded into summaries, traces, or benchmark JSON
- summaries and traces record only:
  - `final_snapshot_persisted`
  - `final_snapshot_path`
  - `final_snapshot_ref_hash`
  - `final_snapshot_capture_reason`
  - `final_snapshot_url`
  - `final_snapshot_title`
  - `final_snapshot_log_path`
  - `final_snapshot_log_line`
  - `final_snapshot_log_ref`

When capture succeeds, Curator also writes a `CURATOR_PROGRESS final_snapshot_saved ... snapshot_ref=<hash>` line into the normal run log. `final_snapshot_log_ref` points at that exact `path:line` location, and `final_snapshot_ref_hash` matches the short hash embedded in both the filename and the log line.

If capture is unavailable, Curator keeps the packet outcome unchanged and records `final_snapshot_persisted=false` with `final_snapshot_capture_reason=snapshot_capture_unavailable`.

## ATS Browser Fallback Playbook

- **Greenhouse:** wait for `div.opening` or equivalent stable result containers, extract `div.opening` / `tr.job-post`, then do one bounded bottom scroll before generic fallback.
- **Lever:** wait for `div.posting`, target `div.posting` containers and `h5.posting-title`, and treat the board as a one-shot list unless strong pagination evidence appears.
- **Ashby:** wait for job-link visibility or a network-idle-like steady state, then use bounded infinite-scroll / DOM-mutation loops before generic fallback.
- **SmartRecruiters:** wait for stable list items such as `li.opening-job`, extract opening links, and use visible next-page pagination when present.
- **Workday:** wait for `[data-automation-id="jobResultsItem"]`, prefer `a[data-automation-id="jobTitle"]`, `[data-automation-id="location"]`, and `[data-automation-id="postedOn"]`, then use bounded `button[data-automation-id="loadMoreJobs"]` expansion. Normalize short Workday `externalPath` values like `/job/Ningbo/...` into portal-scoped browser detail URLs, strip the duplicated leading `job/` segment before detail API fetches, accept nested `jobPostingInfo.jobDescription` detail payloads, and backfill employer branding from explicit payload fields or route context such as `SanofiCareers` when the hosted Workday URL itself hides the company name. If Workday detail API fetches degrade into browser detail fallback, first wait for `[data-automation-id="jobPostingDescription"]`-style content to hydrate, seed browser extraction with ATS list/detail text when available, run one deterministic detail extraction pass before any planner escalation, attempt deterministic `detail_salvage` from visible structured regions / embedded data / nearby detail text before planner navigation, treat repeated same-target detail navigation as exhausted instead of looping back to the same Workday portal/detail URL, and fail closed on the current Workday detail page if ATS API browser-detail fallback still cannot produce a valid description after that deterministic pass.
- Use state-based waits and bounded recollection. Do not introduce fixed sleeps or unbounded pagination loops.

## Central Config

The v3.16 recovery and routing knobs live in shared config/runtime only and must remain profile-neutral:

- `curator_llm.model` (shared Curator default now `your-local-curator-model`)
- `browser.allow_cross_origin_iframe_access`
- `browser.playwright_mcp_runtime_scope`
- `browser.planner_snapshot_format`
- `browser.planner_snapshot_quality`
- `browser.recent_network_capture_enabled`
- `browser.recent_network_capture_max_events`
- `browser.recent_network_capture_body_chars`
- `scraper.search_provider`
- `scraper.searxng_base_url`
- `scraper.searxng_timeout_seconds`
- `scraper.searxng_max_attempts`
- `scraper.searxng_rate_limit_enabled`
- `scraper.searxng_min_delay_seconds`
- `scraper.searxng_max_delay_seconds`
- `scraper.planner_multimodal_enabled`
- `scraper.discovery_planner_multimodal_enabled`
- `scraper.planner_multimodal_include_previous`
- `scraper.planner_multimodal_max_images`
- `scraper.planner_multimodal_image_max_bytes`

Slug normalization and provider hints are centralized runtime state in the ATS cache. They are never profile-owned and never authoritative on their own.

Profile-specific routing families do not belong in shared config. They are injected from each profile's Section 14 runtime block via:

- `routing_include_phrases`
- `routing_category_regexes`
- `routing_family_queries`

No Truman/EXAMPLE/example-specific board-recovery or token-telemetry settings belong in profile files.

Benchmark and diversity-loop runs should force `browser.playwright_mcp_runtime_scope = per_packet`. The repo default may remain `shared` for manual debugging or lower-overhead local iteration.

## Multimodal Planner Context

- Planner context remains text-first: `snapshot_text`, header/body excerpts, visible controls, and routing evidence still travel on every call.
- When enabled and supported by the configured backend/model, both planners may also attach one current viewport screenshot plus one previous planner-relevant viewport screenshot.
- “Previous” means the last planner state before the most recent planner-driven action or transition. v1 is intentionally capped at a current/previous pair only.
- Gemini and Ollama are the supported multimodal planner backends in this repo. Unsupported backends or unsupported model tags fall back to the existing text-only planner path.
- Raw screenshots are transient in-memory planner inputs. They must not be written to normal run summaries, benchmark artifacts, or repo-tracked output files.

| Field | Meaning |
|---|---|
| `planner_multimodal_attempted` | Multimodal planner context was eligible under config for the main planner |
| `planner_multimodal_used` | The main planner actually sent one or more images |
| `planner_multimodal_backend_supported` | The active backend/model combination was recognized as multimodal-capable |
| `planner_visual_snapshot_count` | Number of images attached to the main planner call |
| `planner_visual_fallback_reason` | Text-only fallback reason such as `disabled_by_config`, `backend_model_unsupported`, or `snapshot_capture_unavailable` |
| `discovery_planner_multimodal_attempted` | Multimodal planner context was eligible under config for the discovery planner |
| `discovery_planner_multimodal_used` | The discovery planner actually sent one or more images |
| `discovery_planner_multimodal_backend_supported` | The discovery planner backend/model was recognized as multimodal-capable |
| `discovery_planner_visual_snapshot_count` | Number of images attached to the discovery planner call |
| `discovery_planner_visual_fallback_reason` | Text-only fallback reason for the discovery planner |

```mermaid
flowchart TD
    A["Planner decision point"] --> B["Build text context"]
    B --> C["Capture current viewport screenshot"]
    C --> D{"Previous planner state exists?"}
    D -- Yes --> E["Attach previous viewport screenshot"]
    D -- No --> F["Current image only"]
    E --> G{"Backend/model supports multimodal?"}
    F --> G
    G -- Yes --> H["Invoke planner with text + images"]
    G -- No --> I["Invoke planner with text only"]
    H --> J["Record multimodal telemetry"]
    I --> J
```

## Repo Workflow

- Run repo-local tests from repo root. The canonical helper is `scripts/run_test_suite.sh`; plain `./.venv-curator/bin/pytest -q` should also work without extra env vars.
- Benchmark commands are observational operator tools, not pass/fail release gates by default.
- Do not commit benchmark outputs, traces, logs, or generated result files into the repo.
- Code changes and documentation changes should land together.
- Follow [docs/versioning.md](/path/to/career-agent/docs/versioning.md) as the canonical repo policy for app version, persisted record provenance version, and document revision version changes.
- Runtime telemetry should use `career_agent.__version__`; persisted artifacts should continue to treat `metadata.curator_version` as a separate provenance contract.
- When PRD/PDR or HLD/HLR docs describe a changed flow, system boundary, or operator decision point, update their diagrams too.
- Runtime changes that affect routing, fallback, planner behavior, recovery, blocking reasons, or debugging should preserve or extend structured telemetry instead of silently changing behavior.

## Effective Pipeline

The actual repo flow is:

- Curator listing triage
- deterministic L0 gate/flag
- strategist evidence/rules pack
- strategist evaluation
- Python ranker guardrails/materialization

Docs should describe those real stages rather than implying first-class `L1`/`L2`/`L3` code stages.

## Internal Curator Component Boundaries

The Curator runtime now uses stable flat compatibility modules over an internal implementation package:

- keep importing the public modules:
  - `career_agent.local_curator`
  - `career_agent.local_curator_runtime`
  - `career_agent.local_curator_discovery`
  - `career_agent.local_curator_routing`
  - `career_agent.local_curator_recovery`
  - `career_agent.local_curator_traces`
- treat `career_agent/local_curator_components/` as an internal extraction target for implementation ownership only
- continue patching Curator tests and hooks through `career_agent.local_curator` unless a task explicitly requires component-level inspection

```mermaid
flowchart TD
    A["career_agent.local_curator"] --> B["Public Curator facades"]
    B --> C["local_curator_runtime.py"]
    B --> D["local_curator_discovery.py"]
    B --> E["local_curator_routing.py"]
    B --> F["local_curator_recovery.py"]
    B --> G["local_curator_traces.py"]
    C --> H["local_curator_components/runtime.py"]
    D --> I["local_curator_components/discovery.py"]
    E --> J["local_curator_components/routing.py"]
    F --> K["local_curator_components/recovery.py"]
    G --> L["local_curator_components/traces.py"]
    A --> M["Stable tests, CLI contracts, traces, and summaries"]
```

## Benchmark Packet-Type Guidance

- `manual_url` benchmarks test the direct single-page capture path only.
- Benchmarks that intend to validate ATS/API or hybrid `career_page` behavior must use a true `career_page` packet, for example via `--manual-packet-type career_page`.
- Benchmark and diversity-loop runs should share one explicit `run_id` so logs, manifests, and summaries do not mix with ad hoc same-date packets.

## Versioned Diversity Loop

- The diversity smoke loop now reads its checked-in version catalog from `career_agent/diversity_loop_versions.py`.
- Use `scripts/run_curator_profile_diversity_loop.sh --list-versions` to inspect the available matrices.
- Use `scripts/run_curator_profile_diversity_loop.sh --version <version_id> --date YYYY-MM-DD` for repeatable single-version runs.
- Use `scripts/run_curator_profile_diversity_loop.sh --all-versions --date YYYY-MM-DD --run-id <root-id>` to sweep the whole catalog while deriving deterministic per-version run ids like `<root-id>--balanced_v1`.
- Checked-in version ids are immutable. If a matrix changes materially, add a new version id instead of mutating an existing one in place.
- Diversity-loop versions remain smoke matrices, not pass/fail network tests.

```mermaid
flowchart TD
    A["run_curator_profile_diversity_loop.sh"] --> B{"--version or --all-versions"}
    B -- "--version balanced_v1" --> C["Load specs for one version from diversity_loop_versions.py"]
    B -- "--all-versions" --> D["Load every checked-in version in registry order"]
    C --> E["Use provided run_id"]
    D --> F["Derive per-version run_id: root--version"]
    E --> G["Run curate-local once per spec"]
    F --> G
    G --> H["Wait for packet_bootstrap_started"]
    H --> I{"Bootstrap seen before timeout?"}
    I -- Yes --> J["Monitor child until exit or wrapper timeout"]
    I -- No --> K["Kill child and record curator_startup_timeout_before_first_packet"]
    J --> J1{"Summary exists but child still alive past grace?"}
    J1 -- Yes --> J2["Record curator_target_timeout_after_bootstrap and preserve packet result"]
    J1 -- No --> L["Write summarize-curator-run per version"]
    K --> L
    J2 --> L
    L --> M["Repeatable logs and summaries per version"]
```

## Run-Scoped Curator Artifacts

Curator run artifacts are profile-scoped and run-scoped:

- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run.log`
- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run.jsonl`
- `data/manifests/<profile_slug>/<DATE>_<RUN_ID>_curator_run_manifest.json`
- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run_summary.json`

When Curator LLM debug capture is explicitly enabled, a separate profile-scoped trace file may also be written:

- `logs/<profile_slug>/<DATE>_curator_llm_debug[_<TRACE_LABEL>].jsonl`

This debug file is opt-in, failure-only, and Curator-only. It stores sanitized prompt/response text plus image metadata, but never raw screenshots or base64 image payloads.

For multi-profile sweeps such as the diversity loop, one aggregate run summary may also be written under `logs/<DATE>_<RUN_ID>_curator_run_summary.json`.

For `--all-versions` diversity sweeps, each version writes its own aggregate summary using the derived per-version run id.

Wrapper-level timeout containment is operator-facing by design:

- `CURATOR_STARTUP_TIMEOUT_SECONDS` controls the per-target wall-clock timeout before first packet bootstrap progress is observed.
- `CURATOR_STARTUP_POLL_INTERVAL_SECONDS` controls how often the wrapper checks the profile-scoped run log for bootstrap progress.
- `CURATOR_TARGET_TIMEOUT_SECONDS` bounds total per-target wall-clock time after bootstrap.
- `CURATOR_POST_SUMMARY_GRACE_SECONDS` bounds how long a child may stay alive after the packet summary already exists.
- when stdout is a TTY, the wrapper now keeps those high-signal progress lines stacked above a sleeping heartbeat cat instead of looking silent during long waits
- each stacked breadcrumb now shows a one-character status marker: `| / - \` for the current live packet step, `Y` for completed breadcrumbs, and `X` for failed/terminated ones
- when the packet summary becomes available, the wrapper adds an inline packet-status breadcrumb before the final per-version health evaluation
- `health/result` remains visible under the cat while the loop runs and updates to the final per-version health verdict at the end of each version
- set `CURATOR_TTY_CAT_ANIMATION=0` to disable the TTY heartbeat view and fall back to plain line-oriented wrapper output
- The wrapper now records `curator_startup_timeout_before_first_packet` as a normal blocked packet outcome so later targets and versions can continue instead of abandoning the whole sweep.
- If a packet summary already exists when the wrapper intervenes, Curator preserves that packet’s blocked/completed outcome and adds wrapper timeout annotations plus aggregate `wrapper_target_timeouts_after_bootstrap` telemetry instead of overwriting the packet result.

## `career_page` Front-Door Recovery Policy

- Immediately after loading a `career_page`, detect blocked/challenge pages before normal DOM discovery.
- If the landing page is blocked:
  - stop normal surface extraction
  - run bounded SearXNG board recovery only
  - if unresolved, stop with a WAF-specific blocked reason
- If the planner later marks a `career_page` blocked:
  - do not finalize immediately
  - run one bounded SearXNG recovery override first
  - finalize blocked only if recovery still fails
- If the page is not blocked but is a landing page or nav-dominant surface:
  - run greedy deterministic front-door routing before generic harvesting
  - prefer ATS-looking links first, then strong board-entry controls such as `view open positions`, then profile-aligned category/disciplines pivots
- Same-surface board-entry controls do not wait for navigation. They must produce explicit DOM mutation within `ANCHOR_SETTLE_TIMEOUT_MS = 3000`:
  - at least `MATERIAL_DOM_MUTATION_THRESHOLD = 3` additional visible `<a>` tags in `main`, or
  - a new visible container matching `[class*="job"]`
- Maintain packet-local `visited_routing_urls` so already-routed URLs or synthetic same-page unlock keys cannot be selected again
- If discovered URLs, current URL, iframe URLs, or hidden hydration/config state reveal ATS targets:
  - Greenhouse / Lever / Ashby / SmartRecruiters pivot to API
  - Workday first attempts the session API path, then falls back to browser recovery with its own micro-WAF guard only when session/API routing fails
- After a successful routed navigation or same-surface unlock:
  - reclassify the new surface as detail-like vs board-like
  - rerun ATS target extraction from the current URL, HTML, and accessible frame URLs
  - rerun ATS API fetch when a newly routed ATS target is found, including the Workday session API path
  - only fall through to routed-surface listing discovery if no ATS/detail path succeeds

## Planner Escalation Policy

- `career_page` detail pages are API/hybrid-first and should not automatically invoke Gemma when deterministic extraction already has a canonical detail URL, complete title/company metadata, and a valid full description.
- Missing location alone is not sufficient reason to escalate unless visible page text exposes recoverable location signals.
- If planner or bounded board recovery lands on a better detail page, the recovered page URL must be persisted as the authoritative `job_url`.
- Reject careers landing or marketing pages that do not expose real detail-page signals even when they contain long text.

## Post-Recovery Discovery Replan

- After zero-candidate board recovery returns Curator to the employer careers hub, routed category targets that resolve to `visited_routing_urls` or `failed_routing_targets` are treated as exhausted.
- If the recovered employer hub has a visible search field, zero visible job cards, and only exhausted profile-matched category actions, Curator skips the discovery planner and deterministically chooses `use_search_field(profile_query)` first.
- If a first post-recovery `click_category_link` action still ends `invalid` with `target_rejected_by_policy`, `known_failed_routing_target`, or `known_visited_routing_target`, Curator records that invalid attempt before replanning.
- That immediate replan runs the bounded preflight and then uses deterministic fallback in this order:
  - `use_search_field`
  - `click_load_more`
  - `click_next_page`
  - `scroll`
  - `stop`
- Curator only returns to the discovery planner after that immediate deterministic replan path, rather than making a second back-to-back LLM call in the same invalid-action cycle.

```mermaid
flowchart TD
    A["Recovered employer careers hub"] --> B["First discovery action"]
    B --> C{"Visible search + no job cards + only exhausted categories?"}
    C -- Yes --> D["Deterministic use_search_field(profile_query)"]
    C -- No --> E{"Invalid exhausted-category action?"}
    E -- No --> F["Normal discovery evaluation"]
    E -- Yes --> G["Record invalid attempt"]
    G --> H["Run bounded preflight"]
    H --> I["Deterministic replan"]
    I --> J{"Search / load more / next / scroll / stop"}
    D --> K["Continue discovery loop"]
    J --> K
    F --> K
```

## `career_page` Routing Policy

- `career_page` packets now use MCP-first preflight by default.
- Escalate from MCP to Browserless only on explicit failure signals:
  - auth/session wall
  - anti-bot / challenge
  - repeated-state or repeated-action navigation failure
  - zero useful listings discovered where a board page is expected
  - browser/runtime failure

## `career_page` Listing Sanitization

- Before opening discovered links as detail pages, reject:
  - fragment-only or same-page anchor links
  - external/social links outside the employer or recognized ATS scope
  - careers taxonomy/category pages such as disciplines, departments, teams, and locations
  - editorial/manifesto careers content such as principles, extraordinary, culture, values, and similar content pages
- After navigation, discovered pages still need real detail-page signals; long text alone is not enough for a valid capture.
- After front-door routing or blocked recovery, recollect from `main`, explicit board/result containers, and near the activated control before falling back to page-wide collection.
- Routed-surface discovery should prefer scoped `main` / list / grid / job-card / search-result collectors before global fallback.
- Discovery/planner click actions must reject privacy/legal/help/footer-like destinations unless the current surface is already validated as detail-like.

## ATS API Normalization and Hybrid Enrichment

- Greenhouse, Lever, and Ashby remain the supported ATS JSON API families.
- API normalization must recover provider-specific nested location/remote fields before validation, especially for Lever and Ashby payloads.
- API-sourced descriptions use source-aware validation thresholds; they are not judged with the same minimum-length/boilerplate rules as full browser DOM captures.
- If an API capture fails only on recoverable quality issues such as `description_too_short` or `missing_recoverable_location`, one browser detail-enrichment attempt may run against the canonical job URL before final rejection.

## Profile-Driven Relevance Prefilter

- After URL sanitization and before detail-page navigation, `career_page` discovery applies a profile-driven title relevance prefilter using the active profile's Section 14 JSON rules from `career_logic.md`.
- If the first discovered batch is exhausted by relevance filtering, `career_page` discovery now continues within the same session using a bounded `10 -> 20 -> 30` candidate budget by default.
- Deterministic continuation and bounded LLM navigation are part of the same discovery loop. The LLM is limited to navigation actions such as category selection, continuation controls, scrolling, and employer-site search-field use.
- “Underperforming” means deterministic discovery on the current page state found no new relevant candidates while the page still exposes category links, continuation controls, or a search field worth interpreting.
- On-site search is for `board_page` and `search_results` surfaces only; it is not the first move on generic landing pages.
- Before a chosen discovery action is judged invalid, run one preflight visibility-refresh cycle of at most `2` steps. Each step clicks a visible reveal-only control such as `see more` / `show more` / `view more` first; otherwise it scrolls `80%` of the viewport height.
- Discovery states are distinct:
  - `preflight`: visibility refresh only; not an action outcome
  - `invalid`: the chosen action could not be executed even after preflight
  - `ineffective`: the action executed but did not materially change the discovery surface
- After `use_search_field`, recollect candidates from filtered result containers first and only use global page-wide collection as a fallback.
- Do not repeat an ineffective employer-site search query in the same packet; once ineffective searches are exhausted, prefer category / next-page / load-more / stop.
- Curator title relevance is listing-card triage only; strategy or company-risk judgments that are not true hard exclusions belong downstream in strategist/ranker logic, not in Curator or L0.
- The supported workflow is:
  - edit Section 14 JSON
  - run `career-agent sync-career-logic --profile <slug>`
  - then run Curator / benchmarks
- The weighted scorer uses these signals:
  - exact `title_include` phrase match: `+10`
  - `title_include` token match: `+3`
  - `seniority_include` match: `+2`, but only when the title already has include support and only once per title
  - unsupported off-family term: `-5`
  - unsupported compound phrases like `product marketing`, `growth marketing`, and `corporate development`: hard skip
- Mode thresholds:
  - `conservative`: keep unless hard-skipped
  - `balanced`: keep when score is `> 0`
  - `strict`: keep when score is `>= 10`
- Benchmark and packet traces now expose per-listing score provenance:
  - `listing_relevance_score`
  - `relevance_reasons`
  - `signal_counts`
- Strategy judgments may remain in `career_logic.md` prose, but only the deterministic Section 14 JSON block feeds the runtime relevance filter.

## SPA / Modal Dedupe

- Candidate dedupe must preserve full URLs including query strings and fragments.
- If multiple cards share the same base URL but expose different visible job-card text, treat them as distinct candidates before scoring and capture.
- If modal/detail interaction later reveals a stronger stable identifier such as requisition ID, upgrade the dedupe identity to that identifier.

## Cross-Origin ATS Iframes

- When the Curator browser runtime needs to inspect ATS/job-board iframes, it may enumerate `page.frames()` and enter ATS-looking frames first.
- For the Curator extraction/browser runtime only, Chromium may be launched with:
  - `--disable-web-security`
  - `--disable-site-isolation-trials`
- This is scoped to Curator extraction and is not a general browser setting for unrelated tooling.

## Search Packet Policy (LinkedIn and Indeed)

`linkedin_query` and `indeed_query` packets are **Browserless-only**. MCP fallback is suppressed for these packet types via `search_packet_browserless_only`.

**Why:** MCP cannot replicate the authenticated Browserless session state. Falling back to MCP for search packets lands on auth walls and wastes planner steps without recovering any data.

This is recorded in packet metrics as:
```
browser_backend_fallback_skipped_reason = "search_packet_browserless_only"
```

## Browserless Session-Collapse Recovery

When the cached Browserless runtime fails mid-run with a context-closed error (e.g. `BrowserContext.new_page: Target page, context or browser has been closed`), the executor:

1. Evicts the cached runtime and closes it
2. Inserts a **fresh Browserless retry** before any other fallback attempt
3. Logs `browserless_cached_runtime_evicted refresh_retry_inserted`
4. On the refresh attempt, logs `browserless_refresh_retry_started attempt=N`
5. On success: `browserless_refresh_retry_succeeded`
6. On failure: `browserless_refresh_retry_failed reason=...`

If the fresh runtime also fails, the packet is blocked with the underlying error reason. MCP fallback is still suppressed for search packets even after a refresh failure.

## Fallback Policy (Non-Search Packets)

- `manual_url` packets still use the direct-detail routing policy: likely detail URLs stay on MCP first, with Browserless fallback on browser/runtime failure.
- `career_page` packets now start with MCP preflight by default.
- When MCP preflight cannot produce a valid detail capture or useful listing set, Browserless becomes the escalation runtime for discovery.
- Playwright MCP runtime scope may be `shared` or `per_packet`; benchmark/diversity runs should use `per_packet`.
- Contention-class failures such as `Browser is already in use`, poisoned MCP error pages, or MCP stage timeouts may:
  - trigger one immediate MCP reboot/retry for the current packet
  - start a short MCP cooldown for the next `2` packets
  - promote Browserless early instead of consuming the full fallback ladder
- `mcp_fallback_enabled` / `browserless_fallback_enabled` config flags still apply.
- Maximum fallback attempts remain `max_backend_fallback_attempts` (default 2).

## Active-Run Lock

- Browser-backed Curator commands are profile-scoped and protected by an active-run lock at `data/manifests/<profile_slug>/curator_active.lock.json`.
- `prepare-curator-run` does not take the lock, but it may warn when another live Curator already owns that profile.
- `curate-local`, `benchmark-curator-steps`, `benchmark-curator-search-steps`, and `run --curator-mode local` take the lock and fail fast with `curator_run_in_progress` when a live owner exists.
- Stale locks are replaced automatically when the recorded PID is no longer alive.
- `--force-run-lock-bypass` exists for deliberate operator recovery only and should not be used as the normal benchmark path.

## New Metric Fields

| Field | Description |
|---|---|
| `browser_backend_fallback_skipped_reason` | Set when MCP fallback was intentionally suppressed (e.g. `search_packet_browserless_only`) |
| `packet_sanitization_notes` | Set on `career_page` packets when the source URL had markdown artifacts stripped |
| `planner_attempted` | `true` when the planner path was entered, even if no usable decision was produced |
| `planner_failure_reason` | Specific failure label such as `planner_unavailable`, `planner_backend_error`, `planner_invalid_json`, `planner_invalid_schema`, `planner_invalid_action`, or `planner_no_decision` |
| `llm_debug_capture_enabled` | `true` when the active Curator runtime has opt-in LLM failure capture enabled via config or `--llm-debug-capture` |
| `llm_debug_capture_path` | Profile-scoped debug JSONL path when LLM failure capture is enabled for the run |
| `llm_debug_capture_recorded` | `true` when at least one Curator LLM failure row was written to the dedicated debug JSONL file |
| `llm_usage_available` | `true` only when the configured backend exposes exact token counts for that planner/recovery call |
| `llm_usage_source` | Native usage source label such as `ollama_native`, `anthropic_native`, `gemini_native`, `openai_native`, or `unavailable` |
| `active_curator_lock` | `true` when preflight detects that another live browser-backed Curator run already owns the same profile |
| `active_curator_pid` / `active_curator_command` | Diagnostics for the live lock owner when concurrency blocks a run |
| `listing_urls_filtered` | Number of discovered URLs rejected before navigation because they do not look like job-detail candidates |
| `listing_filter_reason_counts` | Per-reason counts for discovery filtering such as `fragment_link`, `external_non_employer_link`, `career_taxonomy_page`, `marketing_editorial_page`, and `missing_detail_signals` |
| `listing_discovery_rounds` | How many bounded discovery rounds the packet used |
| `listing_candidate_budget_initial` | Initial candidate budget for the packet, usually `10` |
| `listing_candidate_budget_final` | Final candidate budget reached before stop |
| `listing_urls_discovered_total` | Total accepted candidate URLs discovered across all rounds |
| `listing_urls_seen_total` | Total unique listing URLs scanned across all rounds before sanitization/relevance decisions |
| `listing_discovery_expanded` | Whether discovery expanded beyond the initial batch |
| `listing_discovery_stop_reason` | Why discovery stopped: typically `relevant_candidates_found`, `budget_exhausted`, or `source_exhausted` |
| `discovery_preflight_cycles` / `discovery_preflight_steps` | How many low-cost preflight refresh cycles/steps were used before action invalidation |
| `discovery_preflight_replanned` | Whether preflight exposed enough new surface area to change the next chosen action |
| `discovery_preflight_reveal_clicks` / `discovery_preflight_scrolls` | How preflight steps were spent: reveal-only clicks vs 80%-viewport scrolls |
| `discovery_planner_attempted` | Whether bounded LLM navigation was considered for the packet |
| `discovery_planner_invoked` | Whether the LLM discovery navigator was actually called |
| `discovery_planner_steps` | Total bounded discovery actions executed during extended discovery |
| `discovery_planner_actions` | Ordered list of bounded discovery actions chosen |
| `discovery_actions_attempted` / `discovery_actions_effective` / `discovery_actions_ineffective` / `discovery_actions_invalid` | Outcome counters for bounded discovery actions |
| `discovery_action_outcome` | Outcome of the most recent bounded discovery action |
| `discovery_surface_changed` | Whether the most recent bounded discovery action materially changed the discovery surface |
| `discovery_candidate_title_overlap` | Overlap ratio between pre-action and post-action candidate-title samples |
| `discovery_search_submission_method` | How an employer-site search was submitted (`button`, `form`, `enter`) |
| `discovery_search_queries` | Ordered list of bounded employer-site search queries used during discovery |
| `discovery_last_search_query` | The actual most recent employer-site search query submitted by discovery |
| `failed_discovery_actions` | Packet-local normalized discovery actions that already failed or made no material change, so they are not retried indefinitely |
| `discovery_decision_overridden` / `discovery_override_reason` | Whether executor guardrails overrode a repeated failed planner decision, and the reason for the override |
| `discovery_replan_attempted` / `discovery_replan_trigger_reason` / `discovery_replan_planner_bypassed` / `discovery_replan_selected_action` | Whether post-recovery invalid-action replanning ran, what triggered it, whether the immediate second planner call was bypassed, and which deterministic fallback action Curator chose next |
| `discovery_recovery_shortcut_used` / `discovery_recovery_shortcut_reason` / `discovery_recovery_shortcut_action` | Whether Curator skipped the discovery planner on a recovered employer hub because search was obviously the best next action, why that shortcut applied, and which deterministic action it chose |
| `wrapper_target_timeouts_after_bootstrap` | Aggregate count of diversity-loop targets whose packet summary existed but whose child `curate-local` process still had to be timed out by the wrapper |
| `board_recovery_used` / `board_recovery_attempts` / `board_recovery_queries` / `board_recovery_success` | Whether bounded SearXNG board recovery ran, how many attempts/queries it used, and whether it resolved a usable board target |
| `board_recovery_candidate_count` / `board_recovery_target_accepted` / `board_recovery_target_rejected_reason` / `board_recovery_target_kind` | How many candidate URLs board recovery evaluated, whether the selected target passed trust checks, why a candidate was rejected, and whether the chosen/rejected surface looked like a board, detail page, apply-only flow, candidate portal, or maintenance page |
| `detail_surface_provider` / `detail_fallback_mode` / `detail_fallback_guard_triggered` / `detail_fallback_terminal_reason` | Which ATS/provider detail surface was being salvaged, whether browser detail fallback was active, whether the runtime blocked a planner rediscovery loop, and the terminal reason recorded for that block |
| `detail_salvage_attempted` / `detail_salvage_used` / `detail_salvage_source` | Whether deterministic Workday detail salvage ran before planner navigation, whether it succeeded, and whether the winning source was a visible structured region, embedded data, or nearby detail text |
| `detail_navigation_targets_exhausted` | Packet-local list of Workday detail/navigation targets that were exhausted and suppressed instead of allowing repeated same-target planner loops |
| `provider_unavailable_detected` / `provider_unavailable_reason` / `provider_unavailable_url` | Whether Curator identified an explicit outage/maintenance page, why it classified the provider as unavailable, and which URL triggered the outage classification |
| `routing_target_selected` / `routing_target_kind` / `routing_same_surface_unlock` | Which front-door target was chosen, what kind of route it was, and whether it succeeded without full navigation |
| `routing_scope_override_applied` / `routing_score_reasons` | Whether the selected route depended on brand-matched employer-scope aliasing, and the per-candidate front-door scoring reasons captured for routing explainability |
| `routing_handoff_result` / `routing_surface_changed` | Whether a routed board-entry action became a same-surface unlock, a real navigation handoff, or a failed route, and whether the effective discovery surface materially changed |
| `routing_post_navigation_url` / `routing_post_navigation_title` / `routing_selected_candidate_reasons` | Post-route URL/title capture for successful handoff debugging, plus the convenience list of reasons for the winning routed target |
| `routing_origin_url` / `routed_surface_restore_before_planner` / `routed_surface_restore_before_planner_reason` / `routed_surface_restore_before_planner_url` | The original employer surface captured before front-door routing, whether Curator restored that surface before planner handoff, why the routed page was classified as a non-job detour, and which URL was restored |
| `effective_surface_mode` / `effective_surface_frame_count` / `routed_surface_preflight_action` | Whether routed discovery operated on the top document, same-origin framed surface, or shadow-rich surface; how many same-origin frames contributed; and whether a bounded routed-surface preflight activation fired |
| `frontend_provider` / `frontend_provider_match_stage` / `frontend_provider_strategy` | Which frontend-provider family was recognized, whether it came from URL/HTML/network/discovered-frame evidence, and which provider-aware runtime strategy Curator selected |
| `routing_loop_prevented_count` / `visited_routing_urls` | How many candidate routes were suppressed by packet-local route memory, and which routing targets were recorded as visited |
| `failed_routing_targets` | Packet-local front-door routing targets that were attempted but failed, including same-surface noops that should not be retried in the same packet |
| `blocked_recovery_trigger` / `blocked_recovery_selected_url` / `recovery_override_applied` | Whether blocked recovery came from early WAF or planner-blocked flow, what target it selected, and whether final blocked persistence was overridden |
| `listing_urls_skipped_relevance` | Number of discovered listing candidates skipped by the profile-driven title relevance prefilter before detail capture |
| `listing_relevance_reason_counts` | Per-reason counts for profile relevance skips such as `title_excluded_by_profile`, `listing_domain_excluded_by_profile`, `title_missing_profile_include`, and `title_missing_profile_seniority` |
| `ats_api_hybrid_attempted` / `ats_api_hybrid_succeeded` / `ats_api_hybrid_failed` / `ats_api_hybrid_salvaged_captures` | Whether recoverable ATS API captures triggered browser detail enrichment, and how often that salvage path succeeded |
| `mcp_contention_retry_attempted` / `mcp_contention_retry_count` | Whether an MCP contention-class failure triggered an immediate reboot/retry, and how many such retries were used |
| `mcp_cooldown_started` / `mcp_cooldown_bypassed_primary` | Whether MCP entered short cooldown after contention, and whether a later packet skipped MCP primary because of that cooldown |
| `browserless_promoted_early` | Whether Browserless was promoted immediately after an MCP contention-class failure instead of waiting for the normal fallback ladder |
| `listing_collection_mode_last` | Which collector mode most recently produced the listing candidate set, such as scoped routed-surface collection vs global fallback |
| `discovery_last_invalid_reason` | The most recent executor-side invalidation reason for a bounded discovery action, including disallowed privacy/legal/help/footer targets |
| `career_page_early_planner_reason` | Why browser discovery escalated early, including family-specific values such as `peoplesoft_hcm_underperforming_after_zero_candidate_recovery` |
| `company_risk_registry` | Downstream strategist rules-pack field carrying profile `flagged_companies` data after company-risk judgment was removed from L0 |
| `llm_usage_estimated` | `true` when token counts were locally estimated rather than supplied natively by the backend |

## Telemetry Coverage

- Token telemetry is exact-or-estimated across curator backends.
- Native usage should be surfaced for Anthropic, Gemini, OpenAI-compatible, and Claude CLI JSON output when those backends expose prompt/completion counts.
- When native usage is unavailable, Curator may estimate locally and must mark the estimate explicitly via `llm_usage_source` and `llm_usage_estimated`.
- Benchmark and packet-trace reporting must expose native vs estimated vs unavailable provenance rather than treating unavailable usage as zero-cost planner work.

## New Blocked Reasons

| Reason | Cause |
|---|---|
| `curator_startup_timeout_before_first_packet` | Diversity-loop wrapper killed a child `curate-local` process because no bootstrap progress was observed before the configured startup timeout |
| `curator_target_timeout_after_bootstrap` | Diversity-loop wrapper terminated a child after packet bootstrap because the process stayed alive past the configured total timeout or post-summary grace window |
| `search_packet_browserless_only` | Fallback skipped for search packets (logged as skipped, not as a block) |
| `source_temporarily_unavailable` | Curator landed on an explicit provider outage or maintenance surface, such as Workday maintenance mode, so normal browser discovery was skipped |
| `ats_detail_fallback_loop_blocked` | ATS detail browser fallback tried to rediscover the board/home surface instead of completing extraction on the active detail page |
| `browserless_session_lost` / `browserless_runtime_closed` | Browserless runtime closed; refresh retry also failed |
| `indeed_ads_only_bot_blocked` | All available Indeed links were `pagead/clk` and tripped bot detection |
| `listing_board_url` | Deterministic failure — landed on a listing board page instead of a JD detail |
