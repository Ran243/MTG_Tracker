"""Mana symbols drawn in the window: a card's cost, and a deck's colors, as
pips: each symbol as cards print it (the sun, the drop, the skull, the
fireball, the tree...), from the SVGs in the symbols folder (see SymbolArt).

They look the same in both modes, like the mana they are; the shapes tell
the colors apart for anyone who can't tell the tints. A symbol there's no
art for is drawn instead: a disc in its color's tint with its letter or
number, split corner to corner for one with two parts ({G/W}, {2/W}), with
a Φ for one that life can pay ({B/P}).
"""

import json
import math
import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..mana import COLORLESS, ManaCost, ManaSymbol, color_words
from .theme import rgba, theme

PIPS_ROLE = int(Qt.ItemDataRole.UserRole) + 20  # a drop-down item's colors (see widgets.Combo)

TINTS = {"W": rgba("#f8f6d8"), "U": rgba("#c1d7e9"), "B": rgba("#bab1ab"), "R": rgba("#e49977"),
         "G": rgba("#a3c095"), COLORLESS: rgba("#cac5c0")}
GLYPH = rgba("#151515")
RING = rgba("#000000", 0.22)  # keeps a pale pip's edge on a white card
SHADOW = rgba("#000000", 0.30)
DIVIDER = rgba("#000000", 0.28)  # between a split symbol's halves


class SymbolArt:
    """The mana symbols as cards print them: Scryfall's SVGs, kept in the
    symbols folder beside this file (its NOTICE.txt says where they're from),
    each read the first time it's drawn. Its symbols.json says which file has
    which symbol."""

    FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "symbols")
    INDEX = "symbols.json"

    def __init__(self, folder=FOLDER):
        self.folder = folder
        self.files = None  # a symbol ("G/W") -> its file's name; read when first wanted
        self.renderers = {}  # a symbol -> its QSvgRenderer, or None when it has no art

    def renderer(self, text):
        """The QSvgRenderer for a symbol, written as inside its braces ("W",
        "G/W", "2/W", "15"), or None when there's no art for it."""
        key = text.upper()
        if key not in self.renderers:
            name = self.index().get(key)
            renderer = QSvgRenderer(os.path.join(self.folder, name)) if name else None
            self.renderers[key] = renderer if renderer is not None and renderer.isValid() else None
        return self.renderers[key]

    def index(self):
        if self.files is None:
            try:
                with open(os.path.join(self.folder, self.INDEX), encoding="utf-8") as fh:
                    found = json.load(fh)
            except (OSError, ValueError):
                found = {}  # then every symbol is drawn instead
            self.files = {str(key).upper(): name for key, name in found.items()
                          if isinstance(name, str) and name.endswith(".svg")
                          and name == os.path.basename(name)} if isinstance(found, dict) else {}
        return self.files


ART = SymbolArt()


def tint(part):
    """A symbol part's tint: its color's, else colorless's (numbers, X, C)."""
    return TINTS.get(part, TINTS[COLORLESS])


def glyph_font(pixels):
    font = QFont(theme.font(9, QFont.Weight.Bold))
    font.setPixelSize(max(5, round(pixels)))
    return font


def paint_symbol(painter, box, symbol, art=ART):
    """One mana symbol (ManaSymbol) in a square box (QRectF), on a shadow: as
    cards print it, or drawn when art has none for it."""
    size = box.width()
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(SHADOW)
    painter.drawEllipse(box.translated(0, max(0.8, size * 0.06)))
    renderer = art.renderer(symbol.text) if art is not None else None
    if renderer is not None:
        painter.setBrush(RING)  # a hairline round it, behind it, for a pale one on white
        painter.drawEllipse(box.adjusted(-0.6, -0.6, 0.6, 0.6))
        renderer.render(painter, box)
    else:
        draw_symbol(painter, box, symbol)
    painter.restore()


