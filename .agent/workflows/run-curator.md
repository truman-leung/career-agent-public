---
description: Run the Curator through Antigravity using compact source packets plus Python helper commands for dedupe, persistence, and run tracing.
version: "3.15"
---

# Run Curator via Antigravity

This workflow runs the Curator as a thin browser-navigation layer. The browser worker discovers and captures jobs, but deterministic Python helpers own run preparation, dedupe prechecks, persistence, registry mutation, and audit artifacts.

Effective pipeline: Curator listing triage -> deterministic L0 gate/flag -> strategist evidence/rules pack -> strategist evaluation -> Python ranker guardrails/materialization.

Profile-aware runs are the standard operating model. Pass `--profile <slug>` to all profile-aware helper commands when you want a non-default candidate; if omitted, the configured default profile is used.

## Revision History

- **v3.15:** Added effective-surface discovery for routed employer portals by treating same-origin frames and open shadow roots as part of the post-route board surface, allowed one bounded routed-surface preflight activation, and extended trace telemetry with effective-surface mode/frame-count/preflight fields.
- **v3.13:** Added narrow employer-portal routing aliases for brand-matched recruiting hosts, packet-local failed-route suppression for same-surface noop board-entry actions, stronger landing-page impostor rejection for fragment-only careers-home captures, and front-door routing explainability telemetry (`routing_scope_override_applied`, `routing_score_reasons`).
- **v3.12:** Added deterministic front-door routing with greedy route scoring, explicit same-surface unlock handling (`MATERIAL_DOM_MUTATION_THRESHOLD = 3`, `ANCHOR_SETTLE_TIMEOUT_MS = 3000`), packet-local `visited_routing_urls` loop prevention, profile-fed routing regex/query inputs from Section 14, planner-blocked recovery override before final blocked persistence, and scoped post-routing recollection on recovered surfaces.
- **v3.11:** Added `career_page` WAF interception with bounded alternate-board recovery, board-entry routing before generic discovery, ATS interception from discovered links and hidden page state, SPA/modal-safe dedupe identities, cross-origin ATS iframe access flags, stronger non-job/article validation, SearXNG-only board recovery with provider jitter, Workday micro-WAF guarding, and exact-or-estimated token telemetry across all Curator backends.
- **v3.10:** Added preflight visibility refresh before invalidation, clarified `preflight` vs `invalid` vs `ineffective`, required post-action surface-change validation, documented search-result-scoped recollection after employer-site search, and expanded discovery telemetry with preflight/effectiveness/search-submission fields.
- **v3.9:** Added bounded extended discovery for `career_page` packets (`10 -> 20 -> 30` by default), documented the interleaved discovery loop that combines deterministic continuation with bounded LLM navigation, added discovery-round observability fields, and made Shopify reruns the required validation gate before further scorer/profile tuning.
- **v3.8:** Clarified the actual Curator-to-strategist flow, made L0 seniority fully profile-neutral, and documented native-or-unknown token telemetry across SDK backends plus Claude CLI JSON output when available.
- **v3.7:** Tightened Curator weighted relevance scoring so seniority only counts with role-family support, `balanced` now requires a strictly positive score, expanded unsupported-family penalties, and clarified that company-risk judgments such as `flagged_companies` belong downstream rather than in L0.
- **v3.6:** Replaced the lightweight title-overlap relevance filter with a deterministic weighted scorer for `career_page` listing titles, documented exact weights and mode thresholds, and added per-listing relevance provenance fields to benchmark and packet traces.
- **v3.5:** Added profile-driven Curator relevance prefilter guidance, made Section 14 JSON in `career_logic.md` the authoritative deterministic runtime contract, documented `career-agent sync-career-logic`, and clarified that strategy judgments may remain in `career_logic.md` prose without entering L0.
- **v3.4:** Added Shopify-style listing sanitization guidance so `career_page` discovery rejects fragment links, external/social links, taxonomy pages, and editorial careers content before capture, and documented listing-filter trace fields.
- **v3.3:** Added the profile-scoped active Curator run lock, documented stale-lock recovery and `--force-run-lock-bypass`, and clarified that `prepare-curator-run` warns while browser-backed execution blocks on conflicting live runs.
- **v3.2:** Added benchmark packet-type guidance for `career_page` testing, documented MCP-first `career_page` preflight with Browserless escalation, and clarified planner failure observability plus landing-page rejection rules.
- **v3.1:** Added conditional planner-escalation rules for `career_page` detail pages, clarified that recovered detail URLs become the authoritative `job_url`, and documented exact-or-unknown telemetry semantics.
- **v3.0:** Established the helper-driven three-tier curator workflow for Antigravity.

