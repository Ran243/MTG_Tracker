"""Sortable tables in the window's style.

A page describes its columns with Column and hands the table TableRows; the
model, sorting, header and cell painting are all here.
"""

import unicodedata

from PySide6.QtCore import (QAbstractTableModel, QEvent, QModelIndex, QPointF, QRectF,
                            QSortFilterProxyModel, Qt, Signal)
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHeaderView, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem, QTableView)

from .pips import PIPS_ROLE, PipRun, colors_tip, slot_width
from .theme import ALIGN, theme
from .widgets import Badge, Meter
from .wording import tip_text

METER_ROLE = int(Qt.ItemDataRole.UserRole) + 1
DIM_ROLE = METER_ROLE + 1
NOTE_ROLE = DIM_ROLE + 1
COST_ROLE = NOTE_ROLE + 1
FAINT_ROLE = COST_ROLE + 1
STRONG_ROLE = FAINT_ROLE + 1


class Column:
    """A column: its title, what kind of cell it has ("text", "muted",
    "number", "meter", "result", "games" or "delta": a change, its meter
    value, as an arrow up or down and its size in points), its width (None
    stretches to fill), how it's aligned, and whether a first click sorts it
    biggest first. A deck's colors go before its name, lined up down the
    column, or with pips_after, just after it: a narrow column then keeps
    more of each name. tip is what its title's tooltip says."""

    def __init__(self, title, kind, width, align, desc, pips_after=False, tip=""):
        self.title, self.kind, self.width, self.align, self.desc = title, kind, width, align, desc
        self.pips_after = pips_after
        self.tip = tip


class TableRow:
    """One row: its key (to keep it selected across refreshes), the text of
    each cell, a sort key per cell (None sorts last), the object it stands
    for, and optionally meter values, muted notes, a deck's colors (shown as
    pips before the text), a card's mana cost (a ManaCost, shown at the
    cell's right) and tooltips by column, and the columns whose cells are
    faint (a figure that says little); whether the whole row is dimmed,
    pinned (on top, however the table is sorted) and strong (in bold)."""

    def __init__(self, key, cells, sort, data, meters=None, notes=None, dim=False, pips=None,
                 costs=None, tips=None, faint=(), pinned=False, strong=False):
        self.key, self.cells, self.sort, self.data = key, cells, sort, data
        self.meters = meters or {}
        self.notes = notes or {}
        self.dim = dim
        self.pips = pips or {}
        self.costs = costs or {}
        self.tips = tips or {}
        self.faint = set(faint)
        self.pinned = pinned
        self.strong = strong


class RowModel(QAbstractTableModel):
    def __init__(self, columns):
        super().__init__()
        self.columns = columns
        self.rows = []
        self.pip_slots = {}  # column -> the most pips a row has in it

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.pip_slots = {}
        for row in rows:
            for column, colors in row.pips.items():
                self.pip_slots[column] = max(self.pip_slots.get(column, 0), len(colors or ""))
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, column = self.rows[index.row()], index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return row.cells[column]
        if role == Qt.ItemDataRole.ToolTipRole:
            if row.tips.get(column):
                return tip_text(row.tips[column])
            if self.columns[column].kind in ("text", "muted"):
                note = row.notes.get(column)
                colors = row.pips.get(column)
                return tip_text(row.cells[column] + (f"\n{note}" if note else "")
                                + (f"\n{colors_tip(colors)}" if colors else "")) or None
            return None
        if role == METER_ROLE:
            return row.meters.get(column)
        if role == NOTE_ROLE:
            return row.notes.get(column)
        if role == DIM_ROLE:
            return row.dim
        if role == PIPS_ROLE:
            return row.pips.get(column)
        if role == COST_ROLE:
            return row.costs.get(column)
        if role == FAINT_ROLE:
            return column in row.faint
        if role == STRONG_ROLE:
            return row.strong
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section].title
        if role == Qt.ItemDataRole.ToolTipRole:
            return tip_text(self.columns[section].tip) or None
        if role == Qt.ItemDataRole.InitialSortOrderRole:  # numbers sort biggest first
            desc = self.columns[section].desc
            return (Qt.SortOrder.DescendingOrder if desc else Qt.SortOrder.AscendingOrder).value
        return None


