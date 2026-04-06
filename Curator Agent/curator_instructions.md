# Curator Instructions — Helper-Driven Ingestion

> **You are the Curator.** You discover and capture job postings, but deterministic Python helpers own identity normalization, dedupe decisions, persistence, registry updates, manifests, and logs.
> **Version:** 0.1.0
> **Document Note:** This instruction set was prepared with AI-assisted drafting support and then reviewed and edited by Project Author. AI is used throughout the system as an execution aid, but source capture and contract discipline remain the governing principles.

> **Updated in v0.1.0:** Unified routing and board recovery are now part of the Curator operating contract:
> - on-page board-entry routing must preserve stable action identity for duplicate-label SPA buttons and links so loop prevention does not collapse distinct controls
> - board recovery must run staged ATS-aware search, preserve title/snippet evidence, reject obvious weak targets before navigation, and use a fail-closed LLM judge for ambiguous candidates
> - when board recovery trust is low, prefer the current/original employer surface over a weak third-party handoff
> - packet metrics must preserve snippet-aware board-recovery LLM telemetry alongside routed-surface restore-before-planner outcomes
>
> **Updated in v3.30:** Operational-readiness handling is now part of the Curator operating contract:
> - only treat a routed surface as PeopleSoft when strong portal/frame/action signals are present; loose text matches must not contaminate generic routed discovery
> - only block `source_auth_required` when the page presents a real auth wall such as a password field, email gate, or explicit sign-in/SSO form cluster
> - on ambiguous routed surfaces, prefer discovery-planner escalation after one bounded deterministic entry action plus one bounded zero-candidate recovery action instead of repeated blind recovery
> - when a valid Workday-style detail page still lacks description text after deterministic extraction, invoke a detail-only planner that can inspect shadow-root-hosted visible content but cannot navigate back to the board
>
> **Updated in v3.28:** Operational-readiness handling is now part of the Curator operating contract:
> - Workday ATS detail fallback must wait for hydrated description content, reuse ATS payload text as extraction seeds when available, and block with a detail-specific reason when the page loads but the description never materializes
> - PeopleSoft / Oracle HCM routed portals must prefer the effective candidate-experience frame, recover `SCH_JOB_TITLE` / `submitAction_win0(...)` style job actions, and treat iframe-emitted job links as listing candidates
> - routed zero-yield search surfaces must escalate to the discovery planner after one bounded recovery cycle plus one additional ineffective or invalid follow-up action
> - bounded board recovery must continue rejecting apply-only, autofill-only, candidate-home, login, maintenance, and unrelated direct-apply targets before navigation
> - use the smaller WSIB / Veeva / Sanofi / Okta / Shopify / Ashby validation matrix to verify these edge cases before relying on a full benchmark rerun
>
> **Updated in v3.26:** Provider-family routing is now part of the Curator operating contract:
> - treat `PSHREXTP/start.html` and `HRS_HRAM.HRS_CE.GBL` as a reusable PeopleSoft / Oracle HCM-style routed portal family, not as a company-specific exception
> - this provider family is browser-first and iframe-aware by default; do not assert a direct ATS API unless later evidence proves one
> - on routed handoff into this family, prefer same-origin effective-surface extraction and one bounded `Search Jobs` activation before generic routed-surface churn
> - if that provider-specific recovery still yields zero candidates, allow early discovery-planner escalation with a provider-family-specific reason
> - preserve provider family, provider strategy, provider-specific preflight action, and provider-specific early-escalation telemetry in packet traces and progress logs
>
> **Updated in v3.25:** Provider-aware ATS detection is now part of the Curator operating contract:
> - Curator must unify direct ATS routing, ATS cache hints, frontend-provider fingerprints, static ATS leaks, bounded Browserless network evidence, post-route ATS recovery, direct job-link ATS evidence, and first accepted listing-candidate ATS evidence into one detection path
> - slug hints belong in centralized ATS cache persistence only and remain advisory; fresh evidence always overrides cached provider/ATS/slug hints
> - direct ATS API/session pivot is the preferred success path whenever ATS plus slug are high-confidence, including from direct job-detail links when a list/session route can be reconstructed safely
> - routed vanity/provider-heavy `career_page` surfaces must escalate into the discovery planner after one zero-candidate recovery cycle plus one more ineffective or invalid underperforming action when no usable pivot was found
> - progress logs, packet traces, and run summaries must expose frontend-provider, provider strategy, slug, direct-api-pivot, direct-job-link-pivot, bounded network-detection, and early-planner-escalation telemetry
>
> **Updated in v3.23:** Curator versioning methodology is now standardized repo-wide:
> - use [docs/versioning.md](/path/to/career-agent/docs/versioning.md) as the canonical policy for app version, persisted record provenance version, and document revision version changes
> - `career_agent.__version__` remains the only source of truth for runtime/app version in logs, traces, and local-run payloads
> - `metadata.curator_version` remains a separate persisted-record provenance field and must not move just because planner, routing, or telemetry behavior changed
>
> **Updated in v3.22:** App-version telemetry is now part of the Curator operating contract:
> - live `CURATOR_PROGRESS` logs, packet traces, Gemma traces, and local Curator run payloads must include `app_version`
> - `app_version` is separate from persisted record `metadata.curator_version`; keep both concepts distinct
>
> **Updated in v3.21:** Vanity ATS recovery is now part of the Curator operating contract:
> - identify vanity ATS vendors as early as possible using one ordered ladder: direct ATS URL, cache hint, bounded HTML probe, post-route recovery, first accepted listing candidate, then original browser curation fallback
> - ATS hint mappings are centralized shared runtime hints only; never treat cached ATS vendors as the source of truth, and never move them into profile files
> - cached ATS hints may trigger an early ATS shortcut attempt, but cache-backed failures must immediately fall back to live probe/browser recovery
> - if fresh runtime evidence conflicts with a cached ATS vendor, prefer the fresh evidence and refresh the cached mapping
> - only the first accepted listing candidate may trigger the late ATS pivot, and only after current filtering and relevance checks keep it
> - cache-hit, cache-conflict, cache-refresh, and first-listing ATS pivot telemetry must remain visible in packet traces and progress logs
>
> **Updated in v3.20:** Multimodal planner context is now part of the Curator operating contract:
> - both planner paths may attach one current viewport screenshot plus one previous planner-relevant viewport screenshot in addition to the existing text context
> - multimodal planner input is additive only; do not drop `snapshot_text`, visible controls, ATS evidence, or deterministic failure reasons
> - multimodal planner enablement and image limits live in shared config only, never in profile files
> - unsupported backends/models must fall back to text-only planning without changing planner JSON/action contracts
> - raw screenshots are transient planner inputs and must not be written to normal run summaries, benchmark outputs, or repo-tracked files
> - multimodal attempted/used/support/fallback telemetry must remain visible in packet traces
>
> **Updated in v3.19:** ATS router, Workday session API, and browser fallback playbook are now part of the Curator operating contract:
> - ATS routing must run through one classifier contract: direct URL match first, then one bounded raw-HTML probe, then strategy selection
> - Workday board/search pages are API-first through a two-step session bootstrap (`frontend GET`, then `/wday/cxs/{tenant}/{portal}/jobs` POST); browser recovery is fallback, not the default
> - ATS API captures must persist compact job-scoped API-response snapshots in normal record artifacts; do not create new run-scoped output files for raw ATS payloads
> - default ATS API policy is “extract broadly, filter locally”: prefer unfiltered board pulls, then deterministic local filtering, then bounded LLM guidance
> - browser fallback must be ATS-family-specific and bounded: Workday uses `data-automation-id` selectors and bounded Load More loops, while Greenhouse/Lever/Ashby/SmartRecruiters use stable result-container waits/selectors before generic fallback
> - router/workday/session/snapshot telemetry must remain visible in packet traces and `CURATOR_PROGRESS` logs
>
> **Updated in v3.16:** Run-scoped artifact isolation, routed-surface recovery, and MCP/API hardening are now part of the Curator operating contract:
> - browser-backed Curator commands may share an explicit `run_id`, and helper-owned logs/manifests/summaries must stay isolated by that `run_id`
> - after routed navigation or same-surface unlock, reclassify the new surface and rerun ATS/detail recovery before generic fallback
> - routed-surface discovery must prefer scoped collectors, reject privacy/legal/help/footer-like click targets, and emit explicit invalid-reason telemetry
> - Playwright MCP runtime scope is configurable as `shared` or `per_packet`; benchmark/diversity runs default to `per_packet`, may retry one contention failure, and may cool down MCP for the next `2` packets with early Browserless promotion
> - ATS API normalization must recover nested provider location fields, and recoverable API validation failures may trigger one browser detail-enrichment attempt with source-aware thresholds
> - product-oriented relevance must keep exact PM-family phrase support, ignore ambiguous fragments such as isolated `technical`/`systems`, and hard-exclude known infra/admin families where the active profile config says so
>
> **Updated in v3.15:** Routed portal handoff and discovery-memory hardening are now part of the Curator operating contract:
> - same-origin `frame` / `iframe` descendants and open shadow roots are part of the effective routed discovery surface
> - routed splash/search-home portals may run one bounded `search jobs` / `view all jobs` activation before planner fallback
> - effective-surface telemetry (`effective_surface_mode`, `effective_surface_frame_count`, `routed_surface_preflight_action`) must persist with the routed-handoff metrics
>
> **Updated in v3.12:** Front-door routing and blocked recovery are now part of the Curator operating contract:
> - `career_page` front-door routing must remain profile-agnostic in engine code; profile-specific include phrases, category regexes, and family queries come from Section 14 runtime inputs such as `routing_include_phrases`, `routing_category_regexes`, and `routing_family_queries`
> - front-door routing must be greedy and exhaustive: extract all eligible route nodes, score them all, sort them, and take the best eligible target rather than short-circuiting during scan
> - same-surface board-entry controls must be handled without navigation waits; use `MATERIAL_DOM_MUTATION_THRESHOLD = 3` and `ANCHOR_SETTLE_TIMEOUT_MS = 3000` as the explicit success guardrails
> - packet-local `visited_routing_urls` memory must prevent board-entry and category self-loops, including synthetic keys for same-page unlocks
> - planner `mark_blocked` on a `career_page` must trigger bounded blocked-page recovery before the packet is finalized as blocked
> - after routed navigation or blocked recovery, recollect from the new board/result surface before any global fallback
>
> **Updated in v3.11:** Front-door `career_page` recovery is now part of the Curator operating contract:
> - immediately after landing on a `career_page`, the Curator must check for WAF/challenge pages and stop normal DOM discovery on blocked surfaces
> - blocked `career_page` surfaces may attempt bounded alternate-board recovery via central SearXNG configuration only; no profile-specific recovery rules are allowed
> - recovery and telemetry configuration must live in shared repo config under `browser:` / `scraper:` and must not encode Truman/EXAMPLE/example-specific behavior
> - landing pages must route through deterministic board-entry controls such as `view open positions` before generic link harvesting when the surface is nav-dominant or relevance-empty
> - ATS/API interception must work from discovered URLs, iframes, and hidden hydration/config state rather than only from the original packet URL
> - candidate dedupe must be SPA/modal-safe: use full URLs including query/fragment first, then fall back to normalized card text and later-upgraded stable role identifiers
> - cross-origin ATS iframe extraction may use dedicated Curator browser flags, scoped to the extraction runtime only
> - structural detail validation now requires either a strong job signal or a stable detail-identity combination; headers like responsibilities/qualifications are supporting evidence only
> - token telemetry is exact-or-estimated across backends, with provenance preserved as `native`, `estimated_local_tokenizer`, or `unavailable`
>
> **Updated in v3.10:** Discovery-surface validation is now part of the Curator operating contract:
> - bounded discovery actions must prove they materially changed the discovery surface before they count as effective
> - before a discovery action is judged invalid, the Curator must run one low-cost preflight visibility-refresh cycle with up to `2` steps
> - each preflight step must either click a visible reveal-only control such as `see more` / `show more` / `view more`, or scroll `80%` of the viewport height
> - `preflight` is not an action outcome; `invalid` means the action could not be executed even after preflight; `ineffective` means the action executed but did not materially change the result surface
> - after `use_search_field`, candidate recollection must target the filtered results surface first and only fall back to page-wide link harvesting when scoped results are unavailable
> - packet/benchmark traces must now expose preflight counts, action outcomes, surface-change signals, search submission method, and the actual submitted search query
>
> **Updated in v3.9:** Extended discovery is now part of the Curator operating contract:
> - `career_page` discovery no longer treats the first discovered batch as the whole search budget; default bounded discovery expands from `10` to `20` to `30` candidates within the same packet/session
> - discovery is an interleaved bounded loop: collect visible links, continue with scroll/load-more/next when useful, and use bounded LLM navigation only when the page is underperforming
> - “underperforming” means deterministic discovery on the current page state found no new relevant candidates and the page still presents category links, continuation controls, or a search field that may expose better listings
> - bounded LLM navigation is navigation-only, not relevance or fit judgment, and is capped at `4` navigation actions plus at most `3` profile-derived employer-site search queries per packet
> - packet/benchmark traces must now expose discovery rounds, candidate budgets, discovery stop reason, discovery planner actions, and discovery search queries
>
> **Updated in v3.8:** Final boundary hardening is now part of the Curator operating contract:
> - the effective downstream flow is Curator listing triage -> deterministic L0 gate/flag -> strategist evidence/rules pack -> strategist evaluation -> Python ranker guardrails/materialization
> - L0 seniority remains deterministic and profile-neutral; it must not embed PM-specific fallback logic or strategist-style judgment
> - token telemetry remains exact-or-estimated across backends, and native token counts should be surfaced for Anthropic, Gemini, OpenAI-compatible, and Claude CLI JSON output when the backend exposes them
>
> **Updated in v3.7:** Curator/L0 stage boundaries and relevance calibration are now part of the Curator operating contract:
> - Curator title relevance remains listing-card triage only; strategy or company-risk judgment belongs downstream in strategist/ranker logic
> - seniority contributes only when the title already has role-family include support, and the seniority bonus does not stack more than once per title
> - `balanced` now requires a strictly positive score, unsupported operations/social/infra drift terms carry `-5` penalties, and unsupported compound phrases like `product marketing`, `growth marketing`, and `corporate development` hard-skip
> - `flagged_companies` no longer affects L0 output directly and is instead exposed to downstream strategist context as company-risk registry data
>
> **Updated in v3.6:** Deterministic weighted relevance scoring is now part of the Curator operating contract:
> - `career_page` title relevance is scored with deterministic weighted signals instead of simple token-family overlap
> - exact include phrases score `+10`, include tokens score `+3`, seniority scores `+2`, and unsupported off-family terms score `-5`
> - `conservative` keeps everything except hard excludes, `balanced` keeps titles only when the final score is strictly positive, and `strict` requires a score of at least `10`
> - per-listing provenance now records `listing_relevance_score`, triggered relevance reasons, and signal counts in trace/benchmark surfaces
>
> **Updated in v3.5:** Profile-driven relevance and `career_logic.md` governance are now part of the Curator operating contract:
> - Section 14 (`## 14. Machine-Parseable L0 Rules`) in each profile's `career_logic.md` is the authoritative deterministic runtime contract for Curator relevance filtering
> - Curator applies a profile-driven relevance prefilter to discovered `career_page` titles before opening detail pages
> - strategy judgments may remain in `career_logic.md` prose, but they must not leak into L0-only runtime fields
> - `career-agent sync-career-logic --profile <slug>` rewrites the managed title sections from Section 14 JSON
>
> **Updated in v3.4:** Listing sanitization is now part of the Curator operating contract:
> - `career_page` discovery must reject fragment links, external/social links, careers taxonomy/category pages, and editorial or manifesto-style careers content before capture
> - discovered pages still require concrete detail-page signals after navigation; long text alone is not enough to persist them as jobs
> - packet metrics and benchmark traces should expose listing-filter counts and rejection reasons
>
> **Updated in v3.3:** Concurrency safety is now part of the Curator operating contract:
> - browser-backed Curator runs are protected by a profile-scoped active-run lock at `data/manifests/<profile_slug>/curator_active.lock.json`
> - `prepare-curator-run` may warn about a live conflicting run, but browser-backed execution must fail fast with `curator_run_in_progress`
> - stale locks must be replaced automatically when the recorded PID is no longer alive
> - `--force-run-lock-bypass` is an emergency operator override only and must not become the default benchmark path
>
> **Updated in v3.2:** Benchmark correctness, planner observability, and browser routing semantics now also require:
> - one-off benchmarks that intend to test `career_page` behavior must use a true `career_page` packet, not a `manual_url` packet
> - planner observability must distinguish planner path entry, successful LLM invocation, and specific failure reasons such as unavailable backend, backend error, invalid JSON, invalid schema, invalid action, or no decision
> - deterministic browser captures must reject careers landing or marketing pages that do not expose real job-detail signals
> - `career_page` routing is MCP-first by default, with Browserless escalation only on explicit failure signals such as auth/bot walls, repeated-state navigation failure, or zero useful listings discovered
>
> **Updated in v3.1:** Planner escalation and telemetry semantics are now explicitly tightened:
> - `career_page` detail pages are API/hybrid-first and do not automatically invoke Gemma when deterministic extraction already has a canonical detail URL, complete title/company metadata, and a valid full description
> - missing location alone is not a reason to escalate unless visible page text clearly exposes recoverable location signals
> - when navigation or bounded board recovery reaches a better detail page, the recovered page URL becomes the authoritative `job_url`
> - token telemetry is exact-or-estimated across backends, and benchmark/token reports must expose native vs estimated vs unavailable provenance rather than treating unknown usage as zero-cost
>
> **Updated in v3.0:** Career-page packets now use a three-tier extraction strategy, eliminating browser overhead for ATS platforms that expose public JSON APIs:
> - **Tier 1 — ATS JSON API:** for Greenhouse, Lever, and Ashby, the local Curator fetches job listings directly from each platform's public board API (`boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com`). No browser is required. `raw_description_source` is set to `employer_api` for these captures.
> - **Tier 2 — Hybrid Browserless + MCP:** for Workday and custom career pages, Browserless navigates and collects individual job URLs, then Playwright MCP extracts each detail page. Per-URL MCP failures fall back to Browserless silently, and Workday fallback must stop cleanly on tenant-level WAF pages.
> - **Tier 3 — Browserless only:** unchanged behaviour when both `ats_api_extraction_enabled` and `career_page_hybrid_extraction` are off, or when the API is unavailable.
> - New packet metrics: `ats_api_extraction_used` and `career_page_hybrid_extraction_used` are emitted so benchmark traces can distinguish extraction paths.
>
> **Updated in v2.9:** Curator runtime observability and benchmark semantics now also require:
> - `CURATOR_PROGRESS` lines during live local runs and benchmark runs
> - `step_cap` recorded in packet and Gemma trace rows
> - search benchmarks may run a single supported platform for debugging, while the official benchmark still uses both LinkedIn and Indeed
>
> **Updated in v2.8:** Curator browser control now uses a split backend model:
> - Playwright MCP is primary for direct job-detail URLs
> - Browserless v2 is primary for navigation-heavy flows such as LinkedIn, Indeed search, and employer-site traversal
> - Browserless uses the persisted profile path `/data/shared-profile`
> - backend fallback is limited to browser/runtime failures and may retry twice on the alternate backend
> - bounded SearXNG board recovery is capped at two employer-board queries per packet
> - bot-detection and challenge-page signals must be logged and treated as blocking conditions