## Operating Model

- The Curator does not write files directly to `data/raw/jds/`.
- The Curator does not read or rewrite processed-id registries in model context.
- The Curator does not keep long-lived run state in chat.
- The Curator reads only its assigned source packet and returns compact summaries only.
- Profile-aware runs are path-isolated. Non-default profiles must stay inside `Profiles/<profile_slug>/`, `data/staging/<profile_slug>/`, `data/<profile_slug>/`, `logs/<profile_slug>/`, and `data/manifests/<profile_slug>/`.
- During a non-default profile run, treat root-level `Context/` and non-profile `data/staging/` artifacts as forbidden stale context unless the generated bundle explicitly points there.

## Prerequisites

- `Profiles/<profile_slug>/career_logic.md` exists and is current for the target profile.
- Section 14 (`## 14. Machine-Parseable L0 Rules`) in `Profiles/<profile_slug>/career_logic.md` is the authoritative deterministic runtime contract for L0 and Curator relevance filtering.
- Section 14 may also feed front-door routing through:
  - `routing_include_phrases`
  - `routing_category_regexes`
  - `routing_family_queries`
- Routing families must come from Section 14 or shared profile parsing, never from hardcoded profile literals in engine code.
- If Section 14 JSON was edited, run `./career-agent sync-career-logic --profile <slug>` so the managed title sections stay aligned before benchmarks or Curator runs.
- `career_page` listing relevance now uses a deterministic weighted score with traceable per-listing provenance rather than simple token-family overlap.
- `career_page` discovery is now bounded extended discovery rather than a single-batch collector. Default policy is `10 -> 20 -> 30` discovered candidates with a shared navigation cap of `4` actions and at most `3` profile-derived search queries.
- Extended discovery now uses a low-cost preflight visibility refresh before an action is judged invalid. Default preflight cap is `2` steps; each step clicks a visible reveal-only control such as `see more` when available, otherwise scrolls by `80%` of the viewport height.
- Discovery outcomes are now distinct and auditable:
  - `preflight`: visibility refresh only, not a discovery action outcome
  - `invalid`: chosen navigation action could not be executed even after preflight
  - `ineffective`: action executed but did not materially change the discovery surface
- Routed board-entry navigation to an employer-scope recruiting portal is now a discovery-surface handoff when the effective surface changes. `career_page` must continue into listing discovery first unless the routed page is clearly detail-like.
- Effective-surface discovery means the top document plus same-origin `frame` / `iframe` descendants and open shadow roots. Framed routed portals must be scanned there before declaring `listing_urls_discovered=0`.
- Failed routing targets now feed the bounded discovery planner, and executor-side guardrails may override a repeated failed planner choice to `scroll` or `stop`.
- On underperforming landing pages, `scroll` means a bounded below-the-fold CTA rescan rather than blind scrolling only.
- Routed splash/search-home portals may run one bounded `search jobs` / `view all jobs` activation before planner fallback.
- Curator title relevance is listing-card triage only. Strategy or company-risk judgments that are not true hard exclusions belong downstream in strategist/ranker logic, not in Curator or L0.
- L0 seniority stays profile-neutral and deterministic. It may flag missing seniority signals, but it must not embed PM-specific fallback logic or strategist-style judgment.
- Token telemetry is exact-or-estimated across planner backends. Native counts should be recorded when the backend exposes them; otherwise Curator should estimate locally, preserve provenance via `llm_usage_source`, and never silently treat unknown usage as zero-cost.
- `Curator Agent/curator_instructions.md` exists and is current.
- `.agent/workflows/recurate-quarantine.md` exists for exact-target retries.
- `data/<profile_slug>/processed_ids.json` exists and is valid JSON. `{}` is valid on first run. Root-level `data/processed_ids.json` is legacy fallback only.
- The `career-agent` CLI is available from the repo root.
- An authenticated LinkedIn session exists in the browser for LinkedIn packets.
- No other browser-backed Curator run is active for the same profile, unless you intentionally bypass the lock for recovery work.

