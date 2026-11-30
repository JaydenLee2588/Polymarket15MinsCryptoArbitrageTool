#!/usr/bin/env bash
# Fault injection for the host orchestrator; never invokes real Docker or project tests.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/repo/scripts" "$tmp/repo/docs/engineering" "$tmp/bin"
cp "$root/scripts/verify.sh" "$tmp/repo/scripts/verify.sh"
printf 'module fixture\n\ngo 1.24.1\n' > "$tmp/repo/go.mod"
cat > "$tmp/bin/docker" <<'MOCK'
#!/usr/bin/env bash
set -eu
case "$1" in
  image) echo sha256:fixture;;
  create)
    for arg in "$@"; do
      case "$arg" in
        type=bind,src=*,dst=/evidence) printf '%s' "${arg#type=bind,src=}" | sed 's/,dst=\/evidence$//' > "$MOCK_STATE";;
      esac
    done
    echo fixture;;
  inspect) echo 'fixture isolation';;
  start)
    evidence=$(cat "$MOCK_STATE")
    if [[ $MOCK_CASE == missing ]]; then exit 137; fi
    if [[ $MOCK_CASE == fail ]]; then
      for check in build vet test race; do
        printf '.\t%s\tFAIL\t7\t1\n' "$check" >> "$evidence/results.tsv"
      done
      exit 7
    fi
    printf '.\tbuild\tPASS\t0\t1\n' >> "$evidence/results.tsv";;
  rm) ;;
  *) exit 99;;
esac
MOCK
chmod +x "$tmp/bin/docker"
export PATH="$tmp/bin:$PATH" MOCK_STATE="$tmp/state"
cd "$tmp/repo"
git init -q
git -c user.name=Fixture -c user.email=fixture@example.invalid commit --allow-empty -qm fixture
# Digest format must match the production snapshot manifest.
shasum -a 256 ./go.mod | shasum -a 256 | awk '{print $1}' > docs/engineering/local-ci-audited-source.sha256
run() {
  local expected=$1 mode=$2
  local actual=0
  bash scripts/verify.sh "$mode" > "$tmp/output" 2>&1 || actual=$?
  [[ $actual == "$expected" ]] || { cat "$tmp/output"; echo "expected $expected got $actual"; exit 1; }
  latest=$(sed -n 's/^Evidence: //p' "$tmp/output")
}
export MOCK_CASE=pass
run 0 build
[[ $(awk -F '\t' '$3=="NOT_RUN" {n++} END {print n+0}' "$latest/results.tsv") == 3 ]]
export MOCK_CASE=fail
run 7 all
grep -q $'race\tFAIL\t7' "$latest/results.tsv"
export MOCK_CASE=missing
run 2 all
[[ $(awk -F '\t' '$3=="BLOCKED" {n++} END {print n+0}' "$latest/results.tsv") == 4 ]]
printf 'package fixture\n' > unsafe_test.go
run 2 test
grep -q 'Source audit mismatch' "$latest/blocked.txt"
run 2 invalid
# A package with no tests is distinct from a skipped named test.
pattern='"Action":"skip".*"Test":'
! printf '%s\n' '{"Action":"skip","Package":"empty"}' | grep -Eq "$pattern"
printf '%s\n' '{"Action":"skip","Package":"p","Test":"TestSkipped"}' | grep -Eq "$pattern"
echo 'PASS: exit propagation, NOT_RUN, missing results, source safety gate, invalid mode, skip classification'
