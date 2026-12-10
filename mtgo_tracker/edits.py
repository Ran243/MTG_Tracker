"""The changes you make to your matches yourself, kept in the results folder
beside the files an export writes. Every export reads them and makes the
changes again, so they last; the window makes them, and shows them at once.

    manual_archetypes.csv  the archetypes you set for opponents' decks. They
                count in place of the ones found, which matches.csv keeps as
                opp_archetype_found.
    added_matches.csv  matches you added, that no log has: one you played on
                paper, say, or one whose log is gone. A row each (see
                AddedMatch), saying where it was played (venue: online or
                paper); a spreadsheet can add rows too.
    removed_matches.json  matches you took out, which count nowhere. Each
                keeps its rows of matches.csv and games.csv as they were, so
                the window can still show it, and put it back.
    deck_names.csv  the names you gave your archetypes (see DeckNames).
    archetype_decks.csv  which of your saved decks you put in which
                archetype (see ArchetypeDecks).
    imported_decks.csv  deck lists you imported (a paper deck, say), a row
                per card (see ImportedDecks); they count as saved decks.

A file that can't be read is never saved over (its store is read_only), so
nothing you set is lost to a bad file.
"""

import datetime as dt
import hashlib
import json
import uuid

from .archetypes import Archetype
from .decks import Decklist
from .history import PAPER, VENUES, MatchRecord
from .mana import said_colors
from .parser import Game, Match
from .report import CsvRows
from .results import CsvTable
from .text import parse_int

MANUAL_ARCHETYPES = CsvTable("manual_archetypes.csv", [
    "match_id", "date", "opponent", "opp_archetype"])
ADDED_MATCHES = CsvTable("added_matches.csv", [  # the newest last: rows typed before still fit
    "match_id", "date", "opponent", "games", "g1_play_draw", "format", "your_deck", "your_list",
    "opp_archetype", "notes", "venue", "opp_colors"])
REMOVED_MATCHES = "removed_matches.json"
DECK_NAMES = CsvTable("deck_names.csv", ["deck", "name", "lists"])
ARCHETYPE_DECKS = CsvTable("archetype_decks.csv", ["deck", "archetype"])
IMPORTED_DECKS = CsvTable("imported_decks.csv", [
    "deck", "format", "imported", "section", "copies", "card"])
SECTIONS = ("main", "sideboard")  # of a deck list, as the files write them
LIST_SEPARATOR = "; "  # between the saved decks of a deck, as decks.csv has them too
ADDED_PREFIX = "added-"  # how the id of a match you added starts (MTGO's never do)
DATE_FORMAT = "%Y-%m-%d %H:%M"  # how the files write when a match was


def tidy(text):
    """Text with each run of spaces made one, and none at the ends."""
    return " ".join((text or "").split())


def date_text(when=None):
    """A time as the files write it; now if none is given."""
    return f"{when or dt.datetime.now():{DATE_FORMAT}}"


class ManualArchetypes:
    """The archetypes you set yourself for opponents' decks, by match id, kept
    in a results folder's manual_archetypes.csv. Every export counts them in
    place of the ones it finds.

    One that couldn't be read is kept from saving (read_only), so a bad file
    is never replaced by an empty one."""

    def __init__(self, folder, rows=(), read_only=False):
        self.folder = folder  # a ResultsFolder
        self.rows = {}  # match id -> its row of the file
        self.read_only = read_only
        for row in rows:
            name = tidy(row.get("opp_archetype", ""))
            if row.get("match_id") and name:
                self.rows[row["match_id"]] = dict(row, opp_archetype=name)

    @classmethod
    def load(cls, folder):
        """The ones saved in a ResultsFolder; none if there's no file yet.
        Raises OSError, UnicodeDecodeError or csv.Error if it can't be read."""
        try:
            return cls(folder, folder.read(MANUAL_ARCHETYPES))
        except FileNotFoundError:
            return cls(folder)

    def __len__(self):
        return len(self.rows)

    @property
    def path(self):
        return self.folder.file(MANUAL_ARCHETYPES.file_name)

    def get(self, match_id):
        """The archetype you set for a match, or ""."""
        row = self.rows.get(match_id)
        return row["opp_archetype"] if row else ""

    def names(self):
        """match id -> the archetype you set."""
        return {match_id: row["opp_archetype"] for match_id, row in self.rows.items()}

    def set(self, match_id, name, date="", opponent=""):
        """Set a match's archetype; "" goes back to the one an export finds.
        date and opponent only make the file easier to read."""
        name = tidy(name)
        if name:
            self.rows[match_id] = {"match_id": match_id, "date": date, "opponent": opponent,
                                   "opp_archetype": name}
        else:
            self.rows.pop(match_id, None)

    def save(self):
        """Write the file. Raises OSError (PermissionError while another program
        has it open), and ValueError if it couldn't be read in the first place."""
        if self.read_only:
            raise ValueError(f"{self.path} couldn't be read, so it's left as it is")
        self.folder.replace(MANUAL_ARCHETYPES, sorted(
            self.rows.values(), key=lambda row: (row["date"], row["match_id"])))


