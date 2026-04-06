import unittest

from career_agent.ats_router import classify_ats_route, probe_ats_route


class AtsRouterTest(unittest.TestCase):
    def test_classify_greenhouse_direct_url(self) -> None:
        route = classify_ats_route("https://boards.greenhouse.io/examplecorp")

        self.assertEqual(route.ats_platform, "Greenhouse")
        self.assertEqual(route.match_stage, "url")
        self.assertEqual(route.strategy, "api")
        self.assertEqual(route.slug, "examplecorp")
        self.assertEqual(
            route.api_url,
            "https://boards-api.greenhouse.io/v1/boards/examplecorp/jobs?content=true",
        )
        self.assertEqual(route.detail_mode, "inline_firehose")

    def test_classify_workday_board_url(self) -> None:
        route = classify_ats_route("https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers")

        self.assertEqual(route.ats_platform, "Workday")
        self.assertEqual(route.strategy, "workday_session_api")
        self.assertEqual(route.tenant, "sanofi")
        self.assertEqual(route.portal, "SanofiCareers")
        self.assertEqual(route.frontend_url, "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers")
        self.assertEqual(route.api_url, "https://sanofi.wd3.myworkdayjobs.com/wday/cxs/sanofi/SanofiCareers/jobs")
        self.assertEqual(route.detail_mode, "workday_session_detail")
        self.assertEqual(
            route.detail_api_template,
            "https://sanofi.wd3.myworkdayjobs.com/wday/cxs/sanofi/SanofiCareers/job/{external_path}",
        )

    def test_classify_workday_detail_url_keeps_browser_strategy(self) -> None:
        route = classify_ats_route(
            "https://sanofi.wd3.myworkdayjobs.com/en-US/SanofiCareers/job/Toronto-ON/Senior-Product-Manager_R12345"
        )

        self.assertEqual(route.ats_platform, "Workday")
        self.assertEqual(route.strategy, "browser")
        self.assertEqual(route.fallback_reason, "workday_detail_url")
        self.assertEqual(route.portal, "SanofiCareers")
        self.assertTrue(route.api_url.endswith("/wday/cxs/sanofi/SanofiCareers/jobs"))
        self.assertEqual(route.detail_mode, "browser_only")

    def test_probe_vanity_lever_page_extracts_api_route(self) -> None:
        route = probe_ats_route(
            "https://careers.veeva.com",
            '<html><body><a href="https://jobs.lever.co/veeva/abc">Role</a><script>var x="lever-source=veeva";</script></body></html>',
        )

        self.assertEqual(route.ats_platform, "Lever")
        self.assertEqual(route.match_stage, "probe")
        self.assertEqual(route.strategy, "api")
        self.assertEqual(route.slug, "veeva")
        self.assertEqual(route.detail_mode, "inline_firehose")

    def test_probe_vanity_lever_payload_extracts_api_route(self) -> None:
        route = probe_ats_route(
            "https://careers.veeva.com",
            '<html><body><script>window.__DATA__={"source":"lever","slug":"veeva"};</script></body></html>',
        )

        self.assertEqual(route.ats_platform, "Lever")
        self.assertEqual(route.match_stage, "probe")
        self.assertEqual(route.strategy, "api")
        self.assertEqual(route.slug, "veeva")

    def test_probe_vanity_workday_page_extracts_session_route(self) -> None:
        route = probe_ats_route(
            "https://www.ontariohealth.ca/careers",
            '<html><body><iframe src="https://oh.wd3.myworkdayjobs.com/en-US/OH"></iframe><div id="workdayApplicationFrame"></div></body></html>',
        )

        self.assertEqual(route.ats_platform, "Workday")
        self.assertEqual(route.match_stage, "probe")
        self.assertEqual(route.strategy, "workday_session_api")
        self.assertEqual(route.frontend_url, "https://oh.wd3.myworkdayjobs.com/en-US/OH")
        self.assertEqual(route.detail_mode, "workday_session_detail")

    def test_classify_smartrecruiters_direct_url(self) -> None:
        route = classify_ats_route("https://careers.smartrecruiters.com/examplecorp")

        self.assertEqual(route.ats_platform, "SmartRecruiters")
        self.assertEqual(route.strategy, "api")
        self.assertEqual(route.slug, "examplecorp")
        self.assertEqual(
            route.api_url,
            "https://api.smartrecruiters.com/v1/companies/examplecorp/postings",
        )
        self.assertEqual(route.detail_mode, "api_detail")
        self.assertEqual(
            route.detail_api_template,
            "https://api.smartrecruiters.com/v1/companies/examplecorp/postings/{job_id}",
        )


if __name__ == "__main__":
    unittest.main()
