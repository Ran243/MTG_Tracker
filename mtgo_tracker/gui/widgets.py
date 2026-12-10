"""The window's building blocks, in its style: text, rows, cards and tiles,
meters and result badges, switches and boxes to tick, toasts and the busy
bar."""

from PySide6.QtCore import (QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer,
                            Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF,
                           QStandardItem, QStandardItemModel, QTextCharFormat)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QComboBox, QCompleter,
                               QDateEdit, QDateTimeEdit, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QStyle, QStyledItemDelegate, QStyleOptionComboBox,
                               QStyleOptionViewItem, QStylePainter, QVBoxLayout, QWidget)

from .theme import ALIGN, theme
from .wording import nice_date, percent, plural, record_text, tip_text
from .pips import PIPS_ROLE, PipRun, Pips


def clear_layout(layout):
    """Remove and delete everything in a layout."""
    while layout.count():
        widget = layout.takeAt(0).widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()


def quietly(widget, change):
    """Make a change to a control without it sending signals: for showing a
    value that's already been taken in."""
    widget.blockSignals(True)
    try:
        change()
    finally:
        widget.blockSignals(False)
    widget.update()


class Text(QLabel):
    """A label for plain text (names from the logs are never markup), with an
    optional role from the style sheet: "muted", "small", "heading"..."""

    def __init__(self, content="", role=None, wrap=False):
        super().__init__(content)
        self.setTextFormat(Qt.TextFormat.PlainText)
        if role:
            self.setProperty("role", role)
        self.setWordWrap(wrap)


class ElidedLabel(QLabel):
    """A one-line label that shortens its text with an ellipsis instead of growing."""

    def __init__(self, content="", role=None):
        super().__init__(content)
        self.setTextFormat(Qt.TextFormat.PlainText)
        if role:
            self.setProperty("role", role)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        rect = self.contentsRect()
        shown = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, rect.width())
        painter.drawText(rect, self.alignment(), shown)
        painter.end()


class HBox(QWidget):
    """Widgets side by side; None among them is a stretch."""

    def __init__(self, *items, spacing=10):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(spacing)
        for item in items:
            if item is None:
                layout.addStretch(1)
            else:
                layout.addWidget(item)


class ToolRow(QWidget):
    """Tools side by side, None among them a stretch, while there's room for
    all of them (those hidden aside); with less, the one that moves goes to a
    row of its own under the rest."""

    def __init__(self, *items, moves, spacing=12):
        super().__init__()
        self.tools = [item for item in items if item is not None]
        self.moves = moves
        self.place = items.index(moves)  # in the top row, counting stretches
        self.spacing = spacing
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.top = QHBoxLayout()
        self.top.setSpacing(spacing)
        for item in items:
            if item is None:
                self.top.addStretch(1)
            else:
                self.top.addWidget(item)
        self.bottom = QHBoxLayout()  # empty, and so no height, while it's wide
        self.bottom.addStretch(1)
        layout.addLayout(self.top)
        layout.addLayout(self.bottom)
        self.wide = True
        for tool in self.tools:
            tool.installEventFilter(self)  # one shown or hidden changes the room needed

    def width_for(self, tools):
        """The least width these tools fit in side by side, those hidden aside."""
        shown = [tool for tool in tools if not tool.isHidden()]
        return (sum(max(tool.minimumWidth(), tool.minimumSizeHint().width()) for tool in shown)
                + self.spacing * max(len(shown) - 1, 0))

    def minimumSizeHint(self):  # as narrow as it goes with the one that moves under the rest
        rest = [tool for tool in self.tools if tool is not self.moves]
        return QSize(max(self.width_for(rest), self.width_for([self.moves])),
                     super().minimumSizeHint().height())

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.arrange(self.width())
        return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange(event.size().width())

    def arrange(self, width):
        wide = width >= self.width_for(self.tools)
        if wide == self.wide:
            return
        self.wide = wide
        if wide:
            self.bottom.removeWidget(self.moves)
            self.top.insertWidget(self.place, self.moves)
        else:
            self.top.removeWidget(self.moves)
            self.bottom.insertWidget(0, self.moves)
        self.updateGeometry()


