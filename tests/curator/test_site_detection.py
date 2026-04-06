import unittest

from career_agent.site_detection import detect_site, detect_frontend_provider


class SiteDetectionTest(unittest.TestCase):
    def test_detect_frontend_provider_from_html_fingerprint(self) -> None:
        provider = detect_frontend_provider(
            "https://careers.example.com",
            html='<html><head><script src="https://cdn.phenompeople.com/widget.js"></script></head></html>',
        )

        self.assertEqual(provider["frontend_provider"], "Phenom")
        self.assertEqual(provider["frontend_match_stage"], "html")
        self.assertGreater(provider["frontend_confidence"], 0.9)

    def test_detect_frontend_provider_from_peoplesoft_portal_url(self) -> None:
        provider = detect_frontend_provider("https://erecruit.wsib.on.ca/PSHREXTP/start.html")

        self.assertEqual(provider["frontend_provider"], "PeopleSoft")
        self.assertEqual(provider["frontend_match_stage"], "url")
        self.assertGreater(provider["frontend_confidence"], 0.8)

    def test_detect_site_uses_discovered_frame_url_to_classify_peoplesoft(self) -> None:
        detection = detect_site(
            "https://www.wsib.ca/en/careers",
            discovered_urls=["https://erecruit.wsib.on.ca/PSHREXTP/EMPLOYEE/HRMS/c/HRS_HRAM.HRS_CE.GBL"],
        )

        self.assertEqual(detection.frontend_provider, "PeopleSoft")
        self.assertEqual(detection.frontend_match_stage, "discovered_url")
        self.assertEqual(detection.strategy.key, "peoplesoft_hcm_browser")
        self.assertFalse(detection.direct_api_candidate)

    def test_detect_frontend_provider_does_not_classify_generic_search_jobs_copy_as_peoplesoft(self) -> None:
        provider = detect_frontend_provider(
            "https://careers.veeva.com/job-search-results/",
            html="<html><body><h1>Applicant Home</h1><a>Search Jobs</a></body></html>",
        )

        self.assertEqual(provider["frontend_provider"], "")
        self.assertEqual(provider["frontend_match_stage"], "unknown")

    def test_detect_site_extracts_greenhouse_slug_from_static_board_token(self) -> None:
        detection = detect_site(
            "https://careers.example.com",
            html=(
                '<html><head><meta property="og:url" content="https://boards.greenhouse.io/examplecorp"></head>'
                '<body><script>window.__GH__ = {"boardToken":"examplecorp"};</script></body></html>'
            ),
        )

        self.assertEqual(detection.ats_platform, "Greenhouse")
        self.assertEqual(detection.slug, "examplecorp")
        self.assertEqual(detection.slug_source, "route")
        self.assertTrue(detection.direct_api_candidate)

    def test_detect_site_promotes_direct_job_link_to_api_pivot(self) -> None:
        detection = detect_site(
            "https://careers.example.com",
            discovered_urls=["https://jobs.lever.co/veeva/88077c95-4672-4011-aaaa-bbbbbbbbbbbb"],
        )

        self.assertEqual(detection.ats_platform, "Lever")
        self.assertEqual(detection.ats_match_stage, "direct_job_link")
        self.assertEqual(detection.slug, "veeva")
        self.assertTrue(detection.direct_api_candidate)

    def test_detect_site_uses_network_payload_for_provider_and_ats(self) -> None:
        detection = detect_site(
            "https://careers.example.com",
            network_events=[
                {
                    "url": "https://careers.example.com/jobs-api/v1/jobs/123",
                    "response_excerpt": '{"source":"lever","slug":"veeva"}',
                }
            ],
        )

        self.assertEqual(detection.frontend_provider, "Phenom")
        self.assertEqual(detection.ats_platform, "Lever")
        self.assertEqual(detection.slug, "veeva")
        self.assertTrue(detection.direct_api_candidate)

    def test_detect_site_marks_workday_v1_search_protocol_when_seen(self) -> None:
        detection = detect_site(
            "https://rbc.wd3.myworkdayjobs.com/en-US/Careers",
            network_events=[
                {
                    "url": "https://rbc.wd3.myworkdayjobs.com/wday/cxs/v1/search",
                    "response_excerpt": '{"tenant":"rbc"}',
                }
            ],
            cached_hint={
                "frontend_url": "https://rbc.wd3.myworkdayjobs.com/en-US/Careers",
                "tenant": "rbc",
                "portal": "Careers",
            },
        )

        self.assertEqual(detection.ats_platform, "Workday")
        self.assertEqual(detection.workday_protocol, "cxs_v1_search")
        self.assertTrue(detection.direct_api_candidate)


if __name__ == "__main__":
    unittest.main()
