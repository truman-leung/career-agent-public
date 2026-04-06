# PRD: Strategist — Reasoning Layer (v2)

> **Status:** Active
> **Version:** 0.1.0
> **Component:** Strategist
> **Parent:** Career Agent v2 HLD
> **Author:** Truman Leung
> **Contact:** truman.leung@gmail.com
> **Drafting Note:** This PRD was prepared with AI-assisted drafting support and then reviewed, revised, and approved by Project Author. The evaluation policy, guardrails, and operating assumptions remain human-owned.

> **Updated in v0.1.0:**
> - reset strategist document revisions to the semver-style standard used elsewhere in the repo
> - clarified that the active strategist runtime evaluates one canonical job per LLM call and expects `strategist_record_evaluation_v2`
> - constrained legacy whole-batch `strategist_response_v2` handling to explicit manual-import validation only
> - documented the current strategist implementation split between preparation, queue lifecycle, materialization, and automated execution behind the stable `career_agent.strategist_service` facade

## 1. Purpose

The Strategist is the reasoning layer of Career Agent. It evaluates canonical L0 survivors against compact evidence and rules packs and produces validated JSON that downstream Python ranker and renderer stages use to materialize canonical evaluated output and human-readable reports. In other words, the Strategist supplies structured judgment, while deterministic Python remains responsible for ranking, rendering, and final materialization.

The Strategist is no longer markdown-first. In v2:

- authoritative output is canonical JSON
- markdown and HTML are deterministic derived artifacts
- manual chat and automated execution are both first-class
- evaluator output is per-job, not batch-wide
- final ranking authority belongs to deterministic Python, not the LLM

This separation is deliberate. AI is used for constrained evaluation where nuanced judgment is useful, but the workflow does not delegate ownership of final ranking, contract validation, or report generation to the model.

## 2. Inputs

The Strategist consumes:

- canonical `filtered_batch_v2`
- compact evidence pack derived from the master career database
- compact rules pack derived from scoring and policy rules
- canonical job queue prepared in Python
- one compact input record per strategist evaluator job

Curator extraction and browser navigation remain Curator-owned concerns. DOM heuristics, selector recovery, and LinkedIn traversal rules do not belong in Strategist prompts or acceptance criteria.

The Strategist does not need the full raw architecture docs on every run.

Canonical runtime note:

- every live strategist session is built around one queued canonical job
- Python provides the exact single-record response template for that job
- legacy whole-batch `strategist_response_v2` payloads are accepted only when `validate-strategist-output` is explicitly pointed at a historical/manual-import JSON file
- that legacy import path is not part of the active strategist prompt or automated backend flow

## 3. Output Contract

The Strategist must return JSON only.

During execution, the immediate evaluator response payload contains:

- `schema_version`
- `batch_type: strategist_record_evaluation_v2`
- `canonical_record_id`
- `normalized_job_key`
- `alias_record_ids`
- `evaluation`

Required evaluation minimums:

- `status`
- `evaluated_at`
- `strategist_model`
- `summary`
- `match_score`
- `action_item`
- `strategic_score_breakdown`
- `cap_signals`

Evaluator output must not include:

- `rank`
- final `strategic_score`

Ranker-owned fields:

- `raw_strategic_score`
- `strategic_score`
- `rank`

The validated per-job evaluator outputs are combined by the deterministic ranker to produce canonical `evaluated_batch_v2`.

## 4. Supported Modes

### Manual export/import

- Python prepares a strategist queue and per-job bundles
- operator advances one job at a time with helper commands
- each returned per-job JSON payload is validated and stored independently
- once all required jobs are complete, canonical evaluated batch is materialized
- markdown and HTML are rendered deterministically

Manual strategist runs are queue-driven rather than folder-browsed. The supported helper flow is:

- `career-agent strategize --mode export --profile <slug>`
- `career-agent strategize-next --profile <slug>`
- `career-agent submit-strategist-job --profile <slug>`
- `career-agent validate-strategist-output --profile <slug>`

Manual staging artifacts are profile-scoped under `data/staging/<profile_slug>/<run_date>_strategist/`.

### Automated execution

- Python prepares the strategist queue
- configured backend/model is called one canonical job at a time with fresh context
- each per-job response JSON is validated immediately
- deterministic ranker materializes canonical evaluated batch after evaluator completion
- markdown and HTML are rendered deterministically

## 5. Reasoning Policy

The Strategist remains governed by the cynical hiring manager lens:

- do not hallucinate qualifications
- only credit evidence the pack can support
- score partial transfer explicitly
- every partial positive claim must name the missing proof
- do not give benefit-of-the-doubt credit for adjacent or implied experience
- win probability must mean interview likelihood, not theoretical transferability
- prefer false negatives over false positives
- round down when uncertain
- score from the perspective of gaps and failure risk, not optimistic overall fit

## 6. Scoring Requirements

The evaluator must produce:

- evidence-grounded requirement scoring
- overall `match_score`
- compensation estimate where relevant
- gap analysis
- continuous strategic subscores for:
  - `domain_fit`
  - `comp_alignment`
  - `career_trajectory`
  - `win_probability`
- structured hard-cap signals
- structured matched competencies with direct evidence and named gaps for partial scores

The deterministic ranker must:

- compute weighted `raw_strategic_score`
- apply hard caps when fatal gaps are present
- downgrade `apply_recommendation` conservatively when cap signals remain present after validation
- assign numeric ranks only to roles meeting the ranking threshold
- place below-threshold evaluated roles into Near Misses without numeric rank

Threshold-only ranking means every evaluated canonical role may still receive a final score, but shortlist rank numbers are reserved for roles that clear the configured threshold after all caps are applied.

## 7. Configurability

The strategist stage must be configurable by file and overrideable by CLI:

- mode
- backend
- model
- temperature
- token/output budget
- timeout

This allows backend/model swaps without rewriting the pipeline.

Strategist runtime may be fully separate from Curator runtime:

- Curator may use a lighter local model and endpoint for browser-time helper tasks
- Strategist may use a different local or remote model and endpoint for post-capture evaluation
- manual strategist mode remains supported unchanged even when local Curator mode is enabled

The supported helper commands are:

- `career-agent strategize --mode export --profile <slug>`
- `career-agent strategize-next --profile <slug>`
- `career-agent submit-strategist-job --profile <slug>`
- `career-agent validate-strategist-output --profile <slug>`
- `career-agent render-report --profile <slug>`

## 8. Validation Requirements

The system must reject evaluator responses that:

- contain the wrong `canonical_record_id`, `normalized_job_key`, or `alias_record_ids`
- omit required evaluation fields
- omit required strategic subscores or cap signals
- include rank or final strategic score
- fail canonical batch validation after ranker materialization

No report rendering may occur until validation succeeds.

## 9. Acceptance Criteria

- manual strategist flow is supported end-to-end
- automated strategist flow is supported end-to-end
- output is JSON-first and canonical
- markdown/HTML generation is deterministic and downstream
- backend/model selection is config-driven with CLI overrides
- duplicate postings are collapsed before ranking
- evaluator runs with fresh context per canonical job
- ranker enforces hard caps and threshold-only ranking
- rendered output distinguishes ranked roles from Near Misses

## 10. April 2, 2026 Addendum

### 10.1 Profile-Aware Strategist Inputs

The strategist is now profile-aware. For the active profile it reads:

- `master_career_database.md`
- `career_logic.md`
- `strategist_config.json`

Truman now lives at `Profiles/default/`. `Profiles/default/` is a shipped starter profile.

Candidate-sensitive strategist artifacts are profile-scoped:

- `data/staging/<profile_slug>/...`
- `data/contracts/<profile_slug>/...`
- `data/reports/<profile_slug>/...`

Legacy `Context/` remains Truman-only migration fallback, not the primary operating model.

### 10.2 Evidence Architecture

The strategist no longer truncates evidence during extraction. The architecture is now:

1. lossless deterministic extraction into `evidence_cards`
2. pinned core evidence families
3. deterministic job-aware selection
4. model-specific budget enforcement at prompt time only

Relevance ranking is model-agnostic. Budgets only control how much already-ranked evidence is included.

### 10.3 Profile-Specific Selector Extensions

`strategist_config.json` may extend the shared selector engine with:

- `known_gaps`
- `tag_aliases`
- `phrase_aliases`
- `core_evidence_family_priority`
- `selector_notes`

The base selector engine remains global and deterministic; profiles supply additive configuration only.

### 10.4 New Strategist Artifacts

Each job staging directory now includes `selected_evidence.json`. Prompts use `Job Evidence Context` rather than dumping the full evidence pack into every evaluation request.

### 10.5 Calibration and Fresh Reruns

The strategist now supports:

- `career-agent calibrate-evidence-budget`
- `career-agent strategize --force-rerun`

Calibration compares budgeted prompts against the same-model full-evidence baseline. `--force-rerun` archives any existing strategist run directory for the date and rebuilds it fresh.

### 10.6 Profile Authoring Policy

New candidate profiles may be drafted by a human or by an LLM agent. LLM drafting is recommended for speed, but human review is mandatory before activation. No profile-authored alias or gap may imply unsupported experience.

## Revision History

- **v0.1.0:** Reset this document to semver-style revisions, clarified the active one-job-at-a-time strategist runtime contract, and documented the stable strategist-service facade plus focused internal runtime modules.
- **legacy v2.4.0:** Clarified the canonical one-job-at-a-time strategist runtime contract, constrained legacy whole-batch `strategist_response_v2` handling to explicit manual-import validation only, and aligned prompt/runtime ownership of ranking fields.
- **legacy v2.3:** Documented the evaluator/ranker split, queue-driven manual mode, deterministic hard caps and threshold-only ranking, Near Miss rendering, helper commands, and anti-sycophancy guardrails.
