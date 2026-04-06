import unittest

from career_agent.raw_ingestion import build_recuration_queue_payload
from career_agent.recuration import merge_retry_results, select_queue_entries, update_queue_attempts


def quarantined_entry(queue_key="LinkedIn_123", reasons=None, job_url="https://example.com/jobs/123"):
    reasons = reasons or ["PLACEHOLDER_OR_TRUNCATED_DESCRIPTION"]
    return {
        "record_id": "rec-1",
        "dedup_key": queue_key,
        "identity_key": "external_id:linkedin:123",
        "source_slug": "linkedin",
        "external_id_canonical": "123",
        "source_path": "/tmp/2026-04-01_exampleco_senior-pm.json",
        "source": "LinkedIn",
        "company": "ExampleCo",
        "title": "Senior Product Manager",
        "job_url": job_url,
        "quarantine_reasons": reasons,
        "raw_description_source": "browser_dom",
        "raw_description_chars": 100,
        "raw_description_capture_notes": None,
        "raw_description_preview": "short text",
        "artifacts": {},
    }


class RecurationTest(unittest.TestCase):
    def test_curator_fixable_reason_becomes_pending(self) -> None:
        payload = build_recuration_queue_payload("2026-04-01", ["source.json"], [quarantined_entry()])
        self.assertEqual(payload["records"][0]["retry_status"], "pending")
        self.assertTrue(payload["records"][0]["auto_retry_eligible"])

    def test_non_fixable_reason_becomes_manual_review(self) -> None:
        payload = build_recuration_queue_payload(
            "2026-04-01",
            ["source.json"],
            [quarantined_entry(reasons=["SOME_NON_FIXABLE_REASON"])],
        )
        self.assertEqual(payload["records"][0]["retry_status"], "manual_review")
        self.assertFalse(payload["records"][0]["auto_retry_eligible"])

    def test_fixable_but_missing_target_becomes_unretriable(self) -> None:
        payload = build_recuration_queue_payload(
            "2026-04-01",
            ["source.json"],
            [quarantined_entry(job_url=None)],
        )
        self.assertEqual(payload["records"][0]["retry_status"], "unretriable")

    def test_update_attempts_increments_selected_entries(self) -> None:
        payload = build_recuration_queue_payload("2026-04-01", ["source.json"], [quarantined_entry()])
        updated = update_queue_attempts(payload, [payload["records"][0]["queue_key"]], "antigravity_retry_invoked")
        self.assertEqual(updated["records"][0]["retry_attempt_count"], 1)
        self.assertEqual(updated["records"][0]["last_retry_result"], "antigravity_retry_invoked")

    def test_merge_retry_results_marks_selected_missing_entry_succeeded(self) -> None:
        original = build_recuration_queue_payload("2026-04-01", ["source.json"], [quarantined_entry()])
        attempted = update_queue_attempts(original, [original["records"][0]["queue_key"]], "antigravity_retry_invoked")
        current_after_compile = build_recuration_queue_payload("2026-04-01", ["source.json"], [], existing_payload=attempted)
        merged = merge_retry_results(current_after_compile, [attempted["records"][0]["queue_key"]], attempted)
        statuses = {entry["queue_key"]: entry["retry_status"] for entry in merged["records"]}
        self.assertEqual(statuses[attempted["records"][0]["queue_key"]], "succeeded")

    def test_merge_retry_results_marks_remaining_quarantine_exhausted(self) -> None:
        original = build_recuration_queue_payload("2026-04-01", ["source.json"], [quarantined_entry()])
        attempted = update_queue_attempts(original, [original["records"][0]["queue_key"]], "antigravity_retry_invoked")
        current_after_compile = build_recuration_queue_payload(
            "2026-04-01",
            ["source.json"],
            [quarantined_entry()],
            existing_payload=attempted,
        )
        merged = merge_retry_results(current_after_compile, [attempted["records"][0]["queue_key"]], attempted)
        statuses = {entry["queue_key"]: entry["retry_status"] for entry in merged["records"]}
        self.assertEqual(statuses[attempted["records"][0]["queue_key"]], "exhausted_auto_retry")

    def test_select_queue_entries_can_include_exhausted(self) -> None:
        original = build_recuration_queue_payload("2026-04-01", ["source.json"], [quarantined_entry()])
        attempted = update_queue_attempts(original, [original["records"][0]["queue_key"]], "antigravity_retry_invoked")
        current_after_compile = build_recuration_queue_payload(
            "2026-04-01",
            ["source.json"],
            [quarantined_entry()],
            existing_payload=attempted,
        )
        merged = merge_retry_results(current_after_compile, [attempted["records"][0]["queue_key"]], attempted)
        selected = select_queue_entries(merged, include_exhausted=True)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["retry_status"], "exhausted_auto_retry")

    def test_select_queue_entries_matches_identity_and_external_id_targets(self) -> None:
        payload = build_recuration_queue_payload("2026-04-01", ["source.json"], [quarantined_entry()])
        entry = payload["records"][0]
        by_identity = select_queue_entries(payload, explicit_targets=[entry["identity_key"]])
        by_external_id = select_queue_entries(payload, explicit_targets=[entry["external_id_canonical"]])
        self.assertEqual(len(by_identity), 1)
        self.assertEqual(len(by_external_id), 1)
        self.assertEqual(by_identity[0]["queue_key"], entry["queue_key"])
        self.assertEqual(by_external_id[0]["queue_key"], entry["queue_key"])

    def test_compile_marks_exhausted_entry_succeeded_when_source_file_is_clean(self) -> None:
        original = build_recuration_queue_payload("2026-04-01", ["source.json"], [quarantined_entry()])
        attempted = update_queue_attempts(original, [original["records"][0]["queue_key"]], "antigravity_retry_invoked")
        current_after_compile = build_recuration_queue_payload(
            "2026-04-01",
            ["/tmp/2026-04-01_exampleco_senior-pm.json"],
            [],
            existing_payload={
                **attempted,
                "records": [
                    {
                        **attempted["records"][0],
                        "retry_status": "exhausted_auto_retry",
                    }
                ],
            },
        )
        self.assertEqual(current_after_compile["records"][0]["retry_status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