class WrapRow(QWidget):
    """Cards side by side while there's room for all of them; with less, the
    first has a row of its own, over the rest side by side."""

    def __init__(self, first, rest, spacing=16):
        super().__init__()
        self.cards = [first] + list(rest)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(spacing)
        self.wide = None  # whether they're side by side
        self.arrange(True)

    def width_for(self, cards):
        """The least width these cards fit in side by side."""
        return (sum(card.minimumSizeHint().width() for card in cards)
                + self.grid.horizontalSpacing() * (len(cards) - 1))

    def minimumSizeHint(self):  # as narrow as it can go with the first on a row of its own
        return QSize(max(self.width_for(self.cards[:1]), self.width_for(self.cards[1:])),
                     super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange(event.size().width() >= self.width_for(self.cards))

    def arrange(self, wide):
        if wide == self.wide:
            return
        self.wide = wide
        for card in self.cards:
            self.grid.removeWidget(card)
        first, rest = self.cards[0], self.cards[1:]
        if wide:
            for i, card in enumerate(self.cards):
                self.grid.addWidget(card, 0, i)
        else:
            self.grid.addWidget(first, 0, 0, 1, len(rest))
            for i, card in enumerate(rest):
                self.grid.addWidget(card, 1, i)
        for i in range(len(self.cards)):
            self.grid.setColumnStretch(i, 1 if wide or i < len(rest) else 0)
        self.updateGeometry()


class ScrollPane(QScrollArea):
    """A see-through, frameless scroll area that scrolls up and down only.
    Its contents go in .body."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Clear")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body.setObjectName("ScrollBody")
        self.setWidget(self.body)


class FittedPane(ScrollPane):
    """A ScrollPane never narrower than its contents need, nor than least:
    it doesn't scroll sideways, so what didn't fit would be cut off at its
    right edge."""

    least = 0  # till __init__ sets it: the scroll area hears from its body from setWidget on

    def __init__(self, least):
        super().__init__()
        self.least = least
        self.setMinimumWidth(least)
        self.body.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.body and event.type() == QEvent.Type.LayoutRequest:  # it changed
            self.fit_width()
        return super().eventFilter(watched, event)

    def fit_width(self):
        """As wide as the contents need, with room for the scroll bar beside them."""
        need = self.body.minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width()
        self.setMinimumWidth(max(self.least, need))


class Card(QFrame):
    """A rounded panel. Its contents go in .body, under an optional title and note."""

    TITLE_HEIGHT = 26  # every title row has room for Segments, so cards side by side line up

    def __init__(self, title=None, note=None, margins=(20, 16, 20, 18)):
        super().__init__()
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(12)
        self.title = self.note = None
        if title is not None:
            self.body.addLayout(self.heading(title, note))

    def heading(self, title, note, beside=None, elide=False):
        """The title, with a widget beside it if any, over the note. elide: a
        title too long for its room is shortened (a name in it, say)."""
        head = QGridLayout()
        head.setHorizontalSpacing(12)
        head.setVerticalSpacing(2)
        head.setColumnStretch(0, 1)
        self.title = (ElidedLabel if elide else Text)(title, "heading")
        self.title.setMinimumHeight(self.TITLE_HEIGHT)
        head.addWidget(self.title, 0, 0)
        if beside is not None:
            head.addWidget(beside, 0, 1, Qt.AlignmentFlag.AlignVCenter)
        if note is not None:
            self.note = Text(note, "muted", wrap=True)
            head.addWidget(self.note, 1, 0, 1, 2)
        return head


class Segments(QFrame):
    """A row of choices of which one is on, like tabs. changed sends its index."""

    changed = Signal(int)

    def __init__(self, labels):
        super().__init__()
        self.setObjectName("Segments")
        self.setFixedHeight(Card.TITLE_HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        bold = QFontMetrics(theme.font(9, QFont.Weight.DemiBold))  # what a chosen one wears
        for i, text in enumerate(labels):
            button = Button(text, "segment")
            button.setCheckable(True)
            button.setMinimumWidth(bold.horizontalAdvance(text) + 26)  # its padding and border
            self.group.addButton(button, i)
            row.addWidget(button)
        self.group.idClicked.connect(self.changed.emit)
        self.set_index(0)

    def index(self):
        """The one on, or -1 for none."""
        return self.group.checkedId()

    def set_index(self, i):
        button = self.group.button(i)
        if button is not None:
            button.setChecked(True)

    def clear(self):
        """Have none of them on."""
        self.group.setExclusive(False)
        for button in self.group.buttons():
            button.setChecked(False)
        self.group.setExclusive(True)


class SwitchCard(Card):
    """A card that shows one of several views, picked by Segments beside its
    title; each view has a note of its own."""

    switched = Signal(int)

    def __init__(self, title, views):
        """views: (segment label, widget, note) for each view."""
        super().__init__()
        self.notes = [note for _, _, note in views]
        self.segments = Segments([label for label, _, _ in views])
        self.body.addLayout(self.heading(title, self.notes[0], self.segments))
        self.stack = QStackedWidget()
        for _, widget, _ in views:
            self.stack.addWidget(widget)
        self.body.addWidget(self.stack)
        self.body.addStretch(1)
        self.segments.changed.connect(self.show_view)

    def show_view(self, i):
        self.segments.set_index(i)
        self.stack.setCurrentIndex(i)
        self.note.setText(self.notes[i])
        self.switched.emit(i)

    def view(self):
        return self.stack.currentIndex()


class StatTile(Card):
    """A label, a big number, a line of detail and an optional change."""

    def __init__(self, caption, hero=False):
        super().__init__(margins=(20, 16, 20, 16))
        self.body.setSpacing(2)
        self.caption = Text(caption, "muted")
        self.value = ElidedLabel("–")
        self.value.setFont(theme.font(36 if hero else 24, QFont.Weight.DemiBold, "display"))
        self.detail = ElidedLabel("", "muted")
        self.delta = Text("", "muted", wrap=True)
        self.delta.setTextFormat(Qt.TextFormat.RichText)
        for widget in (self.caption, self.value, self.detail, self.delta):
            self.body.addWidget(widget)
        self.body.addStretch(1)

    def set(self, value, detail="", delta=""):
        self.value.setText(value)
        self.detail.setText(detail)
        self.detail.setToolTip(tip_text(detail))
        self.delta.setText(delta)
        self.delta.setVisible(bool(delta))


class MiniStat(QWidget):
    """A figure with its caption and a line of detail under it."""

    def __init__(self, caption):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.value = Text("–")
        self.value.setFont(theme.font(22, QFont.Weight.DemiBold, "display"))
        self.detail = Text("", "muted")
        box.addWidget(self.value)
        box.addWidget(Text(caption, "muted"))
        box.addWidget(self.detail)

    def set(self, value, detail=""):
        self.value.setText(value)
        self.detail.setText(detail)


class Meter(QWidget):
    """A win rate as a bar: the fill on a track of the same blue, ticked at 50%."""

    def __init__(self, value, thickness=8):
        super().__init__()
        self.value, self.thickness = value, thickness
        self.setFixedHeight(thickness + 8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        painter = QPainter(self)
        self.paint(painter, QRectF(self.rect()), self.value, self.thickness)
        painter.end()

    @staticmethod
    def paint(painter, rect, value, thickness=8.0):
        """Draw a meter across rect (also what table cells use)."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = rect.center().y() - thickness / 2
        bar = QRectF(rect.left(), top, rect.width(), thickness)
        radius = thickness / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme["track"])
        painter.drawRoundedRect(bar, radius, radius)
        if value:
            painter.setBrush(theme["accent"])
            painter.drawRoundedRect(QRectF(bar.left(), top, max(thickness, bar.width() * min(value, 1.0)),
                                           thickness), radius, radius)
        x = round(bar.center().x()) + 0.5  # where wins and losses break even
        painter.setPen(QPen(theme["ink2"], 1))
        painter.drawLine(QPointF(x, top - 3), QPointF(x, top - 1))
        painter.drawLine(QPointF(x, top + thickness + 1), QPointF(x, top + thickness + 3))
        painter.restore()


