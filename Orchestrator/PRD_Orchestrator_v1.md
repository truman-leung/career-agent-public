# PRD: The Orchestrator — Infrastructure Layer

> **Document Type:** Product Requirements Document  
> **Component:** Orchestrator (Infrastructure Layer)  
> **Parent Document:** HLD — Autonomous Career-Fit Engine (MVP)  
> **Version:** 1.1
> **Status:** Deprecated — Superseded
> **Author:** Truman Leung  
> **Contact:** truman.leung@gmail.com  
> **Drafting Note:** This historical PRD was prepared with AI-assisted drafting support and then reviewed, revised, and approved by Default Candidate.
> **Date:** 2026-03-29

---

> **Deprecation Notice (v1.1):** `orchestrator.py` is superseded by modular pipeline scripts in `scripts/`:
> - `scripts/compile_raw.py` — Compile per-job JD files → consolidated JSON
> - `scripts/l0_filter.py` — Deterministic L0 pre-filter (Python, zero tokens)
> - `scripts/assemble_report.py` — Merge L0 + L1/L2 → email-ready HTML report
> - `scripts/run_pipeline.sh` — Sequential pipeline runner
>
> Strategist is invoked via `.agent/workflows/run-strategist.md` or `strategist.py`/`strategist_ag.py`. This PRD is kept for historical reference.

## 1. Purpose

This PRD defines the requirements for the Orchestrator, which served as the infrastructure layer of the Autonomous Career-Fit Engine. The Orchestrator sequences agent execution, passes the correct file paths and context documents to each agent, logs execution status, handles failure recovery, and surfaces the final report for human review.

The Orchestrator is plumbing. It does not reason about job listings, evaluate fit, modify data, or submit applications. Its purpose is to coordinate the components that do.

---

## 2. Problem Statement

The Career-Fit Engine is a multi-agent system with two independent agents (Curator and Strategist) that must execute in sequence, share data through a file-based contract, and recover gracefully from failures. Without a coordinator, the human operator must manually trigger each agent, pass the correct file paths, verify outputs exist, and remember where the pipeline broke.

The Orchestrator eliminates this manual coordination. It turns a multi-step, error-prone process into a single command.

---

## 3. Scope

### 3.1 In Scope (MVP — Implemented)

| Area | Detail |
|---|---|
| **Pipeline sequencing** | Curator → Strategist (daily) and Strategist-only (weekly consolidation) |
| **Agent invocation** | Antigravity (default, both agents) and Claude Code (alternative, Strategist only) |
| **CLI interface** | Full pipeline, single-step, manual ingestion, priority ingestion, weekly consolidation, resume, dry-run |
| **Crash recovery** | Persists pipeline state to disk. Resumes from the failed step on `--resume`. |
| **Randomized scheduling** | 0–120 minute random delay for scheduled runs to reduce LinkedIn detection fingerprint |
| **Logging** | Dual output: file (debug) + stdout (info). Orchestrator log at `logs/[DATE]_run.log`. |
| **Setup validation** | `--dry-run` checks all directories, context files, prompt files, dedup registry, and Antigravity availability |
| **Output parsing** | Parses Curator's `{ run_metadata, records }` wrapper format to log record counts and source status |
| **Platform portability** | Runs on macOS (launchd) and Linux (cron). Python 3.10+ stdlib only — zero pip dependencies. |

### 3.2 Out of Scope (MVP)

- Agent-internal logic (L0 filtering, gap analysis, scoring — all owned by the Strategist)
- Data modification or enrichment of any kind
- Application submission or drafting
- Notification delivery (email, Slack, macOS notifications)
- Deduplication logic (owned by the Curator; the Orchestrator reads the registry for validation only)
- Direct Anthropic API calls (Claude Code handles its own API interaction)
- Unraid migration or MCP server integration (Phase 3)

---

## 4. User Stories

**U1 — Automated daily pipeline**  
As Truman, I want to run `python3 orchestrator.py` (or have it triggered by launchd) and have the full pipeline execute end-to-end: Curator ingests, Strategist evaluates, and the Strategic Review lands in `data/reports/` ready for me to read.

