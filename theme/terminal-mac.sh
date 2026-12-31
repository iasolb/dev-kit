#!/usr/bin/env bash
# Mac Terminal: Comic Mono (with icons) and the Purple Sketchbook colors on the
# default profile. Font from theme/fonts, colors from theme/palette.json.
# Undo: set the profile's font back in Terminal > Settings > Profiles.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
palette="$here/palette.json"
cp "$here/fonts/comic-mono-nerd/"*.ttf "$HOME/Library/Fonts/"

# plutil reads JSON natively on macOS, so no extra tools.
get() { plutil -extract "$1" raw -o - "$palette"; }

# Terminal wants 16-bit RGB: each 8-bit channel times 257.
rgb16() {
  local hex="${1#\#}"
  printf '{%d, %d, %d}' $((16#${hex:0:2} * 257)) $((16#${hex:2:2} * 257)) $((16#${hex:4:2} * 257))
}

font="$(get font.terminalPostScript)"
profile="$(defaults read com.apple.Terminal "Default Window Settings")"

osascript \
  -e "tell application \"Terminal\" to set background color of settings set \"$profile\" to $(rgb16 "$(get terminal.background)")" \
  -e "tell application \"Terminal\" to set normal text color of settings set \"$profile\" to $(rgb16 "$(get terminal.foreground)")" \
  -e "tell application \"Terminal\" to set cursor color of settings set \"$profile\" to $(rgb16 "$(get terminal.cursorColor)")"

# A freshly copied font takes a moment to register, and until then Terminal
# silently keeps the old one, so retry until it reads back.
for _ in 1 2 3 4 5 6 7 8 9 10; do
  got="$(osascript \
    -e "tell application \"Terminal\" to set font name of settings set \"$profile\" to \"$font\"" \
    -e "tell application \"Terminal\" to get font name of settings set \"$profile\"")"
  if [ "$got" = "$font" ]; then
    echo "Terminal profile '$profile' is on $(get font.terminal)."
    exit 0
  fi
  sleep 1
done
echo "Terminal did not take $font (still '$got'). Open Terminal > Settings > Profiles and pick it by hand." >&2
exit 1