class Badge(QWidget):
    """A result as a filled shape with its letter on it, so colour is never alone."""

    COLORS = {"W": ("good", "on_fill"), "L": ("bad", "on_fill")}

    def __init__(self, letter, width=30, height=22, radius=11):
        super().__init__()
        self.letter, self.radius = letter, radius
        self.setFixedSize(width, height)

    def paintEvent(self, event):
        painter = QPainter(self)
        self.paint(painter, QRectF(self.rect()), self.letter, self.radius)
        painter.end()

    @classmethod
    def paint(cls, painter, box, letter, radius):
        """Draw a badge in box (also what table cells and form strips use)."""
        fill, ink = cls.COLORS.get(letter, ("neutral", "on_neutral"))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme[fill])
        painter.drawRoundedRect(box, radius, radius)
        painter.setPen(theme[ink])
        painter.setFont(theme.font(max(7.5, box.height() * 0.42), QFont.Weight.Bold))
        painter.drawText(box, ALIGN["center"], letter or "?")
        painter.restore()


class FormStrip(QWidget):
    """Recent results as a row of lettered squares, oldest first."""

    def __init__(self, size=20, gap=5):
        super().__init__()
        self.letters, self.size, self.gap = "", size, gap
        self.setFixedHeight(size)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_matches(self, matches):
        self.letters = "".join(m.result_letter for m in matches)
        self.setToolTip(tip_text("\n".join(
            f"{nice_date(m.when) or m.date}: {m.outcome_text.lower()} vs {m.opponent_text}"
            for m in matches)))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        for i, letter in enumerate(self.letters):
            x = i * (self.size + self.gap)
            if x + self.size > self.width():
                break
            Badge.paint(painter, QRectF(x, 0, self.size, self.size), letter, 5)
        painter.end()


