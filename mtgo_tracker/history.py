"""Your matches seen from your side: who you are in the logs, which deck you
played, what your opponent played, and the statistics of it all."""

import collections
import dataclasses

from .decks import DeckLibrary, DeckSignatures
from .mana import seen_colors

BASICS = {"plains", "island", "swamp", "mountain", "forest", "wastes"}
ONLINE, PAPER = "online", "paper"  # where a match was played: on MTGO, or across a table
VENUES = (ONLINE, PAPER)


@dataclasses.dataclass(frozen=True)
class WinLoss:
    """A record: so many won, so many lost."""
    wins: int = 0
    losses: int = 0

    def __add__(self, other):
        return WinLoss(self.wins + other.wins, self.losses + other.losses)

    @property
    def total(self):
        return self.wins + self.losses

    @property
    def rate(self):
        """The share won, or None with nothing decided."""
        return self.wins / self.total if self.total else None

    @classmethod
    def of(cls, results):
        """The record of some "W"/"L"/"?" results ("?" counts as neither)."""
        results = list(results)
        return cls(results.count("W"), results.count("L"))


def is_basic_land(card):
    return card.lower().replace("snow-covered ", "") in BASICS


class UnknownPlayer(Exception):
    """It couldn't tell which player is you. lines() says so for a person."""

    def __init__(self, user, counts):
        super().__init__(user)
        self.user = user
        self.counts = counts  # player -> matches they're in

    def lines(self):
        lines = [f"'{self.user}' isn't a player in any of these logs." if self.user
                 else "Couldn't tell which player is you."]
        if self.counts:
            lines.append("Most frequent players: " + ", ".join(
                f"{n} ({c})" for n, c in self.counts.most_common(5)))
        lines.append("Run it again with --user YourMTGOName.")
        return lines


class PlayerIdentifier:
    """Tells which player is you: the name you gave, matched case-insensitively,
    or else the one player in more matches than anybody else."""

    def __init__(self, user=None):
        self.user = user

    def identify(self, matches):
        """Your name as the logs spell it. Raises UnknownPlayer."""
        counts = collections.Counter(p for m in matches for p in m.players)
        hero = None
        if self.user:
            hero = next((n for n in counts if n.lower() == self.user.lower()), None)
        elif counts:
            top = counts.most_common(2)
            if len(top) == 1 or top[0][1] > top[1][1]:
                hero = top[0][0]
        if hero is None:
            raise UnknownPlayer(self.user, counts)
        return hero


class MatchRecord:
    """One match from your side, with the decks and archetypes on both sides."""

    def __init__(self, match, hero, your_deck="", saved_deck=None, opp_deck="", format="",
                 your_archetype=None, opp_archetype=None, opp_archetype_set=""):
        self.match = match
        self.hero = hero
        self.opponent = match.other(hero)
        self.outcome = match.outcome(hero)
        self.your_cards = match.cards(hero)
        self.opp_cards = match.cards(self.opponent)
        self.your_deck = your_deck  # its name: the bundle's, or from your deck signatures
        self.default_deck = ""  # the name your deck had before you gave it one ("" if you didn't)
        self.saved_deck = saved_deck  # the SavedDeck you played, if known
        self.deck_bundle = None  # in a match you added, the bundle of the deck you named
        self.opp_deck = opp_deck  # from your deck signatures, or ""
        self.format = format  # your saved deck's format, or ""
        self.your_archetype = your_archetype  # Archetype or None
        self.opp_archetype = opp_archetype  # the one found from their cards
        self.opp_archetype_set = opp_archetype_set  # the name you set yourself, or ""
        self.opp_colors = ""  # the colors of the spells they showed, like "UR" (see seen_colors)

    def __repr__(self):
        return f"MatchRecord({self.match.match_id!r}, {self.result} vs {self.opponent!r})"

    @property
    def their_archetype(self):
        """The archetype their deck counts as: the one you set, or else the one
        found ("" if neither)."""
        if self.opp_archetype_set:
            return self.opp_archetype_set
        return self.opp_archetype.name if self.opp_archetype else ""

    @property
    def when(self):
        return self.match.when

    @property
    def games(self):
        return self.match.games

    @property
    def result(self):
        return self.outcome.result

    @property
    def game_record(self):
        return WinLoss(self.outcome.won, self.outcome.lost)

    @property
    def added(self):
        """The AddedMatch it is, if you added it yourself; None for a match from a log."""
        return self.match.added

    @property
    def venue(self):
        """Where it was played: online for a match from a log, and where you
        said for one you added."""
        return self.added.venue if self.added is not None else ONLINE

    @property
    def bundle(self):
        return self.saved_deck.bundle if self.saved_deck else self.deck_bundle

    def notes(self):
        """What's uncertain about the result, game by game; for a match you
        added, that you did, and your note."""
        if self.added is not None:
            notes = ["added by hand"]
            if self.result == "?":
                notes.append(f"tied {self.outcome.score}")
            if not self.added.first_told:
                notes.append("who won game 1 not said")
            if self.added.notes:
                notes.append(self.added.notes)
            return notes
        notes = [self.outcome.note] if self.outcome.note else []
        for g in self.games:
            if g.winner is None:
                notes.append(f"G{g.number} has no result")
            elif g.inferred_from:
                notes.append(f"G{g.number} result inferred")
        return notes


