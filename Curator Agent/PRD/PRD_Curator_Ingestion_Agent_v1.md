# PRD: Curator — Ingestion Layer (v2)

> **Status:** Active
> **Version:** 0.1.0
> **Component:** Curator
> **Parent:** Career Agent v2 HLD
> **Author:** Truman Leung
> **Contact:** truman.leung@gmail.com
> **Drafting Note:** This PRD was prepared with AI-assisted drafting support and then reviewed, revised, and approved by Project Author. The operating requirements and acceptance criteria remain his own.

> **Updated in v0.1.0:** Routing and board recovery now also require:
> - on-page board-entry routing must preserve stable action identity for duplicate-label SPA controls so repeated `View Details`-style buttons remain distinct targets
> - board recovery must use staged ATS-aware search queries, preserve result snippets, and hard-reject obvious aggregators, boilerplate, apply-only, auth, and maintenance targets before any LLM call
> - ambiguous recovery candidates must go through a fail-closed LLM judge that may return `prefer_current_surface` instead of navigating away from the employer surface
> - packet traces and run summaries must expose snippet-aware board-recovery LLM telemetry alongside existing routed-surface restore-before-planner telemetry
>
> **Updated in v3.30:** Operational-readiness hardening now also requires:
> - PeopleSoft provider classification must rely on strong `PSHREXTP` / `HRS_HRAM` / `ptifrmtgtframe` evidence so generic routed pages do not inherit PeopleSoft mode accidentally
> - auth/sign-in blocking must require a real auth wall such as sign-in form fields, password inputs, or explicit SSO/email-gate controls; incidental public-page `sign in` copy is not enough
> - ambiguous routed surfaces must escalate into the discovery planner after one bounded deterministic entry action plus one bounded zero-candidate recovery action instead of repeated blind churn
> - Workday-style detail fallback may invoke a detail-only planner that can inspect in-page controls and shadow-root-hosted content but may not navigate back to board/home/search
>
> **Updated in v3.28:** Operational-readiness hardening now also requires:
> - Workday ATS-detail browser fallback must wait for hydrated description content, seed extraction from ATS list/detail payloads when available, and distinguish “detail page loaded but content missing” from navigation failure
> - PeopleSoft / Oracle HCM routed portals must prefer the effective candidate-experience frame, recover `SCH_JOB_TITLE` / `submitAction_win0(...)` style job controls, and accept iframe-emitted detail links as first-class listing candidates
> - generic routed zero-yield search surfaces must escalate to the discovery planner after one zero-candidate recovery cycle plus one additional ineffective or invalid follow-up action
> - trusted board recovery must continue to reject apply-only, autofill-only, candidate-home, login, maintenance, and unrelated direct-apply targets before navigation
> - targeted live validation should prefer the smaller WSIB / Veeva / Sanofi / Okta / Shopify / Ashby matrix before rerunning the full diversity loop
>
> **Updated in v3.26:** Curator routed portal handling now also requires:
> - `PSHREXTP/start.html` and `HRS_HRAM.HRS_CE.GBL`-style surfaces must be treated as a reusable PeopleSoft / Oracle HCM provider family, not as WSIB-only exceptions
> - the provider family is browser-first and iframe-aware by default; do not invent a direct ATS API unless later evidence proves one
> - routed vanity handoffs into this family must prefer same-origin effective-surface extraction plus one bounded `Search Jobs` activation before generic `career_page` churn
> - if the provider-specific open-search step still yields zero candidates, run one bounded provider-family recovery pass and then allow early discovery-planner escalation with a family-specific reason
> - traces and summaries must preserve frontend-provider strategy plus provider-specific routed-surface recovery outcomes
>
> **Updated in v3.25:** Curator provider/ATS detection and routed-surface recovery now also require:
> - one unified detection result must combine direct ATS routing, ATS cache hints, frontend-provider fingerprints, static ATS leaks, bounded Browserless network evidence, post-route ATS recovery, direct job-link ATS evidence, and first accepted listing-candidate recovery
> - slug normalization belongs in centralized ATS hint persistence and must remain advisory only; live evidence always overrides cached provider/ATS/slug hints
> - direct ATS API/session pivot is the preferred success path whenever ATS plus slug are high-confidence, including from direct job-detail links when a list/session route can be reconstructed safely
> - `career_page` must escalate into the discovery planner after one zero-candidate recovery cycle plus one more ineffective or invalid routed-surface action when no usable ATS/provider/direct-link pivot was found
> - packet traces and run summaries must preserve frontend-provider, slug, direct-api-pivot, direct-job-link-pivot, bounded network-detection, and early-planner-escalation telemetry
>
> **Updated in v3.23:** Curator versioning methodology is now standardized repo-wide:
> - use [docs/versioning.md](/path/to/career-agent/docs/versioning.md) as the canonical policy for app version, persisted record provenance version, and document revision version changes
> - `career_agent.__version__` remains the operational/runtime version source of truth for logs and traces
> - `metadata.curator_version` remains a separate persisted-record provenance contract and must only move when stored-record compatibility semantics change
>
> **Updated in v3.22:** Curator telemetry now also requires package-level app-version visibility:
> - `CURATOR_PROGRESS` lines, packet traces, Gemma traces, and top-level local Curator run payloads must expose `app_version`
> - `app_version` is distinct from persisted job-record `metadata.curator_version`; do not collapse them into one field
>
> **Updated in v3.21:** Vanity ATS recovery is now versioned to support centralized soft ATS hints:
> - vanity ATS identification must follow one ordered ladder: direct ATS URL, cache hint, bounded HTML probe, post-route recovery, first accepted listing candidate, then original browser curation fallback
> - ATS hint mappings belong in centralized shared runtime persistence, not in profile files, and must be treated as advisory rather than authoritative because employers can change vendors
> - fresh URL/probe evidence must override cached mappings, and cached ATS misses must immediately fall through to live probe/browser behavior
> - first accepted listing candidates may act as ATS evidence only after they survive current filtering and relevance checks
> - packet traces must preserve cache-hit, cache-conflict, cache-refresh, and first-listing ATS pivot telemetry
>
> **Updated in v3.20:** Planner context is now versioned to support bounded multimodal input:
> - both the full-page planner and discovery planner may attach one current viewport screenshot plus one previous planner-relevant viewport screenshot in addition to the existing text context
> - multimodal planner input is additive, not a replacement for `snapshot_text`, visible controls, routing evidence, or deterministic failure reasons
> - multimodal planner config lives in shared repo config only; profile files must not control image enablement or image limits
> - unsupported backends/models must fall back to text-only planning without failing the packet
> - raw screenshots are transient planner inputs and must not be persisted as normal run artifacts or repo-tracked output files
> - planner traces must expose multimodal attempted/used/support/fallback telemetry for both planners
>
> **Updated in v3.19:** ATS routing and Workday handling now also require:
> - one centralized ATS classifier contract must decide `ats_platform`, `match_stage`, `strategy`, and canonical ATS metadata before browser startup whenever possible
> - Workday board/search pages must attempt a two-step session flow (`frontend GET` -> `jobs POST`) before browser fallback
> - vanity-domain ATS detection must use one bounded raw-HTML probe and route probe hits through the same classifier result shape as direct URL matches
> - ATS API captures must store compact per-job API-response snapshots in persisted job artifacts for future recuration/debugging
> - browser fallback heuristics must be ATS-family-specific, selector-driven, and bounded rather than relying on generic scrolling first
> - router/session/snapshot telemetry must be present in packet-visible traces
>
> **Updated in v3.18:** Planner-call telemetry now also requires:
> - per-call planner telemetry must include sanitized runtime settings alongside usage, including backend, model, timeout, max output tokens, temperature, and other non-secret runtime knobs when configured
> - any base URL recorded in telemetry must be sanitized to origin-only form and must never expose secrets or credentialed endpoints
>
> **Updated in v3.17:** Planner observability now also requires:
> - both discovery-planner and full-page planner paths must record true per-call LLM usage snapshots rather than only packet-level token totals
> - each per-call usage snapshot must preserve prompt tokens, output tokens, usage availability/source, and provider timing fields when the backend exposes them
> - packet/Gemma traces must keep per-call usage separate from aggregate packet totals so expensive planner steps can be isolated during tuning
>
> **Updated in v3.16:** Run-scoped artifacts, routed-surface recovery, and MCP/API hardening now also require:
> - browser-backed Curator runs must preserve a shared `run_id` across context preparation, local execution, persistence, finalization, and run-summary reporting
> - Curator text logs, JSONL logs, manifests, and summary artifacts must be isolated by `run_id`, not date alone
> - after routed navigation or same-surface unlock, the Curator must reclassify the new surface and rerun ATS/detail recovery before generic listing fallback
> - routed-surface discovery must prefer scoped collectors, reject privacy/legal/help/footer-like clicks, and persist invalid-reason telemetry
> - Playwright MCP runtime scope is configurable as `shared` or `per_packet`; benchmark-style runs default to `per_packet`, may retry one contention failure, and may temporarily cool down MCP in favor of early Browserless promotion
> - ATS API normalization must recover nested provider location/remote fields, and API captures that fail only on recoverable description/location quality may attempt one browser detail enrichment before final rejection
> - product-oriented relevance rules must not admit infra/admin families through ambiguous token support or seniority alone
>
> **Updated in v3.15:** Routed portal handoff and discovery-memory enforcement now also require:
> - successful board-entry routing to an employer-scope recruiting portal must be treated as a discovery-surface handoff when the effective surface changes
> - `career_page` must not fall back to direct current-page extraction solely because the routed URL misses `BOARD_URL_PATTERNS`
> - failed routing targets must feed the discovery planner context, and executor guardrails may override repeated failed planner choices
> - careers-home and fragment-only careers-home pages still require strong detail identity before validation can pass
> - the effective routed surface includes the top document plus same-origin frames / iframes and open shadow roots
> - one bounded routed-surface `search jobs` / `view all jobs` activation may run before planner fallback on splash-like boards
>
> **Updated in v3.12:** Front-door routing and blocked recovery now also require:
> - routing behavior must stay profile-agnostic in engine code and consume profile-fed runtime inputs such as `routing_include_phrases`, `routing_category_regexes`, and `routing_family_queries` from Section 14
> - front-door routing must greedily score all visible route candidates before acting; no scan-time short-circuiting are allowed
> - same-surface board-entry controls must use explicit DOM-mutation guardrails: `MATERIAL_DOM_MUTATION_THRESHOLD = 3` and `ANCHOR_SETTLE_TIMEOUT_MS = 3000`
> - packet-local `visited_routing_urls` memory must prevent category/board-entry loops, including synthetic same-page unlock keys
> - planner `mark_blocked` on a `career_page` must trigger one bounded blocked-page recovery override before the packet is finalized as blocked
> - after routed navigation or blocked recovery, candidate recollection must prefer the new board/result surface before any global fallback
>
> **Updated in v3.11:** Front-door recovery, structural validation, and telemetry now also require:
> - `career_page` packets must run WAF/challenge interception before normal DOM discovery and stop early on blocked landing pages
> - blocked landing pages may attempt bounded alternate-board recovery directly through central SearXNG configuration only
> - recovery and telemetry configuration must live in shared repo config under `browser:` / `scraper:` and must stay profile-neutral
> - landing pages with nav-dominant or relevance-empty candidate sets must route through deterministic board-entry controls before generic harvesting
> - ATS/API interception must work from discovered links, current URL, iframe URLs, and hidden hydration/config state
> - candidate dedupe identities must preserve query strings/fragments and stay safe on SPA/modal boards with same-URL/distinct-title cards
> - cross-origin ATS iframe extraction may use dedicated Curator browser flags scoped to the extraction runtime
> - valid detail pages now require either a strong job signal or a stable detail-identity combination; standardized job-section headers are supporting evidence only
> - token telemetry is exact-or-estimated across all supported LLM backends, with explicit source provenance
>
> **Updated in v3.10:** Discovery-surface validation now also requires:
> - bounded discovery actions count only when they materially change the discovery surface
> - before an action is judged invalid, the Curator must run one low-cost preflight cycle with up to `2` steps
> - each preflight step must first try a visible reveal-only control (`see more`, `show more`, `view more`, similar); otherwise it must scroll `80%` of the viewport height
> - `preflight`, `invalid`, and `ineffective` are distinct states and must remain observable in packet traces
> - after employer-site search, candidate recollection must target the filtered results surface first
> - discovery observability must expose preflight counters, action outcome, surface-change status, search submission method, and the actual submitted search query
>
> **Updated in v3.9:** Extended discovery now also requires:
> - `career_page` packets must not stop after the first discovered batch when all discovered listings are filtered out by relevance
> - discovery must continue within the same packet/session using a bounded `10 -> 20 -> 30` candidate budget by default
> - deterministic continuation and bounded LLM navigation are part of the same discovery loop, with LLM limited to navigation actions such as category clicks, continuation controls, scrolling, and employer-site search use
> - “underperforming” means deterministic discovery on the current page state produced no new relevant candidates and the page still exposes category, continuation, or search affordances
> - new observability fields must expose discovery rounds, discovery budgets, discovery stop reason, planner actions, and search queries
>
> **Updated in v3.8:** Final boundary hardening now also requires:
> - the effective processing chain is Curator triage -> deterministic L0 gate/flag -> strategist evidence/rules pack -> strategist evaluation -> ranker/guardrails
> - L0 seniority stays deterministic and profile-neutral, without PM-shaped fallback language or strategist-style inference
> - token telemetry remains exact-or-estimated, but native usage must be surfaced when Anthropic, Gemini, OpenAI-compatible, or Claude CLI JSON output provides token counts
>
> **Updated in v3.7:** Curator/L0 boundaries and scorer calibration now also require:
> - Curator title relevance remains listing-card triage only and must not absorb strategist-style opportunity-cost or company-risk judgment
> - seniority contributes only when the title already has include support, the seniority bonus does not stack, `balanced` requires a strictly positive score, and unsupported operations/social/infra drift terms carry `-5` penalties
> - unsupported compound phrases such as `product marketing`, `growth marketing`, and `corporate development` hard-skip when they are not supported by the active profile
> - `flagged_companies` no longer affects L0 results and is surfaced instead through downstream strategist rules context
>
> **Updated in v3.6:** Deterministic weighted relevance scoring now also requires:
> - `career_page` listing-title relevance is computed as a deterministic scalar score rather than a token-overlap heuristic
> - exact `title_include` phrase matches score `+10`, include tokens score `+3`, seniority matches score `+2`, and unsupported off-family terms score `-5`
> - mode thresholds are explicit: `conservative` keeps everything except hard excludes, `balanced` keeps only strictly positive titles, and `strict` requires a score of at least `10`
> - per-listing provenance fields expose numeric score, triggered reasons, and raw signal counts in benchmark and packet traces
>
> **Updated in v3.5:** Profile-driven relevance and `career_logic.md` governance now also require:
> - Section 14 (`## 14. Machine-Parseable L0 Rules`) is the authoritative deterministic runtime contract for profile-aware Curator relevance filtering
> - `career_page` discovery applies a profile-driven relevance prefilter to listing titles before opening detail pages
> - `career-agent sync-career-logic --profile <slug>` rewrites the managed title sections from Section 14 JSON
> - strategic or narrative judgment may remain in `career_logic.md` prose, but it must not be encoded as L0-only runtime keys
>
> **Updated in v3.4:** Curator listing discovery now also requires:
> - `career_page` discovery must reject fragment links, external/social links, taxonomy/category pages, and editorial or manifesto-style careers content before attempting capture
> - discovered pages still need concrete detail-page signals after navigation; long text alone is not sufficient
> - packet metrics and benchmark traces must expose listing-filter counts and rejection reasons
>
> **Updated in v3.3:** Curator runtime safety now also requires:
> - browser-backed runs are protected by a profile-scoped active-run lock at `data/manifests/<profile_slug>/curator_active.lock.json`
> - `prepare-curator-run` may warn about an active conflicting run, but browser-backed execution commands must fail fast with `curator_run_in_progress`
> - stale locks are replaced automatically when the recorded PID is no longer alive
> - `--force-run-lock-bypass` remains an operator-only override for recovery/debug scenarios
>
> **Updated in v3.2:** Curator benchmark correctness, planner observability, and browser-routing policy now also require:
> - one-off benchmark runs that intend to validate ATS/API or hybrid `career_page` behavior must use a true `career_page` packet rather than `manual_url`
> - planner traces distinguish planner-path entry, successful LLM invocation, and specific failure reasons instead of collapsing them into one ambiguous bucket
> - deterministic capture rejects careers landing or marketing pages that lack real job-detail signals
> - `career_page` packets are MCP-first by default, with Browserless escalation only on explicit failure signals
>
> **Updated in v2.9:** Curator extraction policy and telemetry semantics now also require:
> - `career_page` detail pages stay API/hybrid-first and do not automatically invoke Gemma when deterministic extraction already has a canonical detail URL, complete title/company metadata, and a valid full description
> - missing location alone does not trigger planner escalation unless visible page text exposes recoverable location signals
> - when navigation or bounded board recovery reaches a better detail page, the recovered URL is persisted as the authoritative `job_url`
> - token telemetry is exact-or-estimated across backends, and benchmark/token reports expose native vs estimated vs unavailable provenance instead of treating unknown usage as zero-cost
>
> **Updated in v2.8:** Curator browser control now uses a split browser policy with richer recovery and observability:
> - Playwright MCP is primary for direct job-detail URLs
> - Browserless v2 is primary for navigation-heavy flows such as LinkedIn, search results, and corporate careers traversal
> - Browserless uses the persisted profile path `/data/shared-profile`
> - backend fallback is limited to browser/runtime failures and may retry twice on the alternate backend
> - bounded SearXNG board recovery is capped at two employer-board queries per packet
> - bot-detection signals are logged explicitly and must block unreliable capture
> - benchmark outputs now record backend choice, fallback usage, bot-detection, and board-recovery behavior

