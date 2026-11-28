#!/usr/bin/env python3
"""Prepare the kiosk's Chromium profile before each start.

* Grants Web MIDI (and MIDI SysEx) to the game's own address, so MIDI drum kits and keyboards work without a
  permission bubble that nobody can click on a TV.
* Marks the last session as a clean exit, so pulling the power never brings up a "restore pages?" bar.

usage: riffcaster-chrome-prefs.py <profile dir> <game url>
"""
import json
import os
import sys
import urllib.parse

profile, url = sys.argv[1], sys.argv[2]
u = urllib.parse.urlparse(url)
origin = f"{u.scheme}://{u.hostname}:{u.port or (443 if u.scheme == 'https' else 80)},*"

path = os.path.join(profile, 'Default', 'Preferences')
os.makedirs(os.path.dirname(path), exist_ok=True)
try:
    with open(path) as f:
        prefs = json.load(f)
except Exception:
    prefs = {}

exc = prefs.setdefault('profile', {}).setdefault('content_settings', {}).setdefault('exceptions', {})
for kind in ('midi', 'midi_sysex'):
    exc.setdefault(kind, {})[origin] = {'setting': 1}   # 1 = allow
prefs['profile']['exit_type'] = 'Normal'
prefs['profile']['exited_cleanly'] = True

tmp = path + '.tmp'
with open(tmp, 'w') as f:
    json.dump(prefs, f)
os.replace(tmp, path)
