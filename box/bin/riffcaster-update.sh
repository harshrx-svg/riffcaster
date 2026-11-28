#!/bin/bash
# At boot, if the box is online, fetch the newest Riffcaster from its home address.
# Keeps the current game if the download fails or doesn't look like the game, so a bad network never breaks play.
set -u
GAME=/opt/riffcaster/game/index.html
URL=$(cat /opt/riffcaster/game/source-url 2>/dev/null || echo https://harshrx-svg.github.io/riffcaster/index.html)
TMP=$(mktemp)
if curl -fsSL --max-time 20 "$URL" -o "$TMP" && grep -q 'Riffcaster' "$TMP" && [ "$(stat -c %s "$TMP")" -gt 100000 ]; then
  if ! cmp -s "$TMP" "$GAME"; then
    cp "$GAME" "$GAME.previous" 2>/dev/null || true
    install -m 644 "$TMP" "$GAME"
    echo "Riffcaster updated from $URL"
  fi
fi
rm -f "$TMP"
exit 0
