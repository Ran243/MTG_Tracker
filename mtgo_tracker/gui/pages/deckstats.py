"""The deck stats page: an archetype's decks in numbers (its Stats view, see
cardstats) and their lists of cards (its Decklist view, see deckview), one
at a time, picked beside the page's title. Going from one view to the other
keeps the archetype, and a deck picked in the stats shows its list."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout

from ..widgets import HBox, Segments
from .base import DataPage


class DeckStatsPage(DataPage):
    """Holds the Stats view (a CardStatsPage) and the Decklist view (a
    DeckViewPage); the window talks to each of them itself. The period menu
    applies to the stats; the decklist view's buttons show with it.
    view_changed says which view shows now."""

    key, title = "deckstats", "Deck stats"
    shows_deck = False  # each view has a menu of its own, which follows the header's
    view_changed = Signal(int)
    STATS, LIST = range(2)
    VIEWS = ("stats", "list")  # as the settings keep them

    def __init__(self, stats, lists, view=STATS):
        super().__init__()
        self.stats, self.lists = stats, lists
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        self.stack.addWidget(stats)
        self.stack.addWidget(lists)
        layout.addWidget(self.stack)
        self.switch = Segments(["Stats", "Decklist"])
        self.switch.setToolTip("Its decks' and cards' win rates, or a deck's list of cards")
        self.switch.changed.connect(self.show_view)
        self.actions = HBox(self.switch, lists.actions, spacing=16)  # its buttons go with its list
        self.show_view(view, follow=False)

    @property
    def view(self):
        return self.stack.currentIndex()

    @property
    def current(self):
        return self.stack.currentWidget()

    @property
    def shows_period(self):
        return self.current.shows_period

    def note(self):
        return self.current.note()

    def refresh(self, scope):
        self.scope = scope
        self.stats.refresh(scope)
        self.lists.refresh(scope)

    def restyle(self):
        self.stats.restyle()
        self.lists.restyle()

    def show_view(self, view, follow=True):
        """Show the stats or a deck's list; follow: with the archetype the
        other view showed (and, for the list, the deck picked in the stats)."""
        if follow and view != self.view:
            if view == self.LIST:
                self.list_follows()
            else:
                self.stats_follow()
        self.stack.setCurrentIndex(view)
        self.switch.set_index(view)
        self.lists.actions.setVisible(view == self.LIST)
        self.view_changed.emit(view)

    def list_follows(self):
        """Have the decklist show the archetype of the stats: the deck picked
        there, if one is, else the list shown before if it's the
        archetype's, else the one played last."""
        name, record = self.stats.name, self.stats.deck
        if not name:
            return
        wanted = record.name if record is not None and not record.is_all else ""
        shown = self.lists.deck_list
        if shown is None or shown.deck != name or (wanted and shown.name != wanted):
            self.lists.show_deck(name, wanted)

    def stats_follow(self):
        """Have the stats show the archetype of the list shown."""
        shown = self.lists.deck_list
        if shown is not None and shown.deck != self.stats.name:
            self.stats.show_archetype(shown.deck)
