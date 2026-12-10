"""The deck stats page's Stats view: an archetype's decks and cards in numbers.

Its menu picks the archetype (and renames it, F2). Its decks table has every
deck counted toward the archetype, and all of them together, with their win
rates: matches and games, and games 1, 2 and 3 each; Choose decks picks the
decks that count toward it, and See its matches goes to them. Picking one
shows, below it, for that deck or every deck:

    Your cards    each of its cards: the games it was in the deck for, how
                  often you played it, and your game win rate when you did
                  and when you didn't
    Their cards   the cards opponents showed against it, and your game win
                  rate when they did and when they didn't (Remove lands
                  leaves the lands out)
    Matchups      your win rates against each archetype you faced with it

(see gui.cardstats), the cards in every game, in game 1 alone (pre-board)
or in games 2 and 3 (post-board), only the cards in the sideboard while
Sideboard cards only is ticked (yours), and only those with a name typed in
Find a card, if one is. Picking a card shows it beside, pictured, with its
figures.
"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QSplitter, QStackedWidget, QVBoxLayout, QWidget

from ...mana import ManaCost
from ...scryfall import Printing
from ..cardstats import ArchetypeStats, CardStat, FacedStat, GameChoice, copies_text, span_text
from ..lands import LandsSwitch
from ..pictures import CardPicture
from ..pips import Pips
from ..tables import Column, Table, TableRow
from ..theme import theme
from ..widgets import (Button, Card, CheckBox, Combo, ElidedLabel, FilterBox, FittedPane, HBox,
                       MeterList, MeterRow, MiniStat, NameEntry, RateGrid, SearchBox, Segments,
                       Text, ToolRow, quietly)
from ..wording import nice_date, percent, plural, record_text, tip_text
from .base import NO_RESULTS, DataPage

MINUS = "−"


def change_text(change):
    """ "+2 Card" or "−1 Card"."""
    more, name = change
    return f"{'+' if more > 0 else MINUS}{abs(more)} {name}"


def changes_text(changes, limit):
    """Some changes, at most limit of them and how many more."""
    shown = [change_text(change) for change in changes[:limit]]
    if len(changes) > limit:
        shown.append(f"{len(changes) - limit} more")
    return ", ".join(shown)


def points_text(value, faint=False):
    """A change in a win rate as rich text: an arrow in the colour of better
    or worse (grey for one that says little), and its size in points."""
    up = value > 0
    color = theme["ink2" if faint else "good" if up else "bad"].name()
    return (f'<span style="color: {color};">{"▲" if up else "▼"}</span>&nbsp;'
            f'{abs(value) * 100:.1f} pts')


def won_text(record, games=""):
    """ "Won 3 of 5 games", or for some games "Game 2: won 3 of 5 games"."""
    text = f"won {record.wins} of {plural(record.total, 'game')}" if record.total else "no games"
    return f"{games}: {text}" if games else text[:1].upper() + text[1:]


BY_BOARD = (GameChoice.PRE, GameChoice.POST, GameChoice.ALL)  # the panels' rows of games


def game_note(which):
    """The games a choice has, under its name: "game 1", say."""
    return {GameChoice.PRE: "game 1", GameChoice.POST: "games 2 and 3"}.get(which, "")


def board_words(which):
    """ " pre-board", say, after "How it did"; "" for every game."""
    return "" if which == GameChoice.ALL else " " + GameChoice.label(which).lower()


class FiguresPanel(QWidget):
    """A card picked in a table, shown beside it: its picture, name, cost and
    type and a line under them, over the parts of its figures (section)."""

    PICTURE = 118  # its width

    def __init__(self, pictures):
        super().__init__()
        self.pictures = pictures
        self.name = ""  # the card shown
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(20, 18, 20, 18)
        self.box.setSpacing(4)
        self.picture = CardPicture(pictures, "normal")
        self.picture.setFixedSize(self.PICTURE, round(self.PICTURE * Printing.RATIO))
        self.title = Text("", wrap=True)
        self.title.setFont(theme.font(13, QFont.Weight.DemiBold, "display"))
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cost = Pips(15)
        self.kind = Text("", "muted", wrap=True)
        self.line = Text("", "muted", wrap=True)
        about = QVBoxLayout()
        about.setContentsMargins(0, 0, 0, 0)
        about.setSpacing(4)
        about.addWidget(self.title)
        about.addWidget(self.cost, 0, Qt.AlignmentFlag.AlignLeft)
        about.addWidget(self.kind)
        about.addWidget(self.line)
        about.addStretch(1)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(14)
        top.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(about, 1)
        self.box.addLayout(top)

    @staticmethod
    def section(title, *widgets):
        """A part of it under a title, to show or hide as one."""
        part = QWidget()
        box = QVBoxLayout(part)
        box.setContentsMargins(0, 16, 0, 0)
        box.setSpacing(6)
        box.addWidget(Text(title, "section"))
        for widget in widgets:
            box.addWidget(widget)
        return part

    def show_top(self, name, cost="", kind="", line=""):
        """A card's name, cost (a ManaCost, or its text), type and the line
        under them; "" for no card."""
        self.name = name
        self.show_picture()
        self.title.setText(name or "Pick a card")
        self.cost.set_cost(cost or "")
        self.cost.setVisible(bool(name and cost))
        for label, text in ((self.kind, kind), (self.line, line)):
            label.setText(text if name else "")
            label.setVisible(bool(name and text))

    def show_picture(self):
        """Its picture, as what's known of it now has it (see CardPictures)."""
        name = self.name
        printing = self.pictures.shown(name) if name else None
        self.picture.setVisible(bool(name))
        if printing is None:
            state = self.pictures.state(name) if name else ""
            self.picture.show_printing(None, name=name, note={
                "failed": "Couldn't reach Scryfall", "unknown": "Not on Scryfall"}.get(state, ""))
            return
        trouble = self.pictures.picture_trouble(printing)
        self.picture.show_printing(printing, 0, name, "Couldn't get its picture" if trouble else "",
                                   self.pictures.foiled(name))


