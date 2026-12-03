# Hardware test checklist

`python -m pytest` covers the logic: drawing, text on screen, timing, the shortcut handler, and the
GameSense requests. It can't cover what happens on the device itself:

- How the base station **draws** a frame. Flicker, which part of the screen is used, and when the
  device's own screen comes back are all decided by its firmware.
- How **SteelSeries GG** routes events. Which handler size the device picks, other GG apps drawing
  over ours, and what GG does after a restart.
- What **Windows** and **Spotify** really report. Real media sessions, the real `prefs` file, and a
  real key press reaching `RegisterHotKey`.

Run through this list on the device after any change to `spotify_oled.py` or `oled_screen.py`, before
pushing. Tested on: Arctis Nova Pro Omni base station (128×52).

## Before you start

- [ ] SteelSeries GG is running, and its built-in **Now Playing** app is turned **off**
- [ ] Only one copy of the script is running. If you're testing a new version, stop the autostart task
  first: `Stop-ScheduledTask -TaskName "Spotify OLED"`
- [ ] Start it from a console so you can see its output: `python spotify_oled.py`
- [ ] The console prints `Registered with SteelSeries GG. Waiting for songs...`

## Song card

- [ ] **New song:** skip to the next song in Spotify. Within about 1 s the song card appears, and the
  console prints a `Now playing: … [SPOTIFY | …]` line
- [ ] **Full screen:** the card fills the whole 128×52 area, centred, not only the bottom-left
  corner. The device's status bar stays above it
- [ ] **Short title:** the title is big and bold, and the artist is below it
- [ ] **Long title:** the title wraps onto two lines, or ends in `..`. Nothing is cut off at the edges
- [ ] **Accented or non-Latin title:** `é` shows as `e`, and other scripts show as `?`

## Timing and hand-back

- [ ] The card clears after about **8 s** and the device's own screen comes back
- [ ] **Expected:** a brief flicker when the device's screen comes back. It comes from the device
  redrawing its own screen, and can't be fixed from GameSense. Write it down if it gets worse
- [ ] Pausing and resuming the same song does **not** bring the card back
- [ ] Turning the volume knob while the card is up shows the device's volume overlay. The device's
  screen behaves normally after the card clears

## Shortcut (Ctrl+Alt+Shift+N)

- [ ] While playing: pressing it shows the current song for 8 s, whichever window has focus
  (try a full-screen game or a browser)
- [ ] While paused: pressing it shows the last song with `PAUSED` at the bottom
- [ ] Holding the keys down doesn't repeat. It shows once
- [ ] If another app already uses the combination, the console says the shortcut is disabled

## Quality line (Spotify)

- [ ] In Spotify, go to Settings → Audio quality and set **Streaming quality** to Lossless. The next
  song shows `SPOTIFY | LOSSLESS`
- [ ] Change it to Very High. The next song shows `SPOTIFY | VERY HIGH 320KBPS`
- [ ] Remember this is your **setting**, not a per-track check: a song that isn't available in
  lossless still says LOSSLESS

## Other apps

- [ ] A YouTube video in a browser shows the video title, the channel, and `CHROME` / `EDGE` / ….
  The video needs real audio: a silent clip may never register with Windows
- [ ] With Spotify and a browser video both playing, the card follows the one Windows considers
  current (the one in the volume popup)
- [ ] Without the pywinrt packages (`pip uninstall winrt-runtime`), Spotify still works through
  its window title

## Robustness

- [ ] **GG restart:** quit and restart SteelSeries GG. The console prints `Lost connection … retrying`
  and then `Registered…` again. The next song shows normally
- [ ] **Autostart:** sign out and back in. One `pythonw` copy of the script is running
  (`Get-CimInstance Win32_Process -Filter "Name like 'python%'"`: expect the launcher plus one
  child), and the next song shows
- [ ] **Single instance:** `Start-ScheduledTask -TaskName "Spotify OLED"` while it's already running
  doesn't start a second copy

When you're done, restart the autostart task: `Start-ScheduledTask -TaskName "Spotify OLED"`.
