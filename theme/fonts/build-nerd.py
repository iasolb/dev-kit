"""Build Comic Mono Nerd Font: Comic Mono plus every Nerd Fonts icon.

Comic Mono has no icon glyphs, and macOS does not borrow most of them from
another installed font, so file icons in nvim show as boxes. This copies the
icons out of any "Nerd Font Mono" .ttf into Comic Mono, sized to its cell.

    uv run --with fonttools theme/fonts/build-nerd.py <SomeNerdFontMono.ttf>

The result is committed in theme/fonts/comic-mono-nerd/, so this only runs
again to pick up a newer Nerd Fonts release.
"""

from __future__ import annotations

import sys
from pathlib import Path

from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

FONTS = Path(__file__).resolve().parent
BASE = FONTS / "comic-mono"
OUT = FONTS / "comic-mono-nerd"
FAMILY = "Comic Mono Nerd Font"
STYLES = {
    "Regular": ("ComicMono.ttf", "ComicMonoNF"),
    "Bold": ("ComicMono-Bold.ttf", "ComicMonoNF-Bold"),
}


def is_icon(code: int) -> bool:
    """Private-use code points: where Nerd Fonts keeps its icons."""
    return 0xE000 <= code <= 0xF8FF or 0xF0000 <= code <= 0x10FFFD


def fills_cell(code: int) -> bool:
    """Powerline separators, which must reach the top and bottom of a row."""
    return 0xE0B0 <= code <= 0xE0D7


def rename(font: TTFont, style: str, postscript: str) -> None:
    names = font["name"]
    full = FAMILY if style == "Regular" else f"{FAMILY} {style}"
    values = {1: FAMILY, 2: style, 3: f"{full} (dev-kit)", 4: full, 6: postscript}
    names.names = [n for n in names.names if n.nameID not in {*values, 16, 17}]
    for name_id, value in values.items():
        names.setName(value, name_id, 3, 1, 0x409)
        names.setName(value, name_id, 1, 0, 0)


def merge(base_path: Path, icons: TTFont, style: str, postscript: str) -> TTFont:
    font = TTFont(base_path)
    cell = font["hmtx"][font.getBestCmap()[ord("A")]][0]
    icon_map = icons.getBestCmap()
    icon_cell = icons["hmtx"][icon_map[ord("A")]][0]
    top, bottom = font["hhea"].ascent, font["hhea"].descent
    icon_top, icon_bottom = icons["hhea"].ascent, icons["hhea"].descent
    scale = cell / icon_cell
    stretch = (top - bottom) / (icon_top - icon_bottom)
    middle, icon_middle = (top + bottom) / 2, (icon_top + icon_bottom) / 2

    glyphs = icons.getGlyphSet()
    order = font.getGlyphOrder()
    added: dict[int, str] = {}
    for code in sorted(c for c in icon_map if is_icon(c)):
        height = stretch if fills_cell(code) else scale
        shift = middle - icon_middle * height
        pen = TTGlyphPen(None)
        # Drawing through the glyph set flattens composites on the way.
        glyphs[icon_map[code]].draw(TransformPen(pen, (scale, 0, 0, height, 0, shift)))
        name = f"u{code:05X}"
        glyph = pen.glyph()
        font["glyf"][name] = glyph
        glyph.recalcBounds(font["glyf"])
        font["hmtx"][name] = (cell, getattr(glyph, "xMin", 0))
        added[code] = name
    font.setGlyphOrder(list(dict.fromkeys([*order, *added.values()])))

    # Material icons sit past U+FFFF, which only a format 12 table can hold.
    every = {**font.getBestCmap(), **added}
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap.update({c: n for c, n in added.items() if c <= 0xFFFF})
    wide = CmapSubtable.newSubtable(12)
    wide.platformID, wide.platEncID, wide.language = 3, 10, 0
    wide.cmap = every
    font["cmap"].tables.append(wide)

    if style == "Bold":
        # Comic Mono Bold leaves these unset, so macOS does not see it as bold.
        font["head"].macStyle |= 1
        font["OS/2"].usWeightClass = 700
    font["post"].formatType = 3.0  # glyph names are dead weight at this size
    rename(font, style, postscript)
    return font


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    icons = TTFont(sys.argv[1])
    if "glyf" not in icons:
        print("Pick a .ttf Nerd Font: .otf outlines do not fit.", file=sys.stderr)
        return 2
    OUT.mkdir(exist_ok=True)
    for style, (source, postscript) in STYLES.items():
        font = merge(BASE / source, icons, style, postscript)
        target = OUT / f"ComicMonoNerdFont-{style}.ttf"
        font.save(target)
        count = sum(is_icon(c) for c in font.getBestCmap())
        print(f"{target.name}: {count} icons, {target.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
