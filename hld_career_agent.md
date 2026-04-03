# High-Level Architecture: Career Agent v2

> **Status:** Active target architecture  
> **Version:** 2.4  
> **Purpose:** Single architectural source of truth for the dual-mode Career Agent  
> **Author:** Truman Leung  
> **Contact:** truman.leung@gmail.com
> **Drafting Note:** This document was prepared with AI-assisted drafting support and then reviewed, revised, and approved by the human. The architecture, tradeoffs, and acceptance criteria remain human-owned.

> **Updated in v2.4:** Curator documentation now reflects the implemented helper-driven ingestion refactor:
> - compact curator run-context bundles for manual and scheduled runs
> - deterministic Python precheck, identity normalization, persistence, and registry updates
> - per-run curator JSONL logging plus a curator sidecar manifest
> - exact-target retry overwrites through the helper persistence path
> - compile-time duplicate collapse and duplicate reporting before strategist
> - provenance-required new curator writes, while legacy raw files remain readable during migration
>
> **Updated in v2.3:** Strategist documentation now reflects the implemented refactor and guardrails:
> - evaluator/ranker split: single-job evaluator with fresh context per job, plus deterministic Python ranking/materialization
> - queue-driven manual mode with per-job staging artifacts and helper commands
> - hard caps applied deterministically when fatal gaps are present
> - threshold-only ranking for shortlist membership
> - below-threshold evaluated roles rendered as Near Misses instead of receiving numeric ranks
> - helper commands: `career-agent strategize-next` and `career-agent submit-strategist-job`
> - positive claims now require explicit evidence and named missing proof when partial
> - benefit-of-the-doubt scoring is explicitly forbidden
> - win probability must reflect interview likelihood, not theoretical transferability
> - capped roles are recommendation-downgraded deterministically

## 1. System Goal

Career Agent is a job-search evaluation system for Default Candidate. Its purpose is to ingest job postings, apply deterministic filtering, prepare compact evidence and rules packs, evaluate surviving roles through a strategist stage, and render human-readable reports that are suitable for review and action.

The system must support two first-class operating modes:

- **Manual mode:** human-in-the-loop strategist flow using chat/manual LLM interaction, while keeping deterministic Python preprocessing.
- **Automated mode:** unattended strategist execution using a configurable backend/model.

The system is designed to remain extensible. Curator tooling may change, strategist backends may change, and prompt or model choices may evolve over time without disturbing the deterministic core of the pipeline.

## 2. Operating Model

### 2.1 Supported Modes

**Manual mode**
- Curator remains external/manual or agent-assisted.
- Deterministic Python stages always run locally.
- The strategist stage exports a queue-driven per-job bundle for manual chat use.
- The operator advances one job at a time through helper commands.
- Returned per-job strategist JSON is validated before materialization and report rendering.

**Automated mode**
- Curator may still be external, but the post-curation pipeline is unattended.
- The strategist evaluator is executed one canonical job at a time by a configured backend.
- The deterministic ranker computes final scores and ranks after all evaluator jobs complete.
- The validated evaluated batch is rendered deterministically into markdown and HTML.

### 2.2 Unified Execution Surface

The supported CLI surface is:

- `career-agent curate`
- `career-agent prepare-curator-run`
- `career-agent curator-precheck`
- `career-agent persist-curated-job`
- `career-agent finalize-curator-run`
- `career-agent compile`
- `career-agent filter`
- `career-agent strategize`
- `career-agent strategize-next`
- `career-agent submit-strategist-job`
- `career-agent validate-strategist-output`
- `career-agent render-report`
- `career-agent run`

Legacy scripts remain as compatibility shims during migration. They are not the architectural source of truth.

## 3. System Layers

The system is explicitly divided into five layers:

### 3.1 Ingestion

Responsibilities:
- discover and extract candidate jobs
- prepare compact source/query packets for the active run
- use deterministic Python helpers for dedup precheck, persistence, and registry updates
- write per-job raw files
- maintain dedup and freshness state
- preserve JD provenance and source-text integrity

Notes:
- the Curator can be an external browser agent or manual operator
- navigation can remain agentic, but identity normalization, persistence, registry mutation, and run logging are deterministic Python responsibilities
- deterministic downstream normalization is mandatory regardless of curator choice
- token efficiency is a first-class ingest concern: source packets are narrow, browser workers do not load full registry state, and full JDs stay on disk rather than in chat history

