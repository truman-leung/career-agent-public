# PRD: Curator — Ingestion Layer (v2)

> **Status:** Active  
> **Version:** 2.1  
> **Component:** Curator  
> **Parent:** Career Agent v2 HLD  
> **Author:** Truman Leung  
> **Contact:** truman.leung@gmail.com
> **Drafting Note:** This PRD was prepared with AI-assisted drafting support and then reviewed, revised, and approved by Default Candidate. The operating requirements and acceptance criteria remain his own.

## 1. Purpose

The Curator is the ingestion layer of Career Agent. Its responsibility is to discover and extract job listings and to persist them to disk in a form that can be deterministically normalized by downstream Python stages. In practical terms, the Curator is responsible for disciplined collection rather than interpretation.

The Curator:

- may be manual, agent-assisted, or externally automated
- must remain read-only with respect to applications
- must preserve freshness and dedup guarantees
- must not perform strategist scoring or ranking
- must keep run-state and dedupe logic in deterministic Python helpers rather than model context

## 2. Primary Requirements

### 2.1 Output Contract

The target internal contract is `raw_batch_v2`, but direct curator output may remain legacy-compatible during migration.

Allowed output shapes:

- preferred: HLD-style per-job JSON with deterministic `artifacts.identity` and `artifacts.capture` fields
- transitional: legacy HLD-style per-job JSON that can be normalized downstream

Non-negotiable output requirements:

- one file per ingested job under `data/raw/jds/`
- stable canonical identity derived from source slug, source-local external id, normalized job URL, and fallback fingerprint
- full raw job description
- raw description provenance fields (`raw_description_source`, `raw_description_chars`, `raw_description_capture_notes`) for new curator output
- sufficient metadata to normalize into canonical v2
- compact final task summaries instead of giant echoed JD payloads

### 2.2 Persistence and Recovery

The Curator must:

- write each job atomically
- update the active profile's processed-id registry immediately after each successful write through deterministic Python helpers
- honor the active profile's freshness keys when present
- support safe restart without reprocessing already-saved jobs
- keep full JD bodies on disk and out of final model responses to avoid output-token exhaustion
- support exact-target same-run repair for Curator-fixable quarantines only
- emit a JSONL event log plus a sidecar run manifest for traceability

### 2.3 Deterministic Downstream Compatibility

The Curator is upstream of deterministic Python stages and must preserve the fields needed by them:

- source and company information
- title and location fields
- salary signals
- seniority signals
- raw description
- raw description provenance
- job URL
- clearance and hiring-eligibility signals where available

The Curator may use models to assist with navigation or metadata extraction, but it must not author or rewrite canonical JD body text. AI is used here as an execution aid rather than as a substitute for source capture. If a model generates or rewrites the body, the record must be explicitly marked and will be quarantined downstream.

### 2.4 Helper-Driven Execution

Navigation may remain agentic, but these responsibilities are deterministic Python helpers:

- run-context packet generation
- pre-detail dedupe/freshness checks
- identity normalization
- file naming and record shaping
- registry updates and alias merging
- event logging and curator-manifest updates

This keeps both manual and scheduled runs token efficient by removing full registry state and long-lived run bookkeeping from chat context.

The same helper layer also supports exact-target retry overwrites for recuration, so repair runs stay narrow without reintroducing direct file writes or registry edits in model context.

## 3. Supported Run Modes

### Scheduled / broad scan
- iterate configured company and LinkedIn sources
- use compact source/query packets rather than reloading the full search configuration in every worker
- ingest matching roles
- write per-job files incrementally

### Manual ingestion
- ingest a single job URL or company careers page
- allow `priority` tagging
- preserve the same data contract as scheduled runs

Manual mode is first-class and remains supported in v2.

## 4. Scope Boundaries

In scope:

- discovery
- navigation
- extraction
- dedup awareness
- incremental persistence
- source failure logging
- deterministic identity and provenance enforcement

Out of scope:

- salary estimation
- strategist scoring
- report generation
- application submission

## 5. v2 Architectural Alignment

The Curator now operates inside a broader dual-mode architecture:

- deterministic normalization and L0 filtering are always downstream Python stages
- the strategist may be manual or automated
- curator implementation can change without changing downstream contracts

This means the Curator must optimize for **contract stability**, not for owning more logic.

## 6. Acceptance Criteria

- Curator output can be normalized into canonical `raw_batch_v2`
- ingestion-quality quarantine can exclude bad JD bodies before downstream filtering without breaking the run
- dedup and freshness controls prevent wasteful re-ingestion
- partial runs are recoverable
- manual ingestion and scheduled ingestion share the same persistence rules
- downstream compile/filter stages can run without manual repair
- duplicate collapse happens before strategist in the normal path, with residual duplicates surfaced in a dedicated report artifact

## 7. April 2, 2026 Addendum

### 7.1 Profile-Aware Curator Context

Curator now resolves an active profile and reads that profile's `career_logic.md` for:

- tier registry
- LinkedIn search configuration
- machine-parseable L0 rules

### 7.2 Profile-Scoped State

Curator logging, manifests, run-context staging, and helper-owned dedupe/freshness state are now profile-scoped.

Raw JD storage remains shared, so compile can continue building a shared raw inventory.

### 7.3 CLI Profile Selection

These curator-adjacent commands now accept `--profile`:

- `prepare-curator-run`
- `curator-precheck`
- `persist-curated-job`
- `finalize-curator-run`
- `run`

If no override is given, the system uses the configured default profile.

Profile-scoped paths are now the primary operating model:

- `data/staging/<profile_slug>/...`
- `data/manifests/<profile_slug>/...`
- `logs/<profile_slug>/...`
- `data/<profile_slug>/processed_ids.json`
- `data/<profile_slug>/fresh_keys.json`

Root-level processed-id and freshness files are legacy compatibility only.
