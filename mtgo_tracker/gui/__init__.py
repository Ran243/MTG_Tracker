"""The window: mtgo_gui.py runs mtgo_tracker.gui.app.main().

    theme      colours, fonts, icons and the style every widget paints with
    widgets    the building blocks: cards, tiles, meters, badges, switches...
    namepicker  the drop-down that picks a name (an archetype, a deck, a format) by
               searching, and asks a new archetype's colors
    charts     the winrate-over-time chart
    tables     sortable tables in the window's style, filtered by the words typed
    data       the results folder read back: matches, games, archetypes, statistics
    grouping   your decks in the archetypes you chose since the last update
    decklists  your saved decks' lists (deck_lists.csv), for the deck view
    cardstats  an archetype's decks, their cards and their opponents' in numbers, for
               the deck stats page
    lands      the Remove lands checkbox for the opponents' cards
    choosedecks  the dialog that picks which decks count toward an archetype
    pips       mana symbols drawn (from the symbols folder): a card's cost, a deck's colors
    pictures   cards' printings and pictures from Scryfall, fetched in the background
    printings  the dialog that picks which printing a card shows
    zoom       a card's picture shown big while the pointer rests on it
    pages      one class per page, each showing a Scope of the data
    gamelog    a match's log, laid out to read
    matchform  the form for a match you add yourself, or change
    bulkform   the form for several matches you add at once: the rounds of an event
    deckforms  the forms that import a deck list as a deck of yours, and export one
    update     running mtgo_scraper.py in the background
    periods    the period menu: so many days back, all time, or a range of days
    settings   what the window remembers between runs
    window     the main window, which ties pages, settings and updates together
    app        starting it all
    bundle     the app: the window and the scraper in one .exe (packaging/build_app.py)

It needs PySide6 (Qt for Python) 6.5 or newer.
"""