## Revision History

- **v0.1.0:** Reset this document to semver-style revisions and added unified board-entry routing plus staged snippet-aware board recovery with fail-closed LLM judgment.
- **legacy v3.31:** Added restore-before-planner requirements for routed non-job detours plus telemetry for original surface recovery.
- **v3.30:** Tightened PeopleSoft and auth-surface classification, promoted planner-first escalation for ambiguous routed surfaces, and added detail-only planner fallback expectations for Workday-style content gaps.
- **v3.28:** Added Workday hydration-aware detail fallback, operational PeopleSoft iframe/action recovery, stricter routed-surface planner escalation, and the smaller live validation matrix guidance.
- **v3.25:** Added unified provider plus ATS detection, centralized slug hints in the ATS cache, direct job-link ATS pivots, bounded Browserless network detection, and earlier routed-surface escalation into the discovery planner.
- **v3.23:** Standardized the repo-wide versioning methodology and clarified the separation between runtime `app_version`, persisted-record `metadata.curator_version`, and document revision versions.
- **v3.22:** Added package-level `app_version` telemetry requirements for progress logs, packet traces, Gemma traces, and local Curator run payloads.
- **v3.21:** Added the centralized soft ATS hint cache, earliest-possible vanity ATS inference ladder, first accepted listing-candidate ATS pivot fallback, and cache/pivot telemetry expectations.
- **v3.20:** Added bounded multimodal planner context requirements for both planners, centralized config rules, text-only fallback behavior, and multimodal telemetry expectations.
- **v3.18:** Added sanitized planner runtime-setting telemetry to per-call LLM snapshots, including backend/model/timeout/max-output/temperature and non-secret runtime knobs in packet/Gemma traces.
- **v3.17:** Added true per-planner-call LLM telemetry for discovery-planner and full-page planner paths, including per-call token usage, usage provenance, and provider timing snapshots in packet/Gemma traces.
- **v3.16:** Added run-scoped Curator artifacts/summaries, post-routing ATS/detail rediscovery, routed-surface click guardrails, configurable MCP runtime scope with contention cooldown behavior, source-aware ATS API hybrid enrichment, and explicit PM-profile false-positive hardening.
- **v3.15:** Added effective-surface discovery across same-origin frames and open shadow roots for routed employer portals, allowed one bounded routed-surface preflight activation, and extended routed-handoff traces with effective-surface telemetry.
- **v3.13:** Added narrow employer recruiting-portal routing aliases, same-surface failed-route suppression with next-candidate retry, stronger landing-page impostor rejection for fragment-only careers-home captures, and front-door routing explainability telemetry (`routing_scope_override_applied`, `routing_score_reasons`).
- **v3.12:** Added greedy front-door routing, explicit same-surface unlock thresholds, `visited_routing_urls` loop prevention, profile-fed routing regex/query inputs from Section 14, planner-blocked recovery override, and scoped post-routing recollection.
- **v3.11:** Added WAF interception and alternate-board recovery, board-entry routing before generic discovery, ATS interception from discovered links and deep-state signals, SPA/modal-safe dedupe identity, cross-origin iframe extraction flags, stronger non-job/article authentication, SearXNG-only board recovery with provider jitter, Workday micro-WAF guarding, and exact-or-estimated token telemetry.
- **v3.10:** Added preflight visibility refresh, explicit `preflight` vs `invalid` vs `ineffective` semantics, post-action surface validation, search-result-scoped recollection, and expanded discovery telemetry requirements.
- **v3.9:** Added bounded extended `career_page` discovery, interleaved deterministic plus LLM navigation rules, explicit underperforming-page semantics, and discovery observability requirements.
- **v3.8:** Clarified the actual Curator-to-strategist pipeline, made L0 seniority fully profile-neutral, and documented native-or-unknown token telemetry including Claude CLI JSON usage when available.
- **v3.7:** Clarified Curator-vs-L0-vs-strategist stage boundaries, tightened weighted scoring so seniority requires include support and `balanced` requires positive score, expanded unsupported-family penalties, and moved `flagged_companies` out of L0 into downstream rules context.
- **v3.6:** Replaced heuristic title-overlap relevance with deterministic weighted scoring, documented exact signal weights and thresholds, and added score-level provenance to packet and benchmark traces.
- **v3.5:** Added profile-driven Curator relevance prefilter requirements, Section 14 JSON authority, the `sync-career-logic` helper contract, and the separation between prose strategy guidance and deterministic L0/runtime fields.
- **v3.4:** Added Shopify-style listing sanitization requirements, stronger discovered-page validation rules, and listing-filter observability expectations.
- **v3.3:** Added profile-scoped active-run lock requirements, blocking vs warning behavior, stale-lock replacement, and emergency bypass guidance for browser-backed Curator commands.
- **v3.2:** Added benchmark packet-type guidance, planner failure observability requirements, landing-page rejection rules, and MCP-first `career_page` routing expectations.
- **v2.9:** Added conditional planner-escalation rules for `career_page` detail pages, canonical recovered-URL persistence requirements, and exact-or-estimated telemetry coverage semantics.
- **v2.8:** Added split MCP/Browserless browser policy, Browserless profile-path requirements, two backend fallback attempts, two-query Google fallback, bot-detection logging, benchmark surface updates, and planner default `gemma_planner_max_steps = 4`.

