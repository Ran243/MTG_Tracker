"""Picking the printing a card shows: every printing Scryfall has of it,
newest first, to search, with the one you're on shown large, and whether it
shows in foil (for a printing that comes in foil).

The dialog only picks; the window keeps what's picked (CardPictures.pick).
"""

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFrame, QHBoxLayout, QLineEdit,
                               QListView, QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout,
                               QWidget)

from ..scryfall import Printing
from .pictures import CardPicture, CardPictures, paint_stand_in
from .theme import theme
from .widgets import Button, Card, HBox, Text, Toggle
from .wording import nice_date, plural, tip_text

PRINTING_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class PrintingModel(QAbstractListModel):
    """The printings the dialog lists."""

    def __init__(self):
        super().__init__()
        self.printings = []

    def set_printings(self, printings):
        self.beginResetModel()
        self.printings = list(printings)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.printings)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        printing = self.printings[index.row()]
        if role == PRINTING_ROLE:
            return printing
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{printing.set_code} #{printing.number}"
        if role == Qt.ItemDataRole.ToolTipRole:
            parts = [printing.set_name, nice_date(printing.released), *printing.tags()]
            return tip_text(" · ".join(part for part in parts if part))
        return None

    def row_of(self, printing):
        return next((i for i, p in enumerate(self.printings) if p == printing), -1)


