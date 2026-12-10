"""Deck archetypes, as the MTGO metagame community defines them.

The definitions come from MTGOFormatData (github.com/Badaro/MTGOFormatData,
MIT licence), the data behind the community's MTGO metagame breakdowns. For
each format it has rules ("a deck with Murktide Regent is Murktide") and
fallbacks: cards common in decks that have no defining card, like generic
control. archetype_data.py gets that data; this module applies it the way the
project's own tool, MTGOArchetypeParser, does:

  * a deck is an archetype when it meets every one of the archetype's
    conditions, and a variant of it when it meets the variant's too;
  * a deck no archetype fits gets the fallback it shares the most cards with,
    if those make up more than a tenth of its list;
  * an archetype that includes colours in its name takes the deck's colours:
    a colour counts when both the deck's lands and its other cards have it.

Where the parser reports a conflict when several archetypes fit, this picks
the one that asks for the most cards, so a specific archetype beats a broad
one, and keeps the others as alternatives.

Opponents' decks are only partly known, from the cards they showed, and the
rules are written for whole decklists: Belcher asks for Goblin Charbelcher and
two of seven rituals, and one ritual may be all an opponent cast. So when no
archetype fits a deck seen in part, it takes the archetype it comes nearest
to, if it shows at least one and a half of its conditions and lacks at most
one, and nothing it showed rules the archetype out. A fallback then needs at
least two of its cards to have been seen.
"""

import abc
import collections
import dataclasses
import enum
import re


class Zone(enum.Enum):
    """Which part of a deck a condition looks at."""
    MAIN = "Mainboard"
    SIDE = "Sideboard"
    EITHER = "MainOrSideboard"


class CardPool:
    """The cards a classifier looks at: a whole decklist, or the cards seen of a
    deck in a match (complete=False; those all count as main deck)."""

    def __init__(self, main, side=(), complete=True):
        self.main = dict(main)  # card name -> copies
        self.side = dict(side)
        self.complete = complete

    @classmethod
    def of_decklist(cls, decklist):
        return cls(decklist.main, decklist.side)

    @classmethod
    def of_seen(cls, cards):
        return cls({card: 1 for card in cards}, complete=False)

    def __bool__(self):
        return bool(self.main or self.side)

    def contains(self, card, zone):
        if zone is Zone.MAIN:
            return card in self.main
        if zone is Zone.SIDE:
            return card in self.side
        return card in self.main or card in self.side

    def count_of(self, cards, zone):
        """How many of these cards it holds. With Zone.EITHER a card in both the
        main deck and the sideboard counts twice, as the parser counts it."""
        main = sum(1 for card in self.main if card in cards) if zone is not Zone.SIDE else 0
        side = sum(1 for card in self.side if card in cards) if zone is not Zone.MAIN else 0
        return main + side

    def entries(self):
        """(card, copies) for each main-deck entry, then each sideboard entry."""
        yield from self.main.items()
        yield from self.side.items()

    @property
    def entry_count(self):
        return len(self.main) + len(self.side)


class Condition(abc.ABC):
    """One test an archetype puts a deck to."""

    TYPE_RE = re.compile(r"(?i)^(In|OneOrMoreIn|TwoOrMoreIn|DoesNotContain)"
                         r"(Mainboard|Sideboard|MainOrSideboard)?$")
    ZONES = {zone.value.lower(): zone for zone in Zone}

    evidence = 0  # how much meeting it says about a deck: what decides between archetypes

    @abc.abstractmethod
    def holds(self, pool):
        """Whether the cards in the pool meet the condition."""

    def share(self, pool):
        """How much of the condition the pool meets, from 0 to 1."""
        return 1.0 if self.holds(pool) else 0.0

    @classmethod
    def from_json(cls, data):
        """The condition a {"Type": ..., "Cards": [...]} object describes, or None
        for one with no cards (the parser skips those). Raises ValueError for
        a type it doesn't know."""
        cards = [card for card in data.get("Cards") or [] if isinstance(card, str)]
        if not cards:
            return None
        found = cls.TYPE_RE.match(str(data.get("Type", "")))
        if not found or (found.group(2) is None and found.group(1).lower() != "doesnotcontain"):
            raise ValueError(f"unknown condition type {data.get('Type')!r}")
        kind = found.group(1).lower()
        zone = cls.ZONES[found.group(2).lower()] if found.group(2) else Zone.EITHER
        if kind == "doesnotcontain":
            return Excludes(cards[0], zone)
        if kind == "in":
            return Requires(cards[:1], zone)
        return Requires(cards, zone, at_least=1 if kind == "oneormorein" else 2)


