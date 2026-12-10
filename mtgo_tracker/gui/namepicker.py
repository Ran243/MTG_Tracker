"""A drop-down to pick a name from (their deck's archetype, a saved deck of
yours, a format) that opens on a search: typing finds a name at once, the
best found first, and a name that isn't listed (a new archetype, say) can be
used as typed. One for their deck asks a new archetype's colors, shown
beside its name from then on."""

from PySide6.QtCore import (QAbstractListModel, QModelIndex, QPoint, QRect, QRectF, QSize, Qt,
                            Signal)
from PySide6.QtGui import QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QFrame, QHBoxLayout, QLayout,
                               QLineEdit, QListView, QStackedWidget, QVBoxLayout, QWidget)

from ..mana import COLOR_NAMES, COLORLESS, COLORS, color_order
from .pips import PIPS_ROLE, PipRun
from .theme import theme
from .widgets import Button, Combo, ElidedLabel, HBox, ListDelegate, drop_spot


class Choice:
    """One of a drop-down's choices: the text it shows, the name it picks
    ("" for none), its colors (a deck's, say) and what it's found by (its
    text, and for none the names that stand for it)."""

    __slots__ = ("text", "name", "colors", "keys")

    def __init__(self, text, name, colors="", keys=()):
        self.text, self.name, self.colors = text, name, colors or ""
        self.keys = list(keys) or [text]

    def __repr__(self):
        return f"Choice({self.text!r}, {self.name!r})"


def search_rank(keys, words):
    """How well the words typed (case folded) find a choice called keys: 0
    if one is them exactly, 1 if one starts with them, 2 if a word of one
    does, 3 if one merely has every word somewhere; None if none has them
    all."""
    whole = " ".join(words)
    best = None
    for key in keys:
        folded = " ".join(key.casefold().split())
        if not all(word in folded for word in words):
            continue
        if folded == whole:
            rank = 0
        elif folded.startswith(whole):
            rank = 1
        elif f" {whole}" in f" {folded}":
            rank = 2
        else:
            rank = 3
        best = rank if best is None else min(best, rank)
    return best


def search_choices(choices, text):
    """The choices that have every word of text (case ignored), the best
    found first and otherwise in their order; all of them for no text."""
    words = text.casefold().split()
    if not words:
        return list(choices)
    ranked = [(search_rank(choice.keys, words), i) for i, choice in enumerate(choices)]
    return [choices[i] for rank, i in sorted(r for r in ranked if r[0] is not None)]


class ChoiceRows(QAbstractListModel):
    """The rows a NameSearch shows: choices, rules between them, and the row
    that uses a name as typed. NAME_ROLE is the name a row picks."""

    NAME_ROLE = Qt.ItemDataRole.UserRole + 1
    RULE, CHOICE, NEW = range(3)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []  # (kind, a Choice or None)

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def is_rule(self, row):
        return self.rows[row][0] == self.RULE

    def kind(self, row):
        return self.rows[row][0]

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        kind, choice = self.rows[index.row()]
        if kind == self.RULE:  # drawn as a thin rule by the ListDelegate
            return "separator" if role == Qt.ItemDataRole.AccessibleDescriptionRole else None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return choice.text
        if role == self.NAME_ROLE:
            return choice.name
        if role == PIPS_ROLE:
            return choice.colors or None
        if kind == self.NEW:
            if role == Qt.ItemDataRole.DecorationRole:
                return theme.icon("add", "accent")
            if role == Qt.ItemDataRole.ForegroundRole:
                return theme["accent"]
        return None

    def flags(self, index):
        if not index.isValid() or self.is_rule(index.row()):
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable


class SearchLine(QLineEdit):
    """The line a NameSearch is typed in. Up, Down and the page keys move
    through the rows under it (moved, by how many), Enter takes the row
    picked (taken), and Escape, F4 or Alt+Up give up (cancelled)."""

    moved = Signal(int)
    taken = Signal()
    cancelled = Signal()
    PAGE = 8

    def keyPressEvent(self, event):
        key = event.key()
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        steps = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1,
                 Qt.Key.Key_PageDown: self.PAGE, Qt.Key.Key_PageUp: -self.PAGE}
        if key == Qt.Key.Key_Escape or key == Qt.Key.Key_F4 or (alt and key == Qt.Key.Key_Up):
            self.cancelled.emit()
        elif key in steps and not alt:
            self.moved.emit(steps[key])
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.taken.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()