## 1. Purpose

The Curator is the ingestion layer of Career Agent. Its responsibility is to discover and extract job listings and to persist them to disk in a form that can be deterministically normalized by downstream Python stages. In practical terms, the Curator is responsible for disciplined collection rather than interpretation.

The Curator LLM operating contract lives in `Curator Agent/curator_instructions.md`. That file is the source of truth for the browser-facing Curator behavior, including DOM extraction rules and LinkedIn handling.

Repo-wide version semantics live in [docs/versioning.md](/path/to/career-agent/docs/versioning.md). This PRD should not redefine app-version, persisted-record, or document-version policy independently.

### Multimodal Planner Context

- Planner context remains text-first and must continue to include the existing structured text state.
- v1 multimodal scope is strictly bounded to a current/previous image pair.
- Multimodal planner input applies to both planner paths:
  - the main full-page/navigation planner
  - the bounded discovery planner
- Multimodal support is a runtime capability decision, not a profile rule.

```mermaid
flowchart TD
    A["Browser state"] --> B["Structured text context"]
    A --> C["Current viewport screenshot"]
    C --> D{"Previous planner state exists?"}
    D -- Yes --> E["Previous screenshot"]
    D -- No --> F["No previous screenshot"]
    B --> G{"Backend/model supports multimodal?"}
    E --> G
    F --> G
    G -- Yes --> H["Planner call with text + images"]
    G -- No --> I["Planner call with text only"]
```

