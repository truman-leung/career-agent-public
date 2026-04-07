# Casey Morgan

This folder is the fixed synthetic example profile that ships in the public repo.

Everything here is intentionally demo-safe:

- the person is fictional
- the numbers are synthetic
- the evidence library is portfolio-safe
- no private candidate data should be inferred from it

## What each file is for

- `profile.json` — the profile slug and display name used by profile resolution
- `career_logic.md` — target-role rules, search terms, company tiers, and machine-readable L0 settings
- `master_career_database.md` — synthetic evidence library for review prompts and summaries
- `strategist_config.json` — evidence-selection aliases, gaps, and priority families

## What to customize

Use this profile for demo-safe runs, or clone it into a new private profile before adding real candidate
details, real target companies, or live job-search rules.

## What should remain private

Keep real compensation history, recruiter conversations, personal contact details, employer-sensitive notes,
and live job-search artifacts in the private repo or local runtime directories, not in the public mirror.