class ColorToggle(QAbstractButton):
    """A color to tick for a deck: its mana symbol, faded until it's ticked."""

    SIZE = 40
    SYMBOL = 24.0

    def __init__(self, color):
        super().__init__()
        self.color = color
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # its letter ticks it: keys stay with the step
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setToolTip(f"{COLOR_NAMES[color].capitalize()} ({color})")
        self.setAccessibleName(COLOR_NAMES[color])

    def sizeHint(self):
        return QSize(self.SIZE, self.SIZE)

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.isChecked():
            painter.setPen(QPen(theme["accent"], 1.5))
            painter.setBrush(theme["wash"])
        else:
            painter.setPen(QPen(theme["border"], 1))
            painter.setBrush(theme["hover"] if self.underMouse() else Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(box, 9, 9)
        painter.setOpacity(1.0 if self.isChecked() else 0.35)
        run = PipRun.of_colors(self.color, self.SYMBOL)
        run.paint(painter, (self.width() - self.SYMBOL) / 2, (self.height() - run.height) / 2)
        painter.end()


class ColorsStep(QWidget):
    """Asks a deck's colors (a new archetype's, say): its five colors and
    colorless, ticked by a click or by their letters (W, U, B, R, G and C).
    Enter or Done takes them (done, in the order cards print them; "" for
    none ticked); Escape or the other button goes on without (skipped):
    Skip, for a name just typed, or Cancel, for a change."""

    done = Signal(str)
    skipped = Signal()

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.title = ElidedLabel("", "heading")
        self.question = ElidedLabel("", "muted")
        self.toggles = {color: ColorToggle(color) for color in COLORS + COLORLESS}
        for color, toggle in self.toggles.items():
            toggle.toggled.connect(lambda on, color=color: self.ticked(color, on))
        five = HBox(*[self.toggles[color] for color in COLORS], spacing=6)
        hint = ElidedLabel("Click them, or type W U B R G (C for colorless)", "small")
        self.skip_button = Button("Skip")
        self.skip_button.clicked.connect(self.skipped.emit)
        self.done_button = Button("Done", "primary")
        self.done_button.setToolTip("Enter")
        self.done_button.clicked.connect(lambda: self.done.emit(self.colors()))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        layout.addWidget(self.title)
        layout.addWidget(self.question)
        layout.addSpacing(4)
        layout.addWidget(HBox(five, self.toggles[COLORLESS], None, spacing=14))
        layout.addWidget(hint)
        layout.addSpacing(4)
        layout.addWidget(HBox(None, self.skip_button, self.done_button, spacing=8))

    def ask(self, name, colors="", new=True, noun="deck"):
        """Ask name's colors, colors ticked to start with; new: for a name
        just typed (Skip takes it without colors), else for a change (Cancel
        keeps them)."""
        self.title.setText(name)
        self.question.setText(f"New {noun}: which colors does it play?" if new
                              else "Which colors does it play?")
        self.skip_button.setText("Skip" if new else "Cancel")
        self.skip_button.setToolTip("Use the name without colors (Esc)" if new
                                    else "Keep its colors as they are (Esc)")
        for color, toggle in self.toggles.items():
            toggle.blockSignals(True)
            toggle.setChecked(color in colors)
            toggle.blockSignals(False)
            toggle.update()

    def colors(self):
        ticked = "".join(color for color in COLORS if self.toggles[color].isChecked())
        return color_order(ticked) or (COLORLESS if self.toggles[COLORLESS].isChecked() else "")

    def ticked(self, color, on):
        """Colorless and colors don't go together: ticking one unticks the other."""
        if not on:
            return
        for other in (COLORS if color == COLORLESS else COLORLESS):
            toggle = self.toggles[other]
            if toggle.isChecked():
                toggle.blockSignals(True)
                toggle.setChecked(False)
                toggle.blockSignals(False)
                toggle.update()

    def keyPressEvent(self, event):
        key = event.key()
        letter = event.text().upper()
        held = event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                    | Qt.KeyboardModifier.AltModifier
                                    | Qt.KeyboardModifier.MetaModifier)
        if letter in self.toggles and not held:
            self.toggles[letter].toggle()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = self.focusWidget()
            if focused in (self.skip_button, self.done_button):
                focused.click()  # the one Tab went to
            else:
                self.done.emit(self.colors())
        elif key == Qt.Key.Key_Escape:
            self.skipped.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()


