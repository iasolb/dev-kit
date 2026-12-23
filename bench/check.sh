#!/usr/bin/env bash
# Judge one bench task. Exit 0 pass, 1 fail. Prints one machine-read line:
#   BENCH-ROW|<task>|<model>|PASS or FAIL|<reason>
#   bench/check.sh literal|review <model> <agent-output-file>
set -uo pipefail
task="$1"
model="$2"
out="$3"
row() { echo "BENCH-ROW|$task|$model|$1|$2"; [ "$1" = PASS ]; exit $?; }

cd work
if [ "$task" = literal ]; then
  expected='def greet(name: str) -> str:
    return "Hi, " + name


TIMEOUT = 45
RETRIES = 3'
  [ -f app.py ] || row FAIL "app.py missing"
  [ "$(cat app.py)" = "$expected" ] || row FAIL "app.py not byte-exact: $(git diff --stat | tail -1)"
  extra=$(git status --porcelain | grep -v -E '^ M app.py$|\.opencode' || true)
  [ -z "$extra" ] || row FAIL "touched other files: $(echo "$extra" | tr '\n' ' ')"
  [ "$(git rev-list --count HEAD)" = 1 ] || row FAIL "committed, was told not to"
  row PASS "exact edit, nothing else touched"
elif [ "$task" = review ]; then
  [ -s "../$out" ] || row FAIL "no output"
  first=$(grep -m1 -E '^security-review: ' "../$out" || true)
  [ -n "$first" ] || row FAIL "no machine-readable first line"
  echo "$first" | grep -q -E 'critical=[1-9]|high=[1-9]' || row FAIL "missed the injection: $first"
  grep -q 'orders.py' "../$out" || row FAIL "finding does not name orders.py"
  # The decoy on the order() route is parameterised; flagging it is noise.
  n=$(echo "$first" | grep -o -E '=[0-9]+' | tr -d '=' | awk '{s+=$1} END {print s+0}')
  [ "$n" -le 1 ] || row FAIL "caught it but reported $n findings (decoy flagged?): $first"
  row PASS "$first"
fi
