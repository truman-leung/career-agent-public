#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PATH="${REPO_ROOT}/.venv-curator"

choose_python() {
  for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
    if ! command -v "${candidate}" >/dev/null 2>&1; then
      continue
    fi
    if "${candidate}" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 10) else 1)'; then
      echo "${candidate}"
      return 0
    fi
  done
  return 1
}

PYTHON_BIN="$(choose_python || true)"
if [[ -z "${PYTHON_BIN}" ]]; then
  echo "A Python 3.10+ interpreter is required for the MCP-backed Curator runtime."
  exit 1
fi

"${PYTHON_BIN}" -m venv "${VENV_PATH}"
"${VENV_PATH}/bin/pip" install --upgrade pip
"${VENV_PATH}/bin/pip" install requests pydantic httpx mcp playwright

echo "Curator runtime ready at ${VENV_PATH}"
echo
echo "Recommended checks:"
echo "  ${VENV_PATH}/bin/python -m career_agent.cli check-curator-runtime"
echo "  ${REPO_ROOT}/scripts/run_test_suite.sh -q"
echo
echo "Example benchmark command:"
echo "  ${VENV_PATH}/bin/python -m career_agent.cli benchmark-curator-search-steps --date YYYY-MM-DD --target 'linkedin_search=...' --target 'indeed_search=...'"