class HistoryBuilder:
    """Puts together what's known about each of your matches: your deck (your
    saved deck, or failing that your deck signatures), your opponent's and
    its colors, with a classifier both archetypes, the archetypes you set
    yourself (manual: match id -> name), and the names you gave your decks
    (deck_names, an edits.DeckNames).

    In a match you added (match.added) nothing was seen: your deck is the one
    you named, and their archetype the one you gave."""

    def __init__(self, hero, library=None, signatures=None, classifier=None, manual=None,
                 deck_names=None):
        self.hero = hero
        self.library = library if library is not None else DeckLibrary()
        self.signatures = signatures if signatures is not None else DeckSignatures()
        self.classifier = classifier
        self.manual = dict(manual or {})
        self.deck_names = deck_names

    def build(self, matches):
        if self.classifier and self.library:
            self.library.classify(self.classifier)
        played = ({m.match_id: self.saved_deck(m) for m in matches} if self.library else {})
        self.library.name_bundles(collections.Counter(played.values()))
        if self.deck_names:
            self.library.rename_bundles(self.deck_names.names(
                [(bundle.name, bundle.list_names) for bundle in self.library.bundles]))
        formats = collections.Counter(d.format for d in played.values() if d and d.format)
        usual_format = formats.most_common(1)[0][0] if formats else ""
        records = [self.record(m, played.get(m.match_id), usual_format) for m in matches]
        return MatchHistory(self.hero, records, self.library, self.signatures,
                            archetypes=self.classifier is not None)

    def saved_deck(self, match):
        """The saved deck you played: the one that fits the cards you played,
        or in a match you added, the one you named."""
        if match.added is not None:
            return self.library.saved_deck_named(match.added.your_list)
        return self.library.identify(match, self.hero)

    def record(self, match, saved_deck, usual_format):
        if match.added is not None:
            return self.added_record(match, saved_deck)
        record = MatchRecord(match, self.hero, saved_deck=saved_deck)
        if saved_deck:
            record.your_deck = saved_deck.bundle.name
            record.default_deck = saved_deck.bundle.default_name
            record.format = saved_deck.format
        else:
            label = self.signatures.label(record.your_cards)
            record.your_deck = self.named(label)
            record.default_deck = label if record.your_deck != label else ""
        record.opp_deck = self.signatures.label(record.opp_cards)
        record.opp_colors = self.colors_seen(record.opp_cards)
        record.opp_archetype_set = self.manual.get(match.match_id, "")
        if self.classifier:
            playing = record.format or usual_format  # both players are in the same format
            record.your_archetype = (saved_deck.archetype if saved_deck else
                                     self.seen_archetype(record.your_cards, playing, match.when))
            record.opp_archetype = self.seen_archetype(record.opp_cards, playing, match.when)
        return record

    def added_record(self, match, saved_deck):
        """A match you added. Your deck goes by the name its bundle has now when
        it names one of your saved decks (or a bundle), so the match follows
        the deck; otherwise by the name you gave it. The saved deck it names,
        if it's one of yours, is the one it was played with."""
        added = match.added
        bundle = saved_deck.bundle if saved_deck else self.library.bundle_named(added.your_deck)
        record = MatchRecord(match, self.hero, saved_deck=saved_deck,
                             your_deck=bundle.name if bundle else self.named(added.your_deck),
                             format=added.format or (bundle.format if bundle else ""),
                             your_archetype=bundle.archetype if bundle else None,
                             opp_archetype_set=self.manual.get(match.match_id, "")
                             or added.opp_archetype)
        record.deck_bundle = bundle
        record.opp_colors = added.opp_colors  # what you said their deck's colors were
        if bundle:
            record.default_deck = bundle.default_name
        elif record.your_deck != added.your_deck:
            record.default_deck = added.your_deck
        return record

    def named(self, name):
        """A deck's name as you renamed it, for a deck of no saved decks (one
        your deck signatures name); name if you didn't."""
        return self.deck_names.name_for(name) if self.deck_names and name else name

    def colors_seen(self, cards):
        """The colors of the spells a player showed ("" without MTGO's card database)."""
        card_db = self.library.card_db
        return seen_colors(card_db.facts_named(name) for name in cards) if card_db else ""

    def seen_archetype(self, cards, format_name, when):
        """The archetype of the cards a player showed; None if they showed only
        basic lands (those still count towards the deck's colours)."""
        if all(is_basic_land(card) for card in cards):
            return None
        return self.classifier.classify_seen(cards, format_name, when)


