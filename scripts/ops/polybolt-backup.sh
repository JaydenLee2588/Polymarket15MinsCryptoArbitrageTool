#!/usr/bin/env bash
# Incremental, verified backup of data/polybolt/ to an independent volume.
#
# Read-only towards the collector: it never writes, renames or deletes
# anything under data/, and never signals the recorder process.
#
# Configuration (environment, or scripts/ops/backup.local.env, which is
# git-ignored so the machine-specific path never enters the repo):
#   BACKUP_DEST        required. Target directory, e.g. <external>/polymarket-backup/polybolt
#   FINAL_QUIET_SEC    optional, default 600. A dated file from a past UTC day
#                      counts as final only after this long without a write.
#
# Classification:
#   final    YYYYMMDD_* file from a past UTC day, quiet for FINAL_QUIET_SEC.
#            Hashed at source and at destination; both must match.
#   partial  today's UTC files, a past-day file still being written, and any
#            undated file (stdout.log). Copied as a snapshot; the hash is of
#            the copy actually backed up and is labelled partial.
#
# Manifest: <BACKUP_DEST>/manifest.tsv, append-only, tab-separated:
#   run_utc status file bytes sha256 data_first_utc data_last_utc
# status is one of final | partial | repaired | SOURCE_CHANGED | DEST_MISMATCH.
# A final row is written once per (file, sha256). A partial row is written
# only when its bytes or hash differ from that file's last partial row, so
# re-running with nothing new appends nothing.
#
# Safety:
#   - Refuses a destination on the same device as the source: a same-volume
#     copy is not a backup. This also catches an unplugged external disk,
#     whose empty mount-point directory sits on the internal disk.
#   - Never uses --delete. A file already recorded final whose source hash
#     later changes is NOT copied over the good backup; it is reported as
#     SOURCE_CHANGED and the run exits 2.
#   - A final backup copy that no longer matches its recorded hash is re-copied
#     from an unchanged source and recorded as repaired.
#
# Exit codes: 0 ok, 1 error, 2 integrity alert (SOURCE_CHANGED / DEST_MISMATCH).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
SRC="${REPO_ROOT}/data/polybolt"

if [ -z "${BACKUP_DEST:-}" ] && [ -f "${SCRIPT_DIR}/backup.local.env" ]; then
  # shellcheck disable=SC1091
  . "${SCRIPT_DIR}/backup.local.env"
fi
FINAL_QUIET_SEC="${FINAL_QUIET_SEC:-600}"

log() { printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

[ -n "${BACKUP_DEST:-}" ] || die "BACKUP_DEST is not set (env or scripts/ops/backup.local.env)"
[ -d "${SRC}" ] || die "source directory missing: data/polybolt"

# Device of the nearest existing ancestor of a path.
device_of() {
  local p="$1"
  while [ ! -e "$p" ]; do p="$(dirname "$p")"; done
  stat -f %d "$p"
}
src_dev="$(device_of "${SRC}")"
dest_dev="$(device_of "${BACKUP_DEST}")"
if [ "${src_dev}" = "${dest_dev}" ]; then
  die "BACKUP_DEST is on the same device as the source (${src_dev}); a same-volume copy is not a backup. Is the external disk mounted?"
fi
mkdir -p "${BACKUP_DEST}"
[ "$(stat -f %d "${BACKUP_DEST}")" != "${src_dev}" ] || die "BACKUP_DEST resolved onto the source device"

LOCK="${TMPDIR:-/tmp}/polybolt-backup.lock"
mkdir "${LOCK}" 2>/dev/null || die "another backup run holds ${LOCK}"
trap 'rmdir "${LOCK}" 2>/dev/null || true' EXIT

MANIFEST="${BACKUP_DEST}/manifest.tsv"
if [ ! -f "${MANIFEST}" ]; then
  printf 'run_utc\tstatus\tfile\tbytes\tsha256\tdata_first_utc\tdata_last_utc\n' >> "${MANIFEST}"
fi

RUN_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
TODAY="$(date -u +%Y%m%d)"
NOW="$(date -u +%s)"
START="${NOW}"

sha_of() { shasum -a 256 "$1" | awk '{print $1}'; }
bytes_of() { stat -f %z "$1"; }

ms_to_iso() { date -u -r "$(( $1 / 1000 ))" +%Y-%m-%dT%H:%M:%SZ; }

# First and last data timestamp in a file, UTC. ticks.csv: recv_ms column.
# Logs: the first and last line carrying a leading [ISO] stamp. For csv, a
# trailing half-written line is ignored.
data_range() {
  local f="$1" first="" last=""
  if [ ! -s "$f" ]; then printf -- '-\t-'; return; fi
  case "$f" in
    *.csv)
      first="$(sed -n '2{p;q;}' "$f" | cut -d, -f1)"
      last="$(tail -n 2 "$f" | cut -d, -f1 | grep -E '^[0-9]{13}$' | tail -n 1 || true)"
      [[ "$first" =~ ^[0-9]{13}$ ]] && first="$(ms_to_iso "$first")" || first="-"
      [[ "$last" =~ ^[0-9]{13}$ ]] && last="$(ms_to_iso "$last")" || last="-"
      ;;
    *)
      first="$(grep -o -m1 -E '^\[[0-9TZ:-]{20}\]' "$f" | tr -d '[]' || true)"
      last="$(grep -o -E '^\[[0-9TZ:-]{20}\]' "$f" | tail -n 1 | tr -d '[]' || true)"
      ;;
  esac
  printf '%s\t%s' "${first:--}" "${last:--}"
}