**U2 — Manual single-URL ingestion**  
As Truman, when someone sends me a job link, I want to run `python3 orchestrator.py --url "https://..."` and have it ingested and evaluated in one command — not two separate steps.

**U3 — Priority ingestion**  
As Truman, when I spot a high-signal role, I want to run `python3 orchestrator.py --priority "https://..."` and have the Curator tag it as priority so the Strategist processes it first.

**U4 — Company page scrape**  
As Truman, I want to run `python3 orchestrator.py --company-url "https://..."` to scrape an entire company career page through the Curator → Strategist pipeline.

**U5 — Weekly consolidation**  
As Truman, at the end of each week I want to run `python3 orchestrator.py --weekly` to have the Strategist re-rank all daily evaluated records into a single Weekly Strategic Review.

**U6 — Crash recovery**  
As Truman, if the pipeline fails mid-run (e.g., Antigravity crashes), I want to run `python3 orchestrator.py --resume` and have it pick up from the failed step without re-running completed steps.

**U7 — Runner switching**  
As Truman, I want to run the Strategist through Claude Code instead of Antigravity by passing `--runner claude_code`, without changing any configuration files.

**U8 — Setup validation**  
As Truman, I want to run `python3 orchestrator.py --dry-run` to verify that all directories exist, all context files are present, all prompt files are findable, and Antigravity is on my PATH — before I commit to a full run.

**U9 — Single-step execution**  
As Truman, I want to run only the Curator (`--step curator`) or only the Strategist (`--step strategist`) independently, for debugging or when one step has already completed.

**U10 — Scheduled run with detection avoidance**  
As Truman, when the pipeline is triggered by launchd/cron, I want it to delay by a random 0–120 minutes before starting, so LinkedIn doesn't see a perfectly timed daily bot hitting their servers at 06:00:00 every morning.

---

## 5. Component Specification

| Attribute | Value |
|---|---|
| **Component Name** | Orchestrator |
| **Role** | Infrastructure — sequence, pass files, log, recover |
| **Implementation** | `orchestrator.py` — single Python file, stdlib only |
| **Runtime** | Python 3.10+ |
| **Hosting** | MacBook (current), Linux VM on Unraid (future) |
| **Trigger** | `launchd` daily schedule, `cron` (Linux), or manual CLI |
| **Dependencies** | Zero pip packages. Antigravity CLI on PATH. Optional: Claude Code CLI. |

---

## 6. Pipeline Architecture

### 6.1 Daily Pipeline

```
TRIGGER (launchd / cron / manual)
  │
  ├── [if --scheduled] Apply random 0–120min delay
  │
  ├── STEP 1: CURATOR (Antigravity)
  │     Input:  Curator Agent/curator_instructions.md + Context/career_logic.md
  │     Output: data/raw/[DATE]_job_listings.json
  │
  └── STEP 2: STRATEGIST (Antigravity or Claude Code)
        Input:  data/raw/[DATE]_job_listings.json + Context/Truman_Leung_Master_Career_Database.md + Context/career_logic.md
        Output: data/reports/[DATE]_Strategic_Review.md + data/reports/[DATE]_evaluated_records.json
```

### 6.2 Weekly Consolidation

```
TRIGGER (manual: --weekly)
  │
  └── STRATEGIST (consolidation mode)
        Input:  data/reports/*_evaluated_records.json (all daily reports for the week)
        Output: data/reports/[DATE]_Weekly_Strategic_Review.md + data/reports/[DATE]_weekly_evaluated_records.json
```

### 6.3 Manual Ingestion

```
TRIGGER (--url / --priority / --company-url)
  │
  ├── CURATOR (manual mode — single URL or company page)
  │     Extra args: url, ingestion_mode=manual, priority=true/false
  │
  └── STRATEGIST (daily mode — evaluates the new record(s))
```

---

## 7. Agent Runner Abstraction

The Orchestrator dispatches work through the `AgentRunner` class, which abstracts the CLI interface for each agent runtime.

### 7.1 Supported Runners

| Runner | Binary | Curator | Strategist | Status |
|---|---|---|---|---|
| **Antigravity** | `antigravity` | Yes (always) | Yes (default) | Active |
| **Claude Code** | `claude` | No | Yes (alternative) | Implemented |

