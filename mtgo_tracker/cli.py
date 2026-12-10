"""The command line: mtgo_scraper.py runs ExportRun with the options it was given."""

import argparse
import csv
import datetime as dt
import os
import sys

from .archetype_data import ArchetypeDataUnavailable, GitHubArchetypeData, LocalArchetypeData
from .archetypes import ArchetypeClassifier
from .decks import DeckLibrary, DeckSignatures
from .edits import (ADDED_MATCHES, ARCHETYPE_DECKS, DECK_NAMES, IMPORTED_DECKS, MANUAL_ARCHETYPES,
                    REMOVED_MATCHES, AddedMatches, ArchetypeDecks, DeckNames, ImportedDecks,
                    ManualArchetypes, RemovedMatches)
from .history import HistoryBuilder, PlayerIdentifier, UnknownPlayer
from .install import FileFinder
from .logs import LogFile
from .parser import MatchLogParser, UnusableLog
from .recency import RecentDecks
from .report import Export, LogBackup, SummaryReport
from .results import ResultsFolder
from .text import plural


class Options:
    """What the command line asked for, checked."""

    def __init__(self, args):
        self.logs_dir = args.logs_dir  # list of folders, or None
        self.user = args.user
        self.out = args.out
        self.since = args.since  # a datetime, or None
        self.bundle = args.bundle
        self.recent_months = args.recent_months
        self.decks = args.decks
        self.backup = args.backup
        self.dump = args.dump
        self.debug = args.debug
        self.archetypes = not args.no_archetypes
        self.archetype_data = args.archetype_data

    @staticmethod
    def parser():
        ap = argparse.ArgumentParser(
            description="Export your MTGO match history from the game logs MTGO saves locally.",
            epilog="See the top of mtgo_scraper.py for examples and the decks.txt format.")
        ap.add_argument("--logs-dir", action="append", metavar="DIR",
                        help="folder to search for Match_GameLog_*.dat files (can repeat; "
                             "default: MTGO's install folder)")
        ap.add_argument("--user", help="your MTGO username (default: the player in the most "
                                       "matches)")
        ap.add_argument("--out", default="mtgo_export", help="output folder (default: mtgo_export)")
        ap.add_argument("--since", metavar="YYYY-MM-DD", help="skip matches before this date")
        ap.add_argument("--bundle", type=float, default=90, metavar="PCT",
                        help="count saved decks as one deck when their main decks share more "
                             "than PCT%% of their cards (default: 90)")
        ap.add_argument("--recent-months", type=int, default=RecentDecks.DEFAULT_MONTHS,
                        metavar="N",
                        help="list only the decks played in the last N months in the summary "
                             "(default: %(default)s; 0 lists every deck; decks.csv always has "
                             "them all)")
        ap.add_argument("--decks", metavar="FILE", help="deck signature file for naming decks")
        ap.add_argument("--no-archetypes", action="store_true",
                        help="don't name archetypes (they come from MTGOFormatData on GitHub, "
                             "downloaded at most once a day)")
        ap.add_argument("--archetype-data", metavar="PATH",
                        help="a zip or folder of MTGOFormatData to use instead of downloading it")
        ap.add_argument("--backup", action="store_true", help="copy the raw logs into OUT/raw_logs")
        ap.add_argument("--dump", metavar="FILE", help="print one log file as readable text and exit")
        ap.add_argument("--debug", action="store_true", help="list every skipped log and why")
        return ap

    @classmethod
    def parse(cls, argv=None):
        """The options in argv; argparse exits with a message when they're wrong."""
        ap = cls.parser()
        args = ap.parse_args(argv)
        if args.since:
            try:
                args.since = dt.datetime.strptime(args.since, "%Y-%m-%d")
            except ValueError:
                ap.error("--since needs a date like 2026-01-31")
        if not 0 <= args.bundle <= 100:
            ap.error("--bundle needs a percentage from 0 to 100")
        if args.recent_months < 0:
            ap.error("--recent-months needs a number of months: 0 or more")
        return cls(args)