class DeckNames:
    """The names you gave your decks yourself, kept in a results folder's
    deck_names.csv; every export calls the decks so, and the window does at once.

    A row has the name you gave a deck (name), the one it had before (deck),
    and the saved decks counted as it then (lists). A deck's own name can
    change, as a bundle goes by whichever of its saved decks you've played
    most; so the name you gave goes to the deck holding the most of the saved
    decks it was given with, or, for a deck of no saved decks (one your deck
    signatures name), to the deck that has the name it had.

    One that couldn't be read is kept from saving (read_only), so a bad file
    is never replaced by an empty one."""

    def __init__(self, folder, rows=(), read_only=False):
        self.folder = folder  # a ResultsFolder
        self.rows = []  # [{"deck": name before, "name": name you gave, "lists": [saved decks]}]
        self.read_only = read_only
        for row in rows:
            lists = [tidy(name) for name in (row.get("lists") or "").split(LIST_SEPARATOR.strip())]
            entry = {"deck": tidy(row.get("deck")), "name": tidy(row.get("name")),
                     "lists": [name for name in lists if name]}
            if entry["name"] and (entry["deck"] or entry["lists"]):
                self.rows.append(entry)

    @classmethod
    def load(cls, folder):
        """The ones saved in a ResultsFolder; none if there's no file yet.
        Raises OSError, UnicodeDecodeError or csv.Error if it can't be read."""
        try:
            return cls(folder, folder.read(DECK_NAMES))
        except FileNotFoundError:
            return cls(folder)

    def __len__(self):
        return len(self.rows)

    @property
    def path(self):
        return self.folder.file(DECK_NAMES.file_name)

    def names(self, decks):
        """The names you gave decks: decks are (name, its saved decks' names)
        pairs, and what comes back maps the name of each you renamed to the
        one you gave it. No two decks end up with one name: a name another
        deck has gets a number after it."""
        decks = [(name, set(lists)) for name, lists in decks]
        chosen = {}  # a deck's name -> the name you gave it (the latest, if several did)
        for entry in self.rows:
            deck = self.deck_of(entry, decks)
            if deck is not None:
                chosen[deck] = entry["name"]
        taken = {name.casefold() for name, _ in decks if name not in chosen}
        found = {}
        for deck, wanted in chosen.items():
            name, n = wanted, 1
            while name.casefold() in taken:
                n += 1
                name = f"{wanted} ({n})"
            taken.add(name.casefold())
            if name != deck:
                found[deck] = name
        return found

    def name_for(self, name):
        """What a deck of no saved decks, called name, goes by: the name you gave it, or name."""
        return self.names([(name, [])]).get(name, name)

    @staticmethod
    def deck_of(entry, decks):
        """The name of the deck a row is for, of decks as names() has them, or None."""
        if entry["lists"]:
            wanted = set(entry["lists"])
            best = max(decks, default=None, key=lambda deck: (
                len(wanted & deck[1]), deck[0].casefold() == entry["deck"].casefold()))
            return best[0] if best is not None and wanted & best[1] else None
        key = entry["deck"].casefold()
        return next((name for name, lists in decks if not lists and name.casefold() == key), None)

    def own_name(self, name):
        """The name a deck had before you gave it this one; name if you didn't."""
        key = name.casefold()
        return next((entry["deck"] for entry in reversed(self.rows)
                     if entry["name"].casefold() == key and entry["deck"]), name)

    def rename(self, deck, lists, name):
        """Call a deck (called deck, now or before you named it, and holding
        the saved decks named in lists) name from now on, or with "" what an
        export calls it. Returns the name it goes by then: name, or for "",
        the one it had before you renamed it."""
        lists = [tidy(saved) for saved in lists if tidy(saved)]
        mine, key = set(lists), deck.casefold()
        before, kept = deck, []
        for entry in self.rows:
            if (mine & set(entry["lists"]) if mine else not entry["lists"] and key in (
                    entry["deck"].casefold(), entry["name"].casefold())):
                before = entry["deck"] or before  # an older name of this deck's
            else:
                kept.append(entry)
        name = tidy(name)
        if name and name != before:
            kept.append({"deck": before, "name": name, "lists": lists})
        self.rows = kept
        return name or before

    def save(self):
        """Write the file. Raises OSError (PermissionError while another program
        has it open), and ValueError if it couldn't be read in the first place."""
        if self.read_only:
            raise ValueError(f"{self.path} couldn't be read, so it's left as it is")
        self.folder.replace(DECK_NAMES, [
            {"deck": entry["deck"], "name": entry["name"],
             "lists": LIST_SEPARATOR.join(entry["lists"])} for entry in self.rows])


