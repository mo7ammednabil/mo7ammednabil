"""Draws text as SVG paths so the artwork looks the same on every device.

GitHub shows README images in a sandbox that cannot load web fonts, so every
letter is shaped with HarfBuzz, drawn from the fonts in ./fonts and reused.
"""
from __future__ import annotations

from functools import cache
from pathlib import Path
from xml.sax.saxutils import escape

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

FONT_DIR = Path(__file__).with_name("fonts")
FILES = {
    "display": "PlayfairDisplay-SemiBold.ttf",
    "italic": "PlayfairDisplay-MediumItalic.ttf",
    "body": "DMSans-Regular.ttf",
    "medium": "DMSans-Medium.ttf",
    "bold": "DMSans-Bold.ttf",
    "arabic": "IBMPlexSansArabic-SemiBold.ttf",
}


class Font:
    def __init__(self, key: str):
        path = FONT_DIR / FILES[key]
        self.key = key
        face = hb.Face(hb.Blob.from_file_path(str(path)))
        self.shaper = hb.Font(face)
        self.upem = face.upem
        font = TTFont(path)
        self.names = font.getGlyphOrder()
        self.glyphs = font.getGlyphSet()
        self.cmap = font.getBestCmap()

    def outline(self, gid: int) -> str:
        pen = SVGPathPen(self.glyphs)
        self.glyphs[self.names[gid]].draw(pen)
        return pen.getCommands()

    def shape(self, text: str, rtl: bool):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        buffer.direction = "rtl" if rtl else "ltr"
        hb.shape(self.shaper, buffer)
        return list(zip(buffer.glyph_infos, buffer.glyph_positions))


@cache
def load(key: str) -> Font:
    return Font(key)


def _is_rtl(char: str) -> bool:
    return "\u0590" <= char <= "\u08ff" or "\ufb1d" <= char <= "\ufdff" or "\ufe70" <= char <= "\ufeff"


def _runs(text: str, key: str):
    """Split text into pieces that share one font and one direction."""
    primary, arabic, latin = load(key), load("arabic"), load("body")
    runs: list[list] = []
    for char in text:
        rtl = _is_rtl(char)
        if char == " " and runs:
            runs[-1][2] += char
            continue
        if rtl:
            font = arabic
        elif ord(char) in primary.cmap:
            font = primary
        elif ord(char) in latin.cmap:
            font = latin
        else:
            continue  # emoji and other glyphs none of the fonts have
        if runs and runs[-1][0] is font and runs[-1][1] == rtl:
            runs[-1][2] += char
        else:
            runs.append([font, rtl, char])
    if runs and runs[0][1]:
        runs.reverse()
    return runs


def _shape(text: str, key: str):
    return [(font, font.shape(piece, rtl)) for font, rtl, piece in _runs(text, key)]


def measure(text: str, key: str, size: float) -> float:
    return sum(pos.x_advance * size / font.upem for font, glyphs in _shape(text, key) for _, pos in glyphs)


def wrap(text: str, key: str, size: float, width: float, max_lines: int) -> list[str]:
    words, lines = text.split(), []
    while words and len(lines) < max_lines:
        line = words.pop(0)
        while words and measure(f"{line} {words[0]}", key, size) <= width:
            line = f"{line} {words.pop(0)}"
        lines.append(line)
    if lines and (words or measure(lines[-1], key, size) > width):
        last = lines[-1]
        while last and measure(last + "…", key, size) > width:
            last = last[:-1]
        lines[-1] = last.rstrip(" ,.") + "…"
    return lines


class Canvas:
    """A minimal SVG document that knows how to set type."""

    def __init__(self, width: int, height: int, title: str):
        self.width, self.height, self.title = width, height, title
        self.defs: dict[str, str] = {}
        self.css: list[str] = []
        self.body: list[str] = []

    def add(self, markup: str) -> None:
        self.body.append(markup)

    def define(self, key: str, markup: str) -> None:
        self.defs.setdefault(key, markup)

    def text(self, x, y, text, font="body", size=16.0, fill="#000", anchor="start") -> float:
        shaped = _shape(text, font)
        total = sum(pos.x_advance * size / f.upem for f, glyphs in shaped for _, pos in glyphs)
        x -= {"start": 0, "middle": total / 2, "end": total}[anchor]
        for face, glyphs in shaped:
            scale, pen, uses = size / face.upem, 0, []
            for info, pos in glyphs:
                ref = f"{face.key}{info.codepoint}"
                if ref not in self.defs:
                    outline = face.outline(info.codepoint)
                    if outline:
                        self.define(ref, f'<path id="{ref}" d="{outline}"/>')
                if ref in self.defs:
                    uses.append(f'<use href="#{ref}" x="{pen + pos.x_offset}" y="{pos.y_offset}"/>')
                pen += pos.x_advance
            self.add(f'<g fill="{fill}" transform="translate({x:.1f} {y:.1f}) scale({scale:.5f} {-scale:.5f})">'
                     f'{"".join(uses)}</g>')
            x += pen * scale
        return total

    def svg(self) -> str:
        style = f"<style>{''.join(self.css)}</style>" if self.css else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" '
                f'viewBox="0 0 {self.width} {self.height}" role="img">'
                f"<title>{escape(self.title)}</title>{style}"
                f"<defs>{''.join(self.defs.values())}</defs>{''.join(self.body)}</svg>\n")
