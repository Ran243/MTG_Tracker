"""Mana costs and colors: a card's cost as MTGO's card database writes it, read
into the usual way of writing it, and the colors a deck is.

The usual way, Scryfall's and the cards' rules text's, puts each symbol in
braces, "{1}{G}{G/W/P}{W}", with " // " between a split card's halves:
"{1}{R} // {1}{U}". Colors are letters in the order cards print them: "W",
"UR", "GWU" (Bant, not "WUG").
"""

import re

COLORS = "WUBRG"
COLOR_SET = frozenset(COLORS)
COLORLESS = "C"  # the colors of a deck whose spells ask for no color
COLOR_NAMES = {"W": "white", "U": "blue", "B": "black", "R": "red", "G": "green",
               COLORLESS: "colorless"}

# Every set of colors, each in the order cards print it: the allied pairs, the
# enemy pairs, the shards, the wedges, the four-color sets, then all five
COLOR_ORDERS = ("W", "U", "B", "R", "G",
                "WU", "UB", "BR", "RG", "GW", "WB", "UR", "BG", "RW", "GU",
                "GWU", "WUB", "UBR", "BRG", "RGW", "WBG", "URW", "BGU", "RWB", "GUR",
                "UBRG", "BRGW", "RGWU", "GWUB", "WUBR",
                "WUBRG")
ORDER_OF = {frozenset(order): order for order in COLOR_ORDERS}


def color_order(colors):
    """These colors (letters in any order and repeated; anything else is left
    out) in the order cards print them: color_order("WGW") is "GW"; "" for none."""
    return ORDER_OF.get(frozenset(c for c in colors if c in COLOR_SET), "")


def said_colors(text):
    """Colors as you'd say them ("ur", "C", "w u"): in the order cards print
    them, "C" for colorless, "" for none (anything else is left out)."""
    letters = (text or "").upper()
    return color_order(letters) or (COLORLESS if COLORLESS in letters else "")


def color_words(colors):
    """"blue and red", "colorless"; "" for none."""
    names = [COLOR_NAMES[c] for c in colors if c in COLOR_NAMES]
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


class ManaSymbol:
    """One symbol of a cost, by what's in its braces: generic mana ("2"), a
    color ("R"), "X", colorless ("C"), or one with parts, any of which pays it:
    a hybrid ("G/W"), "2/W", "C/W", a Phyrexian one ("U/P", which 2 life pays)
    or a hybrid Phyrexian one ("G/W/P")."""

    def __init__(self, text):
        self.text = text
        self.parts = text.split("/")
        self.colors = color_order(self.parts)
        self.phyrexian = "P" in self.parts[1:]
        self.generic = int(text) if text.isdigit() else None

    def __repr__(self):
        return f"ManaSymbol({self.text!r})"

    def __eq__(self, other):
        return isinstance(other, ManaSymbol) and other.text == self.text

    def __hash__(self):
        return hash(self.text)

    @property
    def asks(self):
        """The colors it asks a deck for: its own, unless life can pay it."""
        return "" if self.phyrexian else self.colors


class ManaCost:
    """A card's mana cost: its symbols, by face (a split card has a cost for
    each half). It's false when it has none, like a land's."""

    SYMBOL_RE = re.compile(r"\{([^{}]+)\}")
    # MTGO writes {1}{G}{G/W/P}{W} as "1G#gwpW": a number is that much generic
    # mana, and a small letter 10 or more of it ("a" is 10), but for "p", which
    # is snow ({S}, Arcum's Astrolabe's cost); a capital is a symbol; and "#"
    # starts three letters of one with parts ("#gw-" is {G/W}, "#2w-" {2/W},
    # "#up-" {U/P}), "-" filling what's left over.
    MTGO_RE = re.compile(r"#([^#]{3})|(\d+)|([a-z])|([A-Z])")
    MTGO_SMALL_SYMBOLS = {"p": "S"}  # the small letters that aren't amounts

    def __init__(self, faces=()):
        self.faces = [list(face) for face in faces if face]  # [[ManaSymbol]]

    @classmethod
    def parse(cls, text):
        """A cost written the usual way ("" for none)."""
        return cls([ManaSymbol(symbol) for symbol in cls.SYMBOL_RE.findall(part)]
                   for part in (text or "").split("//"))

    @classmethod
    def from_mtgo(cls, code):
        """A cost as MTGO's card database writes it ("" or None for none)."""
        symbols = []
        for parts, number, many, letter in cls.MTGO_RE.findall(code or ""):
            if parts:
                symbols.append(ManaSymbol("/".join(c.upper() for c in parts if c != "-")))
            elif number:
                symbols.append(ManaSymbol(str(int(number))))
            elif many in cls.MTGO_SMALL_SYMBOLS:
                symbols.append(ManaSymbol(cls.MTGO_SMALL_SYMBOLS[many]))
            elif many:
                symbols.append(ManaSymbol(str(10 + ord(many) - ord("a"))))
            else:
                symbols.append(ManaSymbol(letter))
        return cls([symbols])

    @classmethod
    def joined(cls, costs):
        """One cost of several faces' costs (a split card's halves)."""
        return cls(face for cost in costs for face in cost.faces)

    def __str__(self):
        return " // ".join("".join("{%s}" % s.text for s in face) for face in self.faces)

    def __repr__(self):
        return f"ManaCost({str(self)!r})"

    def __bool__(self):
        return bool(self.faces)

    def __eq__(self, other):
        return isinstance(other, ManaCost) and other.faces == self.faces

    def __hash__(self):
        return hash(str(self))

    @property
    def symbols(self):
        return [symbol for face in self.faces for symbol in face]

    @property
    def colors(self):
        """The colors of its symbols."""
        return color_order("".join(symbol.colors for symbol in self.symbols))

    @property
    def asks(self):
        """The colors it asks a deck for (those only life can stand in for left out)."""
        return color_order("".join(symbol.asks for symbol in self.symbols))


def deck_colors(cards):
    """The colors a deck is, from the cards of its main deck (anything with a
    kind, a cost, and colors, as CardFacts and DeckCard have them): those its
    spells' costs ask for, and the colors of spells with no cost (one you
    suspend, say). Lands don't count, nor costs life can pay. COLORLESS when
    its spells ask for no color, "" when none of its cards is known."""
    found, known = set(), False
    for card in cards:
        if not card.kind:  # not in the card database
            continue
        known = True
        if card.kind == "Land":
            continue
        cost = card.cost if isinstance(card.cost, ManaCost) else ManaCost.parse(card.cost)
        found.update(cost.asks if cost else card.colors)
    if not known:
        return ""
    return color_order(found) or COLORLESS


def seen_colors(cards):
    """The colors of a deck seen only in part (an opponent's, from the cards
    they showed), as deck_colors has them, but "" when they showed no spell:
    lands alone don't say what colors a deck is."""
    spells = [card for card in cards if card.kind and card.kind != "Land"]
    return deck_colors(spells) if spells else ""
