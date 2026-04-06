from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import career_agent.compile_raw_stage as compile_raw


LONG_DESCRIPTION = (
    "Responsibilities\n"
    + ("Build platform capabilities for enterprise identity and security systems. " * 20)
    + "\nRequirements\n"
    + ("7+ years product management experience with platform and compliance stakeholders. " * 12)
)


def make_hld_record(
    *,
    record_id: str,
    external_id: str = "LinkedIn_123",
    raw_description: str = LONG_DESCRIPTION,
    raw_description_source: str | None = "browser_dom",
    raw_description_capture_notes: str | None = "show_more_clicked",
    curator_version: str = "1.4",
    ingested_at: str = "2026-04-02T00:00:00Z",
) -> dict:
    return {
        "metadata": {
            "source": "LinkedIn",
            "ingested_at": ingested_at,
            "curator_version": curator_version,
            "session_id": "test",
            "source_url": "https://www.linkedin.com/jobs/view/123/",
            "ingestion_mode": "scheduled",
            "tier": "1A",
            "discovery_source": "primary_search",
            "priority": False,
        },
        "job_details": {
            "id": record_id,
            "external_id": external_id,
            "title": "Senior Product Manager",
            "company": "ExampleCo",
            "location": "Toronto, ON",
            "location_type": "remote",
            "country": "CA",
            "hires_canadians_signal": "explicit",
            "posted_date": "2026-04-02T00:00:00Z",
            "salary_min": 160000,
            "salary_max": 190000,
            "salary_currency": "CAD",
            "salary_source": "explicit",
            "comp_signals": "160000-190000 CAD",
            "seniority_signals": ["Senior", "7+ years"],
            "security_clearance": None,
            "application_type": "external",
            "is_promoted": False,
            "recruiter_name": None,
            "hiring_manager_name": None,
            "job_url": "https://www.linkedin.com/jobs/view/123/",
            "raw_description": raw_description,
            "raw_description_source": raw_description_source,
            "raw_description_chars": len(raw_description),
            "raw_description_capture_notes": raw_description_capture_notes,
        },
        "artifacts": {},
    }


class CompileRawTest(unittest.TestCase):
    def test_compile_raw_emits_duplicate_report_and_prefers_stronger_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            jds_dir = temp_root / "data" / "raw" / "jds"
            raw_dir = temp_root / "data" / "raw"
            contracts_dir = temp_root / "data" / "contracts"
            quarantine_dir = temp_root / "data" / "quarantine"
            manifests_dir = temp_root / "data" / "manifests"
            for path in [jds_dir, raw_dir, contracts_dir, quarantine_dir, manifests_dir]:
                path.mkdir(parents=True, exist_ok=True)

            weaker_path = jds_dir / "2026-04-02_exampleco_old.json"
            stronger_path = jds_dir / "2026-04-02_exampleco_new.json"
            weaker_path.write_text(
                json.dumps(
                    make_hld_record(
                        record_id="rec-old",
                        raw_description_capture_notes=None,
                        curator_version="1.3",
                        ingested_at="2026-04-02T00:00:00Z",
                    )
                ),
                encoding="utf-8",
            )
            stronger_path.write_text(
                json.dumps(
                    make_hld_record(
                        record_id="rec-new",
                        raw_description_capture_notes="show_more_clicked; detail_pane_loaded",
                        raw_description=LONG_DESCRIPTION + "\nAdditional validated content.",
                        ingested_at="2026-04-02T01:00:00Z",
                    )
                ),
                encoding="utf-8",
            )

            config = {
                "_repo_root": str(temp_root),
                "paths": {
                    "contracts_dir": str(contracts_dir),
                    "quarantine_dir": str(quarantine_dir),
                    "manifests_dir": str(manifests_dir),
                },
            }

            with patch.object(compile_raw, "JDS_DIR", str(jds_dir)), patch.object(
                compile_raw, "RAW_DATA_DIR", str(raw_dir)
            ), patch.object(compile_raw, "load_config", return_value=config), patch.object(
                compile_raw,
                "resolve_path",
                side_effect=lambda cfg, key: Path(cfg["paths"][key]),
            ):
                compile_raw.compile_raw("2026-04-02")

            raw_payload = json.loads((raw_dir / "2026-04-02_job_listings.json").read_text(encoding="utf-8"))
            self.assertEqual(raw_payload["run_metadata"]["duplicates_skipped"], 1)
            self.assertEqual(len(raw_payload["records"]), 1)

            canonical = json.loads((contracts_dir / "2026-04-02_raw_batch_v2.json").read_text(encoding="utf-8"))
            self.assertEqual(len(canonical["records"]), 1)
            self.assertEqual(canonical["records"][0]["record_id"], "rec-new")

            duplicate_report = json.loads((quarantine_dir / "2026-04-02_raw_duplicates.json").read_text(encoding="utf-8"))
            self.assertEqual(duplicate_report["batch_type"], "raw_duplicates_v1")
            self.assertEqual(len(duplicate_report["records"]), 1)
            self.assertEqual(duplicate_report["records"][0]["winner_record_id"], "rec-new")
            self.assertEqual(duplicate_report["records"][0]["winner_source_path"], str(stronger_path))


if __name__ == "__main__":
    unittest.main()
