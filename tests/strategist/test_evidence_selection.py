from __future__ import annotations

import copy
import unittest
from pathlib import Path

from career_agent.config import load_config
from career_agent.evidence_selection import extract_tag_families, normalize_model_family_and_band, resolve_evidence_budget_chars, select_evidence_for_record
from career_agent.profiles import load_profile_strategist_config
from career_agent.strategist_service import prepare_strategist_input


REPO_ROOT = Path(__file__).resolve().parents[2]


def make_card(card_id: str, section: str, order: int, evidence: str, tags: list[str]) -> dict:
    return {
        "id": card_id,
        "section": section,
        "source_heading": section,
        "order": order,
        "evidence": evidence,
        "tags": tags,
    }


def make_pack(cards: list[dict], core_ids: list[str] | None = None) -> dict:
    return {
        "candidate": {"name": "Test Candidate", "contact_summary": ""},
        "career_context": ["Identity-AI intersection."],
        "executive_summaries": [],
        "evidence_cards": cards,
        "core_evidence_ids": list(core_ids or []),
        "known_gaps": [],
    }


class EvidenceSelectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = load_config(REPO_ROOT)
        cls.prepared = prepare_strategist_input(config, "2026-04-02", backend="manual_chat", model_name="gpt-5.4")

    def _job(self, company: str, title_fragment: str | None = None) -> dict:
        for job in self.prepared["jobs"]:
            if job["company"] != company:
                continue
            if title_fragment and title_fragment not in job["title"]:
                continue
            return job
        raise AssertionError(f"Job not found: {company} / {title_fragment}")

    def test_budget_resolution_precedence_and_model_normalization(self) -> None:
        config = load_config(REPO_ROOT)
        custom = copy.deepcopy(config)
        custom["strategist"]["evidence_selection"]["default_budget_chars"] = 999
        custom["strategist"]["evidence_selection"]["budget_by_backend"]["ollama"] = 1111
        custom["strategist"]["evidence_selection"]["budget_by_family"]["gpt"] = 2222
        custom["strategist"]["evidence_selection"]["budget_by_family_band"]["qwen3"]["9-14b"] = 3333
        custom["strategist"]["evidence_selection"]["budget_by_model"]["qwen3:14b-q4_K_M"] = 4444

        self.assertEqual(normalize_model_family_and_band("gpt-5.4")["family"], "gpt")
        self.assertEqual(normalize_model_family_and_band("claude-opus-4-1")["family"], "claude-opus")
        self.assertEqual(normalize_model_family_and_band("claude-sonnet-4-6")["family"], "claude-sonnet")
        self.assertEqual(normalize_model_family_and_band("gemini-3-pro")["family"], "gemini-pro")
        self.assertEqual(normalize_model_family_and_band("qwen3:14b-q4_K_M")["parameter_band"], "9-14b")
        self.assertEqual(normalize_model_family_and_band("gemma3:27b-it-q4")["parameter_band"], "15b+")
        self.assertEqual(normalize_model_family_and_band("deepseek-r1:8b")["family"], "deepseek-r1")

        resolved = resolve_evidence_budget_chars(custom, "ollama", "qwen3:14b-q4_K_M")
        self.assertEqual(resolved["budget_chars"], 4444)

        del custom["strategist"]["evidence_selection"]["budget_by_model"]["qwen3:14b-q4_K_M"]
        resolved = resolve_evidence_budget_chars(custom, "ollama", "qwen3:14b-q4_K_M")
        self.assertEqual(resolved["budget_chars"], 3333)

        resolved = resolve_evidence_budget_chars(custom, "manual_chat", "gpt-custom")
        self.assertEqual(resolved["budget_chars"], 2222)

        del custom["strategist"]["evidence_selection"]["budget_by_family"]["gpt"]
        resolved = resolve_evidence_budget_chars(custom, "ollama", "unknown-local-model")
        self.assertEqual(resolved["budget_chars"], 1111)

        del custom["strategist"]["evidence_selection"]["budget_by_backend"]["ollama"]
        resolved = resolve_evidence_budget_chars(custom, "unknown_backend", "unknown-local-model")
        self.assertEqual(resolved["budget_chars"], 999)

    def test_identity_fraud_job_retrieves_identity_and_risk_evidence(self) -> None:
        job = self._job("Instacart")
        all_cards = job["selected_evidence"]["core_evidence_cards"] + job["selected_evidence"]["selected_evidence_cards"]
        all_tags = {tag for card in all_cards for tag in card["tags"]}
        joined_text = "\n".join(card["evidence"] for card in all_cards).lower()

        self.assertIn("identity_security", all_tags)
        self.assertIn("risk_compliance_fraud", all_tags)
        self.assertTrue(any(keyword in joined_text for keyword in ["mfa", "saml", "identity"]))
        self.assertTrue(any(keyword in joined_text for keyword in ["kyc", "lod1", "fraud", "risk"]))

    def test_developer_platform_job_retrieves_release_evidence(self) -> None:
        job = self._job("Harness")
        joined_text = "\n".join(card["evidence"] for card in job["selected_evidence"]["selected_evidence_cards"]).lower()

        self.assertIn("feature flag", joined_text)
        self.assertIn("blue-green deployment", joined_text)
        self.assertIn("post-deployment verification", joined_text)

    def test_fintech_data_job_retrieves_financial_workflow_and_data_integrity_evidence(self) -> None:
        job = self._job("Wealthsimple")
        joined_text = "\n".join(card["evidence"] for card in job["selected_evidence"]["selected_evidence_cards"]).lower()

        self.assertIn("financial plan", joined_text)
        self.assertTrue(any(fragment in joined_text for fragment in ["data element mapping", "api integration", "financial performance"]))

    def test_concept_family_coverage_can_expand_budget(self) -> None:
        cards = [
            make_card(
                "card-1",
                "professional_experience",
                1,
                "Control plane platform platform platform " * 12,
                ["platform_api_developer"],
            ),
            make_card(
                "card-2",
                "core_competencies",
                2,
                "Release platform APIs and developer workflows.",
                ["platform_api_developer"],
            ),
            make_card(
                "card-3",
                "technical_projects",
                3,
                "Built AI guardrails and model governance tooling for local inference.",
                ["ai_ml_governance"],
            ),
        ]
        payload = select_evidence_for_record(
            make_pack(cards),
            {
                "title": "Principal Product Manager, AI Control Plane and Guardrails",
                "seniority_signals": [],
                "jd_focus": {"excerpt": "AI control plane and guardrails for model governance."},
                "l0": {},
            },
            190,
            soft_overflow_chars=20,
            coverage_retry_extra_chars=250,
        )

        self.assertIn("card-3", payload["selected_evidence_ids"])
        self.assertTrue(payload["selection_debug"]["budget_expanded_for_coverage"])
        self.assertEqual(payload["selection_debug"]["uncovered_required_families"], [])

    def test_section_diversity_guard_preserves_core_and_professional_sections(self) -> None:
        cards = [
            make_card(
                "pro-1",
                "professional_experience",
                1,
                "Fraud platform delivery across banking APIs and controls.",
                ["platform_api_developer", "risk_compliance_fraud"],
            ),
            make_card(
                "pro-2",
                "professional_experience",
                2,
                "KYC and risk rollout for enterprise platform changes.",
                ["risk_compliance_fraud"],
            ),
            make_card(
                "core-1",
                "core_competencies",
                3,
                "Feature flag strategy for platform releases.",
                ["platform_api_developer"],
            ),
        ]
        payload = select_evidence_for_record(
            make_pack(cards),
            {
                "title": "Senior Product Manager, Fraud Platform",
                "seniority_signals": [],
                "jd_focus": {"excerpt": "Fraud, platform, release management."},
                "l0": {},
            },
            240,
            soft_overflow_chars=80,
        )

        sections = {card["section"] for card in payload["selected_evidence_cards"]}
        self.assertIn("professional_experience", sections)
        self.assertIn("core_competencies", sections)
        self.assertTrue(payload["selection_debug"]["budget_expanded_for_coverage"])

    def test_skip_and_continue_packing_uses_budget_better_than_strict_prefix(self) -> None:
        cards = [
            make_card(
                "long-1",
                "professional_experience",
                1,
                "Developer platform release automation and API lifecycle management " * 12,
                ["platform_api_developer"],
            ),
            make_card(
                "short-2",
                "professional_experience",
                2,
                "Feature flag rollout for developer platform.",
                ["platform_api_developer"],
            ),
            make_card(
                "short-3",
                "core_competencies",
                3,
                "Blue-green deployment and release verification.",
                ["platform_api_developer"],
            ),
        ]
        payload = select_evidence_for_record(
            make_pack(cards),
            {
                "title": "Senior Product Manager, Developer Platform",
                "seniority_signals": [],
                "jd_focus": {"excerpt": "Developer platform, release, deployment, APIs."},
                "l0": {},
            },
            390,
            soft_overflow_chars=0,
        )

        self.assertNotIn("long-1", payload["selected_evidence_ids"])
        self.assertIn("short-2", payload["selected_evidence_ids"])
        self.assertIn("short-3", payload["selected_evidence_ids"])

    def test_mr_selector_config_adds_health_policy_families(self) -> None:
        config = load_config(REPO_ROOT)
        selector_config = load_profile_strategist_config(config, "example")

        families = extract_tag_families(
            "Drafted Treasury Board Submissions for clinical trial modernization and coordinated Indigenous engagement.",
            selector_config=selector_config,
        )

        self.assertIn("public_sector_budget_investment", families)
        self.assertIn("health_regulatory_policy", families)
        self.assertIn("stakeholder_engagement_equity", families)


if __name__ == "__main__":
    unittest.main()
