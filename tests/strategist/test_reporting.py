import unittest
from pathlib import Path

from career_agent.contracts import blank_evaluation, load_json, make_batch, normalize_legacy_evaluated_records
from career_agent.reporting import render_fit_gap_markdown, render_markdown
from career_agent.validation import validate_canonical_batch


REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_ROOT = REPO_ROOT / "tests" / "fixtures"


class ReportingTest(unittest.TestCase):
    def test_render_markdown_from_legacy_evaluated_records(self) -> None:
        legacy_path = FIXTURES_ROOT / "reporting" / "legacy_evaluated_records_sample.json"
        legacy = load_json(legacy_path)
        filtered = load_json(REPO_ROOT / "examples" / "demo" / "example_filtered_batch_v2.json")
        batch = normalize_legacy_evaluated_records(
            legacy,
            "2026-03-31",
            filtered,
            str(legacy_path),
        )

        markdown = render_markdown(batch, "2026-03-31")
        self.assertIn("# Strategic Review — 2026-03-31", markdown)
        self.assertIn("Northshore Health Platform", markdown)
        self.assertEqual(validate_canonical_batch(batch, "evaluated_batch_v2"), [])

    def test_render_markdown_separates_ranked_roles_from_near_misses(self) -> None:
        ranked_evaluation = blank_evaluation()
        ranked_evaluation.update(
            {
                "status": "evaluated",
                "evaluated_at": "2026-04-02T00:00:00Z",
                "strategist_model": "test/model",
                "summary": "Strong fit.",
                "match_score": 0.8,
                "strategic_score": 0.78,
                "raw_strategic_score": 0.78,
                "rank": 1,
                "action_item": "Apply.",
            }
        )
        near_miss_evaluation = blank_evaluation()
        near_miss_evaluation.update(
            {
                "status": "evaluated",
                "evaluated_at": "2026-04-02T00:00:00Z",
                "strategist_model": "test/model",
                "summary": "Borderline fit.",
                "match_score": 0.62,
                "strategic_score": 0.3,
                "raw_strategic_score": 0.68,
                "action_item": "Hold.",
            }
        )
        batch = make_batch(
            "evaluated_batch_v2",
            "2026-04-02",
            [
                {
                    "record_id": "ranked",
                    "source_metadata": {"priority": True, "ingested_at": "2026-04-02T01:00:00Z"},
                    "job": {"company": "GitHub", "title": "Staff Product Manager"},
                    "l0": {"result": "PASS", "flags": [], "flag_details": [], "fail_reason": None, "fail_detail": None, "filtered_at": None},
                    "evaluation": ranked_evaluation,
                    "artifacts": {},
                },
                {
                    "record_id": "near-miss",
                    "source_metadata": {"priority": False, "ingested_at": "2026-04-02T00:00:00Z"},
                    "job": {"company": "Okta", "title": "Product Manager"},
                    "l0": {"result": "FLAG", "flags": ["SALARY_UNKNOWN"], "flag_details": [], "fail_reason": None, "fail_detail": None, "filtered_at": None},
                    "evaluation": near_miss_evaluation,
                    "artifacts": {},
                },
            ],
            ["test"],
        )

        markdown = render_markdown(batch, "2026-04-02")
        self.assertIn("## Near Misses", markdown)
        self.assertIn("- Ranked: 1", markdown)
        self.assertIn("- Near Misses: 1", markdown)
        self.assertNotIn("[Rank None]", markdown)

    def test_render_fit_gap_markdown_includes_explicit_fit_and_gap_sections(self) -> None:
        evaluation = blank_evaluation()
        evaluation.update(
            {
                "status": "evaluated",
                "evaluated_at": "2026-04-02T00:00:00Z",
                "strategist_model": "test/model",
                "summary": "Strong adjacent fit with named domain gaps.",
                "match_score": 0.7,
                "strategic_score": 0.65,
                "raw_strategic_score": 0.65,
                "rank": 1,
                "action_item": "Apply with a security-platform narrative.",
                "apply_recommendation": "CONDITIONAL",
                "matched_competencies": [
                    {
                        "requirement": "Identity and access product ownership",
                        "category": "domain",
                        "score": 0.7,
                        "evidence": "Built MFA and SSO products in regulated environments.",
                        "gap": "No direct consumer fraud platform ownership.",
                    }
                ],
                "gap_analysis": ["ML fraud model partnership evidence is missing."],
            }
        )
        batch = make_batch(
            "evaluated_batch_v2",
            "2026-04-02",
            [
                {
                    "record_id": "ranked",
                    "source_metadata": {"priority": True, "ingested_at": "2026-04-02T01:00:00Z"},
                    "job": {"company": "Instacart", "title": "Senior Product Manager, Fraud & Trust"},
                    "l0": {"result": "PASS", "flags": [], "flag_details": [], "fail_reason": None, "fail_detail": None, "filtered_at": None},
                    "evaluation": evaluation,
                    "artifacts": {},
                }
            ],
            ["test"],
        )

        markdown = render_fit_gap_markdown(batch, "2026-04-02")
        self.assertIn("# Fit and Gap Analysis — 2026-04-02", markdown)
        self.assertIn("### Fit Analysis", markdown)
        self.assertIn("Built MFA and SSO products in regulated environments.", markdown)
        self.assertIn("### Gap Analysis", markdown)
        self.assertIn("No direct consumer fraud platform ownership.", markdown)
        self.assertIn("ML fraud model partnership evidence is missing.", markdown)


if __name__ == "__main__":
    unittest.main()
