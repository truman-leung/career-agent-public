# Career Agent

Career Agent is a human-in-the-loop job opportunity triage pipeline.

It combines:

- a browser-driven Curator for job discovery and JD capture
- deterministic Python helpers for identity, dedupe, persistence, manifests, and reporting
- a Strategist workflow for structured role evaluation
- report generation for shortlist review

This public repository was prepared with AI-assisted drafting support and then
reviewed, revised, and packaged by its author. AI is used in this project as an
execution and drafting aid, but the repository is meant to demonstrate
structured design, explicit guardrails, and human review rather than unexamined
generated output.

## Design goals

- keep runtime artifacts out of git
- separate deterministic pipeline state from model judgment
- support profile-based candidate configuration
- make it easy to swap local and hosted model backends

## Repository shape

- `career_agent/` — core pipeline code
- `scripts/` — utility scripts and pipeline entrypoints
- `Profiles/default/` — generic starter profile
- `Profiles/example/` — synthetic worked example (business analyst moving into health tech)
- `examples/demo/` — demo-safe strategist fixture and walkthrough
- `.agent/workflows/` — agent execution workflows
- `Curator Agent/` and `Strategy Agent/` — prompt and product docs

## Quick start

1. Create or customize a profile:

```bash
python3 -m career_agent.cli create-profile --profile your-slug --name "Your Name"
```

2. Fill in:

- `Profiles/your-slug/career_logic.md`
- `Profiles/your-slug/master_career_database.md`
- `Profiles/your-slug/strategist_config.json`

3. Run the pipeline stages you need.

## Notes

- This public repo intentionally excludes personal candidate data, generated outputs, and runtime logs.
- Use `Profiles/example/` and `examples/demo/` if you want a safe first run after clone.
- Use your own browser/session setup and your own candidate profiles before running live ingestion.
