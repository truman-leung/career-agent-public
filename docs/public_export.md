# Public Repo Export

This repo is a private working tree with personal profiles, generated outputs, and runtime state.

Do not scrub it in place.

This publication path is intentionally explicit about the use of AI. The public
repo includes AI-assisted documentation, AI-assisted workflow components, and a
synthetic worked example that was drafted with AI support and then reviewed,
revised, and packaged by Default Candidate. The objective is to show thoughtful use
of AI as a drafting and execution aid, not to present unreviewed generated
material as final work.

Use the export script to build a separate GitHub-ready copy that:

- excludes `Context/`, `data/`, and `logs/`
- excludes private profiles such as `Profiles/default/` and `Profiles/example/`
- rewrites personal defaults to generic `default` / `example` profile names
- rewrites known personal identifiers and machine-local paths
- keeps only the public-safe test surface
- ships a synthetic worked example profile plus a demo-safe strategist fixture
- creates placeholder runtime directories with `.gitkeep`
- writes a generic `README.md`

## Usage

From the repo root:

```bash
python3 scripts/export_public_repo.py --output /tmp/career-agent-public
```

Then inspect the result:

```bash
cd /tmp/career-agent-public
rg -n "Default Candidate|email@example.com|linkedin.com/in/example|Profiles/default|Profiles/example|Example Company|Example Employer|Example Platform|Example SaaS" . \
  --glob '!Orchestrator/PRD_Orchestrator_v1.md' \
  --glob '!Curator Agent/PRD/PRD_Curator_Ingestion_Agent_v1.md' \
  --glob '!Strategy Agent/PRD/PRD_Strategist_Reasoning_Agent_v1.md' \
  --glob '!hld_career_agent.md'
```

The verification search should return no matches. The authored PRD/HLD docs are
allowed to keep Default Candidate and `email@example.com` as explicit credit
lines.

Then run the public-safe smoke tests:

```bash
python3 -m pytest tests/test_profiles.py tests/test_evidence.py tests/test_curator_context.py tests/test_curator_cli.py tests/test_strategist_prep.py tests/test_strategist_queue.py tests/test_strategist_force_rerun.py
```

And try the demo-safe onboarding flow:

```bash
mkdir -p data/contracts/example
cp examples/demo/example_filtered_batch_v2.json data/contracts/example/2026-04-03_filtered_batch_v2.json
./career-agent strategize --date 2026-04-03 --mode export --profile example --model gpt-5.4
```

## Recommended publication flow

1. Export to a clean directory outside this repo.
2. Review the generated `README.md`.
3. Run a quick grep for personal strings.
4. Initialize a fresh git repo in the exported directory.
5. Push that exported directory to GitHub.

## Notes

- The exported repo is intended to be portfolio-safe, not a byte-for-byte copy of the private working tree.
- Runtime outputs should stay out of version control.
- The exported repo ships `Profiles/default/` plus the synthetic `Profiles/example/`.