class ArchetypeDecks:
    """The decks you put in archetypes yourself, kept in a results folder's
    archetype_decks.csv. A row has one of your saved decks (deck) and a label
    (archetype): every deck with the same label counts toward one archetype,
    whatever the cards they share, and decks with different labels never
    count toward one. A deck not in the file goes with the decks it shares
    enough cards with, as before (see decks.DeckBundler). The label only says
    which decks go together; the archetype is named like any other.

    One that couldn't be read is kept from saving (read_only), so a bad file
    is never replaced by an empty one."""

    def __init__(self, folder, rows=(), read_only=False):
        self.folder = folder  # a ResultsFolder
        self.labels = {}  # saved deck name -> its archetype's label
        self.read_only = read_only
        for row in rows:
            deck, label = tidy(row.get("deck")), tidy(row.get("archetype"))
            if deck and label:
                self.labels[deck] = label

    @classmethod
    def load(cls, folder):
        """The ones saved in a ResultsFolder; none if there's no file yet.
        Raises OSError, UnicodeDecodeError or csv.Error if it can't be read."""
        try:
            return cls(folder, folder.read(ARCHETYPE_DECKS))
        except FileNotFoundError:
            return cls(folder)

    def __len__(self):
        return len(self.labels)

    def __bool__(self):
        return bool(self.labels)

    @property
    def path(self):
        return self.folder.file(ARCHETYPE_DECKS.file_name)

    def groups(self):
        """saved deck name -> a key its archetype's decks share (the label, case ignored)."""
        return {deck: label.casefold() for deck, label in self.labels.items()}

    def put(self, archetypes):
        """Have each of archetypes, (a label for it, the names of its saved
        decks), count those decks and only those from now on. A label another
        archetype has gets a number after it."""
        moving = {deck for _, decks in archetypes for deck in decks}
        taken = {label.casefold() for deck, label in self.labels.items() if deck not in moving}
        for wanted, decks in archetypes:
            wanted = tidy(wanted) or "Archetype"
            label, n = wanted, 1
            while label.casefold() in taken:
                n += 1
                label = f"{wanted} ({n})"
            taken.add(label.casefold())
            for deck in decks:
                if tidy(deck):
                    self.labels[tidy(deck)] = label

    def save(self):
        """Write the file. Raises OSError (PermissionError while another program
        has it open), and ValueError if it couldn't be read in the first place."""
        if self.read_only:
            raise ValueError(f"{self.path} couldn't be read, so it's left as it is")
        self.folder.replace(ARCHETYPE_DECKS, [
            {"deck": deck, "archetype": label}
            for deck, label in sorted(self.labels.items(),
                                      key=lambda item: (item[1].casefold(), item[0].casefold()))])