# Last recorded value for a file: "<bytes> <sha>" of its last row with a status.
last_row() { awk -F'\t' -v f="$1" -v s="$2" '$3==f && $2==s {r=$4" "$5} END{print r}' "${MANIFEST}"; }
append() { printf '%s\t%s\t%s\t%s\t%s\t%s\n' "${RUN_UTC}" "$1" "$2" "$3" "$4" "$5" >> "${MANIFEST}"; }

final_list=()
partial_list=()
for path in "${SRC}"/*; do
  [ -f "$path" ] || continue
  name="$(basename "$path")"
  age=$(( NOW - $(stat -f %m "$path") ))
  if [[ "$name" =~ ^([0-9]{8})_ ]] && [ "${BASH_REMATCH[1]}" \< "${TODAY}" ] && [ "$age" -ge "${FINAL_QUIET_SEC}" ]; then
    final_list+=("$name")
  else
    partial_list+=("$name")
  fi
done

alerts=0
final_sync=()     # final files not yet verified at the destination
partial_sync=()
final_hashes=()   # "name sha [repair]" entries hashed this run, verified after sync
for name in ${final_list[@]+"${final_list[@]}"}; do
  src_sha="$(sha_of "${SRC}/${name}")"
  recorded="$(last_row "$name" final)"
  rec_sha="${recorded#* }"
  if [ -n "$recorded" ] && [ "$rec_sha" != "$src_sha" ]; then
    log "ALERT: ${name} changed at source after being recorded final; backup copy left untouched"
    append SOURCE_CHANGED "$name" "$(bytes_of "${SRC}/${name}")" "$src_sha" "$(data_range "${SRC}/${name}")"
    alerts=$(( alerts + 1 ))
    continue
  fi
  if [ -n "$recorded" ] && [ -f "${BACKUP_DEST}/${name}" ] && [ "$(sha_of "${BACKUP_DEST}/${name}")" = "$src_sha" ]; then
    continue   # already final and verified at both ends
  fi
  final_sync+=("$name")
  final_hashes+=("${name} ${src_sha} ${recorded:+repair}")
done
for name in ${partial_list[@]+"${partial_list[@]}"}; do partial_sync+=("$name"); done

# Bytes copied = size of every file rsync reports as transferred (">f").
# The list file is our own temp file outside data/.
copied=0
sync_files() {   # sync_files <extra rsync flag or ""> name...
  local flag="$1"; shift
  [ "$#" -gt 0 ] || return 0
  local list out flags name
  list="$(mktemp)"
  printf '%s\n' "$@" > "$list"
  out="$(rsync -rt ${flag:+"$flag"} --modify-window=2 --itemize-changes --files-from="$list" "${SRC}/" "${BACKUP_DEST}/")"
  rm -f "$list"
  [ -z "$out" ] || printf '%s\n' "$out"
  while read -r flags name; do
    case "$flags" in '>f'*) copied=$(( copied + $(bytes_of "${BACKUP_DEST}/${name}") )) ;; esac
  done <<< "$out"
}
# Final files are copied with --ignore-times: a backup copy corrupted in place
# can keep its size and mtime, which rsync's quick check would not notice.
sync_files --ignore-times ${final_sync[@]+"${final_sync[@]}"}
sync_files "" ${partial_sync[@]+"${partial_sync[@]}"}
to_sync_count=$(( ${#final_sync[@]} + ${#partial_sync[@]} ))

for entry in ${final_hashes[@]+"${final_hashes[@]}"}; do
  set -- $entry
  name="$1"; src_sha="$2"; kind="${3:-}"
  dest_sha="$(sha_of "${BACKUP_DEST}/${name}")"
  if [ "$dest_sha" != "$src_sha" ]; then
    log "ALERT: ${name} destination hash differs from source after copy"
    append DEST_MISMATCH "$name" "$(bytes_of "${BACKUP_DEST}/${name}")" "$dest_sha" "$(data_range "${BACKUP_DEST}/${name}")"
    alerts=$(( alerts + 1 ))
    continue
  fi
  status=final; [ "$kind" = repair ] && status=repaired
  append "$status" "$name" "$(bytes_of "${BACKUP_DEST}/${name}")" "$dest_sha" "$(data_range "${BACKUP_DEST}/${name}")"
  log "${status}: ${name} sha256 verified at source and destination"
done

for name in ${partial_list[@]+"${partial_list[@]}"}; do
  copy="${BACKUP_DEST}/${name}"
  [ -f "$copy" ] || continue
  b="$(bytes_of "$copy")"; s="$(sha_of "$copy")"
  if [ "$(last_row "$name" partial)" != "${b} ${s}" ]; then
    append partial "$name" "$b" "$s" "$(data_range "$copy")"
    log "partial: ${name} snapshot ${b} bytes"
  fi
done

elapsed=$(( $(date -u +%s) - START ))
log "done: ${#final_list[@]} final, ${#partial_list[@]} partial, ${to_sync_count} synced, ${copied} bytes copied, ${elapsed}s, alerts=${alerts}"
[ "$alerts" -eq 0 ] || exit 2
