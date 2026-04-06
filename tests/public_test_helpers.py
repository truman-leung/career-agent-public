import json
import shutil
from pathlib import Path
from typing import Any

from career_agent.config import load_config


REPO_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_RUN_DATE = "2026-04-03"
PUBLIC_FILTERED_BATCH = REPO_ROOT / "examples" / "demo" / "example_filtered_batch_v2.json"


def make_public_test_config(temp_root: Path) -> dict:
    config = load_config(REPO_ROOT)
    config["profiles"]["default_profile"] = "example"
    config["paths"]["staging_dir"] = str(temp_root / "data" / "staging")
    config["paths"]["contracts_dir"] = str(temp_root / "data" / "contracts")
    config["paths"]["reports_dir"] = str(temp_root / "data" / "reports")
    config["paths"]["manifests_dir"] = str(temp_root / "data" / "manifests")
    config["paths"]["filtered_dir"] = str(temp_root / "data" / "filtered")
    config["paths"]["logs_dir"] = str(temp_root / "logs")
    return config


def seed_public_filtered_batch(temp_root: Path, *, run_date: str = PUBLIC_RUN_DATE, profile_slug: str = "example") -> Path:
    target = temp_root / "data" / "contracts" / profile_slug / f"{run_date}_filtered_batch_v2.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PUBLIC_FILTERED_BATCH, target)
    return target


def make_valid_record_submission(entry: dict, *, include_rank: bool = False) -> dict:
    evaluation = {
        "status": "evaluated",
        "evaluated_at": "2026-04-03T12:00:00Z",
        "strategist_model": "test/model",
        "career_alignment": "MEDIUM",
        "summary": "Synthetic validation summary.",
        "match_score": 0.72,
        "matched_competencies": [
            {
                "requirement": "Workflow and implementation leadership",
                "category": "experience_type",
                "score": 0.7,
                "evidence": "Direct evidence of workflow redesign, implementation planning, and KPI ownership.",
                "gap": "No formal product manager title ownership yet."
            }
        ],
        "gap_analysis": [
            "The candidate is strong on workflow and regulated delivery but is lighter on direct product ownership."
        ],
        "skill_bridge": "Implementation and governance depth can bridge into platform operations roles.",
        "compensation_estimate": {
            "base_low": 135000,
            "base_high": 150000,
            "equity_estimate": None,
            "bonus_estimate": 10000,
            "tc_estimate_low": 145000,
            "tc_estimate_high": 160000,
            "currency": "CAD",
            "confidence": "MEDIUM",
            "source": "estimated",
            "notes": "Synthetic public test estimate."
        },
        "strategic_score_breakdown": {
            "domain_fit": 0.66,
            "comp_alignment": 0.63,
            "career_trajectory": 0.68,
            "win_probability": 0.52
        },
        "cap_signals": {
            "missing_core_domain_production_experience": False,
            "weighted_hard_gap_count": 1,
            "missing_specific_years_requirement_with_zero_direct_evidence": False
        },
        "action_item": "Review as a credible shortlist candidate, then check role-specific product ownership expectations.",
        "apply_recommendation": "HOLD",
        "executive_summary_option": "Option 2"
    }
    if include_rank:
        evaluation["rank"] = 1
    return {
        "schema_version": "2.0",
        "batch_type": "strategist_record_evaluation_v2",
        "canonical_record_id": entry["canonical_record_id"],
        "normalized_job_key": entry["normalized_job_key"],
        "alias_record_ids": list(entry.get("alias_record_ids", [])),
        "evaluation": evaluation
    }


def load_fixture_payload() -> dict:
    return json.loads(PUBLIC_FILTERED_BATCH.read_text(encoding="utf-8"))


