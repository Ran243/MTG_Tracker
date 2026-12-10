"""How the window words numbers, records and dates."""

import html

from .. import text


def plural(n, word):
    """ "3 matches", with thousands separated: "1,204 games"."""
    return text.plural(n, word).replace(str(n), f"{n:,}", 1)


def tip_text(content):
    """A tooltip that shows text as it is: Qt would render a tooltip that looks
    like markup as markup."""
    return f"<qt>{html.escape(content).replace(chr(10), '<br>')}</qt>" if content else ""


def percent(value):
    """A share as "55.7%", or "–" for none."""
    return "–" if value is None else f"{100 * value:.1f}%"


def record_text(record):
    """A WinLoss as "34–27"."""
    return f"{record.wins}–{record.losses}"


def nice_date(when):
    return f"{when:%b} {when.day}, {when.year}" if when else ""


def range_text(first, last):
    """A range of days: "Nov 1 – Dec 9, 2026"; "Dec 20, 2025 – Jan 5, 2026"
    across years; one day alone, "Dec 9, 2026"."""
    if first == last:
        return nice_date(first)
    if first.year == last.year:
        return f"{first:%b} {first.day} – {nice_date(last)}"
    return f"{nice_date(first)} – {nice_date(last)}"


def long_date(when):
    return f"{when:%A}, {nice_date(when)} at {when:%H:%M}" if when else ""


def opponent_name(name):
    """An opponent's name, or "an unnamed opponent" for a match you added without it."""
    return name or "an unnamed opponent"


def their_deck_text(name):
    """ "Sam's deck", or "Their deck" when their name isn't known."""
    return f"{name}'s deck" if name else "Their deck"


def capital(content):
    return content[:1].upper() + content[1:]


def card_names(cards):
    return ", ".join(cards) or "None seen"
