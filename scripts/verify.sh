#!/usr/bin/env bash
# Local-first verification. No image pulls, installs, application startup or network.
set -euo pipefail
umask 077

if [[ ${1:-} == --container ]]; then
  cd /work/source
  {
    date -u +%FT%TZ
    cat /etc/os-release
    uname -sm
    go version
    go env GOOS GOARCH CGO_ENABLED GOTOOLCHAIN GOFLAGS GOPROXY GOSUMDB GOWORK GOMODCACHE
    gcc --version | head -1
    echo 'Race support: linux/arm64, CGO_ENABLED=1, gcc present; actual result in race log.'
    echo 'Network interfaces:'; cat /proc/net/route
  } > /evidence/environment.txt
  overall=0
  index=0
  while IFS= read -r mod; do
    index=$((index + 1))
    module=$(dirname "$mod")
    cd "/work/source/$module"
    for check in build vet test race; do
      [[ $VERIFY_MODE == all || $VERIFY_MODE == "$check" ]] || continue
      args=(go "$check" ./...)
      case "$check" in
        test) args=(go test -count=1 -json -timeout=5m ./...);;
        race) args=(go test -race -count=1 -json -timeout=5m ./...);;
      esac
      log="/evidence/module-$index-$check.txt"
      printf '%s\n' "module=$module" "command=${args[*]}" > "$log"
      started=$SECONDS
      rc=0
      "${args[@]}" > /tmp/check-output 2>&1 || rc=$?
      elapsed=$((SECONDS - started))
      # No credentials are admitted; additionally redact long hex fixtures from output.
      sed -E 's/[[:xdigit:]]{64,}/[REDACTED_HEX]/g' /tmp/check-output >> "$log"
      status=PASS
      if (( rc != 0 )); then
        status=FAIL
        if grep -Eq 'module lookup disabled by GOPROXY=off|toolchain not available|requires go >=|race requires cgo|race is not supported|fork/exec .*permission denied' /tmp/check-output; then
          status=BLOCKED
        fi
      elif [[ $check == test || $check == race ]]; then
        if grep -Eq '"Action":"skip".*"Test":' /tmp/check-output; then status=BLOCKED; fi
      fi
      printf '\nexit_code=%s\nelapsed_seconds=%s\nstatus=%s\n' "$rc" "$elapsed" "$status" >> "$log"
      printf '%s\t%s\t%s\t%s\t%s\n' "$module" "$check" "$status" "$rc" "$elapsed" >> /evidence/results.tsv
      [[ $status == PASS ]] || overall=1
      echo "$module $check $status exit=$rc ${elapsed}s"
    done
  done < /evidence/modules.txt
  exit "$overall"
fi

mode=${1:-all}
case "$mode" in all|build|vet|test|race) ;; *) echo 'Usage: scripts/verify.sh [all|build|vet|test|race]' >&2; exit 2;; esac
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
output=${VERIFY_OUTPUT_DIR:-$root/.local-ci}
mkdir -p "$output"
evidence=$(mktemp -d "$output/run-XXXXXXXX")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
printf 'module\tcheck\tstatus\texit_code\telapsed_seconds\n' > "$evidence/results.tsv"
printf 'Evidence: %s\n' "$evidence"
block() {
  printf '%s\n' "$*" > "$evidence/blocked.txt"
  for check in build vet test race; do
    status=NOT_RUN
    [[ $mode != all && $mode != "$check" ]] || status=BLOCKED
    printf '.\t%s\t%s\tUNAVAILABLE\t0\n' "$check" "$status" >> "$evidence/results.tsv"
  done
  echo "BLOCKED: $*" >&2
  exit 2
}
command -v docker >/dev/null || block 'Docker unavailable; no host execution fallback.'
mkdir -p "$work/source"
# Include untracked Go files too. Never mount the checkout, .git, env, YAML or databases.
while IFS= read -r file; do
  [[ ! -L $file ]] || block "Symlink source requires a new safety review: $file"
  mkdir -p "$work/source/$(dirname "$file")"
  cp "$file" "$work/source/$file"
