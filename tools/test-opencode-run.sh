#!/usr/bin/env bash
# Self-test for tools/opencode-run.sh against a fake opencode. Run by
# self-lint.yml. Exit 0 only when every case passes.
here="$(cd "$(dirname "$0")" && pwd)"
fake="$(mktemp -d)"
cat > "$fake/opencode" << 'EOF'
#!/usr/bin/env bash
echo "fake opencode, model=$MODEL"
echo "$MODEL ${OPENCODE_CONFIG_CONTENT:-none}" >> "$RUNNER_TEMP/configs"
case "$MODEL" in
  *-free)
    echo 'Free usage limit reached {"type":"FreeUsageLimitError"} "retry-after": "4079"'
    sleep 30; exit 124 ;;
  *asks*)
    # Real opencode 1.19.6 output, run 51363242048, 2026-12-23.
    echo '[15:04:17.968] INFO (#8418): asking {'
    echo '  id: "per_2a36e81300010DpHlnuEiEvW2E",'
    echo '  permission: "external_directory",'
    echo '  patterns: [ "/tmp/*" ],'
    echo '}'
    sleep 30; exit 124 ;;
  *broken*) echo "real failure"; exit 1 ;;
  *) echo "done on $MODEL"; exit 0 ;;
esac
EOF
chmod +x "$fake/opencode"
export PATH="$fake:$PATH" RUNNER_TEMP="$fake"
fails=0
check() {
  if [ "$1" = "$2" ]; then echo "PASS $3"; else echo "FAIL $3 (want exit $1, got $2)"; fails=1; fi
}
MODEL=x/a-free FALLBACK_MODELS="x/haiku x/luna" "$here/opencode-run.sh" > /dev/null 2>&1
check 0 $? "free hits its limit, the next model finishes"
want='x/a-free {"small_model":"x/a-free"}
x/haiku {"small_model":"x/haiku"}'
if [ "$(cat "$fake/configs")" = "$want" ]; then
  echo "PASS the title call uses the model of the run, never one opencode picks"
else
  echo "FAIL the title call is left to opencode: $(cat "$fake/configs")"; fails=1
fi
MODEL=x/a-free FALLBACK_MODELS="x/b-free" "$here/opencode-run.sh" > /dev/null 2>&1
check 3 $? "every model limited stops with exit 3"
MODEL=x/broken FALLBACK_MODELS="x/haiku" "$here/opencode-run.sh" > /dev/null 2>&1
check 1 $? "a real failure does not fall through"
MODEL=x/haiku "$here/opencode-run.sh" > /dev/null 2>&1
check 0 $? "no fallbacks, first model finishes"
MODEL=x/asks FALLBACK_MODELS="x/haiku" "$here/opencode-run.sh" > "$fake/asks.out" 2>&1
check 4 $? "a permission prompt stops at once, no other model"
if grep -q 'permission: "external_directory" patterns: \[ "/tmp/\*" \]' "$fake/asks.out"; then
  echo "PASS the error names the permission and the path"
else
  echo "FAIL the error does not name the permission and the path"; fails=1
fi
rm -rf "$fake"
exit "$fails"
