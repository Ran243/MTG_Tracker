"""The forms for deck lists as text: importing one as a deck of yours
(DeckImportForm: pasted, or opened from a .txt or MTGO .dek file) and
exporting one (DeckExportForm: copied, or saved as a file MTGO, Arena and the
deck sites read)."""

import datetime as dt
import os
import re

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit,
                               QMessageBox, QPlainTextEdit, QVBoxLayout)

from ..decktext import DeckListError, DeckText
from ..edits import ImportedDeck, tidy
from .theme import theme
from .widgets import Button, Card, Combo, ElidedLabel, HBox, Text
from .wording import plural, tip_text

NO_FORMAT = "No format"


def list_summary(main, side):
    """ "60 cards · 15 in the sideboard", from the copies of each."""
    text = plural(main, "card")
    return f"{text} · {side} in the sideboard" if side else text


def list_text(deck_list):
    """A DeckList as text MTGO, Arena and the deck sites read (see DeckText.write)."""
    return DeckText.write([(card.copies, card.name) for card in deck_list.main],
                          [(card.copies, card.name) for card in deck_list.side])


def file_name_for(name):
    """A file name for a deck: its name without what Windows won't have in one."""
    return " ".join(re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", name).split()).strip(" .") or "deck"


class DeckForm(QDialog):
    """What both forms have: a title over a line of text, a card with the
    list in it, and a row of buttons under it with a hint before them."""

    def __init__(self, parent, title, about, folder=""):
        super().__init__(parent)
        self.folder = folder  # where opening or saving a file starts
        self.setWindowTitle(title)
        self.setMinimumWidth(620)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24, 20, 24, 20)
        self.box.setSpacing(4)
        heading = Text(title)
        heading.setFont(theme.font(15, QFont.Weight.DemiBold, "display"))
        self.box.addWidget(heading)
        self.box.addWidget(Text(about, "muted", wrap=True))
        self.box.addSpacing(14)
        self.card = Card(margins=(20, 18, 20, 18))
        self.box.addWidget(self.card, 1)
        self.text = QPlainTextEdit()
        self.text.setObjectName("DeckText")
        self.text.setFont(theme.font(10, family="mono"))
        self.text.setMinimumHeight(260)
        self.text.setTabChangesFocus(True)
        self.card.body.addWidget(self.text, 1)
        self.box.addSpacing(16)
        self.hint = ElidedLabel("", "muted")  # shortened, the whole of it in its tooltip

    def add_buttons(self, *buttons):
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.hint, 1)
        for button in buttons:
            row.addWidget(button)
        self.box.addLayout(row)
        theme.style_frame(self)

    def say(self, text, tip=""):
        self.hint.setText(text)
        self.hint.setToolTip(tip_text(tip or text) if text else "")


