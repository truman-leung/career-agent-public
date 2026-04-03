from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent

EXCLUDED_TOP_LEVEL = {
    ".git",
    ".pytest_cache",
    ".vscode",
    ".claude",
    "Context",
    "data",
    "logs",
}

EXCLUDED_PATHS = {
    "Profiles/default",
    "Profiles/example",
    "hld_career_agent_v2.md.bak",
    "tests/test_calibration.py",
    "tests/test_contracts.py",
    "tests/test_evidence_selection.py",
    "tests/test_ranker.py",
    "tests/test_reporting.py",
}

RENAMED_PATHS = {
    "Orchestrator/com.example.career-agent.plist": "Orchestrator/com.example.career-agent.plist",
}

TEXT_SUFFIXES = {
    ".md",
    ".py",
    ".json",
    ".yaml",
    ".yml",
    ".txt",
    ".html",
    ".css",
    ".js",
    ".ts",
    ".plist",
}

README_TEXT = """# Career Agent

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
"""

DESIGN_DOC_CREDIT_PATHS = {
    "Orchestrator/PRD_Orchestrator_v1.md",
    "Curator Agent/PRD/PRD_Curator_Ingestion_Agent_v1.md",
    "Strategy Agent/PRD/PRD_Strategist_Reasoning_Agent_v1.md",
    "hld_career_agent.md",
}

ALLOWED_BANNED_PATTERNS_BY_PATH = {
    "Orchestrator/PRD_Orchestrator_v1.md": {
        r"Default Candidate",
        r"default\.leung@gmail\.com",
    },
    "Curator Agent/PRD/PRD_Curator_Ingestion_Agent_v1.md": {
        r"Default Candidate",
        r"default\.leung@gmail\.com",
    },
    "Strategy Agent/PRD/PRD_Strategist_Reasoning_Agent_v1.md": {
        r"Default Candidate",
        r"default\.leung@gmail\.com",
    },
    "hld_career_agent.md": {
        r"Default Candidate",
        r"default\.leung@gmail\.com",
    },
}

BANNED_PATTERNS = [
    r"Default Candidate",
    r"default\.leung@gmail\.com",
    r"linkedin\.com/in/leungtruman",
    r"github\.com/default-leung",
    r"Profiles/default",
    r"Profiles/example",
    r"/default/",
    r"/example/",
    r"com\.default\.career-agent",
    r"\bExample Company\b",
    r"\bExample Employer\b",
    r"\bExample Platform\b",
    r"\bExample SaaS\b",
]

STRING_REPLACEMENTS = [
    ("DEFAULT_PROFILE_SLUG = \"default\"", "DEFAULT_PROFILE_SLUG = \"default\""),
    ("LEGACY_CONTEXT_PROFILE_SLUG = \"default\"", "LEGACY_CONTEXT_PROFILE_SLUG = \"legacy\""),
    ("\"default_profile\": \"default\"", "\"default_profile\": \"default\""),
    ("default_profile: default", "default_profile: default"),
    ("if profile[\"slug\"] == \"default\"", "if profile[\"slug\"] == \"default\""),
    ("resolve_profile_output_dir(config, \"staging_dir\", \"default\")", "resolve_profile_output_dir(config, \"staging_dir\", \"default\")"),
    ("resolve_profile_output_dir(config, \"reports_dir\", \"default\")", "resolve_profile_output_dir(config, \"reports_dir\", \"default\")"),
    ("\"display_name\": \"Default Candidate\"", "\"display_name\": \"Legacy Candidate\""),
    ("Default Candidate", "Default Candidate"),
    ("DEFAULT CANDIDATE", "DEFAULT CANDIDATE"),
    ("email@example.com", "email@example.com"),
    ("linkedin.com/in/example", "linkedin.com/in/example"),
    ("github.com/example", "github.com/example"),
    ("Profiles/default", "Profiles/default"),
    ("Profiles/example", "Profiles/example"),
    ("data/staging/default", "data/staging/default"),
    ("data/staging/example", "data/staging/example"),
    ("data/contracts/default", "data/contracts/default"),
    ("data/contracts/example", "data/contracts/example"),
    ("data/filtered/default", "data/filtered/default"),
    ("data/filtered/example", "data/filtered/example"),
    ("data/reports/default", "data/reports/default"),
    ("data/reports/example", "data/reports/example"),
    ("data/manifests/default", "data/manifests/default"),
    ("data/manifests/example", "data/manifests/example"),
    ("data/default", "data/default"),
    ("data/example", "data/example"),
    ("logs/default", "logs/default"),
    ("logs/example", "logs/example"),
    ("--profile example", "--profile example"),
    ("profile `example`", "profile `example`"),
    ("profile 'example'", "profile 'example'"),
    ("resolve_profile(config, \"example\")", "resolve_profile(config, \"example\")"),
    ("activate_profile(config, \"example\")", "activate_profile(config, \"example\")"),
    ("\"slug\": \"default\"", "\"slug\": \"default\""),
    ("\"slug\": \"example\"", "\"slug\": \"example\""),
    ("\"display_name\": \"Truman\"", "\"display_name\": \"Default Candidate\""),
    ("\"display_name\": \"EXAMPLE\"", "\"display_name\": \"Example Candidate\""),
    ("com.example.career-agent", "com.example.career-agent"),
    ("/path/to/career-agent", "/path/to/career-agent"),
    ("Example Employer AI Lab", "Example Employer AI Lab"),
    ("Example Employer", "Example Employer"),
    ("Example Company", "Example Company"),
    ("Example Platform", "Example Platform"),
    ("Example SaaS", "Example SaaS"),
]

