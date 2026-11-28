#!/bin/bash
# Riffcaster Box installer.
#
# Turns a fresh Raspberry Pi 5 (Raspberry Pi OS Lite, 64-bit) or a small x86 PC (Debian 12/13, minimal install)
# into a plug-and-play game box: it boots straight into Riffcaster full screen on the TV, plays with guitar and drum
# controllers, takes songs from USB sticks or from phones over Wi-Fi, and runs its own Wi-Fi when no network is around.
#
# Run as root from the folder that holds this script:
#     sudo ./setup-box.sh            # standard install
#     sudo ./setup-box.sh --xone     # also install the xone driver (Xbox One / Rock Band 4 wireless instruments
#                                    # through the Xbox Wireless Adapter). Needs internet; x86 is the safer bet.
# Re-running it is safe: it updates files and keeps your songs.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
GAME_URL_DEFAULT="https://harshrx-svg.github.io/riffcaster/index.html"
WITH_XONE=0
for a in "$@"; do case "$a" in
  --xone) WITH_XONE=1 ;;
  --game-url=*) GAME_URL_DEFAULT="${a#*=}" ;;
  -h|--help) sed -n 2,14p "$0"; exit 0 ;;
  *) echo "Unknown option $a" >&2; exit 2 ;;
esac; done

[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
. /etc/os-release
echo "== Riffcaster Box setup on $PRETTY_NAME ($(uname -m))"
case "${ID}:${ID_LIKE:-}" in
  debian:*|raspbian:*|*:*debian*) ;;
  *) echo "This installer is written for Raspberry Pi OS and Debian." >&2; exit 1 ;;
esac
if [ "${ID}" = ubuntu ]; then
  echo "Note: Ubuntu ships Chromium as a snap, which doesn't suit kiosk use. Debian is recommended." >&2
fi
IS_PI=0; grep -qi raspberry /proc/device-tree/model 2>/dev/null && IS_PI=1

# ---------------------------------------------------------------- packages
echo "== Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update
CHROMIUM=chromium
apt-cache show chromium >/dev/null 2>&1 || CHROMIUM=chromium-browser
apt-get install -y --no-install-recommends \
  cage "$CHROMIUM" fonts-dejavu-core \
  python3 nodejs npm curl ca-certificates iw \
  network-manager avahi-daemon libnss-mdns \
  pipewire pipewire-pulse wireplumber alsa-utils \
  bluez rfkill exfatprogs dosfstools dbus-user-session
# names that differ between releases: install whichever exists
for p in polkitd policykit-1 pipewire-alsa ntfs-3g; do apt-get install -y --no-install-recommends "$p" 2>/dev/null || true; done

# ---------------------------------------------------------------- user and folders
echo "== Creating the riffcaster user and folders"
id riffcaster >/dev/null 2>&1 || useradd -m -s /bin/bash riffcaster
for g in audio video input render plugdev bluetooth netdev; do getent group $g >/dev/null && usermod -aG $g riffcaster; done
install -d -o riffcaster -g riffcaster /var/lib/riffcaster /var/lib/riffcaster/songs /var/lib/riffcaster/chrome
install -d /opt/riffcaster/bin /opt/riffcaster/server /opt/riffcaster/game /opt/riffcaster/vendor /media/riffcaster
cat >/etc/tmpfiles.d/riffcaster.conf <<'EOF'
d /run/riffcaster 0755 riffcaster riffcaster -
EOF
systemd-tmpfiles --create /etc/tmpfiles.d/riffcaster.conf

# ---------------------------------------------------------------- game + box files
echo "== Copying the box software"
install -m 755 "$HERE"/bin/riffcaster-net.sh "$HERE"/bin/riffcaster-kiosk.sh "$HERE"/bin/riffcaster-chrome-prefs.py \
  "$HERE"/bin/riffcaster-update.sh /opt/riffcaster/bin/
install -m 644 "$HERE"/server/riffcaster_box.py "$HERE"/server/box.js "$HERE"/server/add.html /opt/riffcaster/server/
if [ -f "$HERE/../index.html" ]; then
  install -m 644 "$HERE/../index.html" /opt/riffcaster/game/index.html
  echo "   game: copied from $HERE/../index.html"
else
  curl -fsSL "$GAME_URL_DEFAULT" -o /opt/riffcaster/game/index.html.new && grep -q Riffcaster /opt/riffcaster/game/index.html.new \
    && mv /opt/riffcaster/game/index.html.new /opt/riffcaster/game/index.html
  echo "   game: downloaded from $GAME_URL_DEFAULT"
fi
echo "$GAME_URL_DEFAULT" >/opt/riffcaster/game/source-url

