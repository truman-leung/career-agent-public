import unittest
from pathlib import Path

from career_agent.config import load_config
from career_agent.evidence import (
    SECTION_HEADINGS,
    _bullets_from_block,
    _extract_heading_block,
    build_evidence_pack,
    build_rules_pack,
)
from career_agent.profiles import load_profile_strategist_config


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MASTER_DB = REPO_ROOT / "Profiles" / "default" / "master_career_database.md"
EXAMPLE_MASTER_DB = REPO_ROOT / "Profiles" / "example" / "master_career_database.md"


class EvidencePackTest(unittest.TestCase):
    def test_build_evidence_pack_preserves_all_bullets_for_starter_profile(self) -> None:
        text = DEFAULT_MASTER_DB.read_text(encoding="utf-8")
        expected_total = 0
        for heading in SECTION_HEADINGS.values():
            expected_total += len(_bullets_from_block(_extract_heading_block(text, heading)))

        evidence_pack = build_evidence_pack(DEFAULT_MASTER_DB)

        self.assertEqual(len(evidence_pack["evidence_cards"]), expected_total)
        self.assertGreaterEqual(len(evidence_pack["evidence_cards"]), 4)
        self.assertGreaterEqual(len(evidence_pack["executive_summaries"]), 1)

    def test_build_evidence_pack_assigns_deterministic_ids_and_core_ids(self) -> None:
        config = load_config(REPO_ROOT)
        strategist_config = load_profile_strategist_config(config, "example")

        first = build_evidence_pack(EXAMPLE_MASTER_DB, strategist_config)
        second = build_evidence_pack(EXAMPLE_MASTER_DB, strategist_config)

        self.assertEqual(
            [card["id"] for card in first["evidence_cards"]],
            [card["id"] for card in second["evidence_cards"]],
        )
        self.assertEqual(first["core_evidence_ids"], second["core_evidence_ids"])
        self.assertEqual(len(first["core_evidence_ids"]), 5)
        self.assertTrue(all(card["tags"] is not None for card in first["evidence_cards"]))

    def test_build_evidence_pack_for_example_has_summaries_cards_and_custom_families(self) -> None:
        config = load_config(REPO_ROOT)
        strategist_config = load_profile_strategist_config(config, "example")

        evidence_pack = build_evidence_pack(EXAMPLE_MASTER_DB, strategist_config)
        all_tags = {tag for card in evidence_pack["evidence_cards"] for tag in card["tags"]}

        self.assertGreaterEqual(len(evidence_pack["executive_summaries"]), 4)
        self.assertGreater(len(evidence_pack["evidence_cards"]), 20)
        self.assertEqual(len(evidence_pack["core_evidence_ids"]), 5)
        self.assertIn("revops_systems", all_tags)
        self.assertIn("customer_lifecycle_ops", all_tags)
        self.assertIn("cross_functional_delivery", all_tags)

    def test_build_rules_pack_exposes_flagged_companies_for_downstream_use(self) -> None:
        payload = build_rules_pack(
            career_logic_rules={
                "comp_floor_cad": 100000,
                "tc_target_cad": 150000,
                "usd_to_cad_rate": 1.35,
                "lateral_range_cad": [100000, 140000],
                "flagged_companies": {
                    "Acme Corp": {"flag": "REVIEW_COMPANY", "note": "Narrative risk; strategist review required."}
                },
            }
        )

        self.assertIn("company_risk_registry", payload)
        self.assertIn("Acme Corp", payload["company_risk_registry"])
        self.assertEqual(payload["company_risk_registry"]["Acme Corp"]["flag"], "REVIEW_COMPANY")


if __name__ == "__main__":
    unittest.main()
