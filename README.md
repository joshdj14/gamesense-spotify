# Now Playing → SteelSeries OLED

[![tests](https://github.com/joshdj14/gamesense-spotify/actions/workflows/tests.yml/badge.svg)](https://github.com/joshdj14/gamesense-spotify/actions/workflows/tests.yml)

Shows the song or video that just started in **any app** (Spotify, YouTube in a browser, Apple Music,
media players…) on your SteelSeries OLED screen, using the
[GameSense SDK](https://github.com/SteelSeries/gamesense-sdk).

![Two example screens: a Spotify song at double size with "SPOTIFY | LOSSLESS", and a browser video with a long title wrapped onto two lines and "CHROME"](docs/preview.png)

*Rendered by the script's own drawing code at the Arctis Nova Pro base station's 128×52 resolution, scaled up 4×.*

- Title (big and bold when it fits) and artist (or channel, for videos)
- Bottom line in a tiny font: the app's name, plus your streaming quality for Spotify
  (e.g. `SPOTIFY | LOSSLESS`, `SPOTIFY | VERY HIGH 320KBPS`, `CHROME`, `APPLE MUSIC`)
- Draws the whole screen itself with built-in pixel fonts, so it uses the full display
- Shows each new song for 8 seconds, then hands the screen back to the device
- Press **Ctrl+Alt+Shift+N** any time to show what's playing again (shows `PAUSED` if playback is paused)
- No logins or API keys
- Designed and tested for the Arctis Nova Pro Omni base station

## Requirements

- Windows
- **SteelSeries GG** running
- A SteelSeries device with an OLED (Apex keyboards, Rival mice, Arctis / GameDAC / Nova Pro base stations)
- Python 3.10+
- For apps other than Spotify, the pywinrt packages:

  ```powershell
  pip install -r requirements.txt
  ```

  Without them the script still runs, but only follows the **Spotify desktop app**.

## Files

```
gamesense-spotify/
├── spotify_oled.py       # Main script (run this): finds what's playing, reads the Spotify quality
│                         # setting, talks to SteelSeries GG, shows each song for 8 s then clears,
│                         # and listens for the Ctrl+Alt+Shift+N shortcut
├── oled_screen.py        # Screen drawing only: pixel fonts, layout, and the 1-bit image
│                         # format GG expects. Imported by spotify_oled.py; keep them together
├── requirements.txt      # Optional packages for reading any app's media (see Requirements)
├── requirements-dev.txt  # pytest, for running the tests
├── pytest.ini            # Test settings
├── tests/                # Unit tests (no device, GG or Windows needed)
│   ├── test_oled_screen.py   # fonts, character fallback, truncation/wrapping, image bytes
│   ├── test_formatting.py    # footer text, window titles, quality setting, app names
│   ├── test_display.py       # 8-second timing, shortcut, PAUSED, heartbeat (fake clock)
│   ├── test_gamesense.py     # GameSense requests (fake HTTP)
│   ├── test_media.py         # Windows media sessions (fake winrt)
│   ├── fakes.py              # Fake GameSense used by the tests
│   └── conftest.py
├── docs/
│   ├── preview.png       # Example screens shown at the top of this README
│   └── HARDWARE_TESTS.md # Manual checklist for what only the device can show
├── .github/workflows/
│   └── tests.yml         # Runs the tests on GitHub (Windows + Linux) on every push
├── README.md             # This file
└── .gitignore            # Keeps Python's __pycache__ out of the repo
```

## Usage

```powershell
python spotify_oled.py               # show each new song for 8 seconds
python spotify_oled.py --seconds 0   # keep the song up while playing, clear when paused
pythonw spotify_oled.py              # same, without a console window
```

**Shortcut:** while the script runs, **Ctrl+Alt+Shift+N** shows what's playing for 8 seconds,
from any app. If another app already uses that combination, the script prints a warning and runs
without it; change `HOTKEY_KEY` / `HOTKEY_NAME` near the top of `spotify_oled.py` to pick another
letter. Tip: assign it to a spare key on a macro pad or mouse.

In SteelSeries GG, turn **off** GG's built-in *Now Playing* app, otherwise it constantly
redraws the screen over this one. This app shows up in GG → Engine → Apps as
**Spotify Now Playing**.

### Start automatically at logon

```powershell
$dir = "$PWD"
$a = New-ScheduledTaskAction -Execute "pythonw.exe" -Argument "`"$dir\spotify_oled.py`"" -WorkingDirectory $dir
$t = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "Spotify OLED" -Action $a -Trigger $t -Settings $s
```

Remove it with `Unregister-ScheduledTask -TaskName "Spotify OLED" -Confirm:$false`.

## How it works

- **What's playing:** Windows keeps one list of media sessions from every app that reports what
  it's playing (the same list the volume popup and lock screen use). The script reads it through
  pywinrt and picks the session that is playing, preferring the one Windows marks as current.
  Without pywinrt it falls back to the Spotify window title, which is `Artist - Song` while playing.
- **Quality (Spotify only):** read from Spotify's `prefs` file (`audio.play_bitrate_enumeration`).
  This is your *setting*, not a per-track check: if a song isn't available in lossless, Spotify
  plays it lower and the screen still says `SPOTIFY | LOSSLESS`.
- **Screen:** `oled_screen.py` renders a 1-bit bitmap for every GameSense screen size
  (128×36, 128×40, 128×48, 128×52, 128×64) and GG picks the one matching your device.
  The Arctis Nova Pro base station uses 128×52 (the area below its status bar).

## Testing

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the drawing, the text that goes on screen, the 8-second timing and the shortcut.
The device, SteelSeries GG and Windows' media list are all faked, so the tests run anywhere,
including on Linux. GitHub Actions runs them on every push.

Some things can only be checked on the device itself: flicker, how screens switch, and what
Spotify really reports. Those are in [docs/HARDWARE_TESTS.md](docs/HARDWARE_TESTS.md). Run
through that list before pushing changes to the script.

## Limitations

- Only apps that report to Windows' media controls show up (most browsers and players do).
  Without pywinrt: Spotify desktop app only.
- If two apps play at once, it shows the one Windows considers current.
- Accents are stripped; non-Latin characters show as `?`.
- Ads show up as songs.
- There is a slight flicker when transitioning from this UI to the default UI
