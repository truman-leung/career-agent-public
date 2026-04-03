#!/usr/bin/env python3
# ============================================================================
# DEPRECATED — This monolithic orchestrator is superseded by the modular
# pipeline scripts in scripts/:
#
#   scripts/compile_raw.py     — Compile per-job JD files into consolidated JSON
#   scripts/l0_filter.py       — Deterministic L0 pre-filter (Python, no LLM)
#   scripts/assemble_report.py — Merge L0 + L1/L2 into email-ready report
#   scripts/run_pipeline.sh    — Sequential pipeline runner
#
# The Strategist is invoked via .agent/workflows/run-strategist.md or
# directly via strategist.py / strategist_ag.py.
#
# This file is kept for reference only. Do not use for new runs.
# ============================================================================
"""
Career-Fit Engine — Orchestrator (Infrastructure Layer)
========================================================
HLD Section 2.3: Sequences agent execution, passes file paths,
logs status, surfaces the final report.

Does NOT: reason, evaluate, filter, score, or submit applications.

Pipeline:
    Daily:     Curator → Strategist
    Weekly:    Strategist (consolidation mode)
    Manual:    Curator --url / --priority → Strategist

Usage:
    python3 orchestrator.py                              # Daily pipeline
    python3 orchestrator.py --step curator               # Curator only
    python3 orchestrator.py --step strategist            # Strategist only
    python3 orchestrator.py --weekly                     # Weekly consolidation
    python3 orchestrator.py --resume                     # Resume from failure
    python3 orchestrator.py --priority "https://..."     # Priority ingestion → evaluate
    python3 orchestrator.py --url "https://..."          # Manual ingestion → evaluate
    python3 orchestrator.py --runner claude_code         # Use Claude Code for Strategist
    python3 orchestrator.py --dry-run                    # Validate setup
"""

import argparse
import json
import logging
import os
import random
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ─────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
REPORTS_DIR = DATA_DIR / "reports"
LOGS_DIR = BASE_DIR / "logs"
CURATOR_AGENT_DIR = BASE_DIR / "Curator Agent"
CONTEXT_DIR = BASE_DIR / "Context"
STRATEGY_AGENT_DIR = BASE_DIR / "Strategy Agent"

PROCESSED_IDS_FILE = DATA_DIR / "processed_ids.json"
STATE_FILE = LOGS_DIR / "pipeline_state.json"
MANUAL_INGESTION_LOG = LOGS_DIR / "manual_ingestion_needed.log"

# Context documents (paths match PRD references)
MASTER_RESUME = CONTEXT_DIR / "Truman_Leung_Master_Career_Database.md"
CAREER_LOGIC = CONTEXT_DIR / "career_logic.md"

# Prompt files (match actual file locations from prompts)
CURATOR_PROMPT = CURATOR_AGENT_DIR / "curator_instructions.md"
STRATEGIST_PROMPT = STRATEGY_AGENT_DIR / "cynical_hiring_manager.md"

# Rate limits (Curator prompt Step 5: 90 LinkedIn page loads; Strategist PRD: 20 evals)
CURATOR_MAX_PAGE_LOADS = 90
STRATEGIST_MAX_EVALUATIONS = 20

# Agent runner: "antigravity" (default) or "claude_code"
DEFAULT_RUNNER = "antigravity"


def _find_claude_binary() -> str:
    """
    Resolve the `claude` CLI binary path.
    Checks PATH first, then falls back to the Claude Code app bundle.
    Override with CLAUDE_BINARY env var if needed.
    """
    if override := os.environ.get("CLAUDE_BINARY"):
        return override
    # Check PATH
    result = subprocess.run(["which", "claude"], capture_output=True, text=True)
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    # Fall back to Claude Code app bundle (sorted newest-first)
    app_glob = Path.home() / "Library/Application Support/Claude/claude-code"
    candidates = sorted(app_glob.glob("*/claude.app/Contents/MacOS/claude"), reverse=True)
    if candidates:
        return str(candidates[0])
    return "claude"  # Let the subprocess error surface naturally


