"""The overview: your win rates, your form over time and your last matches'
results, how you do by situation, your decks, and the archetypes and cards
you face most (lands removed, if you like); all of it for every deck, or for
the one the deck menu picks."""

import html

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QGridLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget

from ..charts import TrendChart
from ..lands import LandsSwitch
from ..theme import theme
from ..widgets import (Button, Card, FormStrip, HBox, MeterList, MeterRow, ScrollPane, Situations,
                       StatTile, SwitchCard, Text, WrapRow)
from ..wording import nice_date, percent, plural, record_text
from .base import DataPage


class Welcome(QWidget):
    """What the overview shows before there are any results."""

    update_requested = Signal()

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.addStretch(2)
        card = Card(margins=(40, 36, 40, 36))
        card.setFixedWidth(560)  # a set width, so the wrapped text gets its full height
        card.body.setSpacing(10)
        self.logo = QLabel()
        self.logo.setFixedSize(48, 48)
        title = Text("Your match history starts here")
        title.setFont(theme.font(17, QFont.Weight.DemiBold, "display"))
        text = Text("Update results reads the game logs MTGO keeps on this computer, works out "
                    "which decks you and your opponents played, and saves it all to your "
                    "results folder. The one thing it downloads is the community's list of "
                    "archetypes; nothing about you is sent anywhere.", "muted", wrap=True)
        self.button = Button("  Update results", "primary")
        self.button.setMinimumHeight(40)
        self.button.setIconSize(QSize(18, 18))
        self.button.clicked.connect(self.update_requested.emit)
        hint = Text("If it can't tell which player is you, or your logs are somewhere else, "
                    "Settings has the fix.", "small", wrap=True)
        card.body.addWidget(self.logo)
        card.body.addSpacing(6)
        card.body.addWidget(title)
        card.body.addWidget(text)
        card.body.addSpacing(10)
        card.body.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        card.body.addWidget(hint)
        outer.addWidget(HBox(None, card, None))  # an alignment would cut the wrapped text short
        outer.addStretch(3)

    def restyle(self):
        self.logo.setPixmap(theme.sharp_logo(48))
        self.button.setIcon(theme.icon("refresh", "on_fill"))

    def set_running(self, running):
        self.button.setEnabled(not running)
        self.button.setText("  Updating…" if running else "  Update results")


class FacedCards(QWidget):
    """The opponents card's Cards view: the cards opponents showed in the most
    matches, and a Remove lands switch (see LandsSwitch) that leaves out the
    lands among them. nonlands_changed says it was flipped; lands_wanted asks
    for an update that tells the lands apart."""

    nonlands_changed = Signal(bool)
    lands_wanted = Signal()

    LIMIT = 6
    TITLE, TIP = LandsSwitch.TITLE, LandsSwitch.TIP
    OLD_RESULTS, NO_CARD_DATABASE = LandsSwitch.OLD_RESULTS, LandsSwitch.NO_CARD_DATABASE

    def __init__(self, nonlands=False):
        super().__init__()
        self.matches = None
        self.lands = LandsSwitch(nonlands)
        self.switch, self.label = self.lands.switch, self.lands.label
        self.lands.changed.connect(self.switched)
        self.lands.lands_wanted.connect(self.lands_wanted.emit)
        self.list = MeterList("No opponents' cards in this period")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(14)
        box.addWidget(HBox(self.lands, None))
        box.addWidget(self.list)

    @property
    def nonlands(self):
        return self.lands.on

    def switched(self, on):
        self.show_cards()
        self.nonlands_changed.emit(on)

    def set_nonlands(self, on):
        """Have the lands out, or in, as another switch was set."""
        if on != self.lands.on:
            self.lands.set_on(on)
            self.show_cards()

    def set_matches(self, matches, results):
        self.matches = matches
        self.lands.set_results(results)
        self.show_cards()

    def show_cards(self):
        if self.matches is None:
            return
        lands_out = self.lands.removes
        self.list.set_rows([MeterRow(card, record, "match", plural(count, "match"))
                            for card, count, record in
                            self.matches.faced_cards(self.LIMIT, self.lands.is_land)],
                           "No opponents' cards but lands in this period" if lands_out else None)


