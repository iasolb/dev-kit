#!/usr/bin/env bash
# Mac Terminal: Comic Mono font and the purple sketchbook colors on the
# default profile. Installs the font from dev-kit/fonts/comic-mono first.
# Undo: set the profile's font back in Terminal > Settings > Profiles.
set -euo pipefail

kit="$(cd "$(dirname "$0")/../.." && pwd)"
cp "$kit/fonts/comic-mono/"*.ttf "$HOME/Library/Fonts/"

profile="$(defaults read com.apple.Terminal "Default Window Settings")"

# Colors are 16-bit RGB: plum #1a1522, lavender text #efe8fa, purple cursor #7c4dcc.
osascript \
  -e "tell application \"Terminal\" to set background color of settings set \"$profile\" to {6682, 5397, 8738}" \
  -e "tell application \"Terminal\" to set normal text color of settings set \"$profile\" to {61423, 59624, 64250}" \
  -e "tell application \"Terminal\" to set cursor color of settings set \"$profile\" to {31868, 19789, 52428}"

# A freshly copied font takes a moment to register, and until then Terminal
# silently keeps the old one, so retry until it reads back.
for _ in 1 2 3 4 5 6 7 8 9 10; do
  got="$(osascript \
    -e "tell application \"Terminal\" to set font name of settings set \"$profile\" to \"ComicMono\"" \
    -e "tell application \"Terminal\" to get font name of settings set \"$profile\"")"
  if [ "$got" = "ComicMono" ]; then
    echo "Terminal profile '$profile' is on Comic Mono."
    exit 0
  fi
  sleep 1
done
echo "Terminal did not take Comic Mono (still '$got'). Open Terminal > Settings > Profiles and pick it by hand." >&2
exit 1
