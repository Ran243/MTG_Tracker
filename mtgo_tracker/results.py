"""The results folder: the files an export writes, and reading them back.

    matches.csv   one row per match: opponent, result, game score, decks, archetypes, cards seen
    games.csv     one row per game: play/draw, mulligans, turns, how it ended
    decks.csv     one row per deck you played: its archetype, match and game win rates
    deck_lists.csv  every card of your saved decks, with its type, mana value, cost and colors
    cards.csv     every card you and your opponents showed, with its type, mana value, cost
                  and colors
    summary.txt   your overall record and splits (the command line prints it too)

The window reads them back with the same column lists, so the two can't
disagree about what's in them. The changes you make yourself (matches added
and removed, archetypes set) are kept beside them; see edits.
"""

import csv
import datetime as dt
import os


class CsvTable:
    """One of the CSV files: its name and its columns, in order."""

    def __init__(self, file_name, fields):
        self.file_name = file_name
        self.fields = list(fields)

    def __repr__(self):
        return f"CsvTable({self.file_name!r})"


MATCHES = CsvTable("matches.csv", [
    "date", "match_id", "opponent", "result", "score", "games", "g1_play_draw", "your_roll",
    "opp_roll", "format", "your_deck", "your_list", "your_archetype", "opp_deck",
    "opp_archetype", "opp_archetype_found", "opp_colors", "opp_cards", "your_cards", "notes",
    "log_file", "venue"])
GAMES = CsvTable("games.csv", [
    "date", "match_id", "opponent", "game", "result", "play_draw", "your_mulligans",
    "opp_mulligans", "turns", "how_it_ended", "your_deck", "your_archetype", "opp_deck",
    "opp_archetype", "opp_cards", "your_cards"])
DECKS = CsvTable("decks.csv", [
    "deck", "archetype", "format", "matches", "match_wins", "match_losses", "match_win_pct",
    "game_wins", "game_losses", "game_win_pct", "first_played", "last_played", "lists",
    "default_name"])
DECK_LISTS = CsvTable("deck_lists.csv", [
    "deck", "list", "saved", "format", "archetype", "section", "copies", "card", "type",
    "mana_value", "mana_cost", "colors"])
CARDS = CsvTable("cards.csv", ["card", "type", "mana_value", "mana_cost", "colors"])


class ResultsFolder:
    """A folder an export writes to."""

    TABLES = (MATCHES, GAMES, DECKS, DECK_LISTS, CARDS)
    SUMMARY = "summary.txt"
    RAW_LOGS = "raw_logs"  # where --backup copies the logs
    ARCHETYPE_DATA = "archetype_data"  # where the downloaded archetype rules are kept

    def __init__(self, path):
        self.path = path

    def __repr__(self):
        return f"ResultsFolder({self.path!r})"

    def file(self, name):
        return os.path.join(self.path, name)

    @property
    def raw_logs(self):
        return self.file(self.RAW_LOGS)

    @property
    def archetype_data(self):
        return self.file(self.ARCHETYPE_DATA)

    def create(self):
        os.makedirs(self.path, exist_ok=True)

    def write(self, table, rows):
        """Write a table (raises PermissionError when Excel has the file open)."""
        self.write_csv(self.file(table.file_name), table, rows)

    def replace(self, table, rows):
        """Write a table the safe way (see replace_file). Raises OSError."""
        self.replace_file(table.file_name, lambda path: self.write_csv(path, table, rows))

    def replace_file(self, name, write):
        """Write a file by way of a new one (write(path) fills it) that then
        takes the old one's place, so a crash can't leave it half written.
        Raises OSError."""
        self.create()
        path = self.file(name)
        temp = path + ".new"
        try:
            write(temp)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)

    @staticmethod
    def write_csv(path, table, rows):
        """Write rows under the table's columns, then any others they have
        (columns you added in a spreadsheet, say, are kept)."""
        rows = list(rows)
        extra = []
        for row in rows:
            for key in row:
                if key not in table.fields and key not in extra:
                    extra.append(key)
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:  # the BOM makes Excel read UTF-8
            writer = csv.DictWriter(fh, fieldnames=table.fields + extra, restval="")
            writer.writeheader()
            writer.writerows(rows)

    def write_summary(self, text):
        with open(self.file(self.SUMMARY), "w", encoding="utf-8") as fh:
            fh.write(text + "\n")

    def read(self, table):
        """A table's rows as {column: text}. Every column is there, blank if the
        file came from an older version without it. Raises FileNotFoundError,
        OSError, UnicodeDecodeError or csv.Error."""
        with open(self.file(table.file_name), encoding="utf-8-sig", newline="") as fh:
            rows = []
            for row in csv.DictReader(fh):
                clean = dict.fromkeys(table.fields, "")
                clean.update((key, value or "") for key, value in row.items() if key)
                rows.append(clean)
            return rows

    def columns(self, table):
        """The columns a table's file has (older versions wrote fewer), or []
        if there's no file. Raises OSError, UnicodeDecodeError or csv.Error."""
        try:
            with open(self.file(table.file_name), encoding="utf-8-sig", newline="") as fh:
                return next(csv.reader(fh), [])
        except FileNotFoundError:
            return []

    def modified(self, table):
        """When a table was last written, or None if it hasn't been."""
        path = self.file(table.file_name)
        return dt.datetime.fromtimestamp(os.path.getmtime(path)) if os.path.isfile(path) else None
