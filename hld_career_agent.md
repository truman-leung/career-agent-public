# High-Level Architecture: Career Agent v2

> **Status:** Active target architecture
> **Version:** 0.1.4
> **Purpose:** Single architectural source of truth for the dual-mode Career Agent
> **Author:** Truman Leung
> **Contact:** truman.leung@gmail.com
> **Drafting Note:** This document was prepared with AI-assisted drafting support and then reviewed, revised, and approved by Project Author. The architecture, tradeoffs, and acceptance criteria remain human-owned.

> **Updated in v0.1.4:** Strategist internals now have explicit module boundaries behind a stable facade:
> - `career_agent.strategist_service` remains the supported public import surface for callers, CLI commands, and tests
> - `career_agent.strategist_preparation`, `career_agent.strategist_queue`, `career_agent.strategist_materialization`, and `career_agent.strategist_execution` split preparation, manual lifecycle, materialization, and automated execution responsibilities
> - shared queue-state and staging helpers live under `career_agent.strategist_queue_store` so the queue lifecycle module stays focused without changing runtime behavior
> - the active one-job-at-a-time strategist contract and explicit legacy whole-batch manual-import adapter remain unchanged
>
> **Updated in v0.1.3:** Strategist contract boundaries are now explicit:
> - the active strategist runtime is one canonical job per LLM call, with Python supplying the exact single-record response template
> - prompt-reference text included in the live system prompt is limited to policy guidance; the per-job response schema remains Python-owned
> - legacy whole-batch `strategist_response_v2` inputs are accepted only through explicit `validate-strategist-output` manual-import compatibility, not through the active runtime path
> - required evaluator fields must validate before ranker materialization rather than being silently backfilled downstream
>
> **Updated in v0.1.2:** Transitional-script boundaries are now explicit:
> - `scripts/process_staged_jobs.py` and `scripts/migrate_to_hld.py` are legacy manual-recovery tools that can mutate shared persisted state
> - those scripts are retained for compatibility and recovery only, not as supported day-to-day runtime entrypoints
> - the supported Curator architecture remains centered on `career_agent.cli` and the maintained runtime modules behind it
>
> **Updated in v0.1.1:** The Curator runtime now has explicit internal module boundaries behind a stable façade import path:
> - `career_agent.local_curator` remains the supported public import surface for callers and tests
> - sibling `local_curator_*` modules split models, helpers, traces, routing, recovery, discovery, and runtime orchestration without changing Curator behavior
> - module dependencies stay directional so pure helpers/models remain reusable and runtime wiring remains centralized in the façade
>
> **Updated in v0.1.0:** Unified routing and board recovery are now explicit architecture concerns:
> - front-door board-entry routing must preserve stable action identity for duplicate-label SPA controls so deterministic loop tracking remains accurate on modern employer sites
> - post-route board recovery must use staged ATS-aware search with title/snippet evidence, deterministic hard rejects, and a fail-closed LLM judge for ambiguous recovery candidates
> - when recovery trust is low, the architecture prefers the current/original employer surface and planner handoff over weak third-party ATS jumps
> - traces must preserve both routed-surface restore-before-planner telemetry and snippet-aware board-recovery LLM telemetry
>
> **Updated in v3.30:** Operational-readiness hardening is now an explicit architecture concern:
> - PeopleSoft routed-provider mode must only activate on strong portal/frame/action evidence so generic routed pages do not inherit provider-specific logic accidentally
> - auth/sign-in blocking must require a real auth wall rather than incidental public-page copy
> - ambiguous routed surfaces should prefer early discovery-planner escalation over repeated blind deterministic recovery
> - Workday-style detail fallback may enter a constrained detail-only planner mode, including shadow-root inspection, without permitting navigation back to board/home/search
>
> **Updated in v3.28:** Operational-readiness hardening is now an explicit architecture concern:
> - Workday ATS detail fallback must remain detail-only, wait for hydrated description content, and reuse ATS list/detail payload text as browser extraction seeds when available
> - PeopleSoft / Oracle HCM routed portals must prioritize the effective candidate-experience iframe, recover action-based job controls, and accept iframe-emitted detail links before generic routed-surface fallback
> - generic routed zero-yield search surfaces must escalate after one bounded recovery cycle plus one additional ineffective or invalid follow-up action
> - trusted board recovery and explicit provider-unavailable classification remain mandatory
> - the smaller WSIB / Veeva / Sanofi / Okta / Shopify / Ashby validation matrix is now the preferred acceptance check for these edge paths
>
> **Updated in v3.26:** PeopleSoft / Oracle HCM routed portals are now an explicit architecture concern:
> - `PSHREXTP/start.html` and `HRS_HRAM.HRS_CE.GBL`-style surfaces form a reusable provider family, not a WSIB-only edge case
> - this provider family is browser-first and iframe-aware; the architecture must prefer same-origin effective-surface extraction and one bounded `Search Jobs` activation before generic fallback
> - if the provider-specific activation still yields zero candidates, routed-surface recovery gets one bounded family-specific attempt and then escalates to the discovery planner
> - packet/run traces must preserve provider family, provider strategy, provider-specific preflight/recovery, and family-specific early-escalation telemetry
>
> **Updated in v3.25:** Provider-aware ATS detection and early API pivots are now explicit architecture concerns:
> - the Curator detection stack must unify direct ATS routing, ATS cache hints, frontend-provider fingerprints, static ATS leaks, bounded Browserless network evidence, post-route ATS recovery, direct job-link ATS evidence, and first accepted listing-candidate recovery
> - slug normalization belongs in centralized ATS cache persistence and remains advisory only; live evidence always overrides cached provider/ATS/slug hints
> - direct ATS API/session pivot is the preferred success path whenever ATS plus slug are high-confidence, including from direct detail links when a list/session route can be reconstructed safely
> - routed vanity/provider-heavy `career_page` surfaces must escalate to the discovery planner after one zero-candidate recovery cycle plus one ineffective or invalid follow-up action when no usable pivot was found
> - packet/run traces must expose frontend-provider, slug, direct-api-pivot, direct-job-link-pivot, bounded network-detection, and early-planner-escalation telemetry
>
> **Updated in v3.23:** Repo-wide versioning methodology is now an explicit architecture concern:
> - [docs/versioning.md](/path/to/career-agent/docs/versioning.md) is the canonical policy for app version, persisted-record provenance version, and document revision version changes
> - package-level `app_version` remains the operational/runtime source of truth for logs and traces
> - persisted-record `metadata.curator_version` remains a separate compatibility/provenance contract and must not be collapsed into the runtime version
>
> **Updated in v3.22:** App-version telemetry is now an explicit architecture concern:
> - package-level `app_version` must appear in live Curator progress logs, packet traces, Gemma traces, and local Curator run payloads
> - `app_version` is distinct from persisted job-record `metadata.curator_version`; operational telemetry and record provenance must keep those version concepts separate
>
> **Updated in v3.21:** Vanity ATS recovery is now an explicit architecture concern:
> - vanity ATS resolution must follow one ordered ladder: direct URL, centralized ATS hint cache, bounded probe, post-route recovery, first accepted listing candidate, then original browser curation fallback
> - ATS hint cache ownership is centralized shared runtime persistence, never profile files, and cached mappings are advisory only because employers can change ATS vendors
> - fresh route/probe evidence must override cached ATS mappings, and cache-backed ATS fetch misses must fall through to live probe/browser behavior
> - packet and Gemma traces must preserve cache-hit, cache-conflict, cache-refresh, and first-listing ATS pivot telemetry
>
> **Updated in v3.20:** Multimodal planner context is now an explicit architecture concern:
> - both Curator planner paths may attach bounded current/previous viewport screenshots in addition to the existing structured text context
> - multimodal support is backend/model-gated and must fall back to text-only planning without changing planner response contracts
> - multimodal planner config belongs in shared runtime config, not profile files
> - raw screenshots are transient in-memory planner inputs and must not become normal run artifacts
> - packet and Gemma traces must expose multimodal attempted/used/support/fallback telemetry for both planners
>
> **Updated in v3.19:** ATS routing is now a centralized architecture concern:
> - Curator ATS interception must route through one classifier contract: `URL match -> lightweight probe -> api / workday_session_api / browser`
> - Workday board/search surfaces are no longer browser-only by default; they must attempt a two-step session bootstrap plus `/wday/cxs/{tenant}/{portal}/jobs` API fetch before browser fallback
> - ATS API captures must persist compact per-job API-response snapshots inside normal job artifacts for later recuration/debugging; full-board payload dumps are forbidden
> - browser fallback heuristics are ATS-family-specific and bounded: Workday uses `data-automation-id` selectors and bounded Load More expansion, while Greenhouse/Lever/Ashby/SmartRecruiters use stable result-container waits/selectors before generic fallback
> - packet/Gemma traces must preserve router-stage, Workday session/bootstrap, and API-snapshot persistence telemetry
>
> **Updated in v3.18:** Curator planner-call telemetry now also requires:
> - per-planner-call LLM snapshots must include sanitized runtime settings alongside usage, including backend, model, timeout, max output tokens, temperature, and other non-secret runtime knobs when configured
> - any base URL surfaced in telemetry must be sanitized to origin-only form; secrets and full credentialed endpoints must never be written to traces
>
> **Updated in v3.17:** Curator LLM observability now also requires:
> - packet and Gemma traces must preserve true per-planner-call LLM usage snapshots, not only packet-level token aggregates
> - both discovery-planner and full-page planner paths must record per-call prompt tokens, output tokens, usage availability/source, and provider timing fields when the backend exposes them
> - planner traces must distinguish aggregate packet usage from per-call usage so maintainers can debug whether one expensive planner step or many cheap steps drove token cost
> - per-call LLM telemetry belongs in packet/Gemma traces, not in run-summary artifacts
>
> **Updated in v3.16:** Curator run isolation, routed-surface recovery, and MCP/API hardening are now explicit architecture requirements:
> - Curator helper artifacts are keyed by shared `run_id`; `curate-local`, `prepare-curator-run`, `finalize-curator-run`, and `summarize-curator-run` must preserve that run identity end to end
> - successful routed handoffs must reclassify the new surface and rerun ATS/detail recovery before generic listing fallback begins
> - routed-surface discovery must prefer scoped collectors, reject privacy/legal/help/footer-like click targets, and persist invalid-reason telemetry
> - Playwright MCP runtime scope is configurable as `shared` or `per_packet`; benchmark-style sweeps default to `per_packet` and may use one contention retry followed by short MCP cooldown with early Browserless promotion
> - ATS API normalization must recover provider-specific location/remote fields, and recoverable API failures may use browser detail enrichment with source-aware validation thresholds
> - packet and benchmark traces must expose MCP contention/cooldown signals, last listing collection mode, last invalid discovery reason, and run-scoped summary artifacts
>
> **Updated in v3.15:** Routed portal handoff and discovery-memory enforcement are now explicit architecture requirements:
> - same-origin frames / iframes and open shadow roots are part of the effective routed discovery surface
> - routed splash/search-home portals may run one bounded preflight activation before planner fallback
> - effective-surface telemetry persists with the routed-handoff fields
>
> **Updated in v3.12:** Deterministic front-door routing is now an explicit architecture requirement:
> - profile-specific routing families must come from Section 14 runtime inputs such as `routing_include_phrases`, `routing_category_regexes`, and `routing_family_queries`, not from hardcoded engine literals
> - front-door routing must greedily score all visible route candidates before acting
> - same-surface board-entry actions must use explicit guardrails: `MATERIAL_DOM_MUTATION_THRESHOLD = 3` and `ANCHOR_SETTLE_TIMEOUT_MS = 3000`
> - packet-local `visited_routing_urls` memory must prevent routing self-loops
> - planner-blocked `career_page` packets must enter one bounded blocked-recovery override before final blocked persistence
> - successful routed or recovered surfaces must be recollected in a scoped way before any global fallback
>
> **Updated in v3.11:** Front-door recovery and token accounting are now explicit architecture requirements:
> - `career_page` packets must run WAF/challenge interception before normal DOM discovery and stop early on blocked landing pages
> - blocked landing pages may attempt bounded alternate-board recovery directly through central SearXNG configuration only
> - recovery and telemetry configuration belongs in shared repo config under `browser:` / `scraper:` and must remain profile-neutral
> - landing-page-to-board routing is deterministic and must prefer high-intent board-entry controls or ATS-looking links before generic harvesting
> - ATS detection may pivot from discovered links, current URL, iframe URLs, and hidden hydration/config state
> - candidate dedupe identities must remain safe for SPA/modal job boards and preserve query/fragment detail
> - cross-origin ATS iframe extraction may use dedicated Curator browser flags scoped to the extraction runtime
> - structural detail validation now requires either a strong job signal or a stable detail-identity combination; job-section headers are supporting evidence only
> - token telemetry is exact-or-estimated across supported backends, with provenance preserved
>
> **Updated in v3.10:** Discovery-surface validation is now an explicit architecture requirement:
> - bounded discovery actions must prove they materially changed the discovery surface before they count as effective
> - a low-cost preflight visibility refresh of up to `2` steps runs before an action is judged invalid
> - each preflight step first tries a visible reveal-only control and otherwise scrolls `80%` of the viewport height
> - `preflight`, `invalid`, and `ineffective` are separate architectural states, not interchangeable failure labels
> - employer-site search recollection must prefer the filtered result surface before falling back to global link harvesting
>
> **Updated in v3.9:** Extended career-page discovery is now an explicit architecture requirement:
> - `career_page` packets must not treat the first discovered batch as the entire discovery budget
> - discovery must continue within the same packet/session using bounded `10 -> 20 -> 30` expansion by default
> - deterministic continuation and bounded LLM navigation are part of the same discovery loop; the LLM remains navigation-only and must not take over role-fit judgment
> - “underperforming” means deterministic discovery on the current page state found no new relevant candidates while the page still exposes category/search/continuation affordances
> - packet traces must expose discovery rounds, discovery budgets, stop reasons, and discovery planner actions
>
> **Updated in v3.8:** Final boundary hardening is now an explicit architecture requirement:
> - the effective pipeline is Curator listing triage -> deterministic L0 gate/flag -> strategist evidence/rules pack -> strategist evaluation -> Python ranker guardrails/materialization
> - L0 seniority remains profile-neutral and deterministic; it must not carry PM-specific fallback logic or strategist-style judgment
> - token telemetry remains exact-or-estimated, with native usage surfaced for Anthropic, Gemini, OpenAI-compatible, and Claude CLI JSON output when available
>
> **Updated in v3.7:** Curator/L0 stage boundaries and scorer calibration are now explicit architecture requirements:
> - Curator title relevance remains a listing-card triage layer only and must not absorb strategist-style opportunity-cost or company-risk judgment
> - seniority contributes only when include support already exists, the seniority bonus does not stack, `balanced` requires a strictly positive score, and unsupported operations/social/infra drift terms carry `-5` penalties
> - unsupported compound phrases such as `product marketing`, `growth marketing`, and `corporate development` hard-skip when the active profile does not support them
> - `flagged_companies` is no longer an L0 decision and must instead travel downstream as strategist company-risk context
>
> **Updated in v3.6:** Deterministic weighted relevance scoring is now an explicit architecture requirement:
> - `career_page` listing-title relevance is computed with a deterministic weighted scorer rather than a token-overlap heuristic
> - exact include phrases score `+10`, include tokens score `+3`, seniority scores `+2`, and unsupported off-family terms score `-5`
> - mode thresholds are explicit and auditable: `conservative` keeps everything except hard excludes, `balanced` keeps only strictly positive titles, and `strict` requires a score of at least `10`
> - benchmark and packet traces must expose numeric relevance score, reasons, and signal counts for each listing decision
>
> **Updated in v3.5:** Profile-driven Curator relevance and `career_logic.md` governance are now explicit architecture requirements:
> - Section 14 (`## 14. Machine-Parseable L0 Rules`) in each profile's `career_logic.md` is the authoritative deterministic runtime contract for profile-aware Curator relevance filtering
> - `career_page` discovery applies a deterministic relevance prefilter before opening detail pages
> - `career-agent sync-career-logic --profile <slug>` is the supported mechanism for syncing managed title sections from Section 14 JSON
> - strategy judgments may remain in `career_logic.md` prose, but they must stay out of L0-only runtime fields
>
> **Updated in v3.4:** Curator listing sanitization is now an explicit architecture requirement:
> - `career_page` discovery must filter non-job links such as fragments, social/external links, taxonomy/category pages, and editorial careers content before capture
> - discovered pages require detail-page signals stronger than “long text exists”
> - benchmark and packet traces must expose listing-filter counts and rejection reasons
>
> **Updated in v3.3:** Curator concurrency safety is now an explicit architecture requirement:
> - browser-backed Curator execution is profile-scoped and protected by an active-run lock under `data/manifests/<profile_slug>/curator_active.lock.json`
> - `prepare-curator-run` may warn when a conflicting live run exists, but browser-backed execution must fail fast with `curator_run_in_progress`
> - stale locks are replaced automatically when the recorded PID is no longer alive
> - emergency bypass exists for operator recovery, but safe default behavior is single active browser-backed run per profile
>
> **Updated in v3.2:** Curator benchmark correctness and browser-routing semantics are now also explicit architecture requirements:
> - manual one-off benchmarks must be able to exercise true `career_page` packets rather than silently falling back to `manual_url`
> - planner telemetry must distinguish planner-path entry, successful LLM invocation, and specific failure reasons
> - deterministic capture must reject careers landing or marketing pages that lack real detail-page signals
> - `career_page` packets use MCP-first preflight, with Browserless escalation only on explicit failure signals
>
> **Updated in v3.1:** Curator planner gating and telemetry semantics are now explicit architecture requirements:
> - `career_page` detail pages are API/hybrid-first and do not automatically invoke Gemma when deterministic extraction already has a canonical detail URL, complete title/company metadata, and a valid full description
> - missing location alone does not justify planner escalation unless visible page text exposes recoverable location signals
> - when planner or bounded board recovery reaches a better detail page, the recovered page URL must be persisted as the authoritative `job_url`
> - token telemetry is exact-or-estimated across backends, and benchmark summaries must expose native vs estimated vs unavailable provenance instead of treating unknown usage as zero-cost
>
> **Updated in v3.0:** Tiered portal extraction — API-first + hybrid Browserless/MCP fallback:
> - `career_page` packets now dispatch through a three-tier extraction strategy, controlled by two new `browser` config flags
> - **Tier 1 — ATS JSON API (Greenhouse, Lever, Ashby):** direct HTTP fetch to each platform's public board API (`boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com`); no browser required; slug inferred from the packet's `target_url`. Enabled via `ats_api_extraction_enabled: true`.
> - **Tier 2 — Hybrid Browserless + MCP:** Browserless navigates the portal and collects individual job URLs; Playwright MCP then extracts each detail page. Per-URL MCP failures fall back to Browserless silently. Enabled via `career_page_hybrid_extraction: true`.
> - **Tier 3 — Browserless only (existing):** unchanged fallback when both flags are off or the API is unavailable.
> - New metrics: `ats_api_extraction_used` and `career_page_hybrid_extraction_used` are emitted per packet so benchmark traces can distinguish extraction paths.
> - LinkedIn/Indeed aggregator flow is unchanged.
>
## ATS Router Flow

