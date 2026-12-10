"""The form for a match you add yourself, or change: when it was, where it
was played (online or on paper), against whom, the score and how game 1
went (who won it, if you say, and who was on the play), the format, the
saved deck you played and their deck. The form for several at once
(bulkform) asks the same way."""

import datetime as dt

from PySide6.QtCore import QDate, QDateTime, Qt, QTime, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QComboBox, QCompleter, QDialog, QGridLayout, QHBoxLayout,
                               QLineEdit, QVBoxLayout, QWidget)

from ..edits import AddedMatch
from ..history import ONLINE, PAPER
from .namepicker import NamePicker
from .theme import theme
from .widgets import Button, Card, DateTimeEdit, ElidedLabel, HBox, Segments, Text
from .wording import tip_text

VENUES = [("Online", ONLINE), ("Paper", PAPER)]  # where a match was played, as the forms ask
NOT_KNOWN = "Not known"
SCORES = ["2–0", "2–1", "1–1", "1–2", "0–2", "1–0", "0–1"]  # the games you won first
# each score's games, by whether you won game 1, and (None) with that not said: then
# games 1 and 2 are ??, one won and one lost (a score that says who won it has one)
SCORE_GAMES = {"2–0": {True: "WW"}, "2–1": {True: "WLW", False: "LWW", None: "??W"},
               "1–1": {True: "WL", False: "LW", None: "??"},
               "1–2": {True: "WLL", False: "LWL", None: "??L"}, "0–2": {False: "LL"},
               "1–0": {True: "W"}, "0–1": {False: "L"}}


def venue_picker(venue):
    """The choice of where a match was played, venue picked."""
    picker = Segments([label for label, _ in VENUES])
    picker.set_index(next((i for i, (_, value) in enumerate(VENUES) if value == venue),
                          len(VENUES) - 1))
    picker.setToolTip("Where you played it: online (on MTGO, say) or on paper. The menu at "
                      "the top of the pages can show either alone.")
    return picker


def picked_venue(picker):
    return VENUES[max(0, picker.index())][1]


class YourDeckPicker(QWidget):
    """Which of your saved decks you played a match with, picked from them
    (or typed in: a paper deck that isn't one, say), with the deck it counts
    toward beside it. The saved deck is what ties the match to its deck,
    whatever that deck goes by later. name is the one picked ("" for none)
    and choice() what that means (a data.DeckChoice); chosen sends name when
    it changes."""

    chosen = Signal(str)

    TIP = ("The saved deck you played it with. The match counts toward the archetype that "
           "deck is in; type a name for a deck that isn't one of your saved decks")
    OWN = "A deck of its own"
    OWN_TIP = "Not one of your saved decks, so it counts as a deck of its own (a paper deck, say)"

    def __init__(self, results, current=""):
        super().__init__()
        self.results = results
        self.picker = NamePicker(NOT_KNOWN, results.saved_deck_names(), current,
                                 known=results.deck_names_known(),
                                 colors=results.saved_deck_colors)
        self.picker.combo.setToolTip(tip_text(self.TIP))
        # as wide as its share of the row, not as its longest name (it shortens those)
        self.picker.combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.picker.combo.setMinimumContentsLength(12)
        self.picker.chosen.connect(self.picked)
        self.note = ElidedLabel("", "muted")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self.picker, 3)
        layout.addWidget(self.note, 2)
        self.show_note()

    @property
    def name(self):
        return self.picker.name

    def choice(self):
        return self.results.deck_choice(self.name)

    def picked(self, name):
        self.show_note()
        self.chosen.emit(name)

    def show_note(self):
        """Say what the deck picked counts toward."""
        choice = self.choice()
        if not choice.deck:
            text, tip = "", ""
        elif choice.saved_deck:
            text = tip = f"Counts toward {choice.deck}"
        else:
            text, tip = self.OWN, self.OWN_TIP
        self.note.setText(text)
        self.note.setToolTip(tip_text(tip) if tip else "")