### 7.2 Antigravity Invocation Pattern

```
antigravity run --skill <prompt_file> --arg key=value [--arg key=value ...]
```

The Orchestrator passes:

**To the Curator:**
- `output_path` — where to write the JSON output
- `run_date` — ISO date for file naming
- `run_id` — UUID for session correlation
- `career_logic_path` — path to `Context/career_logic.md`
- `processed_ids_path` — path to `data/processed_ids.json`
- `max_page_loads` — rate limit (90)
- `ingestion_mode` — "scheduled" or "manual"
- `url` / `company_url` — for manual ingestion mode
- `priority` — "true" if `--priority` flag was used

**To the Strategist:**
- `input_path` — Curator output file or reports directory (weekly mode)
- `output_report` — path for Strategic Review markdown
- `output_json` — path for evaluated records JSON
- `master_resume` — path to Master Career Database
- `career_logic` — path to career_logic.md
- `run_date`, `run_id` — session metadata
- `mode` — "daily" or "weekly"
- `max_evaluations` — rate limit (20)

### 7.3 Claude Code Invocation Pattern

```
claude -p "<full_prompt>"
```

For Claude Code, the Orchestrator reads all context files (prompt, master resume, career logic, input records) and composes them into a single prompt string. Claude Code writes output files based on instructions in the prompt.

### 7.4 Future: Automatic Runner Switching

Not implemented. When built, logic will select the runner based on agent type, model availability, and a configuration flag. The Orchestrator's `AgentRunner` abstraction already supports this — only the selection logic needs to be added.

---

## 8. Crash Recovery

Per HLD Section 5.3: "Orchestrator crash — Log last successful step. Resume from that step on next run."

### 8.1 State Persistence

Before each pipeline step, the Orchestrator writes a state file to `logs/pipeline_state.json`:

```json
{
  "run_date": "2026-03-29",
  "run_id": "a1b2c3d4",
  "current_step": "strategist",
  "started_at": "2026-03-29T07:14:22Z"
}
```

On failure, the state is updated with `failed_step` and `failed_at`. On success, the state file is deleted.

### 8.2 Resume Behaviour

`python3 orchestrator.py --resume` reads the state file:

- If `failed_step` exists: resume the pipeline from that step.
- If no state file or no `failed_step`: run the full pipeline from the beginning.
- Resume preserves the original `run_date` and `run_id` in the state but generates new ones for the resumed execution.

### 8.3 State File Location

`logs/pipeline_state.json` — co-located with run logs for easy inspection.

---

## 9. Logging

### 9.1 Log Output

| Destination | Level | Format |
|---|---|---|
| `logs/[DATE]_run.log` | DEBUG | `[ISO-8601] [LEVEL] [ORCHESTRATOR] MESSAGE` |
| stdout | INFO | `HH:MM:SS \| LEVEL \| MESSAGE` |

The Orchestrator's log is separate from the Curator's log (`logs/[DATE]_curator_run.log`). Each agent owns its own log file.

### 9.2 Logged Events

| Event | Level |
|---|---|
| Pipeline start (date, run ID, runner) | INFO |
| Step start/completion | INFO |
| Randomized delay applied | INFO |
| Curator record counts and source status | INFO |
| Strategist output file paths | INFO |
| Pipeline completion | INFO |
| Step failure | ERROR |
| Missing files or directories | WARNING |
| Agent subprocess stderr output | WARNING |
| Agent subprocess timeout | ERROR |
| Agent binary not found on PATH | ERROR |
| Full subprocess command (truncated) | DEBUG |
| Agent stdout (last 20 lines) | DEBUG |

### 9.3 Curator Output Parsing

After the Curator step succeeds, the Orchestrator reads the output JSON and logs:
- Total record count
- Sources completed vs. failed
- Duplicates skipped

This parsing handles both the canonical `{ run_metadata, records }` wrapper format and a flat array fallback.

---

## 10. Setup Validation

`python3 orchestrator.py --dry-run` checks:

| Check | Type | On Missing |
|---|---|---|
| `career-agent/` (base directory) | Directory | — |
| `data/raw/` | Directory | Auto-create |
| `data/reports/` | Directory | Auto-create |
| `logs/` | Directory | Auto-create |
| `Context/` | Directory | Auto-create |
| `Curator Agent/` | Directory | Auto-create |
| `Strategy Agent/` | Directory | Auto-create |
| `Context/Truman_Leung_Master_Career_Database.md` | File | WARN |
| `Context/career_logic.md` | File | WARN |
| `Curator Agent/curator_instructions.md` | File | WARN |
| `Strategy Agent/cynical_hiring_manager.md` | File | WARN |
| `data/processed_ids.json` | File | Auto-initialize as `{}` |
| `antigravity` binary on PATH | Binary | WARN |

Directories are auto-created. Files produce warnings but do not halt — the human must populate them.

---

## 11. CLI Interface

### 11.1 Arguments

| Argument | Type | Description |
|---|---|---|
| `--step {curator,strategist}` | Choice | Run a single pipeline step |
| `--weekly` | Flag | Trigger weekly consolidation (Strategist only) |
| `--resume` | Flag | Resume from last failed step |
| `--runner {antigravity,claude_code}` | Choice | Agent runner (default: antigravity) |
| `--url <URL>` | String | Manual ingestion: single job URL |
| `--priority <URL>` | String | Priority ingestion: job URL (implies `--url` + priority tag) |
| `--company-url <URL>` | String | Company career page URL for bulk scrape |
| `--scheduled` | Flag | Apply randomized 0–120min start delay |
| `--dry-run` | Flag | Validate setup without executing agents |

### 11.2 Exit Codes

| Code | Meaning |
|---|---|
| 0 | Pipeline completed successfully |
| 1 | Pipeline failed at a step (state saved for `--resume`) |

---

## 12. Scheduling

### 12.1 macOS (launchd)

File: `com.example.career-agent.plist`

| Setting | Value |
|---|---|
| Cadence | Daily |
| Trigger time | 06:00 local |
| Effective start | 06:00–08:00 (after 0–120min random delay) |
| Working directory | `/Users/default/career-agent` |
| Passes `--scheduled` | Yes — enables random delay |

Install:
```bash
cp com.example.career-agent.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.example.career-agent.plist
```

### 12.2 Linux (cron — Unraid VM)

```bash
0 6 * * * cd /path/to/career-agent && python3 orchestrator.py --scheduled >> logs/cron.log 2>&1
```

### 12.3 Randomized Delay

Per Curator PRD OQ-9: the Orchestrator randomizes the actual start time within a 2-hour window when `--scheduled` is passed. This is implemented in the Orchestrator, not the Curator, because the delay must happen before any agent is invoked.

The delay uses `random.randint(0, max_minutes * 60)` for uniform distribution across the window. The selected delay is logged before the sleep begins.

---

## 13. Constraints & Guardrails

| Constraint | Rule |
|---|---|
| **No reasoning** | The Orchestrator does not evaluate, filter, score, or rank job listings. |
| **No data modification** | The Orchestrator does not modify raw records, evaluated records, or context files. |
| **No applications** | The Orchestrator does not submit applications or trigger any write action on job boards. |
| **No credential handling** | The Orchestrator does not store, pass, or manage passwords, tokens, or API keys. |
| **No state between sessions** | Pipeline state (`pipeline_state.json`) is used only for crash recovery and is deleted on success. |
| **Stdlib only** | Zero external Python dependencies. This ensures portability across macOS and Linux without virtual environments. |
| **Agent timeout** | Curator: 900s (15 min). Strategist via Antigravity: 600s (10 min). Strategist via Claude Code: 300s (5 min). |

---

## 14. File Paths & Ownership

