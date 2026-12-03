"""
Now Playing -> SteelSeries OLED (GameSense)

Every time a new song or video starts in any app (Spotify, a browser, a media
player...), shows the title and artist on your SteelSeries OLED screen. The small
bottom line shows Spotify's streaming quality, or the app's name for other apps.

It reads Windows' shared media list (the one the volume popup shows) using the
pywinrt packages:
    pip install winrt-runtime winrt-Windows.Media.Control winrt-Windows.Foundation
Without them it falls back to Spotify only, read from the Spotify window title.
No logins or API keys. Talks to SteelSeries GG's local GameSense server.

Usage:
    python spotify_oled.py               # show each new song for 8 seconds
    python spotify_oled.py --seconds 0   # keep the song up while playing, clear on pause
    pythonw spotify_oled.py              # run without a console window

Press Ctrl+Alt+Shift+N any time to show the current song again.
"""

import argparse
import asyncio
import ctypes
import json
import os
import sys
import time
import urllib.error
import urllib.request

import oled_screen

GAME = "SPOTIFY_OLED"
EVENT = "NOW_PLAYING"
POLL_SECONDS = 1.0
HEARTBEAT_SECONDS = 10.0
# True: GG's own timer (length-millis) ends the song screen.
# False: the script ends it with stop_game. Use only one: both at once makes the
# device redraw twice. The Arctis Nova Pro base station ignores GG's timer, so False.
USE_GG_TIMER = False

# Keyboard shortcut that shows the current song on demand: Ctrl+Alt+Shift+N.
HOTKEY_MODS = 0x1 | 0x2 | 0x4   # Alt | Ctrl | Shift
HOTKEY_KEY = ord("N")
HOTKEY_NAME = "Ctrl+Alt+Shift+N"
CORE_PROPS = os.path.join(
    os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
    "SteelSeries", "SteelSeries Engine 3", "coreProps.json",
)

# ---------------------------------------------------------------- Spotify ---

# Windows-only pieces are loaded only on Windows, so the module (and its pure
# logic) can be imported and tested anywhere, e.g. on a Linux CI runner.
IS_WINDOWS = sys.platform == "win32"
if IS_WINDOWS:
    import ctypes.wintypes as wt
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
else:
    wt = user32 = kernel32 = EnumWindowsProc = None
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _process_name(pid):
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def spotify_window_titles():
    if not IS_WINDOWS:
        return []
    titles = []
    name_cache = {}

    def callback(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in name_cache:
            name_cache[pid.value] = _process_name(pid.value)
        if name_cache[pid.value] == "spotify.exe":
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            titles.append(buf.value)
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return titles


# Spotify's "Streaming quality" setting (audio.play_bitrate_enumeration).
QUALITY_NAMES = {
    0: "Low 24kbps",
    1: "Normal 96kbps",
    2: "High 160kbps",
    3: "Very High 320kbps",
    4: "Auto",
    5: "LOSSLESS",
}


def _prefs_files():
    """Per-user Spotify prefs files (regular installer and Microsoft Store versions)."""
    import glob
    roots = [os.path.join(os.environ.get("APPDATA", ""), "Spotify")]
    roots += glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages",
                                    "SpotifyAB.SpotifyMusic_*", "LocalState", "Spotify"))
    files = []
    for r in roots:
        files += glob.glob(os.path.join(r, "Users", "*", "prefs"))
    return sorted(files, key=os.path.getmtime, reverse=True)


def parse_quality(prefs_lines):
    """Quality name from the lines of a Spotify prefs file, e.g. 'LOSSLESS', or ''."""
    prefs = dict(line.strip().split("=", 1) for line in prefs_lines if "=" in line)
    # Desktop is usually on Wi-Fi/Ethernet ("non metered"); fall back to the general one.
    for key in ("audio.play_bitrate_non_metered_enumeration", "audio.play_bitrate_enumeration"):
        if key in prefs:
            try:
                n = int(prefs[key])
            except ValueError:
                continue
            return QUALITY_NAMES.get(n, f"Quality {n}")
    return ""


def stream_quality():
    """Return the streaming quality Spotify is set to, e.g. 'LOSSLESS', or ''."""
    for path in _prefs_files():
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                quality = parse_quality(f)
        except OSError:
            continue
        if quality:
            return quality
    return ""


def parse_window_title(title):
    """(artist, song) from a Spotify window title, or None when it isn't playing.
    While paused/idle the title is "Spotify", "Spotify Free" or "Spotify Premium"."""
    if " - " in title and not title.startswith("Spotify"):
        artist, song = title.split(" - ", 1)
        return artist.strip(), song.strip()
    return None


def current_track():
    """Return (artist, title) if Spotify is playing, else None."""
    for t in spotify_window_titles():
        track = parse_window_title(t)
        if track:
            return track
    return None

