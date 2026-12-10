"""An archetype's decks and their cards in numbers, for the deck stats page:
your cards, the cards your opponents showed against them, and how you did
against each archetype you faced (matchups).

Every deck counted toward an archetype has its win rates. Each card has the
games it was in the deck for: every game of the decks with it in the main
deck, games 2 and 3 of those with it in the sideboard (it may have come in),
and any game you played it in. Those split into the games you played it in
(cast it, played it, cycled it, discarded it or began the game with it, a
Leyline say, or it showed in play anyway, by a trigger, an ability, an
attack or a block, a creature Green Sun's Zenith found say; as the log has
it) and the ones you didn't, and how you did in each says how it does for
you. Take that as a hint rather than a verdict: a long game shows more of
your cards than a quick loss does, and a card seen in few games says little.

Only matches from logs count toward cards (no cards are seen in a match you
added), and only those played with one of the archetype's saved decks.

An opponent's card has the games it was seen in (they cast it, played it,
began the game with it or showed it otherwise, as the log has it) and the
rest of the games against the same decks, and your win rate in each. The
same warning goes double: a card seen in a game you lost quickly may just
have been the one that beat you, and every card is seen more in the long
games.

Nothing here draws.
"""

import collections

from ..history import WinLoss, is_basic_land
from .data import MatchSet


class GameChoice:
    """Which of a match's games count: every one, game 1 alone (pre-board:
    before sideboarding) or the games after it (post-board), as the deck
    stats' switch picks them; or game 1, 2 or 3 alone, as the tables have
    them, a column each."""

    ALL, PRE, POST = "all", "pre", "post"
    FIRST, SECOND, THIRD = "first", "second", "third"
    CHOICES = ((ALL, "All games"), (PRE, "Pre-board"), (POST, "Post-board"))  # the switch's
    EACH = (FIRST, SECOND, THIRD)  # the columns'
    LABELS = {**dict(CHOICES), FIRST: "Game 1", SECOND: "Game 2", THIRD: "Game 3"}
    NUMBERS = {PRE: 1, FIRST: 1, SECOND: 2, THIRD: 3}

    @classmethod
    def keeps(cls, which, game):
        if which == cls.POST:
            return after_board(game)
        number = cls.NUMBERS.get(which)
        return number is None or game_number(game) == number

    @classmethod
    def label(cls, which):
        """ "Pre-board", or "Game 2", say."""
        return cls.LABELS[which]


def game_number(game):
    """A game's number in its match; 1 if its log didn't say."""
    return game.number or 1


def after_board(game):
    """Whether a game came after sideboarding: game 2 or 3."""
    return game_number(game) >= 2


def span_text(values):
    """ "4" for one number, "2–4" for several."""
    low, high = min(values), max(values)
    return str(low) if low == high else f"{low}–{high}"


def copies_text(n):
    return "1 copy" if n == 1 else f"{n} copies"


class DeckRecord:
    """A deck counted toward an archetype (deck_list, a DeckList), or all of
    them together (deck_list None, with a name and colors of its own), and its
    matches."""

    def __init__(self, deck_list, matches, name="", colors=""):
        self.deck_list = deck_list
        self.name = deck_list.name if deck_list is not None else name
        self.colors = deck_list.colors if deck_list is not None else colors
        self.matches = MatchSet(matches)

    def __repr__(self):
        return f"DeckRecord({self.name!r}, {len(self.matches)} matches)"

    @property
    def is_all(self):
        return self.deck_list is None

    @property
    def saved(self):
        return self.deck_list.saved if self.deck_list is not None else None

    @property
    def count(self):
        return len(self.matches)

    @property
    def last(self):
        return self.matches.last

    def match_record(self):
        return self.matches.match_record()

    def game_record(self, which=GameChoice.ALL):
        """Its games won and lost: every game as the scores have them (with
        games 1 and 2 of a match you added without saying who won game 1),
        or those picked, as each game's result has it."""
        if which == GameChoice.ALL:
            return self.matches.game_record()
        return WinLoss.of(g.result for g in self.matches.games() if GameChoice.keeps(which, g))


class Matchup(DeckRecord):
    """The matches against one archetype (name "" for those whose
    archetype isn't known)."""

    def __init__(self, name, matches, colors=""):
        super().__init__(None, matches, name, colors)

    def __repr__(self):
        return f"Matchup({self.name!r}, {len(self.matches)} matches)"

    @property
    def is_all(self):
        return False

    @property
    def known(self):
        return bool(self.name)


def one_game(result):
    """A game won ("W") or lost as a WinLoss."""
    return WinLoss(1, 0) if result == "W" else WinLoss(0, 1)


