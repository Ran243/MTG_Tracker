"""The window's pages. Each is a view: it shows what it's given and sends
signals for what it can't do itself.

    base       Page and DataPage, what every page has
    overview   your win rates, form, situations, decks and opponents
    deckstats  an archetype's decks: its Stats view and its Decklist view, one at a time
    cardstats  the Stats view: its decks' win rates, how each of their cards does, the
               cards opponents showed against them, and the matchups
    deckview   the Decklist view: a saved deck's cards, pictured (from Scryfall) or
               listed, with mana costs
    matches    every match, filtered, and the one picked in detail
    log        what the last update printed
    settings   the scraper's options, files and theme
"""

from .base import NO_RESULTS, DataPage, Page
from .cardstats import CardStatsPage
from .deckstats import DeckStatsPage
from .deckview import DeckViewPage
from .log import LogPage
from .matches import MatchesPage
from .overview import OverviewPage
from .settings import SettingsPage

__all__ = ["NO_RESULTS", "DataPage", "Page", "CardStatsPage", "DeckStatsPage", "DeckViewPage",
           "LogPage", "MatchesPage", "OverviewPage", "SettingsPage"]