class ToldMatch(Match):
    """A match as you told it (added, its AddedMatch): when you didn't say who
    won game 1, games 1 and 2 have no winner, yet each player won one of them."""

    def __init__(self, added):
        super().__init__(added.match_id, added.when)
        self.added = added

    def games_won(self, player):
        return super().games_won(player) + (0 if self.added.first_told else 1)


class AddedMatch:
    """A match you added yourself: when it was, against whom (blank when you
    don't know their name), the result of each game in order ("WLW", W for
    the games you won; a level score like WL is a draw; ?? for games 1 and 2
    when you didn't say who won game 1, one won and one lost: ??W is a 2-1),
    whether you were on the play or the draw in game 1, the format, your deck
    and theirs, a note,
    where you played it (venue: "online" or "paper"; paper when it isn't
    said, as matches no log has mostly are), and their deck's colors as you
    said them (opp_colors: "UR", "C" for colorless, "" when you didn't),
    which count like the colors of the spells a log shows. Raises
    ValueError for one that can't be a match.

    your_deck is your deck's name as you gave it. your_list, when set, is a
    saved deck counted as that deck, so the match goes on following the deck
    when it goes by another name (a bundle can take any of its decks' names).

    In added_matches.csv the date is written like 2026-12-31 18:30, games and
    g1_play_draw ("play", "draw" or blank) like the same columns of
    matches.csv, and a row without a match_id gets one made from what's in it."""

    MAX_GAMES = 5
    UNTOLD = "??"  # games 1 and 2, won one each, when who won game 1 isn't said
    PLAY_DRAW = ("play", "draw", "")
    DEFAULT_VENUE = PAPER
    # what the id of a row typed without one is made from (venue came later, and
    # leaves the ids of the rows from before it as they were)
    ID_FIELDS = ("date", "opponent", "games", "g1_play_draw", "format", "your_deck", "your_list",
                 "opp_archetype", "notes")
    DATE_FORMATS = (DATE_FORMAT, "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S",
                    "%Y-%m-%d")  # what a row's date can look like
    YOU = " "  # who you are in rows(): no tidied opponent's name can be it

    def __init__(self, when, opponent, games, play_draw="", format="", your_deck="", your_list="",
                 opp_archetype="", notes="", match_id="", extra=None, venue="", opp_colors=""):
        self.match_id = match_id or self.new_id()
        self.when = when.replace(second=0, microsecond=0)
        self.opponent = tidy(opponent)
        self.games = (games or "").strip().upper()
        self.play_draw = (play_draw or "").strip().lower()  # in game 1
        self.format = tidy(format)
        self.your_deck = tidy(your_deck)
        self.your_list = your_list or ""
        self.opp_archetype = tidy(opp_archetype)
        self.notes = tidy(notes)
        self.venue = (venue or "").strip().lower() or self.DEFAULT_VENUE
        self.opp_colors = said_colors(opp_colors)
        self.extra = dict(extra or {})  # columns of its row this doesn't know, kept as they were
        told = self.games[len(self.UNTOLD):] if self.games.startswith(self.UNTOLD) else self.games
        if not 1 <= len(self.games) <= self.MAX_GAMES or set(told) - set("WL"):
            raise ValueError("games should have a W or an L for each game, like WLW (?? for games "
                             f"1 and 2 when who won game 1 isn't said), not {games!r}")
        if self.play_draw not in self.PLAY_DRAW:
            raise ValueError(f"g1_play_draw should be play, draw or blank, not {play_draw!r}")
        if self.venue not in VENUES:
            raise ValueError(f"venue should be online, paper or blank, not {venue!r}")

    def __repr__(self):
        return f"AddedMatch({self.match_id!r}, {self.games} vs {self.opponent!r})"

    @staticmethod
    def new_id():
        return ADDED_PREFIX + uuid.uuid4().hex[:12]

    @classmethod
    def from_row(cls, row):
        """The match in a row of added_matches.csv. Raises ValueError."""
        match_id = row.get("match_id", "").strip()
        if match_id and not match_id.startswith(ADDED_PREFIX):
            match_id = ADDED_PREFIX + match_id  # never the same as a match from a log
        extra = {key: value for key, value in row.items() if key not in ADDED_MATCHES.fields}
        return cls(cls.parse_date(row.get("date", "")), row.get("opponent", ""),
                   row.get("games", ""), row.get("g1_play_draw", ""), row.get("format", ""),
                   row.get("your_deck", ""), row.get("your_list", ""),
                   row.get("opp_archetype", ""), row.get("notes", ""),
                   match_id or cls.row_id(row), extra, row.get("venue", ""),
                   row.get("opp_colors", ""))

    @classmethod
    def parse_date(cls, text):
        text = (text or "").strip()
        for pattern in cls.DATE_FORMATS:
            try:
                return dt.datetime.strptime(text, pattern)
            except ValueError:
                pass
        raise ValueError("the date should look like 2026-12-31 18:30"
                         + (f", not {text!r}" if text else ""))

    @classmethod
    def row_id(cls, row):
        """An id for a row typed without one: the same every time it's read."""
        text = "\x1f".join(row.get(field, "") for field in cls.ID_FIELDS)
        return ADDED_PREFIX + hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]

    def row(self):
        """Its row of added_matches.csv."""
        return dict(self.extra, match_id=self.match_id, date=date_text(self.when),
                    opponent=self.opponent, games=self.games, g1_play_draw=self.play_draw,
                    format=self.format, venue=self.venue, your_deck=self.your_deck,
                    your_list=self.your_list, opp_archetype=self.opp_archetype, notes=self.notes,
                    opp_colors=self.opp_colors)

    def changed(self, **changes):
        """The same match (its id kept) with some of it changed."""
        fields = dict(when=self.when, opponent=self.opponent, games=self.games,
                      play_draw=self.play_draw, format=self.format, your_deck=self.your_deck,
                      your_list=self.your_list, opp_archetype=self.opp_archetype,
                      notes=self.notes, match_id=self.match_id, extra=self.extra,
                      venue=self.venue, opp_colors=self.opp_colors)
        fields.update(changes)
        return AddedMatch(**fields)

    @property
    def first_told(self):
        """Whether it says who won game 1."""
        return not self.games.startswith(self.UNTOLD)

    @property
    def won(self):
        """The games you won (one of games 1 and 2, when who won game 1 isn't said)."""
        return self.games.count("W") + self.games.count("?") // 2

    @property
    def lost(self):
        return self.games.count("L") + self.games.count("?") // 2

    def to_match(self, hero):
        """It as a Match from hero's side, as a log would tell it: who won
        each game (games 1 and 2 have no winner when you didn't say who won
        game 1, but count in the score), and who was on the play in game 1
        (later games' aren't told)."""
        opponent = self.opponent
        if opponent.casefold() == hero.casefold():  # so the games can tell you apart
            opponent += " (opponent)"
        match = ToldMatch(self)
        match.players = [hero, opponent]
        first = {"play": hero, "draw": opponent}.get(self.play_draw)
        for number, letter in enumerate(self.games, 1):
            game = Game(number, None, first if number == 1 else None)
            if letter != "?":
                game.set_result(hero if letter == "W" else opponent, None, "")
            match.games.append(game)
        return match

    def rows(self, your_deck="", your_archetype="", format="", your_list=""):
        """Its rows of matches.csv and games.csv as an export writes them, with
        your deck as given: the name it goes by, its archetype, its format and
        the saved deck it was played with, if that's one of yours (for the
        window, which has no saved decks to look it up in)."""
        playing = self.format or format
        record = MatchRecord(self.to_match(self.YOU), self.YOU, your_deck=your_deck,
                             format=playing, opp_archetype_set=self.opp_archetype,
                             your_archetype=Archetype(your_archetype, playing) if your_archetype
                             else None)
        record.opp_colors = self.opp_colors  # the colors you said their deck was
        csv_rows = CsvRows()
        match_row = csv_rows.match_row(record)
        match_row["your_list"] = your_list
        return match_row, csv_rows.game_rows(record)