```mermaid
flowchart TD
    A["Target URL"] --> B{"Direct ATS URL match?"}
    B -- Yes --> C["Central ATS router result"]
    B -- No --> C1["Central ATS hint cache lookup"]
    C1 --> D["Frontend-provider fingerprint scan"]
    D --> D1{"PeopleSoft / Oracle HCM portal family?"}
    D1 -- Yes --> D2["Provider-aware iframe browser strategy"]
    D1 -- No --> E["Static ATS leak + slug extraction"]
    D2 --> O
    E --> F{"Resolved ATS + reconstructable slug?"}
    F -- Yes --> G["Try direct ATS API/session pivot"]
    G --> H{"Pivot succeeded?"}
    H -- Yes --> C
    H -- No --> I["Browser-led routing/discovery"]
    F -- No --> J{"Provider suggests native frontend?"}
    J -- Yes --> K["Bounded Browserless network observation"]
    K --> L{"Network reveals ATS or slug?"}
    L -- Yes --> G
    L -- No --> I
    J -- No --> I
    I --> U0{"Provider unavailable / maintenance page?"}
    U0 -- Yes --> U1["Block as source_temporarily_unavailable"]
    U0 -- No --> M{"Post-route ATS target recovered?"}
    M -- Yes --> G
    M -- No --> N{"Direct job link reveals ATS + list/session route?"}
    N -- Yes --> G
    N -- No --> O{"Zero-candidate routed surface after one recovery pass?"}
    O -- Yes --> P["Escalate to discovery planner"]
    O -- No --> Q{"First accepted listing candidate reveals ATS?"}
    P --> Q
    Q -- Yes --> G
    Q -- No --> R["Original browser curation fallback"]
    C --> S{"Strategy"}
    S -- "api" --> T["Greenhouse / Lever / Ashby / SmartRecruiters API"]
    S -- "workday_session_api" --> U["Workday frontend bootstrap GET + jobs POST"]
    S -- "browser" --> R
    T --> V["Normalize job rows"]
    U --> V
    V --> W["Persist compact ATS API snapshot in job artifact"]
```