done < <(find . -type d \( -name .git -o -name vendor -o -name .local-ci \) -prune -o \( -name '*.go' -o -name go.mod -o -name go.sum \) -print | LC_ALL=C sort)
(cd "$work/source" && find . -type f | LC_ALL=C sort | while IFS= read -r file; do shasum -a 256 "$file"; done) > "$evidence/source-manifest.txt"
source_hash=$(shasum -a 256 "$evidence/source-manifest.txt" | awk '{print $1}')
printf '%s\n' "$source_hash" > "$evidence/source.sha256"
find "$work/source" -name go.mod | sed "s|$work/source/||" | LC_ALL=C sort > "$evidence/modules.txt"
[[ -s $evidence/modules.txt ]] || block 'No Go modules found.'
git rev-parse HEAD > "$evidence/commit.txt"
git status --porcelain > "$evidence/worktree.txt"
shasum -a 256 scripts/verify.sh > "$evidence/verifier.sha256"
expected=$(cat docs/engineering/local-ci-audited-source.sha256) || block 'Audited source digest unavailable.'
[[ $source_hash == "$expected" ]] || block "Source audit mismatch: $source_hash. Review tests, initializers and dependencies before updating audited digest."
image=${VERIFY_IMAGE:-polymarket-engineering-lab:day0-builder}
docker image inspect "$image" --format '{{.Id}}' > "$evidence/image-id.txt" 2> "$evidence/docker-error.txt" || block 'Existing builder image unavailable; no pull/build attempted.'
image_id=$(cat "$evidence/image-id.txt")
printf '%s\n' "$image" > "$evidence/image-tag.txt"
# Mounts use only disposable source, verifier and fresh evidence. env -i drops image env.
cp scripts/verify.sh "$work/verify.sh"
name="local-ci-issue11-$$"
rc=0
docker create --name "$name" --pull=never --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges --pids-limit 512 --cpus 2 --memory 4g \
  --tmpfs /tmp:rw,exec,nosuid,nodev,size=2g --tmpfs /root/.cache:rw,nosuid,nodev,size=1g \
  --mount "type=bind,src=$work/source,dst=/work/source" \
  --mount "type=bind,src=$work/verify.sh,dst=/verify.sh,readonly" \
  --mount "type=bind,src=$evidence,dst=/evidence" \
  --workdir /work/source --entrypoint /usr/bin/env "$image_id" \
  -i PATH=/usr/local/go/bin:/usr/bin:/bin HOME=/tmp/home TMPDIR=/tmp \
  GOTOOLCHAIN=local GOENV=off GOWORK=off GOFLAGS=-mod=readonly \
  GOPROXY=off GOSUMDB=off GOMODCACHE=/root/go/pkg/mod GOCACHE=/root/.cache/go-build \
  CGO_ENABLED=1 DB_PATH=/tmp/trades.db BOT_DB_PATH=/tmp/bot.db \
  ENABLE_MAIN_STRATEGY=false ENABLE_PATTERN_STRATEGY=false SNIPER_MODE=false \
  VERIFY_MODE="$mode" /bin/bash /verify.sh --container > "$evidence/container-id.txt" || block 'Container creation failed.'
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
# Deliberately record only safe configuration fields, never all image environment.
docker inspect "$name" --format 'network={{.HostConfig.NetworkMode}} readonly={{.HostConfig.ReadonlyRootfs}} privileged={{.HostConfig.Privileged}} caps={{json .HostConfig.CapDrop}} mounts={{range .Mounts}}{{.Destination}} {{end}} memory={{.HostConfig.Memory}} nano_cpus={{.HostConfig.NanoCpus}}' > "$evidence/isolation.txt"
docker start -a "$name" > "$evidence/runner.txt" 2>&1 || rc=$?
docker inspect "$name" --format 'exit={{.State.ExitCode}} oom={{.State.OOMKilled}} error={{.State.Error}}' >> "$evidence/isolation.txt"
# Missing results (crash/OOM/interruption) can never become PASS.
while IFS= read -r mod; do
  module=$(dirname "$mod")
  for check in build vet test race; do
    if ! awk -F '\t' -v m="$module" -v c="$check" '$1==m && $2==c {found=1} END {exit !found}' "$evidence/results.tsv"; then
      status=NOT_RUN
      if [[ $mode == all || $mode == "$check" ]]; then status=BLOCKED; rc=2; fi
      printf '%s\t%s\t%s\tUNAVAILABLE\t0\n' "$module" "$check" "$status" >> "$evidence/results.tsv"
    fi
  done
done < "$evidence/modules.txt"
cat "$evidence/results.tsv"
exit "$rc"
