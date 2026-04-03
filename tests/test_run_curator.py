import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import run_curator


REPO_ROOT = Path(__file__).resolve().parent.parent


class RunCuratorValidationTest(unittest.TestCase):
    def _write_file(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _build_profile_aware_workspace(self, root: Path) -> None:
        for rel in [
            "Profiles",
            "data/raw",
            "data/raw/jds",
            "data/filtered",
            "data/staging",
            "data/contracts",
            "data/manifests",
            "data/reports",
            "logs",
            "data/default",
        ]:
            (root / rel).mkdir(parents=True, exist_ok=True)

        self._write_file(
            root / "career-agent.yaml",
            "\n".join(
                [
                    "paths:",
                    "  data_dir: data",
                    "  raw_dir: data/raw",
                    "  jds_dir: data/raw/jds",
                    "  processed_ids_path: data/processed_ids.json",
                    "  fresh_keys_path: data/fresh_keys.json",
                    "  filtered_dir: data/filtered",
                    "  reports_dir: data/reports",
                    "  staging_dir: data/staging",
                    "  contracts_dir: data/contracts",
                    "  quarantine_dir: data/quarantine",
                    "  manifests_dir: data/manifests",
                    "  logs_dir: logs",
                    "  context_dir: Context",
                    "  profiles_dir: Profiles",
                    "  strategy_dir: Strategy Agent",
                    "profiles:",
                    "  default_profile: default",
                ]
            )
            + "\n",
        )
        self._write_file(root / "Profiles/default/profile.json", '{"slug":"default","display_name":"Truman","is_template":false}\n')
        self._write_file(
            root / "Profiles/default/career_logic.md",
            "\n".join(
                [
                    "# Career Logic",
                    "",
                    "## 5.2 Company-to-Tier Mapping",
                    "",
                    "**Tier 1A - Example:**",
                    "",
                    "| Company | Career Page URL | ATS Platform | Notes |",
                    "|---|---|---|---|",
                    "| Example Co | `https://example.com` | Greenhouse | Example |",
                ]
            )
            + "\n",
        )
        self._write_file(root / "Profiles/default/master_career_database.md", "# DEFAULT\n")
        self._write_file(root / "Profiles/default/strategist_config.json", "{}\n")
        self._write_file(
            root / "Curator Agent/curator_instructions.md",
            "\n".join(
                [
                    '# Curator Instructions',
                    '',
                    '"curator_version": "1.4"',
                    '',
                    'Hard Rules',
                    '1. Use prepare-curator-run',
                    '',
                    'prepare-curator-run',
                    'curator-precheck',
                    'persist-curated-job',
                    'finalize-curator-run',
                ]
            )
            + "\n",
        )
        self._write_file(
            root / ".agent/workflows/run-curator.md",
            "\n".join(
                [
                    "# Run Curator",
                    "prepare-curator-run",
                    "curator-precheck",
                    "persist-curated-job",
                    "finalize-curator-run",
                ]
            )
            + "\n",
        )
        self._write_file(root / ".agent/workflows/recurate-quarantine.md", "# Retry\n")
        self._write_file(root / "data/default/processed_ids.json", "{}\n")
        self._write_file(root / "data/default/fresh_keys.json", "[]\n")

    def test_profile_aware_environment_passes_without_legacy_root_registry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            self._build_profile_aware_workspace(temp_root)
            original_root = run_curator.PROJECT_ROOT
            run_curator.PROJECT_ROOT = temp_root
            try:
                output = io.StringIO()
                with redirect_stdout(output):
                    rc = run_curator.main()
            finally:
                run_curator.PROJECT_ROOT = original_root

            self.assertEqual(rc, 0)
            rendered = output.getvalue()
            self.assertIn("ENVIRONMENT READY", rendered)
            self.assertIn("profile-scoped", rendered)
            self.assertNotIn("Context/career_logic.md", rendered)

    def test_missing_default_profile_bundle_fails_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            self._build_profile_aware_workspace(temp_root)
            (temp_root / "Profiles/default/career_logic.md").unlink()
            original_root = run_curator.PROJECT_ROOT
            run_curator.PROJECT_ROOT = temp_root
            try:
                output = io.StringIO()
                with redirect_stdout(output):
                    rc = run_curator.main()
            finally:
                run_curator.PROJECT_ROOT = original_root

            self.assertEqual(rc, 1)
            self.assertIn("Default Profile Career Logic", output.getvalue())


if __name__ == "__main__":
    unittest.main()
