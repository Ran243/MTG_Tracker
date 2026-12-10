"""Picking which of your saved decks count toward an archetype: every deck the
last update found, each with its colors and the archetype it counts toward
now, to tick or untick and search through.

The dialog only picks; the window saves what's picked (Results.set_archetype_decks).
"""

from PySide6.QtCore import QAbstractListModel, QModelIndex, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetricsF, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFrame, QLineEdit, QListView, QStyle,
                               QStyledItemDelegate, QVBoxLayout)

from .pips import PipRun
from .theme import theme
from .widgets import Button, Card, HBox, Text
from .wording import nice_date, plural, tip_text

DECK_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class DeckChoices(QAbstractListModel):
    """The decks to pick from, which of them are ticked, and the ones searched for."""

    ticks_changed = Signal()

    def __init__(self, decks, ticked):
        super().__init__()
        self.decks = list(decks)
        self.ticked = set(ticked)
        self.shown = list(self.decks)

    def show_matching(self, words):
        words = words.casefold().split()
        self.beginResetModel()
        self.shown = [d for d in self.decks if all(w in self.search_text(d) for w in words)]
        self.endResetModel()

    @staticmethod
    def search_text(deck):
        return " ".join((deck.name, deck.deck, deck.archetype, deck.format)).casefold()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.shown)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        deck = self.shown[index.row()]
        if role == DECK_ROLE:
            return deck
        if role == Qt.ItemDataRole.DisplayRole:
            return deck.name
        if role == Qt.ItemDataRole.CheckStateRole:
            return (Qt.CheckState.Checked if deck.name in self.ticked else
                    Qt.CheckState.Unchecked)
        if role == Qt.ItemDataRole.ToolTipRole:
            return tip_text(f"{deck.name} counts toward {deck.deck} now")
        return None

    def flags(self, index):
        return (Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable) if index.isValid() else Qt.ItemFlag.NoItemFlags

    def toggle(self, index):
        if not index.isValid():
            return
        name = self.shown[index.row()].name
        self.ticked ^= {name}
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
        self.ticks_changed.emit()


class DeckChoiceDelegate(QStyledItemDelegate):
    """A deck in the list: a tick box, its colors, its name, and under it the
    archetype it counts toward now, its format, when it was saved and how
    often it was played."""

    HEIGHT = 50
    BOX = 18
    PIP = 14.0

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), self.HEIGHT)

    def paint(self, painter, option, index):
        deck = index.data(DECK_ROLE)
        ticked = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
        rect = QRectF(option.rect).adjusted(2, 1, -2, -1)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.state & QStyle.StateFlag.State_MouseOver or (
                option.state & QStyle.StateFlag.State_HasFocus):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme["hover"])
            painter.drawRoundedRect(rect, 8, 8)
        box = QRectF(rect.left() + 12, rect.center().y() - self.BOX / 2, self.BOX, self.BOX)
        self.paint_box(painter, box, ticked)
        x = box.right() + 14
        run = PipRun.of_colors(deck.colors, self.PIP)
        name_top = rect.top() + 8
        if run:
            run.paint(painter, x, name_top + 1.5)
            x += run.width() + 8
        bold = theme.font(10, QFont.Weight.DemiBold)
        painter.setFont(bold)
        painter.setPen(theme["ink"])
        width = rect.right() - 12 - x
        painter.drawText(QRectF(x, name_top, width, 18),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetricsF(bold).elidedText(deck.name, Qt.TextElideMode.ElideRight,
                                                        width))
        small = theme.font(9)
        painter.setFont(small)
        painter.setPen(theme["ink2"])
        note_x = box.right() + 14
        note_width = rect.right() - 12 - note_x
        painter.drawText(QRectF(note_x, name_top + 19, note_width, 16),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetricsF(small).elidedText(self.dialog.note(deck),
                                                         Qt.TextElideMode.ElideRight, note_width))
        painter.restore()

    @staticmethod
    def paint_box(painter, box, ticked):
        if ticked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme["accent"])
            painter.drawRoundedRect(box, 5, 5)
            tick = QPainterPath(QPointF(box.left() + 4.5, box.center().y() + 0.5))
            tick.lineTo(QPointF(box.left() + 7.8, box.bottom() - 5))
            tick.lineTo(QPointF(box.right() - 4.2, box.top() + 5.2))
            pen = QPen(theme["on_fill"], 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tick)
        else:
            painter.setPen(QPen(theme["axis"], 1.5))
            painter.setBrush(theme["field"])
            painter.drawRoundedRect(box.adjusted(0.75, 0.75, -0.75, -0.75), 5, 5)