class CardFigures(FiguresPanel):
    """A card of yours picked, and how it did: its picture, name, cost, type
    and copies; how often you played it in its games; your win rate when you
    did and when you didn't, in every game, pre-board and post-board; by its
    copies, across decks with different numbers of it; and which decks have
    it. open_requested asks to see it in the deck's list."""

    open_requested = Signal(str)
    HOLDERS_SHOWN = 8

    def __init__(self, pictures):
        super().__init__(pictures)
        self.played = Text("", "muted", wrap=True)
        self.when_played = MiniStat("Win rate when played")
        self.when_not = MiniStat("When not played")
        self.difference = Text("", "muted", wrap=True)
        self.difference.setTextFormat(Qt.TextFormat.RichText)
        self.how = self.section("How it did", self.played,
                                HBox(self.when_played, self.when_not, None, spacing=28),
                                self.difference)
        self.how_title = self.how.layout().itemAt(0).widget()
        self.by_game = RateGrid(("Played", "Not played"), "No games",
                                (" when you played it", " when you didn't"), "All games")
        self.games_part = self.section("By game", self.by_game)
        self.by_copies = MeterList("")
        self.copies_part = self.section(
            "By copies", Text("Your game win rate with the decks that had that many in the "
                              "main deck", "small", wrap=True), self.by_copies)
        self.holders = Text("", "muted", wrap=True)
        self.holders.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.holders_part = self.section("Its decks", self.holders)
        self.holders_title = self.holders_part.layout().itemAt(0).widget()
        self.open_button = Button("See it in the decklist")
        self.open_button.clicked.connect(lambda: self.name and self.open_requested.emit(self.name))
        for part in (self.how, self.games_part, self.copies_part, self.holders_part):
            self.box.addWidget(part)
        self.box.addSpacing(16)
        self.box.addWidget(HBox(self.open_button, None))
        self.box.addStretch(1)
        self.show_card(None)

    def show_card(self, stat, stats=None, deck=None, which=GameChoice.ALL):
        """Show a CardStat of a deck (a DeckRecord) of an ArchetypeStats, in
        the games picked; None for no card."""
        parts = (self.how, self.games_part, self.copies_part, self.holders_part, self.open_button)
        if stat is None or stats is None:
            self.show_top("")
            for widget in parts:
                widget.hide()
            return
        card = stat.card
        self.show_top(stat.name, card.cost if card is not None else "",
                      card.kind if card is not None else "", self.copies_line(stat))
        for widget in parts:
            widget.show()
        self.how_title.setText("How it did" + board_words(which))
        self.show_figures(stat)
        rows = []
        for which_games in BY_BOARD:
            found = stat if which_games == which else stats.card(stat.name, deck, which_games)
            found = found or CardStat(stat.name)
            rows.append((GameChoice.label(which_games), game_note(which_games), found.played,
                         found.unplayed))
        self.by_game.set_rows(rows)
        everything = deck is None or deck.is_all
        copies = stats.by_copies(stat.name, deck, which) if everything else []
        self.copies_part.setVisible(len(copies) > 1)
        self.by_copies.set_rows([MeterRow(copies_text(n) if n else "None", record, "game",
                                          f"{record_text(record)} · {plural(decks, 'deck')}")
                                 for n, record, decks in copies])
        holders = stats.holders(stat.name)
        self.show_holders(holders, len(stats.lists))
        self.open_button.setVisible(bool(holders))

    @staticmethod
    def copies_line(stat):
        parts = []
        if any(stat.main):
            parts.append(f"{span_text(stat.main)} in the main deck")
        if any(stat.side):
            parts.append(f"{span_text(stat.side)} in the sideboard")
        return (" · ".join(parts) or
                "In none of these decks now: you played it with a deck you've changed since")

    def show_figures(self, stat):
        played, unplayed = stat.played, stat.unplayed
        self.played.setText(
            f"Played in {played.total} of the {plural(stat.games, 'game')} it was in the deck "
            f"for ({percent(stat.play_rate)})" if stat.games else
            "In no games here: none of its decks was played in them")
        self.when_played.set(percent(played.rate), record_text(played) if played.total else "")
        self.when_not.set(percent(unplayed.rate), record_text(unplayed) if unplayed.total else "")
        difference = stat.difference
        if difference is None:
            text = ("" if not stat.games else
                    "You played it in every one of its games, so there's nothing to compare"
                    if not unplayed.total else "You never played it in these games")
        elif round(abs(difference) * 100, 1) == 0:
            text = "The same win rate whether you played it or not"
        else:
            text = (f"{points_text(difference, stat.few)} "
                    f"{'better' if difference > 0 else 'worse'} when you played it")
            if stat.few:
                text += f" · fewer than {CardStat.FEW} games on one side, so it says little"
        self.difference.setText(text)
        self.difference.setVisible(bool(text))

    def show_holders(self, holders, total):
        self.holders_title.setText(f"In {len(holders)} of its {plural(total, 'deck')}"
                                   if holders else "Its decks")
        lines = []
        for name, main, side in holders[:self.HOLDERS_SHOWN]:
            copies = [str(main)] if main else []
            if side:
                copies.append(f"{side} in the sideboard")
            lines.append(f"{name} · {', '.join(copies)}")
        if len(holders) > self.HOLDERS_SHOWN:
            lines.append(f"and {len(holders) - self.HOLDERS_SHOWN} more")
        self.holders.setText("\n".join(lines) or "None of its decks has it now")