### Unified Provider and ATS Detection

- Frontend-provider detection is triage, not source of truth. It may identify Phenom, Eightfold, Beamery, Paradox, Avature, SuccessFactors, or PeopleSoft / Oracle HCM portal families before the ATS is known.
- ATS detection must stay layered: direct ATS URL, cache hint, provider fingerprint, static ATS leak, bounded network evidence, post-route ATS recovery, direct job-link ATS evidence, then first accepted listing-candidate ATS evidence.
- Slug extraction may come from ATS URLs, direct detail URLs, `og:url`, JSON-LD, Greenhouse board tokens, Workday hostname/portal structure, embedded apply links, or bounded network payload excerpts.
- Direct job-detail links may trigger an early ATS pivot only when they reveal a supported ATS and enough information to reconstruct the board/index API or Workday session route.
- Passive network observation is detection-only, bounded, Browserless-first, and non-persistent by default. Raw captures still do not belong in repo-tracked output files.
- `PSHREXTP` / `HRS_HRAM` portal-family matches are browser-first routed surfaces. They should prefer same-origin iframe extraction plus one bounded `Search Jobs` activation before generic routed-surface fallback.

The Curator:

- may be manual, agent-assisted, or externally automated
- may also run through the Playwright MCP-backed `career-agent curate-local` path
- must remain read-only with respect to applications
- must preserve freshness and dedup guarantees
- must not perform strategist scoring or ranking
- must keep run-state and dedupe logic in deterministic Python helpers rather than model context

