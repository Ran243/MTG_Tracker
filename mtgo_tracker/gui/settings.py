"""Where things are, and what the window remembers between runs.

Workspace is the folder mtgo_scraper.py and mtgo_gui.py are in (for the app,
a folder of its own: see bundle), and the paths worked out from it. Settings
holds the choices made in the window and saves them as JSON
(mtgo_gui_settings.json, in that folder) a moment after the last change.
"""

import json
import os

from PySide6.QtCore import QObject, QTimer, Signal

from ..recency import RecentDecks
from . import bundle
from .data import Scope

PROJECT_FOLDER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Workspace:
    """The folder the window keeps its settings and results in, the scripts'
    (for the app, its own: see bundle), and the paths worked out from it: the
    scraper the window runs, the settings file and the default results
    folder. Paths typed into Settings are relative to it."""

    SCRAPER = "mtgo_scraper.py"
    SETTINGS = "mtgo_gui_settings.json"
    RESULTS = "mtgo_export"

    def __init__(self, folder=None, settings_file=None):
        folder = folder or (bundle.data_folder() if bundle.frozen() else PROJECT_FOLDER)
        self.folder = folder
        self.scraper = os.path.join(folder, self.SCRAPER)
        self.settings_file = settings_file or os.path.join(folder, self.SETTINGS)
        self.default_out = os.path.join(folder, self.RESULTS)

    def __repr__(self):
        return f"Workspace({self.folder!r})"

    def resolve(self, typed):
        """A path typed or pasted into a field ("Copy as path" adds quotes),
        made absolute; "" for none."""
        typed = (typed or "").strip().strip('"').strip()
        if not typed:
            return ""
        return os.path.normpath(os.path.join(self.folder, os.path.expanduser(typed)))

    def results_folder(self, typed):
        return self.resolve(typed) or self.default_out


class Settings(QObject):
    """The window's settings: the scraper's options, the theme, and the page,
    period and size it last had. A value of the wrong type in the file is
    ignored. changed sends the key of each setting that changes."""

    changed = Signal(str)
    SAVE_DELAY_MS = 500  # dragging a slider changes a setting at every step
    # the periods "period" stood for, by its place in the period menu, before
    # Last 60 days joined it; their days are kept now instead
    OLD_PERIODS = (0, 7, 30, 90, 365)

    def __init__(self, path, defaults, saved=None, parent=None):
        super().__init__(parent)
        self.path = path
        self.defaults = dict(defaults)
        self.values = dict(defaults)
        for key, value in self.upgraded(saved or {}).items():
            if key in self.values and type(value) is type(self.values[key]):
                self.values[key] = value
        self.check()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(self.SAVE_DELAY_MS)
        self.timer.timeout.connect(self.save)

    MAX_RECENT_MONTHS = 12

    @staticmethod
    def defaults_for(workspace):
        """The settings until they're changed. period_days is how many days
        back the pages look (0 for all time), or Scope.CUSTOM for the range of
        days in period_range ("2026-11-01/2026-12-09"; kept as the range picked
        last while another period is); deck is the name of the deck the
        pages show ("" for every deck); venue is where the matches they count
        were played ("online", "paper", or "" for both); recent_months hides
        decks not played for that long (0 hides none); faced_nonlands leaves
        the lands out of the opponents' cards the overview and the deck stats
        list; deck_stats_view is the deck stats' view ("stats" or "list")."""
        return {"user": "", "since_on": False, "since": "", "bundle": 90, "decks": "",
                "logs_dir": "", "out": workspace.default_out, "backup": False,
                "archetypes": True, "theme": "system", "period_days": 0, "period_range": "",
                "deck": "", "venue": "",
                "recent_months": RecentDecks.DEFAULT_MONTHS, "page": "overview", "geometry": "",
                "deck_view": "pictures", "faced_nonlands": False, "deck_stats_view": "stats"}

    @classmethod
    def load(cls, workspace, parent=None):
        """The settings saved in the workspace, or the defaults."""
        try:
            with open(workspace.settings_file, encoding="utf-8") as fh:
                saved = json.load(fh)
        except (OSError, ValueError):
            saved = {}
        return cls(workspace.settings_file, cls.defaults_for(workspace),
                   saved if isinstance(saved, dict) else {}, parent)

    @classmethod
    def upgraded(cls, saved):
        """Settings saved by an older version, as this one keeps them: the
        period it kept by its place in the menu has its days."""
        saved = dict(saved)
        old = saved.pop("period", None)
        if "period_days" not in saved and type(old) is int and 0 <= old < len(cls.OLD_PERIODS):
            saved["period_days"] = cls.OLD_PERIODS[old]
        return saved

    def check(self):
        """Put back the defaults of values out of range."""
        if not 0 <= self.values["bundle"] <= 100:
            self.values["bundle"] = self.defaults["bundle"]
        if Scope.parse_span(self.values["period_range"]) is None:
            self.values["period_range"] = ""
        if self.values["period_days"] not in Scope.period_days() and not (
                self.values["period_days"] == Scope.CUSTOM and self.values["period_range"]):
            self.values["period_days"] = 0
        if self.values["venue"] not in [venue for _, venue in Scope.VENUES]:
            self.values["venue"] = ""
        if not 0 <= self.values["recent_months"] <= self.MAX_RECENT_MONTHS:
            self.values["recent_months"] = self.defaults["recent_months"]
        if self.values["deck_view"] not in ("pictures", "list"):
            self.values["deck_view"] = self.defaults["deck_view"]
        if self.values["deck_stats_view"] not in ("stats", "list"):
            self.values["deck_stats_view"] = self.defaults["deck_stats_view"]

    def __getitem__(self, key):
        return self.values[key]

    def period_span(self):
        """The first and last day (dt.date) of the range of days picked last,
        or None if none was."""
        return Scope.parse_span(self.values["period_range"])

    def set_period(self, days, span=None):
        """Have the pages look so many days back (0 for all time), or at a
        range of days (days Scope.CUSTOM; span, its first and last day): one
        change, said once, as period_days."""
        text = Scope.span_setting(*span) if span else self.values["period_range"]
        if days == Scope.CUSTOM and not text:
            return
        if (self.values["period_days"], self.values["period_range"]) == (days, text):
            return
        self.values["period_days"], self.values["period_range"] = days, text
        self.timer.start()
        self.changed.emit("period_days")

    def set(self, key, value):
        if self.values[key] == value:
            return
        self.values[key] = value
        self.timer.start()
        self.changed.emit(key)

    def save(self):
        """Write the settings now (a later change saves again)."""
        self.timer.stop()
        if self.values == self.defaults and not os.path.exists(self.path):
            return
        try:
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self.values, fh, indent=2)
        except OSError:
            pass  # remembering settings is only a convenience
