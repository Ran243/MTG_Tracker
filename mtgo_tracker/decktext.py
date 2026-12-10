"""Deck lists as text, the way MTGO, Arena and deck sites write them: reading
one (pasted, or from a .txt or MTGO .dek file) and writing one.

A list has a line for each card, "4 Lightning Bolt", the main deck first and
then the sideboard. Reading takes the ways those programs write it:

    4x Lightning Bolt            an x after the copies
    4 Lightning Bolt (M10) 146   a set and collector number after the name (Arena)
    4 [M10] Lightning Bolt       or a set before it
    1 Fire/Ice                   a split card with one slash (it's "Fire // Ice")
    Sideboard                    headings: Deck, Sideboard, Commander, Companion, ...
    SB: 2 Blood Moon             a sideboard card, said on its own line
    // a comment, # another     left out, unless it's a heading ("// Sideboard")

Without any headings, the cards after the last blank line are the sideboard
(MTGO's way). MTGO's .dek files are XML, which read_dek reads.
"""

import collections
import os
import re
import xml.etree.ElementTree as ET

from .decks import Decklist
from .text import parse_int

# What reading a list found: its cards (a Decklist), the name it gives itself
# ("" if none), and the lines it left out and why ("line 3: ...")
ParsedDeck = collections.namedtuple("ParsedDeck", "decklist name problems")


class DeckListError(ValueError):
    """A file that isn't a deck list."""