class MeterRow:
    """One row of a MeterList: a name, a note, a win rate with its figure, and
    a tooltip that says it in words; for a deck, its colors (shown as pips
    before its name)."""

    def __init__(self, name, record, noun, note=None, colors=None):
        self.name = name
        self.colors = colors
        self.value = record.rate
        if self.value is None:
            self.note, self.figure = note or "–", "–"
            self.tip = f"{name}: no results yet"
        else:
            self.note, self.figure = note or record_text(record), percent(self.value)
            self.tip = (f"{name}: won {record.wins} of {plural(record.total, noun)} "
                        f"({percent(self.value)})")


class MeterList(QWidget):
    """Rows of a name, a note and a figure over a bar, all the bars lined up
    (and decks' colors before their names, lined up too)."""

    PIP_SIZE = 13.0

    def __init__(self, empty):
        super().__init__()
        self.empty = empty
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(0)
        self.grid.setColumnStretch(0, 1)

    def set_rows(self, rows, empty=None):
        clear_layout(self.grid)
        for r in range(self.grid.rowCount()):
            self.grid.setRowMinimumHeight(r, 0)
        if not rows:
            self.grid.addWidget(Text(empty or self.empty, "muted", wrap=True), 0, 0, 1, 3)
            return
        slots = max((len(row.colors) for row in rows if row.colors), default=0)
        for i, row in enumerate(rows):
            top = 3 * i
            name, note, figure = ElidedLabel(row.name), Text(row.note, "muted"), Text(row.figure)
            figure.setFont(theme.font(10, QFont.Weight.DemiBold))
            figure.setAlignment(ALIGN["right"])
            meter = Meter(row.value, 6)
            for widget in (name, note, figure, meter):
                widget.setToolTip(tip_text(row.tip))
            if slots:
                pips = Pips(self.PIP_SIZE, slots)
                pips.set_colors(row.colors or "")
                name = HBox(pips, name, spacing=8)
            self.grid.addWidget(name, top, 0)
            self.grid.addWidget(note, top, 1)
            self.grid.addWidget(figure, top, 2)
            self.grid.addWidget(meter, top + 1, 0, 1, 3)
            self.grid.setRowMinimumHeight(top + 2, 9)


class RateCell(QWidget):
    """One win rate in a GameGrid: the share, bold, the record beside it,
    and a thin bar under them."""

    def __init__(self, record, tip):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        figure = Text(percent(record.rate))
        figure.setFont(theme.font(10, QFont.Weight.DemiBold))
        note = Text(record_text(record) if record.total else "", "muted")
        box.addWidget(HBox(figure, note, None, spacing=6))
        box.addWidget(Meter(record.rate, 4))
        self.setToolTip(tip_text(tip))


class RateGrid(QWidget):
    """Win rates in a grid: a row for each of some games (a name, and a note
    under it), a column for each way of splitting them (columns, their
    titles). rows: (name, note, a record per column). A cell's tooltip names
    its row and, after that, its column's words (" on the play"); the row
    named total is in bold."""

    def __init__(self, columns, empty, words, total=""):
        super().__init__()
        self.columns, self.words, self.total = tuple(columns), tuple(words), total
        self.empty = empty
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(10)

    def set_rows(self, rows):
        clear_layout(self.grid)
        if not any(record.total for row in rows for record in row[2:]):
            self.grid.addWidget(Text(self.empty, "muted", wrap=True), 0, 0, 1,
                                len(self.columns) + 1)
            return
        for c, title in enumerate(self.columns, 1):
            self.grid.addWidget(Text(title, "muted"), 0, c)
            self.grid.setColumnStretch(c, 1)
        for r, (name, note, *records) in enumerate(rows, 1):
            label = Text(name)
            label.setFont(theme.font(10, QFont.Weight.DemiBold if name == self.total else
                                     QFont.Weight.Normal))
            names = QWidget()
            stack = QVBoxLayout(names)
            stack.setContentsMargins(0, 0, 0, 0)
            stack.setSpacing(0)
            stack.addWidget(label)
            if note:
                stack.addWidget(Text(note, "muted"))
            self.grid.addWidget(names, r, 0)
            for c, (record, how) in enumerate(zip(records, self.words), 1):
                what = f"{name}{how}"
                tip = (f"{what}: won {record.wins} of {plural(record.total, 'game')} "
                       f"({percent(record.rate)})" if record.total else f"{what}: no games")
                self.grid.addWidget(RateCell(record, tip), r, c)


