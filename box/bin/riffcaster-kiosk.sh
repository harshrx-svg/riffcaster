#!/bin/bash
# Runs inside Cage (a full-screen Wayland session) on the TV. Opens the game in Chromium kiosk mode.
# Cage exits when Chromium exits, and systemd starts it again, so a crash comes straight back to the game.
set -u
PROFILE=/var/lib/riffcaster/chrome
URL=${RIFFCASTER_URL:-http://localhost/}

# wait (up to 30 s) for the box server so the TV never shows a "can't connect" page
for _ in $(seq 60); do curl -fsS -o /dev/null "${URL}box/api/info" && break; sleep 0.5; done

# Allow MIDI (drum kits, keyboards) for the game without a permission bubble no one can click,
# and clear the "Chromium didn't shut down correctly" flag left by pulling the plug.
/opt/riffcaster/bin/riffcaster-chrome-prefs.py "$PROFILE" "$URL" || true

BROWSER=$(command -v chromium || command -v chromium-browser)
exec "$BROWSER" \
  --kiosk "$URL" \
  --user-data-dir="$PROFILE" \
  --ozone-platform=wayland \
  --autoplay-policy=no-user-gesture-required \
  --use-fake-ui-for-media-stream \
  --no-first-run --noerrdialogs --disable-infobars \
  --disable-session-crashed-bubble --hide-crash-restore-bubble \
  --disable-features=Translate,MediaRouter,HardwareMediaKeyHandling \
  --check-for-update-interval=31536000 \
  --password-store=basic \
  --overscroll-history-navigation=0 \
  --disable-pinch