class ArchetypeDecksDialog(QDialog):
    """The saved decks to count toward one archetype. decks are DeckLists
    (see Results.saved_decks), played how many matches each was played by
    name. Once it's accepted, chosen is the names of the decks ticked."""

    def __init__(self, parent, archetype, decks, members, played=None, kind=""):
        """kind: the archetype MTGOFormatData gives it, whose decks come next
        after its own."""
        super().__init__(parent)
        self.archetype = archetype
        self.members = list(members)
        self.played = dict(played or {})
        self.chosen = list(self.members)
        mine = set(self.members)
        decks = sorted(decks, key=lambda d: (d.name not in mine,
                                             not (kind and d.archetype == kind)))
        self.setWindowTitle(f"Decks in {archetype}")
        self.setMinimumSize(520, 480)
        self.resize(600, 640)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(12)
        box.addWidget(Text(f"Decks in {archetype}", "title"))
        box.addWidget(Text("Tick the decks that count toward it. A deck you tick leaves the "
                           "archetype it's in; one you untick becomes an archetype of its own.",
                           "muted", wrap=True))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: deck, archetype or format")
        self.search.setClearButtonEnabled(True)
        box.addWidget(self.search)

        self.model = DeckChoices(decks, mine)
        self.view = QListView()
        self.view.setObjectName("Clear")
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setUniformItemSizes(True)
        self.view.setMouseTracking(True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setModel(self.model)
        self.view.setItemDelegate(DeckChoiceDelegate(self))
        self.view.clicked.connect(self.model.toggle)
        space = QShortcut(QKeySequence(Qt.Key.Key_Space), self.view)
        space.setContext(Qt.ShortcutContext.WidgetShortcut)
        space.activated.connect(lambda: self.model.toggle(self.view.currentIndex()))
        self.search.textChanged.connect(self.model.show_matching)
        self.empty = Text("No deck matches the search", "muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.hide()
        list_card = Card(margins=(6, 6, 6, 6))
        list_card.body.addWidget(self.view)
        list_card.body.addWidget(self.empty)
        box.addWidget(list_card, 1)

        self.count = Text("", "muted")
        cancel = Button("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = Button("Save", "primary")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.take)
        box.addWidget(HBox(self.count, None, cancel, self.ok, spacing=10))
        self.model.ticks_changed.connect(self.show_count)
        self.model.modelReset.connect(self.show_count)
        self.show_count()
        self.search.setFocus()

    def note(self, deck):
        """What the list says under a deck's name."""
        where = ("counts toward it" if deck.deck == self.archetype else f"in {deck.deck}")
        played = self.played.get(deck.name, 0)
        parts = [where, deck.archetype if deck.archetype not in (deck.deck, deck.name) else "",
                 deck.format, f"saved {nice_date(deck.saved)}" if deck.saved else "",
                 plural(played, "match") if played else "never played"]
        return " · ".join(part for part in parts if part)

    def ticked(self):
        """The names of the decks ticked, in the list's order."""
        return [d.name for d in self.model.decks if d.name in self.model.ticked]

    def show_count(self):
        ticked = self.ticked()
        joining = sum(1 for name in ticked if name not in self.members)
        leaving = sum(1 for name in self.members if name not in self.model.ticked)
        parts = [plural(len(ticked), "deck") + " ticked"]
        if joining:
            parts.append(f"{joining} joining")
        if leaving:
            parts.append(f"{leaving} leaving")
        self.count.setText(" · ".join(parts))
        self.ok.setEnabled(bool(ticked) and set(ticked) != set(self.members))
        self.ok.setToolTip("" if ticked else "Tick at least one deck")
        nothing = not self.model.shown
        self.view.setVisible(not nothing)
        self.empty.setVisible(nothing)

    def take(self):
        ticked = self.ticked()
        if ticked:
            self.chosen = ticked
            self.accept()
