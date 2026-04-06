#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="${REPO_ROOT}/.venv-curator/bin/python"

if [[ ! -x "${VENV_PYTHON}" ]]; then
  echo "Missing ${VENV_PYTHON}."
  echo "Create the Curator test/runtime environment first, for example:"
  echo "  bash scripts/bootstrap_curator_runtime.sh"
  exit 1
fi

cd "${REPO_ROOT}"
exec "${VENV_PYTHON}" -m pytest "$@"
