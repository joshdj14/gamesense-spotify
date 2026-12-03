"""GameSense HTTP calls, with urlopen faked (no SteelSeries GG needed)."""
import io
import json
import urllib.error

import pytest

import oled_screen
import spotify_oled as s


class FakeUrlopen:
    def __init__(self):
        self.requests = []      # (url, body dict)
        self.fail_with = None

    def __call__(self, req, timeout=None):
        if self.fail_with is not None:
            raise self.fail_with
        self.requests.append((req.full_url, json.loads(req.data)))
        return io.BytesIO(b"{}")

    def paths(self):
        return [url.rsplit("/", 1)[1] for url, _ in self.requests]


@pytest.fixture
def net(tmp_path, monkeypatch):
    props = tmp_path / "coreProps.json"
    props.write_text(json.dumps({"address": "127.0.0.1:51234"}), encoding="utf-8")
    monkeypatch.setattr(s, "CORE_PROPS", str(props))
    fake = FakeUrlopen()
    monkeypatch.setattr(s.urllib.request, "urlopen", fake)
    return fake


def test_register_payloads(net):
    s.GameSense(8).register()
    assert net.paths() == ["game_metadata", "bind_game_event"]
    url, meta = net.requests[0]
    assert url == "http://127.0.0.1:51234/game_metadata"
    assert meta["game"] == s.GAME
    bind = net.requests[1][1]
    assert bind["event"] == s.EVENT
    handlers = bind["handlers"]
    assert [h["device-type"] for h in handlers] == \
        [f"screened-{w}x{h}" for w, h in oled_screen.RESOLUTIONS]
    for h, (w, hh) in zip(handlers, oled_screen.RESOLUTIONS):
        data = h["datas"][0]
        assert len(data["image-data"]) == w * hh // 8
        assert "length-millis" not in data       # we clear the screen ourselves


def test_register_with_gg_timer_sets_length(net, monkeypatch):
    monkeypatch.setattr(s, "USE_GG_TIMER", True)
    s.GameSense(8).register()
    for h in net.requests[1][1]["handlers"]:
        assert h["datas"][0]["length-millis"] == 8000


def test_show_sends_frame_and_changes_value_each_time(net):
    gs = s.GameSense(8)
    gs.show("Belt Boyz", "Raq baby", "SPOTIFY | LOSSLESS")
    gs.show("Belt Boyz", "Raq baby", "SPOTIFY | LOSSLESS")
    values = []
    for url, body in net.requests:
        assert url.endswith("/game_event")
        frame = body["data"]["frame"]
        assert set(frame) == {f"image-data-{w}x{h}" for w, h in oled_screen.RESOLUTIONS}
        values.append(body["data"]["value"])
    assert values[0] != values[1]
    assert all(0 <= v < 100 for v in values)


def test_counter_wraps_at_100(net):
    gs = s.GameSense(8)
    gs.counter = 99
    gs.show("a", "b")
    assert net.requests[0][1]["data"]["value"] == 0


def test_clear_and_heartbeat(net):
    gs = s.GameSense(8)
    gs.clear()
    gs.heartbeat()
    assert net.paths() == ["stop_game", "game_heartbeat"]
    assert all(body == {"game": s.GAME} for _, body in net.requests)


def test_connection_error_forgets_address(net, tmp_path, monkeypatch):
    gs = s.GameSense(8)
    gs.heartbeat()
    assert gs.address == "127.0.0.1:51234"
    net.fail_with = urllib.error.URLError("refused")
    with pytest.raises(urllib.error.URLError):
        gs.heartbeat()
    assert gs.address is None                    # GG may come back on a new port
    # ...and the next call re-reads coreProps.json
    (tmp_path / "coreProps.json").write_text(json.dumps({"address": "127.0.0.1:60000"}))
    net.fail_with = None
    gs.heartbeat()
    assert net.requests[-1][0] == "http://127.0.0.1:60000/game_heartbeat"


def test_http_error_raises_runtime_error(net):
    net.fail_with = urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b"nope"))
    with pytest.raises(RuntimeError, match="HTTP 400 nope"):
        s.GameSense(8).heartbeat()


def test_missing_core_props_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "CORE_PROPS", str(tmp_path / "missing.json"))
    with pytest.raises(OSError):
        s.GameSense(8).heartbeat()
