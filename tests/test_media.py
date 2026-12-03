"""Windows media session reading, with the winrt API faked (runs on any OS)."""
import types

import pytest

import spotify_oled as s

PLAYING, PAUSED = "playing", "paused"


class FakeSession:
    def __init__(self, app_id, status, title="", artist="", album_artist=""):
        self.source_app_user_model_id = app_id
        self._status = status
        self._props = types.SimpleNamespace(title=title, artist=artist, album_artist=album_artist)

    def get_playback_info(self):
        return types.SimpleNamespace(playback_status=self._status)

    async def try_get_media_properties_async(self):
        return self._props


class FakeManager:
    def __init__(self, sessions, current=None):
        self.sessions, self.current = sessions, current

    def get_sessions(self):
        return self.sessions

    def get_current_session(self):
        return self.current


@pytest.fixture
def media(monkeypatch):
    """Returns a function that installs a fake session manager."""
    monkeypatch.setattr(s, "_Status", types.SimpleNamespace(PLAYING=PLAYING), raising=False)

    def install(sessions, current=None, fail=False):
        class Mgr:
            @staticmethod
            async def request_async():
                if fail:
                    raise OSError("media service down")
                return FakeManager(sessions, current)
        monkeypatch.setattr(s, "_SessionManager", Mgr, raising=False)
        return s.MediaWatcher()
    return install


def test_reads_playing_session(media):
    w = media([FakeSession("Spotify.exe", PLAYING, "Raq baby", "Belt Boyz")])
    assert w.now_playing() == ("Belt Boyz", "Raq baby", "Spotify")


def test_skips_paused_sessions(media):
    w = media([FakeSession("Spotify.exe", PAUSED, "Old", "X"),
               FakeSession("Chrome", PLAYING, "Video", "Channel")])
    assert w.now_playing() == ("Channel", "Video", "Chrome")


def test_prefers_current_session_when_two_play(media):
    spotify = FakeSession("Spotify.exe", PLAYING, "Song", "Artist")
    chrome = FakeSession("Chrome", PLAYING, "Video", "Channel")
    w = media([spotify, chrome], current=chrome)
    assert w.now_playing()[2] == "Chrome"


def test_skips_sessions_without_title(media):
    w = media([FakeSession("Chrome", PLAYING, ""),
               FakeSession("MSEdge", PLAYING, "Clip", "")])
    assert w.now_playing() == ("", "Clip", "Edge")


def test_falls_back_to_album_artist(media):
    w = media([FakeSession("Spotify.exe", PLAYING, "Song", "", "Album Artist")])
    assert w.now_playing()[0] == "Album Artist"


def test_nothing_playing(media):
    w = media([FakeSession("Spotify.exe", PAUSED, "Song", "A")])
    assert w.now_playing() is None


def test_error_resets_manager_and_returns_none(media):
    w = media([], fail=True)
    assert w.now_playing() is None
    assert w.manager is None


def test_now_playing_uses_watcher(monkeypatch):
    fake = types.SimpleNamespace(now_playing=lambda: ("A", "B", "Chrome"))
    monkeypatch.setattr(s, "_watcher", fake)
    assert s.now_playing() == ("A", "B", "Chrome")


def test_now_playing_falls_back_to_spotify_window(monkeypatch):
    monkeypatch.setattr(s, "_watcher", None)
    monkeypatch.setattr(s, "spotify_window_titles", lambda: ["Belt Boyz - Raq baby"])
    assert s.now_playing() == ("Belt Boyz", "Raq baby", "Spotify")
    monkeypatch.setattr(s, "spotify_window_titles", lambda: ["Spotify Premium"])
    assert s.now_playing() is None