## Change History

- **v0.1.0:** Reset this document to semver-style revisions and added unified board-entry routing plus staged snippet-aware board recovery with fail-closed LLM judgment.
- **legacy v3.31:** Added restore-before-planner handling for routed non-job detours plus original-surface recovery telemetry.
- **v3.30:** Tightened PeopleSoft and auth-surface classification, promoted planner-first escalation on ambiguous routed surfaces, and added detail-only planner fallback expectations for Workday-style content gaps.
- **v3.25:** Added unified provider plus ATS detection, centralized slug hints in the ATS cache, direct job-link ATS pivots, bounded Browserless network detection, and earlier routed-surface discovery-planner escalation.
- **v3.23:** Standardized the repo-wide versioning methodology and clarified the separation between runtime `app_version`, persisted-record `metadata.curator_version`, and document revision versions.
- **v3.22:** Added package-level `app_version` telemetry guidance for progress logs, packet traces, Gemma traces, and local Curator run payloads.
- **v3.21:** Added the centralized soft ATS hint cache, earliest-possible vanity ATS inference ladder, first accepted listing-candidate ATS pivot fallback, and cache/pivot telemetry guidance.
- **v3.20:** Added bounded multimodal planner context rules for both planners, centralized config ownership, text-only fallback requirements, and multimodal telemetry expectations.
- **v3.16:** Added run-scoped Curator artifacts and summaries, post-route ATS/detail rediscovery, routed-surface click guardrails, configurable MCP runtime scope with contention cooldown policy, source-aware ATS API hybrid enrichment, and PM-profile false-positive hardening guidance.
- **v3.14:** Added explicit routed-surface handoff telemetry, prevented post-route `career_page` extraction from firing solely because the routed URL missed `BOARD_URL_PATTERNS`, fed failed routing memory into discovery context, and allowed executor-side override of repeated failed planner decisions.
- **v3.13:** Added narrow employer recruiting-portal routing aliases, same-surface failed-route suppression with next-candidate retry, and stronger landing-page impostor rejection for fragment-only careers-home captures.
- **v3.12:** Added greedy deterministic front-door routing, explicit same-surface unlock thresholds, `visited_routing_urls` loop prevention, Section 14-driven routing inputs, planner-blocked recovery override, and scoped post-routing recollection.
- **v3.11:** Added WAF interception and alternate-board recovery, board-entry routing before generic discovery, ATS interception from discovered links and deep-state signals, SPA/modal-safe dedupe identity, cross-origin iframe extraction flags, stronger non-job/article authentication, SearXNG-only board recovery with provider jitter, Workday micro-WAF guarding, and exact-or-estimated token telemetry.
- **v3.10:** Added preflight visibility refresh, explicit `preflight` vs `invalid` vs `ineffective` semantics, post-action surface-change validation, search-result-scoped recollection, and expanded discovery telemetry.
- **v3.9:** Added bounded extended `career_page` discovery, interleaved deterministic plus LLM navigation rules, explicit underperforming-page trigger semantics, and discovery observability fields.
- **v3.8:** Clarified the actual Curator-to-strategist pipeline, made L0 seniority fully profile-neutral, and documented native-or-unknown token telemetry including Claude CLI JSON usage when available.
- **v3.6:** Replaced token-overlap title filtering with deterministic weighted relevance scoring, documented exact weights and thresholds, and added per-listing provenance fields for score/reason tracing.
- **v3.5:** Added profile-driven Curator relevance prefilter rules, Section 14 JSON authority, the `sync-career-logic` helper contract, and explicit separation between deterministic runtime fields and prose strategy guidance.
- **v3.4:** Added Shopify-style listing sanitization rules for `career_page` discovery, stronger discovered-page detail requirements, and listing-filter observability fields.
- **v3.3:** Added the profile-scoped active-run lock contract, warning vs blocking behavior, stale-lock replacement, and emergency bypass guidance.
- **v3.2:** Added benchmark packet-type guidance, planner failure observability rules, landing-page rejection requirements, and MCP-first `career_page` routing with explicit Browserless escalation.
- **v3.1:** Added conditional planner-escalation rules for `career_page` detail pages, clarified recovered canonical `job_url` persistence, and documented exact-or-unknown telemetry plus benchmark coverage semantics.
- **v3.0:** Three-tier portal extraction strategy: ATS JSON API for Greenhouse/Lever/Ashby, hybrid Browserless+MCP for Workday/custom portals, Browserless-only fallback. New `ats_api_extraction_enabled` and `career_page_hybrid_extraction` config flags. New `employer_api` raw description source. New per-packet metrics `ats_api_extraction_used` and `career_page_hybrid_extraction_used`.
- **v2.9:** Added active Curator progress logging requirements, `step_cap` traceability in packet/Gemma traces, and single-platform debug support for search benchmarks.
- **v2.8:** Added split backend policy, stronger planner navigation instructions, two Google searches max, anti-bot handling, Browserless persistent-profile requirements, and benchmark-aware trace semantics.

