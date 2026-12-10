"""What MTG Match Tracker.exe runs: the window, or the scraper when the window
starts it to update your results (see mtgo_tracker/gui/bundle.py).
packaging/build_app.py builds it."""

import sys

from mtgo_tracker.gui.bundle import main

if __name__ == "__main__":
    sys.exit(main())
