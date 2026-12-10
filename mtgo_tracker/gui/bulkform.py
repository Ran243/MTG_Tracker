"""The form for several matches you add at once, played one after another:
the rounds of an event on paper, say. What they share is asked once (when
the first began, where they were played, the format, the saved deck you
played and a note), then each round has a row: the opponent (if you know
their name), their deck, the score and whether you were on the play in
game 1. A 2–1, 1–1 or 1–2 doesn't say who won game 1: picking one asks, in
a popup, which Skip (or closing it) leaves unsaid. Each round is an hour
after the one before, so they keep their order."""

import datetime as dt

from PySide6.QtCore import QDate, QDateTime, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QCompleter, QDialog, QGridLayout, QLineEdit, QVBoxLayout, QWidget

from ..edits import AddedMatch, tidy
from .matchform import SCORE_GAMES, SCORES, YourDeckPicker, picked_venue, venue_picker
from .namepicker import NamePicker
from .theme import theme
from .widgets import AskPopup, Button, Card, Combo, DateTimeEdit, HBox, ScrollPane, Text
from .wording import plural

NOT_KNOWN = "Not known"


class ScoreMenu(Combo):
    """A round's score. chosen sends one picked from its list (a click, or
    Enter there); stepped, one reached while the list is shut (the arrow
    keys, a letter, the wheel). box_text is what the box says instead of
    the score, if anything ("2–1, won game 1")."""

    chosen = Signal(int)
    stepped = Signal(int)
    box_text = ""  # here already for Qt, which asks for the box's text while it's being made

    def __init__(self, items):
        super().__init__(items)
        self.listed = False  # its list just shut, picking
        self.activated.connect(self.sort_out)

    def hidePopup(self):
        self.listed = True
        super().hidePopup()
        QTimer.singleShot(0, self.forget)  # shut without a pick

    def forget(self):
        self.listed = False

    def sort_out(self, index):
        (self.chosen if self.listed else self.stepped).emit(index)
        self.listed = False

    def initStyleOption(self, option):
        super().initStyleOption(option)
        if self.box_text:
            option.currentText = self.box_text