class NameSearch(QFrame):
    """The list a NamePicker drops down. It opens on a search line that has
    the keyboard, so typing finds a name at once; under it are the choices
    the words typed are found in (case ignored, the best found first), all of
    them when nothing is typed, with the one picked now picked, and for a
    name typed that isn't one of them, a last row to use it as typed.

    Up and Down (and the page keys) or the pointer move through them, and
    Enter or a click picks one: picked sends the name it stands for (""
    for none). A drop-down that asks colors asks a new name's (ColorsStep)
    before it's taken, and offers to change the one picked's, if they're
    yours to say (NamePicker.own_colors); colored sends a name with its
    colors ("" for none said). It closes then (closed), on Escape and on a
    click elsewhere (which takes a new name without colors, if it was
    asking them).

    picker is the NamePicker it drops down from: its choices, the name
    picked, the name typed text stands for, and the colors."""

    picked = Signal(str)
    colored = Signal(str, str)
    closed = Signal()
    ROWS = 10  # the most shown without scrolling
    WIDEST = 440
    MARGIN = 4  # around the list
    GAP = 4  # between the drop-down and the list
    SCROLL_BAR = 12

    def __init__(self, picker, anchor):
        # the picker's, not its combo box's: style sheets pass over a frame a combo box has,
        # taking it for its list
        super().__init__(picker, Qt.WindowType.Popup)
        self.setObjectName("NameSearch")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.picker, self.anchor = picker, anchor
        self.choices, self.current = picker.choices(), picker.name
        self.own = picker.own_colors()  # the name picked and its colors, if they're yours to change
        self.asking = None  # (the name whose colors are asked, whether it's new)
        self.answered = False
        self.downward = True  # it opens under the drop-down, unless the screen has no room
        self.resting = None  # where the pointer was as the keys last picked a row
        self.line = SearchLine()
        self.line.setObjectName("NameSearchLine")
        self.line.setPlaceholderText(picker.PLACEHOLDER)
        self.line.addAction(theme.icon("search", "ink2"), QLineEdit.ActionPosition.LeadingPosition)
        self.rows = ChoiceRows(self)
        self.view = QListView()
        self.view.setObjectName("NameSearchList")
        self.view.setModel(self.rows)
        self.view.setItemDelegate(ListDelegate(self.view))
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the keys stay with the line
        self.view.setMouseTracking(True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.entered.connect(self.hovered)
        self.view.clicked.connect(self.take_row)
        body = QWidget()
        box = QVBoxLayout(body)
        box.setContentsMargins(*[self.MARGIN] * 4)
        box.addWidget(self.view)
        self.recolor = Button("", "link")
        self.recolor.clicked.connect(self.change_colors)
        self.footer = QFrame()
        self.footer.setObjectName("NameSearchFooter")
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(10, 6, 10, 7)
        foot.addWidget(self.recolor)
        foot.addStretch(1)
        self.footer.setVisible(self.own is not None)
        search_page = QWidget()
        page = QVBoxLayout(search_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addWidget(self.line)
        page.addWidget(body)
        page.addWidget(self.footer)
        self.step = ColorsStep()
        self.step.done.connect(self.colors_done)
        self.step.skipped.connect(self.colors_skipped)
        self.pages = QStackedWidget()
        self.pages.addWidget(search_page)
        self.pages.addWidget(self.step)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)  # inside its border
        layout.setSpacing(0)
        # its size is place()'s to set: a minimum kept from more rows would stop it shrinking
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        layout.addWidget(self.pages)
        self.line.textChanged.connect(self.search)
        self.line.moved.connect(self.move_by)
        self.line.taken.connect(lambda: self.take_row(self.view.currentIndex()))
        self.line.cancelled.connect(self.close)
        self.ensurePolished()
        self.view.ensurePolished()
        self.search("")

    # What it shows

    def search(self, text):
        """Show the choices that have what's typed, and pick the best found
        (or, with nothing typed, the one picked now)."""
        typed = " ".join(text.split())
        found = search_choices(self.choices, typed)
        rows = [(ChoiceRows.CHOICE, choice) for choice in found]
        if typed:
            name = self.picker.resolve(typed)
            if name == "" and not any(choice.name == "" for choice in found):
                none = next((choice for choice in self.choices if choice.name == ""), None)
                if none is not None:  # typed a name that stands for none
                    rows.insert(0, (ChoiceRows.CHOICE, none))
            elif name and not any(choice.name.casefold() == name.casefold() for choice in found):
                rows.append((ChoiceRows.NEW, Choice(f"Use “{name}”", name,
                                                    self.picker.colors_for(name))))
        elif len(found) > 1 and found[0].name == "":
            rows.insert(1, (ChoiceRows.RULE, None))  # none, then the names
        self.rows.set_rows(rows)
        self.footer.setVisible(self.own is not None and not typed)
        self.view.setFixedHeight(self.list_height())
        if self.isVisible():
            self.place()
        at = 0
        if not typed:
            at = next((i for i, (kind, choice) in enumerate(rows)
                       if kind == ChoiceRows.CHOICE and choice.name == self.current), 0)
        self.select(at)

    def list_height(self):
        count = min(self.rows.rowCount(), self.ROWS)
        return max(sum(self.view.sizeHintForRow(i) for i in range(count)), 1)

    def select(self, row):
        if 0 <= row < self.rows.rowCount():
            index = self.rows.index(row)
            # where the pointer rests, before the list moves: it can scroll a row under the pointer
            self.resting = QCursor.pos()
            self.view.setCurrentIndex(index)
            self.view.scrollTo(index)

    def picked_name(self):
        """The name of the row picked now (None for none picked)."""
        index = self.view.currentIndex()
        return index.data(ChoiceRows.NAME_ROLE) if index.isValid() else None

    def shown(self):
        """The rows' texts, as shown ("—" for a rule)."""
        return [self.rows.index(i).data() or "—" for i in range(self.rows.rowCount())]

    @property
    def asks_now(self):
        """Whether it's asking colors (rather than searching)."""
        return self.pages.currentWidget() is self.step

    # Where it shows

    def natural_width(self):
        """As wide as its widest choice, pips and all (and as its colors, if it asks them)."""
        metrics = self.view.fontMetrics()
        widest = 0
        for choice in self.choices:
            width = metrics.horizontalAdvance(choice.text)
            if choice.colors:
                width += (round(PipRun.of_colors(choice.colors, ListDelegate.PIP_SIZE).width())
                          + ListDelegate.PIP_GAP)
            widest = max(widest, width)
        width = widest + 2 * (ListDelegate.INSET + self.MARGIN + 1) + self.SCROLL_BAR
        if self.picker.asks_colors:
            width = max(width, self.step.sizeHint().width() + 2)
        return width

    def height_wanted(self):
        if self.asks_now:
            return 2 + self.step.sizeHint().height()
        footer = 0 if self.footer.isHidden() else self.footer.sizeHint().height()
        return 2 + self.line.sizeHint().height() + 2 * self.MARGIN + self.view.height() + footer

    def room(self):
        """The part of the screen it can take: its drop-down's screen's."""
        return (self.anchor.screen() or QGuiApplication.primaryScreen()).availableGeometry()

    def open_below(self):
        """Show it under its drop-down (over it, if the screen has no room
        under), as wide as it or as its widest choice, with the keyboard in
        its search line."""
        anchor, room = self.anchor, self.room()
        width = min(max(anchor.width(), self.natural_width()), max(anchor.width(), self.WIDEST),
                    room.width())
        if self.own is not None:
            name, said = self.own
            text = f"Change the colors of {name}" if said else f"Add colors for {name}"
            self.recolor.setText(self.recolor.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, width - 40))
            self.recolor.setToolTip(text)
        box = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size())
        spot, self.downward = drop_spot(box, QSize(width, self.height_wanted()), room, self.GAP)
        self.setGeometry(spot)
        self.show()
        self.line.setFocus(Qt.FocusReason.PopupFocusReason)
        if self.view.currentIndex().isValid():  # the one picked now, in sight
            self.view.scrollTo(self.view.currentIndex(),
                               QAbstractItemView.ScrollHint.PositionAtCenter)

    def place(self):
        """Fit what it shows, keeping its edge by the drop-down where it is."""
        height = self.height_wanted()
        if self.downward:
            self.setGeometry(self.x(), self.y(), self.width(), height)
        else:
            self.setGeometry(self.x(), self.y() + self.height() - height, self.width(), height)

    # Picking

    def move_by(self, steps):
        """Pick the row steps under the one picked (over it, for fewer than
        none), past any rule."""
        count = self.rows.rowCount()
        if not count:
            return
        row = self.view.currentIndex().row()
        target = max(0, min(count - 1, row + steps if row >= 0 else 0))
        direction = 1 if steps > 0 else -1
        while 0 <= target < count and self.rows.is_rule(target):
            target += direction
        if 0 <= target < count:
            self.select(target)

    def hovered(self, index):
        """Pick the row the pointer moves onto. A row the list brings under a
        pointer at rest (as it opens, or shrinks to what's typed) isn't
        picked: the one the keys picked stays picked."""
        if QCursor.pos() == self.resting:
            return
        self.resting = None
        if index.isValid() and not self.rows.is_rule(index.row()):
            self.view.setCurrentIndex(index)

    def take_row(self, index):
        if not index.isValid() or self.rows.is_rule(index.row()):
            return
        name = index.data(ChoiceRows.NAME_ROLE)
        if self.rows.kind(index.row()) == ChoiceRows.NEW and self.picker.asks_for_colors(name):
            self.ask_colors(name, "", new=True)
            return
        self.close()
        self.picked.emit(name)

    # Asking colors

    def ask_colors(self, name, colors, new):
        self.asking = (name, new)
        self.step.ask(name, colors, new, self.picker.asks_colors)
        self.pages.setCurrentWidget(self.step)
        self.place()
        self.step.setFocus(Qt.FocusReason.PopupFocusReason)

    def change_colors(self):
        if self.own is not None:
            self.ask_colors(*self.own, new=False)

    def colors_done(self, colors):
        name = self.asking[0]
        self.answered = True
        self.close()
        self.colored.emit(name, colors)

    def colors_skipped(self):
        name, new = self.asking
        self.answered = True
        self.close()
        if new:
            self.colored.emit(name, "")  # the name, without colors

    def mousePressEvent(self, event):
        """A click elsewhere closes it (QWidget's own does that), and one on
        its drop-down doesn't open it again."""
        if not self.rect().contains(event.position().toPoint()):
            spot = self.anchor.mapFromGlobal(event.globalPosition().toPoint())
            if self.anchor.rect().contains(spot):
                self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        super().mousePressEvent(event)

    def closeEvent(self, event):
        if self.asking is not None and self.asking[1] and not self.answered:
            self.answered = True  # closed while asking a new name's colors: it's taken without
            self.colored.emit(self.asking[0], "")
        self.closed.emit()
        super().closeEvent(event)