# ---------------------------------------------------- Any app (Windows) ---
# Windows keeps one list of what's playing in every app (Spotify, browsers,
# media players): the same one the volume popup and lock screen show. Reading it
# needs the pywinrt packages; without them we fall back to Spotify only.

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as _SessionManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as _Status,
    )
    HAVE_MEDIA_API = True
except ImportError:
    HAVE_MEDIA_API = False

# Friendly names for app IDs Windows reports (matched case-insensitively, by substring).
APP_NAMES = [
    ("spotify", "Spotify"), ("chrome", "Chrome"), ("msedge", "Edge"), ("firefox", "Firefox"),
    ("308046b0af4a39cb", "Firefox"), ("opera", "Opera"), ("brave", "Brave"), ("vivaldi", "Vivaldi"),
    ("applemusic", "Apple Music"), ("itunes", "iTunes"), ("zunemusic", "Media Player"),
    ("zunevideo", "Media Player"), ("vlc", "VLC"), ("tidal", "Tidal"), ("deezer", "Deezer"),
    ("amazon", "Amazon Music"), ("youtube", "YouTube"), ("soundcloud", "SoundCloud"),
    ("foobar", "foobar2000"), ("winamp", "Winamp"), ("discord", "Discord"),
]


def _app_name(app_id):
    low = app_id.lower()
    for key, name in APP_NAMES:
        if key in low:
            return name
    # e.g. "Publisher.App_hash!App" -> "App", "someplayer.exe" -> "Someplayer"
    name = app_id.split("!")[-1].split("\\")[-1]
    return name[:-4].title() if name.lower().endswith(".exe") else name


class MediaWatcher:
    """Reads what's playing in any app via Windows' media session list."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.manager = None

    async def _read(self):
        if self.manager is None:
            self.manager = await _SessionManager.request_async()
        sessions = list(self.manager.get_sessions())
        current = self.manager.get_current_session()
        if current is not None:  # prefer the session Windows considers current
            sessions.sort(key=lambda s: s.source_app_user_model_id != current.source_app_user_model_id)
        for s in sessions:
            info = s.get_playback_info()
            if info is None or info.playback_status != _Status.PLAYING:
                continue
            props = await s.try_get_media_properties_async()
            if props is None or not props.title:
                continue
            return (props.artist or props.album_artist or "").strip(), props.title.strip(), \
                _app_name(s.source_app_user_model_id)
        return None

    def now_playing(self):
        try:
            return self.loop.run_until_complete(self._read())
        except Exception:
            self.manager = None  # e.g. the media service restarted; reconnect next time
            return None


_watcher = MediaWatcher() if HAVE_MEDIA_API else None


def now_playing():
    """Return (artist, title, app) for whatever is playing, or None."""
    if _watcher is not None:
        return _watcher.now_playing()
    track = current_track()
    return (*track, "Spotify") if track else None


def format_footer(app, quality=""):
    """Small text under the song: the app's name, plus the quality for Spotify
    (e.g. "SPOTIFY | LOSSLESS"). Pure: the quality is passed in."""
    if app == "Spotify":
        return f"SPOTIFY | {quality}" if quality else "SPOTIFY"
    return app.upper()


def bottom_line(app):
    """format_footer() with Spotify's quality read from its prefs file."""
    return format_footer(app, stream_quality() if app == "Spotify" else "")


def format_console(track, footer):
    """The line printed for each new song, e.g. 'Now playing: Song - Artist [SPOTIFY | LOSSLESS]'."""
    artist, title = track[0], track[1]
    return f"Now playing: {title} - {artist} [{footer}]"

# -------------------------------------------------------------- GameSense ---


