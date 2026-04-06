#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.repo_hygiene import tracked_path_violations


def main() -> int:
    violations = tracked_path_violations(REPO_ROOT)
    if not violations:
        return 0

    print("Tracked runtime artifacts and local environment files are not allowed in this repo:", file=sys.stderr)
    for path in violations:
        print(f"  - {path}", file=sys.stderr)
    print(
        "Untrack them from Git and keep only intentional placeholders such as data/.gitkeep and logs/.gitkeep.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
