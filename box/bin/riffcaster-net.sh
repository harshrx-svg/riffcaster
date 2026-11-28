#!/bin/bash
# Riffcaster Box networking.
#   riffcaster-net.sh boot      wait for a known network; if none turns up, start the box's own Wi-Fi hotspot
#   riffcaster-net.sh hotspot   start the hotspot now
#   riffcaster-net.sh status    print what the box is connected to
# The hotspot name and password are written to /run/riffcaster/hotspot.json so the TV can show them (and a QR code).
set -u
STATE=/var/lib/riffcaster
RUN=/run/riffcaster
CON=riffcaster-hotspot
WAIT=${RIFFCASTER_NET_WAIT:-40}

wifi_dev() { nmcli -t -f DEVICE,TYPE device status 2>/dev/null | awk -F: '$2=="wifi"{print $1; exit}'; }

online() {
  # any active connection other than loopback and our own hotspot counts
  nmcli -t -f NAME,TYPE connection show --active 2>/dev/null | grep -v -e '^lo:' -e "^$CON:" | grep -q .
}

hotspot() {
  local dev; dev=$(wifi_dev)
  [ -n "$dev" ] || { echo "No Wi-Fi hardware, so no hotspot. Use a network cable."; return 1; }
  local mac suffix pw ssid
  mac=$(cat "/sys/class/net/$dev/address" 2>/dev/null | tr -d ':' | tr 'a-f' 'A-F')
  suffix=${mac: -4}
  ssid="Riffcaster-${suffix:-BOX}"
  if [ ! -s "$STATE/hotspot-password" ]; then
    # 8 characters, no look-alikes (0/O, 1/l/I), easy to read off a TV
    tr -dc 'abcdefghjkmnpqrstuvwxyz23456789' </dev/urandom | head -c 8 >"$STATE/hotspot-password"
  fi
  pw=$(cat "$STATE/hotspot-password")
  nmcli connection delete "$CON" >/dev/null 2>&1
  if nmcli device wifi hotspot ifname "$dev" con-name "$CON" ssid "$ssid" password "$pw" >/dev/null; then
    # don't come back by itself next boot; the boot check decides
    nmcli connection modify "$CON" connection.autoconnect no >/dev/null 2>&1
    mkdir -p "$RUN"
    printf '{"ssid":"%s","password":"%s","ip":"10.42.0.1"}\n' "$ssid" "$pw" >"$RUN/hotspot.json"
    echo "Hotspot $ssid is on (password $pw)."
  else
    echo "Could not start the hotspot." >&2; return 1
  fi
}

case "${1:-status}" in
  boot)
    rm -f "$RUN/hotspot.json"
    for _ in $(seq "$WAIT"); do online && { echo "Network is up."; exit 0; }; sleep 1; done
    echo "No known network after ${WAIT}s, starting the box's own Wi-Fi."
    hotspot ;;
  hotspot) hotspot ;;
  status)
    nmcli -t -f NAME,TYPE,DEVICE connection show --active
    [ -f "$RUN/hotspot.json" ] && cat "$RUN/hotspot.json" ;;
  *) echo "usage: $0 boot|hotspot|status" >&2; exit 2 ;;
esac
