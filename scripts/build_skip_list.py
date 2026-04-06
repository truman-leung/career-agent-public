#!/usr/bin/env python3
"""
build_skip_list.py — Build a freshness-based skip list for the Curator and
prune stale entries from processed_ids.json.

Run this BEFORE the Curator. It reads processed_ids.json and produces
data/fresh_keys.json — a flat JSON array of dedup keys the Curator should
skip (jobs seen within the freshness window).

Usage:
    python scripts/build_skip_list.py [--freshness-days 30] [--prune-days 90]

Options:
    --freshness-days N   Skip jobs seen within the last N days (default: 30)
    --prune-days N       Remove entries older than N days from processed_ids.json (default: 90)
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from career_agent.curator_registry import load_registry, save_registry

PROCESSED_IDS_PATH = os.path.join(BASE_DIR, "data", "processed_ids.json")
FRESH_KEYS_PATH = os.path.join(BASE_DIR, "data", "fresh_keys.json")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_processed_ids() -> dict:
    """Load the processed-IDs registry; return empty dict if missing/corrupt."""
    return load_registry(Path(PROCESSED_IDS_PATH))


def parse_timestamp(ts: str) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp, returning None on failure."""
    try:
        normalised = str(ts).strip()
        if normalised.endswith("Z"):
            normalised = normalised[:-1] + "+00:00"
        value = datetime.fromisoformat(normalised)
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_skip_list(freshness_days: int, prune_days: int) -> None:
    now = datetime.now(timezone.utc)
    freshness_cutoff = now - timedelta(days=freshness_days)
    prune_cutoff = now - timedelta(days=prune_days)

    print(f"build_skip_list — freshness: {freshness_days}d, prune: {prune_days}d")
    print(f"  Registry     : {PROCESSED_IDS_PATH}")
    print(f"  Skip list out: {FRESH_KEYS_PATH}")

    registry = load_processed_ids()
    total_before = len(registry)

    fresh_keys: list[str] = []
    pruned_keys: list[str] = []

    for key, entry in list(registry.items()):
        last_seen = parse_timestamp(entry.get("last_seen", ""))

        # Prune entries older than the prune cutoff
        if last_seen is None or last_seen < prune_cutoff:
            pruned_keys.append(key)
            del registry[key]
            continue

        # Mark as fresh if within the freshness window
        if last_seen >= freshness_cutoff:
            fresh_keys.append(key)
            fresh_keys.extend([str(alias) for alias in entry.get("alias_keys", [])])

    # Write pruned registry back
    if pruned_keys or registry:
        save_registry(Path(PROCESSED_IDS_PATH), registry)

    # Write fresh keys skip list
    os.makedirs(os.path.dirname(FRESH_KEYS_PATH), exist_ok=True)
    with open(FRESH_KEYS_PATH, "w", encoding="utf-8") as fh:
        json.dump(sorted(set(fresh_keys)), fh, indent=2, ensure_ascii=False)

    print()
    print(f"  Registry entries (before): {total_before}")
    print(f"  Pruned (>{prune_days}d old)     : {len(pruned_keys)}")
    print(f"  Registry entries (after) : {len(registry)}")
    print(f"  Fresh keys (skip list)   : {len(fresh_keys)}")
    print(f"  Skip list written        : {FRESH_KEYS_PATH}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a freshness skip list for the Curator and prune stale registry entries."
    )
    parser.add_argument(
        "--freshness-days",
        type=int,
        default=30,
        metavar="N",
        help="Skip jobs seen within the last N days (default: 30)",
    )
    parser.add_argument(
        "--prune-days",
        type=int,
        default=90,
        metavar="N",
        help="Remove entries older than N days from processed_ids.json (default: 90)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    build_skip_list(args.freshness_days, args.prune_days)