## 2. Primary Requirements

### 2.1 Output Contract

The target internal contract is `raw_batch_v2`, but direct curator output may remain legacy-compatible during migration.

Allowed output shapes:

- preferred: HLD-style per-job JSON with deterministic `artifacts.identity` and `artifacts.capture` fields
- transitional: legacy HLD-style per-job JSON that can be normalized downstream

Non-negotiable output requirements:

- one file per ingested job under `data/raw/jds/`
- stable canonical identity derived from source slug, source-local external id, normalized job URL, and fallback fingerprint
- full raw job description
- raw description provenance fields (`raw_description_source`, `raw_description_chars`, `raw_description_capture_notes`) for new curator output
- sufficient metadata to normalize into canonical v2
- compact final task summaries instead of giant echoed JD payloads

### 2.2 Persistence and Recovery

The Curator must:

- write each job atomically
- update the active profile's processed-id registry immediately after each successful write through deterministic Python helpers
- honor the active profile's freshness keys when present
- support safe restart without reprocessing already-saved jobs
- keep full JD bodies on disk and out of final model responses to avoid output-token exhaustion
- support exact-target same-run repair for Curator-fixable quarantines only
- emit run-scoped text/JSONL logs, a sidecar run manifest, and a per-profile run summary keyed by `run_id`
- allow one aggregate multi-profile run summary for benchmark/diversity loops that intentionally share a `run_id`

### 2.3 Deterministic Downstream Compatibility