class RoundRow(QWidget):
    """One round: its number and when it began, the opponent (their name
    may be left out), their deck, the score and whether you were on the
    play. Picking a 2–1, 1–1 or 1–2 asks who won game 1, in a popup under
    the score (at once from its list; reached by keys or the wheel, once
    they rest there); the score shows the answer. Skip, or closing it,
    leaves that unsaid, and the round counts all the same. changed says
    something in it did; deck_named sends the name their deck was given;
    remove_requested asks for it to go."""

    changed = Signal()
    deck_named = Signal(str)
    remove_requested = Signal(object)

    PLAY_DRAW = [(NOT_KNOWN, ""), ("On the play", "play"), ("On the draw", "draw")]
    # the columns' widths, which the titles over them share
    WIDTHS = {"number": 26, "time": 46, "opponent": 176, "deck": 200, "result": 172,
              "play": 150, "remove": 30}  # result: room for "2–1, won game 1"
    SPACING = 10
    ASK_PAUSE = 700  # ms resting on a score reached by keys or the wheel before it asks
    QUESTION = "Did you win game 1?"
    ANSWERS = [("Won it", True, "W"), ("Lost it", False, "L"), ("Skip", None, "S")]

    def __init__(self, opponents, archetypes, colors=None, said=None):
        """colors(name): an archetype's colors; said: the colors said for new
        ones, shared by the rows (a dict)."""
        super().__init__()
        self.colors, self.said = colors, said if said is not None else {}
        self.number = Text("")
        self.number.setFont(theme.font(10, QFont.Weight.DemiBold))
        self.time = Text("", "muted")
        self.opponent = QLineEdit()
        self.opponent.setPlaceholderText("Their name, if known")
        names = QCompleter(opponents, self)
        names.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.opponent.setCompleter(names)
        self.opponent.textChanged.connect(lambda _: self.changed.emit())
        self.their_deck = self.archetype_picker(archetypes, "")
        self.result = ScoreMenu([("Result", "")] + [(score, score) for score in SCORES])
        self.result.setToolTip("The score: the games you won, then the games they won. A 2–1, "
                               "1–1 or 1–2 asks who won game 1, which you can skip")
        self.result.currentIndexChanged.connect(self.score_changed)
        self.waited = False  # whether the question waits for the keys to rest
        self.result.chosen.connect(lambda _: self.ask_soon(0))
        self.result.stepped.connect(lambda _: self.ask_soon(self.ASK_PAUSE))
        self.first_won = None  # whether you won game 1, as you said (None: not said)
        self.popup = None  # the question, while it's open
        self.asker = QTimer(self)
        self.asker.setSingleShot(True)
        self.asker.timeout.connect(self.ask_first)
        self.play = Combo(self.PLAY_DRAW)
        self.play.setToolTip("Whether you were on the play or the draw in game 1")
        self.remove = Button("", "icon")
        self.remove.setToolTip("Take this round out")
        self.remove.clicked.connect(lambda: self.remove_requested.emit(self))
        self.row = QGridLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setHorizontalSpacing(self.SPACING)
        for column, (key, widget) in enumerate(self.cells()):
            self.row.addWidget(widget, 0, column)
            widget.setFixedWidth(self.WIDTHS[key])
        self.score_changed()
        self.restyle()

    def cells(self):
        return [("number", self.number), ("time", self.time), ("opponent", self.opponent),
                ("deck", self.their_deck), ("result", self.result), ("play", self.play),
                ("remove", self.remove)]

    def restyle(self):
        self.remove.setIcon(theme.icon("remove", "ink2"))

    def archetype_picker(self, names, current):
        picker = NamePicker(NOT_KNOWN, names, current, colors=self.colors, asks_colors="archetype",
                            picked_colors=self.said)
        picker.combo.setToolTip("What their deck counts as, in every win rate")
        picker.combo.setMinimumContentsLength(8)
        picker.chosen.connect(lambda _: self.changed.emit())
        picker.chosen.connect(self.deck_named.emit)
        return picker

    def set_archetypes(self, names):
        """Have their deck's choices be names, keeping the one picked."""
        picker = self.archetype_picker(names, self.their_deck.name)
        picker.setFixedWidth(self.WIDTHS["deck"])
        self.row.replaceWidget(self.their_deck, picker)
        self.their_deck.hide()
        self.their_deck.deleteLater()
        self.their_deck = picker

    def show_place(self, number, when):
        """Show it as round number, begun at when."""
        self.number.setText(str(number))
        self.time.setText(f"{when:%H:%M}")
        self.time.setToolTip(f"Round {number} counts as begun at {when:%H:%M}")

    def score(self):
        """The score picked ("2–1"), or "" for none yet."""
        return self.result.currentData() or ""

    def options(self):
        """The score's games by whether you won game 1 ({} for no score yet)."""
        return SCORE_GAMES.get(self.score(), {})

    def asks_first(self):
        """Whether the score leaves who won game 1 to say: a 2–1, 1–1 or 1–2."""
        return len(self.options()) > 1

    def score_changed(self, _=None):
        """Show the score, with who won game 1 for one that doesn't say."""
        known = self.asks_first() and self.first_won is not None
        self.result.box_text = (f"{self.score()}, {'won' if self.first_won else 'lost'} game 1"
                                if known else "")
        self.result.update()
        if not self.asks_first():
            self.asker.stop()
        self.changed.emit()

    def ask_soon(self, pause):
        """Ask who won game 1 once pause (ms) is over, if the score doesn't say."""
        if self.asks_first():
            self.waited = pause > 0
            self.asker.start(pause)

    def ask_first(self):
        """Ask who won game 1, in a popup under the score: after a pause, only
        if the score still has the keyboard (Tab moved on: the round says
        what it needs instead)."""
        if (not self.asks_first() or self.popup is not None
                or (self.waited and self.window().focusWidget() is not self.result)):
            return
        popup = AskPopup(self.result, self.QUESTION, self.ANSWERS,
                         current=True if self.first_won is None else self.first_won)
        popup.answered.connect(self.first_said)
        popup.closed.connect(self.popup_closed)
        self.popup = popup
        popup.open_at()

    def first_said(self, won):
        self.first_won = won
        self.score_changed()

    def popup_closed(self):
        self.popup = None

    def games(self):
        """Its games as the score (and for a 2–1, 1–1 or 1–2, who won game 1)
        say ("WLW"; "??W" with that unsaid), or "" with no score yet."""
        options = self.options()
        if len(options) == 1:
            return next(iter(options.values()))
        return options.get(self.first_won, "")

    def play_draw(self):
        return self.play.currentData() or ""

    @property
    def empty(self):
        """Whether nothing was put in it, so it doesn't count."""
        return not (tidy(self.opponent.text()) or self.score() or self.their_deck.name
                    or self.play_draw())

    def missing(self):
        """What it needs before it can be a match (nothing, when empty)."""
        return [] if self.empty or self.games() else ["the result"]


