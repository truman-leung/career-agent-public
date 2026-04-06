# Career Agent

Career Agent is a human-in-the-loop job opportunity triage system for turning
raw job postings into a reviewable shortlist. It combines browser-assisted job
capture, deterministic filtering and validation, and structured LLM-based
evaluation so noisy postings can be processed into something a candidate can
actually act on.

This repository is intentionally opinionated about where AI belongs. Models are
used where structured judgment is useful, but deterministic Python remains
responsible for persistence, validation, ranking, and report generation. The
goal is to demonstrate careful workflow design rather than fully automated
decision-making.

It includes:

- a browser-driven Curator for job discovery and JD capture
- deterministic Python helpers for identity, dedupe, persistence, manifests, and reporting
- a Strategist workflow for structured role evaluation
- profile-based configuration for different candidate contexts
- report generation for shortlist review and follow-up

This public repository was prepared with AI-assisted drafting support and then
reviewed, revised, and packaged by its author. AI is used in this project as an
execution and drafting aid, but the repository is meant to demonstrate
structured design, explicit guardrails, and human review rather than unexamined
generated output.

## Why This Project Exists

Most job boards are good at discovery and much weaker at evaluation. Career
Agent focuses on the second problem: once a posting has been found, how should
it be normalized, filtered, reviewed, and prioritized without relying on a
black-box recommender or a pile of inconsistent manual notes?

## Design Principles

- keep runtime artifacts out of git
- separate deterministic pipeline state from model judgment
- support profile-based candidate configuration
- make it easy to swap local and hosted model backends
- make AI outputs auditable, bounded, and easy to validate

## Repository shape

- `career_agent/` — core pipeline code
- `scripts/` — utility scripts and pipeline entrypoints
- `Profiles/default/` — generic starter profile
- `Profiles/example/` — synthetic worked example for a RevOps and business systems candidate
- `examples/demo/` — demo-safe strategist fixture and walkthrough
- `.agent/workflows/` — agent execution workflows
- `Curator Agent/` and `Strategy Agent/` — prompt and product docs

## Quick Start

1. Create or customize a profile:

```bash
python3 -m career_agent.cli create-profile --profile your-slug --name "Your Name"
```

2. Fill in:

- `Profiles/your-slug/career_logic.md`
- `Profiles/your-slug/master_career_database.md`
- `Profiles/your-slug/strategist_config.json`

3. Run the pipeline stages you need.

## Demo-Safe First Run

If you want to see the strategist flow without using personal job-search data:

```bash
mkdir -p data/contracts/example
cp examples/demo/example_filtered_batch_v2.json data/contracts/example/2026-04-03_filtered_batch_v2.json
./career-agent strategize --date 2026-04-03 --mode export --profile example --model gpt-5.4
```

This exercises the profile system, strategist export path, and structured-output
contract using only synthetic sample material. The copied fixture under
`data/contracts/example/` is a runtime-only onboarding step and should remain
untracked.

## Notes

- This public repo intentionally excludes personal candidate data, generated outputs, and runtime logs.
- Use `Profiles/example/` and `examples/demo/` if you want a safe first run after clone.
- Use your own browser/session setup and your own candidate profiles before running live ingestion.
