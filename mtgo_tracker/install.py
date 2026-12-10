r"""Where MTGO keeps its files: the match logs, your saved decks and its card
database, all inside its install folder (%LOCALAPPDATA%\Apps\2.0 on Windows)."""

import glob
import os

from .logs import LogFile


class FoundFiles:
    """What a search of some folders turned up.

    MTGO updates can leave copies of the same file in several version folders.
    For a log it keeps the biggest copy and the earliest time (the match was
    played when the first copy was written); for a saved deck, the newest copy.
    """

    CARD_DB_MARKER = "CARDNAME_STRING.xml"  # a file only MTGO's card database folder has

    def __init__(self):
        self.logs = {}  # file name, lower case -> LogFile
        self.decks = {}  # file name, lower case -> (path, modified)
        self.card_dbs = []  # folders holding MTGO's card database

    def add_log(self, key, path, size, modified):
        prev = self.logs.get(key)
        if prev is None:
            self.logs[key] = LogFile(path, size, modified)
        else:
            best = path if size > prev.size else prev.path
            self.logs[key] = LogFile(best, max(size, prev.size), min(modified, prev.modified))

    def add_deck(self, key, path, modified):
        if key not in self.decks or modified > self.decks[key][1]:
            self.decks[key] = (path, modified)

    def add_decks_from(self, other):
        """Take another search's saved decks and card databases too."""
        for key, (path, modified) in other.decks.items():
            self.add_deck(key, path, modified)
        self.card_dbs += other.card_dbs

    def logs_by_time(self):
        return sorted(self.logs.values(), key=lambda log: log.modified)

    def deck_paths(self):
        return sorted(path for path, _ in self.decks.values())

    def newest_card_db(self):
        """The card database folder MTGO wrote last, or None."""
        if not self.card_dbs:
            return None
        return max(self.card_dbs, key=lambda folder: os.path.getmtime(
            os.path.join(folder, self.CARD_DB_MARKER)))


class FileFinder:
    """Searches folders for MTGO's files."""

    WINE_PATTERNS = (  # Wine / Lutris / CrossOver installs on Linux and Mac
        ".wine/drive_c/users/*/AppData/Local/Apps/2.0",
        ".wine/drive_c/users/*/Local Settings/Application Data/Apps/2.0",
        "Games/*/drive_c/users/*/AppData/Local/Apps/2.0",
        "Library/Application Support/CrossOver/Bottles/*/drive_c/users/*/AppData/Local/Apps/2.0",
        "Library/Application Support/CrossOver/Bottles/*/drive_c/users/*/"
        "Local Settings/Application Data/Apps/2.0",
    )

    @classmethod
    def default_roots(cls):
        """MTGO's install folders on this computer."""
        roots = []
        local = os.environ.get("LOCALAPPDATA")
        if local:
            roots.append(os.path.join(local, "Apps", "2.0"))
        home = os.path.expanduser("~")
        for pattern in cls.WINE_PATTERNS:
            roots.extend(glob.glob(os.path.join(home, pattern)))
        return [r for r in roots if os.path.isdir(r)]

    @staticmethod
    def broad_roots():
        """Wider places to look, in case MTGO's folder ever moves."""
        roots = [os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA"),
                 os.path.join(os.path.expanduser("~"), "Documents")]
        return [r for r in roots if r and os.path.isdir(r)]

    @staticmethod
    def is_log(low_name):
        return low_name.startswith("match_gamelog_") and low_name.endswith(".dat")

    @staticmethod
    def is_saved_deck(low_name):
        return low_name.startswith("grouping ") and low_name.endswith(".xml")

    def scan(self, roots):
        found = FoundFiles()
        for root in roots:
            for dirpath, _dirs, files in os.walk(root):
                if FoundFiles.CARD_DB_MARKER in files:
                    found.card_dbs.append(dirpath)
                for name in files:
                    low = name.lower()
                    is_log, is_deck = self.is_log(low), self.is_saved_deck(low)
                    if not (is_log or is_deck):
                        continue
                    path = os.path.join(dirpath, name)
                    try:
                        st = os.stat(path)
                    except OSError:
                        continue
                    if is_deck:
                        found.add_deck(low, path, st.st_mtime)
                    else:
                        found.add_log(low, path, st.st_size, st.st_mtime)
        return found
