import json
import tempfile
import unittest
from pathlib import Path

from career_agent.career_logic import load_machine_l0_rules, sync_profile_career_logic
from career_agent.config import load_config

from tests.public_test_helpers import make_public_test_config


REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_profile(temp_root: Path, slug: str, career_logic_text: str) -> None:
    profile_dir = temp_root / "Profiles" / slug
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "profile.json").write_text(
        json.dumps({"slug": slug, "display_name": slug.title()}, indent=2) + "\n",
        encoding="utf-8",
    )
    (profile_dir / "career_logic.md").write_text(career_logic_text, encoding="utf-8")


def _base_career_logic(machine_rules: dict) -> str:
    return (
        "# Career Logic - Test\n\n"
        "## 3. Seniority Rules\n\n"
        "### 3.2 Title Include List\n\n"
        "- stale include\n\n"
        "### 3.3 Title Exclude List\n\n"
        "- stale exclude\n\n"
        "## 14. Machine-Parseable L0 Rules\n\n"
        "```json\n"
        f"{json.dumps(machine_rules, indent=2)}\n"
        "```\n"
    )


class CareerLogicTest(unittest.TestCase):
    def test_sync_profile_career_logic_rewrites_managed_sections(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            rules = {
                "comp_floor_cad": 100000,
                "tc_target_cad": 120000,
                "usd_to_cad_rate": 1.35,
                "lateral_range_cad": [100000, 120000],
                "title_exclude": ["Intern", "Associate"],
                "title_include": ["Policy Manager", "Strategy Lead"],
                "seniority_include": ["Senior", "Lead"],
                "domain_exclude_keywords": ["crypto"],
                "location_exclude_onsite_outside": "CA",
                "flagged_companies": {},
                "clearance_us_discard_keywords": ["TS/SCI"],
                "clearance_canadian_flag_keywords": ["Reliability Status"],
            }
            _write_profile(temp_root, "alpha", _base_career_logic(rules))
            config = make_public_test_config(temp_root)
            config["paths"]["profiles_dir"] = str(temp_root / "Profiles")
            config["profiles"]["default_profile"] = "alpha"

            result = sync_profile_career_logic(config, "alpha")

            self.assertTrue(result["updated"])
            rendered = (temp_root / "Profiles" / "alpha" / "career_logic.md").read_text(encoding="utf-8")
            self.assertIn("> Managed by `career-agent sync-career-logic`.", rendered)
            self.assertIn("- Policy Manager", rendered)
            self.assertIn("- Strategy Lead", rendered)
            self.assertIn("- Intern", rendered)
            self.assertNotIn("- stale include", rendered)

    def test_sync_profile_career_logic_check_detects_drift(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            rules = {
                "comp_floor_cad": 100000,
                "tc_target_cad": 120000,
                "usd_to_cad_rate": 1.35,
                "lateral_range_cad": [100000, 120000],
                "title_include": ["Program Manager"],
                "title_exclude": ["Intern"],
                "seniority_include": ["Senior"],
                "domain_exclude_keywords": [],
                "location_exclude_onsite_outside": "CA",
                "flagged_companies": {},
                "clearance_us_discard_keywords": ["TS/SCI"],
                "clearance_canadian_flag_keywords": ["Reliability Status"],
            }
            _write_profile(temp_root, "alpha", _base_career_logic(rules))
            config = make_public_test_config(temp_root)
            config["paths"]["profiles_dir"] = str(temp_root / "Profiles")
            config["profiles"]["default_profile"] = "alpha"

            result = sync_profile_career_logic(config, "alpha", check=True)

            self.assertFalse(result["in_sync"])
            self.assertTrue(result["changed"])
            self.assertFalse(result["updated"])

    def test_load_machine_l0_rules_requires_required_profile_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            incomplete_rules = {
                "comp_floor_cad": 100000,
                "tc_target_cad": 120000,
                "usd_to_cad_rate": 1.35,
                "lateral_range_cad": [100000, 120000],
                "title_exclude": ["Intern"],
                "seniority_include": ["Senior"],
                "domain_exclude_keywords": [],
                "location_exclude_onsite_outside": "CA",
                "flagged_companies": {},
                "clearance_us_discard_keywords": ["TS/SCI"],
                "clearance_canadian_flag_keywords": ["Reliability Status"],
            }
            _write_profile(temp_root, "alpha", _base_career_logic(incomplete_rules))
            config = make_public_test_config(temp_root)
            config["paths"]["profiles_dir"] = str(temp_root / "Profiles")
            config["profiles"]["default_profile"] = "alpha"

            with self.assertRaisesRegex(ValueError, "missing required keys: title_include"):
                load_machine_l0_rules(config, "alpha")

    def test_repo_profiles_have_valid_machine_l0_rules(self) -> None:
        config = load_config(REPO_ROOT)
        for slug in ("default", "example", "example", "default"):
            rules = load_machine_l0_rules(config, slug)
            self.assertTrue(rules["title_include"])
            self.assertIn("curator_relevance_mode", rules)
