"""Your saved MTGO decks: reading them, counting near-copies as one deck, and
telling which one you played in a match.

MTGO keeps each deck you save next to the match logs, as "grouping <id>.xml":
its name, its format, when it was last saved, and its cards by catalog id (one
id per printing of a card). The logs show a texture id for each card instead;
MTGO's card database ties both kinds of id to card names. The decks you
import in the window (edits.ImportedDecks) count as saved decks too.
"""

import collections
import datetime as dt
import os
import re
import xml.etree.ElementTree as ET

from .cards import CardDatabase, CardDatabaseError, CardFacts
from .text import parse_int


class Decklist:
    """A main deck and a sideboard, each card name -> copies."""

    def __init__(self, main=None, side=None):
        self.main = collections.Counter(main or {})
        self.side = collections.Counter(side or {})

    @property
    def cards(self):
        """Every card name in it, sideboard included."""
        return set(self.main) | set(self.side)

    @property
    def size(self):
        """How many cards the main deck holds."""
        return sum(self.main.values())

    def shared_main(self, other):
        """How many main-deck cards (copies counted) the two lists have in common."""
        return sum((self.main & other.main).values())


class SavedDeck:
    """One deck saved in MTGO's collection."""

    AUTO_NAME_RE = re.compile(r"Clipboard Deck\d*(?: \(\d+\))?$")  # MTGO's name for imports
    FORMAT_NAMES = {"CSTANDARD": "Standard", "CPIONEER": "Pioneer", "CMODERN": "Modern",
                    "CLEGACY": "Legacy", "CVINTAGE": "Vintage", "CPAUPER": "Pauper",
                    "CPREMODERN": "Premodern", "CCOMMANDER": "Commander"}

    def __init__(self, name, saved, decklist, printings=(), format_code="", facts=None):
        self.name = name
        self.saved = saved  # when it was last saved, local time
        self.decklist = decklist
        self.printings = set(printings)  # catalog ids of the exact printings it uses
        self.format_code = format_code  # MTGO's, like "CMODERN"
        self.facts = dict(facts or {})  # card name -> CardFacts, see CardDatabase.facts
        self.bundle = None  # the DeckBundle it counts as; set by DeckBundler
        self.archetype = None  # set by DeckLibrary.classify
        self.is_imported = False  # whether you imported it in the window (see imported)

    def __repr__(self):
        return f"SavedDeck({self.name!r})"

    @property
    def main(self):
        return self.decklist.main

    @property
    def cards(self):
        return self.decklist.cards

    def card_facts(self, card):
        """What's known of one of its cards (CardFacts.UNKNOWN when nothing is)."""
        return self.facts.get(card, CardFacts.UNKNOWN)

    @property
    def is_auto_named(self):
        """Whether MTGO named it ("Clipboard Deck12") rather than you."""
        return bool(self.AUTO_NAME_RE.match(self.name))

    @property
    def format(self):
        """Its format's name, like "Modern", or "" if MTGO didn't say."""
        code = self.format_code or ""
        if not code:
            return ""
        return self.FORMAT_NAMES.get(code.upper(), code[1:].title() if code[:1] == "C" else code)

    @classmethod
    def code_for(cls, format_name):
        """MTGO's code for a format ("Modern" -> "CMODERN"); "" for none."""
        name = " ".join((format_name or "").split())
        if not name:
            return ""
        codes = {shown.casefold(): code for code, shown in cls.FORMAT_NAMES.items()}
        return codes.get(name.casefold(), "C" + name.replace(" ", "").upper())

    @classmethod
    def imported(cls, name, format_name, when, decklist, card_db):
        """A deck list you imported (see edits.ImportedDeck), as a saved deck
        of that name and format saved when you imported it: its cards go by
        the names MTGO's deck lists give them (see CardDatabase.deck_name),
        as you gave them where the card database doesn't know them. It has
        no printings of MTGO's."""
        main, side, facts = collections.Counter(), collections.Counter(), {}
        for cards, into in ((decklist.main, main), (decklist.side, side)):
            for card, copies in cards.items():
                known = card_db.deck_name(card) or card
                into[known] += copies
                if known not in facts:
                    facts[known] = card_db.facts_named(known)
        deck = cls(name, when, Decklist(main, side), (), cls.code_for(format_name), facts)
        deck.is_imported = True
        return deck

    @classmethod
    def read(cls, path, card_db):
        """The deck in one grouping file, or None if it isn't a deck (the wish
        list is saved the same way) or can't be read."""
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            return None
        if root.get("GroupingType") != "Deck":
            return None
        main, side, printings = collections.Counter(), collections.Counter(), set()
        facts = {}
        for item in root.findall("Item"):
            cat, copies = parse_int(item.get("CatId")), parse_int(item.get("Quantity"))
            if cat is None or not copies:
                continue
            card = card_db.name(cat) or f"#{cat}"  # a card newer than the card database
            printings.add(cat)
            if not facts.get(card, CardFacts.UNKNOWN).kind:
                facts[card] = card_db.facts(cat)
            if item.get("IsSideboard") == "true":
                side[card] += copies
            else:
                main[card] += copies
        if not main:
            return None
        return cls(root.get("Name") or os.path.basename(path),
                   cls.saved_time(root.get("Timestamp"), path),
                   Decklist(main, side), printings, root.get("FormatCode") or "", facts)

    @staticmethod
    def saved_time(stamp, path):
        """MTGO's save time, in UTC like "2025-10-14T00:22:30.394Z", as local time."""
        try:
            utc = dt.datetime.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S")
            return utc.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
        except (TypeError, ValueError, OverflowError, OSError):
            return dt.datetime.fromtimestamp(os.path.getmtime(path))