## Planner Multimodal Flow

```mermaid
flowchart TD
    A["Planner decision point"] --> B["Build structured text context"]
    A --> C["Capture current viewport screenshot"]
    C --> D{"Previous planner state exists?"}
    D -- Yes --> E["Attach previous screenshot"]
    D -- No --> F["Current image only"]
    B --> G{"Backend/model supports multimodal?"}
    E --> G
    F --> G
    G -- Yes --> H["Invoke planner with text + images"]
    G -- No --> I["Invoke planner with text only"]
    H --> J["Persist multimodal telemetry only"]
    I --> J
```

### v3.19 ATS Architecture Notes

- The centralized ATS router is the only architectural source of truth for ATS host matching, vanity-domain probing, and strategy selection.
- Workday board/search pages are API-first. Workday detail pages remain detail/browser-oriented unless a safe board/API route can be derived.
- ATS API response storage is artifact-scoped and job-scoped. Generated run outputs, raw board dumps, and other output files still do not belong in the repo.
- “Extract broadly, filter locally” remains the ATS API policy: prefer an unfiltered board pull, then deterministic local filtering, then LLM-guided relevance/routing only after narrowing.

> **Updated in v2.9:** Curator runtime observability and benchmark execution are now part of the target architecture:
> - live `curate-local` and benchmark runs emit `CURATOR_PROGRESS` lines in the normal Curator run log
> - packet and Gemma trace rows now include `step_cap` so repeated benchmark runs stay traceable without renaming trace files
> - search benchmarking accepts a single supported platform for debugging, while the recommended official sweep still includes both LinkedIn and Indeed
>
> **Updated in v2.8:** Curator browser execution now uses a split browser policy:
> - Playwright MCP is the direct-detail runtime
> - Browserless v2 is the navigation-heavy runtime for LinkedIn, search, and employer-site traversal
> - Browserless uses the persisted profile path `/data/shared-profile`
> - backend fallback is limited to browser/runtime failures and may retry twice on the alternate backend
> - bounded SearXNG board recovery is capped at two employer-board queries per packet
> - bot-detection signals are logged and block unreliable capture
> - benchmark artifacts now separate planner-step effects from backend, fallback, and search-recovery effects
>
> **Updated in v2.4:** Curator documentation now reflects the implemented helper-driven ingestion refactor:
> - compact curator run-context bundles for manual and scheduled runs
> - deterministic Python precheck, identity normalization, persistence, and registry updates
> - per-run curator JSONL logging plus a curator sidecar manifest
> - exact-target retry overwrites through the helper persistence path
> - compile-time duplicate collapse and duplicate reporting before strategist
> - provenance-required new curator writes, while legacy raw files remain readable during migration
>
> **Updated in v2.6:** Local Curator support is now part of the target architecture:
> - `career-agent curate-local` adds an additive local Curator path without replacing the existing manual/external flow
> - Curator and Strategist now support separate model/runtime configuration
> - local Curator runs remain helper-driven for precheck, persistence, and finalization
> - DOM-first extraction rules and LinkedIn-specific guardrails are now explicit Curator requirements
> - Curator browser control is now modeled as `Gemma planner + Playwright MCP executor`
> - deterministic ATS extraction remains first-pass behavior and Gemma-planned navigation is the bounded fallback for unknown or failed flows
> - Unraid deployment guidance now assumes separate Ollama and Playwright MCP runtimes with network connectivity between them
>
> **Updated in v2.7:** Curator robustness is now explicitly feedback-driven:
> - Gemma-invoked packets emit structured trace logs for deterministic-rule review
> - planner step bounds are configuration-driven and benchmark-calibrated rather than guessed
> - a dedicated benchmark sweep over representative platform families is part of Curator operational tuning
>
> **Updated in v2.3:** Strategist documentation now reflects the implemented refactor and guardrails:
> - evaluator/ranker split: single-job evaluator with fresh context per job, plus deterministic Python ranking/materialization
> - queue-driven manual mode with per-job staging artifacts and helper commands
> - hard caps applied deterministically when fatal gaps are present
> - threshold-only ranking for shortlist membership
> - below-threshold evaluated roles rendered as Near Misses instead of receiving numeric ranks
> - helper commands: `career-agent strategize-next` and `career-agent submit-strategist-job`
> - positive claims now require explicit evidence and named missing proof when partial
> - benefit-of-the-doubt scoring is explicitly forbidden
> - win probability must reflect interview likelihood, not theoretical transferability
> - capped roles are recommendation-downgraded deterministically