class DeckText:
    """Reads deck lists (read, read_dek, read_file) and writes them (write)."""

    MAIN, SIDE, COMPANION, SKIP, ABOUT = "main", "side", "companion", "skip", "about"
    HEADINGS = {
        "deck": MAIN, "main": MAIN, "maindeck": MAIN, "main deck": MAIN, "mainboard": MAIN,
        "commander": MAIN, "commanders": MAIN,
        "sideboard": SIDE, "side": SIDE, "side board": SIDE, "sb": SIDE,
        "companion": COMPANION, "companions": COMPANION,
        "maybeboard": SKIP, "maybe": SKIP, "considering": SKIP, "tokens": SKIP,
        "about": ABOUT}  # Arena's lists start with their name under About
    # how deck sites head a group of cards by type, "Creatures (16)": not cards
    GROUPS = {"creature", "creatures", "planeswalker", "planeswalkers", "battle", "battles",
              "instant", "instants", "sorcery", "sorceries", "artifact", "artifacts",
              "enchantment", "enchantments", "land", "lands", "spell", "spells", "other",
              "others", "nonland", "nonlands"}
    MAX_COPIES = 999
    MAX_FILE = 1 << 20  # a deck list's file is a few KB; this is plenty
    EXTENSIONS = (".txt", ".dek", ".dec", ".dck")
    HEADING_RE = re.compile(r"(?P<word>[A-Za-z][A-Za-z ]*?)\s*(?:\(\d+\))?\s*:?")
    CARD_RE = re.compile(r"(?P<copies>\d+)\s*[xX]?\s+(?P<name>\S.*)")
    SB_RE = re.compile(r"SB:\s*", re.IGNORECASE)
    NAME_RE = re.compile(r"Name\s+(?P<name>\S.*)", re.IGNORECASE)
    SET_BEFORE_RE = re.compile(r"^\[[A-Za-z0-9]{2,6}\]\s*")
    SET_AFTER_RE = re.compile(r"\s+\([A-Za-z0-9]{2,6}\)(?:\s+\S+)?$")
    MARKS_RE = re.compile(r"(?:\s+\*[A-Za-z]+\*)+$")  # Moxfield's *F* (foil) and *E* (etched)
    SLASHES_RE = re.compile(r"\s*/{1,2}\s*")

    @classmethod
    def read(cls, text):
        """The deck list in some text, as a ParsedDeck."""
        main, side, companions = (collections.Counter(), collections.Counter(),
                                  collections.Counter())
        name, problems = "", []
        section, headed = cls.MAIN, False  # headed: it has headings, so blank lines are just room
        entries = []  # (its block of lines between blank ones, section, copies, card)
        block = 0
        for number, raw in enumerate(text.splitlines(), 1):
            line = raw.strip().lstrip("﻿").strip()
            if not line:
                if entries and entries[-1][0] == block:
                    block += 1
                continue
            comment = line.startswith(("//", "#"))
            if comment:
                line = line.lstrip("/#").strip()
            heading = cls.heading(line)
            if heading is not None:
                headed = True
                if heading:  # a group of cards by type ("") doesn't change the section
                    section = heading
                continue
            if comment or section == cls.SKIP:
                continue
            if section == cls.ABOUT:
                found = cls.NAME_RE.fullmatch(line)
                if found and not name:
                    name = " ".join(found.group("name").split())
                continue
            into = section
            sideboard = cls.SB_RE.match(line)
            if sideboard:
                line, into = line[sideboard.end():], cls.SIDE
            card = cls.CARD_RE.fullmatch(line)
            if card is None:
                problems.append(f"line {number}: {raw.strip()!r} doesn't start with how many "
                                "copies")
                continue
            copies, card_name = int(card.group("copies")), cls.clean_name(card.group("name"))
            if not card_name:
                problems.append(f"line {number}: {raw.strip()!r} has no card name")
            elif not 1 <= copies <= cls.MAX_COPIES:
                problems.append(f"line {number}: {raw.strip()!r} has {copies} copies")
            else:
                entries.append((block, into, copies, card_name))
        last = entries[-1][0] if entries else 0
        split = not headed and any(entry[0] != last for entry in entries)
        for at, into, copies, card in entries:
            if into == cls.COMPANION:
                companions[card] += copies
            elif into == cls.SIDE or (split and at == last):
                side[card] += copies
            else:
                main[card] += copies
        for card, copies in companions.items():  # Arena lists it in the sideboard as well
            if card not in side:
                side[card] = copies
        return ParsedDeck(Decklist(main, side), name, problems)

    @classmethod
    def heading(cls, line):
        """What a line heads: the section it starts (MAIN, SIDE, ...), "" for a
        deck site's group of cards by type, or None if it's no heading."""
        found = cls.HEADING_RE.fullmatch(line)
        if found is None:
            return None
        word = " ".join(found.group("word").split()).casefold()
        if word in cls.HEADINGS:
            return cls.HEADINGS[word]
        return "" if word in cls.GROUPS else None

    @classmethod
    def clean_name(cls, text):
        """A card's name without a set or collector number around it, and a
        split card's halves between " // "."""
        name = cls.SET_BEFORE_RE.sub("", text.strip())
        name = cls.MARKS_RE.sub("", name)
        name = cls.SET_AFTER_RE.sub("", name)
        name = cls.SLASHES_RE.sub(" // ", name)
        return " ".join(name.split())

    @classmethod
    def read_dek(cls, text):
        """The deck list in an MTGO .dek file's text, as a ParsedDeck (a .dek
        file doesn't name its deck). Raises DeckListError if it isn't one."""
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise DeckListError(f"it isn't an MTGO deck file ({exc})") from exc
        if root.tag != "Deck":
            raise DeckListError("it isn't an MTGO deck file")
        main, side, problems = collections.Counter(), collections.Counter(), []
        for number, item in enumerate(root.iter("Cards"), 1):
            card, copies = cls.clean_name(item.get("Name") or ""), parse_int(item.get("Quantity"))
            if not card or copies is None or not 1 <= copies <= cls.MAX_COPIES:
                problems.append(f"card {number}: no name, or no copies")
                continue
            into = side if (item.get("Sideboard") or "").strip().lower() == "true" else main
            into[card] += copies
        return ParsedDeck(Decklist(main, side), "", problems)

    @classmethod
    def read_file(cls, path):
        """The deck list in a file (.dek as MTGO writes it, anything else as
        text), named for the file unless it names itself. Raises what
        file_text does."""
        parsed = cls.read(cls.file_text(path))
        return parsed._replace(name=parsed.name or os.path.splitext(os.path.basename(path))[0])

    @classmethod
    def file_text(cls, path):
        """A deck list file's text, as read() reads it: a .dek file's list
        written out (see write), any other file's text as it is. Raises
        OSError, and DeckListError for a file too big to be a deck list, one
        that isn't text, or a .dek file that isn't MTGO's."""
        with open(path, "rb") as fh:
            data = fh.read(cls.MAX_FILE + 1)
        if len(data) > cls.MAX_FILE:
            raise DeckListError("it's too big to be a deck list")
        if b"\x00" in data:
            raise DeckListError("it isn't text")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")  # an older program's file
        if not (path.lower().endswith(".dek") or text.lstrip().startswith("<")):
            return text
        decklist = cls.read_dek(text).decklist
        return cls.write([(copies, card) for card, copies in decklist.main.items()],
                         [(copies, card) for card, copies in decklist.side.items()])

    @staticmethod
    def write(main, side=()):
        """A list as text: "4 Lightning Bolt" a line, the main deck, then a
        blank line and the sideboard (MTGO's way, which Arena and the deck
        sites read too; with no main deck, a Sideboard heading instead).
        main, side: (copies, name) pairs, in their order."""
        lines = [f"{copies} {name}" for copies, name in main]
        side = list(side)
        if side:
            lines += ["" if lines else "Sideboard"] + [f"{copies} {name}" for copies, name in side]
        return "\n".join(lines) + "\n"