CLAUDE_BINARY = _find_claude_binary()

# Date stamp for this run
RUN_DATE = datetime.now().strftime("%Y-%m-%d")  # Local time, not UTC — avoids cross-date mismatch after 8 PM EDT
RUN_ID = str(uuid.uuid4())[:8]


# ─────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────

def setup_logging() -> logging.Logger:
    """Dual logging: file (debug) + stdout (info)."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOGS_DIR / f"{RUN_DATE}_run.log"

    logger = logging.getLogger("orchestrator")
    logger.setLevel(logging.DEBUG)

    fh = logging.FileHandler(log_file, mode="a")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(
        "[%(asctime)s] [%(levelname)-5s] [ORCHESTRATOR] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ"
    ))

    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%H:%M:%S"
    ))

    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger


log = setup_logging()


# ─────────────────────────────────────────────
# Pipeline State (crash recovery — HLD 5.3)
# ─────────────────────────────────────────────

STEPS = ["curator", "strategist"]


def load_state() -> dict:
    if STATE_FILE.exists():
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {}


def save_state(state: dict):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def clear_state():
    if STATE_FILE.exists():
        STATE_FILE.unlink()


# ─────────────────────────────────────────────
# Randomized Start (Curator PRD OQ-9)
# ─────────────────────────────────────────────

def apply_random_delay(max_minutes: int = 120):
    """
    When invoked by launchd/cron, delay start by a random amount
    within the configured window. Reduces LinkedIn detection fingerprint.
    Curator PRD OQ-9: randomize within 2-hour window.
    """
    delay_seconds = random.randint(0, max_minutes * 60)
    delay_minutes = delay_seconds // 60
    log.info(f"Randomized start delay: {delay_minutes}m {delay_seconds % 60}s")
    time.sleep(delay_seconds)


# ─────────────────────────────────────────────
# Agent Invocation
# ─────────────────────────────────────────────

class AgentRunner:
    """
    Dispatches work to Antigravity or Claude Code.
    Antigravity is the default for both Curator and Strategist.
    Claude Code is an alternative for the Strategist.
    """

    def __init__(self, runner: str = DEFAULT_RUNNER):
        self.runner = runner

    def invoke_curator(
        self,
        output_path: Path,
        extra_args: Optional[dict] = None,
    ) -> bool:
        """
        Invoke the Curator via Antigravity.
        The Curator always runs through Antigravity (browser agent).
        """
        log.info("[Curator] Invoking via Antigravity")

        if not CURATOR_PROMPT.exists():
            log.error(f"[Curator] Prompt not found: {CURATOR_PROMPT}")
            return False

        # Antigravity CLI — adjust to match your local setup
        cmd = [
            "antigravity", "run",
            "--skill", str(CURATOR_PROMPT),
            "--arg", f"output_path={output_path}",
            "--arg", f"run_date={RUN_DATE}",
            "--arg", f"run_id={RUN_ID}",
            "--arg", f"career_logic_path={CAREER_LOGIC}",
            "--arg", f"processed_ids_path={PROCESSED_IDS_FILE}",
            "--arg", f"max_page_loads={CURATOR_MAX_PAGE_LOADS}",
        ]

        if extra_args:
            for k, v in extra_args.items():
                cmd.extend(["--arg", f"{k}={v}"])

        return self._run_subprocess("Curator", cmd, timeout=900)

    def invoke_strategist(
        self,
        input_path: Path,
        output_report: Path,
        output_json: Path,
        mode: str = "daily",
    ) -> bool:
        """
        Invoke the Strategist via Antigravity (default) or Claude Code.
        """
        log.info(f"[Strategist] Invoking via {self.runner} (mode: {mode})")

        for ctx in [MASTER_RESUME, CAREER_LOGIC]:
            if not ctx.exists():
                log.error(f"[Strategist] Context file missing: {ctx}")
                return False

        if not STRATEGIST_PROMPT.exists():
            log.error(f"[Strategist] Prompt not found: {STRATEGIST_PROMPT}")
            return False

        if self.runner == "antigravity":
            return self._invoke_strategist_antigravity(
                input_path, output_report, output_json, mode
            )
        elif self.runner == "claude_code":
            return self._invoke_strategist_claude_code(
                input_path, output_report, output_json, mode
            )
        else:
            log.error(f"[Strategist] Unknown runner: {self.runner}")
            return False

    def _invoke_strategist_antigravity(
        self, input_path, output_report, output_json, mode
    ) -> bool:
        if not input_path.exists():
            log.error(f"[Strategist] Input file missing: {input_path}")
            return False
        cmd = [
            "antigravity", "run",
            "--skill", str(STRATEGIST_PROMPT),
            "--arg", f"input_path={input_path}",
            "--arg", f"output_report={output_report}",
            "--arg", f"output_json={output_json}",
            "--arg", f"master_resume={MASTER_RESUME}",
            "--arg", f"career_logic={CAREER_LOGIC}",
            "--arg", f"run_date={RUN_DATE}",
            "--arg", f"run_id={RUN_ID}",
            "--arg", f"mode={mode}",
            "--arg", f"max_evaluations={STRATEGIST_MAX_EVALUATIONS}",
        ]
        return self._run_subprocess("Strategist", cmd, timeout=600)

    def _invoke_strategist_claude_code(
        self, input_path, output_report, output_json, mode
    ) -> bool:
        """
        Claude Code runner for the Strategist.
        Pipes prompt to `claude -p`, captures stdout, then splits output into
        the markdown Strategic Review and the JSON evaluated records file.

        Output contract (enforced by the prompt tail):
          - Everything before the sentinel line  <<<EVALUATED_RECORDS_JSON>>>
            is written to output_report (markdown).
          - Everything after the sentinel (a single JSON array) is written
            to output_json.
        """
        prompt_content = STRATEGIST_PROMPT.read_text()
        master_resume = MASTER_RESUME.read_text()
        career_logic = CAREER_LOGIC.read_text()

        if not input_path.exists():
            log.error(f"[Strategist] Input file missing: {input_path}")
            return False
        input_data = input_path.read_text()

        full_prompt = (
            f"{prompt_content}\n\n"
            f"---\n\n"
            f"## Mode: {mode}\n"
            f"## Run Date: {RUN_DATE}\n"
            f"## Run ID: {RUN_ID}\n"
            f"## Max Evaluations: {STRATEGIST_MAX_EVALUATIONS}\n\n"
            f"---\n\n"
            f"## Input Records\n\n{input_data}\n\n"
            f"---\n\n"
            f"## Master Career Database\n\n{master_resume}\n\n"
            f"---\n\n"
            f"## Career Logic\n\n{career_logic}\n\n"
            f"---\n\n"
            f"## Output Instructions\n\n"
            f"Produce your full Strategic Review in Markdown first.\n"
            f"Then output exactly the following sentinel line on its own line:\n"
            f"<<<EVALUATED_RECORDS_JSON>>>\n"
            f"Then output the evaluated records as a single JSON array.\n"
            f"Do not include any text after the JSON array.\n"
        )

        # Strategist model: use claude-sonnet-4-6 (not Haiku/Opus).
        # See strategist_ag.py header comment for model selection rationale.
        model = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")
        cmd = [CLAUDE_BINARY, "-p", full_prompt, "--model", model]

        log.info(f"[Strategist] Model: {model} | Prompt: {len(full_prompt):,} chars")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=1800,  # 30 min — large prompt + full evaluation
                cwd=str(BASE_DIR),
            )
        except subprocess.TimeoutExpired:
            log.error("[Strategist] Timed out after 1800s")
            return False
        except FileNotFoundError:
            log.error(f"[Strategist] '{CLAUDE_BINARY}' not found")
            return False
        except Exception as e:
            log.error(f"[Strategist] Unexpected error: {e}")
            return False

        if result.stderr:
            for line in result.stderr.strip().split("\n")[-10:]:
                log.warning(f"[Strategist] stderr: {line}")

        if result.returncode != 0:
            log.error(f"[Strategist] Exited with code {result.returncode}")
            return False

        stdout = result.stdout
        if not stdout.strip():
            log.error("[Strategist] Empty output from claude -p")
            return False

        # Split on sentinel
        sentinel = "<<<EVALUATED_RECORDS_JSON>>>"
        if sentinel in stdout:
            parts = stdout.split(sentinel, 1)
            report_text = parts[0].strip()
            json_text = parts[1].strip()
        else:
            # Sentinel missing — save full output as report, skip JSON file
            log.warning("[Strategist] Sentinel not found; saving full output as report only")
            report_text = stdout.strip()
            json_text = None

        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        output_report.write_text(report_text)
        log.info(f"[Strategist] Strategic Review written → {output_report.name}")

        if json_text:
            # Strip markdown code fences if present
            if json_text.startswith("```"):
                json_text = "\n".join(
                    line for line in json_text.split("\n")
                    if not line.strip().startswith("```")
                ).strip()
            try:
                parsed = json.loads(json_text)
                output_json.write_text(json.dumps(parsed, indent=2))
                log.info(f"[Strategist] Evaluated records written → {output_json.name} ({len(parsed)} records)")
            except json.JSONDecodeError as e:
                log.warning(f"[Strategist] JSON parse failed ({e}); saving raw text")
                output_json.write_text(json_text)

        return True

    def _run_subprocess(self, agent_name: str, cmd: list, timeout: int) -> bool:
        """Execute a subprocess and handle errors."""
        log.debug(f"[{agent_name}] Command: {' '.join(cmd[:6])}...")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(BASE_DIR),
            )

            if result.stdout:
                # Log last 2000 chars of stdout
                for line in result.stdout.strip().split("\n")[-20:]:
                    log.debug(f"[{agent_name}] stdout: {line}")

            if result.stderr:
                for line in result.stderr.strip().split("\n")[-10:]:
                    log.warning(f"[{agent_name}] stderr: {line}")

            if result.returncode != 0:
                log.error(f"[{agent_name}] Exited with code {result.returncode}")
                return False

            log.info(f"[{agent_name}] Completed successfully")
            return True

        except subprocess.TimeoutExpired:
            log.error(f"[{agent_name}] Timed out after {timeout}s")
            return False
        except FileNotFoundError:
            binary = cmd[0]
            log.error(f"[{agent_name}] '{binary}' not found on PATH")
            return False
        except Exception as e:
            log.error(f"[{agent_name}] Unexpected error: {e}")
            return False


# ─────────────────────────────────────────────
# Pipeline Steps
# ─────────────────────────────────────────────

def step_curator(
    runner: AgentRunner,
    url: Optional[str] = None,
    priority: bool = False,
    company_url: Optional[str] = None,
) -> bool:
    """
    INGEST — The Curator.
    Navigates job boards, extracts structured data → data/raw/.

    Curator PRD: output is data/raw/[DATE]_job_listings.json
    Curator also writes its own log: logs/[DATE]_curator_run.log
    """
    log.info("=" * 60)
    log.info("STEP: CURATOR (Ingestion)")
    log.info("=" * 60)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    output_file = RAW_DIR / f"{RUN_DATE}_job_listings.json"

    extra_args = {}

    # Manual ingestion modes (Curator PRD U5)
    if url:
        extra_args["url"] = url
        extra_args["ingestion_mode"] = "manual"
        if priority:
            extra_args["priority"] = "true"
            log.info(f"PRIORITY ingestion: {url}")
        else:
            log.info(f"Manual ingestion: {url}")
    elif company_url:
        extra_args["company_url"] = company_url
        extra_args["ingestion_mode"] = "manual"
        log.info(f"Company page ingestion: {company_url}")
    else:
        extra_args["ingestion_mode"] = "scheduled"
        log.info("Scheduled daily run")

    success = runner.invoke_curator(
        output_path=output_file,
        extra_args=extra_args,
    )

    if success and output_file.exists():
        # Parse Curator output: { run_metadata: {}, records: [] }
        try:
            with open(output_file, "r") as f:
                data = json.load(f)

            if isinstance(data, dict) and "records" in data:
                records = data["records"]
                meta = data.get("run_metadata", {})
                log.info(
                    f"Curator output: {len(records)} records → {output_file}"
                )
                log.info(
                    f"  Sources: {meta.get('sources_completed', '?')} completed, "
                    f"{meta.get('sources_failed', '?')} failed | "
                    f"Dupes skipped: {meta.get('duplicates_skipped', '?')}"
                )
            elif isinstance(data, list):
                # Fallback: flat array (shouldn't happen per spec, but handle it)
                log.info(f"Curator output: {len(data)} records → {output_file}")
            else:
                log.info(f"Curator output written → {output_file}")
        except (json.JSONDecodeError, KeyError) as e:
            log.warning(f"Could not parse Curator output for record count: {e}")

    return success


def step_strategist(runner: AgentRunner, mode: str = "daily") -> bool:
    """
    REASON — The Strategist.
    Reads raw records + resume + career logic.
    Applies L0 → L1 → L2 reasoning chain.
    Writes Strategic Review + evaluated records JSON.

    Strategist PRD: reads from data/raw/, writes to data/reports/
    """
    log.info("=" * 60)
    log.info(f"STEP: STRATEGIST (Reasoning — {mode})")
    log.info("=" * 60)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    if mode == "weekly":
        # Weekly consolidation: aggregate all daily evaluated_records.json files,
        # then pass the merged file to the Strategist for cross-week re-ranking.
        daily_jsons = sorted(
            f for f in REPORTS_DIR.glob("*_evaluated_records.json")
            if "weekly" not in f.name
        )
        if not daily_jsons:
            log.error("No daily evaluated_records.json files found in data/reports/")
            return False

        merged_records = []
        for jf in daily_jsons:
            try:
                with open(jf, "r") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    merged_records.extend(data)
                    log.info(f"  Merged {len(data)} records from {jf.name}")
                else:
                    log.warning(f"  Skipping {jf.name}: unexpected format (not a list)")
            except (json.JSONDecodeError, OSError) as e:
                log.warning(f"  Skipping {jf.name}: {e}")

        if not merged_records:
            log.error("No records found after merging daily evaluated files")
            return False

        # Write consolidated input for the Strategist
        consolidated_path = REPORTS_DIR / f"{RUN_DATE}_weekly_consolidated_input.json"
        with open(consolidated_path, "w") as f:
            json.dump(merged_records, f, indent=2)
        log.info(f"Weekly input: {len(merged_records)} records merged → {consolidated_path.name}")

        input_path = consolidated_path
        output_report = REPORTS_DIR / f"{RUN_DATE}_Weekly_Strategic_Review.md"
        output_json = REPORTS_DIR / f"{RUN_DATE}_weekly_evaluated_records.json"
    else:
        # Daily: read today's raw records
        input_path = RAW_DIR / f"{RUN_DATE}_job_listings.json"
        if not input_path.exists():
            # Fall back to most recent raw file
            raw_files = sorted(RAW_DIR.glob("*_job_listings.json"), reverse=True)
            if not raw_files:
                log.error("No raw job listing files found in data/raw/")
                return False
            input_path = raw_files[0]
            log.info(f"Using most recent raw file: {input_path.name}")

        output_report = REPORTS_DIR / f"{RUN_DATE}_Strategic_Review.md"
        output_json = REPORTS_DIR / f"{RUN_DATE}_evaluated_records.json"

    success = runner.invoke_strategist(
        input_path=input_path,
        output_report=output_report,
        output_json=output_json,
        mode=mode,
    )

    if success:
        if output_report.exists():
            log.info(f"Strategic Review: {output_report}")
        if output_json.exists():
            log.info(f"Evaluated records: {output_json}")

    return success


# ─────────────────────────────────────────────
# Pipeline Execution
# ─────────────────────────────────────────────

def run_pipeline(
    runner: AgentRunner,
    start_step: Optional[str] = None,
    url: Optional[str] = None,
    priority: bool = False,
    company_url: Optional[str] = None,
    weekly: bool = False,
    scheduled: bool = False,
):
    """Execute the pipeline."""

    log.info("=" * 60)
    log.info(f"CAREER-FIT ENGINE — {'Weekly' if weekly else 'Daily'} Run")
    log.info(f"Date: {RUN_DATE} | Run ID: {RUN_ID}")
    log.info(f"Runner: {runner.runner}")
    log.info("=" * 60)

    # Randomized delay for scheduled runs (Curator PRD OQ-9)
    if scheduled:
        apply_random_delay(max_minutes=120)

    # Weekly consolidation — Strategist only, no Curator
    if weekly:
        success = step_strategist(runner, mode="weekly")
        if success:
            clear_state()
            log.info("=" * 60)
            log.info("WEEKLY CONSOLIDATION COMPLETE")
            log.info("=" * 60)
        else:
            log.error("Weekly consolidation failed")
            sys.exit(1)
        return

    # Determine steps to run
    if start_step:
        if start_step not in STEPS:
            log.error(f"Unknown step: {start_step}. Valid: {STEPS}")
            sys.exit(1)
        steps_to_run = STEPS[STEPS.index(start_step):]
    else:
        steps_to_run = STEPS

    log.info(f"Steps: {steps_to_run}")

    for step_name in steps_to_run:
        save_state({
            "run_date": RUN_DATE,
            "run_id": RUN_ID,
            "current_step": step_name,
            "started_at": datetime.now(timezone.utc).isoformat(),
        })

        if step_name == "curator":
            success = step_curator(runner, url=url, priority=priority, company_url=company_url)
        elif step_name == "strategist":
            success = step_strategist(runner, mode="daily")
        else:
            success = False

        if not success:
            log.error(f"Pipeline failed at: {step_name}")
            log.error("To resume: python3 orchestrator.py --resume")
            save_state({
                "run_date": RUN_DATE,
                "run_id": RUN_ID,
                "failed_step": step_name,
                "failed_at": datetime.now(timezone.utc).isoformat(),
                "url": url,
                "priority": priority,
                "company_url": company_url,
            })
            sys.exit(1)

    clear_state()
    log.info("=" * 60)
    log.info("PIPELINE COMPLETE")
    log.info(f"Report: {REPORTS_DIR / f'{RUN_DATE}_Strategic_Review.md'}")
    log.info("=" * 60)


# ─────────────────────────────────────────────
# Setup Validation
# ─────────────────────────────────────────────

def validate_setup():
    """Check all required files and directories."""
    log.info("Validating setup...")

    checks = [
        ("Base directory", BASE_DIR, True),
        ("data/raw/", RAW_DIR, True),
        ("data/reports/", REPORTS_DIR, True),
        ("logs/", LOGS_DIR, True),
        ("Context/", CONTEXT_DIR, True),
        ("Curator Agent/", CURATOR_AGENT_DIR, True),
        ("Strategy Agent/", STRATEGY_AGENT_DIR, True),
        ("Master Career Database", MASTER_RESUME, False),
        ("Career Logic", CAREER_LOGIC, False),
        ("Curator prompt", CURATOR_PROMPT, False),
        ("Strategist prompt", STRATEGIST_PROMPT, False),
        ("Dedup registry", PROCESSED_IDS_FILE, False),
    ]

    all_good = True
    for label, path, is_dir in checks:
        exists = path.exists()
        status = "OK" if exists else "MISSING"
        level = logging.INFO if exists else logging.WARNING
        log.log(level, f"  [{status:>7}]  {label}: {path}")
        if not exists and not is_dir:
            all_good = False

    # Create directories if missing
    for _, path, is_dir in checks:
        if is_dir and not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            log.info(f"  Created: {path}")

    # Initialize dedup registry if missing
    if not PROCESSED_IDS_FILE.exists():
        PROCESSED_IDS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(PROCESSED_IDS_FILE, "w") as f:
            json.dump({}, f)
        log.info(f"  Initialized: {PROCESSED_IDS_FILE}")

    # Check Antigravity availability
    try:
        subprocess.run(
            ["which", "antigravity"],
            capture_output=True, text=True, timeout=5
        )
        log.info("  [     OK]  Antigravity: found on PATH")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        log.warning("  [MISSING]  Antigravity: not found on PATH")
        all_good = False

    if all_good:
        log.info("All checks passed. Ready to run.")
    else:
        log.warning("Some items missing. See above.")


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Career-Fit Engine — Orchestrator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 orchestrator.py                                    # Daily pipeline
  python3 orchestrator.py --step curator                     # Curator only
  python3 orchestrator.py --step strategist                  # Strategist only
  python3 orchestrator.py --weekly                           # Weekly consolidation
  python3 orchestrator.py --resume                           # Resume from failure
  python3 orchestrator.py --url "https://linkedin.com/..."   # Manual ingestion
  python3 orchestrator.py --priority "https://..."           # Priority ingestion
  python3 orchestrator.py --company-url "https://..."        # Company page scrape
  python3 orchestrator.py --runner claude_code               # Claude Code for Strategist
  python3 orchestrator.py --dry-run                          # Validate setup
  python3 orchestrator.py --scheduled                        # With randomized delay
        """,
    )

    parser.add_argument("--step", choices=STEPS, help="Run a single step")
    parser.add_argument("--weekly", action="store_true", help="Weekly consolidation")
    parser.add_argument("--resume", action="store_true", help="Resume from failure")
    parser.add_argument("--runner", choices=["antigravity", "claude_code"],
                        default=DEFAULT_RUNNER, help="Agent runner")
    parser.add_argument("--url", type=str, help="Manual ingestion: single job URL")
    parser.add_argument("--priority", type=str, help="Priority ingestion: job URL")
    parser.add_argument("--company-url", type=str, help="Company career page URL")
    parser.add_argument("--scheduled", action="store_true",
                        help="Apply randomized start delay (for launchd/cron)")
    parser.add_argument("--dry-run", action="store_true", help="Validate setup only")

    args = parser.parse_args()
    runner = AgentRunner(runner=args.runner)

    # Handle --priority as both a URL and a flag
    url = args.url
    priority = False
    if args.priority:
        url = args.priority
        priority = True

    if args.dry_run:
        validate_setup()
        return

    if args.resume:
        state = load_state()
        if not state or "failed_step" not in state:
            log.info("No failed state found. Running full pipeline.")
            run_pipeline(runner)
        else:
            failed = state["failed_step"]
            # Restore original CLI args from saved state; current invocation args take
            # precedence if explicitly provided (allow override on resume).
            resume_url = url or state.get("url")
            resume_priority = priority or state.get("priority", False)
            resume_company_url = args.company_url or state.get("company_url")
            log.info(f"Resuming from: {failed} (run: {state.get('run_date')}/{state.get('run_id')})")
            run_pipeline(
                runner,
                start_step=failed,
                url=resume_url,
                priority=resume_priority,
                company_url=resume_company_url,
            )
        return

    run_pipeline(
        runner,
        start_step=args.step,
        url=url,
        priority=priority,
        company_url=args.company_url,
        weekly=args.weekly,
        scheduled=args.scheduled,
    )


if __name__ == "__main__":
    main()
