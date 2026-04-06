import unittest

from career_agent.validation import validate_strategist_record_payload


def valid_payload() -> dict:
    return {
        "schema_version": "2.0",
        "batch_type": "strategist_record_evaluation_v2",
        "canonical_record_id": "rec-1",
        "normalized_job_key": "external_id:rec-1",
        "alias_record_ids": [],
        "evaluation": {
            "status": "evaluated",
            "evaluated_at": "2026-04-02T00:00:00Z",
            "strategist_model": "test/model",
            "career_alignment": "MEDIUM",
            "summary": "Adjacent fit with named gaps.",
            "match_score": 0.72,
            "matched_competencies": [
                {
                    "requirement": "Product leadership",
                    "category": "experience_type",
                    "score": 0.7,
                    "evidence": "Direct PM delivery experience.",
                    "gap": "No direct ownership of the exact product category.",
                }
            ],
            "gap_analysis": ["Exact domain proof is missing."],
            "skill_bridge": None,
            "compensation_estimate": {"currency": "CAD"},
            "strategic_score_breakdown": {
                "domain_fit": 0.62,
                "comp_alignment": 0.60,
                "career_trajectory": 0.58,
                "win_probability": 0.55,
            },
            "cap_signals": {
                "missing_core_domain_production_experience": False,
                "weighted_hard_gap_count": 1,
                "missing_specific_years_requirement_with_zero_direct_evidence": False,
            },
            "action_item": "Proceed carefully.",
            "apply_recommendation": "HOLD",
            "executive_summary_option": None,
        },
    }


class StrategistGuardrailsTest(unittest.TestCase):
    def test_validation_requires_evaluated_status(self) -> None:
        payload = valid_payload()
        del payload["evaluation"]["status"]

        errors = validate_strategist_record_payload(payload, "rec-1", "external_id:rec-1", [])

        self.assertIn("evaluation.status is required.", errors)
        self.assertIn("evaluation.status must be evaluated.", errors)

    def test_validation_rejects_partial_positive_claim_without_named_gap(self) -> None:
        payload = valid_payload()
        payload["evaluation"]["matched_competencies"][0]["gap"] = ""

        errors = validate_strategist_record_payload(payload, "rec-1", "external_id:rec-1", [])

        self.assertIn("evaluation.matched_competencies[0].gap is required for partial transfer claims.", errors)

    def test_validation_rejects_apply_for_capped_role(self) -> None:
        payload = valid_payload()
        payload["evaluation"]["cap_signals"]["missing_core_domain_production_experience"] = True
        payload["evaluation"]["strategic_score_breakdown"]["win_probability"] = 0.45
        payload["evaluation"]["apply_recommendation"] = "APPLY"

        errors = validate_strategist_record_payload(payload, "rec-1", "external_id:rec-1", [])

        self.assertIn("evaluation.apply_recommendation must not be APPLY when cap_signals indicate fatal gaps.", errors)
        self.assertIn(
            "evaluation.strategic_score_breakdown.win_probability must stay low when core production domain evidence is missing.",
            errors,
        )

    def test_validation_rejects_empty_positive_evidence(self) -> None:
        payload = valid_payload()
        payload["evaluation"]["matched_competencies"] = []

        errors = validate_strategist_record_payload(payload, "rec-1", "external_id:rec-1", [])

        self.assertIn("evaluation.matched_competencies must include explicit evidence for any non-zero match_score.", errors)

    def test_validation_rejects_non_evaluated_status(self) -> None:
        payload = valid_payload()
        payload["evaluation"]["status"] = "pending"

        errors = validate_strategist_record_payload(payload, "rec-1", "external_id:rec-1", [])

        self.assertIn("evaluation.status must be evaluated.", errors)

    def test_validation_requires_cap_signals_field(self) -> None:
        payload = valid_payload()
        del payload["evaluation"]["cap_signals"]

        errors = validate_strategist_record_payload(payload, "rec-1", "external_id:rec-1", [])

        self.assertIn("evaluation.cap_signals is required.", errors)


if __name__ == "__main__":
    unittest.main()
