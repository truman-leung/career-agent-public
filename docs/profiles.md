# Candidate Profiles

> **Version:** 0.2.0
> **Purpose:** Public-safe guide to profile scaffolding, profile resolution, and profile-scoped output boundaries.

Revision history:

- **v0.2.0:** Reduced the exported command examples to the public-safe workflow surface and removed the more reconstructive private operating labels from the public guide.
- **v0.1.0:** Introduced version metadata and added the repo-wide legal notice to the public profile guide.

Career Agent is profile-based. Candidate-sensitive stages resolve an active
profile, read that profile's configuration files, and write profile-scoped
outputs. This document explains the public profile model, the intended
onboarding path, and the boundary between reusable scaffolds and private
candidate material.

## Shipped Profiles

- `Profiles/default/`
  - blank starter scaffold
  - safe to copy for a new candidate
- `Profiles/example/`
  - fully synthetic worked example
  - models a business analyst moving into health tech platform, implementation,
    regulatory operations, and workflow modernization roles

The public export intentionally does not ship personal profiles, runtime
artifacts, or other private candidate materials.

## Folder Layout

Each profile lives under `Profiles/<slug>/` and contains:

- `profile.json`
- `career_logic.md`
- `master_career_database.md`
- `strategist_config.json`
- optional `README.md`

## Active Profile Resolution

Profile resolution order:

1. `--profile <slug>` on a profile-aware command
2. `profiles.default_profile` in `career-agent.yaml`

The public export defaults to `Profiles/default/`.

## Public Workflow Commands

These commands form the intentionally public workflow surface:

- `create-profile`
- `compile`
- `filter`
- `evaluate`
- `report`
- `run`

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

## Public-Safe Demo Flow

The public repo is designed to demonstrate the downstream review workflow
without exposing the full private acquisition model.

For a safe first run:

1. use `Profiles/example/`
2. copy the synthetic filtered batch from `examples/demo/`
3. run `./career-agent evaluate --date 2026-04-03 --mode export --profile example --model gpt-5.4`
4. inspect the exported review bundle and generated reports

## Notes

- Keep real compensation history, recruiter conversations, personal contact
  details, employer-sensitive notes, and live job-search artifacts in the
  private repo or local runtime directories, not in the public mirror.
- Replace the shipped profiles before using the workflow for a real search.

---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
