#!/usr/bin/env bash
# Fault injection: temporary source + Docker stub, never real project tests or Docker.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/repo/scripts" "$tmp/repo/docs/engineering/local-ci-audits" "$tmp/bin"
cp "$root/scripts/verify.sh" "$root/scripts/verify-results.awk" "$tmp/repo/scripts/"
printf 'module fixture\n\ngo 1.24.1\n' > "$tmp/repo/go.mod"
image=sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
export MOCK_IMAGE="$image"
cat > "$tmp/bin/docker" <<'MOCK'
#!/usr/bin/env bash
set -eu
case "$1" in
  image)
    if [[ $MOCK_CASE == wrong_image ]]; then echo sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
    else echo "$MOCK_IMAGE"; fi;;
  create)
    : > "$MOCK_STATE"
    for arg in "$@"; do
      case "$arg" in
        type=bind,src=*,dst=/evidence) value=${arg#type=bind,src=}; echo "${value%,dst=/evidence}" >> "$MOCK_STATE";;
        VERIFY_MODE=*) echo "${arg#VERIFY_MODE=}" >> "$MOCK_STATE";;
      esac
    done
    echo fixture;;
  inspect)
    if [[ $* == *'{{.Image}}'* ]]; then
      if [[ $MOCK_CASE == wrong_container_image ]]; then echo sha256:wrong; else echo "$MOCK_IMAGE"; fi
    else echo 'fixture isolation'; fi;;
  start)
    touch "$MOCK_STATE.started"
    evidence=$(sed -n '1p' "$MOCK_STATE")
    mode=$(sed -n '2p' "$MOCK_STATE")
    [[ $MOCK_CASE != missing ]] || exit 137
    for check in build vet test race; do
      [[ $mode == all || $mode == "$check" ]] || continue
      status=PASS; rc=0
      case "$MOCK_CASE" in fail|false_zero) status=FAIL; rc=7;; pass_nonzero) rc=7;; skip) status=BLOCKED;; esac
      log="$evidence/module-1-$check.txt"
      printf 'module=.\ncommand=fixture\n' > "$log"
      if [[ $MOCK_CASE == skip ]]; then printf '%s\n' '{"Action":"skip","Package":"fixture","Test":"TestSkipped"}' >> "$log"; fi
      printf '\nexit_code=%s\nelapsed_seconds=1\nstatus=%s\n' "$rc" "$status" >> "$log"
      printf '.\t%s\t%s\t%s\t1\n' "$check" "$status" "$rc" >> "$evidence/container-results.tsv"
      case "$MOCK_CASE" in
        duplicate) printf '.\t%s\tPASS\t0\t1\n' "$check" >> "$evidence/container-results.tsv";;
        log_mismatch) echo 'status=FAIL' >> "$log";;
        log_missing) rm "$log";;
      esac
    done
    case "$MOCK_CASE" in fail|skip) exit 1;; runner_error) exit 7;; esac;;
  rm) ;;
  *) exit 99;;
esac
MOCK
chmod +x "$tmp/bin/docker"
export PATH="$tmp/bin:$PATH" MOCK_STATE="$tmp/state"
cd "$tmp/repo"
git init -q
git -c user.name=Fixture -c user.email=fixture@example.invalid commit --allow-empty -qm fixture
shasum -a 256 ./go.mod | shasum -a 256 | awk '{print $1}' > docs/engineering/local-ci-audited-source.sha256
printf 'Fixture audit, explicitly authorized by test harness only.\n' > docs/engineering/local-ci-audits/fixture.md
{
  printf 'source_sha256\t%s\n' "$(cat docs/engineering/local-ci-audited-source.sha256)"
  printf 'image_id\t%s\nreviewer\tFixture\nauthorization\tTest fixture only\n' "$image"
  printf 'record\tdocs/engineering/local-ci-audits/fixture.md\nrecord_sha256\t%s\n' "$(shasum -a 256 docs/engineering/local-ci-audits/fixture.md | awk '{print $1}')"
} > docs/engineering/local-ci-audit.tsv
run() {
  local expected=$1 mode=$2 actual=0
  rm -f "$MOCK_STATE.started"
  bash scripts/verify.sh "$mode" > "$tmp/output" 2>&1 || actual=$?
  [[ $actual == "$expected" ]] || { cat "$tmp/output"; echo "$MOCK_CASE expected $expected got $actual"; exit 1; }
  latest=$(sed -n 's/^Evidence: //p' "$tmp/output")
}
export MOCK_CASE=pass
run 0 build
[[ $(awk -F '\t' '$3=="NOT_RUN" {n++} END {print n+0}' "$latest/results.tsv") == 3 ]]
run 0 all
export MOCK_CASE=fail
run 1 all
grep -q $'race\tFAIL\t7' "$latest/results.tsv"
for MOCK_CASE in false_zero pass_nonzero runner_error missing duplicate log_mismatch log_missing; do
  export MOCK_CASE
  run 2 all
  [[ -s $latest/validation-errors.txt ]]
done
export MOCK_CASE=skip
run 1 test
grep -q $'test\tBLOCKED\t0' "$latest/results.tsv"
for MOCK_CASE in wrong_image wrong_container_image; do
  export MOCK_CASE
  run 2 build
  [[ ! -e $MOCK_STATE.started ]]
done
export MOCK_CASE=pass
printf '\nTampered audit record\n' >> docs/engineering/local-ci-audits/fixture.md
run 2 build
[[ ! -e $MOCK_STATE.started ]]
grep -q 'Audit record checksum mismatch' "$latest/blocked.txt"
# Restore the exact reviewed fixture record, never refresh a digest to accept tampering.
printf 'Fixture audit, explicitly authorized by test harness only.\n' > docs/engineering/local-ci-audits/fixture.md
printf 'package fixture\n' > unsafe_test.go
run 2 test
[[ ! -e $MOCK_STATE.started ]]
grep -q 'Source audit mismatch' "$latest/blocked.txt"
# Even manually replacing the digest alone cannot refresh the review authorization.
cp "$latest/source.sha256" docs/engineering/local-ci-audited-source.sha256
run 2 test
grep -q 'Audit authorization does not match source digest' "$latest/blocked.txt"
[[ ! -e $MOCK_STATE.started ]]
run 2 invalid
pattern='"Action":"skip".*"Test":'
! printf '%s\n' '{"Action":"skip","Package":"empty"}' | grep -Eq "$pattern"
printf '%s\n' '{"Action":"skip","Package":"p","Test":"TestSkipped"}' | grep -Eq "$pattern"
echo 'PASS: single/all PASS, check FAIL, raw exit preservation, false-zero/nonzero contradictions, missing/duplicate rows, log mismatch/missing, named skip, wrong tag/container image, audit tampering, source change, unauthorized digest refresh, invalid mode'