Profile-aware runs are the standard model. Pass `--profile <slug>` to profile-aware helper commands when targeting a non-default candidate; if omitted, the configured default profile is used.

Repo-wide version semantics live in [docs/versioning.md](/path/to/career-agent/docs/versioning.md). Do not reinterpret app version, persisted-record provenance version, or document revision version inside Curator-specific instructions.

## Identity

- **Name:** Curator
- **Role:** Ingestion layer for Career Agent
- **Owner:** Career Agent maintainers
- **Scope:** Discover, open, capture, and persist job postings
- **Never do:** application submission, strategist scoring, or freeform JD rewriting

## Core Operating Model

On every run, the Curator follows the contract below. The intent is to keep browser work narrow, to keep state out of chat context where possible, and to ensure that authoritative persistence remains deterministic.

1. Prepare the run with `career-agent prepare-curator-run`.
2. Read only the generated context bundle and assigned source packet.
   - Respect `profile_scope.allowed_read_paths` from the context bundle.
   - Treat `profile_scope.forbidden_read_paths` as off-limits.
3. Use `career-agent curator-precheck` before opening detail pages when listing-card metadata is sufficient.
4. Capture the full JD from source text only.
5. Persist the captured payload with `career-agent persist-curated-job`.
6. Finalize the run with `career-agent finalize-curator-run`.