| File | Owner | Read By | Written By |
|---|---|---|---|
| `orchestrator.py` | Orchestrator | — | — |
| `Context/Truman_Leung_Master_Career_Database.md` | Human | Strategist | Human |
| `Context/career_logic.md` | Human | Curator, Strategist | Human |
| `Curator Agent/curator_instructions.md` | Human | Orchestrator (path check), Curator (execution) | Human |
| `Strategy Agent/cynical_hiring_manager.md` | Human | Orchestrator (path check), Strategist (execution) | Human |
| `data/raw/[DATE]_job_listings.json` | Curator | Strategist (via Orchestrator handoff) | Curator |
| `data/reports/[DATE]_Strategic_Review.md` | Strategist | Human | Strategist |
| `data/reports/[DATE]_evaluated_records.json` | Strategist | Strategist (weekly consolidation) | Strategist |
| `data/processed_ids.json` | Curator | Curator (dedup check) | Curator |
| `logs/[DATE]_run.log` | Orchestrator | Human | Orchestrator |
| `logs/[DATE]_curator_run.log` | Curator | Human | Curator |
| `logs/pipeline_state.json` | Orchestrator | Orchestrator (`--resume`) | Orchestrator |
| `logs/manual_ingestion_needed.log` | Curator | Human | Curator |

---

## 15. Acceptance Criteria

| # | Criterion | Validation |
|---|---|---|
| AC-1 | `python3 orchestrator.py --dry-run` reports all checks as OK when all files are present | Run dry-run with complete setup |
| AC-2 | `python3 orchestrator.py --dry-run` auto-creates missing directories and initializes `processed_ids.json` | Delete `data/raw/`, run dry-run, verify recreation |
| AC-3 | Full pipeline (`python3 orchestrator.py`) invokes Curator then Strategist in sequence | Log review |
| AC-4 | `--step curator` runs only the Curator. `--step strategist` runs only the Strategist. | Run each, verify only one agent invoked |
| AC-5 | `--url` passes the URL to the Curator with `ingestion_mode=manual` | Log review + Curator output metadata |
| AC-6 | `--priority` passes the URL with both `ingestion_mode=manual` and `priority=true` | Log review + Curator output metadata |
| AC-7 | `--company-url` passes the URL to the Curator with `ingestion_mode=manual` | Log review |
| AC-8 | `--weekly` invokes only the Strategist in weekly consolidation mode (no Curator) | Log review |
| AC-9 | `--runner claude_code` invokes the Strategist via Claude Code CLI instead of Antigravity | Log review — should show "Invoking via claude_code" |
| AC-10 | Pipeline failure at the Curator step saves state with `failed_step: curator`. `--resume` restarts from Curator. | Kill Antigravity mid-run, verify state file, run resume |
| AC-11 | Pipeline failure at the Strategist step saves state with `failed_step: strategist`. `--resume` skips the Curator. | Inject Strategist failure, verify resume skips Curator |
| AC-12 | Successful pipeline completion deletes `pipeline_state.json` | Run full pipeline, verify state file is gone |
| AC-13 | `--scheduled` applies a random delay between 0 and 120 minutes before executing | Log review — delay should be logged |
| AC-14 | Orchestrator correctly parses Curator's `{ run_metadata, records }` output and logs record count | Run Curator, verify log shows "X records" and source status |
| AC-15 | Agent timeout triggers an error log and pipeline failure (not a hang) | Set a short timeout, verify timeout is caught and logged |
| AC-16 | Missing Antigravity binary produces a clear error, not a Python traceback | Rename `antigravity`, run pipeline, verify clean error message |
| AC-17 | Log file at `logs/[DATE]_run.log` contains full debug-level detail. Stdout shows info-level summary. | Run pipeline, compare log file vs. terminal output |

---

## 16. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Antigravity CLI interface changes | Medium | High | Agent invocation is isolated in `AgentRunner`. CLI pattern is in one method per runner — single point of change. |
| Randomized delay makes debugging slow | Low | Low | Delay only activates with `--scheduled` flag. Manual runs have zero delay. |
| Pipeline state file corrupted | Low | Low | State file is simple JSON. If unreadable, `--resume` falls back to a full pipeline run. |
| Claude Code prompt exceeds context window | Medium | Medium | For large input files, the Strategist prompt could exceed Claude Code's context limit. Monitor prompt size in logs. Long-term: use `--add-file` instead of inlining context. |
| Orchestrator hangs if agent subprocess hangs | Medium | High | All subprocess calls have explicit timeouts (900s Curator, 600s Strategist Antigravity, 300s Strategist Claude Code). Timeout triggers a clean error. |
| launchd fires but laptop is asleep | Medium | Low | launchd will fire the job when the laptop wakes. The randomized delay still applies, so the run won't be suspiciously timed after wake. |
| Multiple concurrent Orchestrator instances | Low | Medium | Not currently guarded. If launchd fires while a manual run is active, both could write to the same output file. Future: add a PID lockfile. |

