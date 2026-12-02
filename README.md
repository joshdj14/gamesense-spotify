# Spotify → SteelSeries OLED

Shows the song that just started in Spotify on your SteelSeries OLED screen, using the
[GameSense SDK](https://github.com/SteelSeries/gamesense-sdk).

![Two example screens: a short title at double size, and a long title wrapped onto two lines](docs/preview.png)

*Rendered by the script's own drawing code at the Arctis Nova Pro base station's 128×52 resolution, scaled up 4×.*

- Song title (big and bold when it fits), artist, and your Spotify streaming quality
  (e.g. `LOSSLESS`, `VERY HIGH 320KBPS`) in a tiny font
- Draws the whole screen itself with built-in pixel fonts, so it uses the full display
- Shows each new song for 8 seconds, then hands the screen back to the device
- Press **Ctrl+Alt+Shift+N** any time to show the current song again (shows `PAUSED` if Spotify is paused)
- No Spotify login, API keys or extra packages: Python standard library only
- Designed and tested for the Arctis Nova Pro Omni base station

## Requirements

- Windows, with the **Spotify desktop app** (regular or Microsoft Store version)
- **SteelSeries GG** running
- A SteelSeries device with an OLED (Apex keyboards, Rival mice, Arctis / GameDAC / Nova Pro base stations)
- Python 3.8+

## Files

```
gamesense-spotify/
├── spotify_oled.py   # Main script (run this): finds the Spotify song, reads the quality
│                     # setting, talks to SteelSeries GG, shows each song for 8 s then clears,
│                     # and listens for the Ctrl+Alt+Shift+N shortcut
├── oled_screen.py    # Screen drawing only: pixel fonts, layout, and the 1-bit image
│                     # format GG expects. Imported by spotify_oled.py; keep them together
├── docs/
│   └── preview.png   # Example screens shown at the top of this README
├── README.md         # This file
└── .gitignore        # Keeps Python's __pycache__ out of the repo
```

## Usage

```powershell
python spotify_oled.py               # show each new song for 8 seconds
python spotify_oled.py --seconds 0   # keep the song up while playing, clear when paused
pythonw spotify_oled.py              # same, without a console window
```

**Shortcut:** while the script runs, **Ctrl+Alt+Shift+N** shows the current song for 8 seconds,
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

- **Current song:** the Spotify window title is `Artist - Song` while playing, read via the Windows API (`ctypes`).
- **Quality:** read from Spotify's `prefs` file (`audio.play_bitrate_enumeration`). This is
  your *setting*, not a per-track check: if a song isn't available in lossless, Spotify
  plays it lower and the screen still says `LOSSLESS`.
- **Screen:** `oled_screen.py` renders a 1-bit bitmap for every GameSense screen size
  (128×36, 128×40, 128×48, 128×52, 128×64) and GG picks the one matching your device.
  The Arctis Nova Pro base station uses 128×52 (the area below its status bar).

## Limitations

- Desktop app only (not the web player or other devices).
- Accents are stripped; non-Latin characters show as `?`.
- Ads show up as songs.
- There is a slight flicker when transitioning from this UI to the default UI