def draw_symbol(painter, box, symbol):
    """A symbol there's no art for: a disc in its color's tint with its letter
    or number (split for two parts, with a Φ for Phyrexian mana)."""
    size = box.width()
    parts = [part for part in symbol.parts if part != "P"] if symbol.phyrexian else symbol.parts
    parts = parts or [COLORLESS]
    if len(parts) == 1:
        painter.setBrush(tint(parts[0]))
        painter.drawEllipse(box)
    else:  # split from the top right corner to the bottom left
        disc = QPainterPath()
        disc.addEllipse(box)
        painter.setClipPath(disc)
        painter.setBrush(tint(parts[0]))
        painter.drawPolygon(QPolygonF([box.topLeft(), box.topRight(), box.bottomLeft()]))
        painter.setBrush(tint(parts[1]))
        painter.drawPolygon(QPolygonF([box.topRight(), box.bottomRight(), box.bottomLeft()]))
        painter.setPen(QPen(DIVIDER, max(0.8, size * 0.05)))
        painter.drawLine(box.topRight(), box.bottomLeft())
        painter.setClipping(False)
    painter.setPen(QPen(RING, 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(box.adjusted(0.5, 0.5, -0.5, -0.5))
    centre = box.center()
    if symbol.phyrexian:
        pen = QPen(GLYPH, max(1.1, size * 0.085))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawEllipse(centre, size * 0.2, size * 0.2)
        painter.drawLine(QPointF(centre.x(), centre.y() - size * 0.31),
                         QPointF(centre.x(), centre.y() + size * 0.31))
    elif len(parts) == 1:
        text = parts[0]
        painter.setPen(GLYPH)
        painter.setFont(glyph_font(size * (0.64 if len(text) == 1 else 0.5 if len(text) == 2
                                          else 0.4)))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
    elif size >= 13:  # a letter in each half, where there's room for them
        painter.setPen(GLYPH)
        painter.setFont(glyph_font(size * 0.44))
        half = size * 0.5
        for part, (dx, dy) in zip(parts, ((0.31, 0.33), (0.69, 0.67))):
            painter.drawText(QRectF(box.left() + size * dx - half / 2, box.top() + size * dy - half / 2,
                                    half, half), Qt.AlignmentFlag.AlignCenter, part)


class PipRun:
    """Mana symbols in a row at a size (in pixels), with a break (" // ")
    between a split card's halves: a cost (of_cost) or a deck's colors
    (of_colors). It's false with nothing to show."""

    def __init__(self, items=(), size=14.0):
        self.items = list(items)  # ManaSymbols, and None for a break
        self.size = float(size)

    @classmethod
    def of_cost(cls, cost, size=14.0):
        items = []
        for face in (cost.faces if cost else ()):
            if items:
                items.append(None)
            items.extend(face)
        return cls(items, size)

    @classmethod
    def of_colors(cls, colors, size=14.0):
        return cls([ManaSymbol(c) for c in colors or ""], size)

    def __bool__(self):
        return bool(self.items)

    @property
    def gap(self):
        return gap_of(self.size)

    @property
    def height(self):
        return self.size + max(0.8, self.size * 0.06)  # the shadow under the discs

    def break_font(self):
        font = QFont(theme.font(9))
        font.setPixelSize(max(6, round(self.size * 0.8)))
        return font

    def break_width(self):
        return QFontMetricsF(self.break_font()).horizontalAdvance("//") + 2 * self.gap

    def width(self):
        x, last = 0.0, None
        for item in self.items:
            if item is None:
                x += self.break_width()
            else:
                x += self.size + (self.gap if last is not None else 0.0)
            last = item
        return x

    def paint(self, painter, x, top):
        """Draw it from x, its discs' tops at top; returns where it ends."""
        last = None
        for item in self.items:
            if item is None:
                painter.save()
                painter.setPen(theme["ink2"])
                painter.setFont(self.break_font())
                width = self.break_width()
                painter.drawText(QRectF(x, top - 1, width, self.size), Qt.AlignmentFlag.AlignCenter,
                                 "//")
                painter.restore()
                x += width
            else:
                if last is not None:
                    x += self.gap
                paint_symbol(painter, QRectF(x, top, self.size, self.size), item)
                x += self.size
            last = item
        return x


def gap_of(size):
    return max(1.0, round(size * 0.14))


def slot_width(count, size):
    """How wide count symbols are in a row."""
    return count * size + max(0, count - 1) * gap_of(size)


def colors_tip(colors):
    """A deck's colors in words, for a tooltip: "Blue and red"."""
    words = color_words(colors)
    return words[:1].upper() + words[1:]


class Pips(QWidget):
    """A row of mana symbols: a card's cost (set_cost) or a deck's colors
    (set_colors). With slots, it keeps room for that many symbols, showing
    them at its right, so the names beside a column of them line up."""

    def __init__(self, size=14.0, slots=0):
        super().__init__()
        self.run = PipRun((), size)
        self.slots = slots
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_cost(self, cost):
        cost = cost if isinstance(cost, ManaCost) else ManaCost.parse(cost)
        self.show_run(PipRun.of_cost(cost, self.run.size), str(cost))

    def set_colors(self, colors):
        self.show_run(PipRun.of_colors(colors, self.run.size), colors_tip(colors))

    def show_run(self, run, tip):
        self.run = run
        self.setToolTip(tip)
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        width = max(self.run.width(), slot_width(self.slots, self.run.size))
        return QSize(math.ceil(width), math.ceil(self.run.height))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        if not self.run:
            return
        painter = QPainter(self)
        top = (self.height() - self.run.height) / 2
        self.run.paint(painter, self.width() - self.run.width() if self.slots else 0.0, top)
        painter.end()