class AddedMatches:
    """The matches you added, kept in a results folder's added_matches.csv.

    A row that can't be a match (it has no date, say) is left out, and
    unusable says which and why. It's kept, though: saving writes it back as
    it was. A file that couldn't be read is kept from saving (read_only)."""

    def __init__(self, folder, rows=(), read_only=False):
        self.folder = folder  # a ResultsFolder
        self.matches = {}  # match id -> AddedMatch
        self.unusable = []  # (its row number in the file, the row, why)
        self.read_only = read_only
        for number, row in enumerate(rows, 2):  # row 1 is the header
            try:
                added = AddedMatch.from_row(row)
            except ValueError as exc:
                self.unusable.append((number, row, str(exc)))
                continue
            base, copy = added.match_id, 1
            while added.match_id in self.matches:  # a row twice, ids and all
                copy += 1
                added.match_id = f"{base}-{copy}"
            self.matches[added.match_id] = added

    @classmethod
    def load(cls, folder):
        """The ones saved in a ResultsFolder; none if there's no file yet.
        Raises OSError, UnicodeDecodeError or csv.Error if it can't be read."""
        try:
            return cls(folder, folder.read(ADDED_MATCHES))
        except FileNotFoundError:
            return cls(folder)

    def __len__(self):
        return len(self.matches)

    def __iter__(self):
        """The matches, oldest first."""
        return iter(sorted(self.matches.values(), key=lambda m: (m.when, m.match_id)))

    @property
    def path(self):
        return self.folder.file(ADDED_MATCHES.file_name)

    def get(self, match_id):
        return self.matches.get(match_id)

    def problems(self):
        """Why each row left out was: "row 4: there's no opponent"."""
        return [f"row {number}: {why}" for number, _, why in self.unusable]

    def put(self, added):
        """Add a match, or change the one with its id."""
        self.matches[added.match_id] = added

    def delete(self, match_id):
        self.matches.pop(match_id, None)

    def save(self):
        """Write the file. Raises OSError (PermissionError while another program
        has it open), and ValueError if it couldn't be read in the first place."""
        if self.read_only:
            raise ValueError(f"{self.path} couldn't be read, so it's left as it is")
        self.folder.replace(ADDED_MATCHES, [m.row() for m in self]
                            + [row for _, row, _ in self.unusable])