class BulkMatchForm(QDialog):
    """Asks for several matches no log has at once, played one after
    another: what they share, then a row for each round. A row left empty
    doesn't count. Once it's accepted, matches() is what it was told: an
    AddedMatch for each round, each an hour after the one before.

    results has the names to pick from; the matches start with the saved
    deck you played deck with last (deck is one of your decks: the one the
    window shows, say), else the saved deck you played last. They start
    where the match you added last was played."""

    START_ROUNDS = 3
    MAX_ROUNDS = 30
    SHOWN_ROUNDS = 7  # the rounds shown before the list scrolls
    ROUND_GAP = dt.timedelta(hours=1)
    ROW_HEIGHT = 40

    def __init__(self, parent, results, deck=""):
        super().__init__(parent)
        self.results = results
        self.rounds = []
        self.said = {}  # the colors said for new archetypes, by any round's
        self.typed = []  # the new names their decks were given here, which every round offers
        self.added = []  # the AddedMatches, once it's accepted
        self.setWindowTitle("Add several matches")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(4)
        title = Text(self.windowTitle())
        title.setFont(theme.font(15, QFont.Weight.DemiBold, "display"))
        layout.addWidget(title)
        layout.addSpacing(14)
        layout.addWidget(self.build_shared(deck))
        layout.addSpacing(12)
        layout.addWidget(self.build_rounds(), 1)
        layout.addSpacing(16)
        self.hint = Text("", "muted")
        cancel = Button("Cancel")
        cancel.clicked.connect(self.reject)
        self.save = Button("Add matches", "primary")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        layout.addWidget(HBox(self.hint, None, cancel, self.save))
        for _ in range(self.START_ROUNDS):
            self.add_round(focus=False)
        theme.style_frame(self)
        self.check()

    # Building

    def build_shared(self, deck):
        card = Card(margins=(20, 16, 20, 16))
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(12)
        grid.setColumnMinimumWidth(0, 110)
        grid.setColumnStretch(1, 1)
        card.body.addLayout(grid)

        def row(index, title, control):
            name = Text(title)
            name.setFont(theme.font(10, QFont.Weight.DemiBold))
            grid.addWidget(name, index, 0, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(control, index, 1)

        self.when = DateTimeEdit()
        self.when.setMinimumWidth(190)
        now = dt.datetime.now()
        self.when.setDateTime(QDateTime(QDate(now.year, now.month, now.day), QTime(now.hour, 0)))
        self.when.dateTimeChanged.connect(lambda _: self.show_places())
        row(0, "First round", HBox(self.when, Text("Each next round an hour later", "muted"),
                                   None, spacing=12))
        self.venue = venue_picker(self.results.last_venue())
        row(1, "Played", HBox(self.venue, None))
        self.your_deck = YourDeckPicker(self.results, self.results.deck_to_start_with(deck))
        self.your_deck.chosen.connect(self.deck_changed)
        formats = self.results.format_names()
        self.format = NamePicker(NOT_KNOWN, formats, self.your_deck.choice().format
                                 or (formats[0] if formats else ""))
        self.format.chosen.connect(self.format_changed)
        row(2, "Format", self.format)
        row(3, "Your deck", self.your_deck)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("The event, say: every one of these matches gets it")
        row(4, "Note", self.notes)
        return card

    def build_rounds(self):
        card = Card(margins=(20, 14, 12, 14))
        card.body.setSpacing(8)
        titles = QWidget()
        heads = QGridLayout(titles)
        heads.setContentsMargins(0, 0, 0, 0)
        heads.setHorizontalSpacing(RoundRow.SPACING)
        for column, (key, title) in enumerate((
                ("number", "#"), ("time", "Time"), ("opponent", "Opponent"),
                ("deck", "Their deck"), ("result", "Result"), ("play", "Play or draw"),
                ("remove", ""))):
            label = Text(title, "muted")
            label.setFixedWidth(RoundRow.WIDTHS[key])
            heads.addWidget(label, 0, column)
        card.body.addWidget(HBox(titles, None))
        self.pane = ScrollPane()
        self.list = QVBoxLayout(self.pane.body)
        self.list.setContentsMargins(0, 0, 8, 0)
        self.list.setSpacing(4)
        self.list.addStretch(1)
        card.body.addWidget(self.pane, 1)
        self.add_button = Button("Add a round", "link")
        self.add_button.setToolTip("Another row, for one more match")
        self.add_button.clicked.connect(lambda: self.add_round())
        card.body.addWidget(HBox(self.add_button, None))
        return card

    # The rounds

    def add_round(self, focus=True):
        if len(self.rounds) >= self.MAX_ROUNDS:
            return None
        row = RoundRow(self.results.opponents(), self.archetype_choices(self.format.name),
                       self.results.archetype_colors().get, self.said)
        row.setFixedHeight(self.ROW_HEIGHT)
        row.changed.connect(self.check)
        row.deck_named.connect(self.deck_named)
        row.remove_requested.connect(self.remove_round)
        self.rounds.append(row)
        self.list.insertWidget(len(self.rounds) - 1, row)
        self.rounds_changed()
        if focus:
            row.opponent.setFocus()
            QTimer.singleShot(0, lambda: self.pane.ensureWidgetVisible(row))
        return row

    def remove_round(self, row):
        if row not in self.rounds or len(self.rounds) == 1:
            return
        self.rounds.remove(row)
        self.list.removeWidget(row)
        row.hide()
        row.deleteLater()
        self.rounds_changed()

    def rounds_changed(self):
        """Number them again, and fit the list to them."""
        self.show_places()
        shown = min(len(self.rounds), self.SHOWN_ROUNDS)
        self.pane.setFixedHeight(shown * (self.ROW_HEIGHT + self.list.spacing()))
        for row in self.rounds:
            row.remove.setEnabled(len(self.rounds) > 1)
        self.add_button.setEnabled(len(self.rounds) < self.MAX_ROUNDS)
        self.check()

    def show_places(self):
        start = self.start()
        for i, row in enumerate(self.rounds):
            row.show_place(i + 1, start + i * self.ROUND_GAP)

    def start(self):
        date, time = self.when.date(), self.when.time()
        return dt.datetime(date.year(), date.month(), date.day(), time.hour(), time.minute())

    # Keeping it consistent

    def deck_changed(self, name):
        """A deck's format, when it has one, is the matches'."""
        found = self.your_deck.choice().format
        if found:
            self.format.take(found)

    def format_changed(self, name):
        """Their decks' choices are the archetypes of the format."""
        names = self.archetype_choices(name)
        for row in self.rounds:
            row.set_archetypes(names)

    def archetype_choices(self, format_name):
        """Their decks' choices: the format's archetypes, then the new names
        typed here."""
        names = list(self.results.archetype_names(format_name))
        return names + [name for name in self.typed if name not in names]

    def deck_named(self, name):
        """A round's their deck was named (or its colors said): every round
        offers a new name, with the colors said for it."""
        if not name or name in self.results.archetype_names(self.format.name):
            return
        if name not in self.typed:
            self.typed.append(name)
        for row in self.rounds:
            row.their_deck.add_name(name)

    def filled(self):
        return [row for row in self.rounds if not row.empty]

    def problems(self):
        """What it still needs before it can add them: "Round 2 needs the result"."""
        if not self.filled():
            return ["Needs a round with its result"]
        return [f"Round {i} needs {' and '.join(row.missing())}"
                for i, row in enumerate(self.rounds, 1) if row.missing()]

    def check(self):
        problems = self.problems()
        count = len(self.filled())
        self.save.setEnabled(not problems)
        self.save.setText(f"Add {plural(count, 'match')}" if count > 1 else
                          "Add match" if count else "Add matches")
        more = f" (and {plural(len(problems) - 1, 'other round')})" if len(problems) > 1 else ""
        self.hint.setText(problems[0] + more if problems else "")

    def accept(self):
        if self.problems():
            return
        try:
            self.added = self.made()
        except ValueError as exc:  # the form shouldn't let one through, but say so if it does
            self.hint.setText(f"Can't add them: {exc}")
            return
        super().accept()

    # What it was told

    def made(self):
        """An AddedMatch for each round filled in. Raises ValueError."""
        start = self.start()
        choice = self.your_deck.choice()
        shared = dict(format=self.format.name, your_deck=self.results.default_name(choice.deck),
                      your_list=choice.saved_deck, notes=self.notes.text(),
                      venue=picked_venue(self.venue))
        return [AddedMatch(start + i * self.ROUND_GAP, row.opponent.text(), row.games(),
                           row.play_draw(), opp_archetype=row.their_deck.name,
                           opp_colors=row.their_deck.chosen_colors(), **shared)
                for i, row in enumerate(self.rounds) if not row.empty]

    def matches(self):
        """The AddedMatches it was told, once it's accepted."""
        return list(self.added)
