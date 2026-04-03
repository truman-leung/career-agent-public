import json
import tempfile
import unittest
from pathlib import Path

from career_agent.config import load_config
from career_agent.curator_context import build_curator_context, curator_context_path, write_curator_context
from career_agent.profiles import activate_profile


REPO_ROOT = Path(__file__).resolve().parent.parent


class CuratorContextTest(unittest.TestCase):
    def _config(self, temp_root: Path) -> dict:
        config = load_config(REPO_ROOT)
        config["paths"]["staging_dir"] = str(temp_root / "data" / "staging")
        config["paths"]["processed_ids_path"] = str(temp_root / "data" / "processed_ids.json")
        config["paths"]["fresh_keys_path"] = str(temp_root / "data" / "fresh_keys.json")
        (temp_root / "data").mkdir(parents=True, exist_ok=True)
        (temp_root / "data" / "processed_ids.json").write_text("{}", encoding="utf-8")
        (temp_root / "data" / "fresh_keys.json").write_text("[]", encoding="utf-8")
        return config

    def test_manual_context_builds_single_packet(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config = self._config(Path(temp_dir))
            payload = build_curator_context(
                config,
                "2026-04-02",
                mode="manual",
                sources="all",
                timeframe="day",
                url="https://www.linkedin.com/jobs/view/4373017775/",
                priority=True,
                tiers=None,
            )
            self.assertEqual(payload["batch_type"], "curator_run_context_v1")
            self.assertEqual(len(payload["source_packets"]), 1)
            self.assertEqual(payload["source_packets"][0]["packet_type"], "manual_url")
            self.assertEqual(payload["run"]["profile_slug"], "default")

    def test_scheduled_context_writes_packet_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            payload = build_curator_context(
                config,
                "2026-04-02",
                mode="scheduled",
                sources="career-pages",
                timeframe="day",
                url=None,
                priority=False,
                tiers=["1A"],
            )
            path = write_curator_context(curator_context_path(Path(config["paths"]["staging_dir"]), "2026-04-02"), payload)
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertGreater(len(stored["source_packets"]), 0)
            self.assertTrue(all(packet["packet_type"] == "career_page" for packet in stored["source_packets"]))
            self.assertEqual(stored["run"]["profile_display_name"], "Default Candidate")

    def test_profile_scoped_context_includes_isolation_rules(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = self._config(temp_root)
            activate_profile(config, "example")
            payload = build_curator_context(
                config,
                "2026-04-03",
                mode="scheduled",
                sources="linkedin",
                timeframe="week",
                url=None,
                priority=False,
                tiers=None,
            )

            self.assertEqual(payload["run"]["profile_slug"], "example")
            self.assertIn("profile_scope", payload)
            self.assertIn("/Context", " ".join(payload["profile_scope"]["forbidden_read_paths"]))
            self.assertTrue(
                any(path.endswith("/data/staging/example/2026-04-03_curator_context.json") for path in payload["profile_scope"]["allowed_read_paths"])
            )
            self.assertTrue(payload["instructions"]["profile_isolation"])


if __name__ == "__main__":
    unittest.main()