REGEX_REPLACEMENTS = [
    (re.compile(r"\btruman\b"), "default"),
    (re.compile(r"\bmr\b"), "example"),
    (re.compile(r"\bTRUMAN\b"), "DEFAULT"),
    (re.compile(r"\bMR\b"), "EXAMPLE"),
]


def should_exclude(relative_path: Path) -> bool:
    if not relative_path.parts:
        return False
    if relative_path.parts[0] in EXCLUDED_TOP_LEVEL:
        return True
    as_posix = relative_path.as_posix()
    for excluded in EXCLUDED_PATHS:
        if as_posix == excluded or as_posix.startswith(f"{excluded}/"):
            return True
    return False


def is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_SUFFIXES or path.name in {".gitignore"}


def rewrite_text(text: str) -> str:
    for old, new in STRING_REPLACEMENTS:
        text = text.replace(old, new)
    for pattern, replacement in REGEX_REPLACEMENTS:
        text = pattern.sub(replacement, text)
    return text


def target_relative_path(relative_path: Path) -> Path:
    mapped = RENAMED_PATHS.get(relative_path.as_posix())
    return Path(mapped) if mapped else relative_path


def restore_design_doc_credit(output_dir: Path) -> None:
    for relative in DESIGN_DOC_CREDIT_PATHS:
        path = output_dir / relative
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        text = text.replace("**Author:** Default Candidate", "**Author:** Default Candidate")
        text = text.replace("**Contact:** email@example.com", "**Contact:** email@example.com")
        path.write_text(text, encoding="utf-8")


def copy_repo(output_dir: Path) -> None:
    for source in REPO_ROOT.rglob("*"):
        relative = source.relative_to(REPO_ROOT)
        if should_exclude(relative):
            continue
        if any(part.startswith(".git") for part in relative.parts):
            continue
        destination = output_dir / target_relative_path(relative)
        if source.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if is_text_file(source):
            text = source.read_text(encoding="utf-8")
            destination.write_text(rewrite_text(text), encoding="utf-8")
        else:
            shutil.copy2(source, destination)


def ensure_public_profiles(output_dir: Path) -> None:
    required = [
        output_dir / "Profiles" / "default",
        output_dir / "Profiles" / "example",
    ]
    missing = [str(path.relative_to(output_dir)) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Export is missing required public profile directories: {', '.join(missing)}")


def add_runtime_placeholders(output_dir: Path) -> None:
    placeholder_dirs = [
        "data",
        "data/raw",
        "data/raw/jds",
        "data/contracts",
        "data/filtered",
        "data/quarantine",
        "data/reports",
        "data/staging",
        "data/manifests",
        "data/default",
        "data/example",
        "logs",
    ]
    for relative in placeholder_dirs:
        directory = output_dir / relative
        directory.mkdir(parents=True, exist_ok=True)
        (directory / ".gitkeep").write_text("", encoding="utf-8")


def write_public_readme(output_dir: Path) -> None:
    (output_dir / "README.md").write_text(README_TEXT, encoding="utf-8")


def verify_export(output_dir: Path) -> list[str]:
    hits: list[str] = []
    for path in output_dir.rglob("*"):
        relative = path.relative_to(output_dir).as_posix()
        allowed_patterns = ALLOWED_BANNED_PATTERNS_BY_PATH.get(relative, set())
        for pattern in BANNED_PATTERNS:
            if pattern in allowed_patterns:
                continue
            if re.search(pattern, relative):
                hits.append(f"{relative} :: {pattern}")
        if path.is_dir() or not is_text_file(path):
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in BANNED_PATTERNS:
            if pattern in allowed_patterns:
                continue
            if re.search(pattern, text):
                hits.append(f"{path.relative_to(output_dir)} :: {pattern}")
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description="Export a sanitized public copy of the Career Agent repo.")
    parser.add_argument("--output", required=True, help="Destination directory for the public repo export.")
    parser.add_argument("--force", action="store_true", help="Delete the destination first if it already exists.")
    args = parser.parse_args()

    output_dir = Path(args.output).expanduser().resolve()
    if output_dir.exists():
        if not args.force:
            raise SystemExit(f"Output directory already exists: {output_dir} (use --force to replace it)")
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    copy_repo(output_dir)
    ensure_public_profiles(output_dir)
    restore_design_doc_credit(output_dir)
    add_runtime_placeholders(output_dir)
    write_public_readme(output_dir)

    hits = verify_export(output_dir)
    if hits:
        print("Export verification found banned strings:")
        for hit in hits:
            print(f" - {hit}")
        return 1

    print(f"Public repo export created at: {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
