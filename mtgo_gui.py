#!/usr/bin/env python3
r"""
mtgo_gui.py - your MTGO match history in a window, with charts and sortable tables.

Press Update results and it runs mtgo_scraper.py, so the results folder gets the
same files the command line writes. Then browse them:

    Overview   your win rates, your form over time and your last 10 matches'
               results, how you do in games 1, 2 and 3 on the play and on the
               draw, your archetypes, and the archetypes and cards you face most
               (Remove lands takes the lands out of those cards)
    Deck stats an archetype (your saved decks that count toward it
               together), in two views picked beside the title:
               Stats: its decks side by side (each one's match and game win
               rates, in games 1, 2 and 3 each, and what it changed from the
               deck saved before it), and under them, for every deck or the
               one picked: Your cards, how each card does (the games it was
               in the deck for, how often you played it, and your game win
               rate when you did and when you didn't); Their cards, the cards
               opponents showed against it and your game win rate when they
               did and when they didn't (Remove lands leaves the lands out);
               and Matchups, your win rates against each archetype you faced
               with it. A card you or they began a game with (a Leyline put
               onto the battlefield, a card revealed from an opening hand)
               counts as played, and so does one that showed itself in play
               without being cast: it triggered, used an ability, attacked or
               blocked (a creature Green Sun's Zenith found, say). The cards
               count every game, game 1 alone (Pre-board) or games 2 and 3
               (Post-board). Sideboard cards only lists just the cards in
               your sideboard, and Find a card only those, yours or theirs,
               with the words typed in their names; pick a card for more of
               its figures. Choose decks picks which of your decks count
               toward the archetype, See its matches goes to them, and the
               pencil beside its name (or F2) gives it a name of your own;
               leave it empty for its own.
               Decklist: a deck's cards by type with their mana costs,
               pictured (from Scryfall) or as a list; pick a card to see it
               large, and Change printing to show another of its printings
               (each card shows its newest until you do). A printing that
               comes both in foil and not has a Foil switch, for a foil shine
               on its picture that moves while you hover over it; a foil-only
               one is always foil. Export copies the deck's list, or saves it
               as a file, the way MTGO, Arena and the deck sites read it.
               Import takes a list from one of them (pasted, or a .txt or .dek
               file) as a deck of yours, a paper deck say: it counts like your
               saved decks from the update it starts, and Remove takes it out
               again. Double-click a deck or a card in the stats to see it here.
    Matches    every match, filtered by result, opponent, their deck or a card
               they played; pick one to see its games, to change what their
               deck counts as or to remove it (its drop-down opens on a
               search: type to find an archetype), double-click to read its log.
               Add match adds one no log has (a paper match, say), and Add
               several the rounds of an event at once: the opponent's name
               can be left out, a 1–1 is a draw, and a 2–1, 1–1 or 1–2 asks
               who won game 1 in a popup (another score says who won it).
               Either can leave that unsaid (Not known, or Skip): the match
               and its score count, its first two games in no figure by game.
               Each says whether it was played online or on paper, and which
               of your saved decks you played (it counts toward that deck's
               archetype), or a deck of its own you type in. Their deck, your
               deck and the format drop-downs open on a search, so typing
               finds one at once, or names one that isn't listed. A new
               archetype for their deck asks which colors it plays (click
               them, or type W U B R G, and C for colorless); the link under
               the list changes them later. "Removed by you" in the results
               menu lists the ones you removed, to put back.

Matches you add or remove, the decks you put in an archetype and the names
you give archetypes count in this window at once, and in the results files
from your next update, which keeps them that way; a deck you import counts
once the update its import starts is done.

Each archetype's colors show as mana symbols beside its name; your opponents' decks
show the colors of the spells they cast (for a match you added, those you
said), and those their archetype usually plays. (The symbols are Scryfall's;
see mtgo_tracker/gui/symbols/NOTICE.txt.)
The menus at the top right pick an archetype (or every one) and a period (all
time, last 30 days, ..., or Custom range: the days from one date to another,
picked on calendars) for the pages they're shown on; type part of an
archetype's name in the box beside them to find it. Once you've added matches
played on paper, another menu picks which count: those played online, those
on paper, or both. Settings has the
scraper's options, the theme, and how long an archetype can go unplayed before
the lists leave it out. F5 updates.

It needs PySide6 (Qt for Python) 6.5 or newer:

    pip install PySide6-Essentials
    python mtgo_gui.py

Keep it next to mtgo_scraper.py and the mtgo_tracker folder. It saves your
settings beside them, in mtgo_gui_settings.json. Renamed to mtgo_gui.pyw, it
opens without a console window on Windows.
"""

import sys

from mtgo_tracker.gui.app import main

if __name__ == "__main__":
    sys.exit(main())