## Revision History

- **v0.1.3:** Clarified the active one-job-at-a-time strategist runtime contract, limited prompt-reference text in the live system prompt to policy guidance, and constrained `strategist_response_v2` handling to explicit legacy manual-import validation.
- **v0.1.2:** Clarified that `scripts/process_staged_jobs.py` and `scripts/migrate_to_hld.py` are transitional manual-recovery tools rather than supported runtime entrypoints.
- **v0.1.1:** Documented the sibling-module `local_curator_*` split, the stable `career_agent.local_curator` façade, and the Curator runtime's internal module boundaries.
- **v0.1.0:** Reset this document to semver-style revisions and added unified board-entry routing plus staged snippet-aware board recovery with fail-closed LLM judgment.
- **legacy v3.31:** Added routed-surface restore-before-planner architecture requirements plus telemetry for original-surface recovery.
- **v3.30:** Tightened PeopleSoft and auth-surface classification, moved ambiguous routed surfaces toward planner-first escalation, and added constrained detail-only planner fallback for Workday-style missing-content pages.
- **v3.28:** Added Workday hydration-aware detail fallback, operational PeopleSoft iframe/action recovery, stricter routed-surface escalation semantics, and the targeted operational-validation matrix.
- **v3.25:** Added unified provider plus ATS detection, centralized slug hints in the ATS cache, direct job-link ATS pivots, bounded Browserless network detection, and earlier routed-surface discovery-planner escalation.
- **v3.23:** Standardized the repo-wide versioning methodology and clarified the separation between runtime `app_version`, persisted-record `metadata.curator_version`, and document revision versions.
- **v3.22:** Added package-level `app_version` telemetry requirements for progress logs, packet traces, Gemma traces, and local Curator run payloads.
- **v3.21:** Added the centralized soft ATS hint cache, earliest-possible vanity ATS inference ladder, first accepted listing-candidate ATS pivot fallback, and cache/pivot telemetry requirements.
- **v3.20:** Added bounded multimodal planner context architecture for both planners, centralized config ownership, text-only fallback behavior, and multimodal telemetry requirements.
- **v3.18:** Added sanitized planner runtime-setting telemetry to per-call LLM snapshots, including backend/model/timeout/max-output/temperature and non-secret runtime knobs in packet/Gemma traces.
- **v3.17:** Added true per-planner-call LLM telemetry for both discovery-planner and full-page planner paths, including per-call token usage, usage provenance, and provider timing snapshots in packet/Gemma traces.
- **v3.16:** Added run-scoped Curator artifacts and summaries, post-routing ATS/detail rediscovery, routed-surface click guardrails, configurable Playwright MCP runtime scope with contention retry/cooldown policy, and source-aware ATS API hybrid enrichment/telemetry.
- **v3.15:** Added effective-surface discovery across same-origin frames and open shadow roots for routed employer portals, allowed one bounded routed-surface preflight activation, and extended routed-handoff traces with effective-surface telemetry.
- **v3.13:** Added narrow employer recruiting-portal routing aliases, same-surface failed-route suppression with next-candidate retry, stronger landing-page impostor rejection for fragment-only careers-home captures, and front-door routing explainability telemetry (`routing_scope_override_applied`, `routing_score_reasons`).
- **v3.12:** Added greedy front-door routing, explicit same-surface unlock thresholds, `visited_routing_urls` loop prevention, Section 14-driven routing inputs, planner-blocked recovery override, and scoped post-routing recollection.
- **v3.11:** Added WAF interception and alternate-board recovery, board-entry routing before generic discovery, ATS interception from discovered links and deep-state signals, SPA/modal-safe dedupe identity, cross-origin iframe extraction flags, stronger non-job/article authentication, SearXNG-only board recovery with provider jitter, Workday micro-WAF guarding, and exact-or-estimated token telemetry.
- **v3.10:** Added preflight visibility refresh, explicit `preflight` vs `invalid` vs `ineffective` discovery-state semantics, post-action surface validation, search-result-scoped recollection, and expanded discovery telemetry requirements.
- **v3.9:** Added bounded extended `career_page` discovery, interleaved deterministic plus LLM navigation rules, explicit underperforming-page trigger semantics, and discovery observability requirements.
- **v3.8:** Clarified the effective Curator-to-strategist pipeline, made L0 seniority fully profile-neutral, and documented native-or-unknown token telemetry including Claude CLI JSON usage when available.
- **v3.7:** Clarified Curator/L0/strategist boundaries, tightened scorer calibration so seniority requires include support and `balanced` requires positive score, expanded unsupported-family penalties, and moved `flagged_companies` into downstream company-risk context.
- **v3.6:** Replaced heuristic title-overlap relevance with deterministic weighted scoring, documented exact signal weights and thresholds, and added per-listing score provenance requirements for packet and benchmark traces.
- **v3.5:** Added profile-driven Curator relevance prefilter requirements, Section 14 JSON authority, the `sync-career-logic` helper, and the explicit boundary between prose strategy guidance and deterministic L0/runtime fields.
- **v3.4:** Added `career_page` listing sanitization requirements, stronger discovered-page validation, and listing-filter observability requirements.
- **v3.3:** Added profile-scoped active-run lock requirements, warning-vs-blocking concurrency semantics, stale-lock recovery, and emergency bypass guidance.
- **v3.2:** Added benchmark packet-type correctness, planner failure observability, landing-page rejection, and MCP-first `career_page` routing requirements.
- **v3.1:** Added conditional Curator planner-escalation rules, canonical recovered-URL persistence requirements, and exact-or-unknown telemetry coverage semantics for traces and benchmarks.
- **v3.0:** Added three-tier portal extraction with ATS API-first and hybrid Browserless/MCP fallback.
- **v2.9:** Added Curator runtime observability, `step_cap` traceability, and benchmark execution guidance.

