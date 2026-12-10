"""The deck stats page's Decklist view (the deck view): a saved deck's cards
by type, each with its mana cost, as pictures or as a list; and the card
picked, large, with the printing it shows, which you can change.

Pictures and printings come from Scryfall (see gui.pictures). A card shows
its newest printing until you pick another; the pick holds for that card in
every deck. Nothing is drawn over a picture: the copies, name and cost go above it.

Beside the page's title, while this view shows, buttons import a deck list
as a deck of yours and export the one shown (see gui.deckforms), and remove a
deck you imported.
"""

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import (QHBoxLayout, QScrollArea, QSplitter, QStackedWidget, QToolTip,
                               QVBoxLayout, QWidget)

from ...scryfall import Printing
from ..pictures import CardPicture, CardPictures, paint_stand_in, shine
from ..pips import PipRun, Pips
from ..theme import ALIGN, theme
from ..widgets import (Button, Card, Combo, HBox, ScrollPane, SearchBox, Segments, Text, Toggle,
                       quietly)
from ..wording import nice_date, plural, tip_text
from .base import NO_RESULTS, DataPage

CREDIT = ("Card pictures and printings from Scryfall. Card pictures © Wizards of the Coast; "
          "this isn't made or endorsed by either.")


class CardGrid(QWidget):
    """A list's cards in groups under headings: as pictures in rows, each
    with its copies, name and mana cost above it, or as a list of the same
    in columns. picked(name) says a card was picked (a click, the arrow
    keys); opened(name) asks for it to be opened (a double-click, Enter)."""

    picked = Signal(str)
    opened = Signal(str)

    PICTURES, LIST = range(2)
    PAD = 18  # around it all
    TILE_MIN, TILE_MAX = 140, 182  # a picture's width
    GAP = 14  # between pictures side by side
    ROW_GAP = 22  # between a row of pictures and the captions of the next
    CAPTION = 28  # the line above a picture, and the room under it
    HEADING = 34
    GROUP_GAP = 16  # after a group
    ROW = 30  # a row of the list
    COLUMN_MIN, COLUMN_GAP = 260, 28  # the list's columns
    PIP_SIZE = 13.0

    def __init__(self, pictures):
        super().__init__()
        self.pictures = pictures
        self.mode = self.PICTURES
        self.groups = []  # [(title, [DeckCard])]
        self.tiles = []  # [(DeckCard, QRectF)]: where each card is, in reading order
        self.headings = []  # [(title, copies, QRectF)]
        self.selected = ""  # the name of the card picked
        self.hover = ""
        self.laid_out_for = None  # the width the tiles are laid out for
        self.scroller = None  # the QScrollArea it's in, to keep the card picked in sight
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

    # What it shows

    def set_groups(self, groups):
        self.groups = [(title, list(cards)) for title, cards in groups]
        self.hover = ""
        self.relayout()

    def set_mode(self, mode):
        if mode != self.mode:
            self.mode = mode
            self.relayout()
            self.keep_in_sight(self.selected)

    def names(self):
        return [card.name for card, _ in self.tiles]

    def select(self, name, tell=True):
        """Pick a card (by name); picked says so, if tell."""
        if name not in self.names():
            name = ""
        changed = name != self.selected
        self.selected = name
        self.update()
        self.keep_in_sight(name)
        if tell and changed:
            self.picked.emit(name)

    # Laying out

    def relayout(self):
        self.laid_out_for = None
        self.lay_out(self.width())
        self.update()

    def lay_out(self, width):
        if width == self.laid_out_for:
            return
        self.laid_out_for = width
        self.tiles, self.headings = [], []
        inner = max(1.0, width - 2.0 * self.PAD)
        if self.mode == self.PICTURES:
            height = self.lay_out_pictures(inner)
        else:
            height = self.lay_out_list(inner)
        self.setMinimumHeight(math.ceil(height + self.PAD))

    def lay_out_pictures(self, width):
        columns = max(1, int((width + self.GAP) // (self.TILE_MIN + self.GAP)))
        tile = min(float(self.TILE_MAX), (width - (columns - 1) * self.GAP) / columns)
        step_y = tile * Printing.RATIO + self.CAPTION + self.ROW_GAP
        y = float(self.PAD) - 6
        for title, cards in self.groups:
            self.headings.append((title, sum(c.copies for c in cards),
                                  QRectF(self.PAD, y, width, self.HEADING)))
            y += self.HEADING
            for i, card in enumerate(cards):
                row, column = divmod(i, columns)
                self.tiles.append((card, QRectF(self.PAD + column * (tile + self.GAP),
                                                y + row * step_y, tile,
                                                tile * Printing.RATIO + self.CAPTION)))
            y += math.ceil(len(cards) / columns) * step_y - self.ROW_GAP + self.GROUP_GAP
        return y

    def lay_out_list(self, width):
        """The groups in columns, in order, each column about as tall as the rest."""
        columns = max(1, min(len(self.groups),
                             int((width + self.COLUMN_GAP) // (self.COLUMN_MIN + self.COLUMN_GAP))))
        column_width = (width - (columns - 1) * self.COLUMN_GAP) / columns
        heights = [self.HEADING + len(cards) * self.ROW + self.GROUP_GAP for _, cards in self.groups]
        target = sum(heights) / columns
        column, y, bottom = 0, float(self.PAD) - 6, 0.0
        for (title, cards), height in zip(self.groups, heights):
            if y > self.PAD and y - self.PAD + height / 2 > target and column < columns - 1:
                column, y = column + 1, float(self.PAD) - 6
            x = self.PAD + column * (column_width + self.COLUMN_GAP)
            self.headings.append((title, sum(c.copies for c in cards),
                                  QRectF(x, y, column_width, self.HEADING)))
            for i, card in enumerate(cards):
                self.tiles.append((card, QRectF(x, y + self.HEADING + i * self.ROW, column_width,
                                                self.ROW)))
            y += height
            bottom = max(bottom, y)
        return bottom

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.lay_out(self.width())

    def keep_in_sight(self, name):
        """Scroll to a card, with room above it for its group's heading."""
        rect = self.rect_of(name)
        if rect is not None and self.scroller is not None:
            centre = rect.center()
            self.scroller.ensureVisible(int(centre.x()), int(centre.y()), int(rect.width() / 2) + 8,
                                        int(rect.height() / 2) + self.HEADING + 8)

    def rect_of(self, name):
        return next((rect for card, rect in self.tiles if card.name == name), None)

    def card_at(self, point):
        return next((card for card, rect in self.tiles if rect.contains(QPointF(point))), None)

    # Painting

    def paintEvent(self, event):
        self.lay_out(self.width())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        shown = QRectF(event.rect())
        for title, copies, rect in self.headings:
            if rect.intersects(shown):
                self.paint_heading(painter, rect, title, copies)
        ratio = self.devicePixelRatioF()
        for card, rect in self.tiles:
            if rect.intersects(shown):
                if self.mode == self.PICTURES:
                    self.paint_tile(painter, card, rect, ratio)
                else:
                    self.paint_row(painter, card, rect)
        if not self.tiles:
            painter.setPen(theme["ink2"])
            painter.drawText(QRectF(self.rect()), ALIGN["center"], "No cards in this list")
        painter.end()

    def paint_heading(self, painter, rect, title, copies):
        bold = theme.font(10.5, QFont.Weight.DemiBold)
        painter.setFont(bold)
        painter.setPen(theme["ink"])
        width = QFontMetricsF(bold).horizontalAdvance(title)
        painter.drawText(rect, ALIGN["left"], title)
        painter.setFont(theme.font(10))
        painter.setPen(theme["ink2"])
        painter.drawText(rect.adjusted(width + 8, 0, 0, 0), ALIGN["left"], str(copies))

    def paint_tile(self, painter, card, rect, ratio):
        picture = QRectF(rect.left(), rect.top() + self.CAPTION, rect.width(),
                         rect.width() * Printing.RATIO)
        printing = self.pictures.shown(card.name)
        pixmap = (self.pictures.pixmap(printing, 0, "normal", picture.width(), ratio)
                  if printing is not None else None)
        if pixmap is not None:
            painter.drawPixmap(picture.topLeft(), pixmap)
            if self.pictures.foiled(card.name):  # it moves while the mouse is over it
                shine().paint(painter, picture, self, card.name == self.hover)
        else:
            paint_stand_in(painter, picture, card.name, self.stand_in_note(card.name, printing))
        radius = picture.width() * CardPictures.CORNER
        if card.name == self.selected:  # a ring around it, clear of the picture
            painter.setPen(QPen(theme["accent"], 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(picture.adjusted(-4, -4, 4, 4), radius + 4, radius + 4)
        elif card.name == self.hover:
            painter.setPen(QPen(theme["axis"], 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(picture.adjusted(-3.5, -3.5, 3.5, 3.5), radius + 3, radius + 3)
        self.paint_line(painter, QRectF(rect.left(), rect.top(), rect.width(), self.CAPTION - 10),
                        card, 9.5)  # clear of the ring around a picture picked

    def paint_row(self, painter, card, rect):
        if card.name == self.selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme["wash"])
            painter.drawRoundedRect(rect.adjusted(-6, 1, 6, -1), 6, 6)
            painter.setBrush(theme["accent"])
            painter.drawRoundedRect(QRectF(rect.left() - 6, rect.top() + 8, 3, rect.height() - 16),
                                    1.5, 1.5)
        elif card.name == self.hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme["hover"])
            painter.drawRoundedRect(rect.adjusted(-6, 1, 6, -1), 6, 6)
        self.paint_line(painter, rect.adjusted(4, 0, 0, 0), card, 10, copies_width=22)

    def paint_line(self, painter, rect, card, size, copies_width=None):
        """Copies, name and mana cost on one line: the name shortened to fit."""
        bold, plain = theme.font(size, QFont.Weight.DemiBold), theme.font(size)
        copies = str(card.copies)
        painter.setFont(bold)
        painter.setPen(theme["ink"])
        width = copies_width or QFontMetricsF(bold).horizontalAdvance(copies)
        painter.drawText(QRectF(rect.left(), rect.top(), width, rect.height()),
                         ALIGN["right" if copies_width else "left"], copies)
        run = PipRun.of_cost(card.cost, self.PIP_SIZE if self.mode == self.PICTURES else 14.0)
        right = rect.right() - (run.width() + 8 if run else 0)
        left = rect.left() + width + (10 if copies_width else 6)
        metrics = QFontMetricsF(plain)
        painter.setFont(plain)
        painter.drawText(QRectF(left, rect.top(), max(0.0, right - left), rect.height()),
                         ALIGN["left"], metrics.elidedText(card.name, Qt.TextElideMode.ElideRight,
                                                           max(0.0, right - left)))
        if run:
            run.paint(painter, rect.right() - run.width(), rect.center().y() - run.height / 2 + 0.5)

    def stand_in_note(self, name, printing):
        if printing is not None:
            trouble = self.pictures.picture_trouble(printing)
            return "Couldn't get its picture" if trouble else ""
        state = self.pictures.state(name)
        return {"failed": "Couldn't reach Scryfall", "unknown": "Not on Scryfall"}.get(state, "")

    # Mouse and keys

    def mouseMoveEvent(self, event):
        card = self.card_at(event.position())
        name = card.name if card else ""
        if name != self.hover:
            self.hover = name
            if name:
                shine().hover_started()
            self.setCursor(Qt.CursorShape.PointingHandCursor if card else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, event):
        if self.hover:
            self.hover = ""
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        card = self.card_at(event.position())
        if card is not None and event.button() == Qt.MouseButton.LeftButton:
            self.select(card.name)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        card = self.card_at(event.position())
        if card is not None and event.button() == Qt.MouseButton.LeftButton:
            self.select(card.name)
            self.opened.emit(card.name)

    def keyPressEvent(self, event):
        key = event.key()
        names = self.names()
        if not names:
            super().keyPressEvent(event)
            return
        at = names.index(self.selected) if self.selected in names else -1
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.selected:
            self.opened.emit(self.selected)
        elif key == Qt.Key.Key_Right or (key == Qt.Key.Key_Down and self.mode == self.LIST):
            self.select(names[min(len(names) - 1, at + 1)])
        elif key == Qt.Key.Key_Left or (key == Qt.Key.Key_Up and self.mode == self.LIST):
            self.select(names[max(0, at - 1)])
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.select(self.beside(at, key == Qt.Key.Key_Up) or self.selected or names[0])
        elif key == Qt.Key.Key_Home:
            self.select(names[0])
        elif key == Qt.Key.Key_End:
            self.select(names[-1])
        else:
            super().keyPressEvent(event)

    def beside(self, at, up):
        """The card above (or below) the one at this place: in the nearest row
        that way, the one nearest across."""
        if at < 0:
            return None
        here = self.tiles[at][1]
        rows = [rect.top() for _, rect in self.tiles
                if (rect.top() < here.top() - 1 if up else rect.top() > here.top() + 1)]
        if not rows:
            return None
        row = max(rows) if up else min(rows)
        return min(((card, rect) for card, rect in self.tiles if abs(rect.top() - row) < 1),
                   key=lambda item: abs(item[1].center().x() - here.center().x()))[0].name

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            card = self.card_at(event.position() if hasattr(event, "position") else event.pos())
            if card is None:
                QToolTip.hideText()
                event.ignore()
                return True
            details = " · ".join(part for part in (str(card.cost), card.kind) if part)
            QToolTip.showText(event.globalPos(), tip_text(f"{card.copies} {card.name}"
                                                          + (f"\n{details}" if details else "")),
                              self)
            return True
        return super().event(event)


class CardPanel(QWidget):
    """The card picked, large: its picture, name, mana cost and type, how
    many copies the list has, and the printing it shows. change_requested
    asks to pick another printing of it; foil_requested(name, on) to show it
    in foil or not (when its printing comes in foil); scryfall_requested(url)
    to open its page on Scryfall."""

    change_requested = Signal(str)
    foil_requested = Signal(str, bool)
    scryfall_requested = Signal(str)
    MAX_WIDTH, MIN_WIDTH = 340, 200  # the picture's

    def __init__(self, pictures):
        super().__init__()
        self.pictures = pictures
        self.card = None  # the DeckCard shown
        self.counts = (0, 0)  # its copies in the main deck and the sideboard
        self.face = 0
        self.room = None  # the size it has (its scroll area's), to fit the picture to
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(4)
        self.picture = CardPicture(pictures, "normal")
        self.picture.setMinimumWidth(self.MIN_WIDTH)
        self.limit_picture(self.MAX_WIDTH)
        box.addWidget(self.picture)
        box.addSpacing(12)
        self.name = Text("", wrap=True)
        self.name.setFont(theme.font(15, QFont.Weight.DemiBold, "display"))
        self.name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cost = Pips(17)
        title = QHBoxLayout()
        title.setContentsMargins(0, 0, 0, 0)
        title.setSpacing(12)
        title.addWidget(self.name, 1)
        title.addWidget(self.cost, 0, Qt.AlignmentFlag.AlignTop)
        box.addLayout(title)
        self.kind = Text("", "muted", wrap=True)
        self.copies = Text("", "muted", wrap=True)
        box.addWidget(self.kind)
        box.addWidget(self.copies)
        box.addSpacing(10)
        self.printing_title = Text("Printing", "section")
        self.web = Button("Scryfall", "link")
        self.web.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the arrow after the word
        self.web.setToolTip("Open its page on scryfall.com")
        self.web.clicked.connect(self.open_page)
        box.addWidget(HBox(self.printing_title, None, self.web))
        self.printing = Text("", wrap=True)
        self.details = Text("", "muted", wrap=True)
        self.why = Text("", "muted", wrap=True)
        for widget in (self.printing, self.details, self.why):
            box.addWidget(widget)
        box.addSpacing(12)
        self.change = Button("Change printing…")
        self.change.setToolTip("Pick which printing of it shows, in every deck")
        self.change.clicked.connect(lambda: self.card and self.change_requested.emit(self.card.name))
        self.turn = Button("Turn over")
        self.turn.setToolTip("Show its other face")
        self.turn.clicked.connect(self.turn_over)
        box.addWidget(HBox(self.change, self.turn, None, spacing=8))
        self.foil = Toggle()
        self.foil.setToolTip("Show it in foil, in every deck")
        self.foil.setAccessibleName("Foil")
        self.foil.clicked.connect(
            lambda on: self.card and self.foil_requested.emit(self.card.name, on))
        self.foil_label = Text("Foil")
        self.foil_row = HBox(self.foil, self.foil_label, None, spacing=10)
        box.addSpacing(6)
        box.addWidget(self.foil_row)
        box.addStretch(1)
        self.show_card(None)

    def restyle(self):
        self.turn.setIcon(theme.icon("flip"))
        self.web.setIcon(theme.icon("open", "accent"))

    def show_card(self, card, counts=(0, 0)):
        if card is None or card is not self.card:
            self.face = 0
        self.card, self.counts = card, counts
        self.refresh()

    def printing_shown(self):
        return self.pictures.shown(self.card.name) if self.card is not None else None

    def set_room(self, size):
        """The size it has: the picture shrinks, if it must, for all of it to
        fit in that height (down to MIN_WIDTH, then it scrolls)."""
        self.room = size
        self.fit()

    def fit(self):
        layout = self.layout()
        if self.room is None or self.room.width() <= 0:
            return
        margins = layout.contentsMargins()
        inner = self.room.width() - margins.left() - margins.right()
        picture = self.picture
        rest = (layout.heightForWidth(self.room.width())
                - picture.heightForWidth(min(picture.maximumWidth(), inner)))
        width = int((self.room.height() - rest) / Printing.RATIO)
        width = max(self.MIN_WIDTH, min(self.MAX_WIDTH, width))
        if width != picture.maximumWidth():
            self.limit_picture(width)

    def limit_picture(self, width):
        """Make the picture at most this wide, and as tall as that makes it:
        a layout asks for its height at the whole width, not at its maximum."""
        self.picture.setMaximumSize(width, round(width * Printing.RATIO))

    def refresh(self):
        """Show the card again, as what's known of it now has it."""
        self.fill()
        self.fit()

    def fill(self):
        card = self.card
        details = (self.kind, self.copies, self.printing_title, self.printing, self.details,
                   self.why)
        if card is None:
            self.picture.show_printing(None, name="", note="")
            self.name.setText("Pick a card")
            self.cost.set_cost("")
            for widget in details:
                widget.hide()
            for button in (self.change, self.turn, self.web):
                button.hide()
            self.foil_row.hide()
            return
        for widget in details:
            widget.show()
        self.name.setText(card.name)
        self.cost.set_cost(card.cost)
        self.cost.setVisible(bool(card.cost))
        main, side = self.counts
        self.copies.setText(" · ".join(part for part in (
            f"{main} in the main deck" if main else "", f"{side} in the sideboard" if side else "")
            if part))
        printing = self.printing_shown()
        state = self.pictures.state(card.name)
        if printing is None:
            self.face = 0
            note = {"failed": "Couldn't reach Scryfall", "unknown": "Not on Scryfall"}.get(state, "")
            self.picture.show_printing(None, name=card.name, note=note)
            self.kind.setText(card.kind)
            self.kind.setVisible(bool(card.kind))
            self.printing.setText({"failed": "Scryfall couldn't be reached",
                                   "unknown": "Scryfall doesn't have this card"}.get(
                                       state, "Looking it up on Scryfall…"))
            self.details.setText(self.pictures.failed.get(card.name, "") if state == "failed" else "")
            self.details.setVisible(state == "failed")
            self.why.hide()
            for button in (self.change, self.turn, self.web):
                button.hide()
            self.foil_row.hide()
            return
        self.face = min(self.face, max(0, printing.faces - 1))
        trouble = self.pictures.picture_trouble(printing, self.face)
        foiled = self.pictures.foiled(card.name)
        self.picture.show_printing(printing, self.face, card.name,
                                   "Couldn't get its picture" if trouble else "", foiled)
        # only a printing that comes both in foil and not has a choice to make
        self.foil_row.setVisible(printing.foil and not printing.foil_only)
        if self.foil.isChecked() != foiled:
            quietly(self.foil, lambda: self.foil.setChecked(foiled))
        if self.face:  # its back: that face's name and type; the cost is the front's
            self.name.setText(printing.face_name(self.face))
            self.cost.hide()
        kind = printing.face_type(self.face) or card.kind
        self.kind.setText(kind)
        self.kind.setVisible(bool(kind))
        self.printing.setText(f"{printing.set_name} ({printing.set_code}) · #{printing.number}")
        self.details.setText(" · ".join(
            part for part in [nice_date(printing.released)] + printing.tags()
            + [printing.finish_text()] if part))
        self.details.setVisible(bool(self.details.text()))
        picked = self.pictures.is_picked(card.name)
        why = "You picked this printing" if picked else "Its newest printing"
        self.why.setText(why + (f" · illustrated by {printing.artist}" if printing.artist else ""))
        self.why.show()
        self.change.show()
        self.turn.setVisible(printing.faces > 1)
        self.web.setVisible(bool(printing.uri))

    def turn_over(self):
        printing = self.printing_shown()
        if printing is not None and printing.faces > 1:
            self.face = (self.face + 1) % printing.faces
            self.refresh()

    def open_page(self):
        printing = self.printing_shown()
        if printing is not None and printing.uri:
            self.scryfall_requested.emit(printing.uri)


class DeckViewPage(DataPage):
    """A saved deck's cards, pictured or listed, and the card picked.

    Its own menus pick the deck (those with saved lists, the ones played
    lately first) and, for a deck with several, the saved list; it follows a
    deck picked in the header's menu. It asks the window, by signals, to
    change a card's printing (printing_requested), to try Scryfall again
    (retry_requested), to update the results (update_requested), to open a
    card's Scryfall page (scryfall_requested), to keep its layout
    (mode_chosen), to import a deck list (import_requested), to export the
    one shown (export_requested) and to remove one you imported
    (remove_requested); note_changed says the line under the title did."""

    key, title = "deckview", "Decklist"
    shows_period = False
    shows_deck = False
    printing_requested = Signal(str)
    foil_requested = Signal(str, bool)  # a card's name, whether it shows in foil
    retry_requested = Signal()
    update_requested = Signal()
    scryfall_requested = Signal(str)
    mode_chosen = Signal(str)
    note_changed = Signal()
    import_requested = Signal()
    export_requested = Signal()
    remove_requested = Signal(str)  # the name of the list you imported
    MODES = ("pictures", "list")

    def __init__(self, pictures, mode="pictures"):
        super().__init__()
        self.pictures = pictures
        self.results = None  # the Results whose decks the menus list
        self.deck_list = None  # the DeckList shown
        self.followed = None  # the header's deck when this page last went to it
        self.renames = {}  # a deck's name -> the one you gave it, until the results are read again
        self.expected = ""  # a list you imported, to show once the results have it
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.deck = Combo()
        self.deck.setMinimumContentsLength(20)
        self.deck.setMaxVisibleItems(20)
        self.deck.setToolTip("Which archetype's decks to show")
        self.deck.currentIndexChanged.connect(lambda _: self.deck_picked())
        self.list = Combo()
        self.list.setMinimumContentsLength(18)
        self.list.setToolTip("Which of its decks to show")
        self.list.currentIndexChanged.connect(lambda _: self.list_picked())
        self.mode = Segments(["Pictures", "List"])
        self.mode.setToolTip("Show the cards' pictures, or a list of them")
        self.mode.changed.connect(self.mode_picked)
        self.status = Text("", "muted")
        self.retry = Button("Try again")
        self.retry.clicked.connect(self.retry_requested.emit)
        self.retry.hide()
        self.find = SearchBox("Find an archetype")
        self.find.setToolTip("Type part of an archetype's name to see its decks")
        self.find.chosen.connect(self.show_deck)
        self.bar = HBox(self.find, self.deck, self.list, self.mode, None, self.status, self.retry,
                        spacing=10)
        self.import_button = Button("  Import")
        self.import_button.setToolTip("Import a deck list as a deck of yours: one you play on "
                                      "paper, say")
        self.import_button.clicked.connect(self.import_requested.emit)
        self.export_button = Button("  Export")
        self.export_button.setToolTip("Copy this deck's list, or save it as a file, for MTGO, "
                                      "Arena or a deck site")
        self.export_button.clicked.connect(self.export_requested.emit)
        self.remove_button = Button("  Remove")
        self.remove_button.setToolTip("Remove this deck you imported")
        self.remove_button.clicked.connect(
            lambda: self.deck_list and self.remove_requested.emit(self.deck_list.name))
        self.remove_button.hide()
        self.actions = HBox(self.remove_button, self.import_button, self.export_button, spacing=8)
        layout.addWidget(self.bar)
        self.credit = Text(CREDIT, "small")
        self.credit.setToolTip("Scryfall: scryfall.com, where the pictures and printings come from")

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.empty = Card()
        self.empty_text = Text("", "muted", wrap=True)
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.update_button = Button("Update results", "primary")
        self.update_button.clicked.connect(self.update_requested.emit)
        self.empty.body.addStretch(1)
        self.empty.body.addWidget(self.empty_text)
        self.empty.body.addWidget(HBox(None, self.update_button, None))
        self.empty.body.addStretch(2)
        self.stack.addWidget(self.empty)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(16)
        grid_card = Card(margins=(0, 0, 0, 0))
        self.scroll = QScrollArea()
        self.scroll.setObjectName("Clear")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid = CardGrid(pictures)
        self.grid.scroller = self.scroll
        self.scroll.setWidget(self.grid)
        grid_card.body.addWidget(self.scroll)
        split.addWidget(grid_card)
        panel_card = Card(margins=(0, 0, 0, 0))
        panel_card.setMinimumWidth(320)
        panel_card.setMaximumWidth(460)
        pane = ScrollPane()
        pane.viewport().installEventFilter(self)  # its size, for the panel to fit (eventFilter)
        self.panel_pane = pane
        self.panel = CardPanel(pictures)
        QVBoxLayout(pane.body).setContentsMargins(0, 0, 0, 0)
        pane.body.layout().addWidget(self.panel)
        panel_card.body.addWidget(pane)
        split.addWidget(panel_card)
        split.setStretchFactor(0, 1)
        split.setSizes([900, 384])
        self.stack.addWidget(split)
        self.content = split
        layout.addWidget(self.credit)

        self.grid.picked.connect(self.show_card)
        self.grid.opened.connect(self.printing_requested.emit)
        self.panel.change_requested.connect(self.printing_requested.emit)
        self.panel.foil_requested.connect(self.foil_requested.emit)
        self.panel.scryfall_requested.connect(self.scryfall_requested.emit)
        self.set_mode(mode)

    def restyle(self):
        self.panel.restyle()
        self.find.restyle()
        for button, icon in ((self.import_button, "import"), (self.export_button, "export"),
                             (self.remove_button, "remove")):
            button.setIcon(theme.icon(icon, "ink"))

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.panel_pane.viewport():
            self.panel.set_room(event.size())
        return super().eventFilter(watched, event)

    def set_mode(self, mode):
        index = self.MODES.index(mode) if mode in self.MODES else 0
        self.mode.set_index(index)
        self.grid.set_mode(index)

    def mode_picked(self, index):
        self.grid.set_mode(index)
        self.mode_chosen.emit(self.MODES[index])

    # What it shows

    def note(self):
        """The list's size, its sideboard's, and its archetype and format."""
        deck_list = self.deck_list
        if self.results is None:
            return ""
        if deck_list is None:
            return self.empty_note()
        parts = [plural(deck_list.size, "card")]
        if deck_list.side_size:
            parts.append(f"{deck_list.side_size} in the sideboard")
        parts += [part for part in (deck_list.archetype, deck_list.format) if part]
        if self.results.is_imported(deck_list.name):
            parts.append("imported")
        return " · ".join(parts)

    def empty_note(self):
        if not self.results.has_deck_lists:
            return "Update results to see your deck lists"
        return "No decks found"

    def refresh(self, scope):
        self.scope = scope
        if scope.results is not self.results:
            self.results = scope.results
            self.fill_decks()
        self.follow(scope.deck)

    def fill_decks(self):
        """List the decks with saved lists: those played, the latest played
        first, then the rest by name; and show the one shown before, if it's
        still there, else the one played last."""
        results = self.results
        lists = results.deck_lists
        shown = self.deck_list.deck if self.deck_list is not None else None
        shown = self.renames.get(shown, shown)
        self.renames = {}
        self.deck_list = None
        if not lists:
            self.show_empty()
            return
        played = sorted((name for name in lists.decks() if name in results.last_played),
                        key=lambda name: results.last_played[name], reverse=True)
        rest = sorted((name for name in lists.decks() if name not in results.last_played),
                      key=str.casefold)

        def fill():
            self.deck.clear()
            for name in played:
                self.deck.add_item(name, name, results.deck_colors(name))
            if played and rest:
                self.deck.insertSeparator(self.deck.count())
            for name in rest:
                self.deck.add_item(name, name, results.deck_colors(name))
        quietly(self.deck, fill)
        self.find.set_names(played + rest, {name: results.deck_colors(name)
                                            for name in played + rest})
        self.stack.setCurrentWidget(self.content)
        expected, self.expected = self.expected, ""
        imported = lists.deck_with(expected) if expected else None
        if imported:
            self.show_deck(imported, expected)
        else:
            self.show_deck(shown if shown in lists else (played + rest)[0])

    def show_empty(self):
        has_file = self.results.has_deck_lists
        if has_file:  # an update wrote the file, but found no saved decks
            text = ("No decks were found. The decklist shows the decks MTGO keeps in "
                    "your collection; Update results reads them again.")
        elif self.results:
            text = ("Update results to see your decks' cards here: these results were written "
                    "before deck lists were.")
        else:
            text = NO_RESULTS
        self.empty_text.setText(text)
        self.update_button.setVisible(not has_file)
        quietly(self.deck, self.deck.clear)
        quietly(self.list, self.list.clear)
        for widget in (self.deck, self.list, self.mode, self.status, self.retry, self.credit,
                       self.remove_button):
            widget.hide()
        self.export_button.setEnabled(False)
        self.stack.setCurrentWidget(self.empty)
        self.grid.set_groups([])
        self.panel.show_card(None)
        self.note_changed.emit()

    def expect(self, list_name):
        """Show a list you imported once the results have it (the update that
        counts it is under way)."""
        self.expected = list_name

    def deck_renamed(self, old, new):
        """Go on showing a deck you renamed when the results are read again."""
        self.renames[old] = new
        if self.followed == old:
            self.followed = new

    def follow(self, deck):
        """Show the deck the header's menu picked, when that changes (not on
        every refresh, which would undo a deck picked here)."""
        name = deck.name if deck else None
        if name != self.followed:
            self.followed = name
            if name and self.results is not None and name in self.results.deck_lists:
                self.show_deck(name)

    def show_deck(self, name, list_name="", card=""):
        """Show a deck: the saved list named, else the one you played it with
        last, else its latest saved; with a card of it picked, if given. False
        if it has no lists."""
        if self.results is None:
            return False
        lists = self.results.deck_lists.of(name)
        if not lists:
            return False
        quietly(self.deck, lambda: self.deck.setCurrentIndex(self.deck.findData(name)))
        played = self.results.list_played(name)
        chosen = self.results.deck_lists.current(name, list_name or played)

        def fill():
            self.list.clear()
            for i, deck_list in enumerate(lists):
                saved = (f"{'imported' if self.results.is_imported(deck_list.name) else 'saved'} "
                         f"{nice_date(deck_list.saved)}" if deck_list.saved else "")
                text = "  ·  ".join(part for part in (
                    deck_list.name, saved, "played last" if deck_list.name == played else "")
                    if part)
                self.list.add_item(text, i, deck_list.colors)
            self.list.setCurrentIndex(lists.index(chosen))
        quietly(self.list, fill)
        for widget in (self.deck, self.mode, self.status, self.credit):
            widget.show()
        self.list.setVisible(len(lists) > 1)
        self.show_list(chosen)
        if card:
            self.grid.select(card)
        return True

    def deck_picked(self):
        name = self.deck.currentData()
        if name:
            self.show_deck(name)

    def list_picked(self):
        index = self.list.currentData()
        if self.deck_list is not None and isinstance(index, int):
            lists = self.results.deck_lists.of(self.deck_list.deck)
            if 0 <= index < len(lists):
                self.show_list(lists[index])

    def show_list(self, deck_list):
        picked = self.grid.selected
        new = deck_list is not self.deck_list
        self.deck_list = deck_list
        self.export_button.setEnabled(True)
        self.remove_button.setVisible(self.results.is_imported(deck_list.name))
        self.stack.setCurrentWidget(self.content)
        self.grid.set_groups(deck_list.groups())
        if new:
            self.scroll.verticalScrollBar().setValue(0)
        names = deck_list.names()
        self.pictures.want(names)
        self.grid.select(picked if picked in names else names[0] if names else "", tell=False)
        self.show_card(self.grid.selected)
        self.show_progress()
        self.note_changed.emit()

    def show_card(self, name):
        deck_list = self.deck_list
        card = deck_list.card(name) if deck_list is not None and name else None
        self.panel.show_card(card, deck_list.copies(name) if card is not None else (0, 0))

    # What Scryfall has sent (CardPictures' signals)

    def ask_again(self):
        """Ask for the list's cards again (after what couldn't be had is forgotten)."""
        if self.deck_list is not None:
            self.pictures.want(self.deck_list.names())
        self.grid.update()
        self.panel.refresh()
        self.show_progress()

    def card_changed(self, name):
        if self.deck_list is not None and name in self.deck_list.names():
            self.grid.update()
            if self.panel.card is not None and self.panel.card.name == name:
                self.panel.refresh()

    def picture_ready(self):
        self.grid.update()
        self.panel.picture.update()
        if self.panel.card is not None:
            self.panel.refresh()

    def show_progress(self):
        """Say what's still coming from Scryfall, or what couldn't come."""
        names = self.deck_list.names() if self.deck_list is not None else []
        waiting, failed, error = self.pictures.status(names)
        downloading = self.pictures.downloading()
        if waiting:
            text = f"Getting {plural(waiting, 'card')} from Scryfall…"
        elif downloading:
            text = f"Downloading {plural(downloading, 'picture')} from Scryfall…"
        elif failed:
            text = f"Couldn't get {plural(failed, 'card')} from Scryfall"
        elif self.pictures.problem:
            text = "The printings you pick can't be kept"
        else:
            text = ""
        self.status.setText(text)
        self.status.setToolTip(tip_text(error if failed and error else self.pictures.problem
                                        if self.pictures.problem and not (waiting or downloading)
                                        else ""))
        self.retry.setVisible(bool(failed) and not waiting and not downloading)
