"""Display timing and shortcut behaviour, driven by a fake clock and fake GameSense."""
import pytest

import spotify_oled as s
from fakes import FakeGameSense

SONG_A = ("Belt Boyz", "Raq baby", "Spotify")
SONG_B = ("Artist", "Video", "Chrome")


def footer(app):
    return s.format_footer(app, "LOSSLESS" if app == "Spotify" else "")


@pytest.fixture
def gs():
    return FakeGameSense()


def make(gs, seconds=8, **kw):
    kw.setdefault("use_gg_timer", False)
    return s.Display(gs, seconds, footer=footer, log=lambda msg: None, **kw)


def test_new_song_is_shown(gs):
    d = make(gs)
    d.step(0, SONG_A)
    assert gs.calls == [("show", "Belt Boyz", "Raq baby", "SPOTIFY | LOSSLESS")]


def test_clears_after_8_seconds_not_before(gs):
    d = make(gs)
    d.step(0, SONG_A)
    gs.take()
    for t in range(1, 8):
        d.step(t, SONG_A)
    d.step(7.9, SONG_A)
    assert "clear" not in gs.kinds()
    d.step(8.0, SONG_A)
    assert gs.kinds()[-1] == "clear"
    assert not d.shown


def test_clears_once_only(gs):
    d = make(gs)
    d.step(0, SONG_A)
    for t in range(1, 30):
        d.step(t, SONG_A)
    assert gs.kinds().count("clear") == 1


def test_still_clears_if_song_pauses_during_display(gs):
    d = make(gs)
    d.step(0, SONG_A)
    d.step(3, None)
    d.step(8, None)
    assert gs.kinds() == ["show", "clear"]


def test_song_change_reshows_and_restarts_timer(gs):
    d = make(gs)
    d.step(0, SONG_A)
    d.step(5, SONG_B)
    assert gs.calls[-1] == ("show", "Artist", "Video", "CHROME")
    d.step(12, SONG_B)                # 7 s after B started
    assert "clear" not in gs.kinds()
    d.step(13, SONG_B)
    assert gs.kinds()[-1] == "clear"


def test_pause_and_resume_same_song_does_not_reshow(gs):
    d = make(gs)
    d.step(0, SONG_A)
    d.step(9, SONG_A)                 # cleared
    gs.take()
    d.step(10, None)                  # paused
    d.step(20, SONG_A)                # resumed
    assert gs.calls == []


def test_shortcut_shows_current_song(gs):
    d = make(gs)
    d.step(0, SONG_A)
    d.step(9, SONG_A)                 # cleared
    gs.take()
    d.step(30, SONG_A, requested=True)
    assert gs.calls == [("show", "Belt Boyz", "Raq baby", "SPOTIFY | LOSSLESS")]
    d.step(37.9, SONG_A)
    assert gs.kinds() == ["show"]
    d.step(38, SONG_A)
    assert gs.kinds() == ["show", "clear"]


def test_shortcut_while_paused_shows_paused(gs):
    d = make(gs)
    d.step(0, SONG_A)
    d.step(9, None)
    gs.take()
    d.step(20, None, requested=True)
    assert gs.calls == [("show", "Belt Boyz", "Raq baby", "PAUSED")]
    d.step(28, None)
    assert gs.kinds()[-1] == "clear"


def test_shortcut_with_nothing_ever_played_does_nothing(gs):
    d = make(gs)
    d.step(0, None, requested=True)
    assert gs.calls == []


def test_heartbeat_only_while_shown(gs):
    d = make(gs, seconds=30)
    d.step(0, SONG_A)
    for t in range(1, 30):
        d.step(t, SONG_A)
    beats = gs.kinds().count("heartbeat")
    assert beats >= 2                 # every ~10 s while up
    d.step(30, SONG_A)                # cleared
    gs.take()
    for t in range(31, 100):
        d.step(t, SONG_A)
    assert gs.calls == []


def test_gg_timer_mode_does_not_call_clear(gs):
    d = make(gs, use_gg_timer=True)
    d.step(0, SONG_A)
    d.step(8, SONG_A)
    assert gs.kinds() == ["show"]
    assert not d.shown


def test_persistent_mode_stays_up_then_clears_on_pause(gs):
    d = make(gs, seconds=0)
    d.step(0, SONG_A)
    for t in range(1, 60):
        d.step(t, SONG_A)
    assert "clear" not in gs.kinds()
    d.step(60, None)
    assert gs.kinds()[-1] == "clear"


def test_persistent_mode_reshows_on_resume(gs):
    d = make(gs, seconds=0)
    d.step(0, SONG_A)
    d.step(1, None)
    gs.take()
    d.step(2, SONG_A)
    assert gs.kinds() == ["show"]


def test_persistent_mode_shortcut_while_paused_holds_8s(gs):
    d = make(gs, seconds=0)
    d.step(0, SONG_A)
    d.step(1, None)
    gs.take()
    d.step(5, None, requested=True)
    assert gs.calls == [("show", "Belt Boyz", "Raq baby", "PAUSED")]
    d.step(12.9, None)
    assert gs.kinds() == ["show"]
    d.step(13, None)
    assert gs.kinds() == ["show", "clear"]


def test_reset_after_lost_connection_reshows_on_shortcut(gs):
    d = make(gs)
    d.step(0, SONG_A)
    d.reset()                         # GG went away
    gs.take()
    d.step(1, SONG_A)                 # same song: no surprise re-show
    assert gs.calls == []
    d.step(2, SONG_A, requested=True)
    assert gs.kinds() == ["show"]


def test_logs_each_new_song(gs):
    lines = []
    d = s.Display(gs, 8, footer=footer, use_gg_timer=False, log=lines.append)
    d.step(0, SONG_A)
    d.step(1, SONG_A)
    d.step(2, SONG_B)
    assert lines == ["Now playing: Raq baby - Belt Boyz [SPOTIFY | LOSSLESS]",
                     "Now playing: Video - Artist [CHROME]"]
