#!/bin/bash
# Steam Deck launcher for Riffcaster. Add this file to Steam as a non-Steam game.
# Opens Chrome full screen on the local index.html, with sound allowed without a tap.
DIR="$(cd "$(dirname "$0")" && pwd)"
exec flatpak run com.google.Chrome \
  --kiosk --start-fullscreen \
  --autoplay-policy=no-user-gesture-required \
  --user-data-dir="$HOME/.local/share/riffcaster-chrome" \
  "file://$DIR/index.html"