def folded(text):
    """text as set_filter looks in it: case, accents and apostrophes left out
    (Lórien as lorien, Urza's as urzas, Æther as aether)."""
    text = unicodedata.normalize("NFKD", text.casefold().replace("æ", "ae"))
    return "".join(c for c in text if not unicodedata.combining(c) and c not in "'’")


class SortProxy(QSortFilterProxyModel):
    """Sorts by each row's own sort keys, with blanks last whichever way it
    sorts, and pinned rows first; with words to look for (set_words, folded),
    shows only the rows whose first cell has every one."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.words = ()

    def set_words(self, words):
        self.words = tuple(words)
        self.invalidate()  # sorted afresh: rows let back in keep their order among equals

    def filterAcceptsRow(self, source_row, source_parent):
        if not self.words:
            return True
        text = folded(str(self.sourceModel().rows[source_row].cells[0]))
        return all(word in text for word in self.words)

    def lessThan(self, left, right):
        rows = self.sourceModel().rows
        first, second = rows[left.row()], rows[right.row()]
        if first.pinned != second.pinned:  # biggest first, sorting down: so a pinned one is
            return first.pinned == (self.sortOrder() == Qt.SortOrder.AscendingOrder)
        a = first.sort[left.column()]
        b = second.sort[right.column()]
        if a is None or b is None:
            if self.sortOrder() == Qt.SortOrder.DescendingOrder:
                return a is None and b is not None
            return a is not None and b is None
        return a < b


class Header(QHeaderView):
    def __init__(self, columns, parent):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.columns = columns
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setSortIndicatorShown(True)
        self.setMinimumSectionSize(56)
        self.setFixedHeight(38)

    def paintSection(self, painter, rect, index):
        if not rect.isValid():
            return
        column = self.columns[index]
        painter.save()
        painter.fillRect(rect, theme["surface"])
        painter.setPen(QPen(theme["grid"], 1))
        painter.drawLine(QPointF(rect.left(), rect.bottom() + 0.5),
                         QPointF(rect.right() + 1, rect.bottom() + 0.5))
        sorted_here = self.sortIndicatorSection() == index
        text = column.title
        if sorted_here:
            text += "  ↓" if self.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder else "  ↑"
        painter.setFont(theme.font(9, QFont.Weight.DemiBold))
        painter.setPen(theme["ink"] if sorted_here else theme["ink2"])
        align = {"result": "center", "games": "left"}.get(column.kind, column.align)
        painter.drawText(QRectF(rect).adjusted(12, 0, -12, 0), ALIGN[align], text)
        painter.restore()


class CellDelegate(QStyledItemDelegate):
    """Paints every cell: hover and selection washes, a hairline under each row,
    then by column kind text (with a muted note after it, and a card's cost
    at the right), a meter, a result pill, a square per game or a change."""

    NOTE_GAP = 8
    PIP_SIZE = 14.0
    PIP_GAP = 8  # between a cell's pips and its text

    def __init__(self, table):
        super().__init__(table)
        self.table = table

    def paint(self, painter, option, index):
        column = self.table.columns[index.column()]
        rect = QRectF(option.rect)
        if index.data(STRONG_ROLE):
            option = QStyleOptionViewItem(option)
            bold = QFont(option.font)
            bold.setWeight(QFont.Weight.DemiBold)
            option.font, option.fontMetrics = bold, QFontMetrics(bold)
        painter.save()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            painter.fillRect(rect, theme["wash"])
        elif index.row() == self.table.hover_row:
            painter.fillRect(rect, theme["hover"])
        painter.setPen(QPen(theme["grid"], 1))
        painter.drawLine(QPointF(rect.left(), rect.bottom() - 0.5),
                         QPointF(rect.right(), rect.bottom() - 0.5))
        if selected and index.column() == 0:
            painter.fillRect(QRectF(rect.left(), rect.top() + 9, 3, rect.height() - 18),
                             theme["accent"])
        inner = rect.adjusted(12, 0, -12, 0)
        text = index.data() or ""
        painter.setFont(option.font)
        if column.kind == "meter":
            self.paint_meter(painter, option, inner, text, index.data(METER_ROLE))
        elif column.kind == "result":
            box = QRectF(0, 0, 30, 20)
            box.moveCenter(inner.center())
            Badge.paint(painter, box, text, 10)
        elif column.kind == "games":
            x = inner.left()
            for letter in text:
                Badge.paint(painter, QRectF(x, inner.center().y() - 9, 18, 18), letter, 5)
                x += 22
        elif column.kind == "delta":
            self.paint_delta(painter, option, inner, index.data(METER_ROLE),
                             index.data(FAINT_ROLE) or index.data(DIM_ROLE))
        else:
            dim = column.kind == "muted" or index.data(DIM_ROLE) or index.data(FAINT_ROLE)
            note = index.data(NOTE_ROLE)
            cost = index.data(COST_ROLE)
            if cost:
                run = PipRun.of_cost(cost, self.PIP_SIZE - 1)
                run.paint(painter, inner.right() - run.width(), inner.center().y() - run.height / 2)
                inner = inner.adjusted(0, 0, -(run.width() + self.PIP_GAP), 0)
            slots = self.table.source.pip_slots.get(index.column(), 0)
            if slots and column.pips_after:
                self.paint_with_pips(painter, option, inner, text, note, dim,
                                     index.data(PIPS_ROLE))
            else:
                if slots:
                    inner = self.paint_pips(painter, inner, index.data(PIPS_ROLE), slots)
                self.paint_text(painter, option, inner, column, text, note, dim)
        painter.restore()

    def paint_pips(self, painter, inner, colors, slots):
        """A deck's colors, at the right of room for slots of them (so the
        names after them line up); returns what's left of the cell."""
        width = slot_width(slots, self.PIP_SIZE)
        run = PipRun.of_colors(colors, self.PIP_SIZE)
        if run:
            run.paint(painter, inner.left() + width - run.width(),
                      inner.center().y() - run.height / 2)
        return inner.adjusted(width + self.PIP_GAP, 0, 0, 0)

    def paint_with_pips(self, painter, option, inner, text, note, dim, colors):
        """A name with its colors just after it (shortened to leave them room),
        then its note if there's room."""
        run = PipRun.of_colors(colors, self.PIP_SIZE)
        metrics = option.fontMetrics
        room = inner.width() - (run.width() + self.PIP_GAP if run else 0)
        shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(max(0.0, room)))
        painter.setPen(theme["ink2"] if dim else theme["ink"])
        painter.drawText(inner, ALIGN["left"], shown)
        end = inner.left() + metrics.horizontalAdvance(shown) if shown else inner.left()
        if run:
            x = end + self.PIP_GAP if shown else end
            run.paint(painter, x, inner.center().y() - run.height / 2)
            end = x + run.width()
        rest = QRectF(end + self.NOTE_GAP, inner.top(), inner.right() - end - self.NOTE_GAP,
                      inner.height())
        if note and rest.width() >= metrics.horizontalAdvance("M…"):
            painter.setPen(theme["ink2"])
            painter.drawText(rest, ALIGN["left"], metrics.elidedText(
                note, Qt.TextElideMode.ElideRight, int(rest.width())))

    @staticmethod
    def paint_delta(painter, option, inner, value, faint):
        """A change in a win rate, at the cell's right: an arrow in the colour
        of better or worse (muted, for one that says little), then its size in
        points; a dash for none."""
        if value is None:
            painter.setPen(theme["ink2"])
            painter.drawText(inner, ALIGN["right"], "–")
            return
        size = f"{abs(value) * 100:.1f}"
        painter.setPen(theme["ink2"] if faint else theme["ink"])
        painter.drawText(inner, ALIGN["right"], size)
        if round(abs(value) * 100, 1):
            arrow = inner.adjusted(0, 0, -(option.fontMetrics.horizontalAdvance(size) + 6), 0)
            painter.setPen(theme["ink2"] if faint else theme["good" if value > 0 else "bad"])
            painter.setFont(theme.font(7.5))
            painter.drawText(arrow, ALIGN["right"], "▲" if value > 0 else "▼")

    @staticmethod
    def paint_meter(painter, option, inner, text, value):
        figure = option.fontMetrics.horizontalAdvance("100.0%")
        Meter.paint(painter, QRectF(inner.left(), inner.top(),
                                    max(0.0, inner.width() - figure - 10), inner.height()), value, 6)
        painter.setPen(theme["ink"])
        painter.drawText(QRectF(inner.right() - figure, inner.top(), figure, inner.height()),
                         ALIGN["right"], text)

    def paint_text(self, painter, option, inner, column, text, note, dim):
        metrics = option.fontMetrics
        painter.setPen(theme["ink2"] if dim else theme["ink"])
        width = metrics.horizontalAdvance(text)
        if not note or width + self.NOTE_GAP + metrics.horizontalAdvance("M…") > inner.width():
            painter.drawText(inner, ALIGN[column.align], metrics.elidedText(
                text, Qt.TextElideMode.ElideRight, int(inner.width())))
            return
        painter.drawText(inner, ALIGN["left"], text)
        rest = inner.adjusted(width + self.NOTE_GAP, 0, 0, 0)
        painter.setPen(theme["ink2"])
        painter.drawText(rest, ALIGN["left"], metrics.elidedText(
            note, Qt.TextElideMode.ElideRight, int(rest.width())))


