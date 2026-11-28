# Riffcaster Box: build guide

A small computer that plugs into the TV and boots straight into Riffcaster. Plug in guitars, drums and a MIDI keyboard, get songs in from a USB stick or a phone, and play. No keyboard, mouse or console needed.

## What you need

| Part | Option A: Raspberry Pi 5 (recommended to start) | Option B: Intel N150 mini PC |
|---|---|---|
| Computer | Raspberry Pi 5, 4 GB: about $85-110 | 16 GB / 512 GB N150 box (Beelink Mini S13, GMKtec G3 Plus, etc.): about $280-350, complete with case and storage |
| Power | Official 27 W USB-C supply: about $12 | included |
| Cooling + case | Active Cooler (~$5) + case (~$10-15) | included |
| Storage | 64 GB microSD, A2 class: about $12-15 | included |
| TV cable | micro-HDMI to HDMI: about $8 | regular HDMI, included |
| **Total** | **about $135-165** | **about $280-350** |

Add-ons for either one, depending on your instruments:
- Wireless Xbox 360 guitars or drums: an official **Xbox 360 Wireless Receiver for Windows** (about $36 used). One receiver handles up to four instruments.
- Xbox One / Rock Band 4 wireless instruments: a **Microsoft Xbox Wireless Adapter** plus the `--xone` install option. Option B is the safer bet for these.
- PS3 / Wii instruments: that game's own USB dongle.
- Rock Band 3 keyboard or an electronic drum kit: a USB-to-MIDI cable (about $12).
- Lots of dongles: a powered USB hub (about $20). The Pi has four USB ports.

Prices checked late November 2026 from public listings. Pi prices rose several times in 2026 because of memory costs, so check before buying.

## Build it (about 30 minutes, mostly waiting)

1. **Install the operating system.**
   - Pi: use Raspberry Pi Imager and choose **Raspberry Pi OS Lite (64-bit)**. In its settings, set a username and password, turn on SSH, and enter your home Wi-Fi if you like.
   - Mini PC: install **Debian 13** (minimal: untick every desktop in the installer, tick "SSH server").
2. **Connect it to the internet** for the install (Wi-Fi from step 1, or a network cable). After setup the box runs offline.
3. **Log in** from a laptop with `ssh <username>@<box address>`, or plug in a keyboard just this once.
4. **Run the installer:**
   ```bash
   sudo apt-get install -y git
   git clone https://github.com/harshrx-svg/riffcaster.git
   cd riffcaster
   sudo ./box/setup-box.sh          # add --xone for Xbox One / Rock Band 4 wireless instruments
   sudo reboot
   ```
5. The TV shows Riffcaster about 30-60 seconds after power-on. From then on, just plug it in.

## Using it

- **Songs from a USB stick:** plug it in. A message on the TV says how many songs it found, and they appear in the **Song library** on the start screen. Folders are fine. The stick is opened read-only, so pulling it out can't damage it.
- **Songs from a phone:** scan the QR code on the start screen (or open `http://riffcaster.local/add`), tap **Choose songs**, and pick files. They stay on the box.
- **No Wi-Fi around?** After about 40 seconds without a known network, the box starts its own Wi-Fi called `Riffcaster-XXXX`. The start screen shows the name, the password and a QR code that joins it. The phone page can also connect the box to your home Wi-Fi.
- **Picking songs:** D-pad (or strum bar) moves, **A** (green) selects, **B** (red) goes back. The tabs jump to USB songs, phone uploads, or a letter range.
- **The first play of each song** takes a while because Riffcaster listens to it to write the parts. The box remembers the result, so every later play starts in a couple of seconds.
- **Phones as extra players:** open the band panel on the song screen and let phones scan the code. This works with no internet: the box runs its own connection server.
- **Updates:** if the box is online at power-on, it downloads the newest Riffcaster and keeps the old one if anything goes wrong.

## Controllers

| Controller | How it connects | Expected status |
|---|---|---|
| Xbox 360 wired guitar or drums | USB | Should work out of the box (Linux `xpad` driver) |
| Xbox 360 wireless guitar or drums | Xbox 360 Wireless Receiver | Should work (`xpad`). Press the receiver's button, then the instrument's sync button |
| Rock Band 3 keyboard, electronic drum kits | USB-MIDI cable | Should work. MIDI is pre-allowed for the game, so no prompt appears |
| PS3 / Wii guitars and drums | Their own USB dongle | Likely works; may need **Set up buttons** once |
| Xbox One / Series controller, regular gamepads | USB or Bluetooth | USB works. Bluetooth pairing still needs a terminal for now |
| Rock Band 4 Xbox One guitar and drums | Xbox Wireless Adapter + `--xone` | The xone driver lists the Mad Catz Stratocaster, Mad Catz drum kit and PDP Jaguar as supported. Untested here, and its docs don't mention the Pi |

If buttons come out wrong, use **Set up buttons for this part** on the song screen once. The game remembers it.

## What's on the box

| Piece | Where | What it does |
|---|---|---|
| `riffcaster-kiosk` service | Cage + Chromium on the TV | Full screen game, restarts itself if it ever crashes, sound on without a click |
| `riffcaster-server` service | `/opt/riffcaster/server` | Serves the game, the song library, the phone page, and the remembered song analysis |
| `riffcaster-peer` service | port 9000 | Lets phones join the band without internet |
| `riffcaster-net` service | NetworkManager | Starts the box's own Wi-Fi when there's no known network |
| USB auto-mount | udev rule | Mounts sticks read-only at `/media/riffcaster/` |
| Your songs | `/var/lib/riffcaster/songs` | Songs uploaded from phones |

## Troubleshooting (needs SSH)

- See what's happening: `journalctl -u riffcaster-kiosk -u riffcaster-server -b`
- Restart the TV screen: `sudo systemctl restart riffcaster-kiosk`
- Network status: `/opt/riffcaster/bin/riffcaster-net.sh status`
- Check that the box sees a controller: `cat /proc/bus/input/devices`, or install `evtest`
- No sound on the TV: `wpctl status` as the riffcaster user lists the outputs, and `wpctl set-default <id>` picks HDMI

## What has and hasn't been tested

Tested in a cloud computer with headless Chromium (no Pi, TV or instruments):
- The song library lists USB and phone songs, a simulated controller can pick one with D-pad + A, and it analyses and plays.
- Phone uploads appear on the TV within seconds, with a message.
- A phone joins the band through the box's own connection server with the internet blocked.
- MIDI is granted with no prompt in a pre-set Chromium profile (checked with a real, virtual-display Chromium).
- Remembered analysis: second load of the same song gives identical parts and is about 6x faster.
- Speed: a 60-second song took 2.5 s to analyse on this machine and 10 s with the CPU slowed 4x, a rough stand-in for a Pi 5. That suggests about 30-40 s for a typical 3-4 minute song the first time on a Pi.

Not tested (needs real hardware): the installer on a real Pi or mini PC, booting into Cage, HDMI audio and its latency, the hotspot, USB auto-mount, every real controller, xone on the Pi, and the analysis speed on an actual Pi 5.