class DeckBundle:
    """Saved decks that count as one deck. The first one names it, unless MTGO
    named that one too; then the bundle goes by its archetype, if it has one."""

    def __init__(self, decks):
        self.decks = list(decks)
        self.name = self.decks[0].name
        self.default_name = ""  # the name it had before you gave it one ("" if you didn't)
        for deck in self.decks:
            deck.bundle = self

    def __iter__(self):
        return iter(self.decks)

    def __len__(self):
        return len(self.decks)

    @property
    def primary(self):
        return self.decks[0]

    @property
    def archetype(self):
        return self.primary.archetype

    @property
    def format(self):
        return self.primary.format

    @property
    def list_names(self):
        return [deck.name for deck in self.decks]

    def put_namer_first(self, played):
        """Put the deck that names the bundle first: a name you gave it over
        MTGO's "Clipboard Deck" names, then the one played most, then the
        latest saved. played counts matches per saved deck."""
        self.decks.sort(key=lambda d: (not d.is_auto_named, played[d], d.saved), reverse=True)
        self.name = self.primary.name


class DeckBundler:
    """Counts saved decks toward one archetype when their main decks share more
    than pct% of their cards (copies count, out of the bigger deck). It chains:
    if A is close to B and B to C, all three are one even if A and C are
    further apart, so every version of a list you keep tweaking stays together.

    groups (saved deck name -> a key) are the archetypes you chose yourself
    (see edits.ArchetypeDecks): decks with the same key always count toward
    one, decks with different keys never do, and a deck with none joins the
    decks it's close to as before, one of yours among them."""

    def __init__(self, pct, groups=None):
        self.pct = pct
        self.groups = dict(groups or {})

    def close(self, a, b):
        shared = a.decklist.shared_main(b.decklist)
        return shared * 100 > self.pct * max(a.decklist.size, b.decklist.size)

    def bundle(self, decks):
        top = list(range(len(decks)))
        chosen = {}  # the top deck of a bundle -> the key of the archetype you chose for it

        def find(i):
            while top[i] != i:
                i = top[i]
            return i

        def join(i, j):
            a, b = find(i), find(j)
            if a == b or (a in chosen and b in chosen and chosen[a] != chosen[b]):
                return
            top[a] = b
            if a in chosen:
                chosen[b] = chosen.pop(a)

        first = {}  # a key -> the first deck with it
        for i, deck in enumerate(decks):
            key = self.groups.get(deck.name)
            if key is not None:
                if key in first:
                    join(i, first[key])
                else:
                    first[key] = i
                    chosen[i] = key
        for i, a in enumerate(decks):
            for j in range(i):
                if self.close(a, decks[j]):
                    join(i, j)
        groups = collections.defaultdict(list)
        for i, deck in enumerate(decks):
            groups[find(i)].append(deck)
        return [DeckBundle(group) for group in groups.values()]


