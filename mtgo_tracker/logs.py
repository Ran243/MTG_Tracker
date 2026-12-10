"""One MTGO match log (Match_GameLog_*.dat) and the text in it.

A log is binary, but every entry holds plain text like "Alice casts
@[Lightning Bolt@:12345,678:@] targeting Bob." The phrases the parser looks
for are the ones MTGO writes (they match what the open-source MTGO-Tracker
project parsed).
"""

import datetime as dt
import os
import re

CARD_RE = re.compile(r"@\[([^@]+?)(?:@:(\d*)[^@]*)?@\]")  # name, then the printing's texture id
JUNK_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f�]+")
TURN_RE = re.compile(r"Turn (\d+):")
MATCH_SCORE_RE = re.compile(r".+? (?:leads|wins) the match \d+-\d+")


class LogFile:
    """A Match_GameLog file: where it is, when MTGO saved it, and its entries.

    There are two ways to read the entries. entries() splits the text on the
    "@P" that starts each one, which copes with any layout but leaves stray
    bytes on the end of an entry; the parser only trusts text right after a
    player's name, so that's fine for counting. readable_lines() reads the
    exact layout instead, for showing a log to a person.
    """

    FILE_RE = re.compile(r"(?i)^match_gamelog_|\.dat$")

    def __init__(self, path, size=0, modified=0.0):
        self.path = path
        self.size = size  # bytes
        self.modified = modified  # seconds since the epoch, as os.stat gives it

    def __repr__(self):
        return f"LogFile({self.path!r})"

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def match_id(self):
        return self.FILE_RE.sub("", self.name)

    @property
    def played_at(self):
        """When the match was played: when MTGO last wrote its log, local time."""
        return dt.datetime.fromtimestamp(self.modified)

    def read_bytes(self):
        with open(self.path, "rb") as fh:
            return fh.read()

    def entries(self):
        """The text of each entry, split on the "@P" that starts it."""
        raw = self.read_bytes()
        if b"@P" not in raw and b"@\x00P\x00" in raw:  # just in case it's ever UTF-16
            text = raw.decode("utf-16-le", errors="replace")
        else:
            text = raw.decode("utf-8", errors="replace")
        entries = []
        for chunk in text.split("@P")[1:]:  # everything before the first @P is header
            chunk = JUNK_RE.sub(" ", chunk).strip()
            if chunk:
                entries.append(chunk)
        return entries

    def messages(self):
        """The entries exactly as MTGO wrote them, or None if the file isn't laid
        out as expected. Unlike entries(), this finds entries that don't start
        with "@P", such as "Match Tied 1-1"."""
        return RecordReader(self.read_bytes()).texts()

    def readable_lines(self):
        """The log as lines of readable text: what --dump prints and the window shows."""
        exact = self.messages()
        entries = self.entries() if exact is None else exact
        names = sorted({e.split(" joined the game")[0].strip() for e in entries
                        if " joined the game" in e}, key=len, reverse=True)
        return [self.tidy(entry, names, trim=exact is None) for entry in entries]

    @staticmethod
    def tidy(entry, names=(), trim=True):
        """One entry made readable: card names in [brackets], no markup. trim
        cuts the stray bytes that entries() leaves after the sentence."""
        text = CARD_RE.sub(lambda m: "[" + m.group(1) + "]", entry).replace("@i", "")
        turn = TURN_RE.match(text)
        if turn:  # "Turn 3: Alice" has no full stop, so cut it after the name
            tail = text[turn.end():].lstrip()
            name = next((n for n in names if tail.startswith(n)), None)
            if name:
                return f"Turn {turn.group(1)}: {name}"
        if not trim:
            return text
        score = MATCH_SCORE_RE.match(text)
        if score:  # nor has "Alice leads the match 1-0"
            return score.group(0)
        end = max(text.rfind("."), text.rfind("]"), text.rfind(")"))
        if end != -1 and len(text) - end <= 12:  # trim stray bytes after the sentence
            text = text[:end + 1]
        return text


class RecordReader:
    """MTGO's own layout of a log: a header, then entries that are each an
    8-byte timestamp, a zero byte, a 7-bit-encoded length (as .NET writes it)
    and that many bytes of UTF-8 text. The file ends right after the last one."""

    def __init__(self, raw):
        self.raw = raw

    def texts(self):
        """Each entry's text, or None when the bytes don't follow the layout."""
        raw = self.raw
        pos = raw.find(b"@P")
        width = 2 if pos >= 2 and raw[pos - 2] >= 0x80 else 1  # the first entry's length
        if pos < width + 9 or raw[pos - width - 1] != 0:
            return None
        size, _ = self.length_at(pos - width)
        texts = []
        while size is not None and pos + size <= len(raw):
            text = raw[pos:pos + size].decode("utf-8", errors="replace")
            while text.startswith("@P"):
                text = text[2:]
            text = JUNK_RE.sub(" ", text).strip()
            if text:
                texts.append(text)
            pos += size
            if pos == len(raw):
                return texts
            if pos + 10 > len(raw) or raw[pos + 8] != 0:
                return None
            size, pos = self.length_at(pos + 9)
        return None

    def length_at(self, pos):
        """The 7-bit-encoded length at pos: (length, where it ends), or (None, ...)
        if the bytes run out first."""
        raw = self.raw
        size = shift = 0
        while pos < len(raw) and shift < 35:
            byte = raw[pos]
            pos += 1
            size |= (byte & 0x7F) << shift
            shift += 7
            if byte < 0x80:
                return size, pos
        return None, pos
