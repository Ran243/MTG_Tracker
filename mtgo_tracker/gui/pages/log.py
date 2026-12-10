"""The log page: what mtgo_scraper.py printed during the last update."""

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QVBoxLayout

from ..theme import theme
from ..widgets import Card
from .base import Page


class LogPage(Page):
    key, title = "log", "Log"
    fixed_note = "What mtgo_scraper.py printed during the last update"

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = Card(margins=(4, 4, 4, 4))
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(theme.font(9.5, family="mono"))
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setPlaceholderText("Nothing yet. When you press Update results, what "
                                     "mtgo_scraper.py prints shows up here.")
        card.body.addWidget(self.text)
        layout.addWidget(card)

    def begin(self, command):
        self.text.setPlainText(f"> {command}\n\n")

    def add(self, text):
        cursor = self.text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        self.text.setTextCursor(cursor)
        self.text.ensureCursorVisible()