class FacedFigures(FiguresPanel):
    """A card your opponents showed, picked, and how you did against it: how
    often they showed it, your game win rate when they did and when they
    didn't, in every game, pre-board and post-board, and the archetypes that
    showed it. matches_requested asks for the matches it was seen in."""

    matches_requested = Signal(str)
    SHOWN_BY = 8

    def __init__(self, pictures):
        super().__init__(pictures)
        self.seen = Text("", "muted", wrap=True)
        self.when_seen = MiniStat("Win rate when seen")
        self.when_not = MiniStat("When not seen")
        self.difference = Text("", "muted", wrap=True)
        self.difference.setTextFormat(Qt.TextFormat.RichText)
        self.how = self.section("How you did against it", self.seen,
                                HBox(self.when_seen, self.when_not, None, spacing=28),
                                self.difference)
        self.how_title = self.how.layout().itemAt(0).widget()
        self.by_game = RateGrid(("Seen", "Not seen"), "No games",
                                (" when they showed it", " when they didn't"), "All games")
        self.games_part = self.section("By game", self.by_game)
        self.shown_by = MeterList("")
        self.shown_note = Text("", "small", wrap=True)
        self.shown_part = self.section("Who showed it", self.shown_note, self.shown_by)
        self.open_button = Button("See its matches")
        self.open_button.setToolTip("The matches it was seen in, on the matches page")
        self.open_button.clicked.connect(
            lambda: self.name and self.matches_requested.emit(self.name))
        for part in (self.how, self.games_part, self.shown_part):
            self.box.addWidget(part)
        self.box.addSpacing(16)
        self.box.addWidget(HBox(self.open_button, None))
        self.box.addStretch(1)
        self.show_card(None)

    def show_card(self, stat, stats=None, deck=None, which=GameChoice.ALL, kinds=None,
                  colors=None):
        """Show a FacedStat of the games picked of a deck (a DeckRecord) of an
        ArchetypeStats; None for no card. kinds: the CardKinds that have its
        cost and type; colors: each archetype's usual colors."""
        parts = (self.how, self.games_part, self.shown_part, self.open_button)
        if stat is None or stats is None:
            self.show_top("")
            for widget in parts:
                widget.hide()
            return
        name = stat.name
        last = f", the last on {nice_date(stat.last)}" if stat.last else ""
        self.show_top(name, kinds.cost(name) if kinds else "", kinds.kind(name) if kinds else "",
                      f"Seen in {plural(stat.matches, 'match')}{last}")
        for widget in parts:
            widget.show()
        self.how_title.setText("How you did against it" + board_words(which))
        self.show_figures(stat)
        rows = []
        for which_games in BY_BOARD:
            found = stat if which_games == which else stats.faced_card(name, deck, which_games)
            rows.append((GameChoice.label(which_games), game_note(which_games), found.seen,
                         found.unseen))
        self.by_game.set_rows(rows)
        colors = colors or {}
        shown = stat.shown_by()
        self.shown_note.setText(
            "Your match win rate against each archetype, in the matches it was seen in"
            + (f" (the {self.SHOWN_BY} that showed it most)" if len(shown) > self.SHOWN_BY
               else ""))
        self.shown_by.set_rows([MeterRow(archetype or "Not known", record, "match",
                                         plural(n, "match"), colors.get(archetype, ""))
                                for archetype, n, record in shown[:self.SHOWN_BY]])

    def show_figures(self, stat):
        seen, unseen = stat.seen, stat.unseen
        self.seen.setText(
            f"Seen in {seen.total} of the {plural(stat.games, 'game')} against these decks "
            f"({percent(stat.seen_rate)})" if stat.games else "In no games here")
        self.when_seen.set(percent(seen.rate), record_text(seen) if seen.total else "")
        self.when_not.set(percent(unseen.rate), record_text(unseen) if unseen.total else "")
        difference = stat.difference
        if difference is None:
            text = ("" if not stat.games else
                    "They showed it in every one of these games, so there's nothing to compare"
                    if not unseen.total else "They never showed it in these games")
        elif round(abs(difference) * 100, 1) == 0:
            text = "The same win rate whether they showed it or not"
        else:
            text = (f"{points_text(difference, stat.few)} "
                    f"{'better' if difference > 0 else 'worse'} when they showed it")
            if stat.few:
                text += f" · fewer than {FacedStat.FEW} games on one side, so it says little"
        self.difference.setText(text)
        self.difference.setVisible(bool(text))


class ArchetypeMenu(QWidget):
    """The archetype shown, in a menu of them, and a button that has its name
    typed over in the menu's place (start_rename, F2): Enter, or clicking
    away, asks for the name typed (rename_requested: its name, and the name
    typed, "" for the one it had before you gave it one); Esc keeps its name.
    picked sends the name of one picked in the menu."""

    picked = Signal(str)
    rename_requested = Signal(str, str)
    MAX_NAME = 80  # characters

    def __init__(self):
        super().__init__()
        self.name = ""  # the archetype shown
        self.default_name = ""  # its name before you gave it one
        self.can_rename = False
        self.renaming = False  # whether its name is being typed
        self.combo = Combo()
        self.combo.setMinimumContentsLength(20)
        self.combo.setMaxVisibleItems(20)
        self.combo.setToolTip("Which archetype's decks and cards to show")
        self.combo.currentIndexChanged.connect(lambda _: self.menu_picked())
        self.entry = NameEntry()
        self.entry.setMaxLength(self.MAX_NAME)
        self.entry.setAccessibleName("The archetype's new name")
        self.entry.hide()
        self.entry.returnPressed.connect(self.finish_rename)
        self.entry.editingFinished.connect(self.finish_rename)  # also on clicking away
        self.entry.cancelled.connect(self.stop_rename)
        self.rename_button = Button("", "icon")
        self.rename_button.setIconSize(QSize(16, 16))
        self.rename_button.setToolTip("Rename this archetype (F2)")
        self.rename_button.setAccessibleName("Rename this archetype")
        self.rename_button.clicked.connect(lambda: self.start_rename())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.combo)
        row.addWidget(self.entry)
        row.addWidget(self.rename_button)
        self.restyle()

    def restyle(self):
        self.rename_button.setIcon(theme.icon("edit"))

    def menu_picked(self):
        name = self.combo.currentData()
        if name:
            self.picked.emit(name)

    def fill(self, played, rest, colors_of):
        """List the archetypes played, then (past a line) the rest; colors_of
        gives each one's colors."""
        def fill():
            self.combo.clear()
            for name in played:
                self.combo.add_item(name, name, colors_of(name))
            if played and rest:
                self.combo.insertSeparator(self.combo.count())
            for name in rest:
                self.combo.add_item(name, name, colors_of(name))
        quietly(self.combo, fill)

    def clear(self):
        if self.renaming:
            self.stop_rename()
        self.name = ""
        quietly(self.combo, self.combo.clear)

    def show_name(self, name, default_name="", can_rename=True):
        """Have the menu on an archetype: default_name is its name before you
        gave it one, if you did."""
        if self.renaming and name != self.name:
            self.stop_rename()  # another archetype: what was typed is dropped
        self.name = name
        self.default_name = default_name or name
        self.can_rename = can_rename
        quietly(self.combo, lambda: self.combo.setCurrentIndex(self.combo.findData(name)))
        self.rename_button.setVisible(can_rename and not self.renaming)

    def start_rename(self, text=None):
        """Have its name typed over, starting from text, if given, else its name now."""
        if not (self.name and self.can_rename) or not self.isVisible():
            return
        self.renaming = True
        entry = self.entry
        entry.setText(self.name if text is None else text)
        entry.setPlaceholderText(self.default_name)
        back = (f" Leave it empty to call it {self.default_name} again."
                if self.default_name != self.name else "")
        entry.setToolTip(tip_text(f"Enter saves the name you type; Esc keeps {self.name}.{back}"))
        entry.setMinimumWidth(self.combo.width() + self.rename_button.width() + 4)
        self.combo.hide()
        self.rename_button.hide()
        entry.show()
        entry.selectAll()
        entry.setFocus(Qt.FocusReason.OtherFocusReason)

    def finish_rename(self):
        """Ask for the name typed (Enter, or the line losing focus), unless
        it's the archetype's name already."""
        if not self.renaming:
            return
        typed = " ".join(self.entry.text().split())
        self.stop_rename()
        name = self.name
        if typed == name or (not typed and name == self.default_name):
            return
        self.rename_requested.emit(name, typed)

    def stop_rename(self):
        """Show the menu again, as it was."""
        self.renaming = False  # first: hiding the line takes its focus, which finishes it
        self.entry.hide()
        self.combo.show()
        self.rename_button.setVisible(bool(self.name) and self.can_rename)


