#!/usr/bin/env bash
# Self-test for tools/opencode-run.sh against a fake opencode. Run by
# self-lint.yml. Exit 0 only when every case passes.
here="$(cd "$(dirname "$0")" && pwd)"
fake="$(mktemp -d)"
cat > "$fake/opencode" << 'EOF'
#!/usr/bin/env bash
echo "fake opencode, model=$MODEL"
case "$MODEL" in
  *-free)
    echo 'Free usage limit reached {"type":"FreeUsageLimitError"} "retry-after": "4079"'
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
MODEL=x/a-free FALLBACK_MODELS="x/b-free" "$here/opencode-run.sh" > /dev/null 2>&1
check 3 $? "every model limited stops with exit 3"
MODEL=x/broken FALLBACK_MODELS="x/haiku" "$here/opencode-run.sh" > /dev/null 2>&1
check 1 $? "a real failure does not fall through"
MODEL=x/haiku "$here/opencode-run.sh" > /dev/null 2>&1
check 0 $? "no fallbacks, first model finishes"
rm -rf "$fake"
exit "$fails"