---

## 17. Future Enhancements (Post-MVP)

- **PID lockfile** — prevent concurrent Orchestrator instances from colliding
- **Automatic runner switching** — select Antigravity vs. Claude Code based on agent type, availability, and a config flag
- **macOS notifications** — surface the Strategic Review via terminal-notifier or macOS Notification Center after pipeline completion
- **Retry logic** — retry a failed agent step once before marking the pipeline as failed
- **Unraid migration** — adapt launchd schedule to cron, update file paths for Unraid mount points, test on Linux VM
- **MCP server integration** — Phase 3. Replace flat-file data passing with MCP queries
- **Weekly auto-trigger** — instead of manual `--weekly`, automatically trigger weekly consolidation every Sunday if ≥3 daily runs completed that week
- **Antigravity health check** — verify Antigravity session is authenticated before starting the Curator (fail fast instead of failing mid-scrape)

---

## 18. Dependencies

| Dependency | Status | Notes |
|---|---|---|
| Python 3.10+ | Available | macOS and Linux. Stdlib only. |
| Antigravity CLI | Available | Gemini-powered browser agent. Must be on PATH. |
| Claude Code CLI | Optional | `npm install -g @anthropic-ai/claude-code`. Alternative runner for Strategist. |
| `Curator Agent/curator_instructions.md` | Done | Curator's Antigravity skill prompt. |
| `Strategy Agent/cynical_hiring_manager.md` | Done | Strategist's system prompt. |
| `Context/Truman_Leung_Master_Career_Database.md` | Done | Resume — source of truth for all claims. |
| `Context/career_logic.md` | Done | Comp rules, tiers, exclusions, scoring weights. |
| `data/processed_ids.json` | Done | Initialized as `{}`. Auto-created by `--dry-run` if missing. |
| `com.example.career-agent.plist` | Done | macOS launchd schedule. Daily 06:00 with `--scheduled` flag. |

---

## 19. Definition of Done

The Orchestrator is done when:

1. All acceptance criteria (Section 15) pass.
2. A full daily pipeline (Curator → Strategist) completes end-to-end on macOS with Antigravity.
3. `--resume` correctly recovers from a mid-pipeline failure at both the Curator and Strategist steps.
4. `--runner claude_code --step strategist` successfully invokes Claude Code and produces a Strategic Review.
5. `--dry-run` correctly identifies all missing files and auto-creates directories.
6. `--scheduled` applies a measurable random delay (verified in logs).
7. The Orchestrator runs on both macOS and Linux without modification (excluding PATH differences).
8. This PRD is updated with any deviations discovered during testing.

---

## 20. April 2, 2026 Addendum

### 20.1 Profile Propagation

The orchestrated pipeline is now profile-aware for candidate-sensitive stages. The Orchestrator must propagate the active profile to:

- curator prep and persistence commands
- filter
- strategist
- report rendering
- recuration retries where profile-scoped staging/logging is required

Profile resolution order is:

1. explicit `--profile`
2. configured default profile
3. legacy Truman fallback only during migration

### 20.2 Output Isolation Expectations

Orchestrated runs must write candidate-sensitive outputs into profile-scoped directories. A run for one profile must not overwrite another profile's strategist queue, reports, manifests, or filtered/evaluated contracts for the same date.

### 20.3 Current Default Profiles

- `Profiles/default/` is the canonical default profile
- `Profiles/default/` is a shipped generic starter profile

### 20.4 Strategist Refactor Awareness

The Orchestrator's strategist stage now assumes:

- lossless evidence extraction
- deterministic job-aware evidence selection
- per-model budget resolution
- optional evidence-budget calibration
- `strategize --force-rerun` support for rebuilding a date's strategist staging