class FacedStat:
    """One card opponents showed in some games against an archetype's decks:
    how you did in the games they showed it in (seen) and in the rest
    (unseen), the matches it was seen in, and the archetypes that showed it
    (in how many of those matches each, and your record in them)."""

    FEW = 5  # games on either side below which comparing them says little

    def __init__(self, name):
        self.name = name
        self.seen = WinLoss()
        self.unseen = WinLoss()
        self.match_ids = set()
        self.archetypes = collections.Counter()  # "" for an archetype not known
        self.records = collections.defaultdict(WinLoss)  # an archetype -> those matches' record
        self.last = None  # when it was seen last

    def __repr__(self):
        return f"FacedStat({self.name!r}, seen in {self.seen.total} games)"

    def add(self, result, match):
        """Count a game of a match that they showed it in."""
        self.seen += one_game(result)
        if match.match_id not in self.match_ids:
            self.match_ids.add(match.match_id)
            self.archetypes[match.opp_archetype] += 1
            self.records[match.opp_archetype] += WinLoss.of([match.result])
        if match.when is not None and (self.last is None or match.when > self.last):
            self.last = match.when

    def count_rest(self, total):
        """The games of total (a WinLoss of every game counted) it wasn't seen in."""
        self.unseen = WinLoss(total.wins - self.seen.wins, total.losses - self.seen.losses)

    @property
    def games(self):
        return self.seen.total + self.unseen.total

    @property
    def matches(self):
        return len(self.match_ids)

    @property
    def seen_rate(self):
        """The share of the games it was seen in, or None with none."""
        return self.seen.total / self.games if self.games else None

    @property
    def difference(self):
        """Your win rate when they showed it less the one when they didn't,
        or None without games of both."""
        if self.seen.rate is None or self.unseen.rate is None:
            return None
        return self.seen.rate - self.unseen.rate

    @property
    def few(self):
        return min(self.seen.total, self.unseen.total) < self.FEW

    def shown_by(self):
        """[(archetype, matches, your record in them)] for the archetypes that
        showed it, the most first ("" for those not known, last)."""
        return [(name, n, self.records[name]) for name, n in
                sorted(self.archetypes.items(),
                       key=lambda item: (not item[0], -item[1], item[0].casefold()))]


class CardStat:
    """One card in some games of an archetype's decks: how you did in the
    games it was in the deck for, when you played it and when you didn't, and
    its copies in the decks counted (main and side: the copies in each, 0 in
    one without it)."""

    FEW = 5  # games on either side below which comparing them says little

    def __init__(self, name, card=None):
        self.name = name
        self.card = card  # a DeckCard: its type, cost and colors (None if no list has it)
        self.played = WinLoss()  # the games you played it in
        self.unplayed = WinLoss()  # the games it was in the deck for that you didn't
        self.main = set()
        self.side = set()

    def __repr__(self):
        return f"CardStat({self.name!r}, {self.played} played, {self.unplayed} not)"

    def add(self, result, played):
        """Count a game won ("W") or lost, that you played it in or not."""
        game = WinLoss(1, 0) if result == "W" else WinLoss(0, 1)
        if played:
            self.played += game
        else:
            self.unplayed += game

    @property
    def games(self):
        return self.played.total + self.unplayed.total

    @property
    def play_rate(self):
        """The share of its games you played it in, or None with none."""
        return self.played.total / self.games if self.games else None

    @property
    def difference(self):
        """Your win rate when you played it less the one when you didn't, or
        None without games of both."""
        if self.played.rate is None or self.unplayed.rate is None:
            return None
        return self.played.rate - self.unplayed.rate

    @property
    def few(self):
        """Whether either side has too few games to compare them."""
        return min(self.played.total, self.unplayed.total) < self.FEW

    @property
    def in_lists(self):
        """Whether any deck counted has it (a card played but in none: a deck
        changed since)."""
        return any(self.main) or any(self.side)

    @property
    def sideboard_only(self):
        return not any(self.main) and any(self.side)

    @property
    def in_sideboard(self):
        """Whether a deck counted has it in the sideboard (in the main deck too, maybe)."""
        return any(self.side)

    def copies_text(self):
        """ "4"; "2–4" when the decks differ; "SB 2" in the sideboard; "–" in none."""
        parts = [span_text(self.main)] if any(self.main) else []
        if any(self.side):
            parts.append("SB " + span_text(self.side))
        return " · ".join(parts) or "–"

    def copies_sort(self):
        return max(self.main, default=0), max(self.side, default=0)


