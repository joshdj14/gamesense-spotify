"""Rendering tests: pure logic, no device needed."""
import pytest

import oled_screen as o


def rows(canvas, x0, y0, w, h):
    """ASCII picture of a canvas region: '#' = lit, '.' = dark."""
    return ["".join("#" if canvas.px[y][x] else "." for x in range(x0, x0 + w))
            for y in range(y0, y0 + h)]


def lit(canvas):
    return sum(map(sum, canvas.px))


# ------------------------------------------------------------------ fonts ---

def test_glyph_A_bitmap():
    c = o.Canvas(8, 8)
    c.text5(0, 0, "A")
    assert rows(c, 0, 0, 5, 8) == [
        ".###.",
        "#...#",
        "#...#",
        "#...#",
        "#####",
        "#...#",
        "#...#",
        ".....",
    ]


def test_bold_and_scale_widen_glyph():
    plain, bold, big = o.Canvas(16, 16), o.Canvas(16, 16), o.Canvas(16, 16)
    plain.text5(0, 0, "I")
    bold.text5(0, 0, "I", bold=True)
    big.text5(0, 0, "I", scale=2)
    assert lit(bold) > lit(plain)
    assert lit(big) == 4 * lit(plain)


def test_tiny_font_L():
    c = o.Canvas(4, 5)
    c.text3(0, 0, "L")
    assert rows(c, 0, 0, 3, 5) == ["#..", "#..", "#..", "#..", "###"]


def test_tiny_font_is_uppercase_only():
    lower, upper = o.Canvas(20, 5), o.Canvas(20, 5)
    lower.text3(0, 0, "lossless")
    upper.text3(0, 0, "LOSSLESS")
    assert lower.px == upper.px


def test_tiny_font_unknown_char_uses_question_glyph():
    a, b = o.Canvas(4, 5), o.Canvas(4, 5)
    a.text3(0, 0, "#")   # not in the 3x5 font
    b.text3(0, 0, "?")
    assert a.px == b.px and lit(a) > 0


# --------------------------------------------------------- character fallback ---

@pytest.mark.parametrize("text, expected", [
    ("Beyoncé", "Beyonce"),
    ("Mötley Crüe", "Motley Crue"),
    ("Sigur Rós", "Sigur Ros"),
    ("東京", "??"),
    ("Привет", "??????"),
    ("plain ASCII", "plain ASCII"),
])
def test_ascii_strips_accents_and_replaces_non_latin(text, expected):
    assert o._ascii(text) == expected


def test_non_latin_char_renders_as_question_mark():
    a, b = o.Canvas(8, 8), o.Canvas(8, 8)
    a.text5(0, 0, "東")
    b.text5(0, 0, "?")
    assert a.px == b.px and lit(a) > 0


# ------------------------------------------------------------ truncation ---

def test_text5_truncates_with_dots():
    # 128 px wide at 6 px per char -> 21 chars fit; keep 19 + ".."
    c, ref = o.Canvas(128, 8), o.Canvas(128, 8)
    c.text5(0, 0, "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    ref.text5(0, 0, "ABCDEFGHIJKLMNOPQRS..")
    assert c.px == ref.px


def test_text5_short_text_not_truncated():
    c, ref = o.Canvas(128, 8), o.Canvas(128, 8)
    c.text5(0, 0, "Hello")
    ref.text5(0, 0, "Hello")
    assert c.px == ref.px
    assert not any(c.px[y][x] for y in range(8) for x in range(30, 128))


def test_wrap_short_text_is_one_line():
    assert o._wrap("Short", 10) == ["Short"]


def test_wrap_breaks_at_word_boundary():
    assert o._wrap("Hello there world", 11) == ["Hello there", "world"]


def test_wrap_long_word_is_hard_cut():
    assert o._wrap("Supercalifragilistic", 10) == ["Supercalif", "ragilistic"]


def test_wrap_gives_at_most_two_lines():
    lines = o._wrap("one two three four five six seven eight nine ten", 10)
    assert len(lines) == 2


def test_fit_prefers_big_bold_when_it_fits():
    scale, bold, lines = o._fit("Raq baby", 128, [(2, 1), (1, 1)])
    assert (scale, bold, lines) == (2, 1, ["Raq baby"])


def test_fit_falls_back_to_small_for_long_titles():
    scale, bold, lines = o._fit("A Really Quite Long Song Title Here", 128, [(2, 1), (1, 1)])
    assert (scale, bold) == (1, 1)
    assert len(lines) <= 2


# ------------------------------------------------------------- bytes/frame ---

def test_to_bytes_packing_msb_first():
    c = o.Canvas(16, 2)
    c.set(0, 0)
    c.set(15, 1)
    assert c.to_bytes() == [0x80, 0x00, 0x00, 0x01]


def test_set_ignores_out_of_bounds():
    c = o.Canvas(8, 8)
    c.set(-1, 0)
    c.set(8, 8)
    assert lit(c) == 0


def test_frame_has_every_resolution_with_right_length():
    f = o.frame("Raq baby", "Belt Boyz", "SPOTIFY | LOSSLESS")
    assert set(f) == {f"image-data-{w}x{h}" for w, h in o.RESOLUTIONS}
    for w, h in o.RESOLUTIONS:
        data = f[f"image-data-{w}x{h}"]
        assert len(data) == w * h // 8
        assert all(0 <= b <= 255 for b in data)
        assert any(data)


def test_quality_line_drawn_at_bottom_only_when_given():
    with_q = o.render(128, 52, "Raq baby", "Belt Boyz", "LOSSLESS")
    without = o.render(128, 52, "Raq baby", "Belt Boyz", "")
    bottom = lambda c: sum(sum(row) for row in c.px[47:52])
    assert bottom(with_q) > 0
    assert bottom(without) == 0


def test_render_handles_empty_artist_and_long_everything():
    c = o.render(128, 52, "x" * 200, "", "Y" * 60)
    assert len(c.to_bytes()) == 128 * 52 // 8
