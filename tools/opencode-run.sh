#!/usr/bin/env bash
# Run `opencode github run` down Ian's model ranking (2026-12-23):
#   1. free when available, 2. claude-haiku-5-5, 3. gpt-6-luna,
#   4. none left: stop and say so (time to look for another cheap model).
# MODEL is the first pick; FALLBACK_MODELS (space separated) are tried in
# order when a model refuses with a usage limit. Without this, opencode
# retries a limit until the job's time cap (two runs on 2026-12-23 sat 20
# minutes on "Free usage limit reached", retry-after 4079s, and built nothing).
#
# Moves to the next model on (each seen in a real run log, never guessed):
#   FreeUsageLimitError   the free model's usage limit (2026-12-23)
# Not a move: a paid balance running out. That is the spending cap working.
#
# small_model is the run's own model. opencode titles every session with a
# side call, and unless told it picks a model itself: gpt-5.4-nano, which is
# not enabled here, so every run left a 403 (found 2026-12-29).
#
# Stops outright, exit 4, no other model (also from real logs):
#   "): asking {"   the agent asked for a permission ("external_directory
#                   /tmp/*" on 2026-12-23). Nobody can answer in CI, so two
#                   runs waited 17 minutes for the cap. Not the model's fault.
#
# Usage, in a workflow step with opencode on PATH and MODEL set:
#   curl -fsSL "$KIT_RAW/tools/opencode-run.sh" -o "$RUNNER_TEMP/opencode-run.sh"
#   chmod +x "$RUNNER_TEMP/opencode-run.sh"
#   "$RUNNER_TEMP/opencode-run.sh"
# Exit: opencode's own status, 3 when every model hit its limit, 4 when the
# agent asked for a permission.
set -uo pipefail

run_one() {
  local model="$1" log="${RUNNER_TEMP:-/tmp}/opencode-run.$$.log"
  : > "$log"
  echo "::notice::Agent model: $model"
  MODEL="$model" OPENCODE_CONFIG_CONTENT="{\"small_model\":\"$model\"}" \
    opencode github run > "$log" 2>&1 &
  local pid=$!
  tail -n +1 -f "$log" &
  local tailer=$!
  trap 'kill "$tailer" 2> /dev/null' RETURN
  while kill -0 "$pid" 2> /dev/null; do
    if grep -q "): asking {" "$log"; then
      local what
      what=$(grep -A4 "): asking {" "$log" | grep -E "permission:|patterns:" | sed -E 's/^ +//; s/,$//' | paste -sd ' ' -)
      echo "::error::The agent asked for a permission nobody in CI can grant, so it would wait until the time cap (${what}). Usually the order sent it outside the repo (a path like /tmp); keep its files inside the checkout."
      kill "$pid" 2> /dev/null
      sleep 2
      kill -9 "$pid" 2> /dev/null
      return 4
    fi
    if grep -q "FreeUsageLimitError" "$log"; then
      local retry
      retry=$(grep -o '"retry-after": "[0-9]*"' "$log" | head -n 1 | grep -o '[0-9]*' || true)
      echo "::warning::$model hit its usage limit${retry:+ (resets in about $((retry / 60)) min)}."
      kill "$pid" 2> /dev/null
      sleep 2
      kill -9 "$pid" 2> /dev/null
      return 99
    fi
    sleep 5
  done
  wait "$pid"
}

for model in ${MODEL:?MODEL must be set} ${FALLBACK_MODELS:-}; do
  run_one "$model"
  status=$?
  [ "$status" -ne 99 ] && exit "$status"
done
echo "::error::Every model in the ranking hit its usage limit (${MODEL} ${FALLBACK_MODELS:-}). Next step in the ranking: find another cheap model."
exit 3