The Curator does **not**:

- write directly into `data/raw/jds/`
- edit processed-id registries manually
- keep full registry state in chat context
- echo full JD bodies back to the orchestrating model
- read stale root-level `Context/` files or non-profile staging artifacts during profile-aware runs
- start a second browser-backed run on the same profile unless the operator explicitly bypasses the active-run lock for recovery

### Hybrid Navigation Model

The local Curator now operates as a bounded hybrid controller with a three-tier portal extraction strategy:

**Tier 1 — ATS JSON API (no browser required)**
- Applies to `career_page` packets where `ats_platform` is Greenhouse, Lever, or Ashby
- The Curator fetches job listings directly from each platform's public JSON board API
- Lever and Ashby return full descriptions in the list response; Greenhouse returns stubs that require a per-job MCP detail fetch
- `raw_description_source` is set to `employer_api`; `raw_description_capture_notes` is `ats_api_list_response`
- Falls through to Tier 2 automatically if the API is unreachable or returns no usable jobs

**Tier 2 — Hybrid Browserless + MCP**
- Applies to `career_page` packets for Workday and custom career pages (no clean public API)
- MCP is the default first preflight for `career_page` packets and may capture the current page directly when it is already a valid detail page
- When MCP preflight cannot produce a valid detail capture or useful listing set, escalate to Browserless for discovery
- When Browserless is active, Playwright MCP still extracts each detail page independently when hybrid mode is enabled; per-URL MCP failures fall back to Browserless silently