class PrintingDelegate(QStyledItemDelegate):
    """A printing in the list: its picture, small, with its set and number
    under it, and its date or whether it's the newest; a ring round the one
    the card shows now."""

    THUMB = 112  # a picture's width
    CAPTION = 40

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog

    def sizeHint(self, option, index):
        return QSize(self.THUMB + 16, round(self.THUMB * Printing.RATIO) + self.CAPTION + 14)

    def paint(self, painter, option, index):
        printing = index.data(PRINTING_ROLE)
        rect = QRectF(option.rect)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme["wash"])
            painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 10, 10)
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme["hover"])
            painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 10, 10)
        picture = QRectF(rect.left() + (rect.width() - self.THUMB) / 2, rect.top() + 8, self.THUMB,
                         self.THUMB * Printing.RATIO)
        ratio = painter.device().devicePixelRatioF()
        size = "small" if self.THUMB * ratio <= 160 else "normal"  # small is 146 pixels wide
        pixmap = self.dialog.pictures.pixmap(printing, 0, size, picture.width(), ratio)
        if pixmap is not None:
            painter.drawPixmap(picture.topLeft(), pixmap)
        else:
            paint_stand_in(painter, picture, printing.set_code, f"#{printing.number}")
        if printing == self.dialog.current:
            radius = picture.width() * CardPictures.CORNER + 3
            painter.setPen(QPen(theme["accent"], 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(picture.adjusted(-3, -3, 3, 3), radius, radius)
        top = picture.bottom() + 6
        bold = theme.font(9, QFont.Weight.DemiBold)
        painter.setFont(bold)
        painter.setPen(theme["ink"])
        line = QRectF(rect.left() + 6, top, rect.width() - 12, 16)
        painter.drawText(line, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetricsF(bold).elidedText(f"{printing.set_code} · #{printing.number}",
                                                        Qt.TextElideMode.ElideRight, line.width()))
        newest = printing == self.dialog.newest
        painter.setFont(theme.font(8.5, QFont.Weight.DemiBold if newest else QFont.Weight.Normal))
        painter.setPen(theme["accent"] if newest else theme["ink2"])
        painter.drawText(line.translated(0, 16), Qt.AlignmentFlag.AlignHCenter
                         | Qt.AlignmentFlag.AlignVCenter,
                         ("Newest" if newest else nice_date(printing.released))
                         + (" · Foil" if printing.foil else ""))
        painter.restore()


class PrintingDialog(QDialog):
    """The printings of one card to pick from. Once it's accepted, choice is
    the printing picked, or None to show the newest, and foil whether it
    shows in foil."""

    def __init__(self, parent, pictures, name):
        super().__init__(parent)
        self.pictures = pictures
        self.name = name
        self.choice = None
        self.foil = pictures.picks.is_foil(name)
        self.current = pictures.shown(name)  # what the card shows now
        self.newest = None
        self.all = []  # every printing known, newest first
        self.setWindowTitle(name)
        self.setMinimumSize(860, 600)
        self.resize(1020, 700)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(14)
        title = Text(name, "title")
        self.subtitle = Text("", "muted")
        box.addWidget(title)
        box.addWidget(self.subtitle)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: set, year, artist or number")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.show_list)
        box.addWidget(self.search)

        self.model = PrintingModel()
        self.view = QListView()
        self.view.setObjectName("Clear")
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setViewMode(QListView.ViewMode.IconMode)
        self.view.setResizeMode(QListView.ResizeMode.Adjust)
        self.view.setMovement(QListView.Movement.Static)
        self.view.setUniformItemSizes(True)
        self.view.setSpacing(4)
        self.view.setMouseTracking(True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setModel(self.model)
        self.view.setItemDelegate(PrintingDelegate(self))
        self.view.selectionModel().currentChanged.connect(lambda *_: self.show_preview())
        self.view.doubleClicked.connect(lambda _: self.take())
        self.message = Text("", "muted", wrap=True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.list_stack = QStackedWidget()
        self.list_stack.addWidget(self.view)
        self.list_stack.addWidget(self.message)
        list_card = Card(margins=(6, 6, 6, 6))
        list_card.body.addWidget(self.list_stack)

        preview = Card(margins=(20, 18, 20, 18))
        preview.setFixedWidth(320)
        self.picture = CardPicture(pictures, "normal")
        preview.body.setSpacing(4)
        preview.body.addWidget(self.picture)
        preview.body.addSpacing(8)
        self.set_line = Text("", wrap=True)
        self.set_line.setFont(theme.font(11, QFont.Weight.DemiBold))
        self.details = Text("", "muted", wrap=True)
        self.artist = Text("", "muted", wrap=True)
        for widget in (self.set_line, self.details, self.artist):
            preview.body.addWidget(widget)
        self.foil_toggle = Toggle(self.foil)
        self.foil_toggle.setToolTip("Show it in foil, in every deck")
        self.foil_toggle.setAccessibleName("Foil")
        self.foil_toggle.toggled.connect(self.foil_changed)
        self.foil_row = HBox(self.foil_toggle, Text("Foil"), None, spacing=10)
        preview.body.addSpacing(6)
        preview.body.addWidget(self.foil_row)
        preview.body.addStretch(1)
        middle = QWidget()
        row = QHBoxLayout(middle)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        row.addWidget(list_card, 1)
        row.addWidget(preview)
        box.addWidget(middle, 1)

        self.newest_button = Button("Show the newest")
        self.newest_button.setToolTip("Show its newest printing, now and when a newer one comes out")
        self.newest_button.clicked.connect(self.take_newest)
        cancel = Button("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = Button("Show this printing", "primary")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.take)
        box.addWidget(HBox(self.newest_button, None, cancel, self.ok, spacing=10))

        pictures.card_changed.connect(self.card_changed)
        pictures.picture_ready.connect(self.picture_ready)
        self.listening = True
        self.load()

    # What's known of the card

    def load(self):
        found = self.pictures.printings(self.name)
        if found is not None and not found.complete:
            self.pictures.want_every_page(self.name)
        self.all = list(found) if found is not None else []
        self.newest = found.newest() if found is not None else None
        if self.current is None:
            self.current = self.newest
        state = self.pictures.state(self.name)
        if found is None:
            self.subtitle.setText("Getting its printings from Scryfall…" if state == "waiting"
                                  else "")
        else:
            more = "" if found.complete else f" (of {found.total}; getting the rest…)"
            self.subtitle.setText(f"{plural(len(found), 'printing')}{more}, newest first · "
                                  "pictures from Scryfall")
        self.show_list()

    def card_changed(self, name):
        if name == self.name:
            self.load()

    def picture_ready(self):
        self.view.viewport().update()
        self.picture.update()

    def show_list(self):
        """The printings the search and the filter leave."""
        words = self.search.text().casefold().split()
        shown = [p for p in self.all if all(word in self.haystack(p) for word in words)]
        index = self.view.currentIndex()
        keep = index.data(PRINTING_ROLE) if index.isValid() else self.current
        self.model.set_printings(shown)
        state = self.pictures.state(self.name)
        if shown:
            self.list_stack.setCurrentWidget(self.view)
            row = max(0, self.model.row_of(keep))
            self.view.setCurrentIndex(self.model.index(row, 0))
            self.view.scrollTo(self.model.index(row, 0))
        else:
            self.list_stack.setCurrentWidget(self.message)
            if self.all:
                self.message.setText("No printings fit the search")
            elif state == "failed":
                self.message.setText(f"Couldn't get its printings from Scryfall: "
                                     f"{self.pictures.failed.get(self.name, '')}")
            elif state == "unknown":
                self.message.setText("Scryfall doesn't have this card")
            else:
                self.message.setText("Getting its printings from Scryfall…")
        self.show_preview()

    @staticmethod
    def haystack(printing):
        """What the search looks in."""
        year = str(printing.released.year) if printing.released else ""
        return " ".join((printing.set_name, printing.set_code, year, printing.artist,
                         printing.number, " ".join(printing.tags()),
                         "foil" if printing.foil else "")).casefold()

    def selected(self):
        index = self.view.currentIndex()
        if self.list_stack.currentWidget() is not self.view or not index.isValid():
            return None
        return index.data(PRINTING_ROLE)

    def show_preview(self):
        printing = self.selected()
        self.ok.setEnabled(printing is not None)
        self.newest_button.setEnabled(self.newest is not None or self.pictures.is_picked(self.name))
        if printing is None:
            self.picture.show_printing(None, name=self.name)
            for label in (self.set_line, self.details, self.artist):
                label.setText("")
            self.foil_row.hide()
            return
        self.picture.show_printing(printing, 0, self.name, foil=self.foil)
        # only a printing that comes both in foil and not has a choice to make
        self.foil_row.setVisible(printing.foil and not printing.foil_only)
        if self.foil_toggle.isChecked() != self.foil:
            self.foil_toggle.blockSignals(True)
            self.foil_toggle.setChecked(self.foil)
            self.foil_toggle.blockSignals(False)
        self.set_line.setText(f"{printing.set_name} ({printing.set_code}) · #{printing.number}")
        about = [nice_date(printing.released)] + printing.tags() + [printing.finish_text()]
        if printing == self.newest:
            about.append("Its newest printing")
        if printing == self.current:
            about.append("Shown now")
        self.details.setText(" · ".join(part for part in about if part))
        self.artist.setText(f"Illustrated by {printing.artist}" if printing.artist else "")

    def foil_changed(self, on):
        self.foil = on
        self.show_preview()

    # Picking

    def take(self):
        printing = self.selected()
        if printing is not None:
            self.choice = printing
            self.foil = self.foil and printing.foil
            self.accept()

    def take_newest(self):
        self.choice = None
        self.foil = self.foil and self.newest is not None and self.newest.foil
        self.accept()

    def done(self, result):
        if self.listening:  # done once, whether accepted or not
            self.listening = False
            self.pictures.card_changed.disconnect(self.card_changed)
            self.pictures.picture_ready.disconnect(self.picture_ready)
        super().done(result)
