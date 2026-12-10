"""Which decks count as played lately: those with a match in the last so many
calendar months. summary.txt and the window list only those; their matches
still count everywhere else."""

import calendar
import datetime as dt


def months_before(when, months):
    """The same day so many calendar months earlier, or that month's last day
    when it's shorter: three months before May 31 is Feb 28 (or 29)."""
    year, month = divmod(when.year * 12 + when.month - 1 - months, 12)
    month += 1
    return when.replace(year=year, month=month,
                        day=min(when.day, calendar.monthrange(year, month)[1]))


class RecentDecks:
    """The decks to list: the ones with a match in the last so many months,
    counted from midnight, or every deck when months is 0."""

    DEFAULT_MONTHS = 3

    def __init__(self, months=0, now=None):
        self.months = months
        today = (now or dt.datetime.now()).replace(hour=0, minute=0, second=0, microsecond=0)
        self.since = months_before(today, months) if months else None

    def __bool__(self):  # whether it leaves any deck out
        return self.since is not None

    def keeps(self, last_played):
        """Whether a deck last played then is listed."""
        return self.since is None or (last_played is not None and last_played >= self.since)

    def split(self, stats):
        """(listed, left out): the DeckStats played lately and the rest, each in
        the order given."""
        listed, left_out = [], []
        for s in stats:
            (listed if self.keeps(s.last_played) else left_out).append(s)
        return listed, left_out

    @property
    def label(self):
        """ "played in the last 3 months"."""
        return ("played in the last month" if self.months == 1 else
                f"played in the last {self.months} months")
