import unittest
from pathlib import Path

from career_agent.contracts import blank_evaluation, load_json, make_batch
from career_agent.evidence import build_rules_pack
from career_agent.ranker import build_canonical_workset, materialize_evaluated_batch


REPO_ROOT = Path(__file__).resolve().parents[2]


def canonical_record(record_id: str, company: str, title: str, *, priority: bool = False, ingested_at: str = "2026-04-01T12:00:00Z") -> dict:
    record = {
        "record_id": record_id,
        "source_metadata": {
            "source": "LinkedIn",
            "ingested_at": ingested_at,
            "curator_version": "1.0",
            "session_id": None,
            "source_url": f"https://example.com/jobs/{record_id}",
            "ingestion_mode": "manual",
            "tier": "unlisted",
            "discovery_source": "test",
            "priority": priority,
        },
        "job": {
            "external_id": record_id,
            "title": title,
            "company": company,
            "location": "Toronto, ON",
            "location_type": "remote",
            "country": "Canada",
            "hires_canadians_signal": True,
            "posted_date": "2026-04-01",
            "salary_min": 180000,
            "salary_max": 220000,
            "salary_currency": "CAD",
            "salary_source": "explicit",
            "comp_signals": [],
            "seniority_signals": [],
            "security_clearance": None,
            "application_type": "external",
            "is_promoted": False,
            "recruiter_name": None,
            "hiring_manager_name": None,
            "job_url": f"https://example.com/jobs/{record_id}",
            "raw_description": "Requirements and qualifications.",
            "raw_description_source": "source",
            "raw_description_chars": 32,
            "raw_description_capture_notes": None,
        },
        "l0": {
            "result": "PASS",
            "flags": [],
            "flag_details": [],
            "fail_reason": None,
            "fail_detail": None,
            "filtered_at": "2026-04-01T12:30:00Z",
        },
        "evaluation": blank_evaluation(),
        "artifacts": {
            "legacy_format": "test",
            "source_path": None,
            "record_hash": None,
            "ingestion_validation": None,
        },
    }
    return record


class RankerTest(unittest.TestCase):
    def test_build_canonical_workset_collapses_duplicate_urls(self) -> None:
        filtered = load_json(REPO_ROOT / "examples" / "demo" / "example_filtered_batch_v2.json")
        workset = build_canonical_workset(filtered)

        self.assertEqual(len(filtered["records"]), 5)
        self.assertEqual(len(workset), 4)
        northshore = next(
            item
            for item in workset
            if item["canonical_record"]["job"].get("company") == "Northshore Health Platform"
            and item["canonical_record"]["job"].get("title") == "Senior Business Analyst, Care Operations Platform"
        )
        self.assertEqual(len(northshore["alias_record_ids"]), 1)

    def test_materialize_evaluated_batch_applies_caps_and_threshold(self) -> None:
        filtered_batch = make_batch(
            "filtered_batch_v2",
            "2026-04-01",
            [
                canonical_record("rec-1", "Acme", "Strong Match", priority=True, ingested_at="2026-04-01T12:00:00Z"),
                canonical_record("rec-2", "Bravo", "Capped Match", ingested_at="2026-04-01T12:01:00Z"),
                {
                    **canonical_record("rec-3", "SkipCo", "Discarded"),
                    "l0": {
                        "result": "FAIL",
                        "flags": [],
                        "flag_details": [],
                        "fail_reason": "DOMAIN_EXCLUSION",
                        "fail_detail": None,
                        "filtered_at": "2026-04-01T12:30:00Z",
                    },
                },
            ],
            ["test"],
        )
        evaluation_payloads = [
            {
                "schema_version": "2.0",
                "batch_type": "strategist_record_evaluation_v2",
                "canonical_record_id": "rec-1",
                "normalized_job_key": "external_id:rec-1",
                "alias_record_ids": [],
                "evaluation": {
                    "status": "evaluated",
                    "evaluated_at": "2026-04-02T00:00:00Z",
                    "strategist_model": "test/model",
                    "career_alignment": "HIGH",
                    "summary": "Strong fit.",
                    "match_score": 0.82,
                    "matched_competencies": [
                        {
                            "requirement": "Domain experience",
                            "category": "domain",
                            "score": 0.8,
                            "evidence": "Direct adjacent evidence.",
                            "gap": "No direct ownership of the exact domain at this company scale.",
                        }
                    ],
                    "gap_analysis": ["Minor gap."],
                    "skill_bridge": None,
                    "compensation_estimate": {"currency": "CAD"},
                    "strategic_score_breakdown": {
                        "domain_fit": 0.8,
                        "comp_alignment": 0.8,
                        "career_trajectory": 0.8,
                        "win_probability": 0.8,
                    },
                    "cap_signals": {
                        "missing_core_domain_production_experience": False,
                        "weighted_hard_gap_count": 0,
                        "missing_specific_years_requirement_with_zero_direct_evidence": False,
                    },
                    "action_item": "Apply.",
                    "apply_recommendation": "APPLY",
                    "executive_summary_option": None,
                },
            },
            {
                "schema_version": "2.0",
                "batch_type": "strategist_record_evaluation_v2",
                "canonical_record_id": "rec-2",
                "normalized_job_key": "external_id:rec-2",
                "alias_record_ids": [],
                "evaluation": {
                    "status": "evaluated",
                    "evaluated_at": "2026-04-02T00:00:00Z",
                    "strategist_model": "test/model",
                    "career_alignment": "MEDIUM",
                    "summary": "Looks okay at first glance but has fatal gaps.",
                    "match_score": 0.60,
                    "matched_competencies": [
                        {
                            "requirement": "Platform leadership",
                            "category": "experience_type",
                            "score": 0.4,
                            "evidence": "General PM experience.",
                            "gap": "No direct production ownership in the required domain.",
                        }
                    ],
                    "gap_analysis": ["Core production domain gap."],
                    "skill_bridge": None,
                    "compensation_estimate": {"currency": "CAD"},
                    "strategic_score_breakdown": {
                        "domain_fit": 0.9,
                        "comp_alignment": 0.9,
                        "career_trajectory": 0.9,
                        "win_probability": 0.9,
                    },
                    "cap_signals": {
                        "missing_core_domain_production_experience": True,
                        "weighted_hard_gap_count": 3,
                        "missing_specific_years_requirement_with_zero_direct_evidence": False,
                    },
                    "action_item": "Hold.",
                    "apply_recommendation": "HOLD",
                    "executive_summary_option": None,
                },
            },
        ]

        batch = materialize_evaluated_batch(filtered_batch, evaluation_payloads, build_rules_pack())
        records = {record["record_id"]: record for record in batch["records"]}

        self.assertEqual(len(batch["records"]), 3)
        self.assertEqual(records["rec-1"]["evaluation"]["rank"], 1)
        self.assertEqual(records["rec-1"]["evaluation"]["apply_recommendation"], "APPLY")
        self.assertIsNone(records["rec-2"]["evaluation"]["rank"])
        self.assertEqual(records["rec-2"]["evaluation"]["applied_caps"], ["missing_core_domain_production_experience", "weighted_hard_gap_count_gte_2", "match_score_below_0_65"])
        self.assertEqual(records["rec-2"]["evaluation"]["raw_strategic_score"], 0.9)
        self.assertEqual(records["rec-2"]["evaluation"]["strategic_score"], 0.25)
        self.assertEqual(records["rec-2"]["evaluation"]["apply_recommendation"], "SKIP")
        self.assertEqual(records["rec-3"]["evaluation"]["status"], "pending")


if __name__ == "__main__":
    unittest.main()