class GameGrid(RateGrid):
    """Win rates by game and by whether you were on the play: a row for each
    of game 1, 2 and 3 and one for every game, a column for all of them, on
    the play and on the draw. rows: (game, note, record, on the play, on the
    draw), as MatchSet.by_game gives them."""

    COLUMNS = ("All", "On the play", "On the draw")

    def __init__(self, empty):
        super().__init__(self.COLUMNS, empty, ("", " on the play", " on the draw"), "All games")


class Situations(QWidget):
    """Game win rates by situation: a GameGrid of games 1 to 3 on the play
    and the draw, then how you did after keeping 7 or mulliganing."""

    def __init__(self, empty):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(14)
        self.games = GameGrid(empty)
        self.hands = MeterList(empty)
        box.addWidget(self.games)
        box.addWidget(self.hands)

    def set_rows(self, by_game, hands):
        """by_game as GameGrid has them; hands: (situation, record) pairs."""
        self.games.set_rows(by_game)
        known = any(row[2].total for row in by_game)
        self.hands.setVisible(known)
        self.hands.set_rows([MeterRow(name, record, "game") for name, record in hands])


class Toggle(QAbstractButton):
    """An on/off switch (faded while it can't be switched)."""

    def __init__(self, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(44, 26)

    def sizeHint(self):
        return QSize(44, 26)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.EnabledChange:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled()
                           else Qt.CursorShape.ArrowCursor)
        super().changeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        outline = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        track = outline.adjusted(2, 2, -2, -2)
        if self.hasFocus():
            painter.setPen(QPen(theme["accent"], 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(outline, outline.height() / 2, outline.height() / 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme["accent"] if self.isChecked() else theme["axis"])
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        knob = track.height() - 6
        x = track.right() - 3 - knob if self.isChecked() else track.left() + 3
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(x, track.top() + 3, knob, knob))
        painter.end()


class CheckBox(QAbstractButton):
    """A box to tick, with its text beside it if it has any, else in the
    middle of its width. Faded while it can't be ticked."""

    BOX = 18

    def __init__(self, text="", checked=False):
        super().__init__()
        self.setText(text)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # Space ticks it
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # its box darkens under the pointer

    def sizeHint(self):
        text = self.text()
        width = self.BOX + 6 + (8 + self.fontMetrics().horizontalAdvance(text) if text else 0)
        return QSize(width, max(self.BOX + 6, self.fontMetrics().height() + 4))

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, pos):  # all of it, text and room around the box too
        return self.rect().contains(pos)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.EnabledChange:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled()
                           else Qt.CursorShape.ArrowCursor)
        super().changeEvent(event)

    def box(self):
        """Where its box is drawn."""
        size = self.BOX
        left = 3 if self.text() else (self.width() - size) / 2
        return QRectF(left, (self.height() - size) / 2, size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        box = self.box()
        hovered = self.underMouse() and self.isEnabled()
        if self.hasFocus():
            painter.setPen(QPen(theme["accent"], 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(-2.5, -2.5, 2.5, 2.5), 7, 7)
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme["accent2"] if hovered else theme["accent"])
            painter.drawRoundedRect(box, 5, 5)
            tick = QPen(theme["on_fill"], 2.0)
            tick.setCapStyle(Qt.PenCapStyle.RoundCap)
            tick.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(tick)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            x, y = box.left(), box.top()
            painter.drawPolyline(QPolygonF([QPointF(x + 4.6, y + 9.4), QPointF(x + 7.6, y + 12.4),
                                            QPointF(x + 13.4, y + 6.2)]))
        else:
            painter.setPen(QPen(theme["ink"] if hovered else theme["ink2"], 1.5))
            painter.setBrush(theme["field"])
            painter.drawRoundedRect(box.adjusted(0.75, 0.75, -0.75, -0.75), 5, 5)
        if self.text():
            painter.setPen(theme["ink"])
            left = box.right() + 8
            painter.drawText(QRectF(left, 0, self.width() - left, self.height()),
                             ALIGN["left"], self.text())
        painter.end()


def drop_spot(box, size, room, gap):
    """Where a list of size drops down from a box (both on the screen): under
    it, or over it if the room has space for it there only, or on the side
    with more space if neither has enough; kept within the room. Returns the
    place and whether it's under."""
    below = box.bottom() + 1 + gap
    space_under = room.bottom() + 1 - below
    space_over = box.top() - gap - room.top()
    if size.height() <= space_under:
        under = True
    elif size.height() <= space_over:
        under = False
    else:
        under = space_under >= space_over
    y = below if under else max(room.top(), box.top() - gap - size.height())
    x = max(room.left(), min(box.left(), room.right() + 1 - size.width()))
    return QRect(QPoint(x, y), size), under


class AskPopup(QFrame):
    """A question that drops down from a box (its anchor), with a button for
    each answer. A click on one, Enter on the one with the keyboard (the
    current answer's to start, else the first's; Left, Right and Tab move
    it) or an answer's letter sends answered with its value and closes it;
    Escape or a click elsewhere closes it unanswered. closed says it closed,
    either way."""

    answered = Signal(object)
    closed = Signal()
    GAP = 4  # between the box and it
    BUTTON_WIDTH = 92

    def __init__(self, anchor, question, answers, current=None):
        """answers: (text, value, letter) each."""
        # not a combo box's own: style sheets pass over a frame there, taking it for its list
        owner = anchor.parentWidget() if isinstance(anchor, QComboBox) else anchor
        super().__init__(owner, Qt.WindowType.Popup)
        self.setObjectName("AskPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.anchor = anchor
        self.question = Text(question)
        self.question.setFont(theme.font(10, QFont.Weight.DemiBold))
        self.buttons, self.values, self.letters = [], [], {}
        for label, value, letter in answers:
            button = Button(label)
            button.setToolTip(f"{label} ({letter.upper()})")
            button.setMinimumWidth(self.BUTTON_WIDTH)
            button.clicked.connect(lambda _=False, value=value: self.answer(value))
            self.buttons.append(button)
            self.values.append(value)
            self.letters[letter.upper()] = value
        self.start = (self.buttons[self.values.index(current)] if current in self.values
                      else self.buttons[0])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(self.question)
        layout.addWidget(HBox(*self.buttons, spacing=8))

    def open_at(self):
        """Show it under its anchor (over it, if the screen has no room
        under), the keyboard on the current answer's button."""
        anchor = self.anchor
        room = (anchor.screen() or QApplication.primaryScreen()).availableGeometry()
        box = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())
        spot, _ = drop_spot(box, self.sizeHint(), room, self.GAP)
        self.setGeometry(spot)
        self.show()
        self.start.setFocus(Qt.FocusReason.PopupFocusReason)

    def answer(self, value):
        self.answered.emit(value)
        self.close()

    def keyPressEvent(self, event):
        key = event.key()
        letter = event.text().upper()
        held = event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                    | Qt.KeyboardModifier.AltModifier
                                    | Qt.KeyboardModifier.MetaModifier)
        focused = self.focusWidget()
        if letter in self.letters and not held:
            self.answer(self.letters[letter])
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and focused in self.buttons:
            focused.click()
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and focused in self.buttons:
            step = 1 if key == Qt.Key.Key_Right else -1
            at = max(0, min(len(self.buttons) - 1, self.buttons.index(focused) + step))
            self.buttons[at].setFocus(Qt.FocusReason.TabFocusReason)
        elif key == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)


