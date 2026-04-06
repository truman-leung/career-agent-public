import unittest

from career_agent.l0_filter_stage import apply_l0_filter


def _base_rules() -> dict:
    return {
        "comp_floor_cad": 100000,
        "tc_target_cad": 150000,
        "usd_to_cad_rate": 1.35,
        "lateral_range_cad": [100000, 140000],
        "title_include": ["Product Manager"],
        "title_exclude": ["Intern"],
        "seniority_include": ["Senior", "Lead"],
        "curator_relevance_mode": "balanced",
        "domain_exclude_keywords": [],
        "location_exclude_onsite_outside": "CA",
        "flagged_companies": {
            "Acme Corp": {"flag": "REVIEW_COMPANY", "note": "Narrative risk; strategist review required."}
        },
        "clearance_us_discard_keywords": ["TS/SCI"],
        "clearance_canadian_flag_keywords": ["Reliability Status"],
    }


def _base_record() -> dict:
    return {
        "metadata": {"tier": "unlisted"},
        "job_details": {
            "company": "Acme Corp",
            "title": "Senior Product Manager",
            "raw_description": "Responsibilities and requirements.",
            "location": "Toronto, ON",
            "location_type": "remote",
            "country": "CA",
            "hires_canadians_signal": "yes",
            "salary_min": 160000,
            "salary_max": 190000,
            "salary_currency": "CAD",
            "comp_signals": "CAD 160000-190000",
            "security_clearance": None,
            "seniority_signals": ["Senior"],
        },
    }


class L0FilterTest(unittest.TestCase):
    def test_flagged_companies_no_longer_affects_l0_result(self) -> None:
        record = apply_l0_filter(_base_record(), _base_rules())

        self.assertEqual(record["metadata"]["l0_result"], "PASS")
        self.assertEqual(record["metadata"]["l0_flags"], [])
        self.assertEqual(record["metadata"]["l0_flag_details"], [])

    def test_missing_seniority_signal_is_profile_neutral(self) -> None:
        record = _base_record()
        record["job_details"]["title"] = "Product Manager"
        record["job_details"]["seniority_signals"] = []

        filtered = apply_l0_filter(record, _base_rules())

        self.assertEqual(filtered["metadata"]["l0_result"], "FLAG")
        self.assertEqual(filtered["metadata"]["l0_flags"], ["SENIORITY_AMBIGUOUS"])
        self.assertEqual(
            filtered["metadata"]["l0_flag_details"],
            ["No acceptable seniority signal found in title or seniority_signals field."],
        )


if __name__ == "__main__":
    unittest.main()
