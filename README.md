# Career Agent

> **Version:** 0.2.0
> **Purpose:** Public-safe portfolio overview of the Career Agent system.

Revision history:

- **v0.2.0:** Abstracted the public terminology around capture and review, reduced the shipped command/test/script surface, and kept the public repo focused on architecture, contracts, and demo-safe workflows instead of the full operator model.
- **v0.1.2:** Removed the private export/publish machinery from the shipped public mirror while keeping the public product, demo, and legal surfaces intact.
- **v0.1.1:** Tightened the Phase 1 export boundary to exclude reconstructive operator docs and emit fixed public-safe profile bundles.
- **v0.1.0:** Introduced the public-safe README, the legal root files, and the Phase 1 public/private documentation split.

Career Agent is a human-in-the-loop job review system for turning roles found
on public career sites and employer job pages into structured review outputs.
The public repository focuses on the system architecture, data contracts, and
bounded decision flow without publishing the most reconstructive details of the
private acquisition and operator model.

This public repository is intentionally opinionated about where AI belongs.
Models are used where structured judgment is useful, but deterministic Python
remains responsible for persistence, validation, ranking, and report
generation. The goal is to demonstrate careful workflow design rather than
fully automated decision-making.

## Why This Project Exists

Most job boards are good at discovery and much weaker at evaluation. Career
Agent focuses on the second problem: once a role has been found, how should it
be normalized, screened, reviewed, and prioritized without relying on a
black-box recommender or a pile of inconsistent manual notes?

## Design Principles

- keep runtime artifacts out of git
- separate deterministic pipeline state from model judgment
- support profile-based candidate configuration
- preserve explicit stage boundaries and review handoffs
- make it possible to swap model backends without rewriting the pipeline
- make AI outputs auditable, bounded, and easy to validate

## Public Repository Shape

- `career_agent/` — core pipeline code
- `scripts/` — intentionally public utility scripts and pipeline entrypoints
- `Profiles/default/` — fixed public starter scaffold generated during export
- `Profiles/example/` — fixed synthetic demo profile generated during export
- `examples/demo/` — demo-safe review fixture and walkthrough
- `docs/public_architecture_summary.md` — public-safe system design summary
- `docs/public_curator_summary.md` — public-safe source-capture summary
- `docs/public_strategist_summary.md` — public-safe structured-review summary

## Quick Start

1. Create or customize a profile:

```bash
python3 -m career_agent.cli create-profile --profile your-slug --name "Your Name"
```

2. Fill in:

- `Profiles/your-slug/career_logic.md`
- `Profiles/your-slug/master_career_database.md`
- `Profiles/your-slug/strategist_config.json`

3. Run the public pipeline stages you need:

- `./career-agent compile`
- `./career-agent filter`
- `./career-agent evaluate`
- `./career-agent report`
- `./career-agent run`

## Demo-Safe First Run

If you want to see the structured review flow without using personal job-search
data:

```bash
mkdir -p data/contracts/example
cp examples/demo/example_filtered_batch_v2.json data/contracts/example/2026-04-03_filtered_batch_v2.json
./career-agent evaluate --date 2026-04-03 --mode export --profile example --model gpt-5.4
```

This exercises the profile system, exported review bundle, and structured-output
contract using only synthetic sample material. The copied batch under
`data/contracts/example/` is a local runtime-only setup step and should stay
untracked.

## Public/Private Documentation Split

This public export is Phase 2 of the portfolio/IP split:

- the private working repo keeps the full HLD and PRDs
- the export withholds reconstructive prompt, workflow, operator, and recovery surfaces
- the public repo keeps enough code and documentation to show architecture, contracts, and failure handling
- the public repo replaces the most revealing public labels and operational entrypoints with a narrower public-safe surface

## Notes

- This public repo intentionally excludes personal candidate data, generated outputs, and runtime logs.
- Use `Profiles/example/` and `examples/demo/` if you want a safe first run after clone.
- Use your own candidate profiles before running live acquisition or review against real roles.
- Use `./career-agent --help` or `python -m career_agent.cli --help` to inspect the supported public command surface.
---

### License & Intellectual Property Notice
**Copyright © 2026 Truman Chi Yau Leung. All rights reserved.**

The raw syntax in this repository was generated via AI assistance. However, the system architecture, API integration, requirements, logic compilation, and agentic orchestration are the proprietary intellectual property of Truman Chi Yau Leung.

The structural arrangement and access to the backend service are licensed under the **PolyForm Noncommercial 1.0.0 License** and are subject to the project's Terms of Service.

* **Personal Use:** Free of charge. Requires a valid API key.
* **Commercial Use:** Strictly prohibited without a paid commercial license agreement.

By cloning this repository or utilizing the API, you agree to the `TERMS_OF_SERVICE.md`.
