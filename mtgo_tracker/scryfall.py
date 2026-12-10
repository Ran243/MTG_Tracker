"""Card printings and pictures from Scryfall (scryfall.com), for the window's
decklist: every printing of a card, newest first, the one shown unless you
pick another (the newest), and each printing's pictures.

Only card names go to Scryfall (or, for a card newer than MTGO's card
database, its MTGO catalog id): nothing about you, your decks or your matches.
Its API is asked the way it asks to be: a tenth of a second at least between
requests, saying what's asking. What comes back is kept in the results folder,
under scryfall/: a card's printings for a week, its pictures for good, so a
deck you've looked at shows without the network after that.

The printing you pick of a card is kept in card_printings.json, next to the
results; a card that isn't in it shows its newest printing.
"""

import abc
import datetime as dt
import hashlib
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request


class ScryfallUnavailable(Exception):
    """Scryfall couldn't be asked, or didn't give an answer. The message says why."""


# --- What Scryfall has --------------------------------------------------------------

class Printing:
    """One printing of a card, as Scryfall describes it (the parts kept of it)."""

    SIZES = ("small", "normal")  # the pictures used: 146 and 488 pixels wide
    RATIO = 680 / 488  # a card picture's height to its width
    VARIANT_FRAMES = ("showcase", "extendedart", "etched", "inverted")

    def __init__(self, data):
        self.data = data

    def __repr__(self):
        return f"Printing({self.set_code} {self.number})"

    def __eq__(self, other):
        return isinstance(other, Printing) and other.id == self.id

    def __hash__(self):
        return hash(self.id)

    @classmethod
    def from_card(cls, card):
        """A printing from one of Scryfall's card objects."""
        faces = card.get("card_faces") or []
        front = faces[0] if faces else card
        if card.get("image_uris"):  # one picture, even for a split or adventure card
            pictures = [(card["image_uris"], {})]
        else:  # a picture per face, for a two-faced card, with the face's name and type
            pictures = [(face["image_uris"], face) for face in faces if face.get("image_uris")]
        return cls({
            "id": str(card.get("id", "")), "name": card.get("name", ""),
            "set": card.get("set", ""), "set_name": card.get("set_name", ""),
            "number": card.get("collector_number", ""), "released": card.get("released_at", ""),
            "games": list(card.get("games") or []), "promo": bool(card.get("promo")),
            "border": card.get("border_color", ""), "full_art": bool(card.get("full_art")),
            "frame_effects": list(card.get("frame_effects") or []),
            "finishes": list(card.get("finishes") or []),
            "image_status": card.get("image_status", ""),
            "artist": card.get("artist") or front.get("artist", ""),
            "type_line": front.get("type_line") or card.get("type_line", ""),
            "faces": [dict({size: urls.get(size, "") for size in cls.SIZES},
                           **({"name": face.get("name", ""), "type_line": face.get("type_line", "")}
                              if face else {})) for urls, face in pictures],
            "uri": card.get("scryfall_uri", ""),
        })

    @property
    def id(self):
        return self.data.get("id", "")

    @property
    def name(self):
        return self.data.get("name", "")

    @property
    def set_code(self):
        return self.data.get("set", "").upper()

    @property
    def set_name(self):
        return self.data.get("set_name", "")

    @property
    def number(self):
        return self.data.get("number", "")

    @property
    def released(self):
        """Its release date, or None if Scryfall doesn't say."""
        try:
            return dt.date.fromisoformat(self.data.get("released", ""))
        except (TypeError, ValueError):
            return None

    @property
    def games(self):
        """Where it's played: "paper", "mtgo", "arena"."""
        return self.data.get("games") or []

    @property
    def artist(self):
        return self.data.get("artist", "")

    @property
    def finishes(self):
        """How it was made: "nonfoil", "foil", "etched" (an etched foil); None
        when what was kept of it is from before finishes were."""
        found = self.data.get("finishes")
        return list(found) if isinstance(found, list) else None

    @property
    def foil(self):
        """Whether it comes in foil (an etched foil too)."""
        return bool(set(self.finishes or ()) & {"foil", "etched"})

    @property
    def foil_only(self):
        """Whether it comes only in foil (or etched foil), never without."""
        finishes = self.finishes or []
        return self.foil and "nonfoil" not in finishes

    def finish_text(self):
        """Its finishes in words: "Foil and nonfoil", "Foil only", "Foil,
        etched foil and nonfoil", "Nonfoil only"; "" when not known."""
        finishes = self.finishes or []
        words = [word for finish, word in (("foil", "foil"), ("etched", "etched foil"),
                                           ("nonfoil", "nonfoil")) if finish in finishes]
        if not words:
            return ""
        text = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
        if len(words) == 1:
            text += " only"
        return text[:1].upper() + text[1:]

    @property
    def type_line(self):
        return self.data.get("type_line", "")

    @property
    def uri(self):
        """Its page on scryfall.com."""
        return self.data.get("uri", "")

    @property
    def faces(self):
        """How many pictures it has: two for a two-faced card, else one (none
        if Scryfall has no picture of it)."""
        return len(self.data.get("faces") or [])

    def face_name(self, face=0):
        """The name on one face (a two-faced card's back has its own)."""
        faces = self.data.get("faces") or []
        found = faces[face].get("name", "") if 0 <= face < len(faces) else ""
        return found or self.name

    def face_type(self, face=0):
        faces = self.data.get("faces") or []
        found = faces[face].get("type_line", "") if 0 <= face < len(faces) else ""
        return found or self.type_line

    def picture_url(self, face=0, size="normal"):
        faces = self.data.get("faces") or []
        return faces[face].get(size, "") if 0 <= face < len(faces) else ""

    @property
    def has_picture(self):
        """Whether it has a real picture (not a placeholder for a card not out yet)."""
        return bool(self.faces) and self.data.get("image_status") not in ("missing", "placeholder")

    @property
    def plain(self):
        """Whether it looks like the usual printing: no promo stamp, no borderless,
        full-art or showcase frame."""
        return not (self.data.get("promo") or self.data.get("full_art")
                    or self.data.get("border") == "borderless"
                    or set(self.data.get("frame_effects") or []) & set(self.VARIANT_FRAMES))

    def number_key(self):
        """Its collector number for sorting: 83 before 114, "115p" after 115."""
        digits = re.search(r"\d+", self.number)
        return (int(digits.group()) if digits else 1 << 30, self.number)

    def tags(self):
        """What's special about it, in words: "Borderless", "Showcase", "Promo",
        "Not on MTGO"..."""
        effects = self.data.get("frame_effects") or []
        found = []
        if self.data.get("border") == "borderless":
            found.append("Borderless")
        for effect, word in (("showcase", "Showcase"), ("extendedart", "Extended art"),
                             ("etched", "Etched")):
            if effect in effects:
                found.append(word)
        if self.data.get("full_art") and "Borderless" not in found:
            found.append("Full art")
        if self.data.get("promo"):
            found.append("Promo")
        games = self.games
        if games == ["mtgo"]:
            found.append("MTGO only")
        elif games == ["arena"]:
            found.append("Arena only")
        elif games and "mtgo" not in games:
            found.append("Not on MTGO")
        return found


