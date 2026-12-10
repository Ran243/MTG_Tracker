"""Your saved decks' lists as the last update wrote them (deck_lists.csv), for
the deck view: each saved deck's main deck and sideboard, by the deck it
counts as."""

import collections
import datetime as dt

from ..cards import CARD_TYPES
from ..mana import ManaCost, deck_colors
from ..text import parse_int

# what a deck view calls a group of each type of card
TYPE_TITLES = {"Creature": "Creatures", "Planeswalker": "Planeswalkers", "Battle": "Battles",
               "Instant": "Instants", "Sorcery": "Sorceries", "Artifact": "Artifacts",
               "Enchantment": "Enchantments", "Land": "Lands", "": "Other cards"}


class DeckCard:
    """A card in a list: its name, copies, type (one of CARD_TYPES, or ""
    when MTGO's card database didn't say), mana value (None when it didn't),
    mana cost (a ManaCost, false for none) and colors ("GW")."""

    def __init__(self, name, copies, kind="", mana_value=None, cost="", colors=""):
        self.name = name
        self.copies = copies
        self.kind = kind if kind in CARD_TYPES else ""
        self.mana_value = mana_value
        self.cost = cost if isinstance(cost, ManaCost) else ManaCost.parse(cost)
        self.colors = colors

    def __repr__(self):
        return f"DeckCard({self.copies} {self.name})"

    @property
    def order(self):
        """Its place in a list: by type, then mana value, then name."""
        rank = CARD_TYPES.index(self.kind) if self.kind else len(CARD_TYPES)
        return rank, 99 if self.mana_value is None else self.mana_value, self.name.casefold()


class DeckList:
    """One saved deck: its name, when it was saved, its format and archetype,
    and its main deck and sideboard (DeckCards, in order)."""

    def __init__(self, deck, name, saved=None, format="", archetype="", main=(), side=()):
        self.deck = deck  # the name of the deck it counts as
        self.name = name
        self.saved = saved  # a datetime, or None
        self.format = format
        self.archetype = archetype
        self.main = list(main)
        self.side = list(side)
        self._colors = None

    def __repr__(self):
        return f"DeckList({self.name!r}, {self.size}+{self.side_size})"

    @property
    def size(self):
        return sum(card.copies for card in self.main)

    @property
    def side_size(self):
        return sum(card.copies for card in self.side)

    @property
    def colors(self):
        """The colors its main deck is (see mana.deck_colors): "UR", "C" for
        colorless, "" when none of its cards is known."""
        if self._colors is None:
            self._colors = deck_colors(self.main)
        return self._colors

    def names(self):
        """Every card in it, once, main deck first."""
        return list(dict.fromkeys(card.name for card in self.main + self.side))

    def copies(self, name):
        """(copies in the main deck, copies in the sideboard) of a card."""
        return (sum(c.copies for c in self.main if c.name == name),
                sum(c.copies for c in self.side if c.name == name))

    def card(self, name):
        return next((c for c in self.main + self.side if c.name == name), None)

    def groups(self):
        """[(title, cards)]: the main deck by type, in CARD_TYPES' order, then
        the sideboard."""
        kinds = collections.OrderedDict((kind, []) for kind in CARD_TYPES + ("",))
        for card in self.main:
            kinds[card.kind].append(card)
        found = [(TYPE_TITLES[kind], cards) for kind, cards in kinds.items() if cards]
        if self.side:
            found.append(("Sideboard", self.side))
        return found


class DeckLists:
    """Every saved deck's list, by the deck it counts as, the latest saved
    first. rows: deck_lists.csv's."""

    def __init__(self, rows=()):
        found = collections.OrderedDict()
        for row in rows:
            key = (row["deck"], row["list"], row["saved"])
            deck_list = found.get(key)
            if deck_list is None:
                deck_list = found[key] = DeckList(row["deck"], row["list"],
                                                  self.parse_saved(row["saved"]), row["format"],
                                                  row["archetype"])
            card = DeckCard(row["card"], parse_int(row["copies"]) or 0, row["type"],
                            parse_int(row["mana_value"]), row.get("mana_cost", ""),
                            row.get("colors", ""))
            if card.name and card.copies > 0:
                (deck_list.side if row["section"] == "sideboard" else deck_list.main).append(card)
        self.by_deck = {}
        for deck_list in found.values():
            if deck_list.main or deck_list.side:
                deck_list.main.sort(key=lambda c: c.order)
                deck_list.side.sort(key=lambda c: c.order)
                self.by_deck.setdefault(deck_list.deck, []).append(deck_list)
        for lists in self.by_deck.values():
            lists.sort(key=lambda d: d.saved or dt.datetime.min, reverse=True)

    def __bool__(self):
        return bool(self.by_deck)

    def __contains__(self, deck):
        return deck in self.by_deck

    def decks(self):
        return list(self.by_deck)

    def of(self, deck):
        """A deck's lists, the latest saved first."""
        return self.by_deck.get(deck, [])

    def find(self, deck, name):
        """The list of a deck that has this name (the latest saved, if several
        do), or None."""
        return next((d for d in self.of(deck) if d.name == name), None)

    def deck_with(self, name):
        """The name of the deck that counts the list of this name (its latest
        saved, if several have it), or None."""
        found = [d for lists in self.by_deck.values() for d in lists if d.name == name]
        return max(found, key=lambda d: d.saved or dt.datetime.min).deck if found else None

    def current(self, deck, played=""):
        """The list a deck is now: the one named played (the one you played it
        with last), else the latest saved; None if it has none."""
        found = self.find(deck, played) if played else None
        return found or next(iter(self.of(deck)), None)

    @staticmethod
    def parse_saved(text):
        try:
            return dt.datetime.strptime(text, "%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            return None
