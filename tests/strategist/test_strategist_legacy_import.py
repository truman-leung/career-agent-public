import json
import tempfile
import unittest
from pathlib import Path

from career_agent.contracts import load_json
from career_agent.strategist_service import validate_and_materialize
from tests.public_test_helpers import (
    PUBLIC_RUN_DATE,
    load_fixture_payload,
    make_public_test_config,
    seed_public_filtered_batch,
)


def make_legacy_batch_payload() -> dict:
    """Build a historical whole-batch strategist payload for explicit manual-import compatibility tests."""

    records = []
    rank = 1
    for record in load_fixture_payload()["records"]:
        if record.get("l0", {}).get("result") not in {"PASS", "FLAG"}:
            continue
        records.append(
            {
                "record_id": record["record_id"],
                "evaluation": {
                    "status": "evaluated",
                    "evaluated_at": "2026-04-03T12:00:00Z",
                    "strategist_model": "legacy/test-model",
                    "career_alignment": "MEDIUM",
                    "summary": f"Legacy import summary for {record['record_id']}.",
                    "match_score": 0.71,
                    "matched_competencies": [],
                    "gap_analysis": ["Legacy import compatibility test."],
                    "skill_bridge": None,
                    "strategic_score": 0.66,
                    "strategic_score_breakdown": {
                        "domain_fit": 0.65,
                        "comp_alignment": 0.64,
                        "career_trajectory": 0.67,
                        "win_probability": 0.55,
                    },
                    "action_item": "Legacy import action item.",
                    "apply_recommendation": "HOLD",
                    "executive_summary_option": None,
                    "rank": rank,
                },
            }
        )
        rank += 1
    return {
        "schema_version": "2.0",
        "batch_type": "strategist_response_v2",
        "records": records,
    }


class StrategistLegacyImportTest(unittest.TestCase):
    def test_validate_and_materialize_accepts_legacy_batch_only_when_explicitly_passed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = make_public_test_config(temp_root)
            seed_public_filtered_batch(temp_root, run_date=PUBLIC_RUN_DATE)

            payload_path = temp_root / "legacy_strategist_response.json"
            payload_path.write_text(json.dumps(make_legacy_batch_payload()), encoding="utf-8")

            results = validate_and_materialize(config, PUBLIC_RUN_DATE, payload_path)
            canonical = load_json(results["canonical"])

            self.assertEqual(canonical["batch_type"], "evaluated_batch_v2")
            self.assertTrue(results["canonical"].exists())
            self.assertTrue(results["markdown"].exists())
            self.assertTrue(results["html"].exists())


if __name__ == "__main__":
    unittest.main()
