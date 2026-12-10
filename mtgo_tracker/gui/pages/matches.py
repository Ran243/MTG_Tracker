"""The matches page: the matches of the deck the menu picks (or every deck),
filtered by result, opponent, their deck or a card they played, and the one
picked in detail, where you can change what their deck counts as, or remove
the match. You can add matches no log has, one at a time or several at once
(each played online or on paper), and see the ones you removed to put them
back."""

import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QSplitter, QVBoxLayout, QWidget

from ...history import ONLINE, PAPER
from ..namepicker import NamePicker
from ..pips import PIPS_ROLE, Pips
from ..tables import Column, Table, TableRow
from ..theme import ALIGN, theme
from ..widgets import (Badge, Button, Card, Combo, ElidedLabel, HBox, ScrollPane, Text, clear_layout,
                       quietly)
from ..data import MatchSet, parse_date
from ..wording import capital, card_names, long_date, nice_date, percent, plural, record_text, tip_text
from .base import NO_RESULTS, DataPage

VENUE_WORDS = {ONLINE: "Online", PAPER: "Paper"}


class GameRow(QWidget):
    """One game of a match: its result, how it started and how it ended."""

    def __init__(self, game):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 3, 0, 3)
        row.setSpacing(10)
        row.addWidget(Badge(game.result, 22, 22, 6), 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(Text(game.headline(), wrap=True))
        detail = game.detail()
        if detail:
            text.addWidget(Text(detail, "muted", wrap=True))
        row.addLayout(text, 1)


class ArchetypePicker(NamePicker):
    """What their deck counts as, to change: the archetype found from their
    cards, another name from your results, or one you type. chosen sends the
    archetype picked, or "" for the one found."""

    def __init__(self, found, current, names, colors=None):
        super().__init__(f"{found} (found)" if found else "None found", names, current,
                         none_names=[found], colors=colors)
        self.found = found
        self.combo.setToolTip("What their deck counts as, in every win rate")
        if colors is not None and found:  # the item for the one found has no name of its own
            self.combo.setItemData(0, colors(found), PIPS_ROLE)


class MatchPanel(Card):
    """What's known about the picked match, and what you can do with it.
    log_requested asks for its log; archetype_chosen (match id, archetype,
    their deck's colors as you said them, for a match you added)
    for their deck to count as an archetype, or with "" as the one found;
    remove_requested for the match to count nowhere; restore_requested for
    one removed to count again; edit_requested to change one you added."""

    log_requested = Signal(object)
    archetype_chosen = Signal(str, str, str)
    remove_requested = Signal(object)
    restore_requested = Signal(object)
    edit_requested = Signal(object)

    def __init__(self):
        super().__init__(margins=(0, 0, 0, 0))
        self.setMinimumWidth(310)
        scroll = ScrollPane()
        self.box = QVBoxLayout(scroll.body)
        self.box.setContentsMargins(22, 20, 22, 20)
        self.box.setSpacing(4)
        self.body.addWidget(scroll)
        self.picker = None  # the picked match's ArchetypePicker

    def section(self, title):
        self.box.addSpacing(14)
        self.box.addWidget(Text(title, "section"))

    def text(self, content, role=None):
        widget = Text(content, role, wrap=True)
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.box.addWidget(widget)

    def show_match(self, match, archetypes=False, names=(), colors="", their_colors="",
                   archetype_colors=None):
        """archetypes: whether these results name archetypes at all; names: the
        archetypes their deck can be set to; colors: your deck's; their_colors:
        theirs; archetype_colors(name): an archetype's usual colors."""
        clear_layout(self.box)
        self.picker = None
        if match is None:
            self.text("Pick a match to see its games.", "muted")
            self.box.addStretch(1)
            return
        if match.removed_on:
            when = parse_date(match.removed_on)
            self.text(f"You removed it{' on ' + nice_date(when) if when else ''}, so it counts "
                      "nowhere.", "section")
            self.box.addSpacing(8)
        title = Text(f"vs {match.opponent_text}", wrap=True)
        title.setFont(theme.font(15, QFont.Weight.DemiBold, "display"))
        self.box.addWidget(title)
        self.text(" · ".join(part for part in (long_date(match.when) or match.date, match.format,
                                               VENUE_WORDS.get(match.venue, "")) if part),
                  "muted")
        self.box.addSpacing(10)
        outcome = Text(match.outcome_text)
        outcome.setFont(theme.font(11, QFont.Weight.DemiBold))
        self.box.addWidget(HBox(Badge(match.result_letter), outcome, None))
        self.show_decks(match, archetypes, names, colors, their_colors, archetype_colors)
        self.section("Games")
        for game in match.games:
            self.box.addWidget(GameRow(game))
        if not match.games:
            self.text("No games in the log", "muted")
        if not match.added_by_you:  # no cards are seen in a match you added
            self.section("Their cards")
            self.text(card_names(match.opp_cards))
            self.section("Your cards")
            self.text(card_names(match.your_cards))
        if match.notes:
            self.section("Notes")
            self.text(capital(match.notes))
        self.box.addSpacing(18)
        self.show_actions(match)
        self.box.addStretch(1)

    def with_colors(self, widget, colors):
        """Add a widget, with a deck's colors before it when they're known."""
        if colors:
            pips = Pips(14)
            pips.set_colors(colors)
            self.box.addWidget(HBox(pips, widget, spacing=8))
        else:
            self.box.addWidget(widget)

    def name_text(self, content):
        widget = Text(content, wrap=True)
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return widget

    def show_decks(self, match, archetypes, names, colors="", their_colors="",
                   archetype_colors=None):
        self.section("Your archetype")
        self.with_colors(self.name_text(match.deck_name), colors)
        if match.your_archetype and match.your_archetype != match.deck_name:
            self.text(match.your_archetype, "muted")
        if match.your_list and match.your_list != match.deck_key:
            self.text(f"Deck: {match.your_list}", "muted")
        self.section("Their deck")
        if match.opp_deck:
            self.text(match.opp_deck)  # what your deck signatures call it
        if match.removed_on or (match.added_by_you and match.added is None):
            # nothing to change: it counts nowhere, or it's one you added whose file can't be read
            self.with_colors(self.name_text(match.opp_archetype or "Not known"), their_colors)
            return
        self.box.addSpacing(2)
        if match.added_by_you:  # a new archetype is asked its colors, which go with the match
            said = ({match.opp_archetype: match.added.opp_colors}
                    if match.opp_archetype and match.added.opp_colors else None)
            self.picker = NamePicker("Not known", names, match.opp_archetype,
                                     colors=archetype_colors, asks_colors="archetype",
                                     picked_colors=said)
            self.picker.combo.setToolTip("What their deck counts as, in every win rate")
        else:
            self.picker = ArchetypePicker(match.found_archetype, match.manual_archetype, names,
                                          archetype_colors)
        self.picker.chosen.connect(
            lambda name, key=match.match_id, picker=self.picker:
            self.archetype_chosen.emit(key, name, picker.chosen_colors()))
        combo = self.picker.combo
        combo.colors_in_box = not their_colors  # else the colors beside it say them
        combo.setMinimumContentsLength(10)  # narrower than its longest name, in a narrow panel
        self.with_colors(self.picker, their_colors)
        if match.added_by_you:
            return
        if match.manual_archetype:
            found = f"found {match.found_archetype}" if match.found_archetype else "none found"
            self.text(f"You set this · {found}", "muted")
        elif archetypes and not match.found_archetype:
            self.text("Too few of their cards seen to tell", "muted")

    def show_actions(self, match):
        """The buttons for what can be done with the match, and where its log is."""
        log = (self.button("  Read the game log", "scroll", self.log_requested, match)
               if match.log_file else None)
        if match.removed_on:
            buttons = [self.button("  Put it back", "restore", self.restore_requested, match,
                                   "primary"), log]
        elif match.added_by_you:
            buttons = ([self.button("  Edit", "edit", self.edit_requested, match),
                        self.button("  Delete", "remove", self.remove_requested, match)]
                       if match.added is not None else [])
        else:
            buttons = [log, self.button("  Remove", "remove", self.remove_requested, match)]
        buttons = [button for button in buttons if button is not None]
        if buttons:
            self.box.addWidget(HBox(*buttons, None, spacing=8))
        if match.log_file:
            name = Text(os.path.basename(match.log_file), "small", wrap=True)
            name.setToolTip(tip_text(match.log_file))
            self.box.addWidget(name)
        elif match.added_by_you:
            self.text("You added it yourself, so it has no log." if match.added is not None else
                      "You added it yourself. It can't be changed while added_matches.csv "
                      "can't be read.", "small")

    @staticmethod
    def button(content, icon, signal, match, kind=None):
        button = Button(content, kind)
        button.setIcon(theme.icon(icon, "on_fill" if kind == "primary" else "ink"))
        button.clicked.connect(lambda: signal.emit(match))
        return button


class MatchesPage(DataPage):
    key, title = "matches", "Matches"
    log_requested = Signal(object)
    archetype_chosen = Signal(str, str, str)  # match id, the archetype their deck counts as, colors
    add_requested = Signal()
    bulk_add_requested = Signal()  # several matches at once
    edit_requested = Signal(object)  # a match you added, to change
    remove_requested = Signal(object)
    restore_requested = Signal(object)

    COLUMNS = [
        Column("Date", "muted", 112, "left", True),
        Column("Opponent", "text", 160, "left", False),
        Column("Result", "result", 72, "center", False),
        Column("Score", "number", 66, "center", True),
        Column("Games", "games", 96, "left", False),
        Column("Your archetype", "text", None, "left", False, pips_after=True),
        Column("Their deck", "text", 160, "left", False, pips_after=True),
    ]
    THEIR_DECK = 6  # shown when some match has a name for their deck
    ADDED, REMOVED = "added", "removed"  # the menu's choices of the matches you changed
    RESULTS = [("All results", None), ("Wins", "W"), ("Losses", "L")]
    YOURS = [("Added by you", ADDED), ("Removed by you", REMOVED)]

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        self.result = Combo(self.RESULTS)
        self.result.insertSeparator(self.result.count())
        for content, data in self.YOURS:
            self.result.addItem(content, data)
        self.result.setToolTip("Which matches to list: by result, or the ones you added or "
                               "removed (those count nowhere, whatever the deck or period)")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Opponent, their deck or a card")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(220)
        self.search.setMaximumWidth(380)
        self.search_action = self.search.addAction(theme.icon("search"),
                                                   QLineEdit.ActionPosition.LeadingPosition)
        self.record = ElidedLabel("", "muted")
        self.record.setAlignment(ALIGN["right"])
        self.add_button = Button("  Add match")
        self.add_button.setToolTip("Add a match no log has: one you played on paper, say")
        self.add_button.clicked.connect(self.add_requested.emit)
        self.bulk_button = Button("  Add several")
        self.bulk_button.setToolTip("Add several matches at once: the rounds of an event on "
                                    "paper, say")
        self.bulk_button.clicked.connect(self.bulk_add_requested.emit)
        filters = HBox(self.result, self.search, self.record, self.add_button, self.bulk_button)
        filters.layout().setStretch(1, 2)
        filters.layout().setStretch(2, 1)
        layout.addWidget(filters)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(16)
        table_card = Card(margins=(6, 6, 6, 6))
        self.table = Table(self.COLUMNS, 0, "No matches fit these filters",
                           optional=(3, 4, self.THEIR_DECK), stretch_min=120)
        table_card.body.addWidget(self.table)
        self.panel = MatchPanel()
        self.panel.log_requested.connect(self.log_requested.emit)
        self.panel.archetype_chosen.connect(self.archetype_chosen.emit)
        self.panel.edit_requested.connect(self.edit_requested.emit)
        self.panel.remove_requested.connect(self.remove_requested.emit)
        self.panel.restore_requested.connect(self.restore_requested.emit)
        split.addWidget(table_card)
        split.addWidget(self.panel)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([820, 370])
        layout.addWidget(split, 1)
        self.timer = QTimer(self)  # search as you type, once typing pauses
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.fill)
        self.search.textChanged.connect(lambda _: self.timer.start())
        self.result.currentIndexChanged.connect(lambda _: self.fill())
        self.table.picked.connect(self.show_match)
        self.table.opened.connect(self.open_match)

    def restyle(self):
        self.search_action.setIcon(theme.icon("search"))
        self.search.setClearButtonEnabled(False)  # its clear button keeps the icon it had
        self.search.setClearButtonEnabled(True)
        self.add_button.setIcon(theme.icon("add", "ink"))
        self.bulk_button.setIcon(theme.icon("addmany", "ink"))

    def refresh(self, scope):
        self.scope = scope
        named = any(m.their_deck for m in scope.matches)
        self.table.set_unwanted(() if named else (self.THEIR_DECK,))
        self.fill()

    def clear_filters(self):
        """Show every match of the deck, whatever the filters were."""
        quietly(self.search, self.search.clear)
        quietly(self.result, lambda: self.result.setCurrentIndex(0))
        self.fill()

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def search_for(self, words):
        """Show the matches with words in their opponent, their deck or their
        cards, whatever the filters were ("" for all of them)."""
        quietly(self.search, lambda: self.search.setText(words))
        quietly(self.result, lambda: self.result.setCurrentIndex(0))
        self.fill()

    @property
    def showing_removed(self):
        return self.result.currentData() == self.REMOVED

    def chosen(self):
        """The matches that fit the filters. The ones you removed are of
        every deck and period: they count in none."""
        show = self.result.currentData()
        words = self.search.text().strip().casefold()
        matches = self.scope.results.removed if show == self.REMOVED else self.scope.matches
        return [m for m in matches if m.matches_text(words) and (
            show in (None, self.REMOVED) or (m.added_by_you if show == self.ADDED
                                             else m.result == show))]

    def fill(self):
        self.timer.stop()
        if self.scope is None:
            return
        chosen = self.chosen()
        results = self.scope.results
        if not results and not results.removed:
            self.table.empty = NO_RESULTS
        elif self.showing_removed:
            self.table.empty = ("No removed matches fit the search" if results.removed else
                                "You haven't removed any matches")
        elif self.result.currentData() == self.ADDED:
            self.table.empty = ("None of the matches you added fit these filters"
                                if len(results.added) else "You haven't added any matches")
        else:
            self.table.empty = "No matches fit these filters"
        self.table.set_rows([self.row(m, results.deck_colors(m.deck_key), results.their_colors(m))
                             for m in chosen])
        if self.showing_removed:
            self.record.setText(f"{plural(len(chosen), 'match')} removed · they count nowhere"
                                if chosen else "")
            return
        record = MatchSet(chosen).match_record()
        self.record.setText(f"{plural(len(chosen), 'match')} · {record_text(record)} · "
                            f"{percent(record.rate)} won" if chosen else "No matches")

    @staticmethod
    def row(m, colors="", their_colors=""):
        saved_as = m.your_list if m.your_list and m.your_list != m.deck_key else ""
        return TableRow(
            key=m.match_id,
            cells=(nice_date(m.when) or m.date, m.opponent or "–", m.result_letter,
                   m.score_text, m.games_text,
                   m.deck_name, m.their_deck),
            sort=(m.date, m.opponent.casefold(), m.result, (m.won - m.lost, m.won),
                  m.games_text or None, (m.deck_name.casefold(), saved_as.casefold()),
                  m.their_deck.casefold() or None),
            data=m, notes={1: "paper" if m.venue == PAPER else "added" if m.added_by_you else "",
                           5: saved_as},  # which of the archetype's decks it was
            pips={5: colors, 6: their_colors})

    def show_match(self, match):
        results = self.scope.results if self.scope else None
        known = results is not None and match is not None
        self.panel.show_match(match, bool(results and results.has_archetypes),
                              results.archetype_names(match.format) if known else (),
                              results.deck_colors(match.deck_key) if known else "",
                              results.their_colors(match) if known else "",
                              self.archetype_colors)

    def archetype_colors(self, name):
        """An opponents' archetype's usual colors ("" when not known)."""
        results = self.scope.results if self.scope else None
        return results.archetype_colors().get(name, "") if results else ""

    def open_match(self, match):
        """A double-click or Enter: a match's log, or one you added to change."""
        if match.added_by_you:
            if match.added is not None and not match.removed_on:
                self.edit_requested.emit(match)
        elif match.log_file:
            self.log_requested.emit(match)

    def show_saved(self, match_id):
        """Pick the match with this id, clearing the filters if they hide it.
        False if it's still not shown: the deck or period picked leave it out."""
        if self.table.select_key(match_id):
            return True
        self.clear_filters()
        return self.table.select_key(match_id)