class RemovedMatch:
    """A match you took out: when you did, and what it was then (its row of
    matches.csv and its rows of games.csv). put_back_on is when you put it
    back, while matches.csv doesn't have it again (until the next export)."""

    def __init__(self, match_id, removed_on="", match=None, games=(), put_back_on=""):
        self.match_id = match_id
        self.removed_on = removed_on  # like "2026-12-08 11:40"
        self.match = dict(match or {})
        self.games = [dict(game) for game in games]
        self.put_back_on = put_back_on

    def __repr__(self):
        return f"RemovedMatch({self.match_id!r})"

    @property
    def removed(self):
        """Whether it's still out (not put back)."""
        return not self.put_back_on

    def data(self):
        """It as removed_matches.json keeps it."""
        data = {"match_id": self.match_id, "removed_on": self.removed_on}
        if self.put_back_on:
            data["put_back_on"] = self.put_back_on
        data["match"] = self.match
        data["games"] = self.games
        return data

    @classmethod
    def of_data(cls, data):
        """One kept in removed_matches.json. Raises ValueError."""
        if not isinstance(data, dict) or not str(data.get("match_id") or "").strip():
            raise ValueError("a match in it has no match_id")
        match, games = data.get("match"), data.get("games")
        return cls(str(data["match_id"]).strip(), cls.text(data.get("removed_on")),
                   cls.texts(match) if isinstance(match, dict) else {},
                   [cls.texts(g) for g in games if isinstance(g, dict)]
                   if isinstance(games, list) else [],
                   cls.text(data.get("put_back_on")))

    @staticmethod
    def text(value):
        return "" if value is None else str(value)

    @classmethod
    def texts(cls, row):
        return {str(key): cls.text(value) for key, value in row.items()}