class DeckStats:
    """The record of one of your decks (or archetypes) across matches."""

    def __init__(self, name, lists=(), archetype="", format="", known=True):
        self.name = name
        self.lists = list(lists)  # the saved decks counted as it, the one naming it first
        self.archetype = archetype
        self.format = format
        self.known = known  # False for the matches whose deck isn't known
        self.default_name = ""  # the name it had before you gave it one ("" if you didn't)
        self.matches = 0
        self.match_record = WinLoss()
        self.game_record = WinLoss()
        self.first_played = self.last_played = None

    def add(self, record):
        self.matches += 1
        self.match_record += WinLoss.of([record.result])
        self.game_record += record.game_record
        if self.first_played is None:
            self.first_played = record.when
        self.last_played = record.when


class MatchHistory:
    """All your matches, oldest first, and what they add up to."""

    UNKNOWN_ARCHETYPE = "(unknown)"

    def __init__(self, hero, records, library=None, signatures=None, archetypes=False):
        self.hero = hero
        self.records = list(records)
        self.library = library if library is not None else DeckLibrary()
        self.signatures = signatures if signatures is not None else DeckSignatures()
        self.archetypes = archetypes  # whether it named archetypes

    def __len__(self):
        return len(self.records)

    def __iter__(self):
        return iter(self.records)

    @property
    def first(self):
        return self.records[0].when

    @property
    def last(self):
        return self.records[-1].when

    def match_record(self, records=None):
        return WinLoss.of(r.result for r in (self.records if records is None else records))

    def unclear(self):
        """How many matches have no clear result."""
        return len(self.records) - self.match_record().total

    def recent(self, n=20):
        return self.records[-n:]

    def decided_games(self):
        return [g for r in self.records for g in r.games if g.winner is not None]

    def game_splits(self):
        """(situation, record) for the ways a game can start, as games won and
        lost; situations with no games are left out."""
        hero = self.hero

        def on_play(g):
            return g.on_play == hero

        def on_draw(g):
            return g.on_play is not None and g.on_play != hero

        situations = [
            ("  on the play", on_play),
            ("  on the draw", on_draw),
        ]
        for number, board in ((1, "pre-board"), (2, "post-board"), (3, "post-board")):
            situations += [
                (f"  game {number} ({board})", lambda g, n=number: g.number == n),
                ("    on the play", lambda g, n=number: g.number == n and on_play(g)),
                ("    on the draw", lambda g, n=number: g.number == n and on_draw(g)),
            ]
        situations += [
            ("  kept 7", lambda g: g.kept_seven(hero)),
            ("  mulliganed", lambda g: g.mulliganed(hero)),
        ]
        decided = self.decided_games()
        # every game, from the scores: games 1 and 2 of a match you added without saying
        # who won game 1 count there, with no result of their own
        games = sum((r.game_record for r in self.records), WinLoss())
        splits = [("Games", games)] if games.total else []
        for label, keep in situations:
            chosen = [g for g in decided if keep(g)]
            if chosen:
                won = sum(g.winner == hero for g in chosen)
                splits.append((label, WinLoss(won, len(chosen) - won)))
        return splits

    def has_deck_names(self):
        return any(r.your_deck for r in self.records)

    def deck_stats(self, no_deck):
        """The record of each deck you played, most played first, with no_deck
        (matches whose deck isn't known) last."""
        table = {}
        for r in self.records:
            name = r.your_deck or no_deck
            stats = table.get(name)
            if stats is None:
                bundle = r.bundle
                stats = table[name] = DeckStats(
                    name, bundle.list_names if bundle else [],
                    bundle.archetype.name if bundle and bundle.archetype else "",
                    bundle.format if bundle else "", known=name != no_deck)
            stats.default_name = stats.default_name or r.default_deck
            stats.add(r)
        return sorted(table.values(), key=lambda s: (s.name == no_deck, -s.matches))

    def archetype_stats(self):
        """The record of each archetype you played, most played first."""
        table = {}
        for r in self.records:
            if r.your_archetype:
                name = r.your_archetype.name
                table.setdefault(name, DeckStats(name, archetype=name,
                                                 format=r.your_archetype.format)).add(r)
        return sorted(table.values(), key=lambda s: -s.matches)

    def opponent_decks(self):
        """(deck, your record against it) from your deck signatures, most met first."""
        return self.tally(r.opp_deck or "(unlabeled)" for r in self.records)

    def opponent_archetypes(self):
        """(archetype, your record against it), most met first, unknown last.
        The archetypes you set yourself count in place of the ones found."""
        tally = self.tally(r.their_archetype or self.UNKNOWN_ARCHETYPE for r in self.records)
        return sorted(tally, key=lambda item: item[0] == self.UNKNOWN_ARCHETYPE)

    def archetypes_set(self):
        """How many matches have an opponent's archetype you set yourself."""
        return sum(1 for r in self.records if r.opp_archetype_set)

    def matches_added(self):
        """How many of the matches you added yourself."""
        return sum(1 for r in self.records if r.added is not None)

    def tally(self, names):
        groups = collections.defaultdict(lambda: [0, 0])
        for name, r in zip(names, self.records):
            if r.result in ("W", "L"):
                groups[name][0 if r.result == "W" else 1] += 1
        return [(name, WinLoss(w, l)) for name, (w, l) in
                sorted(groups.items(), key=lambda kv: -sum(kv[1]))]

    def frequent_opponents(self, limit=5):
        """(opponent, your record, matches) for those you played more than once
        (a match you added without their name has no one to count toward)."""
        opponents = collections.defaultdict(lambda: [0, 0, 0])
        for r in self.records:
            if not r.opponent:
                continue
            tally = opponents[r.opponent]
            tally[2] += 1
            if r.result == "W":
                tally[0] += 1
            elif r.result == "L":
                tally[1] += 1
        repeat = sorted(((n, t) for n, t in opponents.items() if t[2] > 1),
                        key=lambda x: -x[1][2])[:limit]
        return [(name, WinLoss(w, l), n) for name, (w, l, n) in repeat]

    def faced_cards(self, limit=15):
        """(card, matches it was seen in) for opponents' cards, basic lands left out."""
        faced = collections.Counter()
        for r in self.records:
            faced.update(c for c in r.opp_cards if not is_basic_land(c))
        return faced.most_common(limit)