## 1. System Goal

Career Agent is a job-search evaluation system for Project Author. Its purpose is to ingest job postings, apply deterministic filtering, prepare compact evidence and rules packs, evaluate surviving roles through a strategist stage, and render human-readable reports that are suitable for review and action.

The system must support two first-class operating modes:

- **Manual mode:** human-in-the-loop strategist flow using chat/manual LLM interaction, while keeping deterministic Python preprocessing.
- **Automated mode:** unattended strategist execution using a configurable backend/model.

The system is designed to remain extensible. Curator tooling may change, strategist backends may change, and prompt or model choices may evolve over time without disturbing the deterministic core of the pipeline.

Repo-wide version semantics live in [docs/versioning.md](/path/to/career-agent/docs/versioning.md). This HLD should align with that policy instead of redefining it piecemeal.

## 2. Operating Model

### 2.1 Supported Modes

**Manual mode**
- Curator remains external/manual or agent-assisted.
- Deterministic Python stages always run locally.
- The strategist stage exports a queue-driven per-job bundle for manual chat use.
- The operator advances one job at a time through helper commands.
- Returned per-job strategist JSON is validated before materialization and report rendering.

**Automated mode**
- Curator may still be external, but the post-curation pipeline is unattended.
- The strategist evaluator is executed one canonical job at a time by a configured backend.
- The deterministic ranker computes final scores and ranks after all evaluator jobs complete.
- The validated evaluated batch is rendered deterministically into markdown and HTML.

Legacy compatibility note:
- `career-agent validate-strategist-output` may still accept a historical whole-batch `strategist_response_v2` JSON file when that file is passed explicitly as `--input`
- that legacy manual-import path is not part of the active strategist prompt contract, queue contract, or automated backend flow

### 2.2 Unified Execution Surface

The supported CLI surface is:

- `career-agent curate`
- `career-agent curate-local`
- `career-agent prepare-curator-run`
- `career-agent curator-precheck`
- `career-agent persist-curated-job`
- `career-agent finalize-curator-run`
- `career-agent summarize-curator-run`
- `career-agent compile`
- `career-agent filter`
- `career-agent strategize`
- `career-agent strategize-next`
- `career-agent submit-strategist-job`
- `career-agent validate-strategist-output`
- `career-agent render-report`
- `career-agent run`

Legacy scripts remain as compatibility shims during migration. They are not the architectural source of truth.

## 3. System Layers

The system is explicitly divided into five layers:

### 3.1 Ingestion

Responsibilities:
- discover and extract candidate jobs
- prepare compact source/query packets for the active run
- use deterministic Python helpers for dedup precheck, persistence, and registry updates
- write per-job raw files
- maintain dedup and freshness state
- preserve JD provenance and source-text integrity