## Arguments

The user may pass arguments inline after `/run-curator`:

| Argument | Description | Default |
|---|---|---|
| `--sources` | `career-pages`, `linkedin`, or `all` | `all` |
| `--timeframe` | LinkedIn recency window: `day`, `week`, `month` | `day` |
| `--url <URL>` | Manual single-target ingestion mode | — |
| `--manual-packet-type <type>` | Optional benchmark/debug override: `manual_url` or `career_page` | `manual_url` |
| `--force-run-lock-bypass` | Emergency override for the profile-scoped active-run lock | `false` |
| `--priority` | Tag records from this run as priority | `false` |
| `--tiers <list>` | Restrict scheduled career-page packets to specific tiers | all tiers |
| `--profile <slug>` | Candidate profile override for profile-aware helper state | configured default profile |

## Steps

1. **Prepare the run through the helper CLI.** This is the required entrypoint for both manual and scheduled runs. It validates the environment, refreshes `data/<profile_slug>/fresh_keys.json` when configured, and writes the compact run-context bundle to `data/staging/<profile_slug>/[DATE]_curator_context.json`.

   Profile maintenance helper:

   ```bash
   ./career-agent sync-career-logic --profile [PROFILE_SLUG]
   ```

   Manual single-target example:

   ```bash
   ./career-agent prepare-curator-run --date [YYYY-MM-DD] --mode manual --url [URL] --profile [PROFILE_SLUG] [--priority]
   ```

   Manual single-target benchmark example that exercises the `career_page` pipeline:

   ```bash
   ./career-agent prepare-curator-run --date [YYYY-MM-DD] --mode manual --url [CAREERS_URL] --manual-packet-type career_page --profile [PROFILE_SLUG]
   ```

   Scheduled example:

   ```bash
   ./career-agent prepare-curator-run --date [YYYY-MM-DD] --mode scheduled --sources all --timeframe day --profile [PROFILE_SLUG] [--tiers 1A 1B]
   ```

   Concurrency note:
   - `prepare-curator-run` does not take the active-run lock, but it warns if another live Curator run already owns the same profile.
   - Browser-backed commands such as `curate-local` and the Curator benchmarks do take the lock and will fail fast with `curator_run_in_progress` when a live run already owns that profile.
   - The lock lives at `data/manifests/<profile_slug>/curator_active.lock.json` and stale locks are replaced automatically when the recorded PID is no longer alive.
   - Use `--force-run-lock-bypass` only for deliberate operator recovery when you have confirmed the other run is not actively using the shared browser/profile state.

2. **Read only the generated context bundle and assigned packet.**
   - Use `data/staging/<profile_slug>/[DATE]_curator_context.json` as the source of truth for this run.
   - Read `profile_scope.allowed_read_paths` and stay within those paths only.
   - Treat `profile_scope.forbidden_read_paths` as off-limits for this run.
   - For manual runs, process the single prepared packet only. Standard manual runs create `manual_url`; benchmark/debug runs may intentionally override this to `career_page`.
   - For scheduled runs, split work by `source_packets`. Each browser worker receives only its own packet.
   - Do not reload the profile's `career_logic.md`, the full tier matrix, or the full registry into every worker once the context bundle exists.
   - Do not open root-level `Context/`, root-level `data/staging/*.md`, or another profile's staging/report files during a profile-aware run.

3. **Navigate and discover candidates for the assigned packet only.**
   - Career-page packets stay on the named employer ATS or careers site.
   - LinkedIn packets stay on the assigned query URL only.
