---
description: Prepare or run the Strategist through the unified Career Agent v2 flow.
---

# Run Strategist via Career Agent v2

Use the unified v2 entrypoints instead of the legacy markdown-first strategist flow.

Profile-aware runs are the standard operating model. Pass `--profile <slug>` to all candidate-sensitive commands when you want a non-default candidate; if omitted, the configured default profile is used.

## Prerequisites

- Curator output exists in `data/raw/` (at least one `YYYY-MM-DD_job_listings*.json` file)
- Profile files exist for the target candidate under `Profiles/<slug>/`:
  - `master_career_database.md`
  - `career_logic.md`
  - `strategist_config.json`
- System prompt exists: `Strategy Agent/cynical_hiring_manager.md`

## Steps

// turbo-all

0. Optional one-off all-history strategist run:
   - build a synthetic filtered batch that merges all existing canonical filtered batches:
     `python3 scripts/build_historical_filtered_batch.py --date [SYNTHETIC_DATE]`
   - then use `[SYNTHETIC_DATE]` for the strategist steps below

1. Run deterministic preprocessing first:
   - `./career-agent compile --date [DATE]`
   - `./career-agent filter --date [DATE] --profile [PROFILE_SLUG]`

2. Choose mode:
   - **Manual/chat-friendly:** `./career-agent strategize --date [DATE] --mode export --profile [PROFILE_SLUG] [--model MODEL]`
   - **Automated:** `./career-agent strategize --date [DATE] --mode run --profile [PROFILE_SLUG] --backend [BACKEND] --model [MODEL]`

3. In manual mode:
   - the exported queue lands under `data/staging/<profile_slug>/[DATE]_strategist/`
   - select the next job with:
     `./career-agent strategize-next --date [DATE] --profile [PROFILE_SLUG] [--model MODEL]`
   - use the printed `prompt_path`, `selected_evidence_path`, and `response_template_path` for the current in-progress job
   - obtain one JSON-only strategist response for that job and store it on disk
   - submit it with:
     `./career-agent submit-strategist-job --date [DATE] --profile [PROFILE_SLUG] --input [PATH_TO_RESPONSE_JSON]`
   - repeat `strategize-next` and `submit-strategist-job` until the queue reports no pending jobs
   - validate and materialize with:
     `./career-agent validate-strategist-output --date [DATE] --profile [PROFILE_SLUG] --input data/staging/<profile_slug>/[DATE]_strategist`
   - this writes the canonical evaluated batch; it does not require browsing folder contents manually

4. Render reports if needed:
   - `./career-agent render-report --date [DATE] --profile [PROFILE_SLUG]`
   - this is mainly for explicit re-rendering from an existing evaluated batch; it is usually redundant immediately after `validate-strategist-output`

5. Use canonical evaluated JSON as the source of truth. Markdown is deterministic and derived downstream.

## Artifact Locations

- strategist staging: `data/staging/<profile_slug>/[DATE]_strategist/`
- canonical filtered batch: `data/contracts/<profile_slug>/[DATE]_filtered_batch_v2.json`
- canonical evaluated batch: `data/contracts/<profile_slug>/[DATE]_evaluated_batch_v2.json`
- rendered reports: `data/reports/<profile_slug>/...`