class SearchCombo(Combo):
    """A Combo that opens a search instead of its own list: a click, Space,
    F4 or Alt+Down asks for one (search_requested, with ""), and so does
    typing on it (with what's typed, to search for)."""

    search_requested = Signal(str)

    def showPopup(self):
        self.search_requested.emit("")

    def keyPressEvent(self, event):
        text = event.text()
        held = event.modifiers() & (Qt.KeyboardModifier.ControlModifier
                                    | Qt.KeyboardModifier.AltModifier
                                    | Qt.KeyboardModifier.MetaModifier)
        if text and text.isprintable() and not text.isspace() and not held:
            self.search_requested.emit(text)
            event.accept()
            return
        super().keyPressEvent(event)


class NamePicker(QWidget):
    """A name, picked from a drop-down that opens on a search (NameSearch):
    typing finds a name at once, or gives one that isn't listed, which Enter
    takes (a new archetype, say). The first choice stands for no name and
    says none_text; then come the names. name is the one picked ("" for
    none); chosen sends it when it changes, or the colors said for it do.
    search is the NameSearch open, if one is.

    A name typed takes the spelling of one it knows (names and known, case
    ignored), and any of none_names typed counts as none.

    colors, if given, gives a name's colors (a deck's, say), shown as pips
    beside it. asks_colors, if given, says what the names are ("archetype")
    and has a new one with no colors known asked its colors; picked_colors
    keeps those said (name -> colors), and can be shared by pickers (a
    form's rows, say), or start with some (a match's, to change)."""

    chosen = Signal(str)
    PLACEHOLDER = "Search, or type a new name"

    def __init__(self, none_text, names, current="", none_names=(), known=(), colors=None,
                 asks_colors="", picked_colors=None):
        super().__init__()
        self.name = current
        self.colors = colors
        self.asks_colors = asks_colors
        self.picked_colors = picked_colors if picked_colors is not None else {}
        self.none_names = {name.casefold() for name in none_names if name}
        self.known = {name.casefold(): name for name in [*known, *names, *none_names] if name}
        self.search = None
        self.combo = SearchCombo()
        self.combo.setMaxVisibleItems(18)
        self.combo.addItem(none_text, "")
        names = [name for name in names if name and name.casefold() not in self.none_names]
        if current and current not in names:
            names.append(current)
        if names:
            self.combo.insertSeparator(1)
            for name in names:
                self.combo.addItem(name, name)
        for i in range(self.combo.count()):
            self.decorate(i)
        self.combo.activated.connect(self.picked)  # Up and Down on it, closed
        self.combo.search_requested.connect(self.open_search)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.combo)
        self.show_current()

    def colors_for(self, name):
        """A name's colors: those said for it, else those known ("" for none)."""
        if not name:
            return ""
        return self.picked_colors.get(name) or (self.colors(name) if self.colors else "") or ""

    def decorate(self, index):
        data = self.combo.itemData(index)
        if isinstance(data, str) and data:
            self.combo.setItemData(index, self.colors_for(data) or None, PIPS_ROLE)

    def asks_for_colors(self, name):
        """Whether a new name is asked its colors: in a drop-down that asks,
        for one with no colors known."""
        return bool(self.asks_colors and name and not self.colors_for(name))

    def own_colors(self):
        """The name picked and its colors, when they're yours to say: those
        said for it, or "" for one with no colors known at all. None for
        none picked, a name whose colors are known, or one that doesn't ask."""
        if not self.asks_colors or not self.name:
            return None
        if self.name in self.picked_colors:
            return self.name, self.picked_colors[self.name]
        return (self.name, "") if not self.colors_for(self.name) else None

    def chosen_colors(self):
        """The colors said for the name picked ("" when none were)."""
        return self.picked_colors.get(self.name, "") if self.name else ""

    def show_current(self):
        """The drop-down, showing the name picked."""
        self.combo.setCurrentIndex(max(0, self.combo.findData(self.name)) if self.name else 0)

    def names(self):
        """The names in the drop-down."""
        return [self.combo.itemData(i) for i in range(self.combo.count())
                if isinstance(self.combo.itemData(i), str) and self.combo.itemData(i)]

    def choices(self):
        """Its choices, for the search: none first, then the names."""
        found = []
        for i in range(self.combo.count()):
            name = self.combo.itemData(i)
            if not isinstance(name, str):
                continue  # a rule
            text = self.combo.itemText(i)
            keys = [text, *self.none_names] if name == "" else [name]
            found.append(Choice(text, name, self.combo.itemData(i, PIPS_ROLE), keys))
        return found

    def resolve(self, text):
        """The name typed text stands for: the spelling of one known, "" for
        one of none_names."""
        name = self.known.get(text.casefold(), text)
        return "" if name.casefold() in self.none_names else name

    def open_search(self, text=""):
        """Drop the search down, with text typed in it already."""
        if self.search is not None:
            return
        search = NameSearch(self, self.combo)
        search.picked.connect(self.take)
        search.colored.connect(self.take)
        search.closed.connect(self.search_closed)
        self.search = search
        search.open_below()
        if text:
            search.line.setText(text)

    def search_closed(self):
        self.search = None

    def add_name(self, name):
        """List a name, if it isn't (one typed in another drop-down, say),
        with the colors it has now."""
        if not name:
            return
        if self.combo.findData(name) < 0:
            if self.combo.count() == 1:  # none alone: the names need a rule
                self.combo.insertSeparator(1)
            self.combo.addItem(name, name)
            self.known.setdefault(name.casefold(), name)
        self.decorate(self.combo.findData(name))

    def picked(self, index):
        choice = self.combo.itemData(index)
        if isinstance(choice, str):
            self.take(choice)

    def take(self, name, colors=None):
        """Have name picked (adding it to the list if it's new), with the
        colors said for it if given ("" for none), and say so if that's a
        change."""
        changed = name != self.name
        if colors is not None and name:
            before = self.picked_colors.get(name, "")
            if colors:
                self.picked_colors[name] = colors
            else:
                self.picked_colors.pop(name, None)
            changed = changed or colors != before
        self.add_name(name)
        self.name = name
        self.show_current()
        if changed:
            self.chosen.emit(name)