- Never use public search engines to find alternate sources. For `career_page` packets only, bounded **SearXNG** board recovery may run after WAF/challenge detection or after planner-blocked recovery on the same packet.
- For `career_page` packets, surface preparation now runs before generic listing discovery in this order:
  1. WAF/challenge interception
  2. if not blocked, greedy front-door routing on landing/nav-dominant surfaces:
     ATS targets -> strong board-entry controls -> profile-aligned category/disciplines pivots -> generic harvest
  3. ATS interception from discovered URLs, iframes, and hidden page state
  4. bounded SearXNG board recovery for blocked surfaces, including planner-blocked override
  5. scoped recollection and extended discovery on the resolved board surface
- Front-door routing is greedy and packet-bounded: extract all eligible visible route nodes, score them all, sort them, and take at most one routed action before the first recollection.
- Same-surface routed controls such as `#open-roles` do not wait for network navigation. They succeed only when the visible DOM changes explicitly: either at least `3` new visible `<a>` tags appear inside `main`, or a new visible container matching `[class*="job"]` appears, within `3000ms`.
- Route memory is packet-local. Already visited routing targets are suppressed through `visited_routing_urls`, including synthetic same-page unlock keys.
   - Discovery is an interleaved bounded loop: collect visible listing links, continue with bounded scroll/load-more/next actions, and only invoke bounded LLM navigation when the page is underperforming on a real board/search surface.
   - “Underperforming” means deterministic discovery on the current page state produced no new relevant candidates and the page still exposes category links, search inputs, or continuation controls worth interpreting.
   - Before an action is marked invalid, run one low-cost preflight cycle to expose more of the current page. A preflight cycle is at most `2` steps and each step must either click a visible reveal-only control or scroll `80%` of the viewport height.
   - After any bounded discovery action, validate whether the page materially changed. Search/category/navigation actions count only when they change the result surface or yield a meaningfully different candidate set.
   - Never click any apply/submit/easy-apply action.

4. **Precheck candidates before opening detail pages when listing-card metadata is sufficient.**
   - Use `./career-agent curator-precheck --profile [PROFILE_SLUG]` with listing-card metadata such as source, external id, job URL, company, title, location, and posted date.
   - If the helper returns `status: "skip"`, do not open the detail page.
   - If the helper returns `status: "capture"`, continue to detail-page extraction.
   - This is the required token/page-load reduction gate for both manual and scheduled runs.

   Example:

   ```bash
   ./career-agent curator-precheck \
     --profile [PROFILE_SLUG] \
     --source LinkedIn \
     --external-id 4373017775 \
     --job-url https://www.linkedin.com/jobs/view/4373017775/ \
     --company Autodesk \
     --title "Senior Product Manager" \
     --location "Toronto, ON" \
     --posted-date 2026-04-01
   ```

5. **Capture the full JD.**
   - **ATS JSON API path (Greenhouse, Lever, Ashby with `ats_api_extraction_enabled: true`):** the local Curator fetches listings directly from the platform's board API. No browser navigation is required. The payload uses `raw_description_source: employer_api` and `raw_description_capture_notes: ats_api_list_response`. If the API is unreachable or returns no jobs, the browser path is used automatically.
   - **Hybrid browser path (Workday, custom portals, or API fallback):** MCP performs the first preflight for `career_page` packets. If the current page is already a valid detail page, capture it directly. If MCP cannot produce a valid detail capture or listing set, escalate to Browserless for discovery while still preferring MCP detail extraction when hybrid mode is enabled.
   - **Browser-based rules (Tier 2 / Tier 3 only):**
     - Always wait for the detail pane or page to finish loading.
     - Always click `Show more` / `See more` on LinkedIn descriptions before extraction.
     - For Workday, Lever, Greenhouse, and similar SPAs, open listings in a new tab and close the tab after capture instead of using the Back button.
     - Do not escalate a `career_page` detail page to the planner when deterministic extraction already has a canonical detail URL, complete title/company metadata, and a valid full description.
     - Reject careers landing or marketing pages that lack real detail-page signals even if the page body is long.
     - Filter discovered links before navigation: skip fragment links, external/social links, careers taxonomy/category pages, and editorial/manifesto pages.
     - If the first discovered batch is exhausted by relevance filtering, continue discovery within the same packet/session before giving up.
     - Default extended-discovery budget is `10 -> 20 -> 30` candidates total.
     - Default continuation/navigation caps are `4` actions total and `3` profile-derived employer-site search queries total.