Notes:
- the Curator can be an external browser agent or manual operator
- the Curator can also run locally through Playwright MCP without changing the helper-driven persistence contract
- navigation can remain agentic, but identity normalization, persistence, registry mutation, and run logging are deterministic Python responsibilities
- in the local path, Gemma owns bounded next-action planning while browser execution is split:
  - Playwright MCP for direct detail-page URLs
  - Browserless v2 for navigation-heavy flows
- known ATS families should still succeed deterministically before the planner is invoked
- `career_page` detail pages should not invoke Gemma once deterministic extraction already has a canonical detail URL, complete title/company metadata, and a valid full description
- `career_page` surfaces must first classify blocked vs landing vs board/search/detail before generic harvesting begins
- blocked landing pages stop normal DOM discovery and may attempt bounded alternate-board recovery directly through central SearXNG configuration only
- landing pages with nav-dominant or relevance-empty candidate sets must route through deterministic front-door routing before generic harvesting
- front-door routing order is ATS target -> strong board-entry control -> profile-aligned category/disciplines pivot -> generic harvest
- profile-specific routing families are injected from Section 14 runtime inputs rather than embedded in engine code
- same-surface board-entry actions require explicit DOM mutation to count as successful
- `visited_routing_urls` suppresses routing self-loops within a packet
- ATS interception may pivot from discovered links, current URL, iframe URLs, and hidden hydration/config state; Greenhouse/Lever/Ashby pivot to API while Workday pivots once to the browser adapter with a micro-WAF guard
- ATS API normalization must recover provider-specific nested location/remote fields, and recoverable API failures such as `description_too_short` or `missing_recoverable_location` may trigger one browser detail-enrichment attempt before final rejection
- `career_page` discovery should apply a profile-driven deterministic relevance prefilter from the active profile's Section 14 JSON before opening discovered detail pages
- ambiguous title fragments such as isolated `technical`, `systems`, or seniority alone must not create profile support by themselves; product-oriented profiles may also apply explicit infra/admin hard excludes through Section 14-managed profile config
- `career_page` discovery should continue within the same session when the first discovered batch is exhausted by relevance filtering and the source still offers more navigation affordances
- generic whole-page fallback should only run from listing-like surfaces; a misrouted non-listing employer page should stop scoped collection rather than harvest global site IA links
- invalid or no-op discovery actions should be suppressed within the packet so the same category/search/navigation target is not retried indefinitely
- same-surface board-entry clicks that fail to unlock a materially different surface should be suppressed as failed routes before the next best route is attempted
- after a routed navigation or same-surface unlock, the Curator must reclassify the surface as detail-like vs board-like and rerun ATS/detail recovery before generic routed-surface harvesting
- routed-surface discovery must prefer scoped `main` / list / grid / search-result collectors before global fallback, and must reject privacy/legal/help/footer-style click targets from bounded planner execution
- brand-matched employer recruiting portals on sibling hosts/domains may count as valid routing targets when the host still clearly belongs to the employer and behaves like a recruiting surface
- the title-stage relevance prefilter must stay lightweight and non-LLM-backed
- missing location alone should not trigger planner work unless visible page text exposes recoverable location signals
- careers-home and fragment-only careers-home pages remain invalid unless they expose strong detail identity signals
- when planner or bounded board recovery lands on a better detail page, that recovered page URL becomes the authoritative persisted `job_url`
- deterministic downstream normalization is mandatory regardless of curator choice
- token efficiency is a first-class ingest concern: source packets are narrow, browser workers do not load full registry state, and full JDs stay on disk rather than in chat history
- token telemetry is exact-or-estimated: benchmark/token reporting must expose native vs estimated vs unavailable provenance rather than folding unknown usage into zeroes
- planner telemetry must preserve per-call LLM usage snapshots for both discovery-planner and full-page planner paths so one expensive step can be distinguished from many small planner calls
- per-call planner telemetry should also preserve sanitized runtime settings so cost or behavior regressions can be tied back to concrete model/runtime configuration rather than inferred after the fact
- relevance-skip telemetry must remain separate from URL-sanitization telemetry so operators can distinguish “bad link” from “wrong role”
- Playwright MCP and Browserless belong to the browser runtime, not the model runtime; the Curator only needs network access to the chosen model endpoint plus the configured browser runtimes
- new recovery and telemetry knobs belong in shared `browser` / `scraper` config only and must remain profile-neutral
- AI may assist with navigation and metadata recovery, but it does not own persistence, identity, or JD authorship
- Gemma-invoked packets produce structured feedback traces so maintainers can convert recurring planner rescue patterns into deterministic extractors over time

Bounded discovery is part of the ingestion architecture and is explicitly **not** an unbounded loop. With the current defaults:

- maximum discovery rounds per packet: `3`
- candidate budgets by round: `10 -> 20 -> 30`
- maximum bounded discovery actions per packet: `4`
- maximum preflight refresh steps per decision cycle: `2`
- maximum employer-site search queries per packet: `3`

This means the Curator can iterate, but it must terminate even on a poor or misleading careers surface. Front-door routing is bounded to one routed action before first recollection, and blocked-page recovery override is bounded to one recovery sequence per packet.

#### Front-Door Recovery Order

```mermaid
flowchart TD
    A["Load `career_page` target"] --> B{"Blocked or challenge page?"}
    B -- Yes --> C["Bounded SearXNG board recovery (max 2 queries)"]
    C --> D{"Recovered board target?"}
    D -- Yes --> E["Pivot to ATS API or Workday browser adapter if the recovered target matches one"]
    D -- No --> H["Stop: blocked_waf_unrecoverable"]

    B -- No --> I{"Already valid detail page?"}
    I -- Yes --> J["Capture directly"]
    I -- No --> K{"Landing-page / nav-dominant surface?"}
    K -- Yes --> L["Greedy front-door routing: ATS -> board-entry -> category"]
    L --> M{"Same-surface unlock?"}
    M -- Yes --> M1["Click without navigation wait; require explicit DOM mutation <= 3000ms"]
    M -- No --> M2["Navigate to routed target"]
    M1 --> N["Deep-state ATS extraction and scoped recollection"]
    M2 --> N
    N --> O{"Hidden or discovered ATS target found?"}
    O -- Yes --> E
    O -- No --> P["Proceed to bounded listing discovery"]
    K -- No --> P
```

```mermaid
flowchart TD
    A["Planner marks `career_page` blocked"] --> B["Pause final blocked persistence"]
    B --> C["Run bounded SearXNG recovery override"]
    C --> D{"Recovered target?"}
    D -- Yes --> E["Clear blocked outcome in-memory and resume on recovered target"]
    D -- No --> F["Finalize blocked result"]
```

#### Extended Discovery Packet Flow

