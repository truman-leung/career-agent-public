# Candidate Profiles

Career Agent is profile-based. Candidate-sensitive pipeline stages resolve an
active profile, read that profile's context files, and write profile-scoped
outputs. This document sets out the public profile model, the intended
onboarding path, and the boundaries between reusable scaffolds and
candidate-specific material.

The profile documentation was prepared with AI-assisted drafting support and
then reviewed and edited by the project author. That matters here because this
repo is explicitly trying to avoid AI slop: AI is used to accelerate first
drafts, but the candidate profile remains a human-reviewed operating document.

## Shipped Profiles

- `Profiles/default/`
  - blank starter scaffold
  - safe to copy for a new candidate
- `Profiles/example/`
  - fully synthetic worked example
  - models a revenue operations analyst moving into RevOps systems, customer
    platform, and business operations roles
  - is intentionally realistic without mapping back to a real candidate

The public export intentionally does not ship personal profiles, runtime
artifacts, or private `Context/` content.

## Folder Layout

Each profile lives under `Profiles/<slug>/` and contains:

- `profile.json`
- `career_logic.md`
- `master_career_database.md`
- `strategist_config.json`
- `README.md`

## Active Profile Resolution

Profile resolution order:

1. `--profile <slug>` on a profile-aware command
2. `profiles.default_profile` in `career-agent.yaml`
3. optional legacy `Context/` fallback only in private/internal setups that
   still rely on migration compatibility

The public export defaults to `Profiles/default/`.

The public repo intentionally excludes any real `Context/` bundle. Legacy
context fallback is only there for private/internal compatibility paths.

## Profile-Aware Commands

These commands accept `--profile`:

- `prepare-curator-run`
- `curator-precheck`
- `persist-curated-job`
- `finalize-curator-run`
- `filter`
- `strategize`
- `strategize-next`
- `submit-strategist-job`
- `validate-strategist-output`
- `calibrate-evidence-budget`
- `render-report`
- `run`
- `recurate-quarantine`

## Output Isolation

Candidate-sensitive outputs are written under per-profile subdirectories:

- `data/staging/<profile_slug>/...`
- `data/filtered/<profile_slug>/...`
- `data/contracts/<profile_slug>/...`
- `data/reports/<profile_slug>/...`
- `data/manifests/<profile_slug>/...`
- `logs/<profile_slug>/...`

Profile-specific dedupe and freshness state is also isolated:

- `data/<profile_slug>/processed_ids.json`
- `data/<profile_slug>/fresh_keys.json`

Runtime outputs stay out of git.

## Create a Profile

Use the scaffold command:

```bash
python3 -m career_agent.cli create-profile --profile alex-doe --name "Alex Doe"
```

That creates:

- `Profiles/alex-doe/profile.json`
- `Profiles/alex-doe/career_logic.md`
- `Profiles/alex-doe/master_career_database.md`
- `Profiles/alex-doe/strategist_config.json`
- `Profiles/alex-doe/README.md`

The starter README explains:

- what each file controls
- what to edit first
- which fields are placeholders
- what private information must never be committed

## Two Supported Onboarding Flows

### Manual

Recommended when:

- the candidate already has a polished master resume and explicit search rules
- a human wants full control over every sentence and filter rule

Steps:

1. Run `create-profile`.
2. Fill `career_logic.md`.
3. Fill `master_career_database.md`.
4. Fill `strategist_config.json`.
5. Run a dry strategist prep and inspect the generated evidence selection.

### LLM-Assisted

Recommended when:

- you have a resume, notes, and preferences but want a faster first draft
- you want help drafting the three core profile files before manual review

Steps:

1. Run `create-profile`.
2. Give an LLM agent the candidate's resume, notes, compensation targets,
   location constraints, and target role families.
3. Ask it to draft:
   - `master_career_database.md`
   - `career_logic.md`
   - `strategist_config.json`
4. Review every claim and rule manually before activation.
5. Run a dry strategist prep and inspect the evidence selection.

The recommended operating model is AI-assisted drafting with human review, not
one-shot profile generation. The quality of downstream strategist output depends
directly on the quality and honesty of the profile inputs.

## Recommended Public Demo Flow

Use the shipped `example` profile and the synthetic fixture under
`examples/demo/`:

```bash
./career-agent prepare-curator-run --date 2026-04-03 --mode scheduled --sources linkedin --timeframe week --profile example
mkdir -p data/contracts/example
cp examples/demo/example_filtered_batch_v2.json data/contracts/example/2026-04-03_filtered_batch_v2.json
./career-agent strategize --date 2026-04-03 --mode export --profile example --model gpt-5.4
```

This exercises profile resolution, curator context generation, strategist export,
and the structured-output path without using any personal data. The copied batch
under `data/contracts/example/` is runtime-only and should stay out of git.

## Updating `strategist_config.json`

`strategist_config.json` contains candidate-specific strategist settings:

- `known_gaps`
- `tag_aliases`
- `phrase_aliases`
- `core_evidence_family_priority`
- `selector_notes`

### `known_gaps`

Use this for durable, strategic missing-proof areas.

Good examples:

- `"No direct people-management tenure for director-level roles."`
- `"No production-scale medical-device domain experience."`

Bad examples:

- `"Not sure about compensation."`
- `"Could maybe learn this quickly."`

### `tag_aliases`

Use this when several terms should map to an existing concept family.

Supported shape:

```json
{
  "tag_aliases": {
    "health_regulatory_policy": {
      "tokens": ["claims", "clinical"],
      "phrases": ["clinical workflow", "privacy impact assessment"]
    }
  }
}
```

Use `tag_aliases` when:

- the candidate has acronym-heavy, domain-heavy, or company-specific vocabulary
- the concept already belongs to an existing family

Do not use it to invent new experience.

### `phrase_aliases`

Use this for explicit multi-word phrases that should map to a family:

```json
{
  "phrase_aliases": {
    "treasury board submission": "public_sector_budget_investment",
    "service-level metrics": "analytics_experimentation"
  }
}
```

### `core_evidence_family_priority`

Controls the pinned core evidence families that are always favored before
budgeted retrieval.

Only change this when the candidate's narrative anchor truly differs from the
default order.

## Validation Checklist

Before activating a new or changed profile:

1. Run strategist prep for a known date and profile:

```bash
python3 -m career_agent.cli strategize --date 2026-04-03 --mode export --profile alex-doe
```

2. Inspect a couple of generated `selected_evidence.json` files.
3. Confirm the selector is pulling the intended evidence families.
4. Confirm `known_gaps` are accurate and conservative.
5. Confirm compensation, location, and L0 rules match the candidate's real
   constraints.
6. Only then run the full strategist evaluation.
