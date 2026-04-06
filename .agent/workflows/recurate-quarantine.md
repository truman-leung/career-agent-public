---
description: Re-curate exact quarantined jobs only using the exported retry bundle and helper-driven exact-target overwrites.
version: "3.2"
---

# Recurate Quarantined Jobs

This workflow is a narrow repair pass for jobs that were already discovered and already written to disk. It does not perform new discovery.

## Revision History

- **v3.2:** Added landing-page rejection guidance for retries and aligned retry summaries with planner failure observability terms.
- **v3.1:** Added canonical recovered-URL guidance for retry captures and aligned retry extraction rules with the conditional planner/capture policy.

## Inputs

- `retry_bundle` — path to the exported `recuration_targets_v1` bundle
- `run_date` — target run date

## Rules

1. Retry only the exact queued targets from the bundle.
2. Do not broaden into adjacent jobs, company pages, or new search queries.
3. Ignore freshness and duplicate skips only for the exact target being repaired.
4. `raw_description` must remain source text only.
5. Keep the final response compact. Return counts, filenames, warnings, and errors only.
6. If a target cannot be refreshed safely, leave the source file untouched and report the error.
7. If navigation or bounded recovery reaches a better detail page, use that recovered detail URL as the authoritative `job_url` in the retry payload.
8. Do not accept a careers landing or marketing page as a valid retry capture unless the page exposes real job-detail signals.

## Steps

1. Read the retry bundle and assign one queued target at a time to a browser worker.
2. For each target, open only the listed `retry_target.job_url` or `retry_target.source_url`.
3. Re-extract the JD from source text:
   - wait for the page to fully render
   - expand `Show more` or equivalent when present
   - retry once if the captured JD body is suspiciously short
4. Build a captured payload that preserves the existing job identity where possible and includes:
   - `source`
   - `external_id`
   - `title`
   - `company`
   - `location`
   - `posted_date`
   - `job_url`
   - `raw_description`
   - `raw_description_source`
   - `raw_description_capture_notes`
   - Use the recovered canonical detail URL for `job_url` when the original retry URL lands on a stale board/search page.
5. Persist the repaired record through the helper CLI using the original `source_path` from the retry target:

```bash
printf '%s' '[RETRY_CAPTURE_JSON]' | ./career-agent persist-curated-job \
  --date [YYYY-MM-DD] \
  --input - \
  --mode scheduled \
  --packet-id [QUEUE_KEY] \
  --source-path [ORIGINAL_SOURCE_PATH] \
  --allow-retry-overwrite
```

This performs the exact-target overwrite while keeping registry updates and logging in Python.

## Required Output Expectations

- preserve the existing job identity whenever the target matches the original posting
- set `raw_description_source` to the real extraction source
- ensure `raw_description_chars` is recomputed by the helper
- add a concise retry note in `raw_description_capture_notes`
- do not preserve a stale board/search URL as `job_url` when a better canonical detail page was recovered during retry
- do not emit full JD bodies in the final response

## Final Response Shape

Return a compact summary only:

```json
{
  "source": "recuration",
  "files_written": 0,
  "filenames": [],
  "errors": [],
  "warnings": []
}
```