# offline copies of what the game normally pulls from the internet (band mode helpers, fonts)
echo "== Saving offline copies of the game's helper scripts and fonts"
cd /opt/riffcaster/vendor
# fetched through npm (the same files the game loads from the jsDelivr CDN)
install -d /opt/riffcaster/vendor/npm
npm install --prefix /opt/riffcaster/vendor/npm --no-audit --no-fund peerjs@1.5.4 qrcode-generator@1.4.4
cp /opt/riffcaster/vendor/npm/node_modules/peerjs/dist/peerjs.min.js /opt/riffcaster/vendor/npm/node_modules/qrcode-generator/qrcode.js .
FONT_CSS_URL=$(grep -o "https://fonts.googleapis.com/css2?[^'\")]*" /opt/riffcaster/game/index.html | head -1 || true)
if [ -n "$FONT_CSS_URL" ]; then
  UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
  if curl -fsSL -A "$UA" "$FONT_CSS_URL" -o fonts.src.css; then
    cp fonts.src.css fonts.css
    i=0
    for u in $(grep -o 'https://fonts.gstatic.com/[^)]*' fonts.src.css | sort -u); do
      i=$((i+1)); f="font$i.woff2"
      curl -fsSL "$u" -o "$f" && sed -i "s#$u#/box/vendor/$f#g" fonts.css
    done
    rm -f fonts.src.css
  fi
fi
cd - >/dev/null

# local band server so phones can join with no internet (PeerJS signalling only; play is phone-to-TV direct)
echo "== Installing the local band server"
install -d -o riffcaster -g riffcaster /opt/riffcaster/peer
sudo -u riffcaster npm install --prefix /opt/riffcaster/peer --no-audit --no-fund --omit=dev peer@1.0.2

# ---------------------------------------------------------------- Chromium policy
echo "== Chromium kiosk policy"
for d in /etc/chromium/policies/managed /etc/chromium-browser/policies/managed; do
  install -d "$d"
  cat >"$d/riffcaster.json" <<'EOF'
{
  "AutoplayAllowed": true,
  "AudioCaptureAllowedUrls": ["http://localhost"],
  "WebRtcLocalIpsAllowedUrls": ["http://localhost", "localhost"],
  "DefaultBrowserSettingEnabled": false,
  "BrowserSignin": 0,
  "PasswordManagerEnabled": false,
  "TranslateEnabled": false,
  "MetricsReportingEnabled": false,
  "PromptForDownloadLocation": false,
  "BackgroundModeEnabled": false,
  "HardwareAccelerationModeEnabled": true
}
EOF
done

# ---------------------------------------------------------------- NetworkManager rights for the hotspot + Wi-Fi page
cat >/etc/polkit-1/rules.d/50-riffcaster.rules <<'EOF'
// Let the Riffcaster Box (user "riffcaster") start its hotspot and join Wi-Fi from the phone page.
polkit.addRule(function(action, subject) {
  if (subject.user == "riffcaster" && action.id.indexOf("org.freedesktop.NetworkManager.") == 0) return polkit.Result.YES;
});
EOF
# Raspberry Pi OS Lite can leave Wi-Fi soft-blocked until a country is set
rfkill unblock wifi 2>/dev/null || true
if [ $IS_PI = 1 ] && command -v raspi-config >/dev/null && [ -z "$(iw reg get 2>/dev/null | grep -o 'country [A-Z][A-Z]' | grep -v 00)" ]; then
  raspi-config nonint do_wifi_country US || true
fi
hostnamectl set-hostname riffcaster 2>/dev/null || echo riffcaster >/etc/hostname
grep -q riffcaster /etc/hosts || echo "127.0.1.1 riffcaster" >>/etc/hosts

# ---------------------------------------------------------------- USB sticks: mount read-only, show up in the game
echo "== USB stick auto-mount"
cat >/etc/udev/rules.d/90-riffcaster-usb.rules <<'EOF'
# Mount any USB stick read-only under /media/riffcaster/<partition> so the game can list its songs.
# Read-only means pulling the stick out mid-song can't damage it.
ACTION=="add", SUBSYSTEMS=="usb", SUBSYSTEM=="block", ENV{ID_FS_USAGE}=="filesystem", \
  RUN{program}+="/usr/bin/systemd-mount --no-block --automount=no --collect -o ro,nosuid,nodev,noexec $devnode /media/riffcaster/%k"
ACTION=="remove", SUBSYSTEMS=="usb", SUBSYSTEM=="block", RUN{program}+="/usr/bin/systemd-mount --umount /media/riffcaster/%k"
EOF
udevadm control --reload-rules || true