class DeckLibrary:
    """Your saved decks, bundled, with the card database that ties them to the
    cards in the logs. An empty library (no decks found) is falsy."""

    def __init__(self, decks=(), bundles=(), card_db=None):
        self.decks = list(decks)
        self.bundles = list(bundles)
        self.card_db = card_db
        self.renamed = {}  # the name a bundle had before you renamed it, case ignored -> it

    def __bool__(self):
        return bool(self.decks)

    @classmethod
    def load(cls, files, pct, notify=print, groups=None, imported=()):
        """The saved decks among the FoundFiles and the decks you imported
        (imported: edits.ImportedDecks), bundled at pct% and in the archetypes
        you chose (groups, see DeckBundler). Says why through notify and
        returns an empty library when there are none, or MTGO's card
        database can't be read."""
        imported = [deck for deck in imported if deck.decklist.main]
        if not files.decks and not imported:
            notify("Found no saved MTGO decks, so your decks aren't tracked.")
            return cls()
        if not files.card_dbs:
            notify("Found your saved decks but not MTGO's card database (a CardDataSource "
                   "folder), so your decks aren't tracked.")
            return cls()
        notify("Reading your saved decks and MTGO's card database...")
        try:
            card_db = CardDatabase.read(files.newest_card_db())
        except (CardDatabaseError, OSError) as exc:
            notify(f"Couldn't read MTGO's card database ({exc}), so your decks aren't tracked.")
            return cls()
        decks = [deck for deck in (SavedDeck.read(path, card_db) for path in files.deck_paths())
                 if deck is not None]
        decks += [SavedDeck.imported(deck.name, deck.format, deck.imported, deck.decklist,
                                     card_db) for deck in imported]
        return cls(decks, DeckBundler(pct, groups).bundle(decks), card_db)

    def identify(self, match, hero):
        """The saved deck you played in a match: the one holding the most of the
        cards you played, where using the same printings counts double (lists
        imported at different times often get different printings). A tie goes
        to the deck saved closest to the match; MTGO keeps only when a deck was
        last saved, so that can be before or after it. None when under 3/4 of
        the cards you played are in the best deck (it has been deleted, say, or
        the match was a draft)."""
        if not self.decks:
            return None
        seen = match.textures(hero)
        played = set(match.cards(hero)) - set(seen.values())  # anything logged without an id
        printings = set()
        for texture, logged in seen.items():
            cat = self.card_db.printing(texture)
            if cat is not None:
                printings.add(cat)
            played.add(self.card_db.name(cat) or logged)
        if not played:
            return None

        def fit(deck):
            return (len(played & deck.cards) + len(printings & deck.printings),
                    -abs((match.when - deck.saved).total_seconds()))

        best = max(self.decks, key=fit)
        return best if 4 * len(played & best.cards) >= 3 * len(played) else None

    def saved_deck_named(self, name):
        """The saved deck of this name (the one saved last, if several are),
        or None."""
        named = [deck for deck in self.decks if name and deck.name == name]
        return max(named, key=lambda deck: deck.saved) if named else None

    def bundle_named(self, name):
        """The bundle that goes by this name, case ignored, or None. Bundles
        get their names from name_bundles, once the matches are known."""
        key = name.casefold()
        found = next((b for b in self.bundles if key and b.name.casefold() == key), None)
        return found or self.renamed.get(key)  # it may name a deck you've renamed since

    def rename_bundles(self, names):
        """Give bundles the names you gave them: names maps a bundle's name to
        the one you gave it (see edits.DeckNames)."""
        for bundle in self.bundles:
            new = names.get(bundle.name)
            if new and new != bundle.name:
                self.renamed[bundle.name.casefold()] = bundle
                bundle.default_name, bundle.name = bundle.name, new

    def classify(self, classifier):
        """Give every saved deck its archetype."""
        for deck in self.decks:
            deck.archetype = classifier.classify_deck(deck)

    def name_bundles(self, played):
        """Name every bundle (played counts matches per saved deck). A bundle
        of decks MTGO named goes by its archetype; when several do, the one
        played most gets the plain name and the others a number after it.
        A name you gave a deck you've played is never reused."""
        for bundle in self.bundles:
            bundle.put_namer_first(played)

        def plays(bundle):
            return sum(played[d] for d in bundle)

        taken = {b.name.casefold() for b in self.bundles
                 if plays(b) and not b.primary.is_auto_named}
        unnamed = [b for b in self.bundles if b.primary.is_auto_named and b.archetype]
        unnamed.sort(key=lambda b: (-plays(b), -max(d.saved for d in b).timestamp(),
                                    b.primary.name))
        for bundle in unnamed:
            name, n = bundle.archetype.name, 1
            while name.casefold() in taken:
                n += 1
                name = f"{bundle.archetype.name} ({n})"
            taken.add(name.casefold())
            bundle.name = name


class DeckSignatures:
    """A decks.txt file: deck names, each with signature cards. It names your
    opponents' decks, and yours in matches none of your saved decks fits.

    One deck per line: a name, a colon, then signature cards separated by
    semicolons (card names can contain commas). Each side of a match gets the
    deck with the most of its cards seen.
    """

    def __init__(self, decks=()):
        self.decks = list(decks)  # (name, set of lower-case card names)

    def __bool__(self):
        return bool(self.decks)

    @classmethod
    def read(cls, path):
        decks = []
        with open(path, encoding="utf-8-sig") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or ":" not in line:
                    continue
                name, cards = line.split(":", 1)
                signature = {c.strip().lower() for c in cards.split(";") if c.strip()}
                if name.strip() and signature:
                    decks.append((name.strip(), signature))
        return cls(decks)

    def label(self, cards_seen):
        """The name of the deck with the most signature cards among these, or ''."""
        seen = {c.lower() for c in cards_seen}
        best, best_hits = "", 0
        for name, signature in self.decks:
            hits = len(seen & signature)
            if hits > best_hits:
                best, best_hits = name, hits
        return best
