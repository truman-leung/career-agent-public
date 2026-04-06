import unittest

from career_agent.curator_identity import build_identity, canonical_filename_stem


class CuratorIdentityTest(unittest.TestCase):
    def test_build_identity_normalizes_prefixed_linkedin_ids(self) -> None:
        identity = build_identity(
            source="LinkedIn",
            external_id="LinkedIn_linkedin_4373017775",
            job_url="https://www.linkedin.com/jobs/view/4373017775/",
            company="Autodesk",
            title="Senior Product Manager",
            location="Toronto, ON",
            posted_date="2026-04-01T00:00:00Z",
        )

        self.assertEqual(identity["source_slug"], "linkedin")
        self.assertEqual(identity["external_id_canonical"], "4373017775")
        self.assertEqual(identity["registry_key"], "linkedin_4373017775")
        self.assertEqual(identity["normalized_job_url"], "linkedin.com/jobs/view/4373017775")
        self.assertIn("LinkedIn_LinkedIn_linkedin_4373017775", identity["alias_keys"])
        self.assertIn("linkedin_4373017775", identity["alias_keys"])

    def test_build_identity_preserves_non_source_prefixes(self) -> None:
        identity = build_identity(
            source="Moneris Careers (Workday)",
            external_id="moneris_JR105429-1",
            job_url="https://example.workdayjobs.com/en-US/Moneris/job/Toronto/JR105429-1",
            company="Moneris",
            title="Senior Product Manager",
            location="Toronto, ON",
            posted_date="2026-04-01",
        )

        self.assertEqual(identity["source_slug"], "moneris-careers-workday")
        self.assertEqual(identity["external_id_canonical"], "moneris_JR105429-1")
        self.assertEqual(identity["registry_key"], "moneris-careers-workday_moneris_JR105429-1")

    def test_canonical_filename_stem_uses_identity_suffix(self) -> None:
        stem = canonical_filename_stem(
            "2026-04-02",
            "Gusto",
            "Principal Product Manager, Tax Platform",
            "linkedin",
            "4366224277",
            "fallback123",
        )
        self.assertEqual(stem, "2026-04-02_gusto_principal-product-manager-tax-platform__linkedin-4366224277")


if __name__ == "__main__":
    unittest.main()