class Requires(Condition):
    """At least so many of the listed cards are in the deck."""

    evidence = 1

    def __init__(self, cards, zone, at_least=1):
        self.cards = frozenset(cards)
        self.zone = zone
        self.at_least = at_least

    def __repr__(self):
        return f"Requires({sorted(self.cards)}, {self.zone.name}, at_least={self.at_least})"

    def holds(self, pool):
        return pool.count_of(self.cards, self.zone) >= self.at_least

    def share(self, pool):
        """Half met when it asks for two cards and one is there."""
        return min(1.0, pool.count_of(self.cards, self.zone) / self.at_least)


class Excludes(Condition):
    """The card isn't in the deck. (For a deck seen only in part, a card not
    seen counts as not there.)"""

    def __init__(self, card, zone):
        self.card = card
        self.zone = zone

    def __repr__(self):
        return f"Excludes({self.card!r}, {self.zone.name})"

    def holds(self, pool):
        return not pool.contains(self.card, self.zone)


class Colors:
    """A deck's colours as letters in WUBRG order: "UR", or "" for colourless."""

    ORDER = "WUBRG"
    NAMES = {"W": "MonoWhite", "U": "MonoBlue", "B": "MonoBlack", "R": "MonoRed",
             "G": "MonoGreen", "WU": "Azorius", "WB": "Orzhov", "WR": "Boros",
             "WG": "Selesnya", "UB": "Dimir", "UR": "Izzet", "UG": "Simic", "BR": "Rakdos",
             "BG": "Golgari", "RG": "Gruul", "WUB": "Esper", "WUR": "Jeskai", "WUG": "Bant",
             "WBR": "Mardu", "WBG": "Abzan", "WRG": "Naya", "UBR": "Grixis", "UBG": "Sultai",
             "URG": "Temur", "BRG": "Jund", "WUBRG": "5Color"}  # four colours go by letters

    def __init__(self, letters=""):
        self.letters = "".join(c for c in self.ORDER if c in letters)

    def __str__(self):
        return self.letters or "C"

    def __eq__(self, other):
        return isinstance(other, Colors) and other.letters == self.letters

    def __hash__(self):
        return hash(self.letters)

    @property
    def name_prefix(self):
        """What goes in front of an archetype that names its colours, run
        together like the names in the data: "MonoRed", "Izzet", "WUBR"."""
        return self.NAMES.get(self.letters, self.letters)

    @classmethod
    def of(cls, pool, land_colors, card_colors):
        """The colours both the pool's lands and its other cards have."""
        in_lands, in_cards = collections.Counter(), collections.Counter()
        for card, copies in pool.entries():
            for color in land_colors.get(card, ""):
                in_lands[color] += copies
            for color in card_colors.get(card, ""):
                in_cards[color] += copies
        return cls("".join(c for c in cls.ORDER if in_lands[c] > 0 and in_cards[c] > 0))


class Definition(abc.ABC):
    """What archetypes and fallbacks have in common: a name in the data's style
    ("GenericControl") and whether the deck's colours go in front of it."""

    WORD_BREAK = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])|(?<=[^A-Z])(?=[A-Z])|"
                            r"(?<=[A-Za-z])(?=[^A-Za-z])")

    def __init__(self, name, include_color=False):
        self.name = name
        self.include_color = include_color

    def __repr__(self):
        return f"{type(self).__name__}({self.name!r})"

    def display_name(self, colors):
        """The name to show, like "Azorius Control" for GenericControl in WU."""
        name = self.name.replace("Generic", "")
        if self.include_color:
            name = colors.name_prefix + name
        return re.sub(r"\s+", " ", self.WORD_BREAK.sub(" ", name)).strip()