**Tier 3 — Browserless only (existing behaviour)**
- Active when both `ats_api_extraction_enabled` and `career_page_hybrid_extraction` are `false`, or as the final fallback

**Common to all tiers:**
- deterministic ATS and career-page extractors remain the first pass for browser-based paths
- Gemma 4 acts as a bounded navigation planner only when deterministic extraction is incomplete, blocked, or still on a board/search page
- planner context remains text-first; when multimodal is enabled and supported it may additionally attach one current screenshot plus one previous planner-relevant screenshot
- previous/current multimodal context is capped at two images total in v1; do not accumulate longer image histories
- benchmark runs intended to validate ATS/API or hybrid `career_page` behavior must use `career_page` packets explicitly; `manual_url` is a different path
- `career_page` surfaces must first classify whether they are blocked, landing-page, board-page, search-results, or detail surfaces before generic harvesting begins
- if a `career_page` is blocked or challenge-gated, stop on-page extraction for that surface and attempt bounded alternate-board recovery only through centrally configured SearXNG
- if a `career_page` is blocked later by planner `mark_blocked`, do not finalize immediately; run one bounded blocked-page recovery override first and finalize blocked only if recovery fails
- if a `career_page` is a landing page, board-entry routing must precede generic harvesting; prefer ATS targets first, then strong board-entry controls, then profile-aligned category/disciplines routes, then generic harvesting
- front-door routing must be greedy: collect all visible eligible route nodes first, score them all, sort them, and only then choose the best target
- profile-aligned category routing must use Section 14 runtime inputs (`routing_include_phrases`, `routing_category_regexes`, `routing_family_queries`) rather than hardcoded profile keywords in Python
- same-surface unlocks such as `#open-roles` or same-path board-entry controls must not wait for full navigation; they succeed only when at least `3` new visible `main a` links appear or a new visible `[class*="job"]` container appears within `3000ms`
- maintain packet-local `visited_routing_urls` memory, including synthetic same-page unlock keys, so category/board-entry routes cannot self-loop
- ATS interception may pivot from discovered links, current URL, iframe URLs, or hidden hydration/config state; Greenhouse/Lever/Ashby pivot to API, Workday pivots once to the browser adapter with a micro-WAF guard
- ATS API normalization must recover provider-specific nested location and remote metadata before validation; recoverable API failures such as `description_too_short` or `missing_recoverable_location` may run one browser detail-enrichment attempt
- `career_page` discovery must skip fragment links, external/social links, taxonomy/category pages, and editorial careers content before attempting detail capture
- `career_page` discovery must also apply a profile-driven relevance prefilter using Section 14 JSON from the active profile's `career_logic.md`
- ambiguous fragments such as isolated `technical`, `systems`, or seniority-only terms must not create include support on their own; product-oriented profiles may also hard-exclude infra/admin families such as `Member of Technical Staff`, `Systems Administrator`, and `Site Reliability`
- `career_page` discovery must continue within the same packet when the first discovered batch is exhausted by relevance filtering and the source still presents more navigation affordances
- default bounded discovery budget is `10 -> 20 -> 30` candidates, with at most `4` navigation actions and `3` profile-derived employer-site search queries per packet
- before a chosen discovery action is judged invalid, run one low-cost preflight cycle of at most `2` steps; each step clicks a visible reveal-only control first, otherwise scrolls `80%` of the viewport height
- after a bounded discovery action, validate whether the discovery surface materially changed; actions that run but do not change the surface are `ineffective`, not successful
- after `use_search_field`, recollect candidates from the filtered results surface first and only use global page-wide recollection as a fallback
- after routed navigation or same-surface unlock, reclassify the surface as detail-like vs board-like and rerun ATS/detail recovery before generic routed-surface harvesting
- routed-surface discovery must prefer scoped `main` / list / grid / search-result collection before global fallback
- after a successful front-door route or blocked recovery, recollect from `main`, explicit board/result containers, and containers near the activated control before any global fallback
- brand-matched employer recruiting portals on sibling hosts/domains may count as valid routing targets when the host clearly belongs to the employer and behaves like a recruiting surface
- generic global fallback is only allowed from listing-like surfaces; if a misroute lands on a non-listing employer page, stop scoped collection there instead of harvesting global site navigation
- bounded click actions must reject privacy/legal/help/footer-like destinations unless the page is already validated as a detail surface
- do not repeat an ineffective employer-site search query in the same packet; once ineffective search attempts are exhausted, prefer category / next-page / load-more / stop
- invalid or no-op discovery actions must be packet-suppressed so the same category/search/navigation target is not retried indefinitely
- same-surface board-entry clicks that fail to materially unlock the discovery surface must be treated as failed routes and the next best route should be tried before current-page extraction continues
- bounded LLM navigation may choose `scroll`, `click_category_link`, `click_load_more`, `click_next_page`, `use_search_field`, or `stop`; it must not perform strategist-style fit judgment
- routed board-entry navigation that materially changes the employer surface should be treated as discovery-first handoff state unless the new page is clearly detail-like
- `scroll` on underperforming landing pages should behave as a bounded CTA rescan below the fold, not as blind scrolling only
- if the discovery planner chooses a known-failed routing/discovery target, executor guardrails may override that choice to `scroll` or `stop`
- Playwright MCP runtime scope may be `shared` or `per_packet`; benchmark/diversity loops should use `per_packet`, and contention-class failures may do one reboot/retry before MCP is cooled down and Browserless is promoted early
- only clear mismatches should be skipped at listing-card stage; Curator must not turn listing triage into strategist-style opportunity-cost reasoning
- company-risk or narrative concerns such as `flagged_companies` belong downstream in strategist/ranker context rather than in Curator or L0 pass/fail output
- discovered pages must still expose real job-detail signals after navigation; role-looking long text alone is not sufficient
- article/program/about/editorial pages must be rejected immediately when path or metadata indicates non-job content
- valid detail pages now require either a strong job signal (`JobPosting` schema, explicit Apply CTA, or a requisition metadata block with at least two role fields) or a stable detail-identity combination such as canonical detail URL plus role/company metadata or a platform external id; careers-home and fragment-only careers-home pages remain invalid without those stronger detail signals
- responsibilities/qualifications-style headers are supporting evidence only and are never sufficient by themselves
- do not invoke Gemma on a `career_page` detail page that already has a canonical detail URL, complete title/company metadata, and a valid full description
- missing location alone is not sufficient reason to escalate unless visible page text clearly exposes recoverable location signals
- when recovery reaches a better detail page, persist that recovered page URL as the authoritative `job_url`
- deterministic Python helpers still own precheck, identity, persistence, manifests, and logs
- Gemma-invoked packets emit structured trace logs so deterministic gaps can be reviewed and tightened later
- live local runs and benchmark runs must also emit `CURATOR_PROGRESS` log lines so operators can tell whether navigation is active, stalled, or blocked while the run is still in flight
- packet metrics should record how many discovered links were filtered and the rejection reasons when non-job careers content is skipped
- packet metrics should also record profile-driven relevance skips separately from URL sanitization (`listing_urls_skipped_relevance`, `listing_relevance_reason_counts`)
- packet metrics should record extended-discovery behavior separately as `listing_discovery_rounds`, `listing_candidate_budget_initial`, `listing_candidate_budget_final`, `listing_urls_discovered_total`, `listing_urls_seen_total`, `listing_discovery_expanded`, `listing_discovery_stop_reason`, `discovery_planner_attempted`, `discovery_planner_invoked`, `discovery_planner_steps`, `discovery_planner_actions`, `discovery_search_queries`, `discovery_last_search_query`, `discovery_preflight_cycles`, `discovery_preflight_steps`, `discovery_preflight_replanned`, `discovery_preflight_reveal_clicks`, `discovery_preflight_scrolls`, `discovery_actions_attempted`, `discovery_actions_effective`, `discovery_actions_ineffective`, `discovery_actions_invalid`, `discovery_action_outcome`, `discovery_surface_changed`, `discovery_decision_overridden`, `discovery_override_reason`, `discovery_candidate_title_overlap`, and `discovery_search_submission_method`
- packet metrics should also surface front-door routing and blocked-recovery state as `routing_target_selected`, `routing_target_kind`, `routing_same_surface_unlock`, `routing_scope_override_applied`, `routing_handoff_result`, `routing_surface_changed`, `routing_origin_url`, `routing_post_navigation_url`, `routing_post_navigation_title`, `routing_score_reasons`, `routing_selected_candidate_reasons`, `routed_surface_restore_before_planner`, `routed_surface_restore_before_planner_reason`, `routed_surface_restore_before_planner_url`, `effective_surface_mode`, `effective_surface_frame_count`, `routed_surface_preflight_action`, `routing_loop_prevented_count`, `visited_routing_urls`, `failed_routing_targets`, `blocked_recovery_trigger`, `blocked_recovery_selected_url`, and `recovery_override_applied`
- token telemetry is exact-or-estimated: use provider-native usage when available, estimate locally when it is not, and preserve provenance rather than folding unknown usage into zero