class Table(QTableView):
    """A sortable table in the window's style. picked sends the selected row's
    data (or None); opened sends it on a double-click or Enter.

    optional lists columns to hide, first to last, while the table is too
    narrow for them; stretch_min is what the stretching column needs before
    they go. empty is what it says with no rows, unmatched what it says when
    set_filter leaves none, footnote what it says under them when there's
    room; row_height is each row's height."""

    PAINTS_OWN_ROWS = True  # see theme.Style
    picked = Signal(object)
    opened = Signal(object)

    def __init__(self, columns, sort_column, empty, optional=(), stretch_min=160, row_height=40):
        super().__init__()
        self.columns = columns
        self.empty = empty
        self.unmatched = "Nothing has that"
        self.footnote = ""
        self.optional = optional
        self.stretch_min = stretch_min
        self.unwanted = set()  # columns hidden whatever the width
        self.hover_row = -1
        self.place = None  # where the selected row was, for keep_place
        self.source = RowModel(columns)
        self.proxy = SortProxy(self)
        self.proxy.setSourceModel(self.source)
        self.setHorizontalHeader(Header(columns, self))
        self.setModel(self.proxy)
        self.setItemDelegate(CellDelegate(self))
        rows = self.verticalHeader()
        rows.hide()
        rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        rows.setDefaultSectionSize(row_height)
        self.setShowGrid(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setWordWrap(False)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        header = self.horizontalHeader()
        for i, column in enumerate(columns):
            if column.width is None:
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
                header.resizeSection(i, column.width)
        self.setSortingEnabled(True)
        desc = columns[sort_column].desc
        self.sortByColumn(sort_column, Qt.SortOrder.DescendingOrder if desc
                          else Qt.SortOrder.AscendingOrder)
        self.selectionModel().selectionChanged.connect(lambda *_: self.picked.emit(self.selected()))
        self.activated.connect(lambda index: self.opened.emit(self.row_at(index).data))

    def row_at(self, index):
        return self.source.rows[self.proxy.mapToSource(index).row()]

    def set_unwanted(self, columns):
        self.unwanted = set(columns)
        self.fit_columns()

    def fit_columns(self):
        """Hide the optional columns that don't fit, in their order."""
        hide = set(self.unwanted)

        def needed():
            return sum(column.width or self.stretch_min for i, column in enumerate(self.columns)
                       if i not in hide)

        for column in self.optional:
            if needed() <= self.viewport().width():
                break
            hide.add(column)
        for i in range(len(self.columns)):
            if self.isColumnHidden(i) != (i in hide):
                self.setColumnHidden(i, i in hide)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()

    def selected(self):
        chosen = self.selectionModel().selectedRows()
        return self.row_at(chosen[0]).data if chosen else None

    def keep_place(self):
        """Have the next set_rows select the row where the selected one is
        now if that one's gone (the next one along, after a removal), not the
        top row."""
        chosen = self.selectionModel().selectedRows()
        self.place = chosen[0].row() if chosen else None

    def set_rows(self, rows):
        """Show these rows, keeping the selected one selected if it's still there
        and otherwise selecting the top row (see keep_place)."""
        chosen = self.selectionModel().selectedRows()
        key = self.row_at(chosen[0]).key if chosen else None
        place, self.place = self.place, None
        self.hover_row = -1
        self.source.set_rows(rows)
        shown = self.proxy.rowCount()
        if not shown:
            self.picked.emit(None)
            return
        if key is None or not self.select_key(key):
            self.select_at(min(place, shown - 1) if place is not None else 0)

    def set_filter(self, text):
        """Show only the rows whose first cell has every word of text in it
        (case, accents and apostrophes ignored; every row, for none), keeping
        the one picked if it's still shown, else picking the first."""
        words = tuple(folded(text).split())
        if words == self.proxy.words:
            return
        chosen = self.selectionModel().selectedRows()
        key = self.row_at(chosen[0]).key if chosen else None
        self.hover_row = -1
        self.proxy.set_words(words)
        if not self.proxy.rowCount():
            self.picked.emit(None)
            self.viewport().update()
        elif key is None or not self.select_key(key):
            self.select_at(0)

    def rename_key(self, old, new):
        """Give a row another key, so that the next set_rows keeps it selected
        if it has that key then."""
        for row in self.source.rows:
            if row.key == old:
                row.key = new

    def select_key(self, key):
        """Select the row with this key; False if there's none shown."""
        for i, row in enumerate(self.source.rows):
            if row.key == key:
                index = self.proxy.mapFromSource(self.source.index(i, 0))
                if not index.isValid():
                    return False  # set_filter leaves it out
                self.select_at(index.row())
                return True
        return False

    def select_at(self, position):
        """Select the row at this position, as sorted."""
        self.selectRow(position)
        self.scrollTo(self.proxy.index(position, 0))

    def mouseMoveEvent(self, event):
        row = self.rowAt(int(event.position().y()))
        if row != self.hover_row:
            self.hover_row = row
            self.viewport().update()
        super().mouseMoveEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.Leave and self.hover_row != -1:
            self.hover_row = -1
            self.viewport().update()
        return super().viewportEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        rows = self.proxy.rowCount()
        text = (self.footnote if rows else
                self.unmatched if self.proxy.words and self.source.rows else self.empty)
        if not text:
            return
        area = QRectF(self.viewport().rect())
        if rows:  # under the last row, if that's in sight and there's room
            top = self.rowViewportPosition(rows - 1) + self.rowHeight(rows - 1) + 14
            area = QRectF(12, top, area.width() - 24, self.fontMetrics().height() + 4)
            if area.bottom() > self.viewport().height():
                return
        painter = QPainter(self.viewport())
        painter.setPen(theme["ink2"])
        painter.drawText(area, ALIGN["left" if rows else "center"], text)
        painter.end()
