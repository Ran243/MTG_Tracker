"""The header's period menu: how far back the data pages look, so many days
or all time, or a range of days of your own. Custom range…, last in the
menu, asks for that range's first and last day in a panel that drops down
from it, and the menu shows the range picked as its dates."""

import datetime as dt

from PySide6.QtCore import QDate, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QPushButton, QStyle,
                               QStyleOptionComboBox, QVBoxLayout)

from .data import Scope
from .theme import theme
from .widgets import Button, Combo, DateEdit, HBox, Text, drop_spot, quietly
from .wording import plural, tip_text


class RangePopup(QFrame):
    """A range of days to show, asked for under a box (its anchor): its
    first and last day, each a date field with a calendar, and how many days
    that is (a first day moved past the last takes the last along, and the
    other way round). Show, or Enter, sends chosen with the two days
    (dt.date) and closes it; Cancel, Escape or a click elsewhere just closes
    it. closed says it closed, either way."""

    chosen = Signal(object, object)
    closed = Signal()
    GAP = 4  # between the box and it

    def __init__(self, anchor, first, last):
        # not a combo box's own: style sheets pass over a frame there, taking it for its list
        owner = anchor.parentWidget() if isinstance(anchor, QComboBox) else anchor
        super().__init__(owner, Qt.WindowType.Popup)
        self.setObjectName("RangePopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.anchor = anchor
        title = Text("Custom range")
        title.setFont(theme.font(10, QFont.Weight.DemiBold))
        self.first, self.last = DateEdit(), DateEdit()
        for field, day, name in ((self.first, first, "The range's first day"),
                                 (self.last, last, "The range's last day")):
            field.setDate(QDate(day.year, day.month, day.day))
            field.setAccessibleName(name)
            field.setToolTip(name)
        self.first.dateChanged.connect(self.first_changed)
        self.last.dateChanged.connect(self.last_changed)
        self.length = Text("", "muted")
        cancel = Button("Cancel")
        cancel.clicked.connect(self.close)
        self.show_button = Button("Show", "primary")
        self.show_button.setToolTip("Show the matches of these days on every page (Enter)")
        self.show_button.clicked.connect(self.choose)
        self.buttons = (cancel, self.show_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(HBox(Text("From"), self.first, Text("to"), self.last, None, spacing=8))
        layout.addWidget(HBox(self.length, None, cancel, self.show_button, spacing=8))
        self.show_length()

    def days(self):
        """The first and last day (dt.date) it has."""
        return self.first.date().toPython(), self.last.date().toPython()

    def first_changed(self, date):
        if date > self.last.date():
            quietly(self.last, lambda: self.last.setDate(date))
        self.show_length()

    def last_changed(self, date):
        if date < self.first.date():
            quietly(self.first, lambda: self.first.setDate(date))
        self.show_length()

    def show_length(self):
        self.length.setText(plural(self.first.date().daysTo(self.last.date()) + 1, "day"))

    def open_at(self):
        """Show it under its anchor, their right edges in line (over it, if
        the screen has no room under), the keyboard on the first day."""
        anchor = self.anchor
        room = (anchor.screen() or QApplication.primaryScreen()).availableGeometry()
        size = self.sizeHint()
        corner = anchor.mapToGlobal(QPoint(anchor.width() - size.width(), 0))
        spot, _ = drop_spot(QRect(corner, QSize(size.width(), anchor.height())), size, room,
                            self.GAP)
        self.setGeometry(spot)
        self.show()
        self.first.setFocus(Qt.FocusReason.PopupFocusReason)

    def choose(self):
        self.chosen.emit(*self.days())
        self.close()

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = self.focusWidget()
            if isinstance(focused, QPushButton) and focused in self.buttons:
                focused.click()
            else:
                self.choose()  # from a date field too: it lets Enter go by
        elif key == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)


class PeriodMenu(Combo):
    """The period the data pages look at (show_scope shows a Scope's):
    days_chosen sends one of so many days (0 for all time) picked;
    Custom range… asks for a range of days (RangePopup), and range_chosen
    sends its first and last day (dt.date). With a range picked the box
    shows its dates, and picking Custom range… again changes them; with the
    question dropped, the menu shows the period it had."""

    days_chosen = Signal(int)
    range_chosen = Signal(object, object)
    CUSTOM_TEXT = "Custom range…"
    TIP = "How far back the pages look: so many days, all time, or a range of days you pick"
    WIDTH = 160  # at least
    box_text = ""  # what the box says instead of its item's text; Qt asks while it's made

    def __init__(self):
        super().__init__(Scope.PERIODS)
        self.insertSeparator(self.count())
        self.addItem(self.CUSTOM_TEXT, Scope.CUSTOM)
        self.setMinimumWidth(self.WIDTH)
        self.setToolTip(self.TIP)
        self.scope = None  # the Scope whose period it shows
        self.popup = None  # the RangePopup asking, while one is
        self.currentIndexChanged.connect(self.index_changed)
        self.activated.connect(self.item_activated)

    def index_changed(self, index):
        days = self.itemData(index)
        if days == Scope.CUSTOM:
            QTimer.singleShot(0, self.ask_range)  # once its list has shut
        elif days is not None:
            self.days_chosen.emit(days)

    def item_activated(self, index):
        if self.itemData(index) == Scope.CUSTOM:  # picked again, say, to change the range
            QTimer.singleShot(0, self.ask_range)

    def start_span(self):
        """The days the question starts from: the range picked last, else
        the period's days up to today (from the first match, for all time)."""
        today = dt.date.today()
        scope = self.scope
        if scope is not None and scope.custom:
            return scope.custom
        if scope is not None and scope.days > 0:
            return today - dt.timedelta(days=scope.days - 1), today
        first = scope.period_matches.first if scope is not None else None
        return (min(first.date(), today) if first else today - dt.timedelta(days=29)), today

    def ask_range(self):
        if self.popup is not None or self.itemData(self.currentIndex()) != Scope.CUSTOM:
            return
        self.popup = RangePopup(self, *self.start_span())
        self.popup.chosen.connect(self.range_chosen.emit)
        self.popup.closed.connect(self.popup_closed)
        self.popup.open_at()

    def popup_closed(self):
        self.popup = None
        if self.scope is not None:
            self.show_scope(self.scope)  # the range chosen, if one was; else what it had

    def show_scope(self, scope):
        """Show a Scope's period: a range of days as its dates."""
        self.scope = scope
        index = max(0, self.findData(scope.days))
        self.box_text = scope.label if scope.span else ""
        self.setToolTip(tip_text(f"{scope.label} ({plural(scope.span_days, 'day')}). Pick "
                                 f"{self.CUSTOM_TEXT} again to change the days" if scope.span
                                 else self.TIP))
        if self.currentIndex() != index:
            quietly(self, lambda: self.setCurrentIndex(index))
        self.updateGeometry()
        self.update()

    def initStyleOption(self, option):
        super().initStyleOption(option)
        if self.box_text:
            option.currentText = self.box_text

    def text_width(self):
        """How wide the box is with its range's dates in full (0 with no range)."""
        if not self.box_text:
            return 0
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        option.rect = QRect(0, 0, 400, max(self.height(), 30))
        field = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                            QStyle.SubControl.SC_ComboBoxEditField, self)
        return self.fontMetrics().horizontalAdvance(self.box_text) + 4 + 400 - field.width()

    def sizeHint(self):
        size = super().sizeHint()
        return QSize(max(size.width(), self.text_width()), size.height())

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        return QSize(max(size.width(), self.text_width()), size.height())