def make_benchmark_packet_result(
    *,
    packet_id: str,
    packet_type: str,
    target_url: str,
    step_cap: int,
    success_cap: int = 3,
    browser_backend: str = "playwright_mcp",
    browser_backend_primary: str | None = None,
    browser_backend_final: str | None = None,
    browser_backend_fallback_used: bool = False,
    browser_backend_fallback_attempts: int = 0,
    browser_backend_fallback_reason: str = "",
    llm_usage_available: bool = True,
    llm_usage_source: str = "ollama_native",
    listing_urls_filtered: int = 0,
    listing_filter_reason_counts: dict[str, int] | None = None,
    listing_urls_skipped_relevance: int = 0,
    listing_relevance_reason_counts: dict[str, int] | None = None,
    listing_relevance_decisions: list[dict[str, Any]] | None = None,
    listing_urls_attempted: int = 0,
    first_valid_capture_index: int = 0,
    search_to_detail_success: bool = False,
    search_packet_type: str = "",
    search_recovery_used: bool = False,
    search_recovery_attempts: int = 0,
    search_recovery_queries: list[str] | None = None,
    search_recovery_success: bool = False,
) -> dict[str, Any]:
    succeeded = step_cap >= success_cap
    captures = []
    if succeeded:
        captures.append(
            {
                "job_url": f"{target_url}/viewjob",
                "title": f"{packet_type} title",
                "company": f"{packet_type} company",
                "location": "Toronto, ON",
            }
        )
    return {
        "packet_id": packet_id,
        "packet_type": packet_type,
        "target_url": target_url,
        "status": "completed" if succeeded else "blocked",
        "captures": captures,
        "metrics": {
            "browser_backend": browser_backend,
            "browser_backend_primary": browser_backend_primary or browser_backend,
            "browser_backend_final": browser_backend_final or browser_backend,
            "browser_backend_fallback_used": browser_backend_fallback_used,
            "browser_backend_fallback_attempts": browser_backend_fallback_attempts,
            "browser_backend_fallback_reason": browser_backend_fallback_reason,
            "step_cap": step_cap,
            "planner_invoked": True,
            "planner_steps": min(step_cap, success_cap),
            "planner_stop_reason": "done" if succeeded else "step_cap_reached",
            "llm_input_tokens": 100 * step_cap if llm_usage_available else 0,
            "llm_output_tokens": 10 * step_cap if llm_usage_available else 0,
            "llm_usage_available": llm_usage_available,
            "llm_usage_source": llm_usage_source,
            "llm_prompt_eval_duration": 1 if llm_usage_available else 0,
            "llm_eval_duration": 2 if llm_usage_available else 0,
            "llm_load_duration": 3 if llm_usage_available else 0,
            "llm_total_duration": 4 if llm_usage_available else 0,
            "wall_seconds": float(step_cap or 1),
            "peak_memory_mb": 10.0 + step_cap,
            "deterministic_failure_reasons": [f"{packet_type}_packet"],
            "bot_detection_detected": False,
            "bot_detection_reason": "",
            "bot_detection_signals": [],
            "search_recovery_used": search_recovery_used,
            "search_recovery_attempts": search_recovery_attempts,
            "search_recovery_queries": list(search_recovery_queries or []),
            "search_recovery_success": search_recovery_success,
            "listing_urls_discovered": 3,
            "listing_urls_filtered": listing_urls_filtered,
            "listing_filter_reason_counts": dict(listing_filter_reason_counts or {}),
            "listing_urls_skipped_relevance": listing_urls_skipped_relevance,
            "listing_relevance_reason_counts": dict(listing_relevance_reason_counts or {}),
            "listing_relevance_decisions": list(
                listing_relevance_decisions
                or [
                    {
                        "index": 1,
                        "title": f"{packet_type} title",
                        "url": f"{target_url}/viewjob",
                        "score": 10.0,
                        "skip_reason": "",
                        "relevance_reasons": ["title_exact_include_match"],
                        "signal_counts": {"exact_include_matches": 1},
                        "action": "keep",
                    }
                ]
            ),
            "listing_urls_attempted": listing_urls_attempted,
            "first_valid_capture_index": first_valid_capture_index,
            "search_to_detail_success": search_to_detail_success,
            "search_packet_type": search_packet_type or packet_type,
            "extraction_quality": {
                "valid": succeeded,
                "errors": [] if succeeded else ["description_too_short"],
                "warnings": [],
                "description_chars": 1500 if succeeded else 200,
                "boilerplate_tail_detected": False,
            },
        },
    }
