import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from career_agent.config import load_config
from career_agent.diversity_loop_versions import (
    EXPECTED_PROFILE_COUNTS,
    VERSION_ORDER,
    get_version,
    list_versions,
    shared_company_slug_count,
    validate_registry,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class HarnessAndAgentWorkflowTest(unittest.TestCase):
    def _write_proxy_python(self, directory: Path) -> Path:
        proxy_path = directory / "proxy_python.py"
        proxy_path.write_text(
            "\n".join(
                [
                    "#!/usr/bin/env python3",
                    "import json",
                    "import os",
                    "import subprocess",
                    "import sys",
                    "import time",
                    "",
                    'args = sys.argv[1:]',
                    'if args and args[0] in {"-", "-c"}:',
                    "    raise SystemExit(subprocess.call([sys.executable, *args]))",
                    'if args[:2] == ["-m", "career_agent.diversity_loop_versions"]:',
                    "    raise SystemExit(subprocess.call([sys.executable, *args]))",
                    'log_path = os.environ.get("DIVERSITY_LOOP_PROXY_LOG")',
                    "if log_path:",
                    '    with open(log_path, "a", encoding="utf-8") as handle:',
                    '        handle.write(json.dumps({"args": args}) + "\\n")',
                    'if args[:3] == ["-m", "career_agent.cli", "curate-local"]:',
                    '    stall_url = os.environ.get("DIVERSITY_LOOP_PROXY_STALL_URL", "")',
                    '    post_bootstrap_stall_url = os.environ.get("DIVERSITY_LOOP_PROXY_POST_BOOTSTRAP_STALL_URL", "")',
                    '    url = ""',
                    '    profile = ""',
                    '    run_date = ""',
                    '    run_id = ""',
                    '    config_path = ""',
                    '    if "--url" in args:',
                    '        url = args[args.index("--url") + 1]',
                    '    if "--profile" in args:',
                    '        profile = args[args.index("--profile") + 1]',
                    '    if "--date" in args:',
                    '        run_date = args[args.index("--date") + 1]',
                    '    if "--run-id" in args:',
                    '        run_id = args[args.index("--run-id") + 1]',
                    '    if "--config" in args:',
                    '        config_path = args[args.index("--config") + 1]',
                    '    if stall_url and url == stall_url:',
                    '        time.sleep(float(os.environ.get("DIVERSITY_LOOP_PROXY_STALL_SECONDS", "5")))',
                    '    if post_bootstrap_stall_url and url == post_bootstrap_stall_url:',
                    '        bootstrap_helper = """import json, sys\nfrom pathlib import Path\nfrom career_agent.config import load_config\nfrom career_agent.curator_persistence import curator_profile_run_summary_path, curator_text_log_path\nfrom career_agent.profiles import activate_profile, resolve_profile_output_dir\nrepo_root = Path(sys.argv[1])\nprofile = sys.argv[2]\nrun_date = sys.argv[3]\nrun_id = sys.argv[4]\nurl = sys.argv[5]\nconfig_path = sys.argv[6] or None\nconfig = load_config(repo_root, config_path)\nif profile and profile != str(config.get(\'profiles\', {}).get(\'default_profile\') or \'\'):\n    activate_profile(config, profile)\nlogs_dir = resolve_profile_output_dir(config, \'logs_dir\')\nlog_path = curator_text_log_path(logs_dir, run_date, run_id)\nlog_path.parent.mkdir(parents=True, exist_ok=True)\nwith log_path.open(\'a\', encoding=\'utf-8\') as handle:\n    handle.write(\'[2026-04-05T00:00:00Z] [INFO] [CURATOR_PROGRESS] packet=proxy type=career_page packet_bootstrap_started target=\' + url + \'\\\\n\')\nsummary_path = curator_profile_run_summary_path(logs_dir, run_date, run_id)\nsummary_path.write_text(json.dumps({\'schema_version\': \'1.0\', \'run_date\': run_date, \'curator_run_id\': run_id, \'packet_count\': 1, \'processed_packets\': 1, \'captures_attempted\': 0, \'validated_captures\': 0, \'records_written\': 0, \'skipped\': 0, \'duplicate_skips\': 0, \'duplicates_skipped_pre_detail\': 0, \'blocked\': 1, \'completed_with_records_packets\': 0, \'completed_no_new_records_packets\': 0, \'duplicate_only_packets\': 0, \'blocked_runtime_or_logic_packets\': 1, \'packets\': [{\'packet_id\': \'proxy\', \'packet_type\': \'career_page\', \'target_url\': url, \'status\': \'blocked\', \'blocked_reason\': \'browser_runtime_exhausted\', \'captures_attempted\': 0, \'validated_captures\': 0, \'records_written\': 0, \'skipped\': 0, \'duplicate_skips\': 0, \'duplicates_skipped_pre_detail\': 0, \'result_class\': \'blocked_runtime_or_logic\'}]}, indent=2), encoding=\'utf-8\')"""',
                    '        subprocess.check_call([sys.executable, "-c", bootstrap_helper, os.getcwd(), profile, run_date, run_id, url, config_path])',
                    '        time.sleep(float(os.environ.get("DIVERSITY_LOOP_PROXY_POST_BOOTSTRAP_STALL_SECONDS", "5")))',
                    '    raise SystemExit(0)',
                    'if args[:3] == ["-m", "career_agent.cli", "evaluate-curator-run-health"]:',
                    '    fail_version = os.environ.get("DIVERSITY_LOOP_PROXY_FAIL_EVALUATE_VERSION", "")',
                    '    version = ""',
                    '    if "--version" in args:',
                    '        version = args[args.index("--version") + 1]',
                    '    if fail_version and version == fail_version:',
                    '        print(json.dumps({"healthy": False, "verdict": "UNHEALTHY", "primary_reason": "match_profile_zero_productive"}))',
                    '        raise SystemExit(1)',
                    '    print(json.dumps({"healthy": True, "verdict": "HEALTHY", "primary_reason": "healthy"}))',
                    '    raise SystemExit(0)',
                    "raise SystemExit(0)",
                ]
            ),
            encoding="utf-8",
        )
        proxy_path.chmod(0o755)
        return proxy_path

    def _write_proxy_git(self, directory: Path, heads: list[str]) -> Path:
        proxy_path = directory / "proxy_git.py"
        proxy_path.write_text(
            "\n".join(
                [
                    "#!/usr/bin/env python3",
                    "import json",
                    "import os",
                    "import sys",
                    "from pathlib import Path",
                    "",
                    "state_path = Path(os.environ['DIVERSITY_LOOP_GIT_STATE'])",
                    f"heads = {json.dumps(heads)}",
                    "count = 0",
                    "if state_path.exists():",
                    "    count = int(state_path.read_text(encoding='utf-8') or '0')",
                    "index = count if count < len(heads) else len(heads) - 1",
                    "state_path.write_text(str(count + 1), encoding='utf-8')",
                    "if sys.argv[-2:] == ['rev-parse', 'HEAD'] or sys.argv[-1:] == ['HEAD']:",
                    "    print(heads[index])",
                    "    raise SystemExit(0)",
                    "raise SystemExit(1)",
                ]
            ),
            encoding="utf-8",
        )
        proxy_path.chmod(0o755)
        return proxy_path

    def test_run_test_suite_script_forwards_pytest_args(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_test_suite.sh"

        result = subprocess.run(
            [str(script_path), "tests/test_contracts.py", "-q"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("1 passed", result.stdout)

    def test_diversity_loop_registry_preserves_version_contracts(self) -> None:
        self.assertEqual(validate_registry(), [])
        self.assertEqual(list(VERSION_ORDER), ["balanced_v1", "fit_focus_v1", "negative_focus_v1"])

        balanced = get_version("balanced_v1")
        fit_focus = get_version("fit_focus_v1")
        negative = get_version("negative_focus_v1")

        for version in list_versions():
            self.assertEqual(version.packet_count, 8)
            profile_counts = {}
            for spec in version.specs:
                profile_counts[spec.profile] = profile_counts.get(spec.profile, 0) + 1
            self.assertEqual(profile_counts, EXPECTED_PROFILE_COUNTS)

        balanced_urls = {spec.company_slug: spec.url for spec in balanced.specs}
        self.assertEqual(balanced_urls["veeva"], "https://careers.veeva.com/")
        self.assertLessEqual(shared_company_slug_count(balanced, fit_focus), 5)
        self.assertLessEqual(shared_company_slug_count(balanced, negative), 5)
        self.assertLessEqual(shared_company_slug_count(fit_focus, negative), 5)

    def test_diversity_loop_script_lists_versions(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"
        env = os.environ.copy()
        env["CURATOR_PYTHON"] = sys.executable

        result = subprocess.run(
            [str(script_path), "--list-versions"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("balanced_v1\t8\t", result.stdout)
        self.assertIn("fit_focus_v1\t8\t", result.stdout)
        self.assertIn("negative_focus_v1\t8\t", result.stdout)

    def test_diversity_loop_script_runs_selected_version_with_repeatable_run_id(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            proxy_python = self._write_proxy_python(temp_path)
            log_path = temp_path / "proxy_log.jsonl"
            env = os.environ.copy()
            env["CURATOR_PYTHON"] = str(proxy_python)
            env["DIVERSITY_LOOP_PROXY_LOG"] = str(log_path)
            git_state_path = temp_path / "git_state.txt"
            proxy_git = self._write_proxy_git(temp_path, ["abc123"])
            env["CURATOR_GIT_BIN"] = str(proxy_git)
            env["DIVERSITY_LOOP_GIT_STATE"] = str(git_state_path)

            result = subprocess.run(
                [
                    str(script_path),
                    "--version",
                    "balanced_v1",
                    "--date",
                    "2026-04-05",
                    "--run-id",
                    "repeatable-root",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            log_entries = [
                json.loads(line)["args"]
                for line in log_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            curate_calls = [args for args in log_entries if args[:3] == ["-m", "career_agent.cli", "curate-local"]]
            summarize_calls = [
                args for args in log_entries if args[:3] == ["-m", "career_agent.cli", "summarize-curator-run"]
            ]
            evaluate_calls = [
                args for args in log_entries if args[:3] == ["-m", "career_agent.cli", "evaluate-curator-run-health"]
            ]

            self.assertEqual(len(curate_calls), 8)
            self.assertEqual(len(summarize_calls), 1)
            self.assertEqual(len(evaluate_calls), 1)
            self.assertTrue(all("repeatable-root" in args for args in curate_calls))
            self.assertTrue(all("repeatable-root" in args for args in summarize_calls))
            self.assertTrue(all("repeatable-root" in args for args in evaluate_calls))
            self.assertTrue(any("https://careers.veeva.com/" in args for args in curate_calls))
            self.assertFalse(any("https://jobs.lever.co/veeva" in args for args in curate_calls))
            self.assertIn("Using git head: abc123", result.stdout)
            self.assertIn("HEALTHY version=balanced_v1 run_id=repeatable-root reason=healthy", result.stdout)

    def test_diversity_loop_script_all_versions_derives_per_version_run_ids(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            proxy_python = self._write_proxy_python(temp_path)
            log_path = temp_path / "proxy_log.jsonl"
            env = os.environ.copy()
            env["CURATOR_PYTHON"] = str(proxy_python)
            env["DIVERSITY_LOOP_PROXY_LOG"] = str(log_path)
            git_state_path = temp_path / "git_state.txt"
            proxy_git = self._write_proxy_git(temp_path, ["aaa111"])
            env["CURATOR_GIT_BIN"] = str(proxy_git)
            env["DIVERSITY_LOOP_GIT_STATE"] = str(git_state_path)

            result = subprocess.run(
                [
                    str(script_path),
                    "--all-versions",
                    "--date",
                    "2026-04-05",
                    "--run-id",
                    "root-seed",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            log_entries = [
                json.loads(line)["args"]
                for line in log_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            summarize_calls = [
                args for args in log_entries if args[:3] == ["-m", "career_agent.cli", "summarize-curator-run"]
            ]
            evaluate_calls = [
                args for args in log_entries if args[:3] == ["-m", "career_agent.cli", "evaluate-curator-run-health"]
            ]

            self.assertEqual(len(summarize_calls), 3)
            self.assertEqual(len(evaluate_calls), 3)
            summarize_run_ids = {args[args.index("--run-id") + 1] for args in summarize_calls}
            evaluate_run_ids = {args[args.index("--run-id") + 1] for args in evaluate_calls}
            self.assertEqual(
                summarize_run_ids,
                {
                    "root-seed--balanced_v1",
                    "root-seed--fit_focus_v1",
                    "root-seed--negative_focus_v1",
                },
            )
            self.assertEqual(evaluate_run_ids, summarize_run_ids)
            self.assertIn("balanced_v1 run_id=root-seed--balanced_v1 packets=8", result.stdout)
            self.assertIn("fit_focus_v1 run_id=root-seed--fit_focus_v1 packets=8", result.stdout)
            self.assertIn("negative_focus_v1 run_id=root-seed--negative_focus_v1 packets=8", result.stdout)
            self.assertIn("Using git head: aaa111", result.stdout)

    def test_diversity_loop_script_warns_when_git_head_changes_mid_run(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            proxy_python = self._write_proxy_python(temp_path)
            log_path = temp_path / "proxy_log.jsonl"
            git_state_path = temp_path / "git_state.txt"
            proxy_git = self._write_proxy_git(temp_path, ["aaa111", "aaa111", "bbb222", "bbb222"])
            env = os.environ.copy()
            env["CURATOR_PYTHON"] = str(proxy_python)
            env["DIVERSITY_LOOP_PROXY_LOG"] = str(log_path)
            env["CURATOR_GIT_BIN"] = str(proxy_git)
            env["DIVERSITY_LOOP_GIT_STATE"] = str(git_state_path)

            result = subprocess.run(
                [
                    str(script_path),
                    "--version",
                    "balanced_v1",
                    "--date",
                    "2026-04-05",
                    "--run-id",
                    "repeatable-root",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertIn("WARNING: git HEAD changed during diversity loop", result.stdout)

    def test_diversity_loop_script_fails_when_any_version_is_unhealthy(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            proxy_python = self._write_proxy_python(temp_path)
            log_path = temp_path / "proxy_log.jsonl"
            env = os.environ.copy()
            env["CURATOR_PYTHON"] = str(proxy_python)
            env["DIVERSITY_LOOP_PROXY_LOG"] = str(log_path)
            env["DIVERSITY_LOOP_PROXY_FAIL_EVALUATE_VERSION"] = "fit_focus_v1"
            git_state_path = temp_path / "git_state.txt"
            proxy_git = self._write_proxy_git(temp_path, ["aaa111"])
            env["CURATOR_GIT_BIN"] = str(proxy_git)
            env["DIVERSITY_LOOP_GIT_STATE"] = str(git_state_path)

            result = subprocess.run(
                [
                    str(script_path),
                    "--all-versions",
                    "--date",
                    "2026-04-05",
                    "--run-id",
                    "root-seed",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("UNHEALTHY version=fit_focus_v1 run_id=root-seed--fit_focus_v1 reason=match_profile_zero_productive", result.stdout)

    def test_diversity_loop_script_records_startup_timeout_and_continues(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"
        stalled_url = "https://careers.veeva.com/"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            proxy_python = self._write_proxy_python(temp_path)
            log_path = temp_path / "proxy_log.jsonl"
            env = os.environ.copy()
            env["CURATOR_PYTHON"] = str(proxy_python)
            env["DIVERSITY_LOOP_PROXY_LOG"] = str(log_path)
            env["DIVERSITY_LOOP_PROXY_STALL_URL"] = stalled_url
            env["DIVERSITY_LOOP_PROXY_STALL_SECONDS"] = "3"
            env["CURATOR_STARTUP_TIMEOUT_SECONDS"] = "1"
            env["CURATOR_STARTUP_POLL_INTERVAL_SECONDS"] = "1"
            git_state_path = temp_path / "git_state.txt"
            proxy_git = self._write_proxy_git(temp_path, ["abc123"])
            env["CURATOR_GIT_BIN"] = str(proxy_git)
            env["DIVERSITY_LOOP_GIT_STATE"] = str(git_state_path)

            config = load_config(REPO_ROOT)
            config["paths"]["data_dir"] = str(temp_path / "data")
            config["paths"]["raw_dir"] = str(temp_path / "data" / "raw")
            config["paths"]["jds_dir"] = str(temp_path / "data" / "raw" / "jds")
            config["paths"]["filtered_dir"] = str(temp_path / "data" / "filtered")
            config["paths"]["reports_dir"] = str(temp_path / "data" / "reports")
            config["paths"]["staging_dir"] = str(temp_path / "data" / "staging")
            config["paths"]["contracts_dir"] = str(temp_path / "data" / "contracts")
            config["paths"]["quarantine_dir"] = str(temp_path / "data" / "quarantine")
            config["paths"]["manifests_dir"] = str(temp_path / "data" / "manifests")
            config["paths"]["logs_dir"] = str(temp_path / "logs")
            config["paths"]["context_dir"] = str(temp_path / "Context")
            config["paths"]["processed_ids_path"] = str(temp_path / "data" / "processed_ids.json")
            config["paths"]["fresh_keys_path"] = str(temp_path / "data" / "fresh_keys.json")
            config["paths"]["ats_hint_cache_path"] = str(temp_path / "data" / "staging" / "ats_hint_cache.json")
            config_path = temp_path / "test-config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")

            result = subprocess.run(
                [
                    str(script_path),
                    "--version",
                    "balanced_v1",
                    "--date",
                    "2026-04-05",
                    "--run-id",
                    "timeout-root",
                    "--config",
                    str(config_path),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            log_entries = [
                json.loads(line)["args"]
                for line in log_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            curate_calls = [args for args in log_entries if args[:3] == ["-m", "career_agent.cli", "curate-local"]]
            self.assertEqual(len(curate_calls), 8)
            self.assertTrue(any(stalled_url in args for args in curate_calls))
            self.assertIn("curator_startup_timeout_before_first_packet", result.stdout)

            summary_path = temp_path / "logs" / "example" / "2026-04-05_timeout-root_curator_run_summary.json"
            self.assertTrue(summary_path.exists())
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            timeout_packets = [
                packet
                for packet in summary["packets"]
                if packet.get("blocked_reason") == "curator_startup_timeout_before_first_packet"
            ]
            self.assertEqual(len(timeout_packets), 1)
            self.assertEqual(timeout_packets[0]["target_url"], stalled_url)
            self.assertEqual(timeout_packets[0]["result_class"], "blocked_runtime_or_logic")

    def test_diversity_loop_script_records_post_bootstrap_timeout_without_overwriting_packet(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"
        stalled_url = "https://careers.veeva.com/"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            proxy_python = self._write_proxy_python(temp_path)
            log_path = temp_path / "proxy_log.jsonl"
            env = os.environ.copy()
            env["CURATOR_PYTHON"] = str(proxy_python)
            env["DIVERSITY_LOOP_PROXY_LOG"] = str(log_path)
            env["DIVERSITY_LOOP_PROXY_POST_BOOTSTRAP_STALL_URL"] = stalled_url
            env["DIVERSITY_LOOP_PROXY_POST_BOOTSTRAP_STALL_SECONDS"] = "3"
            env["CURATOR_TARGET_TIMEOUT_SECONDS"] = "1"
            env["CURATOR_TARGET_POLL_INTERVAL_SECONDS"] = "1"
            env["CURATOR_POST_SUMMARY_GRACE_SECONDS"] = "1"
            git_state_path = temp_path / "git_state.txt"
            proxy_git = self._write_proxy_git(temp_path, ["abc123"])
            env["CURATOR_GIT_BIN"] = str(proxy_git)
            env["DIVERSITY_LOOP_GIT_STATE"] = str(git_state_path)

            config = load_config(REPO_ROOT)
            config["paths"]["data_dir"] = str(temp_path / "data")
            config["paths"]["raw_dir"] = str(temp_path / "data" / "raw")
            config["paths"]["jds_dir"] = str(temp_path / "data" / "raw" / "jds")
            config["paths"]["filtered_dir"] = str(temp_path / "data" / "filtered")
            config["paths"]["reports_dir"] = str(temp_path / "data" / "reports")
            config["paths"]["staging_dir"] = str(temp_path / "data" / "staging")
            config["paths"]["contracts_dir"] = str(temp_path / "data" / "contracts")
            config["paths"]["quarantine_dir"] = str(temp_path / "data" / "quarantine")
            config["paths"]["manifests_dir"] = str(temp_path / "data" / "manifests")
            config["paths"]["logs_dir"] = str(temp_path / "logs")
            config["paths"]["context_dir"] = str(temp_path / "Context")
            config["paths"]["processed_ids_path"] = str(temp_path / "data" / "processed_ids.json")
            config["paths"]["fresh_keys_path"] = str(temp_path / "data" / "fresh_keys.json")
            config["paths"]["ats_hint_cache_path"] = str(temp_path / "data" / "staging" / "ats_hint_cache.json")
            config_path = temp_path / "test-config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")

            result = subprocess.run(
                [
                    str(script_path),
                    "--version",
                    "balanced_v1",
                    "--date",
                    "2026-04-05",
                    "--run-id",
                    "post-bootstrap-timeout-root",
                    "--config",
                    str(config_path),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )

            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertIn("curator_target_timeout_after_bootstrap", result.stdout)
            self.assertIn("preserve_existing_packet=true", result.stdout)

            summary_path = temp_path / "logs" / "example" / "2026-04-05_post-bootstrap-timeout-root_curator_run_summary.json"
            self.assertTrue(summary_path.exists())
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["wrapper_target_timeouts_after_bootstrap"], 1)
            veeva_packet = next(
                packet for packet in summary["packets"] if packet.get("target_url") == stalled_url
            )
            self.assertEqual(veeva_packet["blocked_reason"], "browser_runtime_exhausted")
            self.assertTrue(veeva_packet["wrapper_timeout_after_bootstrap"])
            self.assertEqual(
                veeva_packet["wrapper_timeout_after_bootstrap_reason"],
                "curator_target_timeout_after_bootstrap",
            )

    def test_diversity_loop_script_rejects_mutually_exclusive_flags(self) -> None:
        script_path = REPO_ROOT / "scripts" / "run_curator_profile_diversity_loop.sh"
        env = os.environ.copy()
        env["CURATOR_PYTHON"] = sys.executable

        result = subprocess.run(
            [str(script_path), "--version", "fit_focus_v1", "--all-versions"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--version and --all-versions cannot be used together.", result.stdout)

    def test_root_agents_instructions_cover_harness_docs_and_telemetry_expectations(self) -> None:
        agents_path = REPO_ROOT / "AGENTS.md"
        text = agents_path.read_text(encoding="utf-8")

        self.assertIn(".venv-curator", text)
        self.assertIn("scripts/run_test_suite.sh", text)
        self.assertIn("scripts/run_curator_profile_diversity_loop.sh", text)
        self.assertIn("balanced_v1", text)
        self.assertIn("versioned", text.casefold())
        self.assertIn("immutable", text.casefold())
        self.assertIn("do not commit output", text.casefold())
        self.assertIn("PRD", text)
        self.assertIn("HLD", text)
        self.assertIn("diagram", text.casefold())
        self.assertIn("telemetry", text.casefold())
        self.assertIn("logging", text.casefold())


if __name__ == "__main__":
    unittest.main()