class RemovedMatches:
    """The matches you took out, kept in a results folder's removed_matches.json.
    Every export leaves them out.

    A match you put back stays in the file, marked, until matches.csv has it
    again: till the next export, the window shows it from what was kept. A
    file that couldn't be read is kept from saving (read_only)."""

    ABOUT = ("The matches you removed in the window, which every export leaves out, each with "
             "its rows of matches.csv and games.csv from when you removed it.")

    def __init__(self, folder, entries=(), read_only=False):
        self.folder = folder  # a ResultsFolder
        self.entries = {entry.match_id: entry for entry in entries}
        self.read_only = read_only

    @classmethod
    def load(cls, folder):
        """The ones saved in a ResultsFolder; none if there's no file yet.
        Raises OSError, or ValueError when it isn't a file of removed matches
        (UnicodeDecodeError and json's errors are ValueErrors)."""
        try:
            with open(folder.file(REMOVED_MATCHES), encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            return cls(folder)
        if not isinstance(data, dict) or not isinstance(data.get("removed"), list):
            raise ValueError("it has no list of removed matches")
        return cls(folder, [RemovedMatch.of_data(item) for item in data["removed"]])

    def __len__(self):
        return len(self.entries)

    @property
    def path(self):
        return self.folder.file(REMOVED_MATCHES)

    def get(self, match_id):
        return self.entries.get(match_id)

    def ids(self):
        """The ids of the matches out (not put back)."""
        return {match_id for match_id, entry in self.entries.items() if entry.removed}

    def removed(self):
        """The matches out, the latest removed first."""
        return sorted((e for e in self.entries.values() if e.removed),
                      key=lambda e: (e.removed_on, e.match_id), reverse=True)

    def waiting(self):
        """The matches put back, but kept till matches.csv has them again."""
        return [e for e in self.entries.values() if not e.removed]

    def remove(self, match_id, match_row, game_rows, when=None):
        """Take a match out, keeping its rows (when: now, unless given)."""
        self.entries[match_id] = RemovedMatch(match_id, date_text(when), match_row, game_rows)

    def put_back(self, match_id, when=None):
        """Put a match back (KeyError if it isn't out)."""
        entry = self.entries[match_id]
        self.entries[match_id] = RemovedMatch(match_id, entry.removed_on, entry.match,
                                              entry.games, date_text(when))

    def set_entry(self, match_id, entry):
        """Have a match's entry as given (as it was before a change, say);
        None for none."""
        if entry is None:
            self.entries.pop(match_id, None)
        else:
            self.entries[match_id] = entry

    def forget(self, match_ids):
        """Drop the matches put back that matches.csv has again (match_ids
        are its matches): an export has counted them."""
        for match_id in match_ids:
            entry = self.entries.get(match_id)
            if entry is not None and not entry.removed:
                del self.entries[match_id]

    def save(self):
        """Write the file. Raises OSError (PermissionError while another program
        has it open), and ValueError if it couldn't be read in the first place."""
        if self.read_only:
            raise ValueError(f"{self.path} couldn't be read, so it's left as it is")
        entries = sorted(self.entries.values(), key=lambda e: (e.match.get("date", ""), e.match_id))
        text = json.dumps({"about": self.ABOUT, "removed": [e.data() for e in entries]},
                          indent=2, ensure_ascii=False)

        def write(path):
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text + "\n")

        self.folder.replace_file(REMOVED_MATCHES, write)