```mermaid
flowchart TD
    A["Start discovery round (10, then 20, then 30)"] --> B["Collect candidate links from current page surface"]
    B --> C{"Any new candidates?"}
    C -- Yes --> D["Run deterministic title relevance filter"]
    D --> E{"Any relevant survivors?"}
    E -- Yes --> F["Open/capture detail pages"]
    F --> G{"Any valid capture?"}
    G -- Yes --> H["Stop: relevant_candidates_found"]
    G -- No --> I["Continue candidate processing"]
    E -- No --> J["Underperforming decision cycle"]
    C -- No --> J

    J --> K["Choose one bounded navigation action"]
    K --> L{"Action effective?"}
    L -- Yes --> M["Recollect candidates from changed surface"]
    M --> B
    L -- No --> N{"Action budget left?"}
    N -- Yes --> J
    N -- No --> O{"More discovery rounds left?"}
    O -- Yes --> A
    O -- No --> P["Stop: source_exhausted / budget_exhausted / no_relevant_listing_candidates"]
```

#### Underperforming Decision Cycle

```mermaid
flowchart TD
    A["Underperforming state"] --> B["Choose bounded action"]
    B --> C{"Executable now?"}
    C -- Yes --> D["Execute action"]
    C -- No --> E["Preflight visibility refresh"]
    E --> E1["Up to 2 steps"]
    E1 --> E2["Reveal-only click first"]
    E2 --> E3["Otherwise scroll 80% viewport height"]
    E3 --> F["Rebuild context and replan once"]
    F --> G{"Executable after preflight?"}
    G -- No --> H["Outcome = invalid"]
    G -- Yes --> D
    D --> I["Validate surface change"]
    I --> J{"Material change?"}
    J -- Yes --> K["Outcome = effective"]
    J -- No --> L["Outcome = ineffective"]
```

#### Discovery-State Semantics

- `preflight`: a low-cost visibility refresh that helps reveal controls/results before invalidation
- `invalid`: the chosen action could not be executed even after preflight
- `ineffective`: the action executed but did not materially change the discovery surface
- `effective`: the action executed and changed the surface enough to justify recollection

After employer-site search, the ingestion layer must recollect candidates from the filtered search-results surface first and only fall back to global page-wide harvesting when scoped results are unavailable.

### 3.2 Deterministic Normalization and L0 Filtering

Responsibilities:
- compile raw per-job files into a batch
- normalize legacy inputs into canonical v2 records
- collapse residual duplicate postings before strategist consumption and emit a duplicate report artifact
- quarantine ingestion-quality failures before L0 filtering
- queue Curator-fixable quarantines for exact-target recuration
- apply L0 hard filters in Python only
- preserve compatibility artifacts during migration

Guarantees:
- no LLM dependency
- reproducible results given the same inputs
- canonical v2 filtered batch emitted for strategist consumption
- quarantined raw records are excluded deterministically before strategist consumption

### 3.3 Strategist Preparation

Responsibilities:
- load the canonical filtered batch
- collapse duplicate postings into canonical jobs before strategist evaluation
- select canonical L0 survivors only
- generate compact evidence and rules packs
- produce a strategist queue and per-job staging artifacts
- support either:
  - queue-driven manual evaluation, or
  - one-job-at-a-time automated evaluation

Manual strategist staging is queue-based. Each run writes `data/staging/<profile_slug>/{run_date}_strategist/` with a canonical `queue.json`, shared prompt/rules artifacts, and one per-job folder containing the input record, prompt, response template, and validated evaluator output.

Implementation boundary note:
- `career_agent.strategist_service` is a stable facade
- `career_agent.strategist_preparation` builds the prepared one-job queue artifacts
- `career_agent.strategist_queue` advances manual queue state
- `career_agent.strategist_materialization` validates queue or legacy manual-import inputs and renders canonical outputs
- `career_agent.strategist_execution` runs one-job-at-a-time automated evaluation
- `career_agent.strategist_queue_store` holds shared queue-state helpers so those responsibilities do not collapse back into one file

### 3.4 Strategist Evaluation

Responsibilities:
- evaluate one surviving canonical job at a time
- score requirements against evidence using a gap-first cynical rubric
- require explicit evidence for positive claims and named missing proof for partial transfer
- estimate compensation where needed
- emit structured evaluator JSON with subscores and cap signals only
- hand off final ranking authority to deterministic Python

Rules:
- freeform markdown is not a strategist source-of-truth artifact
- all authoritative strategist output is validated JSON
- final score and rank are not model-owned fields
- benefit-of-the-doubt scoring is disallowed
- win probability is interview likelihood, not theoretical fit
- deterministic guardrails may downgrade evaluator recommendations when fatal gaps are present
- canonical evaluated batch is the internal truth

The evaluator is required to surface explicit gaps, emit structured hard-cap signals, and pair partial positive claims with named missing proof when full evidence is absent.

### 3.5 Deterministic Rendering and Reporting

Responsibilities:
- materialize canonical evaluated JSON from evaluator outputs plus deterministic ranking logic
- render markdown and HTML deterministically
- optionally produce weekly consolidation from canonical evaluated batches
- maintain backward-compatible legacy report files during migration
- separate ranked roles from Near Misses in the rendered output

Ranking policy:
- weighted strategic scores are computed in Python
- hard caps are applied before shortlist eligibility is decided
- numeric ranks are assigned only when the final score clears the configured threshold
- below-threshold evaluated roles are kept visible as Near Misses without numeric rank

## 4. Canonical Data Contracts

### 4.1 Batch Types

The internal source of truth uses three canonical contracts:

- `raw_batch_v2`
- `filtered_batch_v2`
- `evaluated_batch_v2`

Weekly aggregation uses:

- `weekly_evaluated_batch_v2`

### 4.2 Canonical Record Shape

Every canonical record contains:

- `record_id`
- `source_metadata`
- `job`
- `l0`
- `evaluation`
- `artifacts`

Rules:
- deterministic filter state lives under `l0`
- strategist output lives under `evaluation`
- legacy file provenance is tracked under `artifacts`
- raw JD provenance and ingestion validation must remain inspectable without relying on wrapper-specific behavior

### 4.3 Migration Policy

During migration:

- legacy raw, filtered, and evaluated files may still be written
- adapters normalize legacy artifacts into canonical v2 batches
- report rendering consumes canonical evaluated JSON only
- markdown remains a derived artifact, not a primary strategist artifact

## 5. Configuration Model

Configuration is stored in `career-agent.yaml`.

Supported sections:

- `paths`
- `contracts`
- `curator`
- `curator_llm`
- `strategist`
- `strategist_llm`
- `browser`
- `scraper`
- `reporting`
- `execution`

Model/backend customization is configuration-driven with CLI overrides.

For local Curator runs this configuration now spans two independent runtime planes:

- model plane: Ollama-backed Curator and Strategist LLMs
- browser plane: Playwright MCP-backed browser execution

This separation allows navigation planning quality, browser stability, and model serving to be tuned independently without changing deterministic persistence behavior.

Local Curator configuration also now includes a planner-bound calibration surface:

- `scraper.gemma_planner_max_steps` for the active default bound
- a benchmark command to sweep candidate caps across representative live job-detail pages before changing that default

Strategist config supports:

- default mode
- backend
- model
- temperature
- max output tokens
- timeout

