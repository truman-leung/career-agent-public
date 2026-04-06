import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.repo_hygiene import tracked_path_violations


class RepoHygieneTest(unittest.TestCase):
    def _init_repo(self, root: Path) -> None:
        subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)

    def test_tracked_path_violations_detects_virtualenv_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self._init_repo(root)
            target = root / "venv" / "bin" / "python"
            target.parent.mkdir(parents=True)
            target.write_text("python", encoding="utf-8")
            subprocess.run(["git", "add", "venv/bin/python"], cwd=root, check=True, capture_output=True)

            violations = tracked_path_violations(root)

            self.assertEqual(violations, ["venv/bin/python"])

    def test_tracked_path_violations_ignores_regular_project_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self._init_repo(root)
            target = root / "career_agent" / "local_curator.py"
            target.parent.mkdir(parents=True)
            target.write_text("print('ok')\n", encoding="utf-8")
            subprocess.run(["git", "add", "career_agent/local_curator.py"], cwd=root, check=True, capture_output=True)

            violations = tracked_path_violations(root)

            self.assertEqual(violations, [])

    def test_tracked_path_violations_detects_runtime_artifacts_under_data_and_logs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self._init_repo(root)
            data_target = root / "data" / "raw" / "2026-04-02_job_listings.json"
            logs_target = root / "logs" / "2026-04-02_curator_run.log"
            data_target.parent.mkdir(parents=True)
            logs_target.parent.mkdir(parents=True)
            data_target.write_text("{}", encoding="utf-8")
            logs_target.write_text("log", encoding="utf-8")
            subprocess.run(
                ["git", "add", "data/raw/2026-04-02_job_listings.json", "logs/2026-04-02_curator_run.log"],
                cwd=root,
                check=True,
                capture_output=True,
            )

            violations = tracked_path_violations(root)

            self.assertEqual(
                violations,
                ["data/raw/2026-04-02_job_listings.json", "logs/2026-04-02_curator_run.log"],
            )

    def test_tracked_path_violations_allows_root_runtime_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self._init_repo(root)
            data_keep = root / "data" / ".gitkeep"
            logs_keep = root / "logs" / ".gitkeep"
            data_keep.parent.mkdir(parents=True)
            logs_keep.parent.mkdir(parents=True)
            data_keep.write_text("", encoding="utf-8")
            logs_keep.write_text("", encoding="utf-8")
            subprocess.run(["git", "add", "data/.gitkeep", "logs/.gitkeep"], cwd=root, check=True, capture_output=True)

            violations = tracked_path_violations(root)

            self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
