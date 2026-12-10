"""The results folder read back for the window, and the statistics its pages show.

Nothing here draws: pages get a Scope (the matches of the period and deck
picked, and the decks to list) and ask it, or the MatchSets and DeckGroups it
hands out, for what they show.
"""

import collections
import csv
import datetime as dt
import os

from ..archetypes import ArchetypeClassifier
from ..edits import (ADDED_MATCHES, ADDED_PREFIX, ARCHETYPE_DECKS, DECK_NAMES, IMPORTED_DECKS,
                     MANUAL_ARCHETYPES, REMOVED_MATCHES, AddedMatches, ArchetypeDecks, DeckNames,
                     ImportedDecks, ManualArchetypes, RemovedMatches, tidy)
from ..history import ONLINE, PAPER, WinLoss, is_basic_land
from ..mana import COLORLESS, color_order
from ..recency import RecentDecks
from ..results import CARDS, DECK_LISTS, DECKS, GAMES, MATCHES, ResultsFolder
from ..text import parse_int
from .decklists import DeckLists
from .grouping import ArchetypeRegrouping
from .wording import nice_date, opponent_name, plural, range_text, record_text

RESULT_WORDS = {"W": "Won", "L": "Lost"}


def parse_date(text):
    try:
        return dt.datetime.strptime(text, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def split_cards(text):
    return [card for card in text.split("; ") if card]


class NameTaken(ValueError):
    """Another of your archetypes already has the name."""

    def __init__(self, name):
        super().__init__(f"another of your archetypes is called {name}")
        self.name = name


class GameResult:
    """One row of games.csv."""

    def __init__(self, row):
        self.row = row
        self.match_id = row["match_id"]
        self.number_text = row["game"]
        self.number = parse_int(row["game"])
        self.result = row["result"]
        self.play_draw = row["play_draw"]  # "play", "draw" or ""
        self.your_mulligans = parse_int(row["your_mulligans"])  # None when not known
        self.opp_mulligans = parse_int(row["opp_mulligans"])
        self.turns = parse_int(row["turns"])
        self.how_it_ended = row["how_it_ended"]  # like "you conceded"
        # the cards you played, cast, cycled, discarded, began it with or showed in play
        # anyway (none in a match you added)
        self.your_cards = frozenset(split_cards(row.get("your_cards") or ""))
        # and the ones your opponent showed in it
        self.opp_cards = frozenset(split_cards(row.get("opp_cards") or ""))

    @property
    def decided(self):
        return self.result in ("W", "L")

    def headline(self):
        """ "Game 2 · on the draw · 7 turns"."""
        parts = [f"Game {self.number_text}"]
        if self.play_draw:
            parts.append(f"on the {self.play_draw}")
        if self.turns:
            parts.append(plural(self.turns, "turn"))
        return " · ".join(parts)

    def detail(self):
        """ "You conceded · You kept 7, they mulliganed to 6"."""
        parts = [self.how_it_ended[:1].upper() + self.how_it_ended[1:]] if self.how_it_ended else []
        hands = []
        for who, mulligans in (("you", self.your_mulligans), ("they", self.opp_mulligans)):
            if mulligans is not None:
                hands.append(f"{who} kept 7" if mulligans == 0 else
                             f"{who} mulliganed to {7 - mulligans}")
        if hands:
            text = ", ".join(hands)
            parts.append(text[:1].upper() + text[1:])
        return " · ".join(parts)


class MatchResult:
    """One row of matches.csv, with its games. Their deck's archetype is the
    one you set yourself (manual_archetype), or else the one found. A match
    you added may have no opponent's name, and a level score (1–1) is a draw.

    For a match you added, added is the AddedMatch; for one you removed,
    removed_on says when. venue is where it was played: online or paper."""

    def __init__(self, row, games, no_deck, found_column=True):
        self.row = row
        self.added = None
        self.removed_on = ""
        self.match_id = row["match_id"]
        self.date = row["date"]
        self.when = parse_date(row["date"])
        self.opponent = row["opponent"]
        self.result = row["result"]  # "W", "L" or "?"
        self.score = row["score"]  # "2-1"
        won, _, lost = self.score.partition("-")
        self.won, self.lost = parse_int(won) or 0, parse_int(lost) or 0
        self.games_text = row["games"]  # a letter per game: "WLW"
        self.format = row["format"]
        self.deck_key = row["your_deck"]  # "" when your deck isn't known
        self.deck_name = row["your_deck"] or no_deck
        self.your_list = row["your_list"]
        self.your_archetype = row["your_archetype"]
        self.opp_deck = row["opp_deck"]
        # the colors of the spells they showed; "" in exports from before opp_colors
        self.opp_colors = row.get("opp_colors") or ""
        # exports from before opp_archetype_found have only the one found
        self.found_archetype = row["opp_archetype_found" if found_column else "opp_archetype"]
        # a match you added has only the one you gave; one from a log gets yours from
        # manual_archetypes.csv, if you set one
        self.manual_archetype = row["opp_archetype"] if self.added_by_you else ""
        # exports from before venue don't say: a match from a log was online, one you
        # added on paper (as one with no venue in added_matches.csv is)
        self.venue = row.get("venue") or (PAPER if self.added_by_you else ONLINE)
        self.cards_text = row["opp_cards"]
        self.opp_cards = split_cards(row["opp_cards"])
        self.your_cards = split_cards(row["your_cards"])
        self.notes = row["notes"]
        self.log_file = row["log_file"]
        self.games = games
        self.search = ""
        self.index_text()

    def __repr__(self):
        return f"MatchResult({self.match_id!r})"

    @property
    def added_by_you(self):
        """Whether you added it yourself (added is None only when
        added_matches.csv couldn't be read)."""
        return self.match_id.startswith(ADDED_PREFIX)

    @property
    def opp_archetype(self):
        """The archetype their deck counts as: the one you set, or the one found."""
        return self.manual_archetype or self.found_archetype

    def set_manual_archetype(self, name):
        self.manual_archetype = name
        self.index_text()

    def index_text(self):
        """What searching looks through: the opponent, their deck and their cards."""
        self.search = "\n".join((self.opponent, self.opp_deck, self.opp_archetype,
                                 self.cards_text)).casefold()

    @property
    def decided(self):
        return self.result in ("W", "L")

    @property
    def game_record(self):
        return WinLoss(self.won, self.lost)

    @property
    def score_text(self):
        return self.score.replace("-", "–")

    @property
    def opponent_text(self):
        """Their name, or "an unnamed opponent" for a match you added without it."""
        return opponent_name(self.opponent)

    @property
    def drawn(self):
        """Whether it's a match you added with a level score (1–1): a draw. (A
        log that ends level just doesn't say who won.)"""
        return self.result == "?" and self.added_by_you and self.won == self.lost > 0

    @property
    def result_letter(self):
        """ "W", "L", "D" for a draw, or "?"."""
        return "D" if self.drawn else self.result

    @property
    def outcome_text(self):
        """ "Won 2–1", "Drew 1–1", "No clear result 1–1"."""
        word = "Drew" if self.drawn else RESULT_WORDS.get(self.result, "No clear result")
        return f"{word} {self.score_text}"

    @property
    def their_deck(self):
        """What they played: your deck signatures' name for it, or its archetype."""
        return self.opp_deck or self.opp_archetype

    def matches_text(self, words):
        return not words or words in self.search


# what picking a deck for a match you add means (see Results.deck_choice): the deck it
# counts toward, by the name that goes by now ("" for none), the saved deck that ties
# the match to it ("" for none) and that deck's format ("" when not known)
DeckChoice = collections.namedtuple("DeckChoice", "deck saved_deck format")


class DeckInfo:
    """One row of decks.csv: what's known about a deck beyond its matches."""

    def __init__(self, row):
        self.name = row["deck"]
        self.archetype = row["archetype"]
        self.format = row["format"]
        self.lists = split_cards(row["lists"])  # saved deck names, separated the same way


class CardKinds:
    """What cards.csv says the cards shown are: each one's type, as MTGO's card
    database has it ("Land", "Instant", ...; "" for a card it doesn't know),
    and its mana cost. Exports from before cards.csv don't have it, and one
    that couldn't read the database has it empty; either way it still knows
    the basic lands."""

    LAND = "Land"

    def __init__(self, rows=()):
        rows = list(rows)
        self.kinds = {row["card"]: row["type"] for row in rows}
        self.costs = {row["card"]: row.get("mana_cost") or "" for row in rows}

    def kind(self, card):
        return self.kinds.get(card, "")

    def cost(self, card):
        """A card's mana cost as text ("{1}{U}"; "" for none, or not known)."""
        return self.costs.get(card, "")

    @property
    def known(self):
        """Whether it knows what any card is, and so tells lands from the rest."""
        return any(self.kinds.values())

    def is_land(self, card):
        """Whether a card is a land: as the card database says, or a basic
        land (a two-faced card is what its front is, so a spell that can be
        played as a land is a spell)."""
        return self.kinds.get(card) == self.LAND or is_basic_land(card)


class Results:
    """The files an export wrote, read back, with the changes you've made
    yourself since (see edits) made to them, so the window has them at once:
    the matches you added as added_matches.csv has them now, those you
    removed taken out (into removed), those put back since the last export
    back in, and your decks by the names you gave them. Exports from older
    versions lack some files and columns; those just come back empty."""

    USUAL_SHARE = 0.25  # a color is an archetype's when this share of its decks showed it

    def __init__(self, path):
        self.folder = path
        self.files = ResultsFolder(path)
        self.problems = []
        match_rows = self.read(MATCHES)
        found_column = "opp_archetype_found" in self.columns(MATCHES)
        game_rows = self.read(GAMES)
        deck_rows = self.read(DECKS)
        list_rows = self.read(DECK_LISTS)
        # the decks you put in archetypes, since the export too
        self.chosen = self.load(ArchetypeDecks, ARCHETYPE_DECKS.file_name)
        self.regrouping = ArchetypeRegrouping(deck_rows, list_rows, match_rows,
                                              self.chosen.groups())
        # the names you gave decks, the ones given since the export too: decks.csv
        # has each deck's name before you gave it one, so they're worked out from
        # those, as the next export will
        self.given_names = self.load(DeckNames, DECK_NAMES.file_name)
        defaults = {row["deck"]: row.get("default_name") or row["deck"] for row in deck_rows}
        given = self.given_names.names([(defaults[row["deck"]], split_cards(row["lists"]))
                                        for row in deck_rows])
        self.renames = {}  # a deck's name in the export -> the one it goes by now
        self.renamed = {}  # any other name a deck had, case ignored -> the one it has now
        self.defaults = {}  # a deck's name now -> its name before you gave it one
        for exported, default in defaults.items():
            now = given.get(default, default)
            self.defaults[now] = default
            if exported != now:
                self.renames[exported] = now
            for old in {exported, default} - {now}:
                self.renamed[old.casefold()] = now
        for table, column in ((match_rows, "your_deck"), (deck_rows, "deck"), (list_rows, "deck")):
            for row in table:
                row[column] = self.renames.get(row[column], row[column])
        self.decks = {row["deck"]: DeckInfo(row) for row in deck_rows}
        self.deck_lists = DeckLists(list_rows)
        # exports from before deck_lists.csv don't have it; one with no saved decks has a header
        self.has_deck_lists = bool(self.columns(DECK_LISTS))
        # and from before games.csv had the cards you played in each game, none
        self.has_game_cards = "your_cards" in self.columns(GAMES)
        # what each card shown is, which tells lands from the rest; exports from before
        # cards.csv don't have it, one that couldn't read MTGO's card database has a header
        self.card_kinds = CardKinds(self.read(CARDS))
        self.has_card_kinds = bool(self.columns(CARDS))
        self.updated = self.files.modified(MATCHES)
        # decks.csv names the matches no saved deck fits; matches.csv leaves their deck blank
        used = {row["your_deck"] for row in match_rows}
        self.no_deck = next((name for name, info in self.decks.items()
                             if name not in used and not info.lists), "(no deck)")
        games = collections.defaultdict(list)
        for row in game_rows:
            games[row["match_id"]].append(GameResult(row))
        self.manual = self.load(ManualArchetypes, MANUAL_ARCHETYPES.file_name)
        self.added = self.load(AddedMatches, ADDED_MATCHES.file_name)
        self.removed_matches = self.load(RemovedMatches, REMOVED_MATCHES)
        # the decks you imported; the export counts them, so they're in deck_lists.csv once
        # an update since has run
        self.imported = self.load(ImportedDecks, IMPORTED_DECKS.file_name)
        if self.imported.unusable:
            self.problems.append(f"left out {plural(len(self.imported.unusable), 'row')} of "
                                 f"{IMPORTED_DECKS.file_name} that can't be a card of a deck ("
                                 + "; ".join(self.imported.problems()) + ")")
        if self.added.unusable:
            self.problems.append(f"left out {plural(len(self.added.unusable), 'row')} of "
                                 f"{ADDED_MATCHES.file_name} that can't be a match ("
                                 + "; ".join(self.added.problems()) + ")")
        self.exported = {row["match_id"] for row in match_rows}  # what the last export counted
        matches = {}
        for row in match_rows:
            # matches.csv has the matches you added as they were; the file has them as they are
            if self.added.read_only or not row["match_id"].startswith(ADDED_PREFIX):
                matches[row["match_id"]] = MatchResult(row, games.get(row["match_id"], []),
                                                       self.no_deck, found_column)
        for added in self.added:
            matches[added.match_id] = self.added_result(added)
        self.removed_matches.forget(self.exported)  # put back, and counted by the export since
        self.removed = []  # the matches you removed, which count nowhere
        for entry in self.removed_matches.removed():
            match = matches.pop(entry.match_id, None) or self.kept_result(entry)
            match.removed_on = entry.removed_on
            self.removed.append(match)
        for entry in self.removed_matches.waiting():  # put back since the last export
            if entry.match_id not in matches:
                matches[entry.match_id] = self.kept_result(entry)
        self.matches = sorted(matches.values(), key=lambda m: m.date)
        every = {m.match_id: m for m in self.matches + self.removed}
        for match_id, name in self.manual.names().items():
            if match_id in every:
                every[match_id].set_manual_archetype(name)
        self.index()

    def read(self, table):
        try:
            return self.files.read(table)
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            self.problems.append(f"couldn't read {table.file_name} ({exc})")
            return []

    def columns(self, table):
        try:
            return self.files.columns(table)
        except (OSError, UnicodeDecodeError, csv.Error):
            return []  # read() has said what's wrong with the file

    def load(self, store, file_name):
        """One of the stores of your changes, read from its file; if that can't
        be read, an empty one that leaves the file alone (read_only)."""
        try:
            return store.load(self.files)
        except (OSError, ValueError, csv.Error) as exc:
            self.problems.append(f"couldn't read {file_name} ({exc})")
            return store(self.files, read_only=True)

    def index(self):
        """Look the matches up again after a change: by id, and when each
        deck's last match was (and so which list it's played with now)."""
        self.by_id = {m.match_id: m for m in self.matches}
        self.venues = {m.venue for m in self.matches}  # where they were played: online, paper
        self.colors = {}  # a deck's name -> its colors, worked out when asked for
        self.usual = None  # an archetype -> its usual colors (see archetype_colors)
        self.last_played = {}  # deck name -> when its last match was
        for m in self.matches:  # oldest first, so the last one stays
            if m.when:
                self.last_played[m.deck_name] = m.when

    def __bool__(self):
        return bool(self.matches)

    # The matches you added and removed

    def added_result(self, added):
        """A match you added, as the next export will count it."""
        deck = self.deck_of(added)
        match_row, game_rows = added.rows(deck.name if deck else self.current_name(added.your_deck),
                                          deck.archetype if deck else "",
                                          deck.format if deck else "",
                                          added.your_list if deck and added.your_list in deck.lists
                                          else "")
        match = MatchResult(match_row, [GameResult(row) for row in game_rows], self.no_deck)
        match.added = added
        return match

    def deck_of(self, added):
        """The deck of decks.csv a match you added was played with, as an
        export finds it: the one that counts its saved deck (the one saved
        last, when several have its name), or else the one of its name (case
        ignored); None if neither is a deck of saved decks."""
        decks = [d for d in self.decks.values() if d.lists]
        if added.your_list:
            found = self.decks.get(self.deck_counting(added.your_list) or "")
            if found is not None and found.lists:
                return found
        key = self.current_name(added.your_deck).casefold()
        return next((d for d in decks if key and d.name.casefold() == key), None)

    def kept_result(self, entry):
        """A match from what removed_matches.json kept of it."""
        row = dict.fromkeys(MATCHES.fields, "")
        row.update(entry.match)
        row["match_id"] = entry.match_id
        row["your_deck"] = self.current_name(self.regrouping.archetype_of.get(
            row["your_list"], row["your_deck"]))
        games = []
        for kept in entry.games:
            game = dict.fromkeys(GAMES.fields, "")
            game.update(kept, match_id=entry.match_id)
            games.append(GameResult(game))
        return MatchResult(row, games, self.no_deck)

    @staticmethod
    def change(store, make, undo):
        """Make a change to a store and save it, undoing it if it can't be
        saved (then raising OSError or ValueError)."""
        make()
        try:
            store.save()
        except (OSError, ValueError):
            undo()
            raise

    # The decks you imported

    def is_imported(self, list_name):
        """Whether one of your saved decks' lists is one you imported."""
        deck = self.imported.get(list_name)
        return deck is not None and deck.name == list_name

    def list_names(self):
        """The names of your saved decks, those you imported among them."""
        names = [deck_list.name for deck in self.deck_lists.decks()
                 for deck_list in self.deck_lists.of(deck)]
        return list(dict.fromkeys(names + [deck.name for deck in self.imported]))

    def import_deck(self, deck):
        """Keep a deck you imported (an edits.ImportedDeck), for the next
        update to count. Raises OSError or ValueError when it can't be saved."""
        old = self.imported.get(deck.name)
        self.change(self.imported, lambda: self.imported.put(deck),
                    lambda: self.imported.put(old) if old else self.imported.delete(deck.name))

    def delete_imported_deck(self, name):
        """Stop keeping a deck you imported; the next update leaves it out.
        Raises KeyError if it isn't one, and OSError or ValueError when the
        change can't be saved."""
        deck = self.imported.get(name)
        if deck is None:
            raise KeyError(name)
        self.change(self.imported, lambda: self.imported.delete(name),
                    lambda: self.imported.put(deck))

    def place(self, match, instead=None):
        """Have a match among the matches (in place of another, if given)."""
        if instead is not None:
            self.matches.remove(instead)
        self.matches.append(match)
        self.matches.sort(key=lambda m: m.date)
        self.index()

    def add_match(self, added):
        """Add a match you entered, and save it. Returns its MatchResult.
        Raises OSError or ValueError when it can't be saved."""
        return self.add_matches([added])[0]

    def add_matches(self, added):
        """Add matches you entered (AddedMatches), saving them together: all of
        them, or when they can't be saved, none. Returns their MatchResults.
        Raises OSError or ValueError when they can't be saved."""
        added = list(added)

        def put():
            for match in added:
                self.added.put(match)

        def take_out():
            for match in added:
                self.added.delete(match.match_id)

        self.change(self.added, put, take_out)
        matches = [self.added_result(match) for match in added]
        self.matches.extend(matches)
        self.matches.sort(key=lambda m: m.date)
        self.index()
        return matches

    def last_venue(self):
        """Where the match you added last was played (paper if you've added
        none): where a new one starts."""
        latest = list(self.added)[-1:]  # they come oldest first
        return latest[0].venue if latest else PAPER

    def update_match(self, added):
        """Save a change to a match you added. Returns its MatchResult. Raises
        KeyError for one that isn't here, OSError or ValueError when it can't
        be saved."""
        old = self.by_id[added.match_id]
        before = self.added.get(added.match_id)
        if before is None:
            raise KeyError(added.match_id)
        self.change(self.added, lambda: self.added.put(added), lambda: self.added.put(before))
        match = self.added_result(added)
        self.place(match, instead=old)
        return match

    def remove_match(self, match_id, when=None):
        """Take a match out of every figure, and save that: one you added is
        deleted, one from a log goes into removed. Returns it. Raises KeyError
        for a match that isn't here, OSError or ValueError when it can't be saved."""
        match = self.by_id[match_id]
        if match.added_by_you:
            added = match.added
            if added is None:
                raise ValueError(f"{self.added.path} couldn't be read, so it's left as it is")
            self.change(self.added, lambda: self.added.delete(match_id),
                        lambda: self.added.put(added))
        else:
            row = dict(match.row, opp_archetype=match.opp_archetype,
                       opp_archetype_found=match.found_archetype)
            before = self.removed_matches.get(match_id)
            self.change(self.removed_matches,
                        lambda: self.removed_matches.remove(match_id, row,
                                                            [g.row for g in match.games], when),
                        lambda: self.removed_matches.set_entry(match_id, before))
            match.removed_on = self.removed_matches.get(match_id).removed_on
            self.removed.append(match)
        self.matches.remove(match)
        self.index()
        return match

    def restore_match(self, match_id, when=None):
        """Put a match you removed back in every figure, and save that.
        Returns it. Raises KeyError for one that isn't removed, OSError or
        ValueError when it can't be saved."""
        match = next((m for m in self.removed if m.match_id == match_id), None)
        if match is None:
            raise KeyError(match_id)
        before = self.removed_matches.get(match_id)
        if match_id in self.exported:  # matches.csv still has it: nothing to keep
            make = lambda: self.removed_matches.set_entry(match_id, None)  # noqa: E731
        else:  # kept till the next export has it again
            make = lambda: self.removed_matches.put_back(match_id, when)  # noqa: E731
        self.change(self.removed_matches, make,
                    lambda: self.removed_matches.set_entry(match_id, before))
        self.removed.remove(match)
        match.removed_on = ""
        self.place(match)
        return match

    def archetype_names(self, format_name=""):
        """The archetypes in these results, to pick their deck's from: the ones
        found and set for opponents, and your decks', in that format (or in
        any), alphabetically."""
        names = set()
        for m in self.matches:
            if not format_name or not m.format or m.format == format_name:
                names.update((m.found_archetype, m.manual_archetype, m.your_archetype))
        names.discard("")
        return sorted(names, key=str.casefold)

    def deck_names(self):
        """Your decks, to pick one from for a match you add: those of decks.csv
        and any other your matches name, the one played last first."""
        names = [name for name in self.decks if name != self.no_deck]
        names += [m.deck_key for m in self.matches if m.deck_key]
        names = list(dict.fromkeys(names))
        return sorted(names, key=lambda name: self.last_played.get(name) or dt.datetime.min,
                      reverse=True)

    def saved_deck_names(self):
        """Your saved decks, to pick the one a match you add was played with:
        each one's name once (the decks you imported among them), with the
        decks of no saved deck your matches name (a paper deck you typed in
        before, say); the one played or saved last first."""
        when = {}  # a name -> when it was last played or saved

        def seen(name, at=None):
            if name:
                when[name] = max(when.get(name, dt.datetime.min), at or dt.datetime.min)

        for deck in self.deck_lists.decks():
            for saved in self.deck_lists.of(deck):
                seen(saved.name, saved.saved)
        for info in self.decks.values():  # results from before deck_lists.csv have only these
            for name in info.lists:
                seen(name)
        for deck in self.imported:
            seen(deck.name, deck.imported)
        for m in self.matches:
            if m.your_list in when:
                seen(m.your_list, m.when)
        for name in self.deck_names():
            info = self.deck_info(name)
            if name not in when and not (info is not None and info.lists):
                seen(name, self.last_played.get(name))
        return sorted(when, key=lambda name: when[name], reverse=True)

    def deck_counting(self, saved_deck):
        """The name of the deck (archetype) one of your saved decks counts
        toward now: the one counting the list of that name saved last, as an
        export picks it; None if no deck does."""
        if not saved_deck:
            return None
        found = self.deck_lists.deck_with(saved_deck)
        if found is None:  # results from before deck_lists.csv
            found = next((name for name, info in self.decks.items() if saved_deck in info.lists),
                         None)
        return found

    def deck_choice(self, name):
        """What picking name as the deck of a match you add means, a
        DeckChoice. name is one of your saved decks, which counts toward the
        deck it's in; else one of your decks by its name, tied to the saved
        deck you played it with last (or saved last) if it has any; else a
        deck of its own, a paper one say. A deck you imported that no update
        has counted yet is a deck of its own until one does."""
        if not name:
            return DeckChoice("", "", "")
        deck = self.deck_counting(name)
        if deck is not None:
            info = self.deck_info(deck)
            saved = self.deck_lists.find(deck, name)
            return DeckChoice(deck, name, (saved.format if saved is not None else "")
                              or (info.format if info is not None else ""))
        imported = self.imported.get(name)
        if imported is not None and imported.name == name:
            return DeckChoice(name, name, imported.format)
        info = self.deck_info(name)
        if info is not None and info.lists:
            current = self.deck_lists.current(name, self.list_played(name))
            return DeckChoice(name, current.name if current is not None else info.lists[0],
                              info.format)
        return DeckChoice(name, "", info.format if info is not None else "")

    def deck_to_start_with(self, deck=""):
        """The saved deck a match you add starts with: the one you played deck
        (one of your decks, the one the window shows say) with last, else its
        latest saved; with no deck, the one you played last. A deck of no
        saved deck starts as itself."""
        if not deck:
            last = next((m for m in reversed(self.matches) if m.your_list or m.deck_key), None)
            if last is None:
                return ""
            if last.your_list:
                return last.your_list
            deck = last.deck_key
        info = self.deck_info(deck)
        if info is not None and info.lists:
            current = self.deck_lists.current(deck, self.list_played(deck))
            return current.name if current is not None else info.lists[0]
        return deck

    def saved_deck_colors(self, name):
        """The colors of one of your saved decks (its list saved last), else
        of a deck of yours by its name; "" when not known."""
        deck = self.deck_counting(name)
        found = self.deck_lists.find(deck, name) if deck is not None else None
        if found is not None:
            return found.colors
        return self.deck_colors(name) if name in self.decks else ""

    def format_names(self):
        """Formats to pick from: those of your matches, most played first,
        then the other usual ones."""
        seen = collections.Counter(m.format for m in self.matches if m.format)
        return ([name for name, _ in seen.most_common()]
                + [name for name in ArchetypeClassifier.LIKELY_FORMATS if name not in seen])

    def opponents(self):
        """Everyone you've played, the ones played most first."""
        return [name for name, _ in collections.Counter(m.opponent for m in self.matches
                                                         if m.opponent).most_common()]

    def set_archetype(self, match_id, name, colors=""):
        """Count a match's opponent as the archetype named, or with "" as the one
        found, and save it; for a match you added, with their deck's colors as
        you said them (a log's say what they were). Returns the match. Raises
        KeyError for a match that isn't here, and OSError or ValueError when it
        can't be saved."""
        match = self.by_id[match_id]
        name = tidy(name)
        if match.added_by_you:  # yours to change, like the rest of the match
            if match.added is None:
                raise ValueError(f"{self.added.path} couldn't be read, so it's left as it is")
            return self.update_match(match.added.changed(opp_archetype=name, opp_colors=colors))
        if name == match.found_archetype:
            name = ""
        before = self.manual.get(match_id)
        self.change(self.manual, lambda: self.manual.set(match_id, name, match.date, match.opponent),
                    lambda: self.manual.set(match_id, before, match.date, match.opponent))
        match.set_manual_archetype(name)
        self.usual = None
        return match

    # Colors

    def archetype_colors(self):
        """Each opponents' archetype's usual colors: those the spells shown
        by at least USUAL_SHARE of its decks asked for ("C" for one whose
        decks only ever showed colorless ones)."""
        if self.usual is None:
            seen = collections.defaultdict(list)
            colorless = set()
            for m in self.matches:
                if not m.opp_archetype:
                    continue
                colors = m.opp_colors.replace(COLORLESS, "")
                if colors:
                    seen[m.opp_archetype].append(colors)
                elif m.opp_colors:
                    colorless.add(m.opp_archetype)
            self.usual = {name: COLORLESS for name in colorless}
            for name, shown in seen.items():
                counts = collections.Counter(color for colors in shown for color in colors)
                self.usual[name] = color_order(color for color, n in counts.items()
                                               if n >= self.USUAL_SHARE * len(shown))
        return self.usual

    def their_colors(self, match):
        """Their deck's colors: those of the spells they showed and, a few
        cards seldom showing them all, their archetype's usual ones. "C" for a
        colorless deck, "" when nothing says."""
        seen = match.opp_colors.replace(COLORLESS, "")
        usual = self.archetype_colors().get(match.opp_archetype, "") if match.opp_archetype else ""
        return color_order(seen + usual) or match.opp_colors or usual

    # Your decks' names

    def current_name(self, name):
        """What a deck goes by now, given any name it went by."""
        if not name or name in self.defaults:
            return name
        found = self.renamed.get(name.casefold())
        return found if found is not None else self.given_names.name_for(name)

    def default_name(self, name):
        """The name one of your decks had before you gave it one, which it
        goes by again if you take yours away; name if you didn't give one."""
        if not name:
            return name
        return self.defaults[name] if name in self.defaults else self.given_names.own_name(name)

    def rename_deck(self, name, new_name):
        """Call one of your decks new_name from now on ("" for the name it had
        before you renamed it), and save that. Returns the name it goes by;
        every page has it once the results are read again. Raises KeyError for
        a deck that isn't one of yours here, NameTaken for a name another deck
        has, and OSError or ValueError when it can't be saved."""
        known = self.deck_names_known()
        if not name or name not in known:
            raise KeyError(name)
        new_name = tidy(new_name)
        wanted = new_name or self.default_name(name)
        taken = {other.casefold() for other in known if other != name} | {self.no_deck.casefold()}
        if wanted.casefold() in taken:
            raise NameTaken(wanted)
        info = self.decks.get(name)
        lists = info.lists if info else []
        store = self.given_names
        before = [dict(entry, lists=list(entry["lists"])) for entry in store.rows]
        self.change(store, lambda: store.rename(self.default_name(name), lists, new_name),
                    lambda: setattr(store, "rows", before))
        return wanted

    # Which decks count toward an archetype

    def saved_decks(self):
        """Every saved deck of yours the last update found (a DeckList each,
        the latest saved of a name), the latest saved first."""
        found = {}
        for deck in self.deck_lists.decks():
            for deck_list in self.deck_lists.of(deck):
                known = found.get(deck_list.name)
                if known is None or (deck_list.saved or dt.datetime.min) > (
                        known.saved or dt.datetime.min):
                    found[deck_list.name] = deck_list
        return sorted(found.values(), key=lambda d: d.saved or dt.datetime.min, reverse=True)

    def archetype_decks(self, name):
        """The names of the saved decks counted toward an archetype."""
        return list(dict.fromkeys(d.name for d in self.deck_lists.of(name)))

    def set_archetype_decks(self, name, decks):
        """Count exactly these saved decks toward an archetype from now on,
        and save that: one taken from another archetype leaves it, and one
        left out becomes an archetype of its own. Every page has it once the
        results are read again (see archetype_holding). Raises KeyError for
        an archetype that isn't one of yours here, ValueError for no decks,
        and OSError or ValueError when it can't be saved."""
        if name not in self.deck_lists:
            raise KeyError(name)
        decks = list(dict.fromkeys(tidy(deck) for deck in decks if tidy(deck)))
        if not decks:
            raise ValueError("an archetype needs a deck")
        chosen = set(decks)
        archetypes = [(self.default_name(name), decks)]
        for other in self.deck_lists.decks():
            mine = self.archetype_decks(other)
            if other != name and chosen & set(mine):
                rest = [deck for deck in mine if deck not in chosen]
                if rest:  # what's left of it stays together
                    archetypes.append((self.default_name(other), rest))
        archetypes += [(deck, [deck]) for deck in self.archetype_decks(name) if deck not in chosen]
        store = self.chosen
        before = dict(store.labels)
        self.change(store, lambda: store.put(archetypes),
                    lambda: setattr(store, "labels", before))

    def archetype_holding(self, decks):
        """The archetype counting the most of these saved decks, or ""."""
        wanted = set(decks)
        best = max(self.deck_lists.decks(), default="",
                   key=lambda name: len(wanted & set(self.archetype_decks(name))))
        return best if best and wanted & set(self.archetype_decks(best)) else ""

    def deck_names_known(self):
        """Your decks' names: those of decks.csv and of your matches."""
        names = {name for name in self.decks if name != self.no_deck}
        names.update(m.deck_key for m in self.matches + self.removed if m.deck_key)
        return names

    def store_path(self, match):
        """The file a change to this match is saved in."""
        return self.added.path if match.added_by_you else self.manual.path

    @property
    def has_archetypes(self):
        return any(m.opp_archetype or m.your_archetype for m in self.matches)

    def deck_info(self, name):
        return self.decks.get(name)

    def list_played(self, deck):
        """The name of the saved deck of a deck you played last, or "" if none is known."""
        return next((m.your_list for m in reversed(self.matches)
                     if m.deck_key == deck and m.your_list), "")

    def deck_colors(self, deck):
        """A deck's colors, as the list you played it with last has them (else
        its latest saved): "UR", "C" for colorless; "" when no list of it is known."""
        if deck not in self.colors:
            found = self.deck_lists.current(deck, self.list_played(deck)) if deck else None
            self.colors[deck] = found.colors if found is not None else ""
        return self.colors[deck]

    def log_path(self, match):
        """Where a match's log is: MTGO's own copy, or the backup in this
        folder if that's gone. None if neither is there."""
        if not match.log_file:
            return None
        if os.path.isfile(match.log_file):
            return match.log_file
        copy = os.path.join(self.files.raw_logs, os.path.basename(match.log_file))
        return copy if os.path.isfile(copy) else None

    def status(self):
        """For the sidebar: how many matches, and when they were updated."""
        if not self.matches:
            return "No results yet"
        text = plural(len(self.matches), "match")
        if self.updated:
            days = (dt.date.today() - self.updated.date()).days
            day = "today" if days == 0 else "yesterday" if days == 1 else nice_date(self.updated)
            text += f"\nUpdated {day} at {self.updated:%H:%M}"
        return text


class Tally:
    """A name met in some matches: how many, and your record in them."""

    def __init__(self, name, count, record):
        self.name, self.count, self.record = name, count, record

    def __iter__(self):  # so it unpacks: name, count, record = tally
        return iter((self.name, self.count, self.record))


class RollingWinRate:
    """Your match win rate over a sliding run of decided matches: the run's
    length, and per match from the first full run on (win rate, date, record)."""

    def __init__(self, matches):
        decided = [m for m in matches if m.decided]
        self.run, self.points = 0, []
        if len(decided) < 10:
            return
        # long enough to smooth out luck, short enough to show change
        run = 50 if len(decided) >= 150 else 20 if len(decided) >= 40 else len(decided) // 2
        wins = 0
        for i, m in enumerate(decided):
            wins += m.result == "W"
            if i >= run:
                wins -= decided[i - run].result == "W"
            if i >= run - 1:
                self.points.append((wins / run, m.when,
                                    f"{record_text(WinLoss(wins, run - wins))} over {run} matches"))
        self.run = run

    def __bool__(self):
        return bool(self.points)


class MatchSet:
    """Some matches, oldest first, and what they add up to."""

    def __init__(self, matches):
        self.matches = list(matches)

    def __iter__(self):
        return iter(self.matches)

    def __len__(self):
        return len(self.matches)

    def __bool__(self):
        return bool(self.matches)

    @property
    def first(self):
        return self.matches[0].when if self.matches else None

    @property
    def last(self):
        return self.matches[-1].when if self.matches else None

    def decided(self):
        return [m for m in self.matches if m.decided]

    def recent(self, n):
        """The last n decided matches."""
        return MatchSet(self.decided()[-n:])

    def match_record(self):
        return WinLoss.of(m.result for m in self.matches)

    def game_record(self):
        return sum((m.game_record for m in self.matches), WinLoss())

    def games(self):
        return [g for m in self.matches for g in m.games]

    GAME_ROWS = (("Game 1", "pre-board", lambda g: g.number == 1),
                 ("Game 2", "post-board", lambda g: g.number == 2),
                 ("Game 3", "post-board", lambda g: g.number == 3),
                 ("All games", "", lambda g: True))

    def by_game(self):
        """[(game, note, record, on the play, on the draw)] in games won and
        lost: game 1, game 2, game 3, then every game."""
        games = [g for g in self.games() if g.decided]

        def record(keep):
            return WinLoss.of(g.result for g in games if keep(g))

        return [(name, note, record(keep), record(lambda g: keep(g) and g.play_draw == "play"),
                 record(lambda g: keep(g) and g.play_draw == "draw"))
                for name, note, keep in self.GAME_ROWS]

    def hands(self):
        """(how your hand went, record in games): kept 7, or mulliganed."""
        games = [g for g in self.games() if g.decided]
        return [("Kept 7", WinLoss.of(g.result for g in games if g.your_mulligans == 0)),
                ("Mulliganed", WinLoss.of(g.result for g in games
                                          if (g.your_mulligans or 0) > 0))]

    def rolling(self):
        return RollingWinRate(self.matches)

    def tally(self, names_of, limit):
        """Tallies of the names each match has (names_of(match) -> a set),
        most met first."""
        seen, results = collections.Counter(), collections.defaultdict(list)
        for m in self.matches:
            for name in names_of(m):
                seen[name] += 1
                results[name].append(m.result)
        top = sorted(seen, key=lambda name: (-seen[name], name))[:limit]
        return [Tally(name, seen[name], WinLoss.of(results[name])) for name in top]

    def faced_cards(self, limit=6, is_land=is_basic_land):
        """Opponents' cards seen in the most matches, the lands left out:
        those is_land(card) is true of (the basic lands, unless it says
        otherwise; CardKinds.is_land leaves out every land)."""
        return self.tally(lambda m: {c for c in m.opp_cards if not is_land(c)}, limit)

    def opponent_archetypes(self, limit=6):
        """The archetypes your opponents played most."""
        return self.tally(lambda m: {m.opp_archetype} if m.opp_archetype else set(), limit)

    def saved_decks(self, limit=6):
        """The saved decks played most. (Saved decks that are nearly the same
        count as one deck; this tells them apart.)"""
        return self.tally(lambda m: {m.your_list} if m.your_list else set(), limit)

    def unknown_archetypes(self):
        return sum(1 for m in self.matches if not m.opp_archetype)


class DeckGroup:
    """The matches you played with one deck."""

    def __init__(self, key, name, matches, info=None, colors=""):
        self.key = key  # "" for the matches whose deck isn't known
        self.name = name
        self.colors = colors  # its colors, like "UR" ("" when not known); see Results.deck_colors
        self.matches = MatchSet(matches)
        self.lists = info.lists if info else []
        # the matches whose deck isn't known each have their own archetype, from
        # the cards you played; together they have none
        archetypes = collections.Counter(m.your_archetype for m in matches
                                         if m.your_archetype and key)
        self.archetype = (info.archetype if info and info.archetype else
                          archetypes.most_common(1)[0][0] if archetypes else "")
        formats = collections.Counter(m.format for m in matches if m.format)
        self.format = (info.format if info and info.format else
                       formats.most_common(1)[0][0] if formats else "")

    @property
    def known(self):
        return bool(self.key)

    @property
    def count(self):
        return len(self.matches)

    @property
    def match_record(self):
        return self.matches.match_record()

    @property
    def game_record(self):
        return self.matches.game_record()

    @property
    def first(self):
        return self.matches.first

    @property
    def last(self):
        return self.matches.last

    @property
    def archetype_note(self):
        """The archetype, when the name doesn't already say it."""
        return self.archetype if self.archetype and self.archetype != self.name else ""


class Scope:
    """What the pages show: the matches of the period picked, of one deck or
    every deck, and the decks to list, which leave out those not played lately.

    deck is the DeckGroup picked, or None for every deck; matches are its
    matches in the period (every deck's when None), period_matches every deck's.
    Both are of the venue picked (online or paper), when the results have
    matches of both.

    The period goes so many days back (days; 0 for all time), or is a range
    of days of your own (days CUSTOM; span, its first and last day)."""

    # each period's name, and how many days back it goes (0: every day)
    PERIODS = [("All time", 0), ("Last 7 days", 7), ("Last 30 days", 30), ("Last 60 days", 60),
               ("Last 90 days", 90), ("Last 365 days", 365)]
    CUSTOM = -1  # the period's days: a range of your own
    VENUES = [("Online and paper", ""), ("Online", ONLINE), ("Paper", PAPER)]

    def __init__(self, results, days=0, deck="", recent=None, venue="", span=None):
        """days: how many days back the period goes (0, or a number PERIODS
        doesn't have, for all time; CUSTOM for span); span: the first and last
        day (dt.date) of the range of your own picked last, which is the
        period when days is CUSTOM (custom has it either way, for the menu to
        start from); deck: the name of the deck picked, "" for every deck;
        venue: where the matches were played, "" for anywhere."""
        self.results = results
        self.custom = tuple(span) if span and span[0] <= span[1] else None
        self.span = self.custom if days == self.CUSTOM else None
        self.days = (self.CUSTOM if self.span else
                     days if days in self.period_days() else 0)
        self.label = (range_text(*self.span) if self.span else
                      next(label for label, n in self.PERIODS if n == self.days))
        self.recent = recent if recent is not None else RecentDecks()
        self.venue = venue if self.has_venues and venue in results.venues else ""
        matches = results.matches
        if self.venue:
            matches = [m for m in matches if m.venue == self.venue]
        if self.span:
            first, last = self.span
            start = dt.datetime.combine(first, dt.time())
            end = dt.datetime.combine(last + dt.timedelta(days=1), dt.time())  # its last day too
            matches = [m for m in matches if m.when and start <= m.when < end]
        elif self.days:
            since = dt.datetime.now() - dt.timedelta(days=self.days)
            matches = [m for m in matches if m.when and m.when >= since]
        self.period_matches = MatchSet(matches)
        played = self.group(matches)
        self.decks = [d for d in played if self.listed(d.name)]
        self.hidden = sum(1 for d in played if d.known and not self.listed(d.name))
        self.deck = self.find(deck)
        self.matches = self.deck.matches if self.deck else self.period_matches

    @classmethod
    def period_days(cls):
        """How many days back each period goes, in the periods' order."""
        return [days for _, days in cls.PERIODS]

    @staticmethod
    def span_setting(first, last):
        """A range of days as the settings keep it: "2026-11-01/2026-12-09"."""
        return f"{first.isoformat()}/{last.isoformat()}"

    @staticmethod
    def parse_span(text):
        """The first and last day of a range kept as span_setting has it, or
        None for one that isn't, or that ends before it starts."""
        first, _, last = (text or "").partition("/")
        try:
            span = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
        except ValueError:
            return None
        return span if span[0] <= span[1] else None

    @property
    def span_days(self):
        """How many days its range has (0 for a period that isn't one)."""
        return (self.span[1] - self.span[0]).days + 1 if self.span else 0

    @property
    def within(self):
        """When its matches were played, after "No matches": "in the last 30
        days", "from Nov 1, 2026 to Dec 9, 2026", "on Dec 9, 2026"; "yet" for
        all time."""
        if self.span:
            first, last = self.span
            return (f"on {nice_date(first)}" if first == last else
                    f"from {nice_date(first)} to {nice_date(last)}")
        return f"in the {self.label.lower()}" if self.days else "yet"

    @property
    def against(self):
        """The period, to compare with: "last 30 days", "all time", "Nov 1 – Dec 9, 2026"."""
        return self.label if self.span else self.label.lower()

    @property
    def has_venues(self):
        """Whether there's a venue to pick: the results have matches played
        online and on paper."""
        return len(self.results.venues) > 1

    def listed(self, name):
        """Whether the window lists a deck, by when it was last played."""
        return self.recent.keeps(self.results.last_played.get(name))

    def group(self, matches):
        """Each deck played in these matches, most played first, the unknown deck last."""
        groups = collections.OrderedDict()
        for m in matches:
            groups.setdefault(m.deck_key, []).append(m)
        no_deck = self.results.no_deck
        decks = [DeckGroup(key, key or no_deck, games, self.results.deck_info(key or no_deck),
                           self.results.deck_colors(key))
                 for key, games in groups.items()]
        decks.sort(key=lambda d: (not d.known, -d.count, d.name.casefold()))
        return decks

    def find(self, name):
        """The deck of this name if the window lists it, even with no matches
        in the period; None otherwise."""
        if not name or name not in self.results.last_played or not self.listed(name):
            return None
        found = next((d for d in self.decks if d.name == name), None)
        if found is not None:
            return found
        key = "" if name == self.results.no_deck else name
        return DeckGroup(key, name, [], self.results.deck_info(name), self.results.deck_colors(key))

    @property
    def menu_decks(self):
        """The decks to pick from: the ones listed, and the one picked even
        when it has no matches in the period."""
        if self.deck is None or self.deck in self.decks:
            return list(self.decks)
        return self.decks + [self.deck]
