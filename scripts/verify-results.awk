# Host-side validation: modules first, untrusted container TSV second.
# Exit 0: all requested PASS; 1: coherent check failure; 2: invalid/incomplete evidence.
function error(message) {
  print message >> errors
  invalid = 1
}
function selected(check) { return mode == "all" || mode == check }
function inspect_log(key, path,    line,code,duration,state,skip) {
  while ((getline line < path) > 0) {
    if (line ~ /^exit_code=/) { code = substr(line,11); codes++ }
    if (line ~ /^elapsed_seconds=/) { duration = substr(line,17); durations++ }
    if (line ~ /^status=/) { state = substr(line,8); states++ }
    if (line ~ /"Action":"skip".*"Test":/) skip = 1
  }
  close(path)
  if (codes != 1 || durations != 1 || states != 1 || code != exits[key] || duration != times[key] || state != statuses[key]) {
    error("Log/TSV mismatch or missing log: " path); bad[key] = 1
  }
  if (exits[key] == 0 && selected_test[key] && skip && statuses[key] != "BLOCKED") {
    error("Skipped named test reported as success: " key); bad[key] = 1
  }
  if (statuses[key] == "BLOCKED" && exits[key] == 0 && !skip) {
    error("BLOCKED with exit 0 lacks named skip evidence: " key); bad[key] = 1
  }
  codes = durations = states = 0
}
BEGIN {
  FS = OFS = "\t"
  split("build vet test race", checks, " ")
}
FNR == NR {
  module = $0
  sub(/\/go.mod$/, "", module)
  if (module == "go.mod") module = "."
  modules[++count] = module
  known[module] = count
  next
}
FNR == 1 {
  if ($0 != "module\tcheck\tstatus\texit_code\telapsed_seconds") error("Invalid TSV header")
  next
}
{
  key = $1 SUBSEP $2
  if (NF != 5 || !($1 in known) || $2 !~ /^(build|vet|test|race)$/ || !selected($2)) {
    error("Unexpected or malformed result row " FNR); next
  }
  if (seen[key]++) { error("Duplicate result: " $1 " " $2); bad[key] = 1; next }
  statuses[key] = $3; exits[key] = $4; times[key] = $5
  selected_test[key] = ($2 == "test" || $2 == "race")
  if ($3 !~ /^(PASS|FAIL|BLOCKED)$/ || $4 !~ /^[0-9]+$/ || $4+0 > 255 || $5 !~ /^[0-9]+$/ || ($3 == "PASS" && $4 != 0) || ($3 == "FAIL" && $4 == 0)) {
    error("Inconsistent status/exit/duration: " $1 " " $2); bad[key] = 1
  }
  inspect_log(key, evidence "/module-" known[$1] "-" $2 ".txt")
}
END {
  print "module", "check", "status", "exit_code", "elapsed_seconds"
  for (i = 1; i <= count; i++) {
    for (j = 1; j <= 4; j++) {
      check = checks[j]; key = modules[i] SUBSEP check
      if (!selected(check)) {
        print modules[i], check, "NOT_RUN", "UNAVAILABLE", 0
      } else if (!(key in seen) || bad[key]) {
        if (!(key in seen)) error("Missing result: " modules[i] " " check)
        print modules[i], check, "BLOCKED", "UNAVAILABLE", 0
        failed = 1
      } else {
        print modules[i], check, statuses[key], exits[key], times[key]
        if (statuses[key] != "PASS") failed = 1
      }
    }
  }
  if (!invalid && ((runner_rc == 0 && failed) || (runner_rc != 0 && !failed))) error("Runner exit contradicts check results: " runner_rc)
  if (invalid) exit 2
  if (failed) exit 1
  exit 0
}