# ---------------------------------------------------------------- controllers
echo "== Controller drivers"
# Xbox 360 wired instruments and the Xbox 360 Wireless Receiver: xpad, part of the Linux kernel.
# PS3 / Wii instrument dongles and USB-MIDI kits: standard kernel HID and ALSA drivers.
echo xpad >/etc/modules-load.d/riffcaster.conf
if [ $WITH_XONE = 1 ]; then
  echo "== xone (Xbox Wireless Adapter, Rock Band 4 Xbox One instruments)"
  if [ $IS_PI = 1 ]; then apt-get install -y dkms git cabextract linux-headers-rpi-2712 || apt-get install -y dkms git cabextract raspberrypi-kernel-headers
  else apt-get install -y dkms git cabextract "linux-headers-$(uname -r)"; fi
  rm -rf /opt/riffcaster/xone-src && git clone --depth 1 https://github.com/dlundqvist/xone /opt/riffcaster/xone-src
  ( cd /opt/riffcaster/xone-src && ./install.sh --release && \
    (command -v xone-get-firmware.sh >/dev/null && xone-get-firmware.sh --skip-disclaimer || ./install/firmware.sh --skip-disclaimer) ) \
    || echo "!! xone did not install. Xbox 360 instruments still work; see the build guide." >&2
fi

# ---------------------------------------------------------------- services
echo "== Services"
cat >/etc/systemd/system/riffcaster-server.service <<'EOF'
[Unit]
Description=Riffcaster Box server (game, song library, phone uploads)
After=network.target
[Service]
User=riffcaster
ExecStart=/usr/bin/python3 /opt/riffcaster/server/riffcaster_box.py --port 80
AmbientCapabilities=CAP_NET_BIND_SERVICE
Restart=always
RestartSec=2
[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/riffcaster-peer.service <<'EOF'
[Unit]
Description=Riffcaster local band server (lets phones join without internet)
After=network.target
[Service]
User=riffcaster
ExecStart=/usr/bin/node /opt/riffcaster/peer/node_modules/peer/dist/bin/peerjs.js --host 0.0.0.0 --port 9000 --path / --allow_discovery false
Restart=always
RestartSec=2
[Install]
WantedBy=multi-user.target
EOF
cat >/etc/systemd/system/riffcaster-net.service <<'EOF'
[Unit]
Description=Riffcaster Box networking (own Wi-Fi when no network is around)
After=NetworkManager.service
Wants=NetworkManager.service
[Service]
Type=oneshot
User=riffcaster
ExecStart=/opt/riffcaster/bin/riffcaster-net.sh boot
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/riffcaster-update.service <<'EOF'
[Unit]
Description=Riffcaster game update check (only if online, never blocks play)
After=network-online.target riffcaster-net.service
[Service]
Type=oneshot
ExecStart=/opt/riffcaster/bin/riffcaster-update.sh
[Install]
WantedBy=multi-user.target
EOF

# Cage + Chromium on the TV, logged in automatically on tty1
cat >/etc/systemd/system/riffcaster-kiosk.service <<'EOF'
[Unit]
Description=Riffcaster on the TV (Cage + Chromium kiosk)
After=systemd-user-sessions.service plymouth-quit-wait.service riffcaster-server.service
Wants=riffcaster-server.service
Conflicts=getty@tty1.service
[Service]
User=riffcaster
PAMName=login
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
TTYVTDisallocate=yes
StandardInput=tty-fail
StandardOutput=journal
StandardError=journal
UtmpIdentifier=tty1
UtmpMode=user
Environment=XDG_SESSION_TYPE=wayland
ExecStart=/usr/bin/cage -d -- /opt/riffcaster/bin/riffcaster-kiosk.sh
Restart=always
RestartSec=1
[Install]
WantedBy=graphical.target
EOF
systemctl daemon-reload
systemctl disable getty@tty1.service 2>/dev/null || true
systemctl enable NetworkManager avahi-daemon riffcaster-server riffcaster-peer riffcaster-net riffcaster-update riffcaster-kiosk
systemctl set-default graphical.target
# user audio (PipeWire) for the kiosk user starts with its login session
loginctl enable-linger riffcaster || true

# quieter, faster boot on the Pi; keep the TV from blanking
if [ $IS_PI = 1 ]; then
  CMD=/boot/firmware/cmdline.txt; [ -f $CMD ] || CMD=/boot/cmdline.txt
  grep -q consoleblank $CMD || sed -i 's/$/ consoleblank=0 quiet loglevel=3 logo.nologo/' $CMD
  CFG=/boot/firmware/config.txt; [ -f $CFG ] || CFG=/boot/config.txt
  grep -q '^disable_splash' $CFG || echo 'disable_splash=1' >>$CFG
fi

echo
echo "== Done. Reboot to start the box:  sudo reboot"
echo "   Songs: plug in a USB stick, or open http://riffcaster.local/add on a phone (the TV shows a QR code)."