- After `use_search_field`, recollect candidate links from the filtered results surface first and only fall back to global page-wide collection if no scoped results are found.
- After front-door routing or blocked-page recovery, recollect from `main`, board/result containers, and near the activated control before any global fallback.
     - Brand-matched employer recruiting portals on sibling hosts/domains may count as valid routing targets when the host still clearly belongs to the employer and looks like a recruiting surface.
     - Generic global fallback is only allowed from listing-like surfaces; if a misroute lands on a non-listing employer page, stop scoped collection there instead of harvesting global site navigation.
     - Do not repeat an ineffective employer-site search query in the same packet. After repeated ineffective search attempts, prefer category / next-page / load-more / stop over reusing the same search path.
     - Suppress invalid or no-op discovery actions within the same packet so the same category/search/navigation target is not retried indefinitely.
     - Suppress same-surface board-entry routes that click but fail to materially unlock the surface; retry the next best route before falling through into current-page extraction.
     - After navigation, require detail-page signals beyond "long text exists" before accepting a discovered page as a job.
     - Careers-home and fragment-only careers-home pages still require strong detail identity before validation can pass.
     - Missing location alone is not sufficient reason to escalate unless visible page text clearly exposes recoverable location signals.
     - If navigation or bounded board recovery reaches a better detail page, persist that recovered page URL as the authoritative `job_url`.
     - Treat `planner_stop_reason` and `planner_failure_reason` as separate observability fields. Do not collapse planner unavailability, backend failure, parse failure, and invalid action into one benchmark label.
   - `raw_description` must remain source-extracted text only (DOM text or API-returned body). Never summarize or rewrite the JD body.
   - If the extracted description is under 1000 characters, retry once before proceeding (browser paths only; API captures accept what the API returns).

6. **Persist captured jobs through the helper CLI only.**
   - Prefer sending the captured payload directly over stdin.
   - Persist it through `./career-agent persist-curated-job`.
   - The helper computes canonical identity, writes the stable HLD-style record, updates the processed-id registry, appends JSONL/text logs, and updates the curator sidecar manifest.
   - Do not write directly into `data/raw/jds/`.
   - Do not edit processed-id registries manually.
   - Avoid `write_to_file` for normal persistence if the browser agent tends to stall on that tool.

   Example:

   ```bash
   printf '%s' '[CAPTURED_PAYLOAD_JSON]' | ./career-agent persist-curated-job \
     --date [YYYY-MM-DD] \
     --profile [PROFILE_SLUG] \
     --input - \
     --mode scheduled \
     --packet-id [PACKET_ID]
   ```

   File-path fallback:

   ```bash
   ./career-agent persist-curated-job \
     --date [YYYY-MM-DD] \
     --profile [PROFILE_SLUG] \
     --input [CAPTURED_PAYLOAD.json] \
     --mode scheduled \
     --packet-id [PACKET_ID]
   ```

   Persist result handling:
   - `status: "written"`: record persisted successfully
   - `status: "skipped"`: duplicate or freshness skip at helper level
   - `status: "error"`: payload failed provenance or validation checks

7. **Compile and optionally recurate once packet processing is complete.**
   - Rebuild the daily raw batch:

   ```bash
   ./career-agent compile --date [YYYY-MM-DD]
   ```

   - `compile` remains shared and non-profile-aware because raw capture inventory is global.

   - If the compile step emits Curator-fixable quarantines, run exact-target retry only:

   ```bash
   ./career-agent recurate-quarantine --date [YYYY-MM-DD] --profile [PROFILE_SLUG] --backend antigravity
   ```

