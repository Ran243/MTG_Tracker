# MTG Match Tracker

Scrapes Magic: The Gathering Online match history, read from the logs MTGO saves
on your computer: winrates, decks and archetypes, matchups, and how each card
does. It only reads files MTGO has already saved. It doesn't log in anywhere or
touch the running client.

## Setup

You need Python 3.8 or newer and MTGO's logs, which it finds by itself in
MTGO's install folder on Windows. The window also needs PySide6:

```
pip install -r requirements.txt
```

## The window

```
python mtgo_gui.py
```

Press **Update results** (F5) to read your logs, then browse:

- **Overview**: your winrates and form over time, games 1, 2 and 3 on the play
  and on the draw, and the archetypes and cards you face most.
- **Deck stats**: an archetype's decks, how each card does, your matchups, and
  its decklists with card pictures from Scryfall.
- **Matches**: every match with its games and log. You can also add a match no
  log has (a paper one, say), remove one, or change what an opponent's deck
  counts as.
- **Settings**: the scraper's options and the theme.

## The command line

```
python mtgo_scraper.py
```

It writes `matches.csv`, `games.csv`, `decks.csv`, `deck_lists.csv`,
`cards.csv` and `summary.txt` to `./mtgo_export`. `python mtgo_scraper.py --help`
lists its options, and the top of `mtgo_scraper.py` explains each file.

## The app

```
pip install pyinstaller
python packaging/build_app.py --install
```

This builds **MTG Match Tracker.exe**, one file that runs without Python, and
adds it to the Start menu and the desktop. The app keeps its results and
settings in `%LOCALAPPDATA%\MTG Match Tracker`; the first install copies yours
there.

## Your data

Your results (`mtgo_export/`) and the window's settings
(`mtgo_gui_settings.json`) stay on your computer, and Git ignores both. What
you change in the window is kept in the results folder too. The only downloads
are the archetype definitions, from GitHub at most once a day, and the
decklist's card pictures from Scryfall (only card names are sent).

## Credits

Archetypes come from [MTGOFormatData](https://github.com/Badaro/MTGOFormatData),
and card pictures and mana symbols from [Scryfall](https://scryfall.com).
Magic: The Gathering and its mana symbols are trademarks of Wizards of the
Coast LLC. This project isn't approved or endorsed by Wizards of the Coast or
by Scryfall.