The Curator is upstream of deterministic Python stages and must preserve the fields needed by them:

- source and company information
- title and location fields
- salary signals
- seniority signals
- raw description
- raw description provenance
- job URL
- clearance and hiring-eligibility signals where available

The Curator may use models to assist with navigation or metadata extraction, but it must not author or rewrite canonical JD body text. AI is used here as an execution aid rather than as a substitute for source capture. If a model generates or rewrites the body, the record must be explicitly marked and will be quarantined downstream.

### 2.4 Helper-Driven Execution

Navigation may remain agentic, but these responsibilities are deterministic Python helpers:

- run-context packet generation
- pre-detail dedupe/freshness checks
- identity normalization
- file naming and record shaping
- registry updates and alias merging
- event logging and curator-manifest updates

This keeps both manual and scheduled runs token efficient by removing full registry state and long-lived run bookkeeping from chat context.

The same helper layer also supports exact-target retry overwrites for recuration, so repair runs stay narrow without reintroducing direct file writes or registry edits in model context.

Browser-backed helper commands must also honor a profile-scoped active-run lock so two Curator runs do not compete for the same shared browser/profile state. Context-preparation helpers may warn about an active lock, but browser-backed execution must block by default.

### 2.5 DOM-First Local Curator Requirements

For Playwright MCP-backed local runs:

- DOM extraction remains source-of-truth capture
- `main`, `article`, or a known ATS wrapper must be verified before description extraction
- expansion controls such as `Show more` and `See more` must be clicked before capture when present
- expansion must be confirmed through DOM mutation, not assumed
- if the primary selector fails, fallback must scan standard ATS containers before escalating
- boilerplate, nav chrome, cookie text, and sidebar content must be rejected as JD bodies
- the Curator uses a hybrid model:
  - deterministic ATS extraction first
  - Gemma 4 as a bounded navigation planner for unknown, SPA-heavy, or failed flows
  - Playwright MCP as the primary executor for direct job-detail URLs
  - Browserless v2 as the primary executor for navigation-heavy flows such as LinkedIn, search results, and employer-site traversal
- `career_page` detail pages with a canonical detail URL, complete title/company metadata, and a valid full description must not escalate to Gemma
- `career_page` surfaces must classify blocked vs landing vs board/search/detail before generic harvesting; blocked landing pages stop normal DOM execution and enter bounded alternate-board recovery
- nav-dominant or relevance-empty landing pages must try deterministic front-door routing before page-wide link harvesting
- deterministic front-door routing is ordered and greedy: ATS target -> strong board-entry control -> profile-aligned category/disciplines pivot -> generic harvest
- front-door route scoring must evaluate all visible candidate nodes before choosing the top eligible route
- profile-specific category/disciplines behavior must be injected through Section 14 routing fields rather than hardcoded in engine logic
- same-surface unlock controls must succeed only on explicit DOM mutation: `>= 3` additional visible `<a>` tags inside `main` or a newly visible `[class*="job"]` container within `3000ms`
- packet-local `visited_routing_urls` memory must suppress revisiting already-routed board-entry/category targets
- ATS/API interception must be able to pivot from discovered links, current URL, iframe URLs, and hidden hydration/config state rather than only the original packet target
- ATS JSON normalization must recover provider-specific nested location and remote metadata before validation, especially for Ashby and Lever payloads
- `career_page` listing discovery must apply the active profile's Section 14 JSON relevance rules before detail-page navigation
- product-oriented profile relevance must treat exact PM-family phrases as stronger than loose token overlap, must ignore ambiguous fragments such as isolated `technical`/`systems`, and must not allow seniority alone to rescue off-family titles
- `career_page` listing discovery must continue within the same packet/session when the first discovered batch is exhausted by relevance filtering and more employer-site navigation affordances remain
- default extended-discovery budget is `10 -> 20 -> 30` candidates, with at most `4` navigation actions and `3` profile-derived employer-site search queries per packet
- before a chosen discovery action is judged invalid, run one preflight visibility-refresh cycle with at most `2` steps; each step clicks a visible reveal-only control first, otherwise scrolls `80%` of the viewport height
- bounded navigation actions must be classified as `effective`, `ineffective`, or `invalid`; `preflight` is a separate refresh phase and does not consume the main action outcome slot
- after `use_search_field`, recollect candidate links from the filtered result surface before falling back to whole-page DOM collection
- after routed navigation or same-surface unlock, reclassify the surface as detail-like vs board-like and rerun ATS/detail recovery before generic listing fallback
- routed-surface discovery must prefer `main` / list / grid / search-result scoped collection before global fallback
- generic whole-page fallback is only allowed from listing-like surfaces; a misrouted non-listing employer page must not trigger global site-navigation harvesting
- bounded click actions must reject privacy/legal/help/footer-like destinations unless the current surface is already validated as detail-like
- invalid or no-op discovery actions must be suppressed within the packet so the same category/search/navigation target is not retried indefinitely
- same-surface board-entry clicks that fail to unlock a materially different surface must be suppressed as failed routes before the next best route is attempted
- brand-matched employer recruiting portals on sibling hosts/domains may count as valid routing targets when the host still clearly belongs to the employer and behaves like a recruiting surface
- a successful routed board-entry transition must record handoff state (`routing_handoff_result`, `routing_surface_changed`, post-navigation URL/title, selected-route reasons) and prefer listing discovery first unless the new page is clearly detail-like
- Curator title relevance is listing-card triage only; strategy or company-risk judgment that is not a true hard exclusion must remain downstream
- the profile-driven relevance prefilter must be deterministic, lightweight, and auditable; it must not require an LLM
- balanced mode keeps ambiguous titles and skips only clear mismatches
- missing location alone must not escalate unless visible text indicates the location is recoverable
- if navigation or bounded board recovery lands on a better detail page, that recovered URL becomes the persisted `job_url`
- API captures that fail only on recoverable quality issues such as `description_too_short` or `missing_recoverable_location` may attempt one browser detail-enrichment pass before final rejection
- careers-home and fragment-only careers-home pages remain invalid unless they expose strong detail identity signals
- discovery execution may override a planner decision that targets a known-failed routing/discovery action, preferring bounded `scroll` and then `stop`
- the planner may assist with navigation and metadata recovery, but it may not invent or summarize the JD body
- planner actions are bounded to safe browser primitives such as navigate, click, wait, snapshot, extract, run-code inspection, `external_search`, and mark-blocked
- bounded SearXNG board recovery is capped at two employer-board queries per packet and is used only after blocked-surface or on-page recovery failure
- planner-blocked `career_page` packets must run one bounded blocked-page recovery override before final blocked persistence
- repeated-state detection and step budgets are mandatory so the planner fails closed instead of looping indefinitely
- Gemma-invoked packets must emit structured trace artifacts so maintainers can mine repeated deterministic failure patterns
- planner trace artifacts must preserve both packet-level aggregate token usage and true per-call LLM usage snapshots for discovery-planner and full-page planner invocations
- per-call planner snapshots must include sanitized runtime settings so model/runtime changes can be correlated with cost and planner-quality regressions
- profile relevance skips must be observable separately from URL sanitization skips
- the default planner step bound must be calibrated empirically through a representative benchmark sweep rather than chosen arbitrarily
- LinkedIn requires extra stale-pane checks, modal dismissal, Browserless-backed authenticated browsing, and block-on-auth behavior