class CardPrintings:
    """Every printing of a card Scryfall has, in English, newest first: the
    first page of them (175), or every page once complete. Empty when Scryfall
    doesn't know the card."""

    def __init__(self, name, printings=(), fetched=None, complete=True, total=None):
        self.name = name  # as MTGO names it (the front face, for a two-faced card)
        self.printings = list(printings)
        self.fetched = fetched  # when, a datetime
        self.complete = complete
        self.total = len(self.printings) if total is None else total

    def __repr__(self):
        return f"CardPrintings({self.name!r}, {len(self.printings)} of {self.total})"

    def __len__(self):
        return len(self.printings)

    def __iter__(self):
        return iter(self.printings)

    def get(self, printing_id):
        return next((p for p in self.printings if p.id == printing_id), None)

    @property
    def type_line(self):
        return self.printings[0].type_line if self.printings else ""

    @property
    def has_finishes(self):
        """Whether each printing says how it was made (those kept from before
        finishes were don't)."""
        return all(p.finishes is not None for p in self.printings)

    def newest(self, today=None):
        """The printing shown unless you pick another: the latest one out (in
        paper or on MTGO, with a picture) and, of those out the same day, the
        plainest (no promo stamp or special frame), then the lowest numbered.
        None when there are none."""
        today = today or dt.date.today()

        def out(p):
            return ((p.released is None or p.released <= today) and p.has_picture
                    and ("paper" in p.games or "mtgo" in p.games))

        pool = ([p for p in self.printings if out(p)] or [p for p in self.printings if p.faces]
                or self.printings)
        if not pool:
            return None
        latest = max(p.released or dt.date.min for p in pool)
        return min((p for p in pool if (p.released or dt.date.min) == latest),
                   key=lambda p: (not p.plain, p.number_key()))

    def data(self):
        return {"name": self.name, "fetched": self.fetched.isoformat(timespec="seconds")
                if self.fetched else "", "complete": self.complete, "total": self.total,
                "printings": [p.data for p in self.printings]}

    @classmethod
    def of_data(cls, data):
        """Raises ValueError when data isn't what data() gives."""
        if not isinstance(data, dict) or not isinstance(data.get("printings"), list):
            raise ValueError("not a card's printings")
        try:
            fetched = dt.datetime.fromisoformat(data.get("fetched") or "")
        except ValueError:
            fetched = None
        return cls(str(data.get("name", "")),
                   [Printing(p) for p in data["printings"] if isinstance(p, dict)],
                   fetched, bool(data.get("complete")), data.get("total"))


