import json
import re
import tempfile
import unittest
from pathlib import Path

from career_agent.calibration import calibrate_evidence_budget
from career_agent.config import load_config
from career_agent.evidence_selection import calibration_metrics
from career_agent.strategist_service import prepare_strategist_input


REPO_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_TARGETS = [
    ("Instacart", "Senior Product Manager, Fraud & Trust"),
    ("GitLab", "Principal Product Manager, AI Control Plane and Guardrails"),
]


def _extract_block(user_message: str, label: str, next_label: str) -> str:
    match = re.search(rf"{re.escape(label)}:\n(.*?)\n\n{re.escape(next_label)}:", user_message, re.S)
    if not match:
        raise AssertionError(f"Block not found: {label}")
    return match.group(1)


def _extract_input_record(user_message: str) -> dict:
    match = re.search(r"Input Record:\n(.*?)\n\nResponse Template:", user_message, re.S)
    if not match:
        raise AssertionError("Input record block not found")
    return json.loads(match.group(1))


def _extract_template(user_message: str) -> dict:
    match = re.search(r"Response Template:\n(.*)$", user_message, re.S)
    if not match:
        raise AssertionError("Response template block not found")
    return json.loads(match.group(1))


def _downgrade(recommendation: str) -> str:
    mapping = {
        "APPLY": "CONDITIONAL",
        "CONDITIONAL": "HOLD",
        "HOLD": "SKIP",
        "SKIP": "SKIP",
    }
    return mapping[recommendation]


def fake_evaluator(
    backend: str,
    model_name: str,
    system_prompt: str,
    user_message: str,
    timeout_seconds: int,
    max_output_tokens: int,
    temperature: float,
) -> str:
    input_record = _extract_input_record(user_message)
    template = _extract_template(user_message)
    label = "Job Evidence Context" if "Job Evidence Context:" in user_message else "Evidence Pack"
    evidence_text = _extract_block(user_message, label, "Rules Pack")
    evidence_length = len(evidence_text)

    company = input_record["company"]
    title = input_record["title"]
    baseline_recommendations = {
        ("Instacart", "Senior Product Manager, Fraud & Trust"): "APPLY",
        ("GitLab", "Principal Product Manager, AI Control Plane and Guardrails"): "APPLY",
    }
    baseline_alignment = {"APPLY": "HIGH", "CONDITIONAL": "MEDIUM", "HOLD": "MEDIUM", "SKIP": "LOW"}
    baseline_match = {"APPLY": 0.82, "CONDITIONAL": 0.71, "HOLD": 0.55, "SKIP": 0.33}
    baseline_win = {"APPLY": 0.71, "CONDITIONAL": 0.54, "HOLD": 0.36, "SKIP": 0.18}

    recommendation = baseline_recommendations[(company, title)]
    if label == "Job Evidence Context" and evidence_length < 10500:
        recommendation = _downgrade(recommendation)

    payload = {
        "schema_version": "2.0",
        "batch_type": "strategist_record_evaluation_v2",
        "canonical_record_id": template["canonical_record_id"],
        "normalized_job_key": template["normalized_job_key"],
        "alias_record_ids": list(template.get("alias_record_ids", [])),
        "evaluation": {
            "status": "evaluated",
            "evaluated_at": "2026-04-02T00:00:00Z",
            "strategist_model": f"{backend}/{model_name}",
            "career_alignment": baseline_alignment[recommendation],
            "summary": f"Synthetic calibration output for {company}.",
            "match_score": baseline_match[recommendation],
            "matched_competencies": [],
            "gap_analysis": [],
            "skill_bridge": None,
            "compensation_estimate": {"currency": "CAD", "confidence": "LOW", "source": "estimated", "notes": ""},
            "strategic_score_breakdown": {
                "domain_fit": baseline_match[recommendation],
                "comp_alignment": baseline_match[recommendation],
                "career_trajectory": baseline_match[recommendation],
                "win_probability": baseline_win[recommendation],
            },
            "cap_signals": {
                "missing_core_domain_production_experience": False,
                "weighted_hard_gap_count": 0,
                "missing_specific_years_requirement_with_zero_direct_evidence": False,
            },
            "action_item": "Synthetic calibration action.",
            "apply_recommendation": recommendation,
            "executive_summary_option": "Option 1",
        },
    }
    return json.dumps(payload)