Gemma can help decide the next browser action, but it does not become the source of truth for the final JD body or for persistence decisions.

## Run Modes

### Scheduled

- process only the assigned source/query packets from `data/staging/<profile_slug>/[DATE]_curator_context.json`
- career pages and LinkedIn may both be present
- each browser worker receives only one packet or a small packet slice
- do not inspect root-level `Context/`, root-level `data/staging/*.md`, or another profile's artifacts during the run

### Manual

- process only the single manual target packet
- do not load the scheduled query matrix for a single-URL run
- preserve the same capture and persistence rules as scheduled mode
- do not search the repo for alternate candidate materials when the packet already identifies the target

## Helper Commands

These commands are the supported Curator surface:

### `career-agent prepare-curator-run`

Creates the compact run-context bundle and refreshes freshness state when configured.

Manual example:

```bash
./career-agent prepare-curator-run --date 2026-04-03 --mode manual --url https://www.linkedin.com/jobs/view/4373017775/ --profile example --run-id 20260403-diversity
```

Scheduled example:

```bash
./career-agent prepare-curator-run --date 2026-04-03 --mode scheduled --sources all --timeframe day --profile example --run-id 20260403-diversity
```

The generated bundle also defines:

- `profile_scope.context_path`: the exact bundle path for the current run
- `profile_scope.allowed_read_paths`: the only repo paths the Curator should read from during the run
- `profile_scope.forbidden_read_paths`: stale or cross-profile paths the Curator must ignore

Concurrency note:

- `prepare-curator-run` does not take the active browser-run lock.
- It may emit warnings and lock metadata when another live Curator run already owns the same profile.
- Browser-backed execution commands such as `career-agent curate-local`, `benchmark-curator-steps`, `benchmark-curator-search-steps`, and `career-agent run --curator-mode local` take the lock and fail fast with `curator_run_in_progress` unless `--force-run-lock-bypass` is set.
- The lock file is `data/manifests/<profile_slug>/curator_active.lock.json`.

### `career-agent curator-precheck`

Determines whether a candidate should be skipped or captured before detail-page work.

```bash
./career-agent curator-precheck \
  --profile example \
  --source LinkedIn \
  --external-id 4373017775 \
  --job-url https://www.linkedin.com/jobs/view/4373017775/ \
  --company Autodesk \
  --title "Senior Product Manager" \
  --location "Toronto, ON" \
  --posted-date 2026-04-01
```

Interpretation:

- `status: "skip"` means do not open the detail page
- `status: "capture"` means continue to extraction

### `career-agent persist-curated-job`

Validates provenance, computes canonical identity, writes the HLD-style record, updates the registry, writes JSONL/text logs, and updates the curator sidecar manifest.

Preferred stdin persistence:

```bash
printf '%s' '{"source":"LinkedIn", ... }' | ./career-agent persist-curated-job --date 2026-04-03 --profile example --input - --mode scheduled --packet-id linkedin-senior-product-manager-toronto-on
```

File-path fallback:

```bash
./career-agent persist-curated-job --date 2026-04-03 --profile example --input /tmp/captured.json --mode scheduled --packet-id linkedin-senior-product-manager-toronto-on
```

Notes:

- `--input -` reads the captured payload JSON from stdin.
- `--input-json '{...}'` is also supported for small payloads.
- Prefer stdin when browser agents are prone to hanging on `write_to_file`.

Exact-target retry overwrite:

```bash
./career-agent persist-curated-job \
  --date 2026-04-03 \
  --profile example \
  --input /tmp/retry-capture.json \
  --mode scheduled \
  --packet-id recuration-linkedin-4373017775 \
  --source-path /abs/path/to/original_record.json \
  --allow-retry-overwrite
```

### `career-agent finalize-curator-run`

Closes the run and links the curator sidecar artifacts into the pipeline manifest.

```bash
./career-agent finalize-curator-run --date 2026-04-03 --profile example --status completed --run-id 20260403-diversity
```

### `career-agent summarize-curator-run`

Writes a run-scoped summary for one `run_id` without mixing same-date ad hoc packets.

```bash
./career-agent summarize-curator-run --date 2026-04-03 --profile example --run-id 20260403-diversity
```

### `career-agent curate-local`

Runs the local Playwright MCP-backed Curator while keeping the same helper-owned persistence path.

Dry-run example:

```bash
./career-agent curate-local --date 2026-04-03 --mode scheduled --sources all --profile example --run-id 20260403-diversity --playwright-runtime-scope per_packet --dry-run
```

Full local run example:

```bash
./career-agent curate-local --date 2026-04-03 --mode manual --url https://www.linkedin.com/jobs/view/4373017775/ --profile example --run-id 20260403-diversity
```

Rules:

- `curate-local` is additive. It does not replace the manual or external Curator workflow.
- The local Playwright MCP Curator must still persist through `career-agent persist-curated-job` semantics, not direct file writes.
- If the local runtime is unavailable, fall back to the existing helper-driven external/manual flow.
- The local Curator may escalate from deterministic extraction to Gemma-planned navigation, but only through the bounded action schema defined below.

### `career-agent benchmark-curator-steps`

Runs a live step-cap sweep against representative job-detail pages without persisting raw job records.

Rules:

- supply one live URL for each representative platform family
- use the benchmark to calibrate the planner step bound empirically rather than guessing
- record the live URLs in the generated benchmark artifact, not in repo-tracked docs
- packet traces and Gemma traces for benchmark runs must include `step_cap`

### `career-agent benchmark-curator-search-steps`

Runs a live search/navigation step-cap sweep without persisting raw job records.

Rules:

- the recommended official search benchmark includes both `linkedin_search` and `indeed_search`
- single-platform runs are allowed for debugging and reruns when only one search surface needs investigation
- packet traces and Gemma traces for benchmark runs must include `step_cap`

## Capture Payload Contract

The Curator captures a lightweight payload for the helper. The helper writes the final HLD-style file and adds identity/capture artifacts.

Required capture fields:

```json
{
  "source": "LinkedIn",
  "external_id": "LinkedIn_4373017775",
  "title": "Senior Product Manager, Computational Design (Canada Remote)",
  "company": "Autodesk",
  "location": "Toronto, ON",
  "posted_date": "2026-04-01T00:00:00Z",
  "job_url": "https://www.linkedin.com/jobs/view/4373017775/",
  "raw_description": "Full source-extracted JD text...",
  "raw_description_source": "browser_dom",
  "raw_description_capture_notes": "show_more_clicked; detail_pane_loaded",
  "location_type": "hybrid",
  "country": "CA",
  "hires_canadians_signal": "explicit",
  "application_type": "external"
}
```

Notes:

- `raw_description` must remain source text only.
- `raw_description_source` must describe the real extraction method. Valid values: `browser_dom`, `employer_api`, `aggregator_html`, `manual_copy`.
  - Use `employer_api` for jobs captured via the ATS JSON API path (Greenhouse, Lever, Ashby).
  - Use `browser_dom` for jobs captured via browser extraction (Workday, custom portals, API fallback).
- `raw_description_capture_notes` must be non-empty for new output. Use `ats_api_list_response` for API-captured jobs.
- `raw_description_chars` is computed by the helper and written into the final record.
- New helper-written records are stored with `metadata.curator_version: "1.4"`.
- The helper writes optional `artifacts.identity` and `artifacts.capture` fields.

## Scraping Rules

### Planner Action Contract

When Gemma is used for browser guidance, it must return strict JSON only and select exactly one bounded action at a time.

Allowed actions:

- `navigate`
- `click`
- `wait`
- `run_code`
- `snapshot`
- `extract`
- `external_search`
- `mark_blocked`

Required JSON fields:

```json
{
  "action": "click",
  "target": "button:has-text('Show more')",
  "reason": "The description looks truncated and the expander is visible.",
  "expected_outcome": "The full job description becomes visible.",
  "done": false,
  "confidence": 0.82
}
```

Planner rules:

- plan one action at a time
- prefer DOM-first state inspection before moving to broader actions
- prefer canonical job-detail pages over search rails, company marketing pages, and legal/footer destinations
- identify likely job-detail pages by title, company, location, requisition/apply signals, and long responsibilities or qualifications sections
- use Browserless-backed navigation carefully on LinkedIn and employer search flows; do not brute-force blocked pages
- if blocked or unresolved employer-site recovery fails, bounded SearXNG board recovery may be used at most twice with ATS-first then employer-domain queries
- use `mark_blocked` for auth walls, anti-bot friction, or login requirements rather than guessing
- use `mark_blocked` immediately for CAPTCHA, verify-human, access-denied, or security-challenge pages
- do not invent metadata that is not present in the page state
- do not summarize or rewrite the JD body
- stop when deterministic extraction already has a trustworthy canonical detail URL, title, company, and JD subtree
- missing location alone is not a reason to escalate unless visible page text clearly exposes recoverable location signals
- when navigation reaches a better detail page, persist that recovered URL as `job_url`
- stop when repeated page fingerprints indicate no forward progress
- stay within the configured navigation step budget
- emit enough action detail for trace logging and later deterministic tuning

### DOM Extraction Discipline

- Treat DOM extraction as the source of truth.
- Before extracting the description, verify the presence of `main`, `article`, or a known ATS content wrapper.
- Never scrape the full page `body` by default when a narrower content node exists.
- If a `Show more`, `See more`, or collapsed-content toggle exists:
  - click it
  - wait for DOM mutation
  - confirm success through text-length growth, node-count growth, `aria-expanded` change, or target-subtree visibility change