This allows future backend/model swaps without code changes.

## 6. Run State and Guardrails

### 6.1 Validation

Validation is required at every major handoff:

- canonical batch structure validation
- raw-ingestion provenance and body-quality validation before L0
- per-job strategist evaluator validation
- ranker materialization validation
- report rendering from canonical evaluated JSON only

Malformed strategist output must fail before rendering.
Ingestion-quality failures should quarantine records instead of hard-failing the entire run.

### 6.2 Manifest Tracking

Every pipeline run has a manifest lineage containing:

- config snapshot hash
- stage statuses
- input and output file hashes
- backend/model metadata where applicable
- curator runs also emit run-scoped sidecar manifests, text/JSONL logs, and per-run summaries keyed by `run_id`, with packet ids, dedupe outcomes, write results, and recovery telemetry

Supported high-level statuses:

- `prepared`
- `awaiting_strategist`
- `validated`
- `rendered`
- `failed`

### 6.3 Weekly Consolidation

Weekly review is built from canonical evaluated batches only. It must not depend on parsing previous markdown reports.

## 7. Component Responsibilities

### Curator
- external/manual or agentic ingestion layer
- writes raw job artifacts
- persists full source JD text incrementally
- returns compact completion summaries rather than giant echoed JD payloads
- does not score or rank

### Curator Internal Module Boundaries

`career_agent.local_curator` remains the only public import surface for the local Curator runtime in this architecture. Internal code is split into sibling modules so runtime behavior can evolve without forcing callers or tests onto new import paths.

The intended dependency shape is:

- `local_curator_models.py` and `local_curator_helpers.py` stay leaf-like and avoid depending on sibling runtime modules
- `local_curator_traces.py` depends only on models/helpers
- routing, recovery, discovery, and runtime mixins may depend on models/helpers/traces
- `career_agent.local_curator` owns façade re-exports and `LocalCuratorBackend` wiring

```mermaid
flowchart TD
    facade["career_agent.local_curator\nPublic façade + backend wiring"] --> models["local_curator_models.py\nPydantic/dataclass models"]
    facade --> helpers["local_curator_helpers.py\nPure helpers + constants"]
    facade --> traces["local_curator_traces.py\nMetrics + trace serialization"]
    facade --> routing["local_curator_routing.py\nRouting mixin"]
    facade --> recovery["local_curator_recovery.py\nRecovery mixin"]
    facade --> discovery["local_curator_discovery.py\nDiscovery/planner mixin"]
    facade --> runtime["local_curator_runtime.py\nRuntime/orchestration mixin"]
    traces --> models
    traces --> helpers
    routing --> models
    routing --> helpers
    routing --> traces
    recovery --> models
    recovery --> helpers
    recovery --> traces
    discovery --> models
    discovery --> helpers
    discovery --> traces
    runtime --> models
    runtime --> helpers
    runtime --> traces
```

### Compile + Filter
- deterministic Python normalization and L0 gate
- shared provenance/quarantine enforcement for all ingestion paths
- never delegated to an LLM

### Strategist
- evidence-grounded reasoning engine
- JSON-only output contract
- compact deterministic JD views for token efficiency, while full raw JDs remain in canonical storage
- supports queue-driven manual export and one-job-at-a-time automated execution
- evaluator emits subscores and cap signals; ranker owns final score and rank

### Renderer
- deterministic markdown and HTML generation
- ranked shortlist plus Near Misses rendering
- weekly aggregation
- backward-compatible legacy file generation during migration

## 8. Deprecation and Transitional Components

These components are transitional only:

- `Orchestrator/orchestrator.py`
- legacy shell sequencing that assumes markdown-first strategist output
- duplicated strategist entrypoints that bypass the unified CLI
- `scripts/process_staged_jobs.py` for manual recovery of older staged inputs into shared raw/quarantine/registry state
- `scripts/migrate_to_hld.py` for one-off migration of older raw records into the nested HLD-era structure

They may remain as wrappers for compatibility, but they are not the active architecture.

## 9. Documentation Policy

- The HLD defines the supported architecture and operating model.
- PRDs define component behavior and contracts.
- Prompt files define active strategist/curator operating instructions.
- README or workflow docs describe usage, not architecture.
- Deprecated paths must never be described as current behavior.
- Schema examples must match the implemented canonical v2 contracts.

## 10. April 2, 2026 Addendum

### 10.1 Multi-Profile Architecture

The system no longer assumes a single hardcoded candidate. Candidate-sensitive stages resolve an active profile from:

1. CLI `--profile`
2. config `profiles.default_profile`
3. legacy Truman fallback from `Context/` only during migration

`Profiles/default/` is now the canonical Truman profile. `Profiles/default/` is shipped as a neutral starter/example profile.

### 10.2 Profile-Scoped Artifacts

Candidate-sensitive outputs are isolated under profile subdirectories:

- `data/staging/<profile_slug>/...`
- `data/filtered/<profile_slug>/...`
- `data/contracts/<profile_slug>/...`
- `data/reports/<profile_slug>/...`
- `data/manifests/<profile_slug>/...`
- `logs/<profile_slug>/...`

Within those profile-scoped directories, Curator run artifacts are further isolated by `run_id`, for example:

- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run.log`
- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run.jsonl`
- `data/manifests/<profile_slug>/<DATE>_<RUN_ID>_curator_run_manifest.json`
- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run_summary.json`

Profile-specific dedupe/freshness registries are also isolated.

Raw ingestion and raw compile outputs remain shared.

### 10.3 Strategist Refactor

The strategist architecture now includes:

- lossless deterministic evidence extraction from the profile master career database
- deterministic job-aware evidence selection
- shared global selector logic with profile-specific alias/gap extensions
- model-aware prompt budgets that do not affect relevance ranking
- evidence-budget calibration against the current strategist prompt shape
- `strategize --force-rerun` for a fresh per-date strategist rebuild
- a stable `career_agent.strategist_service` facade over focused runtime modules:
- `career_agent.strategist_preparation` for filtered-batch loading, evidence/rules assembly, and per-job prompt construction
- `career_agent.strategist_queue` for manual queue advancement and submission
- `career_agent.strategist_materialization` for queue validation, deterministic ranking handoff, report materialization, and legacy whole-batch manual-import compatibility
- `career_agent.strategist_execution` for one-job-at-a-time backend execution
- `career_agent.strategist_queue_store` for shared queue-state helpers and staging-path persistence

### 10.4 Profile-Aware Context Consumption

Curator uses the selected profile's `career_logic.md`.

Strategist uses the selected profile's:

- `master_career_database.md`
- `career_logic.md`
- `strategist_config.json`

`strategist_config.json` carries machine-stable candidate-specific selector extensions such as:

- `known_gaps`
- `tag_aliases`
- `phrase_aliases`
- `core_evidence_family_priority`

### 10.5 Profile Authoring

New profiles may be created manually or drafted with an LLM agent. LLM drafting is recommended for speed, but human review is mandatory before activation.