class ImportedDeck:
    """A deck list you imported: its name, its format ("Modern"; "" when it
    has none), when you imported it, and its cards (a decks.Decklist), named
    as you gave them. Every export counts it as one of your saved decks (see
    decks.SavedDeck.imported)."""

    def __init__(self, name, format, imported, decklist):
        self.name = tidy(name)
        self.format = tidy(format)
        self.imported = imported  # a datetime
        self.decklist = decklist

    def __repr__(self):
        return (f"ImportedDeck({self.name!r}, {self.decklist.size}"
                f"+{sum(self.decklist.side.values())})")

    def rows(self):
        """Its rows of imported_decks.csv: a card each, the main deck first."""
        base = {"deck": self.name, "format": self.format, "imported": date_text(self.imported)}
        return [dict(base, section=section, copies=copies, card=card)
                for section, cards in zip(SECTIONS, (self.decklist.main, self.decklist.side))
                for card, copies in cards.items()]


class ImportedDecks:
    """The deck lists you imported in the window, kept in a results folder's
    imported_decks.csv: a row for each card of each, with the deck's name,
    its format and when it was imported. A spreadsheet can add rows too.
    Every export counts them as saved decks, beside the ones MTGO keeps.

    A row that can't be a card of a deck (it has no copies, say) is left
    out, and unusable says which and why; saving writes it back as it was.
    A file that couldn't be read is kept from saving (read_only)."""

    def __init__(self, folder, rows=(), read_only=False):
        self.folder = folder  # a ResultsFolder
        self.decks = {}  # a deck's name, case ignored -> ImportedDeck
        self.unusable = []  # (its row number in the file, the row, why)
        self.read_only = read_only
        undated = None  # when a deck whose date can't be read was imported: the file's time
        for number, row in enumerate(rows, 2):  # row 1 is the header
            name, card = tidy(row.get("deck")), tidy(row.get("card"))
            copies = parse_int(row.get("copies"))
            section = tidy(row.get("section")).lower() or SECTIONS[0]
            why = ("there's no deck" if not name else "there's no card" if not card else
                   "copies should be a number from 1 up" if copies is None or copies < 1 else
                   "section should be main or sideboard" if section not in SECTIONS else "")
            if why:
                self.unusable.append((number, row, why))
                continue
            deck = self.decks.get(name.casefold())
            if deck is None:
                try:
                    when = AddedMatch.parse_date(row.get("imported"))
                except ValueError:
                    if undated is None:
                        undated = folder.modified(IMPORTED_DECKS) or dt.datetime.now()
                    when = undated
                deck = self.decks[name.casefold()] = ImportedDeck(name, row.get("format", ""),
                                                                  when, Decklist())
            cards = deck.decklist.main if section == SECTIONS[0] else deck.decklist.side
            cards[card] += copies

    @classmethod
    def load(cls, folder):
        """The ones saved in a ResultsFolder; none if there's no file yet.
        Raises OSError, UnicodeDecodeError or csv.Error if it can't be read."""
        try:
            return cls(folder, folder.read(IMPORTED_DECKS))
        except FileNotFoundError:
            return cls(folder)

    def __len__(self):
        return len(self.decks)

    def __iter__(self):
        """The decks, the first imported first."""
        return iter(sorted(self.decks.values(), key=lambda d: (d.imported, d.name.casefold())))

    @property
    def path(self):
        return self.folder.file(IMPORTED_DECKS.file_name)

    def get(self, name):
        """The deck of this name, case ignored, or None."""
        return self.decks.get(tidy(name).casefold())

    def problems(self):
        """Why each row left out was: "row 4: there's no card"."""
        return [f"row {number}: {why}" for number, _, why in self.unusable]

    def put(self, deck):
        """Add a deck, or put it in place of the one of its name."""
        self.decks[deck.name.casefold()] = deck

    def delete(self, name):
        self.decks.pop(tidy(name).casefold(), None)

    def save(self):
        """Write the file. Raises OSError (PermissionError while another program
        has it open), and ValueError if it couldn't be read in the first place."""
        if self.read_only:
            raise ValueError(f"{self.path} couldn't be read, so it's left as it is")
        self.folder.replace(IMPORTED_DECKS, [row for deck in self for row in deck.rows()]
                            + [row for _, row, _ in self.unusable])
