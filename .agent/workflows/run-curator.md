---
description: Run the Curator through Antigravity using compact source packets plus Python helper commands for dedupe, persistence, and run tracing.
---

# Run Curator via Antigravity

This workflow runs the Curator as a thin browser-navigation layer. The browser worker discovers and captures jobs, but deterministic Python helpers own run preparation, dedupe prechecks, persistence, registry mutation, and audit artifacts.

Profile-aware runs are the standard operating model. Pass `--profile <slug>` to all profile-aware helper commands when you want a non-default candidate; if omitted, the configured default profile is used.

## Operating Model

- The Curator does not write files directly to `data/raw/jds/`.
- The Curator does not read or rewrite processed-id registries in model context.
- The Curator does not keep long-lived run state in chat.
- The Curator reads only its assigned source packet and returns compact summaries only.
- Profile-aware runs are path-isolated. Non-default profiles must stay inside `Profiles/<profile_slug>/`, `data/staging/<profile_slug>/`, `data/<profile_slug>/`, `logs/<profile_slug>/`, and `data/manifests/<profile_slug>/`.
- During a non-default profile run, treat root-level `Context/` and non-profile `data/staging/` artifacts as forbidden stale context unless the generated bundle explicitly points there.

## Prerequisites

- `Profiles/<profile_slug>/career_logic.md` exists and is current for the target profile.
- `Curator Agent/curator_instructions.md` exists and is current.
- `.agent/workflows/recurate-quarantine.md` exists for exact-target retries.
- `data/<profile_slug>/processed_ids.json` exists and is valid JSON. `{}` is valid on first run. Root-level `data/processed_ids.json` is legacy fallback only.
- The `career-agent` CLI is available from the repo root.
- An authenticated LinkedIn session exists in the browser for LinkedIn packets.

## Arguments

The user may pass arguments inline after `/run-curator`:

| Argument | Description | Default |
|---|---|---|
| `--sources` | `career-pages`, `linkedin`, or `all` | `all` |
| `--timeframe` | LinkedIn recency window: `day`, `week`, `month` | `day` |
| `--url <URL>` | Manual single-target ingestion mode | — |
| `--priority` | Tag records from this run as priority | `false` |
| `--tiers <list>` | Restrict scheduled career-page packets to specific tiers | all tiers |
| `--profile <slug>` | Candidate profile override for profile-aware helper state | configured default profile |

## Steps

1. **Prepare the run through the helper CLI.** This is the required entrypoint for both manual and scheduled runs. It validates the environment, refreshes `data/<profile_slug>/fresh_keys.json` when configured, and writes the compact run-context bundle to `data/staging/<profile_slug>/[DATE]_curator_context.json`.

   Manual single-target example:

   ```bash
   ./career-agent prepare-curator-run --date [YYYY-MM-DD] --mode manual --url [URL] --profile [PROFILE_SLUG] [--priority]
   ```

   Scheduled example:

   ```bash
   ./career-agent prepare-curator-run --date [YYYY-MM-DD] --mode scheduled --sources all --timeframe day --profile [PROFILE_SLUG] [--tiers 1A 1B]
   ```

2. **Read only the generated context bundle and assigned packet.**
   - Use `data/staging/<profile_slug>/[DATE]_curator_context.json` as the source of truth for this run.
   - Read `profile_scope.allowed_read_paths` and stay within those paths only.
   - Treat `profile_scope.forbidden_read_paths` as off-limits for this run.
   - For manual runs, process the single `manual_url` packet only.
   - For scheduled runs, split work by `source_packets`. Each browser worker receives only its own packet.
   - Do not reload the profile's `career_logic.md`, the full tier matrix, or the full registry into every worker once the context bundle exists.
   - Do not open root-level `Context/`, root-level `data/staging/*.md`, or another profile's staging/report files during a profile-aware run.

3. **Navigate and discover candidates for the assigned packet only.**
   - Career-page packets stay on the named employer ATS or careers site.
   - LinkedIn packets stay on the assigned query URL only.
   - Never use search engines to find alternate sources.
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

5. **Capture the full JD from source text only.**
   - Always wait for the detail pane or page to finish loading.
   - Always click `Show more` / `See more` on LinkedIn descriptions before extraction.
   - For Workday, Lever, Greenhouse, and similar SPAs, open listings in a new tab and close the tab after capture instead of using the Back button.
   - `raw_description` must remain source-extracted text only. Never summarize or rewrite the JD body.
   - If the extracted description is under 1000 characters, retry once before proceeding.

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