class BusyBar(QWidget):
    """A thin bar along the top edge that slides while an update runs."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(3)
        self.phase = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.step)

    @property
    def running(self):
        return self.timer.isActive()

    def start(self):
        self.phase = 0.0
        self.timer.start()

    def stop(self):
        self.timer.stop()
        self.update()

    def step(self):
        self.phase = (self.phase + 0.012) % 1.35
        self.update()

    def paintEvent(self, event):
        if not self.timer.isActive():
            return
        painter = QPainter(self)
        painter.fillRect(QRectF((self.phase - 0.35) * self.width(), 0, self.width() * 0.35,
                                self.height()), theme["accent"])
        painter.end()


class Toast(QLabel):
    """A short note that floats at the bottom of its parent for a few seconds."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.hide()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def show_message(self, content, ms=4000):
        self.setText(content)
        self.adjustSize()
        self.place()
        self.raise_()
        self.show()
        self.timer.start(ms)

    def place(self):
        parent = self.parentWidget()
        self.move((parent.width() - self.width()) // 2, parent.height() - self.height() - 28)


class Button(QPushButton):
    """A push button that the keyboard can focus but a click doesn't, so its
    focus ring shows only when you tab to it. kind picks a style: "primary",
    "nav", "segment", "link" (accent-coloured text, without a box) or "icon"
    (an icon alone, boxed only when the pointer is over it)."""

    def __init__(self, content="", kind=None):
        super().__init__(content)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if kind:
            self.setProperty("kind", kind)

    def set_kind(self, kind):
        """Change the style, and have it take effect now."""
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)


