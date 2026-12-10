"""mtgo_tracker - your Magic: The Gathering Online match history, from the logs
MTGO saves on your computer.

Run it with mtgo_scraper.py (the command line) or mtgo_gui.py (the window).
The package is in layers, each using only the ones above it:

    text          wording shared by everything that prints ("3 matches")
    recency       which decks count as played lately (the last few months)
    logs          one Match_GameLog file and the text in it
    install       where MTGO keeps its logs, saved decks and card database
    parser        a log read into a Match of Games
    mana          mana costs (MTGO's way of writing them, and the usual one) and colors
    cards         MTGO's card database: names for the ids in decks and logs, and
                  each card's type, mana value, cost and colors
    decks         your saved decks, bundled when they're nearly the same
    archetypes    archetype rules (from MTGOFormatData) and the classifier
    archetype_data  getting those rules: downloaded and cached, or a local copy
    scryfall      cards' printings and pictures from Scryfall, cached, and the
                  printing you pick for each card (for the window's decklist)
    history       your matches seen from your side, and their statistics
    results       the files an export writes, and reading them back
    report        what goes in those files and in the printed summary
    edits         the changes you make yourself: matches added and removed,
                  archetypes set, kept beside those files
    cli           the command line that puts it all together

The window (mtgo_tracker.gui) needs PySide6. Everything else is standard
library only and runs on Python 3.8 or newer.
"""

__version__ = "2.0"