class ArchetypeStats:
    """An archetype's decks (lists: its DeckLists, the latest saved first) and
    its matches (those of a period, say), in numbers: each deck's results
    (decks; all of them together are everything) and its cards' (cards)."""

    def __init__(self, name, lists, matches, colors=""):
        self.name = name
        named = {}
        for deck_list in lists:  # matches name their deck; of two of a name, the latest
            named.setdefault(deck_list.name, deck_list)
        self.lists = list(named.values())
        self.matches = list(matches)
        by_list = collections.defaultdict(list)
        for m in self.matches:
            by_list[m.your_list].append(m)
        self.everything = DeckRecord(None, self.matches, "All decks", colors)
        self.decks = [DeckRecord(d, by_list.get(d.name, [])) for d in self.lists]
        # the games whose cards count: the decided games of matches from logs, with their deck
        self.games = [(g, named[m.your_list]) for m in self.matches
                      if not m.added_by_you and m.your_list in named
                      for g in m.games if g.decided]
        self.uncounted = sum(1 for m in self.matches
                             if m.added_by_you or m.your_list not in named)
        self.known = {}  # a card's name -> the DeckCard of it in the first list that has it
        for deck_list in self.lists:
            for card in deck_list.main + deck_list.side:
                self.known.setdefault(card.name, card)
        self.counted = {}  # a list's name -> its copies of each card, main deck and sideboard

    def __repr__(self):
        return f"ArchetypeStats({self.name!r}, {len(self.lists)} decks)"

    def deck(self, name):
        """The DeckRecord of one of its decks, by name, or None."""
        return next((d for d in self.decks if d.name == name), None)

    def copies(self, deck_list):
        """({card: copies in the main deck}, {card: copies in the sideboard})."""
        found = self.counted.get(deck_list.name)
        if found is None:
            main, side = collections.Counter(), collections.Counter()
            for card in deck_list.main:
                main[card.name] += card.copies
            for card in deck_list.side:
                side[card.name] += card.copies
            found = self.counted[deck_list.name] = (main, side)
        return found

    def games_of(self, deck=None, which=GameChoice.ALL):
        """[(game, its DeckList)]: the games whose cards count of a deck (a
        DeckRecord; None, or everything, for every deck), of those picked."""
        mine = deck.deck_list if deck is not None else None
        return [(g, d) for g, d in self.games
                if (mine is None or d is mine) and GameChoice.keeps(which, g)]

    def lists_counted(self, deck=None, which=GameChoice.ALL):
        """The lists a card's copies are counted in: a deck's own, or for
        every deck those its games were played with (every list, if none)."""
        if deck is not None and not deck.is_all:
            return [deck.deck_list]
        used = {d.name for _, d in self.games_of(None, which)}
        return [d for d in self.lists if d.name in used] or list(self.lists)

    @staticmethod
    def could_be_in(game, main, side):
        """The cards a game could have had: its deck's main deck, its
        sideboard too after sideboarding, and those you played."""
        names = set(main) | game.your_cards
        if after_board(game):
            names |= set(side)
        return names

    def cards(self, deck=None, which=GameChoice.ALL):
        """A CardStat for each card of a deck (of every deck counted, for
        everything), and any other card you played with it, in the games
        picked: its main deck in the deck's order, then its sideboard, then
        the others."""
        lists = self.lists_counted(deck, which)
        games = self.games_of(deck, which)
        section = {}  # a card -> 0 in a main deck, 1 in a sideboard only, 2 in neither
        for deck_list in lists:
            for rank, cards in ((0, deck_list.main), (1, deck_list.side)):
                for card in cards:
                    section[card.name] = min(section.get(card.name, rank), rank)
        for game, _ in games:
            for name in game.your_cards:
                section.setdefault(name, 2)

        def order(name):
            card = self.known.get(name)
            return section[name], card.order if card is not None else (99, 99, name.casefold())

        stats = {name: CardStat(name, self.known.get(name)) for name in sorted(section, key=order)}
        for deck_list in lists:
            main, side = self.copies(deck_list)
            for name, stat in stats.items():
                stat.main.add(main.get(name, 0))
                stat.side.add(side.get(name, 0))
        for game, deck_list in games:
            main, side = self.copies(deck_list)
            for name in self.could_be_in(game, main, side):
                stats[name].add(game.result, name in game.your_cards)
        return list(stats.values())

    def card(self, name, deck=None, which=GameChoice.ALL):
        """The CardStat of one card, or None if the deck has no such card."""
        return next((stat for stat in self.cards(deck, which) if stat.name == name), None)

    # What your opponents showed, and who they were

    def faced_games(self, deck=None, which=GameChoice.ALL):
        """[(game, match)]: the decided games picked of a deck's matches (of
        every deck's, for None or everything) from logs, which show what
        opponents played."""
        record = deck if deck is not None else self.everything
        return [(g, m) for m in record.matches if not m.added_by_you
                for g in m.games if g.decided and GameChoice.keeps(which, g)]

    def faced(self, deck=None, which=GameChoice.ALL, is_land=is_basic_land):
        """A FacedStat for each card opponents showed in the games picked of a
        deck (of every deck), but those is_land(card) is true of (the basic
        lands, unless it says otherwise): those seen in the most games first."""
        games = self.faced_games(deck, which)
        names = {name for g, _ in games for name in g.opp_cards}
        kept = {name for name in names if not is_land(name)}
        stats = {}
        for game, match in games:
            for name in game.opp_cards & kept:
                stat = stats.get(name)
                if stat is None:
                    stat = stats[name] = FacedStat(name)
                stat.add(game.result, match)
        total = WinLoss.of(g.result for g, _ in games)
        for stat in stats.values():
            stat.count_rest(total)
        return sorted(stats.values(),
                      key=lambda s: (-s.seen.total, -s.matches, s.name.casefold()))

    def faced_card(self, name, deck=None, which=GameChoice.ALL):
        """The FacedStat of one card opponents showed, in the games picked of
        a deck (of every deck); seen in none of them, maybe."""
        games = self.faced_games(deck, which)
        stat = FacedStat(name)
        for game, match in games:
            if name in game.opp_cards:
                stat.add(game.result, match)
        stat.count_rest(WinLoss.of(g.result for g, _ in games))
        return stat

    def matchups(self, deck=None):
        """A Matchup for each archetype the matches of a deck (of every deck)
        were against: the most played first, then the matches against
        archetypes not known."""
        record = deck if deck is not None else self.everything
        by_archetype = collections.defaultdict(list)
        for m in record.matches:
            by_archetype[m.opp_archetype].append(m)
        found = [Matchup(name, matches) for name, matches in by_archetype.items()]
        return sorted(found, key=lambda r: (not r.name, -r.count, r.name.casefold()))

    def by_copies(self, name, deck=None, which=GameChoice.ALL):
        """[(copies, record, decks)]: the games picked of a deck (of every
        deck), by how many copies of a card the main deck they were played
        with had, the most first, with how many decks had that many."""
        records = collections.defaultdict(WinLoss)
        decks = collections.defaultdict(set)
        for game, deck_list in self.games_of(deck, which):
            copies = self.copies(deck_list)[0].get(name, 0)
            records[copies] += WinLoss.of([game.result])
            decks[copies].add(deck_list.name)
        return [(n, records[n], len(decks[n])) for n in sorted(records, reverse=True)]

    def holders(self, name):
        """[(deck name, copies in its main deck, in its sideboard)] for each of
        its decks that has a card, the latest saved first."""
        found = []
        for deck_list in self.lists:
            main, side = self.copies(deck_list)
            if main.get(name) or side.get(name):
                found.append((deck_list.name, main.get(name, 0), side.get(name, 0)))
        return found

    def deck_with(self, name):
        """The name of the deck to see a card in: the one played last that
        has it, else the latest saved that does; "" if none does."""
        holding = {deck for deck, _, _ in self.holders(name)}
        played = sorted((d for d in self.decks if d.name in holding and d.last),
                        key=lambda d: d.last, reverse=True)
        if played:
            return played[0].name
        return next((d.name for d in self.lists if d.name in holding), "")

    def changes(self, deck):
        """How a deck's cards differ from those of the deck of the archetype
        saved just before it: (that DeckList, the main deck's changes, the
        sideboard's), a change being (copies more, or fewer, card), the cards
        put in first. None for the first saved, or for every deck."""
        if deck is None or deck.is_all or deck.deck_list not in self.lists:
            return None
        at = self.lists.index(deck.deck_list)
        if at + 1 >= len(self.lists):
            return None
        before = self.lists[at + 1]
        old_main, old_side = self.copies(before)
        new_main, new_side = self.copies(deck.deck_list)
        return before, self.difference(old_main, new_main), self.difference(old_side, new_side)

    @staticmethod
    def difference(old, new):
        changed = [(new.get(name, 0) - old.get(name, 0), name) for name in set(old) | set(new)
                   if new.get(name, 0) != old.get(name, 0)]
        return sorted(changed, key=lambda change: (change[0] < 0, -abs(change[0]),
                                                   change[1].casefold()))
