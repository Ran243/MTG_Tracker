r"""The app: the window and the scraper built into one file, MTG Match
Tracker.exe (packaging/build_app.py builds it), and what's different when
this runs as it.

The app has no Python or scripts beside it to run, so for Update results the
window starts the app itself with SCRAPER_FLAG first, and it runs as the
scraper (see update.AppScraper). And it keeps its settings and results in a
folder of its own, %LOCALAPPDATA%\MTG Match Tracker, rather than beside the
scripts (see settings.Workspace).

Nothing here needs Qt, so the app run as the scraper starts without it.
"""

import os
import sys

NAME = "MTG Match Tracker"  # the app's name: its .exe, its shortcuts and its folder
SCRAPER_FLAG = "--scraper"  # the app's first argument when it's to run as the scraper


def frozen():
    """Whether this is the app, rather than the scripts run by Python."""
    return bool(getattr(sys, "frozen", False))


def data_folder():
    """The app's own folder for its settings and results."""
    local = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData",
                                                           "Local")
    return os.path.join(local, NAME)


def run_scraper(argv):
    """Do what mtgo_scraper.py does with these arguments, printing UTF-8 a
    line at a time, the way the window reads it."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:  # none when started with nowhere to print
            stream.reconfigure(encoding="utf-8", line_buffering=True)
    from ..cli import main
    return main(argv)


def main(argv=None):
    """The app's start: the scraper, when the window started it so, or else
    the window."""
    argv = sys.argv if argv is None else argv
    if argv[1:2] == [SCRAPER_FLAG]:
        return run_scraper(argv[2:])
    from .app import main as window
    return window(argv)