class ChevronMixin:
    """Draws a drop-down arrow over the right edge of a combo box or date field
    (the style sheet hides Qt's own, which ignores the theme)."""

    def paint_chevron(self):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(theme.chevron_pen(self.isEnabled()))
        x, y = self.width() - 17.5, self.height() / 2
        painter.drawPolyline(QPolygonF([QPointF(x - 4, y - 2), QPointF(x, y + 2),
                                        QPointF(x + 4, y - 2)]))
        painter.end()


class ListDelegate(QStyledItemDelegate):
    """Draws a drop-down's items in the window's style, an item's colors (its
    PIPS_ROLE: a deck's, say) as pips at its right, and its separators as a
    thin rule rather than an empty row."""

    SEPARATOR_HEIGHT = 9
    PIP_SIZE = 13.0
    INSET = 10  # the items' padding, in the style sheet
    PIP_GAP = 14  # between an item's text and its pips

    @staticmethod
    def is_separator(index):
        return index.data(Qt.ItemDataRole.AccessibleDescriptionRole) == "separator"

    def sizeHint(self, option, index):
        if self.is_separator(index):
            return QSize(option.rect.width(), self.SEPARATOR_HEIGHT)
        size = super().sizeHint(option, index)
        colors = index.data(PIPS_ROLE)
        if colors:
            size.setWidth(size.width() + round(PipRun.of_colors(colors, self.PIP_SIZE).width())
                          + self.PIP_GAP)
        return size

    def paint(self, painter, option, index):
        if not self.is_separator(index):
            colors = index.data(PIPS_ROLE)
            if not colors:
                super().paint(painter, option, index)
                return
            run = PipRun.of_colors(colors, self.PIP_SIZE)
            item = QStyleOptionViewItem(option)
            self.initStyleOption(item, index)
            room = item.rect.width() - 2 * self.INSET - run.width() - self.PIP_GAP
            item.text = item.fontMetrics.elidedText(item.text, Qt.TextElideMode.ElideRight,
                                                    max(0, int(room)))
            style = item.widget.style() if item.widget is not None else QApplication.style()
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, item.widget)
            run.paint(painter, item.rect.right() + 1 - self.INSET - run.width(),
                      item.rect.center().y() + 0.5 - run.height / 2)
            return
        y = option.rect.center().y() + 0.5
        painter.save()
        painter.setPen(QPen(theme["border"], 1))
        painter.drawLine(QPointF(option.rect.left() + 8, y), QPointF(option.rect.right() - 8, y))
        painter.restore()


class Combo(ChevronMixin, QComboBox):
    """A drop-down whose list takes the window's style. items: (text, data).
    An item can have colors (add_item), shown as pips at its right, and at
    the right of the box when it's the one picked (unless colors_in_box is
    off, for a box with the colors beside it)."""

    def __init__(self, items=()):
        super().__init__()
        self.colors_in_box = True
        self.setItemDelegate(ListDelegate(self))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        for content, data in items:
            self.addItem(content, data)

    def add_item(self, content, data, colors=""):
        self.addItem(content, data)
        if colors:
            self.setItemData(self.count() - 1, colors, PIPS_ROLE)

    def pip_room(self):
        """How much wider the box is for the widest item's pips."""
        widest = max((PipRun.of_colors(self.itemData(i, PIPS_ROLE), ListDelegate.PIP_SIZE).width()
                      for i in range(self.count()) if self.itemData(i, PIPS_ROLE)), default=0.0)
        return round(widest) + ListDelegate.PIP_GAP if widest else 0

    def sizeHint(self):
        size = super().sizeHint()
        return QSize(size.width() + self.pip_room(), size.height())

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        return QSize(size.width() + (self.pip_room() if self.colors_in_box else 0), size.height())

    def paintEvent(self, event):
        """The box, its text shortened to fit (Qt's own would cut it off), and
        the picked item's colors."""
        colors = self.currentData(PIPS_ROLE) if self.colors_in_box else ""
        painter = QStylePainter(self)
        box = QStyleOptionComboBox()
        self.initStyleOption(box)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, box)
        field = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, box,
                                            QStyle.SubControl.SC_ComboBoxEditField, self)
        run = PipRun.of_colors(colors, ListDelegate.PIP_SIZE) if colors else None
        room = field.width() - 2 - (run.width() + ListDelegate.PIP_GAP if run else 0)
        box.currentText = self.fontMetrics().elidedText(box.currentText, Qt.TextElideMode.ElideRight,
                                                        max(0, int(room)))
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, box)
        if run:
            run.paint(painter, field.right() + 1 - run.width(),
                      field.center().y() + 0.5 - run.height / 2)
        painter.end()
        self.paint_chevron()