class ArchetypeRule(Definition):
    """An archetype: conditions a deck must all meet, and variants of it."""

    def __init__(self, name, include_color, conditions, variants=()):
        super().__init__(name, include_color)
        self.conditions = list(conditions)
        self.variants = list(variants)

    @classmethod
    def from_json(cls, data):
        """Raises ValueError when the data isn't a usable archetype."""
        if not isinstance(data, dict) or not isinstance(data.get("Name"), str):
            raise ValueError("no name")
        conditions = [Condition.from_json(c) for c in data.get("Conditions") or []
                      if isinstance(c, dict)]
        conditions = [c for c in conditions if c is not None]
        if not conditions:  # it would fit every deck
            raise ValueError("no conditions")
        variants = []
        for variant in data.get("Variants") or []:
            try:
                variants.append(cls.from_json(variant))
            except ValueError:
                continue  # a broken variant shouldn't lose the archetype
        return cls(data["Name"], bool(data.get("IncludeColorInName")), conditions, variants)

    @property
    def evidence(self):
        return sum(c.evidence for c in self.conditions)

    @property
    def complexity(self):
        return len(self.conditions)

    def holds(self, pool):
        return all(c.holds(pool) for c in self.conditions)

    def candidates(self, pool, met=None):
        """The ways the deck fits this archetype: each variant it fits, or the
        archetype itself when it fits no variant; none if it doesn't fit.
        met, from nearness(), takes the place of meeting every condition."""
        if met is None and not self.holds(pool):
            return []
        fits = [Candidate(self, variant, met) for variant in self.variants
                if variant.holds(pool)]
        return fits or [Candidate(self, None, met)]

    def nearness(self, pool):
        """(met, asked): how many of the conditions asking for cards the pool
        meets (a part met counts in part) out of how many there are; None if
        the pool has a card the archetype rules out."""
        met, asked = 0.0, 0
        for condition in self.conditions:
            if condition.evidence:
                asked += 1
                met += condition.share(pool)
            elif not condition.holds(pool):
                return None
        return met, asked


class Candidate:
    """An archetype, or one of its variants, that a deck fits (or, with met,
    comes near: how many of the archetype's conditions it meets)."""

    def __init__(self, rule, variant=None, met=None):
        self.rule = rule
        self.variant = variant
        self.met = met

    @property
    def definition(self):
        return self.variant or self.rule

    @property
    def evidence(self):
        base = self.rule.evidence if self.met is None else self.met
        return base + (self.variant.evidence if self.variant else 0)

    @property
    def complexity(self):
        return self.rule.complexity + (self.variant.complexity if self.variant else 0)


class FallbackRule(Definition):
    """A "pile" for decks with no defining cards: the cards common in them."""

    def __init__(self, name, include_color, common_cards):
        super().__init__(name, include_color)
        self.common_cards = frozenset(common_cards)
        self.size = len(common_cards)

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get("Name"), str):
            raise ValueError("no name")
        cards = [card for card in data.get("CommonCards") or [] if isinstance(card, str)]
        if not cards:
            raise ValueError("no common cards")
        return cls(data["Name"], bool(data.get("IncludeColorInName")), cards)

    def weight(self, pool):
        """How many of the pool's cards (copies counted) are common ones."""
        return sum(copies for card, copies in pool.entries() if card in self.common_cards)


@dataclasses.dataclass(frozen=True)
class Archetype:
    """What a classifier says a deck is."""
    name: str  # "Izzet Murktide", "Azorius Control"
    format: str  # whose rules named it: "Modern"
    colors: str = "C"  # its colours, "UR"
    generic: bool = False  # named by a fallback: a broad pile, not a defined archetype
    others: tuple = ()  # other archetypes it also fits

    def __str__(self):
        return self.name


