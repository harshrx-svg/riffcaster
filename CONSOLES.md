# Playing Riffcaster on Xbox and Steam Deck

Riffcaster is one HTML file (`index.html`). Since the 2026-11-28 update it can be played entirely with a controller or a plastic guitar:

- **Menus:** D-pad or left stick moves, **A** selects, **B** goes back. Left/right changes sliders.
- **Guitar / bass:** A B Y X LB are lanes 1-5. On an Xbox 360-style guitar that's green, red, yellow, blue, orange. The strum bar (D-pad up/down) strums when "Require strum" is ticked. Start pauses.
- **Drums:** LB (or a trigger) is the kick, B Y X A are pads 1-4. Start pauses.
- If a controller's buttons come out wrong, use **Set up buttons for this part** on the song screen. The game then uses your setup instead of the standard layout.
- Browsers won't play sound until you tap, click, or press a key once, and a controller press doesn't count. If that happens, the game shows a message saying so.

---

## Steam Deck

1. Switch to **Desktop Mode** (Steam button → Power → Switch to Desktop).
2. Install **Google Chrome** from the Discover store.
3. Make a folder `/home/deck/Riffcaster` and copy `index.html` and `riffcaster-deck.sh` into it. Put your songs (MP3, OGG, WAV, FLAC) anywhere, for example `~/Music`.
4. Right-click `riffcaster-deck.sh` → Properties → Permissions → tick **Is executable**.
5. In Steam (desktop), choose **Games → Add a Non-Steam Game**, browse to `riffcaster-deck.sh`, and add it.
6. Back in Game Mode, open Riffcaster's **controller settings** and pick the **Gamepad** layout. Non-Steam games often start on a keyboard-and-mouse layout, and that layout hides the controller from the game.

The launcher opens Chrome full screen and allows sound straight away, so no tap is needed. Choose songs with the touchscreen (tap the big file box) or with the trackpad.

**Guitar on the Deck:** Xbox 360-style guitars work like a controller once Linux sees them: wired ones over USB-C, wireless ones through the "Xbox 360 Wireless Receiver for Windows" USB dongle. Other models (Xbox One / Rock Band 4, Guitar Hero Live, PlayStation, Wii) may need **Set up buttons**, and some may not connect at all without extra drivers. This is untested on real hardware.

---

## Xbox (Series X|S and One)

The Xbox has no way to open a local HTML file, so Riffcaster has to be on a **web address** first. One option is a free static host (GitHub Pages, Netlify Drop, Cloudflare Pages). Hosting only shares the game code. Songs never go there.

Then, on the Xbox:

1. Open **Microsoft Edge** and go to the game's address. Pin it to Home for next time.
2. Play with the controller as described above. If you see a mouse pointer, you can still use the D-pad and A for menus. If the pointer gets in the way, press **A** once on the page to dismiss the sound message.

**Songs on Xbox:** Microsoft says the Xbox browser can't read files on the console, so the file box is hidden there. Instead, paste a **direct link** to an audio file into "Or paste a link to an audio file". Links that tend to work:
- **Dropbox** share links. Riffcaster rewrites them into direct downloads.
- Files on your own web server or GitHub (raw links).
- Google Drive and OneDrive links often refuse to load inside another page. Try them, but expect some to fail.

**Guitar on Xbox:** not likely to work in Edge. Xbox 360 guitars don't connect to newer Xboxes at all, and Edge on Xbox probably only shows standard Xbox controllers to web pages (unverified). On Xbox, use a regular controller. For the guitar, use the Steam Deck or a PC.

**Later option, a real Xbox app:** Xbox Developer Mode (a one-time ~$19 Microsoft developer account) lets you install your own apps on a retail console. Riffcaster could be wrapped as a small app there. That would allow full-screen play, likely better controller access, and possibly reading songs from a USB drive. It's a separate step, not done yet.

---

## Not supported

- **PlayStation and Switch:** no usable browser. Supporting them would mean rebuilding the game in an engine (Godot or Unity) and getting Sony or Nintendo developer approval.
- **Live audio input mode** on Xbox: the console browser most likely has no microphone or line-in access.
