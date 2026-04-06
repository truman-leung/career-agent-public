# Career Agent — Legacy Orchestrator

This directory is retained for historical reference only.

It is worth stating this explicitly: the documentation in this directory was prepared with AI-assisted drafting support and then reviewed and edited by Project Author. The historical design decisions and deprecation notes remain his own.

The active architecture no longer uses the monolithic orchestrator as the supported execution surface. The supported v2 workflow is:

- `./career-agent curate`
- `./career-agent curate-local`
- `./career-agent compile`
- `./career-agent filter`
- `./career-agent strategize`
- `./career-agent validate-strategist-output`
- `./career-agent render-report`
- `./career-agent run`

The orchestrator remains deprecated and should not be treated as the current system design.

## Current Note

Keep this directory for auditability and migration context only. Update architecture or operational docs in the v2 HLD/PRDs instead of here.

## Scheduling

### macOS (launchd)
```bash
cp com.example.career-agent.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.example.career-agent.plist

# Manual trigger
launchctl start com.example.career-agent
```

### Linux (cron — for Unraid VM)
```bash
# Daily at 06:00 with randomized delay
0 6 * * * cd /path/to/career-agent && python3 orchestrator.py --scheduled >> logs/cron.log 2>&1
```

## Project Structure

```
career-agent/
├── orchestrator.py                                  # Pipeline coordinator
├── com.example.career-agent.plist                    # macOS daily schedule
├── HLD_Career_Agent_v1.md                           # Architecture doc
├── PRD_Curator_Ingestion_Agent_v1.md                # Curator spec
├── PRD_Strategist_Reasoning_Agent_v1.md             # Strategist spec
├── data/
│   ├── raw/                                         # Curator output (JSON)
│   ├── reports/                                     # Strategic Reviews + evaluated JSON
│   └── processed_ids.json                           # Dedup registry ({source_externalId} keyed)
├── Context/
│   ├── legacy_master_career_database.md       # Resume — source of truth for all claims
│   └── career_logic.md                              # Comp rules, tiers, exclusions, weights
├── Curator Agent/
│   └── curator_instructions.md                      # Antigravity skill prompt
├── Strategy Agent/
│   └── cynical_hiring_manager.md                    # Strategist system prompt
└── logs/
    ├── [DATE]_run.log                               # Orchestrator log
    ├── [DATE]_curator_run.log                       # Curator's own log
    └── manual_ingestion_needed.log                  # Unparseable career pages
```

## Agent Runners

| Runner | Binary | Used For | Status |
|---|---|---|---|
| Antigravity | `antigravity` | Curator + Strategist (default) | Active |
| Claude Code | `claude` | Strategist only | Alternative — `--runner claude_code` |

## Requirements

- Python 3.10+ (stdlib only — zero pip dependencies)
- Antigravity CLI on PATH
- (Optional) Claude Code: `npm install -g @anthropic-ai/claude-code`
