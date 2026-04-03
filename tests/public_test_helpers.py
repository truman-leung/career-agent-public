import json
import shutil
from pathlib import Path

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