### 3.2 Deterministic Normalization and L0 Filtering

Responsibilities:
- compile raw per-job files into a batch
- normalize legacy inputs into canonical v2 records
- collapse residual duplicate postings before strategist consumption and emit a duplicate report artifact
- quarantine ingestion-quality failures before L0 filtering
- queue Curator-fixable quarantines for exact-target recuration
- apply L0 hard filters in Python only
- preserve compatibility artifacts during migration

Guarantees:
- no LLM dependency
- reproducible results given the same inputs
- canonical v2 filtered batch emitted for strategist consumption
- quarantined raw records are excluded deterministically before strategist consumption

### 3.3 Strategist Preparation

Responsibilities:
- load the canonical filtered batch
- collapse duplicate postings into canonical jobs before strategist evaluation
- select canonical L0 survivors only
- generate compact evidence and rules packs
- produce a strategist queue and per-job staging artifacts
- support either:
  - queue-driven manual evaluation, or
  - one-job-at-a-time automated evaluation

Manual strategist staging is queue-based. Each run writes `data/staging/<profile_slug>/{run_date}_strategist/` with a canonical `queue.json`, shared prompt/rules artifacts, and one per-job folder containing the input record, prompt, response template, and validated evaluator output.

### 3.4 Strategist Evaluation

Responsibilities:
- evaluate one surviving canonical job at a time
- score requirements against evidence using a gap-first cynical rubric
- require explicit evidence for positive claims and named missing proof for partial transfer
- estimate compensation where needed
- emit structured evaluator JSON with subscores and cap signals only
- hand off final ranking authority to deterministic Python

Rules:
- freeform markdown is not a strategist source-of-truth artifact
- all authoritative strategist output is validated JSON
- final score and rank are not model-owned fields
- benefit-of-the-doubt scoring is disallowed
- win probability is interview likelihood, not theoretical fit
- deterministic guardrails may downgrade evaluator recommendations when fatal gaps are present
- canonical evaluated batch is the internal truth

The evaluator is required to surface explicit gaps, emit structured hard-cap signals, and pair partial positive claims with named missing proof when full evidence is absent.

### 3.5 Deterministic Rendering and Reporting

Responsibilities:
- materialize canonical evaluated JSON from evaluator outputs plus deterministic ranking logic
- render markdown and HTML deterministically
- optionally produce weekly consolidation from canonical evaluated batches
- maintain backward-compatible legacy report files during migration
- separate ranked roles from Near Misses in the rendered output

Ranking policy:
- weighted strategic scores are computed in Python
- hard caps are applied before shortlist eligibility is decided
- numeric ranks are assigned only when the final score clears the configured threshold
- below-threshold evaluated roles are kept visible as Near Misses without numeric rank

## 4. Canonical Data Contracts

### 4.1 Batch Types

The internal source of truth uses three canonical contracts:

- `raw_batch_v2`
- `filtered_batch_v2`
- `evaluated_batch_v2`

Weekly aggregation uses:

- `weekly_evaluated_batch_v2`

### 4.2 Canonical Record Shape

Every canonical record contains:

- `record_id`
- `source_metadata`
- `job`
- `l0`
- `evaluation`
- `artifacts`

Rules:
- deterministic filter state lives under `l0`
- strategist output lives under `evaluation`
- legacy file provenance is tracked under `artifacts`
- raw JD provenance and ingestion validation must remain inspectable without relying on wrapper-specific behavior

### 4.3 Migration Policy

During migration:

- legacy raw, filtered, and evaluated files may still be written
- adapters normalize legacy artifacts into canonical v2 batches
- report rendering consumes canonical evaluated JSON only
- markdown remains a derived artifact, not a primary strategist artifact

## 5. Configuration Model

Configuration is stored in `career-agent.yaml`.

Supported sections:

- `paths`
- `contracts`
- `curator`
- `strategist`
- `reporting`
- `execution`

Model/backend customization is configuration-driven with CLI overrides.

Strategist config supports:

- default mode
- backend
- model
- temperature
- max output tokens
- timeout

This allows future backend/model swaps without code changes.

## 6. Run State and Guardrails