class DeckImportForm(DeckForm):
    """Asks for a deck list to import, pasted or opened from a file, with the
    name it goes by and its format. Once it's accepted, deck() is it, as an
    ImportedDeck.

    taken: the names of your saved and imported decks, which it can't have
    (case ignored); formats: the formats to pick from, the one to start with
    first; folder: where Open a file starts."""

    PLACEHOLDER = ("Paste a deck list: a line per card, like 4 Lightning Bolt, and the "
                   "sideboard after a blank line or a Sideboard line, the way MTGO, Arena and "
                   "the deck sites write it.")
    FILES = "Deck lists (*.txt *.dek *.dec *.dck);;All files (*)"

    def __init__(self, parent, taken=(), formats=(), folder=""):
        super().__init__(parent, "Import a deck",
                         "For a deck MTGO doesn't keep: one you play on paper, say. From the "
                         "update it starts, it counts like your saved decks: in its archetype, in "
                         "the deck stats, and for the matches you add with it.", folder)
        self.taken = {tidy(name).casefold() for name in taken}
        self.parsed = DeckText.read("")
        self.offered = ""  # the name the list or its file gave, while the name is still that
        self.text.setPlaceholderText(self.PLACEHOLDER)
        self.text.textChanged.connect(self.text_changed)
        self.open_button = Button("Open a file…")
        self.open_button.setToolTip("Read a deck list from a file: a .txt one, or an MTGO .dek")
        self.open_button.clicked.connect(self.pick_file)
        self.summary = Text("No cards yet", "muted")
        self.card.body.addWidget(HBox(self.open_button, None, self.summary))
        self.card.body.addSpacing(6)
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(12)
        grid.setColumnMinimumWidth(0, 90)
        grid.setColumnStretch(1, 1)
        self.name = QLineEdit()
        self.name.setPlaceholderText("What to call it")
        self.name.textChanged.connect(self.check)
        self.format = Combo([(name, name) for name in formats if name] + [(NO_FORMAT, "")])
        self.format.setToolTip("The format it's for: its archetype is found by that format's "
                               "rules")
        for row, (label, field) in enumerate((("Name", self.name), ("Format", self.format))):
            grid.addWidget(Text(label, "muted"), row, 0)
            grid.addWidget(field, row, 1)
        self.card.body.addLayout(grid)
        cancel = Button("Cancel")
        cancel.clicked.connect(self.reject)
        self.save = Button("Import deck", "primary")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        self.add_buttons(cancel, self.save)
        self.check()

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a deck list", self.folder, self.FILES)
        if path:
            self.load_file(path)

    def load_file(self, path):
        """Fill the list in from a file, and the name from its own or the
        file's; False, having said why, if it can't be read."""
        try:
            text = DeckText.file_text(path)
        except (OSError, DeckListError) as exc:
            QMessageBox.warning(self, self.windowTitle(), f"Couldn't read {path}:\n{exc}")
            return False
        self.folder = os.path.dirname(path)
        self.text.setPlainText(text)
        if not self.parsed.name:
            self.offer_name(os.path.splitext(os.path.basename(path))[0])
        return True

    def text_changed(self):
        self.parsed = DeckText.read(self.text.toPlainText())
        if self.parsed.name:
            self.offer_name(self.parsed.name)
        self.check()

    def offer_name(self, name):
        """Have the deck go by a name its list or file gave, unless you've
        given it one of your own."""
        if tidy(self.name.text()) in ("", self.offered):
            self.offered = tidy(name)
            self.name.setText(self.offered)

    def problem(self):
        """Why it can't be imported as it is, or ""."""
        name = tidy(self.name.text())
        if not self.parsed.decklist.main:
            return ("Paste a deck list, or open a file" if not self.text.toPlainText().strip()
                    else "It has no main deck")
        if not name:
            return "Give it a name"
        if name.casefold() in self.taken:
            return f"You have a deck called {name} already"
        return ""

    def check(self):
        decklist = self.parsed.decklist
        side = sum(decklist.side.values())
        self.summary.setText(list_summary(decklist.size, side) if decklist.size or side
                             else "No cards yet")
        problem = self.problem()
        lines = self.parsed.problems
        if problem or not lines:
            self.say(problem)
        else:
            more = f" (and {plural(len(lines) - 1, 'other line')})" if len(lines) > 1 else ""
            self.say(f"Left out {lines[0]}{more}", "Left out, as they aren't cards:\n"
                     + "\n".join(lines[:12]) + ("\n…" if len(lines) > 12 else ""))
        self.save.setEnabled(not problem)

    def accept(self):
        if not self.problem():
            super().accept()

    def deck(self):
        """The deck to import (an ImportedDeck), imported now."""
        return ImportedDeck(tidy(self.name.text()), self.format.currentData() or "",
                            dt.datetime.now().replace(second=0, microsecond=0),
                            self.parsed.decklist)


class DeckExportForm(DeckForm):
    """A deck list as text to take elsewhere: copied, or saved as a file.
    deck_list: a DeckList; folder: where Save as starts."""

    FILES = "Deck lists (*.txt)"
    COPIED_MS = 1600  # how long Copy says it did

    def __init__(self, parent, deck_list, folder=""):
        super().__init__(parent, f"Export {deck_list.name}",
                         "Its list as MTGO, Arena and the deck sites read it: a line per card, "
                         "and the sideboard after the blank line.", folder)
        self.deck_list = deck_list
        self.list = list_text(deck_list)
        self.saved = ""  # the file it was saved as last
        self.text.setReadOnly(True)
        self.text.setPlainText(self.list)
        self.card.body.addWidget(HBox(None, Text(list_summary(deck_list.size, deck_list.side_size),
                                                 "muted")))
        self.copy = Button("Copied", "primary")
        self.copy.ensurePolished()
        self.copy.setMinimumWidth(self.copy.sizeHint().width())  # room to say it did
        self.copy.setText("Copy")
        self.copy.setToolTip("Copy the list, to paste it into MTGO, Arena or a deck site")
        self.copy.clicked.connect(self.copy_list)
        self.save = Button("Save as…")
        self.save.setToolTip("Save the list as a text file")
        self.save.clicked.connect(self.pick_file)
        close = Button("Close")
        close.clicked.connect(self.accept)
        self.copied = QTimer(self)
        self.copied.setSingleShot(True)
        self.copied.setInterval(self.COPIED_MS)
        self.copied.timeout.connect(lambda: self.copy.setText("Copy"))
        self.add_buttons(close, self.save, self.copy)
        self.copy.setFocus()

    def copy_list(self):
        QGuiApplication.clipboard().setText(self.list)
        self.copy.setText("Copied")
        self.copied.start()
        self.say(f"Copied the list of {self.deck_list.name}")

    def pick_file(self):
        start = os.path.join(self.folder, file_name_for(self.deck_list.name) + ".txt")
        path, _ = QFileDialog.getSaveFileName(self, "Save the deck list", start, self.FILES)
        if path:
            self.save_to(path)

    def save_to(self, path):
        """Save the list as a file; False, having said why, if it can't be."""
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.list)
        except OSError as exc:
            QMessageBox.warning(self, self.windowTitle(), f"Couldn't save {path}:\n{exc}")
            return False
        self.folder = os.path.dirname(path)
        self.saved = path
        self.say(f"Saved it as {os.path.basename(path)}", path)
        return True