class OverviewPage(DataPage):
    key, title = "overview", "Overview"
    update_requested = Signal()
    nonlands_changed = Signal(bool)  # the opponents' cards switched to leave lands out, or not
    lands_wanted = Signal()  # they were, but these results don't say which cards are lands

    RECENT = 20  # matches in the recent-form tile
    FORM = 10  # matches whose results show beside the trend's title
    FORM_SIZE, FORM_GAP = 20, 5  # each result's square, and the room between them
    ARCHETYPES, CARDS = range(2)  # the views of the opponents card
    DECKS_HEADINGS = {  # the middle card's, by whether a deck is picked
        False: ("Your archetypes", "Match win rate of the archetypes you played most"),
        True: ("Its decks", "Match win rate with each deck counted toward it"),
    }

    def __init__(self, nonlands=False):
        """nonlands: whether the opponents' cards leave the lands out."""
        super().__init__()
        self.results = None  # the results last shown, to know when new ones arrive
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)
        self.welcome = Welcome()
        self.welcome.update_requested.connect(self.update_requested.emit)
        self.stack.addWidget(self.welcome)
        dash = ScrollPane()
        self.stack.addWidget(dash)
        grid = QGridLayout(dash.body)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setSpacing(16)
        self.match_tile = StatTile("Match win rate", hero=True)
        self.game_tile = StatTile("Game win rate")
        self.recent_tile = StatTile(f"Last {self.RECENT} matches")
        self.count_tile = StatTile("Matches played")
        for i, tile in enumerate((self.match_tile, self.game_tile, self.recent_tile,
                                  self.count_tile)):
            grid.addWidget(tile, 0, i)
            grid.setColumnStretch(i, 1)
        self.form = FormStrip(self.FORM_SIZE, self.FORM_GAP)
        self.form.setFixedWidth(self.FORM * (self.FORM_SIZE + self.FORM_GAP) - self.FORM_GAP)
        self.form_title = Text("", "muted")
        self.form_box = HBox(self.form_title, self.form, spacing=10)
        self.trend_card = Card()
        self.trend_card.body.addLayout(self.trend_card.heading("Win rate over time", "",
                                                               self.form_box))
        self.trend = TrendChart(190)
        self.trend_card.body.addWidget(self.trend)
        grid.addWidget(self.trend_card, 1, 0, 1, 4)
        self.splits = Situations("No games in this period")
        self.decks = MeterList("")
        self.archetypes = MeterList("")
        self.faced = FacedCards(nonlands)
        self.faced.nonlands_changed.connect(self.nonlands_changed.emit)
        self.faced.lands_wanted.connect(self.lands_wanted.emit)
        splits_card = Card("Game win rate by situation",
                           "Games you won, by game and on the play or the draw")
        self.decks_card = Card(*self.DECKS_HEADINGS[False])  # or the deck's saved decks
        for card, rows in ((splits_card, self.splits), (self.decks_card, self.decks)):
            card.body.addWidget(rows)
            card.body.addStretch(1)
        self.opponents = SwitchCard("Your opponents", [
            ("Archetypes", self.archetypes, "Your match win rate against what they played most"),
            ("Cards", self.faced, "Your match win rate when an opponent showed it")])
        # side by side; in a narrow window, the situations over the other two
        self.bottom = WrapRow(splits_card, [self.decks_card, self.opponents])
        grid.addWidget(self.bottom, 2, 0, 1, 4)
        grid.setRowStretch(3, 1)

    def restyle(self):  # the change arrow's colour is redone by the refresh that follows
        self.welcome.restyle()

    def set_nonlands(self, on):
        """Leave the lands out of the opponents' cards, or not (as a switch
        elsewhere was set)."""
        self.faced.set_nonlands(on)

    def lands_asked(self):
        """An update is under way to tell the lands apart."""
        self.faced.lands.ask()

    def set_running(self, running):
        self.welcome.set_running(running)

    def refresh(self, scope):
        self.scope = scope
        self.stack.setCurrentIndex(1 if scope.results else 0)
        if scope.results is not self.results:
            # the first results: archetypes first, if they have them; results read again (an
            # update's) keep the view you had, unless it's archetypes and they have none
            first, self.results = self.results is None, scope.results
            if first or not scope.results.has_archetypes:
                self.opponents.show_view(self.ARCHETYPES if scope.results.has_archetypes
                                         else self.CARDS)
        matches = scope.matches
        self.show_tiles(scope)
        rolling = matches.rolling()
        self.trend_card.note.setText(f"Each point is your match win rate over the {rolling.run} "
                                     "matches up to it" if rolling
                                     else "Your match win rate over time")
        self.trend.set_points(rolling.points, "Play at least 10 matches in this period to see a "
                                              "trend")
        self.show_form(matches)
        self.splits.set_rows(matches.by_game(), matches.hands())
        self.show_decks(scope)
        usual = scope.results.archetype_colors()
        self.archetypes.set_rows(
            [MeterRow(name, record, "match", plural(count, "match"), usual.get(name, ""))
             for name, count, record in matches.opponent_archetypes(6)],
            "No archetypes named in this period" if scope.results.has_archetypes else
            "No archetypes in these results yet. Update results names them while Name "
            "archetypes is on in Settings.")
        self.faced.set_matches(matches, scope.results)

    def show_decks(self, scope):
        """Every archetype's match win rate; or, for the one picked, each of
        the decks counted toward it."""
        title, note = self.DECKS_HEADINGS[scope.deck is not None]
        self.decks_card.title.setText(title)
        self.decks_card.note.setText(note)
        if scope.deck is None:
            empty = (f"No archetypes {scope.recent.label}" if scope.hidden else
                     "No archetypes in this period")
            self.decks.set_rows([MeterRow(deck.name, deck.match_record, "match",
                                          plural(deck.count, "match"), deck.colors)
                                 for deck in scope.decks if deck.known][:6], empty)
        else:
            lists = scope.results.deck_lists
            self.decks.set_rows(
                [MeterRow(name, record, "match", plural(count, "match"),
                          getattr(lists.find(scope.deck.name, name), "colors", ""))
                 for name, count, record in scope.matches.saved_decks(6)],
                "No decks are counted toward it")

    def show_form(self, matches):
        """The last matches' results, a square each, the newest last."""
        last = matches.matches[-self.FORM:]
        self.form.set_matches(last)
        self.form_title.setText((f"Last {self.FORM} matches" if len(last) == self.FORM else
                                 f"Your {plural(len(last), 'match')}") + ", newest last")
        self.form_box.setVisible(bool(last))

    def show_tiles(self, scope):
        matches = scope.matches
        overall = matches.match_record()
        self.match_tile.set(percent(overall.rate),
                            f"{record_text(overall)} in {plural(len(matches), 'match')}"
                            if matches else "No matches here")
        games = matches.game_record()
        self.game_tile.set(percent(games.rate),
                           f"{record_text(games)} in {plural(games.total, 'game')}"
                           if games.total else "No games here")
        recent = matches.recent(self.RECENT)
        form = recent.match_record()
        change = (form.rate - overall.rate
                  if form.rate is not None and len(matches.decided()) > len(recent) else None)
        self.recent_tile.caption.setText(f"Last {plural(len(recent), 'match')}" if recent
                                         else "Recent matches")
        self.recent_tile.set(percent(form.rate), record_text(form) if recent else "–",
                             self.delta_text(change, scope.against))
        self.count_tile.set(f"{len(matches):,}",
                            f"{plural(len(matches.games()), 'game')} since "
                            f"{nice_date(matches.first)}" if matches.first else "–")

    @staticmethod
    def delta_text(change, against):
        """A change in win rate as rich text: the arrow wears the status colour,
        the words the label's ink."""
        if change is None or abs(change) < 0.0005:
            return ""
        up = change > 0
        arrow = f'<span style="color: {theme["good" if up else "bad"].name()};">' \
                f'{"▲" if up else "▼"}</span>'
        return f"{arrow}&nbsp;{abs(change) * 100:.1f} pts vs {html.escape(against)}"
