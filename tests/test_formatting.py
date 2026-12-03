"""'What text goes on screen': footer, window-title parsing, quality, app names."""
import pytest

import spotify_oled as s


# ---------------------------------------------------------------- footer ---

@pytest.mark.parametrize("app, quality, expected", [
    ("Spotify", "LOSSLESS", "SPOTIFY | LOSSLESS"),
    ("Spotify", "Very High 320kbps", "SPOTIFY | Very High 320kbps"),
    ("Spotify", "", "SPOTIFY"),
    ("Chrome", "", "CHROME"),
    ("Chrome", "LOSSLESS", "CHROME"),        # quality only means something for Spotify
    ("Apple Music", "", "APPLE MUSIC"),
])
def test_format_footer(app, quality, expected):
    assert s.format_footer(app, quality) == expected


def test_bottom_line_reads_quality_only_for_spotify(monkeypatch):
    calls = []
    monkeypatch.setattr(s, "stream_quality", lambda: calls.append(1) or "LOSSLESS")
    assert s.bottom_line("Spotify") == "SPOTIFY | LOSSLESS"
    assert s.bottom_line("Edge") == "EDGE"
    assert len(calls) == 1


def test_format_console():
    line = s.format_console(("Belt Boyz", "Raq baby", "Spotify"), "SPOTIFY | LOSSLESS")
    assert line == "Now playing: Raq baby - Belt Boyz [SPOTIFY | LOSSLESS]"


# ---------------------------------------------------------- window titles ---

@pytest.mark.parametrize("title, expected", [
    ("Belt Boyz - Raq baby", ("Belt Boyz", "Raq baby")),
    ("AC/DC - Back In Black - Remastered", ("AC/DC", "Back In Black - Remastered")),
    ("  Artist  -  Song  ", ("Artist", "Song")),
    ("Spotify", None),
    ("Spotify Free", None),
    ("Spotify Premium", None),
    ("Spotify - Advertisement", None),   # Spotify's own branding, not a song
    ("", None),
    ("NoSeparator", None),
])
def test_parse_window_title(title, expected):
    assert s.parse_window_title(title) == expected


def test_ads_show_up_as_songs():
    # Spotify shows ads in the title like a track; we don't try to filter them.
    assert s.parse_window_title("Brand Name - Advertisement") == ("Brand Name", "Advertisement")


def test_current_track_picks_first_playing_window(monkeypatch):
    monkeypatch.setattr(s, "spotify_window_titles", lambda: ["Spotify Premium", "A - B"])
    assert s.current_track() == ("A", "B")
    monkeypatch.setattr(s, "spotify_window_titles", lambda: ["Spotify Premium"])
    assert s.current_track() is None


# --------------------------------------------------------------- quality ---

@pytest.mark.parametrize("lines, expected", [
    (["audio.play_bitrate_non_metered_enumeration=5"], "LOSSLESS"),
    (["audio.play_bitrate_enumeration=3"], "Very High 320kbps"),
    (["audio.play_bitrate_enumeration=0"], "Low 24kbps"),
    # non-metered (desktop on Wi-Fi/Ethernet) wins over the general setting
    (["audio.play_bitrate_enumeration=2", "audio.play_bitrate_non_metered_enumeration=5"], "LOSSLESS"),
    (["audio.play_bitrate_enumeration=9"], "Quality 9"),
    (["audio.play_bitrate_non_metered_enumeration=abc", "audio.play_bitrate_enumeration=1"], "Normal 96kbps"),
    (['app.player.autoplay=true', 'storage.size=1024'], ""),
    ([], ""),
])
def test_parse_quality(lines, expected):
    assert s.parse_quality(lines) == expected


def test_stream_quality_reads_prefs_file(tmp_path, monkeypatch):
    prefs = tmp_path / "prefs"
    prefs.write_text('language="en"\naudio.play_bitrate_non_metered_enumeration=5\n', encoding="utf-8")
    missing = tmp_path / "nope" / "prefs"
    monkeypatch.setattr(s, "_prefs_files", lambda: [str(missing), str(prefs)])
    assert s.stream_quality() == "LOSSLESS"


def test_stream_quality_no_prefs(monkeypatch):
    monkeypatch.setattr(s, "_prefs_files", lambda: [])
    assert s.stream_quality() == ""


# ------------------------------------------------------------- app names ---

@pytest.mark.parametrize("app_id, expected", [
    ("Spotify.exe", "Spotify"),
    ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Spotify"),
    ("Chrome", "Chrome"),
    ("MSEdge", "Edge"),
    ("308046B0AF4A39CB", "Firefox"),
    ("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", "Media Player"),
    ("C:\\Program Files\\Thing\\someplayer.exe", "Someplayer"),
    ("Publisher.CoolApp_abc123!CoolApp", "CoolApp"),
])
def test_app_name(app_id, expected):
    assert s._app_name(app_id) == expected