class MatchForm(QDialog):
    """Asks for a match no log has, or for changes to one you added (match,
    its MatchResult). Once it's accepted, match() is what it was told. A new
    match starts where the one you added last was played (online or paper).

    results has the names to pick from; a new match starts with the saved
    deck you played deck with last (deck is one of your decks: the one the
    window shows, say), else the saved deck you played last."""

    SCORES = SCORES
    GAMES = SCORE_GAMES
    WON, LOST, UNTOLD = range(3)  # game 1's result, as its segments have it
    PLAY_DRAW = [("On the play", "play"), ("On the draw", "draw"), ("Not known", "")]
    NOT_KNOWN = NOT_KNOWN

    def __init__(self, parent, results, match=None, deck=""):
        super().__init__(parent)
        self.results = results
        self.old = match.added if match is not None else None  # the AddedMatch it changes
        self.kept_games = ""  # games no score here shows, kept unless a score is picked
        self.setWindowTitle("Change a match you added" if self.old else "Add a match")
        self.setMinimumWidth(680)  # room for your deck and what it counts toward, side by side
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(4)
        title = Text(self.windowTitle())
        title.setFont(theme.font(15, QFont.Weight.DemiBold, "display"))
        layout.addWidget(title)
        layout.addSpacing(14)
        card = Card(margins=(20, 18, 20, 18))
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(20)
        self.grid.setVerticalSpacing(12)
        self.grid.setColumnMinimumWidth(0, 90)
        self.grid.setColumnStretch(1, 1)
        card.body.addLayout(self.grid)
        layout.addWidget(card)
        self.build(match, deck)
        layout.addSpacing(16)
        self.hint = Text("", "muted")
        cancel = Button("Cancel")
        cancel.clicked.connect(self.reject)
        self.save = Button("Save changes" if self.old else "Add match", "primary")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        layout.addWidget(HBox(self.hint, None, cancel, self.save))
        theme.style_frame(self)
        self.check()

    def build(self, match, deck):
        old = self.old
        self.when = DateTimeEdit()
        self.when.setMinimumWidth(190)
        start = old.when if old else dt.datetime.now()
        self.when.setDateTime(QDateTime(QDate(start.year, start.month, start.day),
                                        QTime(start.hour, start.minute)))
        self.row(0, "When", HBox(self.when, None))
        self.venue = venue_picker(old.venue if old else self.results.last_venue())
        self.row(1, "Played", HBox(self.venue, None))

        self.opponent = QLineEdit(old.opponent if old else "")
        self.opponent.setPlaceholderText("Their name, if you know it")
        names = QCompleter(self.results.opponents(), self)
        names.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.opponent.setCompleter(names)
        self.opponent.textChanged.connect(lambda _: self.check())
        self.row(2, "Opponent", self.opponent)

        self.score = Segments(self.SCORES)
        self.score.changed.connect(self.score_changed)
        self.kept_note = Text("", "muted")
        self.row(3, "Score", HBox(self.score, self.kept_note, None, spacing=12))
        self.game1 = Segments(["Won", "Lost", NOT_KNOWN])
        self.game1.changed.connect(lambda _: self.check())
        self.game1.setToolTip("Who won game 1, if you know (a 2–1, 1–1 or 1–2 score doesn't "
                              "say): the match counts either way")
        self.play = Segments([label for label, _ in self.PLAY_DRAW])
        self.play.setToolTip("Whether you were on the play or the draw in game 1")
        self.row(4, "Game 1", HBox(self.game1, self.play, None, spacing=12))
        self.show_games(old.games if old else "")
        self.play.set_index(next(i for i, (_, value) in enumerate(self.PLAY_DRAW)
                                 if value == (old.play_draw if old else "")))

        if match is not None:  # its saved deck, if that's still one of yours; else its deck
            kept = old.your_list if old else ""
            self.start_deck = (kept if kept and self.results.deck_counting(kept) is not None
                               else match.deck_key)
        else:
            self.start_deck = self.results.deck_to_start_with(deck)
        self.your_deck = YourDeckPicker(self.results, self.start_deck)
        self.your_deck.chosen.connect(self.deck_changed)
        formats = self.results.format_names()
        start_format = (old.format if old else
                        self.your_deck.choice().format or (formats[0] if formats else ""))
        if match is not None and not start_format:
            start_format = match.format  # the format of its deck
        self.format = NamePicker(self.NOT_KNOWN, formats, start_format)
        self.format.chosen.connect(self.format_changed)
        self.row(5, "Format", self.format)
        self.row(6, "Your deck", self.your_deck)
        theirs = old.opp_archetype if old else ""
        said = {theirs: old.opp_colors} if theirs and old.opp_colors else {}  # to change
        self.their_deck = self.archetype_picker(start_format, theirs, said)
        self.row(7, "Their deck", self.their_deck)

        self.notes = QLineEdit(old.notes if old else "")
        self.notes.setPlaceholderText("Anything to remember about it")
        self.row(8, "Note", self.notes)

    def row(self, index, title, control):
        name = Text(title)
        name.setFont(theme.font(10, QFont.Weight.DemiBold))
        self.grid.addWidget(name, index, 0, Qt.AlignmentFlag.AlignVCenter)
        self.grid.addWidget(control, index, 1)

    def archetype_picker(self, format_name, current, said):
        """Their deck's drop-down: the format's archetypes with their colors,
        asking a new one's; said, the colors said for new ones (shared by the
        drop-downs of every format)."""
        picker = NamePicker(self.NOT_KNOWN, self.results.archetype_names(format_name), current,
                            colors=self.results.archetype_colors().get, asks_colors="archetype",
                            picked_colors=said)
        picker.combo.setToolTip("What their deck counts as, in every win rate")
        return picker

    # Keeping it consistent

    def show_games(self, games):
        """Show games ("WLW"; "??W" for a 2–1 not saying who won game 1) on the
        score and game 1 buttons; ones they can't show (a hand-typed 3–2, say)
        are kept as they are unless a score is picked."""
        split = games.count("?") // 2  # games 1 and 2, won one each, when ??
        score = f"{games.count('W') + split}–{games.count('L') + split}"
        options = self.GAMES.get(score, {})
        if games and games in options.values():
            self.score.set_index(self.SCORES.index(score))
            self.game1.set_index(self.UNTOLD if games[0] == "?" else
                                 self.WON if games[0] == "W" else self.LOST)
            self.game1.setEnabled(len(options) > 1)
            return
        self.score.clear()
        self.game1.clear()
        self.game1.setEnabled(False)
        self.kept_games = games
        self.kept_note.setText(f"{score}, kept as {games}" if games else "")

    def score_changed(self, index):
        options = self.GAMES[self.SCORES[index]]
        if len(options) == 1:  # the score says who won game 1
            self.game1.set_index(self.WON if next(iter(options)) else self.LOST)
            self.game1.setEnabled(False)
        else:
            if not self.game1.isEnabled():  # what was shown followed the score: not said yet
                self.game1.set_index(self.UNTOLD)
            self.game1.setEnabled(True)
        self.kept_games = ""
        self.kept_note.setText("")
        self.check()

    def deck_changed(self, name):
        """A deck's format, when it has one, is the match's."""
        found = self.your_deck.choice().format
        if found:
            self.format.take(found)

    def format_changed(self, name):
        """Their deck's choices are the archetypes of the format."""
        picker = self.archetype_picker(name, self.their_deck.name, self.their_deck.picked_colors)
        self.grid.replaceWidget(self.their_deck, picker)
        self.their_deck.hide()
        self.their_deck.deleteLater()
        self.their_deck = picker

    def games(self):
        """The games as the form has them ("WLW"), or "" when it can't tell yet."""
        index = self.score.index()
        if index < 0:
            return self.kept_games
        options = self.GAMES[self.SCORES[index]]
        if len(options) == 1:
            return next(iter(options.values()))
        first = self.game1.index()
        return options[True if first == self.WON else False if first == self.LOST else None]

    def missing(self):
        """What it still needs before it can be saved: a score (who won game
        1 can go unsaid)."""
        return [] if self.games() else ["the score"]

    def check(self):
        missing = self.missing()
        self.save.setEnabled(not missing)
        self.hint.setText(f"Needs {' and '.join(missing)}" if missing else "")

    def accept(self):
        if not self.missing():
            super().accept()

    # What it was told

    def match(self):
        """The match as the form has it: an AddedMatch (the same match, id and
        all, when it's one you're changing). It has the saved deck picked,
        and the deck that counts toward by the name it had before you gave it
        one, which stays the same when you rename it. A match you change
        keeps its saved deck unless you pick another."""
        date, time = self.when.date(), self.when.time()
        choice = self.your_deck.choice()
        same = self.old is not None and self.your_deck.name == self.start_deck
        play = self.play.index()
        fields = dict(when=dt.datetime(date.year(), date.month(), date.day(), time.hour(),
                                       time.minute()),
                      opponent=self.opponent.text(), games=self.games(),
                      play_draw=self.PLAY_DRAW[play][1] if play >= 0 else "",
                      format=self.format.name, your_deck=self.results.default_name(choice.deck),
                      your_list=self.old.your_list if same else choice.saved_deck,
                      opp_archetype=self.their_deck.name, notes=self.notes.text(),
                      venue=picked_venue(self.venue), opp_colors=self.their_deck.chosen_colors())
        return self.old.changed(**fields) if self.old else AddedMatch(**fields)
