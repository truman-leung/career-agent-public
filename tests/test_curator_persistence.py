import json
import tempfile
import unittest
from pathlib import Path

from career_agent.config import load_config
from career_agent.curator_persistence import finalize_curator_run, prepare_persist_result


REPO_ROOT = Path(__file__).resolve().parent.parent


def make_payload(**overrides) -> dict:
    payload = {
        "source": "LinkedIn",
        "external_id": "LinkedIn_4373017775",
        "title": "Senior Product Manager, Computational Design (Canada Remote)",
        "company": "Autodesk",
        "location": "Toronto, ON (Hybrid)",
        "posted_date": "2026-04-01T00:00:00Z",
        "job_url": "https://www.linkedin.com/jobs/view/4373017775/",
        "raw_description": "Responsibilities\n" + ("Own complex platform strategy. " * 80),
        "raw_description_source": "browser_dom",
        "raw_description_capture_notes": "show_more_clicked; detail_pane_loaded",
        "location_type": "hybrid",
        "country": "CA",
        "hires_canadians_signal": "explicit",
        "application_type": "external",
    }
    payload.update(overrides)
    return payload


class CuratorPersistenceTest(unittest.TestCase):
    def _config(self, temp_root: Path) -> dict:
        config = load_config(REPO_ROOT)
        config["paths"]["jds_dir"] = str(temp_root / "data" / "raw" / "jds")
        config["paths"]["staging_dir"] = str(temp_root / "data" / "staging")
        config["paths"]["manifests_dir"] = str(temp_root / "data" / "manifests")
        config["paths"]["logs_dir"] = str(temp_root / "logs")
        config["paths"]["processed_ids_path"] = str(temp_root / "data" / "processed_ids.json")
        config["paths"]["fresh_keys_path"] = str(temp_root / "data" / "fresh_keys.json")
        (temp_root / "data").mkdir(parents=True, exist_ok=True)
        profile_state_dir = temp_root / "data" / "default"
        profile_state_dir.mkdir(parents=True, exist_ok=True)
        (profile_state_dir / "processed_ids.json").write_text("{}", encoding="utf-8")
        (profile_state_dir / "fresh_keys.json").write_text("[]", encoding="utf-8")
        return config

    def test_prepare_persist_result_writes_canonical_record_and_registry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            result = prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")

            self.assertEqual(result["status"], "written")
            record_path = Path(result["record_path"])
            self.assertTrue(record_path.exists())

            stored = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertIn("metadata", stored)
            self.assertIn("job_details", stored)
            self.assertEqual(stored["metadata"]["curator_version"], "1.4")
            self.assertEqual(stored["job_details"]["external_id"], "4373017775")
            self.assertTrue(stored["job_details"]["raw_description"].startswith("Responsibilities\n"))
            self.assertEqual(stored["job_details"]["raw_description_chars"], len(stored["job_details"]["raw_description"]))
            self.assertEqual(stored["artifacts"]["identity"]["source_slug"], "linkedin")
            self.assertEqual(stored["artifacts"]["capture"]["capture_mode"], "scheduled")

            registry = json.loads((Path(config["paths"]["processed_ids_path"]).parent / "default" / "processed_ids.json").read_text(encoding="utf-8"))
            self.assertIn("linkedin_4373017775", registry)
            self.assertIn("LinkedIn_LinkedIn_4373017775", registry["linkedin_4373017775"]["alias_keys"])

            manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["stats"]["files_written"], 1)
            log_lines = Path(result["log_path"]).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(log_lines), 1)

    def test_prepare_persist_result_skips_fresh_alias_before_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            (Path(config["paths"]["fresh_keys_path"]).parent / "default" / "fresh_keys.json").write_text(
                json.dumps(["LinkedIn_4373017775"]),
                encoding="utf-8",
            )

            result = prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")

            self.assertEqual(result["status"], "skipped")
            self.assertEqual(result["decision"], "freshness_skip")
            self.assertFalse(any(Path(config["paths"]["jds_dir"]).glob("*.json")))

    def test_prepare_persist_result_requires_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            payload = make_payload(raw_description_source="", raw_description_capture_notes="")

            result = prepare_persist_result(config, "2026-04-02", payload, mode="manual")

            self.assertEqual(result["status"], "error")
            self.assertIn("raw_description_source is required.", result["errors"])
            self.assertIn("raw_description_capture_notes is required.", result["errors"])

    def test_prepare_persist_result_can_overwrite_exact_retry_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            first = prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")
            record_path = Path(first["record_path"])

            updated_payload = make_payload(
                raw_description="Updated\n" + ("Own complex platform strategy. " * 90),
                raw_description_capture_notes="retry_capture; show_more_clicked",
            )
            result = prepare_persist_result(
                config,
                "2026-04-02",
                updated_payload,
                mode="scheduled",
                packet_id="retry-linkedin-test",
                source_path=str(record_path),
                allow_retry_overwrite=True,
            )

            self.assertEqual(result["status"], "written")
            self.assertEqual(Path(result["record_path"]), record_path)
            stored = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertEqual(stored["job_details"]["raw_description_capture_notes"], "retry_capture; show_more_clicked")
            self.assertTrue(stored["job_details"]["raw_description"].startswith("Updated\n"))

    def test_finalize_curator_run_updates_sidecar_and_pipeline_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            prepare_persist_result(config, "2026-04-02", make_payload(), mode="scheduled", packet_id="linkedin-test")

            result = finalize_curator_run(config, "2026-04-02", status="completed")

            sidecar = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(sidecar["status"], "completed")
            pipeline_manifest = json.loads((Path(config["paths"]["manifests_dir"]) / "default" / "2026-04-02_pipeline_manifest.json").read_text(encoding="utf-8"))
            self.assertIn("curator", pipeline_manifest["stages"])


if __name__ == "__main__":
    unittest.main()
