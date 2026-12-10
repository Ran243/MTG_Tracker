r"""MTGO's card database (Data\CardDataSource): card names for the catalog ids in
saved decks and the texture ids in the logs, and each card's type, mana value,
mana cost and colors."""

import collections
import glob
import os
import re
import xml.etree.ElementTree as ET

from .mana import ManaCost, color_order
from .text import parse_int

# The kinds of card a deck list is sorted into, in the order it shows them
CARD_TYPES = ("Creature", "Planeswalker", "Battle", "Instant", "Sorcery", "Artifact",
              "Enchantment", "Land")


class CardFacts(collections.namedtuple("CardFacts", "kind mana_value cost colors")):
    """What the card database says of a card: its type (one of CARD_TYPES, ""
    when it doesn't say), its mana value (None when it doesn't), its mana cost
    written the usual way ("{1}{R}", see mana; "" for none) and its colors
    ("GW"; "" for none)."""

    __slots__ = ()


CardFacts.UNKNOWN = CardFacts("", None, "", "")  # a card the database doesn't have


class CardDatabaseError(Exception):
    """MTGO's card database couldn't be read."""


class CardDatabase:
    """Card names by catalog id (one per printing of a card), and what kind of
    card each is.

    Deck lists hold whole cards, so split-card halves resolve to the whole card
    and back faces to the front face; foils and other copies of a printing get
    the original's name.
    """

    # The database has an object per printing of a card, like
    #   <DigitalObject DigitalObjectCatalogID="DOC_125481">
    #     <CARDNAME_STRING id="ID1027_10215"/>
    #     <CARDTEXTURE_NUMBER value="250962"/> ...
    # It's 100 MB of plain machine-written XML, which these patterns read about
    # three times faster than an XML parser does.
    OBJECT_RE = re.compile(
        r'<DigitalObject DigitalObjectCatalogID="DOC_(\d+)">(.*?)</DigitalObject>', re.S)
    NESTED_RE = re.compile(r"<(\w+)>.*?</\1>", re.S)  # lists inside an object, e.g. split halves
    FIELD_RE = re.compile(r'<(CARDNAME_STRING|CARDTEXTURE_NUMBER|CLONE_ID|OTHER_FACE|'
                          r'SPLITCARD_PARENTCARD|CONVERTED_MANA_COST|MANA_COST_STRING|COLOR|'
                          r'IS_LAND|IS_CREATURE|IS_PLANESWALKER|IS_BATTLE|INSTANT|SORCERY|'
                          r'IS_ARTIFACT|IS_ENCHANTMENT) (?:id|value)="([^"]*)"')
    # Its flags for a card's types, and the type each one makes it, the first that
    # applies winning: a creature land is a land, an artifact creature a creature
    TYPE_FLAGS = (("IS_LAND", "Land"), ("IS_CREATURE", "Creature"),
                  ("IS_PLANESWALKER", "Planeswalker"), ("IS_BATTLE", "Battle"),
                  ("INSTANT", "Instant"), ("SORCERY", "Sorcery"), ("IS_ARTIFACT", "Artifact"),
                  ("IS_ENCHANTMENT", "Enchantment"))
    COLOR_LETTERS = {"COLOR_WHITE": "W", "COLOR_BLUE": "U", "COLOR_BLACK": "B",
                     "COLOR_RED": "R", "COLOR_GREEN": "G"}

    def __init__(self, strings, objects, by_texture, mana_values=None, costs=None, colors=None):
        self.strings = strings  # string id -> card name
        self.objects = objects  # catalog id -> {field: its id or value}
        self.by_texture = by_texture  # texture id -> catalog id
        self.mana_values = mana_values or {}  # string id -> mana value
        self.costs = costs or {}  # string id -> mana cost, as MTGO writes it ("1G#gw-")
        self.colors = colors or {}  # string id -> colors, like "COLOR_WHITE|COLOR_GREEN"
        self.halves = {}  # a split card's catalog id -> its halves' (which have its types)
        self._split_facts = None
        self._named = None  # a card's name -> the catalog id of a whole card of it
        self._folded = None  # the same, by the name with case ignored
        for cat, tags in objects.items():
            parent = parse_int(tags.get("SPLITCARD_PARENTCARD"))
            if parent is not None:
                self.halves.setdefault(parent, []).append(cat)

    @classmethod
    def read(cls, folder):
        """The database in a CardDataSource folder. Raises CardDatabaseError."""
        try:
            strings = {}
            for e in ET.parse(os.path.join(folder, "CARDNAME_STRING.xml")).getroot():
                if e.get("id"):
                    strings[e.get("id")] = e.text
        except (ET.ParseError, OSError) as exc:
            raise CardDatabaseError(str(exc)) from exc
        mana_values = {key: parse_int(text) for key, text in
                       cls.read_values(folder, "CONVERTED_MANA_COST").items()
                       if parse_int(text) is not None}
        objects, by_texture = {}, {}
        for path in glob.glob(os.path.join(folder, "client_*.xml")):
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue  # one unreadable card set shouldn't stop the rest
            for cat, body in cls.OBJECT_RE.findall(text):
                if "</" in body:  # its own fields are all <TAG .../>; drop nested lists
                    body = cls.NESTED_RE.sub("", body)
                fields = dict(cls.FIELD_RE.findall(body))
                if "<IS_BACK_FACE" in body:
                    fields["IS_BACK_FACE"] = ""
                objects[int(cat)] = fields
                texture = parse_int(fields.get("CARDTEXTURE_NUMBER"))
                if texture is not None:
                    by_texture[texture] = int(cat)
        if not objects:
            raise CardDatabaseError("no cards in it")
        return cls(strings, objects, by_texture, mana_values,
                   cls.read_values(folder, "MANA_COST_STRING"), cls.read_values(folder, "COLOR"))

    @staticmethod
    def read_values(folder, name):
        """{id: text} of one of the database's lists of values, like
        CONVERTED_MANA_COST.xml; {} when it can't be read (cards then just
        don't have what it says)."""
        try:
            return {e.get("id"): e.text or "" for e in
                    ET.parse(os.path.join(folder, name + ".xml")).getroot() if e.get("id")}
        except (ET.ParseError, OSError):
            return {}

    def whole(self, cat):
        """The catalog id of what a deck list holds for this object."""
        tags = self.objects.get(cat, {})
        if "SPLITCARD_PARENTCARD" in tags:
            return parse_int(tags["SPLITCARD_PARENTCARD"])
        if "IS_BACK_FACE" in tags:  # OTHER_FACE is the front face's texture id
            return self.by_texture.get(parse_int(tags.get("OTHER_FACE")), cat)
        return cat

    def printing(self, texture):
        """The catalog id a deck list holds for the card with this texture id."""
        cat = self.by_texture.get(texture)
        return None if cat is None else self.whole(cat)

    def name(self, cat, depth=0):
        """The card's name, or None if the database doesn't know the id."""
        tags = self.objects.get(cat)
        if tags is None or depth > 3:
            return None
        card = self.whole(cat)
        if card != cat:
            return self.name(card, depth + 1)
        if tags.get("CARDNAME_STRING") in self.strings:
            return self.strings[tags["CARDNAME_STRING"]]
        return self.name(parse_int(tags.get("CLONE_ID")), depth + 1)  # a foil, say

    def facts(self, cat):
        """What's known of the card a deck list holds for this id (CardFacts)."""
        split = self.split_facts().get(self.name(cat))
        if split is not None:
            return split
        objects = [self.objects[c] for c in self.copies(self.whole(cat))]
        if not objects:
            return CardFacts.UNKNOWN
        return CardFacts(self.type_of(objects),
                         self.first(objects, "CONVERTED_MANA_COST", self.mana_values),
                         str(ManaCost.from_mtgo(self.first(objects, "MANA_COST_STRING", self.costs))),
                         self.colors_of(objects))

    def facts_named(self, name):
        """What's known of a card by name, as the logs name cards (a split
        card's half or a back face is the whole card); CardFacts.UNKNOWN when
        the database doesn't know the name."""
        cat = self.named_id(name)
        return self.facts(cat) if cat is not None else CardFacts.UNKNOWN

    def named_id(self, name, any_case=False):
        """The catalog id of a whole card of this name, as the logs name
        cards; with any_case, of the name with case ignored too. None when
        the database doesn't know it."""
        if self._named is None:
            found = {}
            for cat, tags in self.objects.items():
                own = self.strings.get(tags.get("CARDNAME_STRING"))
                if own and own not in found:
                    found[own] = self.whole(cat)
            self._named = found
            self._folded = {}
            for own, cat in found.items():
                self._folded.setdefault(own.casefold(), cat)
        cat = self._named.get(name)
        if cat is None and any_case:
            cat = self._folded.get(name.casefold())
        return cat

    def deck_name(self, name):
        """The name MTGO's deck lists give a card named as a deck site might:
        case aside, a back face or a split card's half is the whole card, and
        "Front // Back" is the card with that front ("Delver of Secrets //
        Insectile Aberration" is Delver of Secrets). None when the database
        doesn't know it."""
        cat = self.named_id(name, any_case=True)
        if cat is None and " // " in name:
            cat = self.named_id(name.split(" // ")[0], any_case=True)
        return self.name(cat) if cat is not None else None

    def type_of(self, objects):
        """The type these objects' flags make a card ("" if they have none)."""
        return next((name for flag, name in self.TYPE_FLAGS for tags in objects
                     if tags.get(flag, "0") not in ("", "0")), "")

    def colors_of(self, objects):
        """The colors the first of these objects that says has ("" for none)."""
        text = self.first(objects, "COLOR", self.colors) or ""
        return color_order(self.COLOR_LETTERS.get(part, "") for part in text.split("|"))

    @staticmethod
    def first(objects, field, values):
        """What values has for the first of these objects' ids in field, or None."""
        return next((values[tags[field]] for tags in objects if tags.get(field) in values), None)

    def split_facts(self):
        """Each split card's CardFacts, by name, from the printings that list its
        halves (other printings give the whole a mana value of 0, or one half's,
        one half's type, and no cost): its halves' costs in the order its name
        has them, the sum of their mana values, and all their colors."""
        if self._split_facts is None:
            found = {}
            for parent, halves in self.halves.items():
                name = self.name(parent)
                tags = [self.objects[half] for half in halves if half in self.objects]
                if not name or not tags or name in found:
                    continue
                order = name.split(" // ")
                tags.sort(key=lambda t: self.place(order, self.strings.get(t.get("CARDNAME_STRING"))))
                values = [self.mana_values.get(t.get("CONVERTED_MANA_COST")) for t in tags]
                cost = ManaCost.joined(ManaCost.from_mtgo(self.costs.get(t.get("MANA_COST_STRING")))
                                       for t in tags)
                colors = color_order("".join(self.colors_of([t]) for t in tags))
                found[name] = CardFacts(self.type_of(tags),
                                        sum(values) if None not in values else None,
                                        str(cost), colors)
            self._split_facts = found
        return self._split_facts

    @staticmethod
    def place(order, name):
        return order.index(name) if name in order else len(order)

    def copies(self, cat):
        """This object, then the one it copies (a foil's original, say), and so on."""
        found = []
        while cat in self.objects and cat not in found and len(found) < 4:
            found.append(cat)
            cat = parse_int(self.objects[cat].get("CLONE_ID"))
        return found
