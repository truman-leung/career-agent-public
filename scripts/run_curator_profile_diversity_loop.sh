#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${CURATOR_PYTHON:-${REPO_ROOT}/.venv-curator/bin/python}"
GIT_BIN="${CURATOR_GIT_BIN:-git}"
RUN_DATE="$(date +%F)"
RUN_ID="$(uuidgen | tr '[:upper:]' '[:lower:]')"
SELECTED_VERSION="balanced_v1"
VERSION_EXPLICIT=0
RUN_ALL_VERSIONS=0
LIST_VERSIONS=0
CURATOR_STARTUP_TIMEOUT_SECONDS="${CURATOR_STARTUP_TIMEOUT_SECONDS:-90}"
CURATOR_STARTUP_POLL_INTERVAL_SECONDS="${CURATOR_STARTUP_POLL_INTERVAL_SECONDS:-1}"
CURATOR_TARGET_TIMEOUT_SECONDS="${CURATOR_TARGET_TIMEOUT_SECONDS:-1200}"
CURATOR_TARGET_POLL_INTERVAL_SECONDS="${CURATOR_TARGET_POLL_INTERVAL_SECONDS:-2}"
CURATOR_POST_SUMMARY_GRACE_SECONDS="${CURATOR_POST_SUMMARY_GRACE_SECONDS:-20}"
CURATOR_TTY_CAT_ANIMATION="${CURATOR_TTY_CAT_ANIMATION:-auto}"
EXTRA_ARGS=()

CAT_UI_ENABLED=0
CAT_UI_FINALIZED=0
CAT_UI_RENDERED_LINES=0
CAT_UI_FRAME_INDEX=0
CAT_UI_MODE="sleeping"
CAT_UI_TERMINATION_RESULT="termination result: tests running"
CAT_UI_HEALTH_RESULT="health/result: starting diversity loop"
CAT_UI_CURRENT_LOG_PATH=""
CAT_UI_CURRENT_LOG_LINE_COUNT=0
CAT_UI_STATUS_MESSAGES=()
CAT_UI_STATUS_STATES=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --date)
      RUN_DATE="$2"
      shift 2
      ;;
    --run-id)
      RUN_ID="$2"
      shift 2
      ;;
    --version)
      SELECTED_VERSION="$2"
      VERSION_EXPLICIT=1
      shift 2
      ;;
    --all-versions)
      RUN_ALL_VERSIONS=1
      shift
      ;;
    --list-versions)
      LIST_VERSIONS=1
      shift
      ;;
    *)
      EXTRA_ARGS+=("$1")
      shift
      ;;
  esac
done

cat_ui_supported() {
  [[ "${CURATOR_TTY_CAT_ANIMATION}" != "0" ]] || return 1
  [[ -t 1 ]] || return 1
  [[ "${TERM:-}" != "dumb" ]] || return 1
  return 0
}

cat_ui_render_cat() {
  local z_pulse=""
  case $(( CAT_UI_FRAME_INDEX % 5 )) in
    0) z_pulse="Zzzzz" ;;
    1) z_pulse="zZzzz" ;;
    2) z_pulse="zzZzz" ;;
    3) z_pulse="zzzZz" ;;
    *) z_pulse="zzzzZ" ;;
  esac

  if [[ "${CAT_UI_MODE}" == "awake" ]]; then
    cat <<'EOF'
    .....  |\      _,,,--,,_        +-----------------------------+
           /.\`.-'\`'   ._  \-;;,_   | Why is there always a cat   |
          |.4-  ) )_   .;.(  `'-'   | on whatever you're editing? |
         '---''(_/._)-'(_\_)        +-----------------------------+
EOF
    return 0
  fi

  printf '%s\n' \
    "    ${z_pulse} |\      _,,,--,,_        +-----------------------------+" \
    "           /,\`.-'\`'   ._  \\-;;,_    | Why is there always a cat   |" \
    "          |,4-  ) )_   .;.(  \`'-'   | on whatever you're editing? |" \
    "         '---''(_/._)-'(_\\_)        +-----------------------------+"
}

cat_ui_status_glyph() {
  local state="$1"
  case "${state}" in
    active)
      case $(( CAT_UI_FRAME_INDEX % 4 )) in
        0) printf '|' ;;
        1) printf '/' ;;
        2) printf '-' ;;
        *) printf '\\' ;;
      esac
      ;;
    failed)
      printf 'X'
      ;;
    *)
      printf 'Y'
      ;;
  esac
}