# --- Where it comes from --------------------------------------------------------------

class CardSource(abc.ABC):
    """Where cards' printings and pictures come from."""

    @abc.abstractmethod
    def printings(self, name, all_pages=False):
        """A card's CardPrintings: the first page of them, or every page.
        Empty when there's no such card. Raises ScryfallUnavailable."""

    @abc.abstractmethod
    def picture(self, url):
        """A picture's bytes (a JPEG). Raises ScryfallUnavailable."""


class ScryfallApi(CardSource):
    """Scryfall's API, asked politely: at least INTERVAL seconds between
    requests (it asks for 50 to 100 ms), one at a time, with a User-Agent
    and an Accept header (it refuses requests without them)."""

    API = "https://api.scryfall.com"
    PICTURE_HOSTS = (".scryfall.io", ".scryfall.com")
    USER_AGENT = "mtgo-match-history/2.0"
    INTERVAL = 0.1
    MAX_PAGES = 12  # of 175 printings each: more than any card has
    MAX_BYTES = 16 * 1024 * 1024
    CATALOG_ID = re.compile(r"#(\d+)$")  # a card newer than MTGO's card database: "#12345"

    def __init__(self, opener=urllib.request.urlopen, timeout=10, interval=INTERVAL,
                 clock=time.perf_counter, sleep=time.sleep, now=dt.datetime.now):
        self.opener = opener  # what makes requests; a test can pass its own
        # perf_counter: time.monotonic moves in steps of about 16 ms on Windows,
        # which would cut the wait between requests short
        self.timeout = timeout
        self.interval = interval
        self.clock, self.sleep, self.now = clock, sleep, now
        self.last = None  # when the API was last asked, by clock

    def printings(self, name, all_pages=False):
        catalog = self.CATALOG_ID.match(name)
        if catalog is None and '"' not in name:
            found = self.search(f'!"{name}"', all_pages)  # its name, or a face's
            if found is not None:
                return self.make(name, *found)
        if catalog is not None:
            card = self.get_json(f"{self.API}/cards/mtgo/{catalog.group(1)}")
        else:  # a name its search syntax can't hold, or one it doesn't match exactly
            card = self.get_json(f"{self.API}/cards/named?" + urllib.parse.urlencode(
                {"fuzzy": name}))
        if not card or not card.get("oracle_id"):
            return CardPrintings(name, [], self.now(), True, 0)  # Scryfall doesn't know it
        found = self.search(f"oracleid:{card['oracle_id']}", all_pages)
        return self.make(name, *(found or ([card], 1, True)))

    def make(self, name, cards, total, complete):
        return CardPrintings(name, [Printing.from_card(card) for card in cards
                                    if isinstance(card, dict) and card.get("id")],
                             self.now(), complete, total)

    def search(self, query, all_pages):
        """(cards, how many there are, whether that's all of them) for a search,
        newest first; None when nothing matches."""
        url = f"{self.API}/cards/search?" + urllib.parse.urlencode(
            {"q": query, "unique": "prints", "order": "released", "dir": "desc"})
        cards, total = [], 0
        for _ in range(self.MAX_PAGES):
            page = self.get_json(url)
            if page is None:
                return (cards, total, False) if cards else None
            cards += page.get("data") or []
            total = page.get("total_cards") or len(cards)
            url = page.get("next_page") or ""
            if not page.get("has_more") or not url.startswith(self.API + "/"):
                return cards, total, True
            if not all_pages:
                break
        return cards, total, False

    def get_json(self, url):
        """The JSON Scryfall answers with; None for "not found". Waits a while
        and asks again when it says it's being asked too often. Raises
        ScryfallUnavailable."""
        for attempt in range(3):
            self.wait_turn()
            try:
                body = self.fetch(url, "application/json")
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None
                if exc.code == 429 and attempt < 2:  # too many requests: slow down
                    self.sleep(1.0 + attempt)
                    continue
                raise ScryfallUnavailable(f"Scryfall answered {exc.code} {exc.reason}") from exc
            try:
                return json.loads(body.decode("utf-8"))
            except ValueError as exc:
                raise ScryfallUnavailable("Scryfall's answer couldn't be read") from exc
        raise ScryfallUnavailable("Scryfall is busy")

    def picture(self, url):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(self.PICTURE_HOSTS):
            raise ScryfallUnavailable(f"{url} isn't one of Scryfall's pictures")
        try:
            data = self.fetch(url, "image/jpeg,image/*;q=0.8")
        except urllib.error.HTTPError as exc:
            raise ScryfallUnavailable(f"Scryfall answered {exc.code} {exc.reason}") from exc
        if not data.startswith(b"\xff\xd8"):
            raise ScryfallUnavailable("the picture Scryfall sent isn't a JPEG")
        return data

    def fetch(self, url, accept):
        """A response's bytes. Raises urllib.error.HTTPError for an error
        status, and ScryfallUnavailable when there's no answer."""
        request = urllib.request.Request(url, headers={"User-Agent": self.USER_AGENT,
                                                       "Accept": accept})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                data = response.read(self.MAX_BYTES + 1)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
            reason = getattr(exc, "reason", None) or exc
            raise ScryfallUnavailable(f"couldn't reach Scryfall ({reason})") from exc
        if len(data) > self.MAX_BYTES:
            raise ScryfallUnavailable("Scryfall sent far more than expected")
        return data

    def wait_turn(self):
        """Wait until INTERVAL has passed since the last request."""
        if self.last is not None:
            wait = self.interval - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)
        self.last = self.clock()