### 6.1 Validation

Validation is required at every major handoff:

- canonical batch structure validation
- raw-ingestion provenance and body-quality validation before L0
- per-job strategist evaluator validation
- ranker materialization validation
- report rendering from canonical evaluated JSON only

Malformed strategist output must fail before rendering.
Ingestion-quality failures should quarantine records instead of hard-failing the entire run.

### 6.2 Manifest Tracking

Every run date has a pipeline manifest containing:

- config snapshot hash
- stage statuses
- input and output file hashes
- backend/model metadata where applicable
- curator runs also emit a sidecar manifest and JSONL event log with run id, packet ids, dedupe outcomes, and write results

Supported high-level statuses:

- `prepared`
- `awaiting_strategist`
- `validated`
- `rendered`
- `failed`

### 6.3 Weekly Consolidation

Weekly review is built from canonical evaluated batches only. It must not depend on parsing previous markdown reports.

## 7. Component Responsibilities

### Curator
- external/manual or agentic ingestion layer
- writes raw job artifacts
- persists full source JD text incrementally
- returns compact completion summaries rather than giant echoed JD payloads
- does not score or rank

### Compile + Filter
- deterministic Python normalization and L0 gate
- shared provenance/quarantine enforcement for all ingestion paths
- never delegated to an LLM

### Strategist
- evidence-grounded reasoning engine
- JSON-only output contract
- compact deterministic JD views for token efficiency, while full raw JDs remain in canonical storage
- supports queue-driven manual export and one-job-at-a-time automated execution
- evaluator emits subscores and cap signals; ranker owns final score and rank

### Renderer
- deterministic markdown and HTML generation
- ranked shortlist plus Near Misses rendering
- weekly aggregation
- backward-compatible legacy file generation during migration

## 8. Deprecation and Transitional Components

These components are transitional only:

- `Orchestrator/orchestrator.py`
- legacy shell sequencing that assumes markdown-first strategist output
- duplicated strategist entrypoints that bypass the unified CLI

They may remain as wrappers for compatibility, but they are not the active architecture.

## 9. Documentation Policy

- The HLD defines the supported architecture and operating model.
- PRDs define component behavior and contracts.
- Prompt files define active strategist/curator operating instructions.
- README or workflow docs describe usage, not architecture.
- Deprecated paths must never be described as current behavior.
- Schema examples must match the implemented canonical v2 contracts.

## 10. April 2, 2026 Addendum

### 10.1 Multi-Profile Architecture

The system no longer assumes a single hardcoded candidate. Candidate-sensitive stages resolve an active profile from:

1. CLI `--profile`
2. config `profiles.default_profile`
3. legacy Truman fallback from `Context/` only during migration

`Profiles/default/` is now the canonical Truman profile. `Profiles/default/` is shipped as a neutral starter/example profile.

### 10.2 Profile-Scoped Artifacts

Candidate-sensitive outputs are isolated under profile subdirectories:

- `data/staging/<profile_slug>/...`
- `data/filtered/<profile_slug>/...`
- `data/contracts/<profile_slug>/...`
- `data/reports/<profile_slug>/...`
- `data/manifests/<profile_slug>/...`
- `logs/<profile_slug>/...`

Profile-specific dedupe/freshness registries are also isolated.

Raw ingestion and raw compile outputs remain shared.

### 10.3 Strategist Refactor

The strategist architecture now includes:

- lossless deterministic evidence extraction from the profile master career database
- deterministic job-aware evidence selection
- shared global selector logic with profile-specific alias/gap extensions
- model-aware prompt budgets that do not affect relevance ranking
- evidence-budget calibration against the current strategist prompt shape
- `strategize --force-rerun` for a fresh per-date strategist rebuild

### 10.4 Profile-Aware Context Consumption

Curator uses the selected profile's `career_logic.md`.

Strategist uses the selected profile's:

- `master_career_database.md`
- `career_logic.md`
- `strategist_config.json`

`strategist_config.json` carries machine-stable candidate-specific selector extensions such as:

- `known_gaps`
- `tag_aliases`
- `phrase_aliases`
- `core_evidence_family_priority`

### 10.5 Profile Authoring

New profiles may be created manually or drafted with an LLM agent. LLM drafting is recommended for speed, but human review is mandatory before activation.