### 2.6 Extended Discovery Decision Cycle

The `career_page` extended-discovery loop is bounded and must terminate. With current defaults:

- maximum discovery rounds per packet: `3`
- round budgets: `10 -> 20 -> 30`
- maximum bounded discovery actions per packet: `4`
- maximum preflight steps per decision cycle: `2`
- maximum employer-site search queries per packet: `3`

This means the Curator does **not** run an unbounded navigation loop. Preflight refresh is separate from true navigation actions and does not consume the main action budget. Front-door routing takes at most one routed action before first recollection, blocked recovery override runs at most once per packet, and WAF recovery, ATS pivots, Workday recovery, and SearXNG board lookup are all single-pass and non-recursive.

#### Packet-Level Flow

#### Front-Door Recovery Order

```mermaid
flowchart TD
    A["Load `career_page` target"] --> B{"Blocked or challenge page?"}
    B -- Yes --> C["Run bounded SearXNG board recovery (max 2 queries)"]
    C --> D{"Recovered board target?"}
    D -- Yes --> E["Pivot to ATS API or Workday browser adapter if the recovered target matches one"]
    D -- No --> H["Stop: blocked_waf_unrecoverable"]

    B -- No --> I{"Current page already valid detail page?"}
    I -- Yes --> J["Capture directly"]
    I -- No --> K{"Landing page / nav-dominant surface?"}
    K -- Yes --> L["Greedy front-door routing: ATS -> board-entry -> category"]
    L --> M{"Selected route is same-surface unlock?"}
    M -- Yes --> M1["Click without navigation wait; require explicit DOM mutation within 3000ms"]
    M -- No --> M2["Navigate/click to routed target"]
    M1 --> N["Run deep-state ATS extractor and scoped recollection"]
    M2 --> N
    N --> O{"Hidden or discovered ATS target found?"}
    O -- Yes --> E
    O -- No --> P["Proceed to bounded listing discovery"]
    K -- No --> P
```

```mermaid
flowchart TD
    A["Planner returns mark_blocked on `career_page`"] --> B["Do not finalize blocked yet"]
    B --> C["Run bounded SearXNG recovery override (max 2 queries)"]
    C --> D{"Recovered ATS or employer-board target?"}
    D -- Yes --> E["Clear in-memory blocked outcome, set recovery_override_applied, overwrite working target"]
    E --> F["Resume ATS/API or browser flow on recovered target"]
    D -- No --> G["Finalize blocked result"]
```

```mermaid
flowchart TD
    A["Start discovery round (budget = 10, then 20, then 30)"] --> B["Collect candidate links from current page surface"]
    B --> C{"Any new candidates?"}
    C -- Yes --> D["Run title relevance filter"]
    D --> E{"Any relevant survivors?"}
    E -- Yes --> F["Open/capture detail pages"]
    F --> G{"Any valid capture?"}
    G -- Yes --> H["Stop: relevant_candidates_found"]
    G -- No --> I["Continue candidate processing"]
    E -- No --> J["Underperforming decision cycle"]
    C -- No --> J

    J --> K["Choose one bounded navigation action"]
    K --> L{"Outcome effective?"}
    L -- Yes --> M["Recollect candidates"]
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
    A["Underperforming page state detected"] --> B["Choose one bounded action"]
    B --> C{"Action executable immediately?"}

    C -- Yes --> D["Execute action"]
    C -- No --> E["Run preflight visibility refresh"]

    E --> E1["Up to 2 low-cost steps"]
    E1 --> E2["Each step: click visible reveal-only control first"]
    E2 --> E3["Otherwise scroll 80% of viewport height"]
    E3 --> F["Rebuild visible context and replan once"]

    F --> G{"Replanned action executable?"}
    G -- No --> H["Outcome = invalid"]
    G -- Yes --> D

    D --> I["Compare pre-action vs post-action discovery surface"]
    I --> J{"Material surface change?"}
    J -- Yes --> K["Outcome = effective"]
    J -- No --> L["Outcome = ineffective"]

    K --> M["Recollect candidates from new surface"]
    H --> N["Return to bounded action loop or round control"]
    L --> N
    M --> N
```

