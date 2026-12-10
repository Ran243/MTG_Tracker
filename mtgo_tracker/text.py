"""Wording shared by the command line and the window."""


def plural(n, word):
    """ "1 match", "3 matches", "2 games"."""
    return f"{n} {word}" + ("" if n == 1 else ("es" if word.endswith("ch") else "s"))


def parse_int(text):
    """The whole number in text (an XML attribute, a CSV cell), or None."""
    try:
        return int(text)
    except (TypeError, ValueError):
        return None