class CalibrationTest(unittest.TestCase):
    def _config(self, temp_root: Path) -> dict:
        config = load_config(REPO_ROOT)
        config["paths"]["reports_dir"] = str(temp_root / "reports")
        config["paths"]["staging_dir"] = str(temp_root / "staging")
        config["paths"]["contracts_dir"] = str(REPO_ROOT / "data" / "contracts")
        config["paths"]["manifests_dir"] = str(temp_root / "manifests")
        return config

    def test_prompt_variants_differ_only_in_evidence_block(self) -> None:
        config = load_config(REPO_ROOT)
        full_prepared = prepare_strategist_input(
            config,
            "2026-04-02",
            backend="manual_chat",
            model_name="gpt-5.4",
            evidence_prompt_mode="full",
        )
        selected_prepared = prepare_strategist_input(
            config,
            "2026-04-02",
            backend="manual_chat",
            model_name="gpt-5.4",
            evidence_prompt_mode="selected",
            budget_override_chars=4500,
        )
        full_job = next(job for job in full_prepared["jobs"] if job["company"] == "Instacart")
        selected_job = next(job for job in selected_prepared["jobs"] if job["company"] == "Instacart")

        full_without_evidence = re.sub(
            r"Evidence Pack:\n.*?\n\nRules Pack:",
            "Evidence Pack:\n<EVIDENCE>\n\nRules Pack:",
            full_job["user_message"],
            flags=re.S,
        )
        selected_without_evidence = re.sub(
            r"Job Evidence Context:\n.*?\n\nRules Pack:",
            "Job Evidence Context:\n<EVIDENCE>\n\nRules Pack:",
            selected_job["user_message"],
            flags=re.S,
        )
        selected_without_evidence = selected_without_evidence.replace("Job Evidence Context:", "Evidence Pack:")

        self.assertEqual(full_without_evidence, selected_without_evidence)

    def test_calibration_metrics_are_computed_correctly(self) -> None:
        baseline_payloads = [
            {
                "canonical_record_id": "r1",
                "evaluation": {
                    "apply_recommendation": "APPLY",
                    "career_alignment": "HIGH",
                    "match_score": 0.8,
                    "strategic_score_breakdown": {"win_probability": 0.7},
                },
            },
            {
                "canonical_record_id": "r2",
                "evaluation": {
                    "apply_recommendation": "CONDITIONAL",
                    "career_alignment": "MEDIUM",
                    "match_score": 0.6,
                    "strategic_score_breakdown": {"win_probability": 0.5},
                },
            },
        ]
        candidate_payloads = [
            {
                "canonical_record_id": "r1",
                "evaluation": {
                    "apply_recommendation": "APPLY",
                    "career_alignment": "HIGH",
                    "match_score": 0.76,
                    "strategic_score_breakdown": {"win_probability": 0.66},
                },
            },
            {
                "canonical_record_id": "r2",
                "evaluation": {
                    "apply_recommendation": "HOLD",
                    "career_alignment": "MEDIUM",
                    "match_score": 0.55,
                    "strategic_score_breakdown": {"win_probability": 0.4},
                },
            },
        ]
        selection_payloads = [
            {"canonical_record_id": "r1", "selection_debug": {"uncovered_required_families": []}},
            {"canonical_record_id": "r2", "selection_debug": {"uncovered_required_families": ["platform_api_developer"]}},
        ]

        metrics = calibration_metrics(baseline_payloads, candidate_payloads, selection_payloads)

        self.assertEqual(metrics["record_count"], 2)
        self.assertEqual(metrics["recommendation_match_count"], 1)
        self.assertEqual(metrics["career_alignment_match_count"], 2)
        self.assertAlmostEqual(metrics["median_match_score_delta"], 0.045, places=3)
        self.assertAlmostEqual(metrics["median_win_probability_delta"], 0.07, places=3)
        self.assertEqual(metrics["apply_to_skip_count"], 0)
        self.assertEqual(metrics["strong_fit_uncovered_family_count"], 1)

    def test_calibration_outputs_recommended_budget_and_failure_cases(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            paths = calibrate_evidence_budget(
                config,
                "2026-04-02",
                "manual_chat",
                "gpt-5.4",
                benchmark_targets=BENCHMARK_TARGETS,
                evaluator=fake_evaluator,
            )

            payload = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
            markdown = Path(paths["markdown"]).read_text(encoding="utf-8")

            self.assertEqual(payload["recommended_budget_chars"], 4500)
            self.assertGreater(len(payload["failure_cases"]), 0)
            self.assertTrue(any(case["budget_chars"] == 3500 for case in payload["failure_cases"]))
            self.assertIn("Recommended budget: `4500`", markdown)


if __name__ == "__main__":
    unittest.main()
