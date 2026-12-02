"""
Draws the Now Playing screen as a 1-bit bitmap for SteelSeries OLEDs,
using built-in pixel fonts (so we control the font size).

Layout:
    WEST MEMPHIS          <- bold 5x7
    YTB Fatt              <- regular 5x7
    LOSSLESS              <- tiny 3x5
"""

import struct
import unicodedata
import zlib

# Screen sizes GameSense supports for raw bitmaps (device-type "screened-WxH").
# 128x52 = Arctis Nova Pro base station (area below its status bar).
RESOLUTIONS = [(128, 36), (128, 40), (128, 48), (128, 52), (128, 64)]

# ------------------------------------------------------------------ fonts ---

# Classic 5x8 font, ASCII 0x20-0x7E. 5 columns per glyph; bit 0 = top row.
_F5 = bytes.fromhex(
    "0000000000" "00005f0000" "0007000700" "147f147f14" "242a7f2a12"  #  !"#$
    "2313086462" "3649552250" "0005030000" "001c224100" "0041221c00"  # %&'()
    "082a1c2a08" "08083e0808" "0050300000" "0808080808" "0060600000"  # *+,-.
    "2010080402" "3e5149453e" "00427f4000" "4261514946" "2141454b31"  # /0123
    "1814127f10" "2745454539" "3c4a494930" "0171090503" "3649494936"  # 45678
    "064949291e" "0036360000" "0056360000" "0814224100" "1414141414"  # 9:;<=
    "0041221408" "0201510906" "324979413e" "7e1111117e" "7f49494936"  # >?@AB
    "3e41414122" "7f4141221c" "7f49494941" "7f09090101" "3e41415132"  # CDEFG
    "7f0808087f" "00417f4100" "2040413f01" "7f08142241" "7f40404040"  # HIJKL
    "7f0204027f" "7f0408107f" "3e4141413e" "7f09090906" "3e4151215e"  # MNOPQ
    "7f09192946" "4649494931" "01017f0101" "3f4040403f" "1f2040201f"  # RSTUV
    "7f2018207f" "6314081463" "0304780403" "6151494543" "00007f4141"  # WXYZ[
    "0204081020" "41417f0000" "0402010204" "4040404040" "0001020400"  # \]^_`
    "2054545478" "7f48444438" "3844444420" "384444487f" "3854545418"  # abcde
    "087e090102" "18a4a4a47c" "7f08040478" "00447d4000" "4080847d00"  # fghij
    "007f102844" "00417f4000" "7c04180478" "7c08040478" "3844444438"  # klmno
    "fc24242418" "18242418fc" "7c08040408" "4854545420" "043f444020"  # pqrst
    "3c4040207c" "1c2040201c" "3c4030403c" "4428102844" "1ca0a0a07c"  # uvwxy
    "4464544c44" "0008364100" "00007f0000" "0041360800" "0201020402"  # z{|}~
)

# Tiny 3x5 font (uppercase only). Each glyph: 5 rows of 3 bits, MSB = left.
_F3 = {
    " ": "000 000 000 000 000", ".": "000 000 000 000 010", ":": "000 010 000 010 000",
    "-": "000 000 111 000 000", "|": "010 010 010 010 010", "/": "001 001 010 100 100", "?": "110 001 010 000 010",
    "0": "111 101 101 101 111", "1": "010 110 010 010 111", "2": "110 001 010 100 111",
    "3": "110 001 010 001 110", "4": "101 101 111 001 001", "5": "111 100 110 001 110",
    "6": "011 100 111 101 111", "7": "111 001 010 010 010", "8": "111 101 111 101 111",
    "9": "111 101 111 001 110",
    "A": "010 101 111 101 101", "B": "110 101 110 101 110", "C": "011 100 100 100 011",
    "D": "110 101 101 101 110", "E": "111 100 110 100 111", "F": "111 100 110 100 100",
    "G": "011 100 101 101 011", "H": "101 101 111 101 101", "I": "111 010 010 010 111",
    "J": "001 001 001 101 010", "K": "101 101 110 101 101", "L": "100 100 100 100 111",
    "M": "101 111 111 101 101", "N": "110 101 101 101 101", "O": "010 101 101 101 010",
    "P": "110 101 110 100 100", "Q": "010 101 101 110 011", "R": "110 101 110 101 101",
    "S": "011 100 010 001 110", "T": "111 010 010 010 010", "U": "101 101 101 101 111",
    "V": "101 101 101 101 010", "W": "101 101 111 111 101", "X": "101 101 010 101 101",
    "Y": "101 101 010 010 010", "Z": "111 001 010 100 111",
}