8. **Finalize the curator run.**
   - When the run succeeds:

   ```bash
   ./career-agent finalize-curator-run --date [YYYY-MM-DD] --profile [PROFILE_SLUG] --status completed
   ```

   - If the run fails before completion:

   ```bash
   ./career-agent finalize-curator-run --date [YYYY-MM-DD] --profile [PROFILE_SLUG] --status failed
   ```

9. **Report a compact summary only.**
   - Include counts for written jobs, duplicate skips, freshness skips, warnings, retries, and source failures.
   - Include the generated context path and any compiled/quarantine artifact paths that matter.
   - Never echo full JD bodies or giant structured payloads in the final model response.

## Browser Worker Rules

Pass these rules to every browser worker:

> "You are the Curator. You are read-only and must never click Apply, Submit, or Easy Apply. Process only your assigned source packet. Use only the profile-scoped curator bundle and allowed paths for `[PROFILE_SLUG]`; do not open root-level `Context/`, non-profile `data/staging/`, or another profile's artifacts. Use `career-agent curator-precheck --profile [PROFILE_SLUG]` before opening detail pages when listing metadata is sufficient. Capture source text only, always expand `Show more`, and retry once if the JD is under 1000 characters. Persist records only through `career-agent persist-curated-job --profile [PROFILE_SLUG]`. Do not edit processed-id registries manually, do not keep full registry state in chat, and do not return full JD bodies in your final response."

## Important Notes

- **Token efficiency is mandatory.** Manual runs produce one packet only. Scheduled runs produce one compact packet per source/query slice.
- **Persistent state stays on disk.** The helper layer owns registry mutation, manifests, and logging.
- **Antigravity is the browser-worker layer only.** Helper CLI commands still own deterministic state mutation and artifact generation.
- **Residual duplicates are compile-time work.** The Curator should stop most duplicates before strategist, but compile still emits the dedicated duplicate report artifact.
- **Same-run retry is narrow.** Recuration is for exact queued targets only. It does not broaden into discovery.
- **Output contract stability matters.** New curator writes are HLD-style `metadata` + `job_details`, with canonical identity and capture artifacts attached by Python.
- **Three-tier portal extraction (v3.0+) plus v3.12 front-door routing.** Career-page packets for Greenhouse, Lever, and Ashby still use the ATS JSON API by default (`ats_api_extraction_enabled: true`). Workday and custom portals still use hybrid Browserless+MCP (`career_page_hybrid_extraction: true`). Before generic listing discovery, `career_page` packets now also run WAF interception, deterministic front-door routing, discovered-URL ATS interception, deep-state ATS extraction, and bounded SearXNG recovery when blocked.
- **Central config only.** New recovery and telemetry knobs live in shared repo config under `browser:` and `scraper:`. They must remain profile-neutral; no Truman/EXAMPLE/example-specific board-recovery or token-telemetry config belongs in profile files.
- **Extended discovery (v3.10+) remains bounded.** `career_page` packets should not stop after the first irrelevant batch, but all recovery remains non-recursive and bounded: blocked recovery is single-pass, SearXNG is capped at `2` queries, front-door routing takes at most one routed action before first recollection, planner-blocked override happens at most once per packet, and the existing `10 -> 20 -> 30` discovery loop plus action caps still terminate.
- **Telemetry is exact-or-estimated.** Use native token counts when the backend exposes them. When it does not, estimate locally, mark the estimate explicitly, and preserve `native` vs `estimated_local_tokenizer` vs `unavailable` provenance in packet and benchmark traces.
- **Discovery filtering is observable.** Packet metrics and benchmark traces should expose how many discovered links were filtered and the rejection reasons, so Shopify-style false positives are diagnosable without replaying the run.
- **Profile relevance filtering is observable.** Packet metrics and benchmark traces should expose profile-driven relevance skips separately via `listing_urls_skipped_relevance` and `listing_relevance_reason_counts`.
- **Section 14 JSON is runtime truth.** Strategic judgment can stay in `career_logic.md` prose, but only the deterministic Section 14 JSON block feeds L0 and the Curator relevance prefilter.
