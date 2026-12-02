"""
Spotify -> SteelSeries OLED (GameSense)

Watches the Spotify desktop app and, every time a new song starts, shows the
song title and artist on your SteelSeries OLED screen.

No Spotify login or extra packages needed: it reads the Spotify window title
("Artist - Song") using the Windows API, and talks to SteelSeries GG's local
GameSense server.

Usage:
    python spotify_oled.py               # show each new song for 8 seconds
    python spotify_oled.py --seconds 0   # keep the song up while playing, clear on pause
    pythonw spotify_oled.py              # run without a console window
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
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
CORE_PROPS = os.path.join(
    os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
    "SteelSeries", "SteelSeries Engine 3", "coreProps.json",
)

# ---------------------------------------------------------------- Spotify ---

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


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


def stream_quality():
    """Return the streaming quality Spotify is set to, e.g. 'LOSSLESS', or ''."""
    for path in _prefs_files():
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                prefs = dict(line.strip().split("=", 1) for line in f if "=" in line)
        except OSError:
            continue
        # Desktop is usually on Wi-Fi/Ethernet ("non metered"); fall back to the general one.
        for key in ("audio.play_bitrate_non_metered_enumeration", "audio.play_bitrate_enumeration"):
            if key in prefs:
                try:
                    n = int(prefs[key])
                except ValueError:
                    continue
                return QUALITY_NAMES.get(n, f"Quality {n}")
    return ""


def current_track():
    """Return (artist, title) if Spotify is playing, else None."""
    for t in spotify_window_titles():
        # While paused/idle the title is "Spotify", "Spotify Free", "Spotify Premium".
        if " - " in t and not t.startswith("Spotify"):
            artist, title = t.split(" - ", 1)
            return artist.strip(), title.strip()
    return None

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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=8,
                    help="show each new song for this many seconds "
                         "(0 = keep it up while playing, clear when paused)")
    args = ap.parse_args()
    persistent = args.seconds <= 0

    gs = GameSense(args.seconds)
    registered = False
    last_track = None   # last song seen playing
    shown = False       # is our screen currently up
    shown_at = 0.0
    last_beat = 0.0

    while True:
        try:
            if not registered:
                gs.register()
                registered = True
                print("Registered with SteelSeries GG. Waiting for songs...", flush=True)

            track = current_track()
            # Timed mode: show on song change only (pause/resume won't re-show).
            # Persistent mode: also re-show after a pause, since we cleared it.
            if track and (track != last_track or (persistent and not shown)):
                quality = stream_quality()
                print(f"Now playing: {track[1]} - {track[0]} [{quality or '?'}]", flush=True)
                gs.show(*track, quality)
                shown = True
                shown_at = last_beat = time.monotonic()
            elif not track and persistent and shown:
                print("Paused - clearing screen", flush=True)
                gs.clear()
                shown = False
            elif not persistent and shown and time.monotonic() - shown_at >= args.seconds:
                # GG's timer has handed the screen back; otherwise do it ourselves.
                if not USE_GG_TIMER:
                    gs.clear()
                shown = False
            if track:
                last_track = track

            # Only keep-alive while our screen is up, so a heartbeat can't bring it back.
            if shown and time.monotonic() - last_beat > HEARTBEAT_SECONDS:
                gs.heartbeat()
                last_beat = time.monotonic()
        except Exception as e:  # GG not running, restarted, etc. -> retry
            if registered:
                print(f"Lost connection to SteelSeries GG ({e}); retrying...", flush=True)
            registered = False
            shown = False
            time.sleep(5)
            continue

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