def _ascii(text):
    """Strip accents (é -> e) and replace anything the font lacks with '?'."""
    text = unicodedata.normalize("NFKD", text)
    out = []
    for ch in text:
        if unicodedata.combining(ch):
            continue
        out.append(ch if 0x20 <= ord(ch) <= 0x7E else "?")
    return "".join(out)


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [[0] * w for _ in range(h)]

    def set(self, x, y):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = 1

    def text5(self, x, y, text, bold=False, scale=1):
        """5x8 font, optionally scaled up. Truncates with '..' to fit the width."""
        adv = (6 + bold) * scale
        text = _ascii(text)
        max_chars = (self.w - x + scale) // adv
        if len(text) > max_chars:
            text = text[: max(0, max_chars - 2)].rstrip() + ".."
        for i, ch in enumerate(text):
            o = (ord(ch) - 0x20) * 5
            for col in range(5):
                bits = _F5[o + col]
                for row in range(8):
                    if bits >> row & 1:
                        for dx in range(scale + bold):
                            for dy in range(scale):
                                self.set(x + i * adv + col * scale + dx, y + row * scale + dy)

    def text3(self, x, y, text):
        """Tiny 3x5 font, advance 4px."""
        for i, ch in enumerate(_ascii(text).upper()):
            rows = _F3.get(ch, _F3["?"]).split()
            for r, bits in enumerate(rows):
                for c in range(3):
                    if bits[c] == "1":
                        self.set(x + i * 4 + c, y + r)

    def to_bytes(self):
        """Row-major, MSB first, 1 = white — the GameSense image-data format."""
        out = []
        for row in self.px:
            for b in range(0, self.w, 8):
                v = 0
                for bit in row[b:b + 8]:
                    v = (v << 1) | bit
                out.append(v)
        return out

    def save_png(self, path, scale=6):
        """Preview image (white on black, scaled up)."""
        raw = b""
        for row in self.px:
            line = bytes(255 if p else 0 for p in row for _ in range(scale))
            raw += (b"\x00" + line) * scale

        def chunk(tag, data):
            c = tag + data
            return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c))

        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", self.w * scale, self.h * scale, 8, 0, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(raw))
        png += chunk(b"IEND", b"")
        with open(path, "wb") as f:
            f.write(png)


def _wrap(text, max_chars):
    """Split text into at most 2 lines at word boundaries (2nd line may be truncated later)."""
    text = _ascii(text)
    if len(text) <= max_chars:
        return [text]
    cut = text.rfind(" ", 0, max_chars + 1)
    if cut <= 0:
        cut = max_chars
    return [text[:cut].rstrip(), text[cut:].lstrip()]


# Blank rows to leave at the top. The Arctis Nova Pro base station already keeps
# its status bar outside the 128x52 area it gives apps, so this is 0.
STATUS_BAR_64 = 0


def render(w, h, title, artist, quality):
    return _render_full(w, h, title, artist, quality)


def _fit(text, w, options):
    """Pick the first (scale, bold) style whose word-wrap fits in 2 lines; else the last, truncated."""
    for scale, bold in options:
        per_line = (w + scale) // ((6 + bold) * scale)
        lines = _wrap(text, per_line)
        if all(len(l) <= per_line for l in lines):
            return scale, bold, lines
    return scale, bold, lines


def _width(text, scale, bold):
    return len(text) * (6 + bold) * scale - scale


def _render_full(w, h, title, artist, quality):
    """Full-screen layout: title as big as it fits, artist below, quality at the bottom,
    everything centred."""
    c = Canvas(w, h)
    title, artist = _ascii(title), _ascii(artist)
    blocks = []  # (scale, bold, lines)
    blocks.append(_fit(title, w, [(2, 1), (1, 1)]))
    # Artist at double size only if both title and artist fit on one line each.
    a = _fit(artist, w, [(2, 0)])
    if not (len(blocks[0][2]) == 1 and len(a[2]) == 1 and _width(a[2][0], 2, 0) <= w):
        a = (1, 0, _wrap(artist, (w + 1) // 6)[:1])
    blocks.append(a)

    quality_h = 7 if quality else 0          # 5px font + 2px gap
    gap = 3
    heights = [len(lines) * 8 * s + (len(lines) - 1) for s, _, lines in blocks]
    total = sum(heights) + gap * (len(blocks) - 1)
    y = STATUS_BAR_64 + max(0, (h - STATUS_BAR_64 - quality_h - total) // 2)
    for (s, b, lines), bh in zip(blocks, heights):
        for line in lines:
            c.text5(max(0, (w - _width(line, s, b)) // 2), y, line, bold=b, scale=s)
            y += 8 * s + 1
        y += gap - 1
    if quality:
        c.text3((w - len(quality) * 4 + 1) // 2, h - 5, quality)
    return c


def frame(title, artist, quality):
    """GameSense frame with an image for every supported screen size."""
    return {f"image-data-{w}x{h}": render(w, h, title, artist, quality).to_bytes()
            for w, h in RESOLUTIONS}