class ScryfallCards:
    """Cards' printings and pictures, kept in a folder: a card's printings are
    fetched again once they're MAX_AGE old (or when every page is wanted and
    only the first was fetched), its pictures never. When the source can't be
    reached, the printings kept do, however old."""

    MAX_AGE = dt.timedelta(days=7)

    def __init__(self, folder, source=None, max_age=MAX_AGE, now=dt.datetime.now):
        self.folder = folder
        self.source = source if source is not None else ScryfallApi()
        self.max_age = max_age
        self.now = now

    def printings(self, name, all_pages=False):
        """A card's CardPrintings. Raises ScryfallUnavailable when it has to ask
        and can't, and none are kept."""
        kept = self.kept(name)
        if kept is not None and self.fresh(kept) and (kept.complete or not all_pages):
            return kept
        try:
            found = self.source.printings(name, all_pages)
        except ScryfallUnavailable:
            if kept is not None:
                return kept
            raise
        self.keep(found)
        return found

    def kept(self, name):
        """The card's printings as kept, or None (none kept, or the file is broken)."""
        try:
            with open(self.printings_path(name), encoding="utf-8") as fh:
                found = CardPrintings.of_data(json.load(fh))
        except (OSError, ValueError):
            return None
        return found if found.name == name else None

    def keep(self, printings):
        try:
            self.write(self.printings_path(printings.name), json.dumps(
                printings.data(), ensure_ascii=False).encode("utf-8"))
        except OSError:
            pass  # keeping them only saves asking again

    def fresh(self, printings):
        """Whether printings kept need no asking again: they're recent, and
        from since finishes were kept."""
        return (printings.fetched is not None and self.now() - printings.fetched < self.max_age
                and printings.has_finishes)

    def printings_path(self, name):
        key = hashlib.sha1(name.casefold().encode("utf-8")).hexdigest()[:20]
        return os.path.join(self.folder, "printings", key + ".json")

    def picture_path(self, printing, face=0, size="normal"):
        """Where a picture of a printing is kept (whether it's there yet or not)."""
        safe = re.sub(r"[^0-9A-Za-z-]", "", printing.id)[:40] or "unknown"
        return os.path.join(self.folder, "pictures", size, f"{safe}-{face}.jpg")

    def picture(self, printing, face=0, size="normal"):
        """The path of a picture of a printing, downloaded first if it isn't kept.
        Raises ScryfallUnavailable."""
        path = self.picture_path(printing, face, size)
        if os.path.isfile(path):
            return path
        url = printing.picture_url(face, size)
        if not url:
            raise ScryfallUnavailable("Scryfall has no picture of it")
        data = self.source.picture(url)
        try:
            self.write(path, data)
        except OSError as exc:
            raise ScryfallUnavailable(f"couldn't keep the picture in {self.folder} ({exc})") from exc
        return path

    @staticmethod
    def write(path, data):
        """Write a file by way of a new one, so a crash can't leave half of it."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        part = f"{path}.{os.getpid()}.part"
        try:
            with open(part, "wb") as fh:
                fh.write(data)
            os.replace(part, path)
        finally:
            if os.path.exists(part):
                os.remove(part)


# --- What you picked -----------------------------------------------------------------

class ChosenPrintings:
    """The printing you picked of each card, kept in card_printings.json in the
    results folder, with what Scryfall said of it (so it shows without asking
    again), and the cards you show in foil. A card not in it shows its newest
    printing. A file that couldn't be read is never saved over (read_only)."""

    FILE = "card_printings.json"
    ABOUT = ("The printing of each card you picked in the window's decklist, as Scryfall "
             "describes it, and the cards shown in foil. A card that isn't here shows its "
             "newest printing.")

    def __init__(self, folder, picked=None, read_only=False, foils=()):
        self.folder = folder  # a ResultsFolder
        self.picked = dict(picked or {})  # card name -> (Printing, when picked)
        self.foils = set(foils)  # the names of the cards shown in foil (when their printing is)
        self.read_only = read_only

    @classmethod
    def load(cls, folder):
        """The picks in a results folder (none if there's no file). Raises
        OSError or ValueError when the file can't be read."""
        try:
            with open(folder.file(cls.FILE), encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            return cls(folder)
        printings = data.get("printings") if isinstance(data, dict) else None
        if not isinstance(printings, dict):
            raise ValueError("it has no printings in it")
        picked = {}
        for name, entry in printings.items():
            if isinstance(entry, dict) and isinstance(entry.get("printing"), dict):
                printing = Printing(entry["printing"])
                if printing.id:
                    picked[name] = (printing, str(entry.get("picked_on", "")))
        foils = data.get("foil")
        return cls(folder, picked, foils=[name for name in foils if isinstance(name, str)]
                   if isinstance(foils, list) else ())

    @property
    def path(self):
        return self.folder.file(self.FILE)

    def __len__(self):
        return len(self.picked)

    def get(self, name):
        """The printing picked of a card, or None."""
        entry = self.picked.get(name)
        return entry[0] if entry else None

    def is_foil(self, name):
        """Whether you show a card in foil (when the printing it shows comes in foil)."""
        return name in self.foils

    def set_foil(self, name, on):
        if on:
            self.foils.add(name)
        else:
            self.foils.discard(name)

    def set(self, name, printing, when=None):
        """Pick a printing of a card (None: back to its newest)."""
        if printing is None:
            self.picked.pop(name, None)
        else:
            self.picked[name] = (printing, f"{when or dt.datetime.now():%Y-%m-%d %H:%M}")

    def save(self):
        """Write the file. Raises OSError (PermissionError while another program
        has it open), and ValueError if it couldn't be read in the first place."""
        if self.read_only:
            raise ValueError(f"{self.path} couldn't be read, so it's left as it is")
        printings = {name: {"set": printing.set_code, "number": printing.number,
                            "picked_on": when, "printing": printing.data}
                     for name, (printing, when) in sorted(self.picked.items(),
                                                          key=lambda kv: kv[0].casefold())}
        text = json.dumps({"about": self.ABOUT, "printings": printings,
                           "foil": sorted(self.foils, key=str.casefold)}, indent=2,
                          ensure_ascii=False)

        def write(path):
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text + "\n")

        self.folder.replace_file(self.FILE, write)