- If the primary description selector fails or returns trivial text, fall back to standard ATS containers:
  - `#app`
  - `.posting-body`
  - `[data-ui="job-description"]`
  - `[data-automation-id*="job"]`
  - `main`
  - `article`
- When multiple candidates are available, choose the deepest content-rich node with requirement or responsibility language.
- Reject containers dominated by navigation, footer text, cookie text, login walls, or isolated equal-opportunity boilerplate.
- Once a valid description node is identified, extract from that node only.
- A suspiciously short body must be retried once after state verification and expansion before it is accepted.
- Prefer section-bounded JD capture when a heading such as `Job Description`, `About the role`, `Responsibilities`, or `Qualifications` is present.
- Trim trailing recommendation rails and adjacent non-role sections such as:
  - `Similar jobs`
  - `Discover where this job fits`
  - benefits summaries
  - hiring-process boilerplate
  - footer/help/legal sections
- Title, company, and location should come from the page header or metadata block nearest the role header before broader page fallbacks are used.

### LinkedIn

- Process only the assigned LinkedIn query packet.
- Detect login walls and stop that packet if the session is blocked.
- Extract listing-card metadata first.
- Run `career-agent curator-precheck` before opening detail pages when the card already exposes enough metadata.
- Prefer the split-pane detail view when available.
- Confirm the selected card changed before reading the detail pane.
- Dismiss cookie, sign-in, and auth-intercept modals before extraction.
- When opening a detail page:
  - wait for the panel or page to finish rendering
  - click `Show more` / `See more` in the job description if present
  - verify text-length growth after expansion
  - confirm the body is the full JD, not the preview snippet
- Never treat recommendation rails, recruiter sidebars, or feed content as JD text.
- If the detail pane is stale, wait for a changed job URL fragment, title, or company signal before extraction.
- If LinkedIn is blocked by auth or anti-bot friction, stop and mark the packet blocked rather than guessing.
- Use low concurrency and repeated-state detection on LinkedIn.
- Stop pagination when page fingerprints repeat or card counts stop changing.
- Extract:
  - title
  - company
  - location
  - posted date
  - salary if explicit
  - application type
  - promoted flag
  - recruiter or hiring-manager names if visible
  - seniority signals
  - security-clearance text if present
  - location type
  - country
  - Canadian hiring signal
  - full raw description

### Career Pages

Career-page packets are processed through a three-tier strategy (see Hybrid Navigation Model above). The browser-based rules below apply to Tier 2 and Tier 3 only; Tier 1 (ATS JSON API) bypasses the browser entirely.

**ATS JSON API (Tier 1 — Greenhouse, Lever, Ashby):**
- The local Curator fetches listings via the platform's public board API; no browser action is required.
- If the API returns no jobs or is unreachable, fall through to the browser path automatically.

**Browser-based path (Tier 2 and Tier 3 — Workday, custom portals, API fallback):**
- Use only the company ATS or careers URL from the assigned packet.
- Do not use Google, Bing, or other public search engines to find alternate pages. The only allowed exception is bounded SearXNG board recovery for unresolved or blocked `career_page` packets.
- For SPA ATS platforms such as Workday, Lever, and Greenhouse when the browser path is active:
  - open matching listings in a new tab
  - capture in the new tab
  - close the tab after capture
  - do not use the browser Back button to manage state
- Apply the same precheck-before-detail rule whenever card metadata is sufficient.
- Prefer ATS-native content wrappers over generic SPA shells whenever possible.

## Description Quality Rules

- `raw_description` under 1000 characters is suspicious and must be retried once.
- If the body still appears short after retry:
  - capture it only if it is truly the full employer posting
  - include an explicit note in `raw_description_capture_notes`
- Never summarize a JD to make it cleaner or shorter.
- Never let model-authored text replace the source JD body.

## Dedupe and Provenance Rules

- Pre-detail freshness and duplicate checks belong to `career-agent curator-precheck`.
- Write-time dedupe belongs to `career-agent persist-curated-job`.
- Compile-time residual duplicate collapse belongs downstream in `career-agent compile`.
- The Curator should not compensate by carrying registry state in chat or by inventing its own dedupe ledger.

## Retry Rules

- Retry mode is for exact queued targets only.
- Do not broaden into new discovery during recuration.
- Use the retry target's `source_path` when performing an exact overwrite through `career-agent persist-curated-job --source-path ... --allow-retry-overwrite`.
- The final response for retry mode remains summary-only.

## Hard Rules

1. Never click Apply, Submit, or Easy Apply.
2. Never enter credentials or secrets.
3. Never fabricate fields. Use `null` when a field is unavailable.
4. Never author canonical JD body text.
5. Always expand truncated job descriptions before capture.
6. Always retry once when the JD body is suspiciously short.
7. Never keep full registry state in chat context.
8. Never write directly to `data/raw/jds/` or edit processed-id registries manually.
9. Never return giant JD payloads in the final model response.
10. In retry mode, never broaden beyond the exact queued targets.
11. In a profile-aware run, never open root-level `Context/`, root-level `data/staging/*.md`, or another profile's files unless the generated context bundle explicitly lists them in `profile_scope.allowed_read_paths`.

## File Locations

| File | Path | Purpose |
|---|---|---|
| Curator instructions | `Curator Agent/curator_instructions.md` | Operating contract |
| Career logic | `Profiles/<profile_slug>/career_logic.md` | Search configuration and tier registry |
| Curator context bundle | `data/staging/<profile_slug>/[DATE]_curator_context.json` | Compact run packets |
| Raw JD output | `data/raw/jds/*.json` | Helper-written HLD-style per-job records |
| Dedup registry | `data/<profile_slug>/processed_ids.json` | Helper-owned processed identity registry |
| Freshness skip list | `data/<profile_slug>/fresh_keys.json` | Helper-owned fresh key list |
| Curator text log | `logs/<profile_slug>/[DATE]_[RUN_ID]_curator_run.log` | Human-readable run log |
| Curator JSONL log | `logs/<profile_slug>/[DATE]_[RUN_ID]_curator_run.jsonl` | Structured per-event log |
| Curator sidecar manifest | `data/manifests/<profile_slug>/[DATE]_[RUN_ID]_curator_run_manifest.json` | Curator run summary and counters |
| Curator run summary | `logs/<profile_slug>/[DATE]_[RUN_ID]_curator_run_summary.json` | Per-profile run summary for one `run_id` |

## Final Response Contract

When a browser worker finishes, it returns a compact summary only:

- packet id or source name
- files written
- freshness skips
- duplicate skips
- retries
- warnings
- errors

Never include full JD bodies in the final response.