class ExportRun:
    """One run of the export: find the logs, read them, make the changes you
    made yourself (matches added and removed), work out your decks and
    archetypes, write the results folder and print the summary."""

    def __init__(self, options, say=print, finder=None, parser=None, now=None):
        self.options = options
        self.say = say
        self.finder = finder or FileFinder()
        self.parser = parser or MatchLogParser()
        self.folder = ResultsFolder(options.out)
        self.archetype_source = None  # where the archetype rules came from, once read
        self.now = now  # when "the last few months" end: now, unless told otherwise

    def run(self):
        """Returns the exit code: 0 done, 1 nothing to do, 2 you need to say who you are."""
        if self.options.dump:
            for i, line in enumerate(LogFile(self.options.dump).readable_lines()):
                self.say(f"{i:5d}  {line}")
            return 0
        found = self.find_logs()
        if found is None:
            return 1
        self.say(f"Found {plural(len(found.logs), 'match log')}, parsing...")
        matches, skipped = self.parse(found)
        try:
            hero = PlayerIdentifier(self.options.user).identify(matches)
        except UnknownPlayer as exc:
            for line in exc.lines():
                self.say(line)
            return 2
        mine = [m for m in matches if hero in m.players]
        not_mine = len(matches) - len(mine)
        edits = self.match_edits()
        if edits is None:
            return 1
        added, removed = edits
        if added:
            mine = sorted(mine + [a.to_match(hero) for a in added], key=lambda m: m.when)
        if self.options.since:
            mine = [m for m in mine if m.when >= self.options.since]
        left_out = sum(1 for m in mine if m.match_id in removed)
        mine = [m for m in mine if m.match_id not in removed]
        if not mine:
            self.say(f"No matches for {hero} in that date range.")
            return 1

        if self.options.logs_dir:  # your saved decks and the card database stay in MTGO's folder
            found.add_decks_from(self.finder.scan(self.finder.default_roots()))
        chosen = self.archetype_decks()
        library = DeckLibrary.load(found, self.options.bundle, notify=self.say,
                                   groups=chosen.groups(), imported=self.imported_decks())
        if library.card_db is not None:  # a card seen in play by its back face is that card
            for match in mine:
                match.name_seen_cards(library.card_db.deck_name)
        signatures = self.signatures()
        if signatures is None:
            return 1
        classifier = self.classifier()
        manual = self.manual_archetypes()
        deck_names = self.deck_names()
        history = HistoryBuilder(hero, library, signatures, classifier, manual,
                                 deck_names).build(mine)

        no_deck = "(no matching saved deck)" if library else "(unlabeled)"
        deck_stats = history.deck_stats(no_deck)
        title = (f"Your archetypes (decks sharing more than {self.options.bundle:g}% of their "
                 "main deck count toward one):") if library else "Your archetypes:"
        recent = RecentDecks(self.options.recent_months, self.now)
        summary = SummaryReport(history, deck_stats, title, recent, left_out).text()
        try:
            match_count, game_count = Export(self.folder).write(history, deck_stats, summary,
                                                                library)
        except PermissionError as exc:
            self.say(f"Couldn't write {exc.filename}. Is it open in Excel? Close it and run again.")
            return 1
        if self.options.backup:
            copied = LogBackup(self.folder.raw_logs).save(found.logs.values())
            self.say(f"Backed up {plural(copied, 'new log file')} to "
                     f"{os.path.abspath(self.folder.raw_logs)}")

        self.say("")
        self.say(summary)
        self.say("")
        self.say(f"Wrote {plural(match_count, 'match')}, {plural(game_count, 'game')} and "
                 f"{plural(sum(s.known for s in deck_stats), 'deck')} "
                 f"to {os.path.abspath(self.options.out)}")
        logged = [r for r in history if r.added is None]  # the matches from logs
        if library:
            found_decks = sum(1 for r in logged if r.saved_deck)
            self.say(f"Found your deck in {found_decks} of {plural(len(logged), 'match')}. Your "
                     f"{plural(len(library.decks), 'saved deck')} count toward "
                     f"{plural(len(library.bundles), 'archetype')}.")
            imported = sum(1 for d in library.decks if d.is_imported)
            if imported:
                self.say(f"Counted {plural(imported, 'deck')} you imported among them "
                         f"({IMPORTED_DECKS.file_name}).")
            placed = sum(1 for d in library.decks if d.name in chosen.labels)
            if placed:
                self.say(f"Kept {plural(placed, 'deck')} in the archetype{'s' if placed > 1 else ''}"
                         f" you put {'it' if placed == 1 else 'them'} in "
                         f"({ARCHETYPE_DECKS.file_name}).")
        if classifier:
            self.report_archetypes(logged, library, classifier)
        renamed = sum(1 for s in deck_stats if s.default_name)  # of saved decks or not
        if renamed:
            self.say(f"Called {plural(renamed, 'archetype')} by the name you gave "
                     f"{'it' if renamed == 1 else 'them'} ({DECK_NAMES.file_name}).")
        archetypes_set = sum(1 for r in logged if r.opp_archetype_set)
        if archetypes_set:
            self.say(f"Counted the archetype you set yourself in "
                     f"{plural(archetypes_set, 'match')} ({MANUAL_ARCHETYPES.file_name}).")
        self.report_edits(history, added, left_out)
        if skipped:
            self.say(f"Skipped {plural(len(skipped), 'log')} (multiplayer, empty or unreadable). "
                     "--debug lists them.")
        if not_mine:
            self.say(f"Left out {plural(not_mine, 'match')} {hero} didn't play in "
                     "(games you watched, say).")
        if self.options.debug:
            for path, why in skipped:
                self.say(f"  skipped, {why}: {path}")
        return 0

    def find_logs(self):
        """The files in MTGO's folders (or the ones given), or None if no logs."""
        roots = self.options.logs_dir or self.finder.default_roots()
        found = self.finder.scan(roots)
        if not found.logs and not self.options.logs_dir and self.finder.broad_roots():
            self.say("Nothing in MTGO's usual folder; searching more widely (can take a minute)...")
            found = self.finder.scan(self.finder.broad_roots())
        if not found.logs:
            self.say("No Match_GameLog_*.dat files found.")
            self.say("Searched: " + (", ".join(roots) if roots else "(no MTGO folder found)"))
            self.say(r"On Windows they live under %LOCALAPPDATA%\Apps\2.0 (paste that into the")
            self.say("Explorer address bar). Point the script at another folder with --logs-dir.")
            return None
        return found

    def parse(self, found):
        """(matches, skipped): the logs read, oldest first, and (path, why) for the rest."""
        matches, skipped = [], []
        for log in found.logs_by_time():
            try:
                matches.append(self.parser.parse(log))
            except UnusableLog as exc:
                skipped.append((log.path, str(exc)))
            except Exception as exc:  # unreadable or half-written file
                skipped.append((log.path, f"couldn't read it ({exc.__class__.__name__})"))
        return matches, skipped

    def signatures(self):
        """The deck signature file's decks, or None (having said why) if it can't be read."""
        if not self.options.decks:
            return DeckSignatures()
        try:
            return DeckSignatures.read(self.options.decks)
        except (OSError, UnicodeDecodeError) as exc:
            self.say(f"Couldn't read the deck signature file {self.options.decks} ({exc}).")
            return None

    def manual_archetypes(self):
        """The opponents' archetypes you set in the window, by match id; none,
        having said why, if the file can't be read."""
        try:
            return ManualArchetypes.load(self.folder).names()
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            self.say(f"Couldn't read {self.folder.file(MANUAL_ARCHETYPES.file_name)} ({exc}), "
                     "so the archetypes you set yourself are left out this time.")
            return {}

    def deck_names(self):
        """The names you gave your decks in the window (a DeckNames); none,
        having said why, if the file can't be read."""
        try:
            return DeckNames.load(self.folder)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            self.say(f"Couldn't read {self.folder.file(DECK_NAMES.file_name)} ({exc}), so your "
                     "decks go by their saved decks' names this time.")
            return DeckNames(self.folder, read_only=True)

    def archetype_decks(self):
        """The decks you put in archetypes in the window (an ArchetypeDecks);
        none, having said why, if the file can't be read."""
        try:
            return ArchetypeDecks.load(self.folder)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            self.say(f"Couldn't read {self.folder.file(ARCHETYPE_DECKS.file_name)} ({exc}), so "
                     "your decks go with the decks they share cards with this time.")
            return ArchetypeDecks(self.folder, read_only=True)

    def imported_decks(self):
        """The deck lists you imported in the window (an ImportedDecks); none,
        having said why, if the file can't be read."""
        name = IMPORTED_DECKS.file_name
        try:
            imported = ImportedDecks.load(self.folder)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            self.say(f"Couldn't read {self.folder.file(name)} ({exc}), so the decks you "
                     "imported are left out this time.")
            return ImportedDecks(self.folder, read_only=True)
        if imported.unusable:
            self.say(f"Left out {plural(len(imported.unusable), 'row')} of {name} that can't "
                     "be a card of a deck (" + "; ".join(imported.problems()) + ").")
        return imported

    def match_edits(self):
        """(the AddedMatches, the ids of the matches you removed), or None,
        having said why, when either file can't be read: without it every
        figure would be off, so the export stops."""
        stores = []
        for store, name in ((AddedMatches, ADDED_MATCHES.file_name),
                            (RemovedMatches, REMOVED_MATCHES)):
            try:
                stores.append(store.load(self.folder))
            except (OSError, ValueError, csv.Error) as exc:
                self.say(f"Couldn't read {self.folder.file(name)} ({exc}). Fix the file, or move "
                         "it out of the results folder, and run again.")
                return None
        added, removed = stores
        return added, removed.ids()

    def report_edits(self, history, added, left_out):
        """Say what the changes you made yourself came to."""
        count = history.matches_added()
        if count:
            self.say(f"Counted {plural(count, 'match')} you added ({ADDED_MATCHES.file_name}).")
        if added.unusable:
            self.say(f"Left out {plural(len(added.unusable), 'row')} of "
                     f"{ADDED_MATCHES.file_name} that can't be a match:")
            for problem in added.problems():
                self.say(f"  {problem}")
        if left_out:
            self.say(f"Left out {plural(left_out, 'match')} you removed ({REMOVED_MATCHES}).")

    def classifier(self):
        """What names archetypes, or None when they're off or there's no data."""
        if not self.options.archetypes:
            return None
        if self.options.archetype_data:
            source = LocalArchetypeData(self.options.archetype_data)
        else:
            source = GitHubArchetypeData(self.folder.archetype_data, notify=self.say)
        try:
            catalog = source.catalog()
        except ArchetypeDataUnavailable as exc:
            self.say(f"Decks get no archetypes this time: there's no archetype data ({exc}).")
            return None
        if not catalog.format_names():
            self.say(f"Decks get no archetypes this time: {source.description} has no formats in it.")
            return None
        self.archetype_source = source
        return ArchetypeClassifier(catalog)

    def report_archetypes(self, records, library, classifier):
        """Say how many archetypes were named (in records, the matches from logs)."""
        named = sum(1 for d in library.decks if d.archetype)
        theirs = sum(1 for r in records if r.opp_archetype)
        decks = (f"{named} of your {plural(len(library.decks), 'saved deck')} and "
                 if library else "")
        self.say(f"Named the archetype of {decks}your opponent's deck in {theirs} of "
                 f"{plural(len(records), 'match')}, with the archetypes "
                 f"{self.archetype_source.description} defines.")
        if self.options.debug:
            for name, why in classifier.catalog.skipped:
                self.say(f"  archetype file left out, {why}: {name}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # don't crash on odd card names in old consoles
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    return ExportRun(Options.parse(argv)).run()