class FormatRules:
    """One format's archetypes, fallbacks and card colours."""

    MIN_SIMILARITY = 0.1  # a fallback's cards must be more than this share of the list
    MIN_SEEN_FALLBACK = 2  # and, for a deck seen only in part, at least this many cards
    NEAR_MIN_MET = 1.5  # a deck seen in part must meet this much of an archetype
    NEAR_MAX_MISSING = 1.0  # and may lack this much of it

    def __init__(self, name, rules, fallbacks, land_colors, card_colors):
        self.name = name
        self.rules = list(rules)
        self.fallbacks = list(fallbacks)
        self.land_colors = land_colors  # card name -> colour letters, lands
        self.card_colors = card_colors  # and everything else

    def __repr__(self):
        return f"FormatRules({self.name!r}, {len(self.rules)} archetypes)"

    def classify(self, pool, fallback=True):
        """The pool's archetype, or None when nothing fits."""
        if not pool:
            return None
        colors = Colors.of(pool, self.land_colors, self.card_colors)
        candidates = [c for rule in self.rules for c in rule.candidates(pool)]
        if not candidates and not pool.complete:
            candidates = self.near_candidates(pool)
        if candidates:
            best = min(candidates, key=lambda c: (-c.evidence, -c.complexity))
            name = best.definition.display_name(colors)
            others = []
            for c in candidates:
                other = c.definition.display_name(colors)
                if other != name and other not in others:
                    others.append(other)
            return Archetype(name, self.name, str(colors), False, tuple(others))
        pile = self.best_fallback(pool) if fallback else None
        if pile is None:
            return None
        return Archetype(pile.display_name(colors), self.name, str(colors), True)

    def near_candidates(self, pool):
        """The archetypes a deck seen in part comes near enough to fitting."""
        found = []
        for rule in self.rules:
            nearness = rule.nearness(pool)
            if nearness is None:
                continue
            met, asked = nearness
            if met >= self.NEAR_MIN_MET and asked - met <= self.NEAR_MAX_MISSING:
                found.extend(rule.candidates(pool, met))
        return found

    def best_fallback(self, pool):
        """The fallback sharing the most cards with the pool, if enough."""
        weights = [(pile.weight(pool), pile) for pile in self.fallbacks]
        most = max((w for w, _ in weights), default=0)
        if most == 0:
            return None
        best = min((pile for w, pile in weights if w == most), key=lambda pile: pile.size)
        if most / pool.entry_count <= self.MIN_SIMILARITY:
            return None
        if not pool.complete and most < self.MIN_SEEN_FALLBACK:
            return None
        return best


class ArchetypeClassifier:
    """Names decks' archetypes with the rules of their format.

    catalog is anything with rules(format_name, when) -> FormatRules or None and
    format_names() (see archetype_data.FormatCatalog).
    """

    # Tried in this order for a deck whose format isn't known
    LIKELY_FORMATS = ("Modern", "Pioneer", "Standard", "Legacy", "Pauper", "Vintage")

    def __init__(self, catalog):
        self.catalog = catalog

    def classify_deck(self, deck):
        """A saved deck's archetype, by the rules of its format as they stood
        when it was last saved."""
        return self.classify(CardPool.of_decklist(deck.decklist), deck.format, deck.saved)

    def classify_seen(self, cards, format_name="", when=None):
        """The archetype of a deck seen only in part: the cards someone showed."""
        return self.classify(CardPool.of_seen(cards), format_name, when)

    def classify(self, pool, format_name="", when=None):
        if format_name:
            rules = self.catalog.rules(format_name, when)
            return rules.classify(pool) if rules else None
        for name in self.LIKELY_FORMATS:  # take the first format with an archetype that fits
            rules = self.catalog.rules(name, when)
            found = rules.classify(pool, fallback=False) if rules else None
            if found:
                return found
        return None