cat_ui_mark_active_status() {
  local state="${1:-done}"
  local index=$(( ${#CAT_UI_STATUS_STATES[@]} - 1 ))
  while (( index >= 0 )); do
    if [[ "${CAT_UI_STATUS_STATES[${index}]}" == "active" ]]; then
      CAT_UI_STATUS_STATES[${index}]="${state}"
      return 0
    fi
    index=$(( index - 1 ))
  done
}

cat_ui_redraw() {
  [[ "${CAT_UI_ENABLED}" -eq 1 ]] || return 0
  local lines=()
  local line=""
  local i=0

  for ((i=0; i<${#CAT_UI_STATUS_MESSAGES[@]}; i++)); do
    lines+=(" $(cat_ui_status_glyph "${CAT_UI_STATUS_STATES[${i}]}") ${CAT_UI_STATUS_MESSAGES[${i}]}")
  done
  while IFS= read -r line; do
    lines+=("${line}")
  done < <(cat_ui_render_cat)
  lines+=("${CAT_UI_TERMINATION_RESULT}")
  lines+=("${CAT_UI_HEALTH_RESULT}")

  if (( CAT_UI_RENDERED_LINES > 0 )); then
    for ((i=0; i<CAT_UI_RENDERED_LINES; i++)); do
      printf '\033[1A\033[2K\r'
    done
  fi

  for line in "${lines[@]}"; do
    printf '%s\n' "${line}"
  done
  CAT_UI_RENDERED_LINES="${#lines[@]}"
}

cat_ui_append_status() {
  local message="$1"
  local state="${2:-done}"
  [[ -n "${message}" ]] || return 0
  if [[ "${CAT_UI_ENABLED}" -eq 1 ]]; then
    if [[ "${state}" == "active" ]]; then
      cat_ui_mark_active_status "done"
    fi
    CAT_UI_STATUS_MESSAGES+=("${message}")
    CAT_UI_STATUS_STATES+=("${state}")
    cat_ui_redraw
    return 0
  fi
  printf '%s\n' "${message}"
}

cat_ui_set_health() {
  local message="$1"
  CAT_UI_HEALTH_RESULT="health/result: ${message}"
  if [[ "${CAT_UI_ENABLED}" -eq 1 ]]; then
    cat_ui_redraw
  fi
}

cat_ui_tick() {
  [[ "${CAT_UI_ENABLED}" -eq 1 ]] || return 0
  [[ "${CAT_UI_MODE}" == "sleeping" ]] || return 0
  CAT_UI_FRAME_INDEX=$(( CAT_UI_FRAME_INDEX + 1 ))
  cat_ui_redraw
}

cat_ui_format_log_line() {
  local line="$1"
  line="${line#*] [CURATOR_PROGRESS] }"
  printf '%s\n' "${line}"
}

cat_ui_should_display_log_line() {
  local line="$1"
  case "${line}" in
    *listing_relevance_*|*api_job_skipped_relevance*|*" api_job index="*|*listing_candidate_*|*listing_filter_* )
      return 1
      ;;
  esac
  return 0
}

cat_ui_capture_breadcrumbs() {
  local log_path="$1"
  [[ "${CAT_UI_ENABLED}" -eq 1 ]] || return 0
  [[ -n "${log_path}" ]] || return 0
  if [[ "${CAT_UI_CURRENT_LOG_PATH}" != "${log_path}" ]]; then
    CAT_UI_CURRENT_LOG_PATH="${log_path}"
    CAT_UI_CURRENT_LOG_LINE_COUNT=0
  fi
  [[ -f "${log_path}" ]] || return 0

  local total_lines=0
  total_lines="$(wc -l < "${log_path}")"
  if (( total_lines <= CAT_UI_CURRENT_LOG_LINE_COUNT )); then
    return 0
  fi

  local start_line=$((CAT_UI_CURRENT_LOG_LINE_COUNT + 1))
  local line=""
  while IFS= read -r line; do
    if ! cat_ui_should_display_log_line "${line}"; then
      continue
    fi
    cat_ui_append_status "$(cat_ui_format_log_line "${line}")" "active"
  done < <(tail -n +"${start_line}" "${log_path}")
  CAT_UI_CURRENT_LOG_LINE_COUNT="${total_lines}"
}

cat_ui_finalize() {
  local exit_code="$1"
  if [[ "${CAT_UI_ENABLED}" -eq 1 && "${CAT_UI_FINALIZED}" -eq 0 ]]; then
    if [[ "${exit_code}" -eq 0 ]]; then
      cat_ui_mark_active_status "done"
      CAT_UI_MODE="awake"
      CAT_UI_TERMINATION_RESULT="termination result: tests completed"
    else
      cat_ui_mark_active_status "failed"
      CAT_UI_MODE="sleeping"
      CAT_UI_TERMINATION_RESULT="termination result: tests failed"
    fi
    CAT_UI_FINALIZED=1
    cat_ui_redraw
    printf '\033[?25h'
  fi
}

resolve_config_path_arg() {
  local index=0
  while [[ "${index}" -lt "${#EXTRA_ARGS[@]}" ]]; do
    local arg="${EXTRA_ARGS[${index}]}"
    if [[ "${arg}" == "--config" && $((index + 1)) -lt "${#EXTRA_ARGS[@]}" ]]; then
      printf '%s\n' "${EXTRA_ARGS[$((index + 1))]}"
      return 0
    fi
    if [[ "${arg}" == --config=* ]]; then
      printf '%s\n' "${arg#--config=}"
      return 0
    fi
    index=$((index + 1))
  done
  printf '\n'
}

if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "Curator python not found at ${PYTHON_BIN}"
  echo "Set CURATOR_PYTHON or create ${REPO_ROOT}/.venv-curator first."
  exit 1
fi

if [[ "${RUN_ALL_VERSIONS}" -eq 1 && "${LIST_VERSIONS}" -eq 1 ]]; then
  echo "--all-versions and --list-versions cannot be used together."
  exit 1
fi

if [[ "${RUN_ALL_VERSIONS}" -eq 1 && "${VERSION_EXPLICIT}" -eq 1 ]]; then
  echo "--version and --all-versions cannot be used together."
  exit 1
fi

"${PYTHON_BIN}" -m career_agent.diversity_loop_versions --validate >/dev/null

if [[ "${LIST_VERSIONS}" -eq 1 ]]; then
  "${PYTHON_BIN}" -m career_agent.diversity_loop_versions --list-versions
  exit 0
fi

VERSION_IDS=()
while IFS= read -r version_id; do
  [[ -z "${version_id}" ]] && continue
  VERSION_IDS+=("${version_id}")
done < <(
  if [[ "${RUN_ALL_VERSIONS}" -eq 1 ]]; then
    "${PYTHON_BIN}" -m career_agent.diversity_loop_versions --list-version-ids
  else
    printf '%s\n' "${SELECTED_VERSION}"
  fi
)

if cat_ui_supported; then
  CAT_UI_ENABLED=1
  printf '\033[?25l'
  cat_ui_redraw
  trap 'cat_ui_finalize $?' EXIT
fi

resolve_profile_run_packet_status() {
  local summary_path="$1"
  local packet_id="$2"
  local target_url="$3"
  "${PYTHON_BIN}" - "${summary_path}" "${packet_id}" "${target_url}" <<'PY'
import json
import sys
from pathlib import Path

summary_path = Path(sys.argv[1])
packet_id = str(sys.argv[2] or "").strip()
target_url = str(sys.argv[3] or "").strip()
if not summary_path.exists():
    raise SystemExit(0)
try:
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(0)
for packet in payload.get("packets") or []:
    if not isinstance(packet, dict):
        continue
    packet_key = str(packet.get("packet_id") or "").strip() or str(packet.get("target_url") or "").strip()
    packet_target_url = str(packet.get("target_url") or "").strip()
    if packet_key not in {packet_id, target_url} and packet_target_url != target_url:
        continue
    status = str(packet.get("status") or "").strip()
    result_class = str(packet.get("result_class") or "").strip()
    blocked_reason = str(packet.get("blocked_reason") or "").strip()
    print(f"{status}\t{result_class}\t{blocked_reason}")
    raise SystemExit(0)
PY
}

cat_ui_append_packet_status() {
  local summary_path="$1"
  local packet_id="$2"
  local target_url="$3"
  [[ "${CAT_UI_ENABLED}" -eq 1 ]] || return 0
  [[ -n "${summary_path}" ]] || return 0
  local packet_status=""
  packet_status="$(resolve_profile_run_packet_status "${summary_path}" "${packet_id}" "${target_url}")"
  [[ -n "${packet_status}" ]] || return 0
  local status=""
  local result_class=""
  local blocked_reason=""
  IFS=$'\t' read -r status result_class blocked_reason <<<"${packet_status}"
  local state="done"
  local message="packet_status=${status:-unknown}"
  if [[ -n "${result_class}" ]]; then
    message="${message} result=${result_class}"
  fi
  if [[ -n "${blocked_reason}" ]]; then
    state="failed"
    message="${message} reason=${blocked_reason}"
  fi
  cat_ui_mark_active_status "${state}"
  cat_ui_append_status "${message}" "${state}"
}

resolve_profile_run_log_path() {
  local profile="$1"
  local run_date="$2"
  local run_id="$3"
  local config_path="$4"
  "${PYTHON_BIN}" - "${REPO_ROOT}" "${profile}" "${run_date}" "${run_id}" "${config_path}" <<'PY'
import sys
from pathlib import Path

from career_agent.config import load_config
from career_agent.curator_persistence import curator_text_log_path
from career_agent.profiles import activate_profile, resolve_profile_output_dir

repo_root = Path(sys.argv[1])
profile = sys.argv[2]
run_date = sys.argv[3]
run_id = sys.argv[4]
config_path = sys.argv[5] or None
config = load_config(repo_root, config_path)
if profile and profile != str(config.get("profiles", {}).get("default_profile") or ""):
    activate_profile(config, profile)
logs_dir = resolve_profile_output_dir(config, "logs_dir")
print(curator_text_log_path(logs_dir, run_date, run_id))
PY
}

resolve_profile_run_summary_path() {
  local profile="$1"
  local run_date="$2"
  local run_id="$3"
  local config_path="$4"
  "${PYTHON_BIN}" - "${REPO_ROOT}" "${profile}" "${run_date}" "${run_id}" "${config_path}" <<'PY'
import sys
from pathlib import Path

from career_agent.config import load_config
from career_agent.curator_persistence import curator_profile_run_summary_path
from career_agent.profiles import activate_profile, resolve_profile_output_dir

repo_root = Path(sys.argv[1])
profile = sys.argv[2]
run_date = sys.argv[3]
run_id = sys.argv[4]
config_path = sys.argv[5] or None
config = load_config(repo_root, config_path)
if profile and profile != str(config.get("profiles", {}).get("default_profile") or ""):
    activate_profile(config, profile)
logs_dir = resolve_profile_output_dir(config, "logs_dir")
print(curator_profile_run_summary_path(logs_dir, run_date, run_id))
PY
}

record_startup_timeout_packet() {
  local profile="$1"
  local run_date="$2"
  local run_id="$3"
  local packet_type="$4"
  local target_url="$5"
  local timeout_seconds="$6"
  local label="$7"
  local config_path="$8"
  local packet_id="$9"
  "${PYTHON_BIN}" - "${REPO_ROOT}" "${profile}" "${run_date}" "${run_id}" "${packet_type}" "${target_url}" "${timeout_seconds}" "${label}" "${config_path}" "${packet_id}" <<'PY'
import sys
from pathlib import Path

from career_agent.config import load_config
from career_agent.curator_persistence import record_curator_profile_timeout_packet
from career_agent.profiles import activate_profile

repo_root = Path(sys.argv[1])
profile = sys.argv[2]
run_date = sys.argv[3]
run_id = sys.argv[4]
packet_type = sys.argv[5]
target_url = sys.argv[6]
timeout_seconds = int(sys.argv[7] or "0")
label = sys.argv[8]
config_path = sys.argv[9] or None
packet_id = sys.argv[10]
config = load_config(repo_root, config_path)
if profile and profile != str(config.get("profiles", {}).get("default_profile") or ""):
    activate_profile(config, profile)
record_curator_profile_timeout_packet(
    config,
    run_date,
    run_id,
    packet_type=packet_type,
    target_url=target_url,
    blocked_reason="curator_startup_timeout_before_first_packet",
    timeout_seconds=timeout_seconds,
    mode="manual",
    packet_id=packet_id,
    label=label,
)
PY
}

record_wrapper_timeout_packet() {
  local profile="$1"
  local run_date="$2"
  local run_id="$3"
  local packet_type="$4"
  local target_url="$5"
  local timeout_seconds="$6"
  local label="$7"
  local config_path="$8"
  local packet_id="$9"
  local preserve_existing_packet="${10}"
  "${PYTHON_BIN}" - "${REPO_ROOT}" "${profile}" "${run_date}" "${run_id}" "${packet_type}" "${target_url}" "${timeout_seconds}" "${label}" "${config_path}" "${packet_id}" "${preserve_existing_packet}" <<'PY'
import sys
from pathlib import Path

from career_agent.config import load_config
from career_agent.curator_persistence import record_curator_profile_wrapper_timeout
from career_agent.profiles import activate_profile

repo_root = Path(sys.argv[1])
profile = sys.argv[2]
run_date = sys.argv[3]
run_id = sys.argv[4]
packet_type = sys.argv[5]
target_url = sys.argv[6]
timeout_seconds = int(sys.argv[7] or "0")
label = sys.argv[8]
config_path = sys.argv[9] or None
packet_id = sys.argv[10]
preserve_existing_packet = str(sys.argv[11] or "").strip().lower() == "true"
config = load_config(repo_root, config_path)
if profile and profile != str(config.get("profiles", {}).get("default_profile") or ""):
    activate_profile(config, profile)
record_curator_profile_wrapper_timeout(
    config,
    run_date,
    run_id,
    packet_type=packet_type,
    target_url=target_url,
    blocked_reason="curator_target_timeout_after_bootstrap",
    timeout_seconds=timeout_seconds,
    mode="manual",
    packet_id=packet_id,
    label=label,
    preserve_existing_packet=preserve_existing_packet,
)
PY
}

profile_run_summary_has_packet() {
  local summary_path="$1"
  local packet_id="$2"
  local target_url="$3"
  "${PYTHON_BIN}" - "${summary_path}" "${packet_id}" "${target_url}" <<'PY'
import json
import sys
from pathlib import Path

summary_path = Path(sys.argv[1])
packet_id = str(sys.argv[2] or "").strip()
target_url = str(sys.argv[3] or "").strip()
if not summary_path.exists():
    print("0")
    raise SystemExit(0)
try:
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
except Exception:
    print("0")
    raise SystemExit(0)
for packet in payload.get("packets") or []:
    if not isinstance(packet, dict):
        continue
    packet_key = str(packet.get("packet_id") or "").strip() or str(packet.get("target_url") or "").strip()
    packet_target_url = str(packet.get("target_url") or "").strip()
    if packet_key in {packet_id, target_url} or packet_target_url == target_url:
        print("1")
        raise SystemExit(0)
print("0")
PY
}

wait_for_startup_bootstrap() {
  local child_pid="$1"
  local profile="$2"
  local run_date="$3"
  local run_id="$4"
  local target_url="$5"
  local label="$6"
  local config_path="$7"
  local packet_type="$8"
  local packet_id="$9"
  local log_path=""
  local start_ts
  start_ts="$(date +%s)"
  log_path="$(resolve_profile_run_log_path "${profile}" "${run_date}" "${run_id}" "${config_path}")"
  while kill -0 "${child_pid}" 2>/dev/null; do
    cat_ui_capture_breadcrumbs "${log_path}"
    if [[ -f "${log_path}" ]] && grep -Fq "packet_bootstrap_started target=${target_url}" "${log_path}"; then
      return 0
    fi
    if (( $(date +%s) - start_ts >= CURATOR_STARTUP_TIMEOUT_SECONDS )); then
      cat_ui_mark_active_status "failed"
      cat_ui_append_status "TIMEOUT version=${version_id} profile=${profile} label=${label} reason=curator_startup_timeout_before_first_packet" "failed"
      cat_ui_set_health "blocked version=${version_id} profile=${profile} label=${label} reason=curator_startup_timeout_before_first_packet"
      kill "${child_pid}" 2>/dev/null || true
      sleep 2
      if kill -0 "${child_pid}" 2>/dev/null; then
        kill -9 "${child_pid}" 2>/dev/null || true
      fi
      wait "${child_pid}" 2>/dev/null || true
      record_startup_timeout_packet \
        "${profile}" \
        "${run_date}" \
        "${run_id}" \
        "${packet_type}" \
        "${target_url}" \
        "${CURATOR_STARTUP_TIMEOUT_SECONDS}" \
        "${label}" \
        "${config_path}" \
        "${packet_id}"
      return 124
    fi
    cat_ui_tick
    sleep "${CURATOR_STARTUP_POLL_INTERVAL_SECONDS}"
  done
  return 0
}

wait_for_target_completion() {
  local child_pid="$1"
  local profile="$2"
  local run_date="$3"
  local run_id="$4"
  local target_url="$5"
  local label="$6"
  local config_path="$7"
  local packet_type="$8"
  local packet_id="$9"
  local summary_path=""
  local log_path=""
  local start_ts
  local summary_seen_ts=""
  local summary_status_announced=0
  start_ts="$(date +%s)"
  summary_path="$(resolve_profile_run_summary_path "${profile}" "${run_date}" "${run_id}" "${config_path}")"
  log_path="$(resolve_profile_run_log_path "${profile}" "${run_date}" "${run_id}" "${config_path}")"
  while kill -0 "${child_pid}" 2>/dev/null; do
    cat_ui_capture_breadcrumbs "${log_path}"
    local has_packet="0"
    if [[ -n "${summary_path}" ]]; then
      has_packet="$(profile_run_summary_has_packet "${summary_path}" "${packet_id}" "${target_url}")"
    fi
    if [[ "${has_packet}" == "1" ]]; then
      if [[ -z "${summary_seen_ts}" ]]; then
        summary_seen_ts="$(date +%s)"
        if [[ "${summary_status_announced}" -eq 0 ]]; then
          cat_ui_append_packet_status "${summary_path}" "${packet_id}" "${target_url}"
          summary_status_announced=1
        fi
      elif (( CURATOR_POST_SUMMARY_GRACE_SECONDS > 0 && $(date +%s) - summary_seen_ts >= CURATOR_POST_SUMMARY_GRACE_SECONDS )); then
        cat_ui_mark_active_status "failed"
        cat_ui_append_status "TIMEOUT version=${version_id} profile=${profile} label=${label} reason=curator_target_timeout_after_bootstrap preserve_existing_packet=true" "failed"
        cat_ui_set_health "blocked version=${version_id} profile=${profile} label=${label} reason=curator_target_timeout_after_bootstrap"
        kill "${child_pid}" 2>/dev/null || true
        sleep 2
        if kill -0 "${child_pid}" 2>/dev/null; then
          kill -9 "${child_pid}" 2>/dev/null || true
        fi
        wait "${child_pid}" 2>/dev/null || true
        record_wrapper_timeout_packet \
          "${profile}" \
          "${run_date}" \
          "${run_id}" \
          "${packet_type}" \
          "${target_url}" \
          "${CURATOR_POST_SUMMARY_GRACE_SECONDS}" \
          "${label}" \
          "${config_path}" \
          "${packet_id}" \
          "true"
        return 124
      fi
    fi
    if (( $(date +%s) - start_ts >= CURATOR_TARGET_TIMEOUT_SECONDS )); then
      local preserve_existing_packet="false"
      if [[ "${has_packet}" == "1" ]]; then
        preserve_existing_packet="true"
      fi
      cat_ui_mark_active_status "failed"
      cat_ui_append_status "TIMEOUT version=${version_id} profile=${profile} label=${label} reason=curator_target_timeout_after_bootstrap preserve_existing_packet=${preserve_existing_packet}" "failed"
      cat_ui_set_health "blocked version=${version_id} profile=${profile} label=${label} reason=curator_target_timeout_after_bootstrap"
      kill "${child_pid}" 2>/dev/null || true
      sleep 2
      if kill -0 "${child_pid}" 2>/dev/null; then
        kill -9 "${child_pid}" 2>/dev/null || true
      fi
      wait "${child_pid}" 2>/dev/null || true
      record_wrapper_timeout_packet \
        "${profile}" \
        "${run_date}" \
        "${run_id}" \
        "${packet_type}" \
        "${target_url}" \
        "${CURATOR_TARGET_TIMEOUT_SECONDS}" \
        "${label}" \
        "${config_path}" \
        "${packet_id}" \
        "${preserve_existing_packet}"
      return 124
    fi
    cat_ui_tick
    sleep "${CURATOR_TARGET_POLL_INTERVAL_SECONDS}"
  done
  if [[ "${summary_status_announced}" -eq 0 ]]; then
    cat_ui_append_packet_status "${summary_path}" "${packet_id}" "${target_url}"
  fi
  if [[ -n "${summary_seen_ts}" ]]; then
    local summary_elapsed=$(( $(date +%s) - summary_seen_ts ))
    if (( CURATOR_POST_SUMMARY_GRACE_SECONDS > 0 && summary_elapsed >= CURATOR_POST_SUMMARY_GRACE_SECONDS )); then
      cat_ui_mark_active_status "failed"
      cat_ui_append_status "TIMEOUT version=${version_id} profile=${profile} label=${label} reason=curator_target_timeout_after_bootstrap preserve_existing_packet=true" "failed"
      cat_ui_set_health "blocked version=${version_id} profile=${profile} label=${label} reason=curator_target_timeout_after_bootstrap"
      record_wrapper_timeout_packet \
        "${profile}" \
        "${run_date}" \
        "${run_id}" \
        "${packet_type}" \
        "${target_url}" \
        "${summary_elapsed}" \
        "${label}" \
        "${config_path}" \
        "${packet_id}" \
        "true"
      return 124
    fi
  fi
  return 0
}

run_version() {
  local version_id="$1"
  local version_run_id="$2"
  local packet_count="0"
  local version_head
  local config_path=""
  version_head="$("${GIT_BIN}" -C "${REPO_ROOT}" rev-parse HEAD 2>/dev/null || printf 'unknown')"
  config_path="$(resolve_config_path_arg)"

  cat_ui_append_status "Running curator profile diversity loop for ${RUN_DATE}"
  cat_ui_append_status "Using version: ${version_id}"
  cat_ui_append_status "Using run id: ${version_run_id}"
  cat_ui_append_status "Using python: ${PYTHON_BIN}"
  cat_ui_append_status "Using git head: ${version_head}"
  if [[ "${CAT_UI_ENABLED}" -eq 0 ]]; then
    printf '\n'
  fi

  while IFS=$'\t' read -r profile label url company_slug ats_family case_kind; do
    [[ -z "${profile}" ]] && continue
    packet_count=$((packet_count + 1))
    current_head="$("${GIT_BIN}" -C "${REPO_ROOT}" rev-parse HEAD 2>/dev/null || printf 'unknown')"
    if [[ "${current_head}" != "${version_head}" ]]; then
      cat_ui_append_status "WARNING: git HEAD changed during diversity loop version=${version_id} previous=${version_head} current=${current_head}"
      version_head="${current_head}"
    fi

    cat_ui_append_status "==> version=${version_id} profile=${profile} label=${label}"
    cat_ui_append_status "    company=${company_slug} ats=${ats_family} case=${case_kind}"
    cat_ui_append_status "    ${url}"
    cat_ui_set_health "running version=${version_id} profile=${profile} label=${label}"

    cmd=(
      "${PYTHON_BIN}" -m career_agent.cli curate-local
      --date "${RUN_DATE}"
      --run-id "${version_run_id}"
      --playwright-runtime-scope per_packet
      --mode manual
      --url "${url}"
      --manual-packet-type career_page
      --profile "${profile}"
    )
    if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
      cmd+=("${EXTRA_ARGS[@]}")
    fi
    local child_output_path=""
    if [[ "${CAT_UI_ENABLED}" -eq 1 ]]; then
      child_output_path="$(mktemp "${TMPDIR:-/tmp}/curator-diversity-child.XXXXXX")"
      "${cmd[@]}" >"${child_output_path}" 2>&1 &
    else
      "${cmd[@]}" &
    fi
    local child_pid=$!
    local startup_rc=0
    local timeout_packet_id="startup-timeout-${packet_count}"
    wait_for_startup_bootstrap \
      "${child_pid}" \
      "${profile}" \
      "${RUN_DATE}" \
      "${version_run_id}" \
      "${url}" \
      "${label}" \
      "${config_path}" \
      "career_page" \
      "${timeout_packet_id}" || startup_rc=$?
    if [[ "${startup_rc}" -eq 124 ]]; then
      rm -f "${child_output_path:-}" 2>/dev/null || true
      if [[ "${CAT_UI_ENABLED}" -eq 0 ]]; then
        printf '\n'
      fi
      continue
    fi
    local target_rc=0
    wait_for_target_completion \
      "${child_pid}" \
      "${profile}" \
      "${RUN_DATE}" \
      "${version_run_id}" \
      "${url}" \
      "${label}" \
      "${config_path}" \
      "career_page" \
      "" || target_rc=$?
    if [[ "${target_rc}" -eq 124 ]]; then
      rm -f "${child_output_path:-}" 2>/dev/null || true
      if [[ "${CAT_UI_ENABLED}" -eq 0 ]]; then
        printf '\n'
      fi
      continue
    fi
    if ! wait "${child_pid}"; then
      local child_rc=$?
      cat_ui_mark_active_status "failed"
      cat_ui_set_health "failed version=${version_id} profile=${profile} label=${label} exit=${child_rc}"
      if [[ -n "${child_output_path}" && -s "${child_output_path}" ]]; then
        while IFS= read -r line; do
          cat_ui_append_status "child_output: ${line}" "failed"
        done < <(tail -n 20 "${child_output_path}")
      fi
      rm -f "${child_output_path:-}" 2>/dev/null || true
      return "${child_rc}"
    fi
    rm -f "${child_output_path:-}" 2>/dev/null || true
    cat_ui_mark_active_status "done"
    cat_ui_append_status "completed version=${version_id} profile=${profile} label=${label}" "done"
    if [[ "${CAT_UI_ENABLED}" -eq 0 ]]; then
      printf '\n'
    fi
  done < <("${PYTHON_BIN}" -m career_agent.diversity_loop_versions --version "${version_id}" --emit-specs)

  cat_ui_append_status "==> writing aggregate summary for ${version_id}"
  if [[ "${CAT_UI_ENABLED}" -eq 1 ]]; then
    local summarize_output=""
    summarize_output="$("${PYTHON_BIN}" -m career_agent.cli summarize-curator-run --date "${RUN_DATE}" --run-id "${version_run_id}" 2>&1)" || return $?
    if [[ -n "${summarize_output}" ]]; then
      cat_ui_append_status "aggregate summary written version=${version_id}" "done"
    fi
  else
    "${PYTHON_BIN}" -m career_agent.cli summarize-curator-run --date "${RUN_DATE}" --run-id "${version_run_id}"
    printf '\n'
  fi

  cat_ui_append_status "==> evaluating run health for ${version_id}"
  local health_output=""
  local health_rc=0
  health_output="$("${PYTHON_BIN}" -m career_agent.cli evaluate-curator-run-health --date "${RUN_DATE}" --run-id "${version_run_id}" --version "${version_id}" 2>&1)" || health_rc=$?
  if [[ -n "${health_output}" && "${CAT_UI_ENABLED}" -eq 0 ]]; then
    printf '%s\n' "${health_output}"
  fi
  local primary_reason="unknown"
  if [[ -n "${health_output}" ]]; then
    primary_reason="$(printf '%s\n' "${health_output}" | sed -n 's/.*"primary_reason":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
  fi
  if [[ -z "${primary_reason}" ]]; then
    primary_reason="healthy"
  fi
  if [[ "${health_rc}" -eq 0 ]]; then
    cat_ui_set_health "HEALTHY version=${version_id} run_id=${version_run_id} reason=${primary_reason}"
    cat_ui_append_status "HEALTHY version=${version_id} run_id=${version_run_id} reason=${primary_reason}" "done"
  else
    cat_ui_set_health "UNHEALTHY version=${version_id} run_id=${version_run_id} reason=${primary_reason}"
    cat_ui_append_status "UNHEALTHY version=${version_id} run_id=${version_run_id} reason=${primary_reason}" "failed"
    OVERALL_HEALTH_FAILURE=1
  fi
  if [[ "${CAT_UI_ENABLED}" -eq 0 ]]; then
    printf '\n'
  fi

  VERSION_SUMMARIES+=("${version_id}|${version_run_id}|${packet_count}")
}

VERSION_SUMMARIES=()
OVERALL_HEALTH_FAILURE=0

for version_id in "${VERSION_IDS[@]}"; do
  version_run_id="${RUN_ID}"
  if [[ "${RUN_ALL_VERSIONS}" -eq 1 ]]; then
    version_run_id="${RUN_ID}--${version_id}"
  fi
  run_version "${version_id}" "${version_run_id}"
done

if [[ "${RUN_ALL_VERSIONS}" -eq 1 ]]; then
  cat_ui_append_status "Completed diversity loop versions for ${RUN_DATE}"
  for summary in "${VERSION_SUMMARIES[@]}"; do
    IFS="|" read -r version_id version_run_id packet_count <<<"${summary}"
    cat_ui_append_status "  ${version_id} run_id=${version_run_id} packets=${packet_count}"
  done
fi

exit "${OVERALL_HEALTH_FAILURE}"
