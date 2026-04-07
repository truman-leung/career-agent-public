# ==============================================================================
# Copyright (c) 2026 Truman Chi Yau Leung. All rights reserved.
# PROPRIETARY COMPILATION & ARCHITECTURE NOTICE
#
# This file is part of a system governed by the PolyForm Noncommercial 1.0.0
# License and the project Terms of Service.
#
# While the raw syntax may be AI-generated, the architectural compilation,
# API integrations, and systems design are proprietary.
#
# Execution requires an active, authenticated API connection to the backend
# service. Commercial use (including enterprise integration, revenue
# generation, or SaaS deployment) is strictly prohibited without a paid
# commercial agreement.
#
# See TERMS_OF_SERVICE.md and LICENSE.md for details.
# ==============================================================================
import json
import tempfile
import unittest
from pathlib import Path

from career_agent.career_logic import load_profile_career_logic
from career_agent.config import load_config
from career_agent.profiles import create_profile_scaffold, resolve_profile


REPO_ROOT = Path(__file__).resolve().parent.parent


class ProfilesTest(unittest.TestCase):
    def test_default_profile_resolves_to_configured_profile_dir(self) -> None:
        config = load_config(REPO_ROOT)
        profile = resolve_profile(config)

        self.assertEqual(profile["slug"], config["profiles"]["default_profile"])
        self.assertEqual(profile["source"], "profile_dir")
        self.assertTrue(Path(profile["career_logic_path"]).exists())
        self.assertTrue(Path(profile["master_career_database_path"]).exists())

    def test_create_profile_scaffold_writes_expected_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = load_config(REPO_ROOT)
            config["paths"]["profiles_dir"] = str(temp_root / "Profiles")

            created = create_profile_scaffold(config, "alex-doe", "Alex Doe")

            self.assertTrue(created["profile_dir"].exists())
            profile_json = json.loads(created["profile_json"].read_text(encoding="utf-8"))
            self.assertEqual(profile_json["slug"], "alex-doe")
            self.assertEqual(profile_json["display_name"], "Alex Doe")
            strategist_config = json.loads(created["strategist_config"].read_text(encoding="utf-8"))
            self.assertIn("known_gaps", strategist_config)
            self.assertIn("core_evidence_family_priority", strategist_config)

    def test_example_profile_resolves_and_parses_career_logic(self) -> None:
        config = load_config(REPO_ROOT)

        profile = resolve_profile(config, "example")
        logic = load_profile_career_logic(config, "example")

        self.assertEqual(profile["slug"], "example")
        self.assertEqual(profile["display_name"], "Casey Morgan")
        self.assertFalse(profile["is_template"])
        self.assertTrue(Path(profile["career_logic_path"]).exists())
        self.assertEqual(logic["candidate_profile"]["Name"], "Casey Morgan")
        self.assertIn("1A", logic["tier_registry"])
        self.assertGreater(len(logic["tier_registry"]["1A"]), 0)
        self.assertGreater(len(logic["search_matrix"]["Keywords"]), 0)
        self.assertEqual(logic["machine_l0_rules"]["comp_floor_cad"], 118000)


if __name__ == "__main__":
    unittest.main()
