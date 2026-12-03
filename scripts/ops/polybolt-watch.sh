#!/usr/bin/env bash
# Watchdog for the polybolt recorder. Alerts only: it never restarts,
# signals or otherwise touches the recorder, and never writes under data/.
#
# Checks:
#   1. a process whose command line matches WATCH_PROC_PATTERN is alive
#   2. today's UTC data/polybolt/<YYYYMMDD>_ticks.csv was modified within
#      WATCH_MAX_AGE_SEC (for the first WATCH_MAX_AGE_SEC after 00:00 UTC,
#      before today's file exists, the newest *_ticks.csv is used instead)
#   3. free space on the data volume is at least WATCH_MIN_FREE_GB
#
# Any failure: a macOS notification via osascript, plus one line per failure
# appended to scripts/ops/watch.log (git-ignored). Exit 1 on any failure.
#
# Environment overrides:
#   WATCH_MIN_FREE_GB   default 5
#   WATCH_MAX_AGE_SEC   default 300
#   WATCH_PROC_PATTERN  default '(^|/)polyboltrecorder( |$)'  (pgrep -f regex)
#   WATCH_NOTIFY        default 1; set 0 to log without a notification
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
DATA="${REPO_ROOT}/data/polybolt"
LOG="${SCRIPT_DIR}/watch.log"

MIN_FREE_GB="${WATCH_MIN_FREE_GB:-5}"
MAX_AGE="${WATCH_MAX_AGE_SEC:-300}"
PATTERN="${WATCH_PROC_PATTERN:-(^|/)polyboltrecorder( |$)}"
NOTIFY="${WATCH_NOTIFY:-1}"

NOW="$(date -u +%s)"
STAMP="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
problems=()

# 1. process
pids="$(pgrep -f -- "${PATTERN}" | tr '\n' ' ' || true)"
if [ -z "${pids// /}" ]; then
  problems+=("recorder process not found (pattern ${PATTERN})")
else
  echo "ok   process alive: pid ${pids% }"
fi

# 2. freshness
today_file="${DATA}/$(date -u +%Y%m%d)_ticks.csv"
secs_into_day=$(( NOW % 86400 ))
if [ -f "${today_file}" ]; then
  target="${today_file}"
elif [ "${secs_into_day}" -lt "${MAX_AGE}" ]; then
  target="$(ls -t "${DATA}"/*_ticks.csv 2>/dev/null | head -n 1 || true)"
else
  target=""
fi
if [ -z "${target}" ]; then
  problems+=("today's ticks file $(basename "${today_file}") does not exist")
else
  age=$(( NOW - $(stat -f %m "${target}") ))
  if [ "${age}" -gt "${MAX_AGE}" ]; then
    problems+=("$(basename "${target}") last written ${age}s ago (limit ${MAX_AGE}s)")
  else
    echo "ok   $(basename "${target}") written ${age}s ago"
  fi
fi

# 3. disk space
avail_kb="$(df -k "${DATA}" | awk 'NR==2 {print $4}')"
min_kb=$(( MIN_FREE_GB * 1024 * 1024 ))
avail_gb="$(awk -v k="${avail_kb}" 'BEGIN {printf "%.1f", k/1048576}')"
if [ "${avail_kb}" -lt "${min_kb}" ]; then
  problems+=("data volume free space ${avail_gb} GiB below ${MIN_FREE_GB} GiB")
else
  echo "ok   data volume free ${avail_gb} GiB (threshold ${MIN_FREE_GB} GiB)"
fi

if [ "${#problems[@]}" -eq 0 ]; then
  exit 0
fi

for p in "${problems[@]}"; do
  printf '%s ALERT %s\n' "${STAMP}" "${p}" | tee -a "${LOG}"
done
if [ "${NOTIFY}" = "1" ]; then
  msg="$(printf '%s; ' "${problems[@]}")"
  msg="${msg%; }"
  # Pass the text as an argument, never interpolated into the AppleScript.
  osascript -e 'on run argv' -e 'display notification (item 1 of argv) with title "polybolt watchdog" sound name "Basso"' -e 'end run' "${msg}" \
    || printf '%s WARN osascript notification failed\n' "${STAMP}" >> "${LOG}"
fi
exit 1
