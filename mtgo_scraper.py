#!/usr/bin/env python3
r"""
mtgo_scraper.py - export your Magic: The Gathering Online match history.

MTGO saves a log of every match you play (files named Match_GameLog_*.dat)
inside its install folder, %LOCALAPPDATA%\Apps\2.0 on Windows. This script
finds those logs, parses them, and writes six files to ./mtgo_export:

    matches.csv     one row per match: opponent, result, game score, decks, archetypes, cards
                    seen, and the colors of the spells your opponent showed (opp_colors)
    games.csv       one row per game: play/draw, mulligans, turns, how it ended
    decks.csv       one row per archetype you played (your saved decks counted toward it
                    together): its MTGOFormatData archetype, match and game win rates
    deck_lists.csv  every card of your saved decks: copies, type, mana value, cost
                    (like {1}{U}{U}) and colors, by the archetype each counts toward
    cards.csv       every card you and your opponents showed, with its type, mana
                    value, cost and colors (from MTGO's card database)
    summary.txt     your overall record and splits (also printed on screen)

The cards a player showed are the ones the log has them play, cast, cycle,
discard or begin a game with (a Leyline), and the ones that show themselves in
play without being cast: by a trigger, an ability, an attack or a block (a
creature Green Sun's Zenith found, say). A back face counts as its card (by
MTGO's card database), and a token isn't a card.

Your deck in each match is the saved MTGO deck that holds the cards you played
(MTGO keeps your saved decks next to the logs). Your decks count toward
archetypes: decks whose main decks share more than 90% of their cards (55 of
60) count toward one, so re-imports and small edits of a list add up under one
name, and the window can put any decks you choose in one. The summary lists
the archetypes you've played in the last 3 months; decks.csv has every one.

Archetypes come from MTGOFormatData (github.com/Badaro/MTGOFormatData), the
definitions behind the community's MTGO metagame breakdowns. Your deck gets its
archetype from its whole list, by the rules of the format you saved it in;
your opponent's comes from the cards they showed. The data is downloaded into
the results folder at most once a day; nothing about you is sent anywhere.
A deck MTGO named itself ("Clipboard Deck12") goes by its archetype.

What you change in the window (mtgo_gui.py) is kept in the results folder,
and every export makes the change again:

    manual_archetypes.csv   opponents' archetypes you set; they count in place
                            of the ones found (matches.csv keeps those as
                            opp_archetype_found)
    added_matches.csv       matches you added that no log has (a paper match,
                            say); they count like the rest. You can add rows
                            in a spreadsheet too: a date like 2026-12-31 18:30,
                            the opponent, and the games won and lost in order,
                            like WLW (??W for a 2-1 that doesn't say who won
                            game 1); the other columns can stay blank
                            (opp_colors is their deck's colors, like UR, or C
                            for colorless).
    removed_matches.json    matches you removed; they count nowhere.
    deck_names.csv          names you gave your archetypes; every file calls
                            them so (decks.csv keeps the name each had before
                            as default_name). A name follows its saved decks.
    archetype_decks.csv     the archetypes you put your saved decks in: decks
                            with the same label in the archetype column count
                            toward one, decks with different labels never do,
                            and a deck not in it goes with the decks it shares
                            cards with.
    imported_decks.csv      deck lists you imported in the window (a paper deck,
                            say), a row per card; they count as saved decks.
    card_printings.json     the printing you picked for a card in the window's
                            decklist (each card shows its newest otherwise).

The window's decklist (on its Deck stats page) keeps the card pictures and
printings it gets from Scryfall in a scryfall folder there too, so a deck seen
once shows offline; only card names are sent to Scryfall.

If one of them can't be read, the export stops and says why, rather than count
matches you removed or leave out ones you added.

Apart from that download, it only reads files MTGO has already saved on your
computer. It doesn't log in anywhere or touch the running client. Python 3.8+,
standard library only. For a window with charts and sortable tables instead,
run mtgo_gui.py (it needs PySide6: pip install PySide6-Essentials).

The code is in the mtgo_tracker folder next to this file; keep them together.

Examples
    python mtgo_scraper.py                       find the logs, detect your username
    python mtgo_scraper.py --user YourName       set your username yourself
    python mtgo_scraper.py --since 2026-01-01    only matches from that date on
    python mtgo_scraper.py --bundle 80           count decks sharing over 80% as one
    python mtgo_scraper.py --recent-months 0     list every deck in the summary, not
                                                 only those played in the last 3 months
    python mtgo_scraper.py --decks decks.txt     name decks from signature cards
    python mtgo_scraper.py --no-archetypes       don't download or name archetypes
    python mtgo_scraper.py --backup              also keep a copy of the raw logs
                                                 (a clean MTGO reinstall deletes them)
    python mtgo_scraper.py --dump FILE.dat       print one log as readable text

decks.txt names your opponents' decks, and yours in matches none of your saved
decks fits. It has one deck per line: a name, a colon, then signature cards
separated by semicolons (card names can contain commas). Each side of a match
gets the deck with the most of its cards seen, so pick cards specific to the deck:

    Amulet Titan: Amulet of Vigor; Primeval Titan; Summoner's Pact
    Burn: Lava Spike; Rift Bolt; Skewer the Critics
"""

import sys

from mtgo_tracker.cli import main

if __name__ == "__main__":
    sys.exit(main())