class GameSense:
    def __init__(self, seconds):
        self.seconds = seconds
        self.address = None
        self.counter = int(time.time()) % 100  # differ from the last run's value

    def _post(self, path, body):
        if self.address is None:
            with open(CORE_PROPS, encoding="utf-8") as f:
                self.address = json.load(f)["address"]
        req = urllib.request.Request(
            f"http://{self.address}/{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path}: HTTP {e.code} {e.read().decode(errors='replace')}")
        except (urllib.error.URLError, OSError):
            self.address = None  # GG may have restarted on a new port
            raise

    def register(self):
        self._post("game_metadata", {
            "game": GAME,
            "game_display_name": "Spotify Now Playing",
            "developer": "spotify-oled",
            "deinitialize_timer_length_ms": 60000,
        })
        # One bitmap handler per OLED size; we draw the whole screen ourselves.
        handlers = []
        for w, h in oled_screen.RESOLUTIONS:
            data = {"has-text": False, "image-data": [0] * (w * h // 8)}
            if self.seconds > 0 and USE_GG_TIMER:
                data["length-millis"] = int(self.seconds * 1000)
            handlers.append({
                "device-type": f"screened-{w}x{h}",
                "zone": "one",
                "mode": "screen",
                "datas": [data],
            })
        self._post("bind_game_event", {
            "game": GAME,
            "event": EVENT,
            "value_optional": True,
            "handlers": handlers,
        })

    def show(self, artist, title, quality=""):
        self.counter = (self.counter + 1) % 100  # value must change to retrigger
        self._post("game_event", {
            "game": GAME,
            "event": EVENT,
            "data": {"value": self.counter,
                     "frame": oled_screen.frame(title, artist, quality)},
        })

    def clear(self):
        """Hand the screen back to the device's own display."""
        self._post("stop_game", {"game": GAME})

    def heartbeat(self):
        self._post("game_heartbeat", {"game": GAME})

# ------------------------------------------------------------------- main ---


class Hotkey:
    """System-wide keyboard shortcut (Windows RegisterHotKey)."""
    MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
    WM_HOTKEY, PM_REMOVE = 0x0312, 0x1

    def __init__(self, mods, key):
        self.ok = bool(user32.RegisterHotKey(None, 1, mods | self.MOD_NOREPEAT, key))

    def pressed(self):
        """True if the shortcut was pressed since the last check."""
        msg = wt.MSG()
        hit = False
        while user32.PeekMessageW(ctypes.byref(msg), None, self.WM_HOTKEY, self.WM_HOTKEY, self.PM_REMOVE):
            hit = True
        return hit

    def wait(self, seconds):
        """Sleep up to `seconds`, returning early (True) if the shortcut is pressed."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.pressed():
                return True
            time.sleep(0.05)
        return False


class Display:
    """Decides when our screen goes up and comes down. Pure logic: the clock,
    the track and the shortcut are passed in, and GameSense calls go to `gs`.

    step(now, track, requested) runs once per poll:
      track     = (artist, title, app) for what's playing, or None
      requested = the shortcut was pressed since the last step
    """

    def __init__(self, gs, seconds, footer=bottom_line, use_gg_timer=USE_GG_TIMER, log=print):
        self.gs, self.seconds, self.footer = gs, seconds, footer
        self.use_gg_timer, self.log = use_gg_timer, log
        self.persistent = seconds <= 0
        self.hold = seconds if seconds > 0 else 8  # how long a shortcut press shows a paused song
        self.last_track = None   # last song seen playing
        self.shown = False       # is our screen currently up
        self.expires = None      # when to clear it (None = when playback pauses)
        self.last_beat = 0.0

    def reset(self):
        """After losing GG: whatever was on screen is gone."""
        self.shown = False

    def step(self, now, track, requested=False):
        gs = self.gs
        # Show on a song change, on the shortcut, or (persistent mode) on resume.
        if track and (track != self.last_track or requested or (self.persistent and not self.shown)):
            line = self.footer(track[2])
            self.log(format_console(track, line))
            gs.show(track[0], track[1], line)
            self.shown, self.last_beat = True, now
            self.expires = None if self.persistent else now + self.seconds
        elif requested and self.last_track:
            # Paused: show the last song with PAUSED in place of the quality.
            last = self.last_track
            self.log(f"Shortcut (paused): {last[1]} - {last[0]}")
            gs.show(last[0], last[1], "PAUSED")
            self.shown, self.last_beat, self.expires = True, now, now + self.hold
        elif self.shown and ((self.expires is not None and now >= self.expires)
                             or (self.expires is None and not track)):
            # Time's up, or paused in persistent mode: hand the screen back.
            if self.expires is None or not self.use_gg_timer:
                gs.clear()
            self.shown = False
        if track:
            self.last_track = track

        # Only keep-alive while our screen is up, so a heartbeat can't bring it back.
        if self.shown and now - self.last_beat > HEARTBEAT_SECONDS:
            gs.heartbeat()
            self.last_beat = now


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=8,
                    help="show each new song for this many seconds "
                         "(0 = keep it up while playing, clear when paused)")
    args = ap.parse_args()

    hotkey = Hotkey(HOTKEY_MODS, HOTKEY_KEY)
    if hotkey.ok:
        print(f"Press {HOTKEY_NAME} to show the current song.", flush=True)
    else:
        print(f"{HOTKEY_NAME} is already used by another app; shortcut disabled.", flush=True)

    gs = GameSense(args.seconds)
    display = Display(gs, args.seconds, log=lambda msg: print(msg, flush=True))
    registered = False
    requested = False   # shortcut pressed

    while True:
        try:
            if not registered:
                gs.register()
                registered = True
                print("Registered with SteelSeries GG. Waiting for songs...", flush=True)
            display.step(time.monotonic(), now_playing(), requested)
            requested = False
        except Exception as e:  # GG not running, restarted, etc. -> retry
            if registered:
                print(f"Lost connection to SteelSeries GG ({e}); retrying...", flush=True)
            registered = False
            display.reset()
            hotkey.wait(5)
            continue

        requested = hotkey.wait(POLL_SECONDS)


if __name__ == "__main__":
    main()
