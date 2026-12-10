"""What every page has, whatever it shows."""

from PySide6.QtWidgets import QWidget

from ..wording import nice_date, plural

NO_RESULTS = "No results yet. Update results reads your MTGO logs."


class Page(QWidget):
    """A page of the window: its key and title, and the line under the title.

    Pages are views: they show what they're given and send signals for what
    they can't do themselves; the window decides what happens. (Qt widgets
    can't take an ABC's metaclass, so the methods to override say so.)"""

    key = ""
    title = ""
    shows_period = False  # whether the period menu applies to it
    shows_deck = False  # whether the deck menu does
    fixed_note = ""
    actions = None  # a widget of the page's buttons, for the header to show beside its title

    def note(self):
        """The line under the page's title."""
        return self.fixed_note

    def restyle(self):
        """Redo what the theme drew into it (icons, rich text) after a theme change."""


class DataPage(Page):
    """A page that shows a Scope: the matches of the period and deck picked."""

    shows_period = True
    shows_deck = True

    def __init__(self):
        super().__init__()
        self.scope = None

    def refresh(self, scope):
        """Show these matches."""
        raise NotImplementedError

    def note(self):
        """How many matches it shows, from when to when, and of which deck."""
        scope = self.scope
        if scope is None:
            return ""
        if not scope.results:
            return f"No results in {scope.results.folder} yet"
        deck = scope.deck if self.shows_deck else None
        matches = scope.matches if deck else scope.period_matches
        if not matches:
            with_deck = f" with {deck.name}" if deck else ""
            return f"No matches{with_deck} {scope.within}"
        text = self.span(matches)
        return f"{deck.name} · {text}" if deck else text

    @staticmethod
    def span(matches):
        """ "209 matches · Sep 13, 2026 – Dec 7, 2026"."""
        return (f"{plural(len(matches), 'match')} · {nice_date(matches.first)} – "
                f"{nice_date(matches.last)}")