def name_completer(line):
    """A model of names and a completer offering those that have what's
    typed in the line (anywhere in them, case ignored), each with its colors,
    in the window's style."""
    model = QStandardItemModel(line)
    completer = QCompleter(model, line)
    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    completer.setFilterMode(Qt.MatchFlag.MatchContains)
    completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
    completer.setMaxVisibleItems(12)
    popup = completer.popup()
    popup.setObjectName("SearchList")
    popup.setItemDelegate(ListDelegate(popup))
    line.setCompleter(completer)
    return model, completer


def fill_names(model, names, colors=None):
    """Put names in a name_completer's model (colors, if given: a name -> its colors)."""
    model.clear()
    for name in names:
        item = QStandardItem(name)
        found = colors(name) if colors else ""
        if found:
            item.setData(found, PIPS_ROLE)
        model.appendRow(item)


class FilterBox(QLineEdit):
    """A line to narrow a list down by typing part of a name: changed sends
    the text once typing pauses. Escape empties it."""

    changed = Signal(str)
    PAUSE = 120  # ms after the last key

    def __init__(self, placeholder, width=200):
        super().__init__()
        self.setObjectName("Search")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setFixedWidth(width)
        self.search_action = self.addAction(theme.icon("search", "ink2"),
                                            QLineEdit.ActionPosition.LeadingPosition)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(self.PAUSE)
        self.timer.timeout.connect(lambda: self.changed.emit(self.text()))
        self.textChanged.connect(lambda _: self.timer.start())

    def restyle(self):
        self.search_action.setIcon(theme.icon("search", "ink2"))
        self.setClearButtonEnabled(False)  # its clear button keeps the icon it had
        self.setClearButtonEnabled(True)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.text():
            self.clear()
            event.accept()
            return
        super().keyPressEvent(event)


class SearchBox(QLineEdit):
    """A line to find a name in by typing part of it: the names that have it
    drop down under it, each with its colors, and picking one (or Enter, for
    the first) sends chosen(name) and empties the line."""

    chosen = Signal(str)

    def __init__(self, placeholder, width=190):
        super().__init__()
        self.setObjectName("Search")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setFixedWidth(width)
        self.search_action = self.addAction(theme.icon("search", "ink2"),
                                            QLineEdit.ActionPosition.LeadingPosition)
        self.model, self.completer = name_completer(self)
        self.completer.activated[str].connect(self.take)
        self.returnPressed.connect(self.take_first)

    def restyle(self):
        self.search_action.setIcon(theme.icon("search", "ink2"))

    def set_names(self, names, colors=None):
        """The names to find (colors, if given: a name -> its colors)."""
        fill_names(self.model, names, colors.get if colors else None)

    def names(self):
        return [self.model.item(i).text() for i in range(self.model.rowCount())]

    def matches(self, text=None):
        """The names that have the text typed (or this text), case ignored."""
        words = (self.text() if text is None else text).casefold().strip()
        return [name for name in self.names() if words and words in name.casefold()]

    def take(self, name):
        if name in self.names():
            self.chosen.emit(name)
            QTimer.singleShot(0, self.clear)  # once the completer has put its text in

    def take_first(self):
        found = self.matches()
        exact = next((name for name in found if name.casefold() == self.text().strip().casefold()),
                     None)
        if exact or found:
            self.take(exact or found[0])


def even_weekends(field):
    """Have a date field's calendar show Saturdays and Sundays like the other
    days, in the theme's colors (Qt paints weekends red)."""
    calendar = field.calendarWidget()
    for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
        calendar.setWeekdayTextFormat(day, QTextCharFormat())  # nothing of its own


class DateEdit(ChevronMixin, QDateEdit):
    """A date field with a calendar that drops down."""

    def __init__(self):
        super().__init__()
        self.setCalendarPopup(True)
        self.setDisplayFormat("yyyy-MM-dd")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        even_weekends(self)

    def paintEvent(self, event):
        super().paintEvent(event)
        self.paint_chevron()


class DateTimeEdit(ChevronMixin, QDateTimeEdit):
    """A date and time field with a calendar that drops down."""

    def __init__(self):
        super().__init__()
        self.setCalendarPopup(True)
        self.setDisplayFormat("yyyy-MM-dd   HH:mm")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        even_weekends(self)

    def paintEvent(self, event):
        super().paintEvent(event)
        self.paint_chevron()


class NameEntry(QLineEdit):
    """A line to type a name in: Enter takes it (returnPressed; nothing else
    hears the key, so it doesn't press a dialog's default button), Escape
    gives up (cancelled)."""

    cancelled = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            super().keyPressEvent(event)
            event.accept()
        else:
            super().keyPressEvent(event)