class CardStatsPage(DataPage):
    """An archetype's decks and cards in numbers, for the period picked: the
    deck stats page's Stats view. Its own menu picks the archetype (those
    with saved decks, the ones played lately first); it follows one picked
    in the header's menu.

    It asks the window, by signals, to show a deck's list (deck_requested:
    the archetype, the deck, "" for the one played last, and a card to pick,
    "" for none), to update the results (update_requested; lands_wanted, for
    one that tells the lands apart), to rename the archetype
    (rename_requested: its name, the name typed), to pick the decks that
    count toward it (choose_decks) and to show its matches
    (matches_requested: the archetype, and words to look for in them, an
    opponent's card or archetype; "" for all of them). nonlands_changed says
    Remove lands was flipped; note_changed, that the line under the title
    changed."""

    key, title = "cardstats", "Stats"
    shows_deck = False  # it has a menu of its own, which follows the header's
    deck_requested = Signal(str, str, str)
    update_requested = Signal()
    note_changed = Signal()
    rename_requested = Signal(str, str)
    choose_decks = Signal(str)
    matches_requested = Signal(str, str)
    nonlands_changed = Signal(bool)
    lands_wanted = Signal()

    GAME_TIPS = ("Game win rate in each match's first game, before sideboarding",
                 "Game win rate in each match's second game, after sideboarding",
                 "Game win rate in each match's third game, in the matches that had one")
    DECK_COLUMNS = [
        Column("Deck", "text", None, "left", False, pips_after=True),
        Column("Saved", "muted", 106, "right", True, tip="When you last saved it in MTGO"),
        Column("Matches", "number", 86, "right", True),
        Column("Match win rate", "meter", 160, "left", True),
        Column("Record", "number", 80, "right", True, tip="Matches won and lost"),
        Column("Game win rate", "number", 120, "right", True),
        Column("Game 1", "number", 82, "right", True, tip=GAME_TIPS[0]),
        Column("Game 2", "number", 82, "right", True, tip=GAME_TIPS[1]),
        Column("Game 3", "number", 82, "right", True, tip=GAME_TIPS[2]),
        Column("Last played", "muted", 108, "right", True),
    ]
    CARD_COLUMNS = [
        Column("Card", "text", None, "left", False),
        Column("Copies", "number", 84, "right", True,
               tip="Copies in the main deck (SB: in the sideboard); from fewest to most when "
                   "its decks differ"),
        Column("Games", "number", 82, "right", True,
               tip="The games it was in the deck for: every game of a deck with it in the main "
                   "deck, games 2 and 3 of one with it in the sideboard, and any you played it in"),
        Column("Played", "number", 82, "right", True,
               tip="The share of those games you played it in: cast it, played it, cycled it, "
                   "discarded it, began the game with it (a Leyline, say), or it showed in play "
                   "anyway (it triggered, used an ability, attacked or blocked)"),
        Column("Win rate when played", "meter", 156, "left", True),
        Column("When not played", "number", 116, "right", True,
               tip="Your game win rate in the games it was in the deck for but you didn't play it"),
        Column("Difference", "delta", 96, "right", True,
               tip="Win rate when played less win rate when not, in percentage points. Faint: "
                   f"fewer than {CardStat.FEW} games on one side, too few to say much"),
    ]
    FACED_COLUMNS = [
        Column("Card", "text", None, "left", False),
        Column("Games", "number", 82, "right", True,
               tip="The games an opponent showed it in: cast it, played it, cycled or discarded "
                   "it, began the game with it, or it showed in play anyway (it triggered, used "
                   "an ability, attacked or blocked)"),
        Column("Seen", "number", 76, "right", True,
               tip="The share of the games against these decks they showed it in"),
        Column("Matches", "number", 86, "right", True, tip="The matches they showed it in"),
        Column("Win rate when seen", "meter", 156, "left", True),
        Column("When not seen", "number", 116, "right", True,
               tip="Your game win rate in the games against these decks they didn't show it in"),
        Column("Difference", "delta", 96, "right", True,
               tip="Win rate when they showed it less win rate when they didn't, in percentage "
                   f"points. Faint: fewer than {FacedStat.FEW} games on one side, too few to say "
                   "much"),
    ]
    MATCHUP_COLUMNS = [
        Column("Archetype", "text", None, "left", False),
        Column("Matches", "number", 86, "right", True),
        Column("Match win rate", "meter", 160, "left", True),
        Column("Record", "number", 80, "right", True, tip="Matches won and lost"),
        Column("Game win rate", "number", 120, "right", True),
        Column("Game 1", "number", 82, "right", True, tip=GAME_TIPS[0]),
        Column("Game 2", "number", 82, "right", True, tip=GAME_TIPS[1]),
        Column("Game 3", "number", 82, "right", True, tip=GAME_TIPS[2]),
        Column("Last played", "muted", 108, "right", True),
    ]
    LAST_PLAYED, GAMES, SEEN, MATCHES = 9, 2, 1, 1  # the columns the tables sort by at first
    CHANGES_SHOWN = 6
    ROW = 36  # the tables' rows' height
    YOURS, THEIRS, MATCHUPS = range(3)  # what shows under the decks
    SIDES = (("Your cards", "Your game win rate in the games each card was in the deck for, "
                            "when you played it and when you didn't"),
             ("Their cards", "The cards opponents showed against it: your game win rate in the "
                             "games they showed each, and in the rest"),
             ("Matchups", "Your win rates against each archetype you faced with it"))

    def __init__(self, pictures, nonlands=False):
        """nonlands: whether Remove lands is on."""
        super().__init__()
        self.pictures = pictures
        self.results = None  # the Results whose archetypes the menu lists
        self.stats = None  # the ArchetypeStats shown
        self.name = ""  # the archetype shown
        self.deck = None  # the DeckRecord whose cards are shown
        self.shown_card = None  # the CardStat the panel shows
        self.shown_faced = None  # the FacedStat the opponents' cards' panel shows
        self.which = GameChoice.ALL
        self.side = self.YOURS
        self.followed = None  # the header's deck when this page last went to it
        self.renames = {}  # an archetype's name -> the one you gave it, till the results are read
        self.known = set()  # the names of your decks that can be renamed
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.find = SearchBox("Find an archetype")
        self.find.setToolTip("Type part of an archetype's name to see its stats")
        self.find.chosen.connect(self.show_archetype)
        self.menu = ArchetypeMenu()
        self.menu.picked.connect(self.show_archetype)
        self.menu.rename_requested.connect(self.rename_requested.emit)
        self.archetype = self.menu.combo  # the menu itself
        rename = QShortcut(QKeySequence(Qt.Key.Key_F2), self)
        rename.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        rename.activated.connect(lambda: self.menu.start_rename())
        self.bar = HBox(self.find, self.menu, None, spacing=10)
        layout.addWidget(self.bar)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.empty = Card()
        self.empty_text = Text("", "muted", wrap=True)
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.update_button = Button("Update results", "primary")
        self.update_button.clicked.connect(self.update_requested.emit)
        self.empty.body.addStretch(1)
        self.empty.body.addWidget(self.empty_text)
        self.empty.body.addWidget(HBox(None, self.update_button, None))
        self.empty.body.addStretch(2)
        self.stack.addWidget(self.empty)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(16)
        self.matches_button = Button("See its matches", "link")
        self.matches_button.setToolTip("Its matches, on the matches page")
        self.matches_button.clicked.connect(
            lambda: self.name and self.matches_requested.emit(self.name, ""))
        self.choose_button = Button("Choose decks", "link")
        self.choose_button.setToolTip("Pick which of your decks count toward this archetype")
        self.choose_button.clicked.connect(lambda: self.name and self.choose_decks.emit(self.name))
        decks_card = Card(margins=(16, 12, 16, 10))
        decks_card.body.setSpacing(8)
        decks_card.body.addLayout(decks_card.heading(
            "Its decks", "Every deck counted toward it, and all of them together. Pick one to see "
                         "how its cards did; double-click to open its list",
            HBox(self.matches_button, self.choose_button, spacing=14)))
        self.decks_table = Table(self.DECK_COLUMNS, self.LAST_PLAYED, "No decks count toward it",
                                 optional=(4, 1, 9, 8, 7, 6), stretch_min=180,
                                 row_height=self.ROW)  # the games' win rates go last
        self.decks_table.setMinimumHeight(110)
        decks_card.body.addWidget(self.decks_table, 1)
        self.changes = ElidedLabel("", "muted")  # the deck picked's changes; its tooltip has all
        decks_card.body.addWidget(self.changes)
        split.addWidget(decks_card)

        lower = QSplitter(Qt.Orientation.Horizontal)
        lower.setChildrenCollapsible(False)
        lower.setHandleWidth(16)
        self.cards_card = Card(margins=(16, 12, 16, 10))
        self.cards_card.body.setSpacing(8)
        self.sides = Segments([label for label, _ in self.SIDES])
        self.sides.setToolTip("Your cards, the cards your opponents showed, or how you did "
                              "against each archetype")
        self.sides.changed.connect(self.side_picked)
        self.cards_card.body.addLayout(self.cards_card.heading(
            "Cards in deck", self.SIDES[self.YOURS][1], self.sides, elide=True))
        self.games = Segments([label for _, label in GameChoice.CHOICES])
        self.games.setToolTip("Which games count: all of them, only game 1 (pre-board, "
                              "before sideboarding) or only games 2 and 3 (post-board)")
        self.games.changed.connect(self.games_picked)
        self.sideboard = CheckBox("Sideboard cards only")
        self.sideboard.setToolTip("List only the cards in the sideboard: the ones you can bring "
                                  "in after game 1")
        self.sideboard.toggled.connect(self.sideboard_ticked)
        self.lands = LandsSwitch(nonlands)
        self.lands.changed.connect(self.lands_switched)
        self.lands.lands_wanted.connect(self.lands_wanted.emit)
        self.card_filter = FilterBox("Find a card")
        self.card_filter.setToolTip("Type part of a card's name to list only the cards that "
                                    "have it, yours and theirs")
        self.card_filter.changed.connect(self.filter_cards)
        self.tools = ToolRow(self.games, self.card_filter, None, self.sideboard, self.lands,
                             moves=self.card_filter)  # under the rest, in a narrow window
        self.cards_card.body.addWidget(self.tools)
        self.tables = QStackedWidget()
        self.cards_table = Table(self.CARD_COLUMNS, self.GAMES, "No cards", optional=(5, 2, 1),
                                 stretch_min=160, row_height=self.ROW)
        self.faced_table = Table(self.FACED_COLUMNS, self.SEEN, "No cards", optional=(3, 5, 2),
                                 stretch_min=160, row_height=self.ROW)
        self.matchups_table = Table(self.MATCHUP_COLUMNS, self.MATCHES, "No matches",
                                    optional=(3, 8, 7, 6, 5), stretch_min=180,
                                    row_height=self.ROW)
        for table in (self.cards_table, self.faced_table, self.matchups_table):
            self.tables.addWidget(table)
        self.cards_card.body.addWidget(self.tables, 1)
        lower.addWidget(self.cards_card)
        self.panel_card = Card(margins=(0, 0, 0, 0))
        self.panel_card.setMaximumWidth(420)
        self.panels = QStackedWidget()
        self.panel = CardFigures(pictures)  # your card picked
        self.faced_panel = FacedFigures(pictures)  # theirs
        for panel in (self.panel, self.faced_panel):
            pane = FittedPane(280)  # as wide as the card's figures need, so none is cut off
            QVBoxLayout(pane.body).setContentsMargins(0, 0, 0, 0)
            pane.body.layout().addWidget(panel)
            self.panels.addWidget(pane)
        self.panel_card.body.addWidget(self.panels)
        lower.addWidget(self.panel_card)
        lower.setStretchFactor(0, 1)
        lower.setSizes([900, 330])  # room for most cards' figures, so picking one moves nothing
        split.addWidget(lower)
        split.setStretchFactor(0, 2)  # in a smaller window both give up room
        split.setStretchFactor(1, 3)
        split.setSizes([330, 450])
        self.stack.addWidget(split)
        self.content = split

        self.decks_table.picked.connect(self.deck_picked)
        self.decks_table.opened.connect(self.open_deck)
        self.cards_table.picked.connect(self.card_picked)
        self.cards_table.opened.connect(lambda stat: stat and self.open_card(stat.name))
        self.panel.open_requested.connect(self.open_card)
        self.faced_table.picked.connect(self.faced_picked)
        self.faced_table.opened.connect(lambda stat: stat and self.show_card_matches(stat.name))
        self.faced_panel.matches_requested.connect(self.show_card_matches)
        self.matchups_table.opened.connect(self.open_matchup)
        self.show_side(self.YOURS)

    def restyle(self):
        self.find.restyle()
        self.menu.restyle()
        self.card_filter.restyle()

    # What it shows

    def note(self):
        """The archetype, and how many of its matches the period has."""
        if self.results is None or self.scope is None:
            return ""
        if self.stats is None:
            return self.empty_note()
        matches = self.stats.everything.matches
        if not matches:
            return f"{self.name} · no matches {self.scope.within}"
        return f"{self.name} · {plural(len(self.stats.lists), 'deck')} · {self.span(matches)}"

    def empty_note(self):
        if not self.results.has_deck_lists:
            return "Update results to see your decks' stats"
        if not self.results.has_game_cards:
            return "Update results to see your cards' stats"
        return "No decks found"

    def refresh(self, scope):
        self.scope = scope
        if scope.results is not self.results:
            self.results = scope.results
            self.known = scope.results.deck_names_known()
            self.lands.set_results(scope.results)
            self.fill_archetypes()
        elif self.name:
            self.show_archetype(self.name)  # the period, or the matches, may have changed
        self.follow(scope.deck)

    def fill_archetypes(self):
        """List the archetypes with saved decks: those played, the latest
        played first, then the rest by name; and show the one shown before,
        if it's still there, else the one played last."""
        results = self.results
        lists = results.deck_lists
        shown = self.renames.get(self.name, self.name)
        self.renames = {}
        self.stats, self.name, self.deck = None, "", None
        if not lists or not results.has_game_cards:
            self.show_empty()
            return
        played = sorted((name for name in lists.decks() if name in results.last_played),
                        key=lambda name: results.last_played[name], reverse=True)
        rest = sorted((name for name in lists.decks() if name not in results.last_played),
                      key=str.casefold)
        self.menu.fill(played, rest, results.deck_colors)
        self.find.set_names(played + rest, {name: results.deck_colors(name)
                                            for name in played + rest})
        for widget in (self.find, self.menu):
            widget.show()
        self.stack.setCurrentWidget(self.content)
        self.show_archetype(shown if shown in lists else (played + rest)[0])

    def show_empty(self):
        results = self.results
        if results.has_deck_lists and not results.deck_lists:
            text = ("No decks were found. Deck stats are of the decks MTGO keeps in your "
                    "collection; Update results reads them again.")
        elif results:
            text = ("Update results to see your decks' and cards' stats here: these results "
                    "were written before the cards of each deck, and of each game, were kept.")
        else:
            text = NO_RESULTS
        self.empty_text.setText(text)
        self.update_button.setVisible(not (results.has_deck_lists and results.has_game_cards))
        self.menu.clear()
        for widget in (self.find, self.menu):
            widget.hide()
        self.stack.setCurrentWidget(self.empty)
        for table in (self.decks_table, self.cards_table, self.faced_table, self.matchups_table):
            table.set_rows([])
        self.panel.show_card(None)
        self.faced_panel.show_card(None)
        self.note_changed.emit()

    def deck_renamed(self, old, new):
        """Go on showing an archetype you renamed when the results are read again."""
        self.renames[old] = new
        if self.followed == old:
            self.followed = new

    def rename_again(self, typed):
        """Have the archetype's name typed again, starting from what was typed
        (a name that couldn't be given)."""
        self.menu.start_rename(typed)

    def follow(self, deck):
        """Show the archetype the header's menu picked, when that changes (not
        on every refresh, which would undo one picked here)."""
        name = deck.name if deck else None
        if name != self.followed:
            self.followed = name
            if name and self.results is not None and name in self.results.deck_lists:
                self.show_archetype(name)

    def show_archetype(self, name):
        """Show an archetype's decks, and the cards of the one picked (of all
        of them, at first). False if it has no saved decks."""
        results = self.results
        if results is None or self.scope is None or name not in results.deck_lists:
            return False
        self.menu.show_name(name, results.default_name(name), name in self.known)
        self.name = name
        matches = [m for m in self.scope.period_matches if m.deck_key == name]
        self.stats = ArchetypeStats(name, results.deck_lists.of(name), matches,
                                    results.deck_colors(name))
        self.deck = None
        self.decks_table.set_rows([self.deck_row(record) for record in
                                   [self.stats.everything] + self.stats.decks])
        picked = self.decks_table.selected()
        if self.deck is not picked:  # the table didn't say, as when the same row stays picked
            self.deck_picked(picked)
        self.note_changed.emit()
        return True

    def deck_row(self, record):
        matches, games = record.match_record(), record.game_record()
        each = [record.game_record(which) for which in GameChoice.EACH]  # game 1, 2 and 3
        tips = {3: (f"Won {matches.wins} of {plural(matches.total, 'match')}" if matches.total
                    else "No matches"),
                5: won_text(games)}
        for column, (which, game) in enumerate(zip(GameChoice.EACH, each), 6):
            tips[column] = won_text(game, GameChoice.label(which))
        return TableRow(
            key="" if record.is_all else record.name,
            cells=(record.name, nice_date(record.saved), str(record.count), percent(matches.rate),
                   record_text(matches), percent(games.rate), *(percent(g.rate) for g in each),
                   nice_date(record.last)),
            sort=(record.name.casefold(), record.saved, record.count, matches.rate,
                  (matches.wins, -matches.losses), games.rate, *(g.rate for g in each),
                  record.last),
            data=record, meters={3: matches.rate}, pips={0: record.colors},
            notes={0: plural(len(self.stats.lists), "deck") if record.is_all else ""},
            tips=tips,
            dim=not record.is_all and not record.count, pinned=record.is_all,
            strong=record.is_all)

    def deck_picked(self, record):
        """Show a deck's cards (every deck's, for everything), what it changed,
        the cards opponents showed against it, or its matchups."""
        self.deck = record
        self.show_changes(record)
        self.show_rows()

    def show_changes(self, record):
        stats = self.stats
        if record is None or stats is None:
            self.changes.setText("")
            self.changes.setToolTip("")
            return
        tip = ""
        if record.is_all:
            latest = stats.lists[0] if stats.lists else None
            text = (f"{plural(len(stats.lists), 'deck')} count toward {stats.name}"
                    + (f"; the latest, {latest.name}, saved {nice_date(latest.saved)}"
                       if latest is not None and latest.saved else ""))
        else:
            found = stats.changes(record)
            if found is None:
                text = ("Its only deck" if len(stats.lists) == 1 else
                        "Its first deck saved: no deck of it was saved before")
            else:
                before, main, side = found
                saved = f", saved {nice_date(before.saved)}" if before.saved else ""
                if not main and not side:
                    text = f"The same cards as {before.name}{saved}, the deck saved before it"
                else:
                    parts = []
                    if main:
                        parts.append(changes_text(main, self.CHANGES_SHOWN))
                    if side:
                        parts.append("sideboard " + changes_text(side, self.CHANGES_SHOWN))
                    text = f"Changed from {before.name}{saved}: " + " · ".join(parts)
                    tip = "\n".join([f"Changed from {before.name}{saved}:"]
                                    + [change_text(c) for c in main]
                                    + (["Sideboard:"] + [change_text(c) for c in side]
                                       if side else []))
        self.changes.setText(text)
        self.changes.setToolTip(tip_text(tip or text))  # a line too long for it is shortened

    # What shows under the decks: your cards, theirs, or the matchups

    def side_picked(self, index):
        self.show_side(index)

    def show_side(self, side):
        """Show your cards, the cards opponents showed, or the matchups."""
        self.side = side
        self.sides.set_index(side)
        self.tables.setCurrentIndex(side)
        self.panels.setCurrentIndex(0 if side == self.YOURS else 1)
        self.panel_card.setVisible(side != self.MATCHUPS)
        self.tools.setVisible(side != self.MATCHUPS)  # a match's games are all counted
        self.sideboard.setVisible(side == self.YOURS)  # their sideboards aren't known
        self.lands.setVisible(side == self.THEIRS)
        self.cards_card.note.setText(self.SIDES[side][1])
        self.show_rows()

    def show_rows(self):
        (self.show_cards, self.show_faced, self.show_matchups)[self.side]()

    def set_title(self, text):
        self.cards_card.title.setText(text)
        self.cards_card.title.setToolTip(tip_text(text))  # a long one is shortened

    def games_picked(self, index):
        self.which = GameChoice.CHOICES[index][0]
        self.show_rows()

    def sideboard_ticked(self, on):
        if self.side == self.YOURS:
            self.show_cards()

    def show_cards(self):
        """The cards of the deck picked, in the games picked."""
        stats, record = self.stats, self.deck
        if stats is None or record is None:
            self.set_title("Cards in deck")
            self.cards_table.set_rows([])
            self.panel.show_card(None)
            return
        self.set_title("Cards in deck" if record.is_all else f"Cards in {record.name}")
        cards = stats.cards(record, self.which)
        if self.sideboard.isChecked():
            cards = [stat for stat in cards if stat.in_sideboard]
        self.cards_table.empty = ("No cards in the sideboard" if self.sideboard.isChecked() else
                                  "No games with it in this period" if not record.count else
                                  "No cards")
        notes = []
        if any(stat.few for stat in cards if stat.games):
            notes.append(f"Faint: fewer than {CardStat.FEW} games played or not played, too "
                         "few to say much.")
        if record.is_all and stats.uncounted:
            notes.append(f"{plural(stats.uncounted, 'match')} you added, or played with a deck "
                         "no longer saved, count toward the decks but not toward cards.")
        self.cards_table.footnote = " ".join(notes)
        self.shown_card = None
        self.cards_table.set_rows([self.card_row(stat) for stat in cards])
        picked = self.cards_table.selected()
        if self.shown_card is not picked:
            self.card_picked(picked)

    def filter_cards(self, text):
        """List only the cards, yours and theirs, whose names have the words typed."""
        words = " ".join(text.split())
        for table in (self.cards_table, self.faced_table):
            table.unmatched = f"No card here has “{words}” in its name"
            table.set_filter(words)

    def card_row(self, stat):
        played, unplayed = stat.played, stat.unplayed
        card = stat.card
        faint = set()
        if played.total < CardStat.FEW:
            faint.add(4)
        if unplayed.total < CardStat.FEW:
            faint.add(5)
        if stat.few:
            faint.add(6)
        difference = stat.difference
        note = "sideboard" if stat.sideboard_only else "" if stat.in_lists else "not in its decks"
        tips = {2: f"In the deck for {plural(stat.games, 'game')}",
                3: f"Played in {played.total} of {plural(stat.games, 'game')}",
                4: (f"Won {played.wins} of the {plural(played.total, 'game')} you played it in"
                    if played.total else "Not played in these games"),
                5: (f"Won {unplayed.wins} of the {plural(unplayed.total, 'game')} you didn't "
                    "play it in" if unplayed.total else "Played in every game it was in"),
                6: (f"{percent(played.rate)} when played, {percent(unplayed.rate)} when not"
                    + (" · too few games to say much" if stat.few else "")
                    if difference is not None else "Nothing to compare")}
        return TableRow(
            key=stat.name,
            cells=(stat.name, stat.copies_text(), str(stat.games) if stat.games else "–",
                   percent(stat.play_rate), percent(played.rate), percent(unplayed.rate),
                   f"{difference * 100:+.1f}" if difference is not None else "–"),
            sort=(stat.name.casefold(), stat.copies_sort(), stat.games, stat.play_rate,
                  played.rate, unplayed.rate, difference),
            data=stat, meters={4: played.rate, 6: difference}, notes={0: note},
            costs={0: card.cost if card is not None else None}, tips=tips, faint=faint)

    def card_picked(self, stat):
        self.shown_card = stat
        self.panel.show_card(stat, self.stats, self.deck, self.which)

    def show_faced(self):
        """The cards opponents showed against the deck picked, in the games picked."""
        stats, record = self.stats, self.deck
        if stats is None or record is None:
            self.set_title("Opponents' cards")
            self.faced_table.set_rows([])
            self.faced_panel.show_card(None)
            return
        self.set_title("Opponents' cards" if record.is_all else
                       f"Opponents' cards vs {record.name}")
        faced = stats.faced(record, self.which, self.lands.is_land)
        logged = stats.faced_games(record, self.which)
        self.faced_table.empty = (
            "No games with it in this period" if not record.count else
            "No games from logs here: the matches you add show no cards" if not logged else
            "They showed nothing but lands" if self.lands.removes else "No cards")
        notes = []
        if any(stat.few for stat in faced):
            notes.append(f"Faint: fewer than {FacedStat.FEW} games seen or not seen, too few to "
                         "say much.")
        added = sum(1 for m in record.matches if m.added_by_you)
        if added:
            one = added == 1
            notes.append(f"{plural(added, 'match')} you added {'shows' if one else 'show'} no "
                         f"cards, so {'it doesn' if one else 'they don'}'t count here.")
        self.faced_table.footnote = " ".join(notes)
        kinds = self.results.card_kinds
        self.shown_faced = None
        self.faced_table.set_rows([self.faced_row(stat, kinds) for stat in faced])
        picked = self.faced_table.selected()
        if self.shown_faced is not picked:
            self.faced_picked(picked)

    @staticmethod
    def faced_row(stat, kinds):
        seen, unseen = stat.seen, stat.unseen
        faint = set()
        if seen.total < FacedStat.FEW:
            faint.add(4)
        if unseen.total < FacedStat.FEW:
            faint.add(5)
        if stat.few:
            faint.add(6)
        difference = stat.difference
        tips = {1: f"Seen in {seen.total} of {plural(stat.games, 'game')}",
                3: f"Seen in {plural(stat.matches, 'match')}",
                4: f"Won {seen.wins} of the {plural(seen.total, 'game')} they showed it in",
                5: (f"Won {unseen.wins} of the {plural(unseen.total, 'game')} they didn't show "
                    "it in" if unseen.total else "They showed it in every game"),
                6: (f"{percent(seen.rate)} when seen, {percent(unseen.rate)} when not"
                    + (" · too few games to say much" if stat.few else "")
                    if difference is not None else "Nothing to compare")}
        return TableRow(
            key=stat.name,
            cells=(stat.name, str(seen.total), percent(stat.seen_rate), str(stat.matches),
                   percent(seen.rate), percent(unseen.rate),
                   f"{difference * 100:+.1f}" if difference is not None else "–"),
            sort=(stat.name.casefold(), seen.total, stat.seen_rate, stat.matches, seen.rate,
                  unseen.rate, difference),
            data=stat, meters={4: seen.rate, 6: difference},
            costs={0: ManaCost.parse(kinds.cost(stat.name)) or None}, tips=tips, faint=faint)

    def faced_picked(self, stat):
        self.shown_faced = stat
        results = self.results
        self.faced_panel.show_card(stat, self.stats, self.deck, self.which,
                                   results.card_kinds if results is not None else None,
                                   results.archetype_colors() if results is not None else None)

    def show_matchups(self):
        """How the deck picked did against each archetype it faced."""
        stats, record = self.stats, self.deck
        if stats is None or record is None:
            self.set_title("Matchups")
            self.matchups_table.set_rows([])
            return
        self.set_title("Matchups" if record.is_all else f"Matchups of {record.name}")
        usual = self.results.archetype_colors()
        self.matchups_table.empty = ("No matches with it in this period" if not record.count
                                     else "No matches")
        self.matchups_table.footnote = (
            "" if self.results.has_archetypes or not record.count else
            "No archetypes in these results yet. Update results names them while Name "
            "archetypes is on in Settings.")
        self.matchups_table.set_rows([self.matchup_row(matchup, usual.get(matchup.name, ""))
                                      for matchup in stats.matchups(record)])

    @staticmethod
    def matchup_row(matchup, colors=""):
        matches, games = matchup.match_record(), matchup.game_record()
        each = [matchup.game_record(which) for which in GameChoice.EACH]
        tips = {0: "Their archetype couldn't be told" if not matchup.known else "",
                3: (f"Won {matches.wins} of {plural(matches.total, 'match')}" if matches.total
                    else "No decided matches"),
                4: won_text(games)}
        for column, (which, game) in enumerate(zip(GameChoice.EACH, each), 5):
            tips[column] = won_text(game, GameChoice.label(which))
        sort = (matchup.name.casefold(), matchup.count, matches.rate,
                (matches.wins, -matches.losses), games.rate, *(g.rate for g in each), matchup.last)
        return TableRow(
            key=matchup.name,
            cells=(matchup.name or "Not known", str(matchup.count), percent(matches.rate),
                   record_text(matches), percent(games.rate), *(percent(g.rate) for g in each),
                   nice_date(matchup.last)),
            sort=sort if matchup.known else (None,) * len(sort),  # however it's sorted, last
            data=matchup, meters={2: matches.rate}, pips={0: colors}, tips=tips,
            dim=not matchup.known)

    # Remove lands, which the overview's switch shares (through the window)

    def lands_switched(self, on):
        if self.side == self.THEIRS:
            self.show_faced()
        self.nonlands_changed.emit(on)

    def set_nonlands(self, on):
        """Have the lands out of the opponents' cards, or in (as another
        switch was set)."""
        if on != self.lands.on:
            self.lands.set_on(on)
            if self.side == self.THEIRS:
                self.show_faced()

    def lands_asked(self):
        """An update is under way to tell the lands apart."""
        self.lands.ask()

    # Going to a deck's list, or to matches

    def open_deck(self, record):
        if record is not None and self.stats is not None:
            self.deck_requested.emit(self.name, "" if record.is_all else record.name, "")

    def open_card(self, name):
        """See a card in a deck's list: in the deck picked, or for every deck
        in the one played last that has it."""
        if not name or self.stats is None:
            return
        record = self.deck
        deck = (record.name if record is not None and not record.is_all
                else self.stats.deck_with(name))
        self.deck_requested.emit(self.name, deck, name)

    def show_card_matches(self, name):
        """The archetype's matches in which an opponent showed a card."""
        if name and self.name:
            self.matches_requested.emit(self.name, name)

    def open_matchup(self, matchup):
        """The archetype's matches against one (all of them, for those whose
        archetype isn't known)."""
        if matchup is not None and self.name:
            self.matches_requested.emit(self.name, matchup.name)

    # What Scryfall has sent (CardPictures' signals)

    def card_changed(self, name):
        for panel in (self.panel, self.faced_panel):
            if name and name == panel.name:
                panel.show_picture()

    def picture_ready(self):
        for panel in (self.panel, self.faced_panel):
            if panel.name:
                panel.show_picture()