#### State Definitions

- `preflight`: a visibility-refresh phase only; it is not itself a discovery action outcome
- `invalid`: the chosen action could not be executed, even after preflight
- `ineffective`: the action executed, but the discovery surface did not materially change
- `routing_same_surface_unlock`: a successful front-door route that changed the DOM without full page navigation
- `effective`: the action executed and changed the discovery surface enough to justify recollection

#### Search-Specific Rule

After `use_search_field`, recollection must:

1. prefer links from the filtered search-results surface
2. fall back to global page-wide link harvesting only if scoped results are unavailable

Ineffective search queries must not be retried indefinitely in the same packet. After repeated ineffective search attempts, the Curator must prefer category navigation, continuation controls, or stop.

## 3. Supported Run Modes

### Scheduled / broad scan
- iterate configured company and LinkedIn sources
- use compact source/query packets rather than reloading the full search configuration in every worker
- ingest matching roles
- write per-job files incrementally

### Manual ingestion
- ingest a single job URL or company careers page
- allow `priority` tagging
- preserve the same data contract as scheduled runs

Manual mode is first-class and remains supported in v2.

### Local Playwright ingestion
- runs through `career-agent curate-local`
- uses Playwright MCP for browser execution and Ollama-compatible backends for model calls
- keeps deterministic ATS extraction as the first pass on known site families
- escalates to Gemma-planned navigation when deterministic extraction is incomplete or the site is custom / SPA-heavy
- remains helper-driven for precheck, persistence, and finalization
- must not regress or replace the manual/external Curator path

### Step-cap benchmark calibration
- runs through a dedicated benchmark command over LinkedIn plus representative Workday, Greenhouse, Lever, and Ashby detail pages
- records live benchmark URLs in the benchmark artifact for that run date
- sweeps multiple planner step caps and compares salvage rate, token cost, runtime, and loop behavior
- reports token metrics as exact-or-estimated and must expose whether counts are native, locally estimated, or unavailable rather than counting unknown usage as zero
- uses the smallest cap near best-observed success as the default planner bound

## 4. Scope Boundaries

In scope:

- discovery
- navigation
- extraction
- dedup awareness
- incremental persistence
- source failure logging
- deterministic identity and provenance enforcement

Out of scope:

- salary estimation
- strategist scoring
- report generation
- application submission

## 5. v2 Architectural Alignment

The Curator now operates inside a broader dual-mode architecture:

- deterministic normalization and L0 filtering are always downstream Python stages
- the strategist may be manual or automated
- curator implementation can change without changing downstream contracts
- local browser navigation is now explicitly split into:
  - Gemma planner for bounded next-action decisions
  - Playwright MCP executor for browser actions
  - deterministic Python helpers for run bookkeeping and persistence

This means the Curator must optimize for **contract stability**, not for owning more logic.

## 6. Acceptance Criteria

- Curator output can be normalized into canonical `raw_batch_v2`
- ingestion-quality quarantine can exclude bad JD bodies before downstream filtering without breaking the run
- dedup and freshness controls prevent wasteful re-ingestion
- partial runs are recoverable
- manual ingestion and scheduled ingestion share the same persistence rules
- manual/external Curator runs remain supported even when the Playwright MCP-backed local mode is enabled
- known ATS pages succeed without requiring Gemma planner intervention
- recoverable ATS API captures can be salvaged through one bounded browser detail-enrichment pass without weakening hard validation for non-recoverable failures
- unknown or failed flows can escalate to Gemma-planned navigation without changing the persistence contract
- Gemma-invoked packets produce trace artifacts suitable for deterministic-rule review
- planner step bounds are chosen through benchmark calibration, not intuition alone
- downstream compile/filter stages can run without manual repair
- duplicate collapse happens before strategist in the normal path, with residual duplicates surfaced in a dedicated report artifact
- two Curator runs on the same date but different `run_id`s do not mix logs, manifests, or summaries

## 7. April 2, 2026 Addendum

### 7.1 Profile-Aware Curator Context

Curator now resolves an active profile and reads that profile's `career_logic.md` for:

- tier registry
- LinkedIn search configuration
- machine-parseable L0 rules

### 7.2 Profile-Scoped State

Curator logging, manifests, run-context staging, and helper-owned dedupe/freshness state are now profile-scoped.

Raw JD storage remains shared, so compile can continue building a shared raw inventory.

### 7.3 CLI Profile Selection

These curator-adjacent commands now accept `--profile`:

- `prepare-curator-run`
- `curator-precheck`
- `persist-curated-job`
- `finalize-curator-run`
- `summarize-curator-run`
- `run`

If no override is given, the system uses the configured default profile.

Profile-scoped paths are now the primary operating model:

- `data/staging/<profile_slug>/...`
- `data/manifests/<profile_slug>/...`
- `logs/<profile_slug>/...`
- `data/<profile_slug>/processed_ids.json`
- `data/<profile_slug>/fresh_keys.json`

Curator run artifacts inside those directories are run-scoped, for example:

- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run.log`
- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run.jsonl`
- `data/manifests/<profile_slug>/<DATE>_<RUN_ID>_curator_run_manifest.json`
- `logs/<profile_slug>/<DATE>_<RUN_ID>_curator_run_summary.json`

Root-level processed-id and freshness files are legacy compatibility only.
