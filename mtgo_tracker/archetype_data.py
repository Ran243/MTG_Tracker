"""Getting the archetype definitions: MTGOFormatData, downloaded from GitHub and
kept in the results folder, or a copy you point it at.

Only that public data comes down. Nothing goes up: the request carries no
name, deck or log, and classifying happens on this computer.
"""

import abc
import datetime as dt
import http.client
import io
import json
import os
import re
import urllib.error
import urllib.request
import zipfile

from .archetypes import ArchetypeRule, FallbackRule, FormatRules


class ArchetypeDataUnavailable(Exception):
    """There's no archetype data to use. The message says why."""


# --- The files ------------------------------------------------------------------

class DataArchive(abc.ABC):
    """MTGOFormatData's files, wherever they are. Names are relative to the
    repository's top folder and use "/", like "Formats/Modern/metas.json"."""

    # Its JSON is read by a lenient .NET parser, so some files have trailing
    # commas or comments. This strips those, leaving strings alone.
    LENIENT = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/|,\s*(?=[\]}])', re.S)

    @abc.abstractmethod
    def names(self):
        """Every file's name."""

    @abc.abstractmethod
    def read_bytes(self, name):
        """A file's contents. Raises KeyError or OSError if it can't."""

    def read_json(self, name):
        """A JSON file, parsed. Raises ValueError, KeyError or OSError."""
        text = self.read_bytes(name).decode("utf-8-sig", errors="replace")
        return json.loads(self.LENIENT.sub(lambda m: m.group(1) or "", text))

    def listing(self, folder, suffix=".json"):
        """The files directly in a folder, sorted, as parsers list them."""
        prefix = folder.rstrip("/") + "/"
        return sorted(name for name in self.names() if name.startswith(prefix)
                      and "/" not in name[len(prefix):] and name.endswith(suffix))


class ZipArchive(DataArchive):
    """A zip of the repository, as GitHub serves it (everything under one top
    folder, like "MTGOFormatData-main/")."""

    def __init__(self, path):
        self.path = path
        try:
            with zipfile.ZipFile(path) as archive:
                self.files = {}
                for info in archive.infolist():
                    if not info.is_dir():
                        self.files[info.filename] = archive.read(info)
        except (zipfile.BadZipFile, OSError) as exc:
            raise ArchetypeDataUnavailable(f"can't read {path} ({exc})") from exc
        tops = {name.split("/", 1)[0] for name in self.files}
        self.prefix = f"{tops.pop()}/" if len(tops) == 1 and not any(
            name.startswith("Formats/") for name in self.files) else ""

    def names(self):
        return [name[len(self.prefix):] for name in self.files if name.startswith(self.prefix)]

    def read_bytes(self, name):
        return self.files[self.prefix + name]


class FolderArchive(DataArchive):
    """A copy of the repository on disk (a clone, or the zip extracted)."""

    def __init__(self, root):
        self.root = root

    def names(self):
        found = []
        for dirpath, _dirs, files in os.walk(self.root):
            rel = os.path.relpath(dirpath, self.root).replace(os.sep, "/")
            for name in files:
                found.append(name if rel == "." else f"{rel}/{name}")
        return found

    def read_bytes(self, name):
        with open(os.path.join(self.root, *name.split("/")), "rb") as fh:
            return fh.read()


class FormatCatalog:
    """The archetype rules of every format in an archive, read when first asked
    for. Old Standard seasons have folders of their own, like
    "Standard-20240803-20250730"; a deck or match from then gets those."""

    SEASON_RE = re.compile(r"^(?P<name>.+)-(?P<start>\d{8})-(?P<end>\d{8})$")

    def __init__(self, archive):
        self.archive = archive
        self.folders = sorted({name.split("/")[1] for name in archive.names()
                               if name.startswith("Formats/") and name.count("/") >= 3})
        self.skipped = []  # files that couldn't be used, and why
        self._rules = {}
        self._colors = None

    def format_names(self):
        """The formats it has rules for, like "Modern"."""
        return [f for f in self.folders if not self.SEASON_RE.match(f)
                and self.archive.listing(f"Formats/{f}/Archetypes")]

    def rules(self, name, when=None):
        """A format's rules as of a date (a datetime, or None for now), or None
        if the archive has no such format."""
        folder = self.folder_for(name, when)
        if folder is None:
            return None
        if folder not in self._rules:
            self._rules[folder] = self.read_rules(folder)
        return self._rules[folder]

    def folder_for(self, name, when=None):
        wanted = name.casefold()
        base = next((f for f in self.folders if f.casefold() == wanted), None)
        if when is not None:
            day = when.strftime("%Y%m%d")
            for folder in self.folders:
                season = self.SEASON_RE.match(folder)
                if (season and season.group("name").casefold() == wanted
                        and season.group("start") <= day <= season.group("end")):
                    return folder
        return base

    def read_rules(self, folder):
        land_colors, card_colors = (dict(colors) for colors in self.card_colors())
        try:
            overrides = self.archive.read_json(f"Formats/{folder}/color_overrides.json")
        except (KeyError, OSError, ValueError):
            overrides = {}
        self.add_colors(land_colors, (overrides or {}).get("Lands"))
        self.add_colors(card_colors, (overrides or {}).get("NonLands"))
        rules = self.read_all(f"Formats/{folder}/Archetypes", ArchetypeRule.from_json)
        fallbacks = self.read_all(f"Formats/{folder}/Fallbacks", FallbackRule.from_json)
        display = self.SEASON_RE.match(folder)
        return FormatRules(display.group("name") if display else folder, rules, fallbacks,
                           land_colors, card_colors)

    def read_all(self, folder, make):
        found = []
        for name in self.archive.listing(folder):
            try:
                found.append(make(self.archive.read_json(name)))
            except (KeyError, OSError, ValueError, TypeError, AttributeError) as exc:
                self.skipped.append((name, str(exc)))
        return found

    def card_colors(self):
        """(land colours, other cards' colours): card name -> colour letters."""
        if self._colors is None:
            try:
                data = self.archive.read_json("Formats/card_colors.json")
            except (KeyError, OSError, ValueError):
                data = {}
            lands, cards = {}, {}
            self.add_colors(lands, (data or {}).get("Lands"))
            self.add_colors(cards, (data or {}).get("NonLands"))
            self._colors = (lands, cards)
        return self._colors

    @staticmethod
    def add_colors(target, entries):
        for entry in entries or []:
            if isinstance(entry, dict) and isinstance(entry.get("Name"), str):
                target[entry["Name"]] = str(entry.get("Color") or "")


# --- Where they come from ----------------------------------------------------------

class ArchetypeSource(abc.ABC):
    """Somewhere to get MTGOFormatData from."""

    @abc.abstractmethod
    def archive(self):
        """The data as a DataArchive. Raises ArchetypeDataUnavailable."""

    @property
    @abc.abstractmethod
    def description(self):
        """Where the data came from, for messages."""

    def catalog(self):
        return FormatCatalog(self.archive())


class LocalArchetypeData(ArchetypeSource):
    """A zip or folder of MTGOFormatData on this computer."""

    def __init__(self, path):
        self.path = path

    @property
    def description(self):
        return self.path

    def archive(self):
        if os.path.isdir(self.path):
            return FolderArchive(self.path)
        if os.path.isfile(self.path):
            return ZipArchive(self.path)
        raise ArchetypeDataUnavailable(f"there's nothing at {self.path}")


class GitHubArchetypeData(ArchetypeSource):
    """MTGOFormatData from GitHub, kept in a folder. It checks for a newer copy
    when the one it has is a day old, and uses the old one when it can't
    reach GitHub."""

    REPOSITORY = "github.com/Badaro/MTGOFormatData"
    URL = "https://codeload.github.com/Badaro/MTGOFormatData/zip/refs/heads/main"
    USER_AGENT = "mtgo-match-history/2.0"
    ZIP_NAME = "MTGOFormatData.zip"
    INFO_NAME = "MTGOFormatData.json"
    MAX_BYTES = 64 * 1024 * 1024

    def __init__(self, folder, max_age=dt.timedelta(hours=20), notify=print, timeout=20,
                 opener=urllib.request.urlopen):
        self.folder = folder
        self.max_age = max_age
        self.notify = notify
        self.timeout = timeout
        self.opener = opener  # what makes the request; a test can pass its own

    @property
    def description(self):
        return self.REPOSITORY

    @property
    def zip_path(self):
        return os.path.join(self.folder, self.ZIP_NAME)

    @property
    def info_path(self):
        return os.path.join(self.folder, self.INFO_NAME)

    def archive(self):
        info = self.read_info()
        have = os.path.isfile(self.zip_path)
        checked = self.parse_time(info.get("checked"))
        if not have or checked is None or dt.datetime.now() - checked > self.max_age:
            try:
                self.download(info if have else {})
            except (urllib.error.URLError, http.client.HTTPException, OSError,
                    ValueError, zipfile.BadZipFile) as exc:
                reason = getattr(exc, "reason", None) or exc
                if not have:
                    raise ArchetypeDataUnavailable(
                        f"couldn't download it from {self.REPOSITORY} ({reason})") from exc
                when = self.parse_time(info.get("downloaded"))
                copy = f"the copy from {when:%Y-%m-%d}" if when else "the copy saved before"
                self.notify(f"Couldn't check {self.REPOSITORY} for newer archetype data "
                            f"({reason}); using {copy}.")
        return ZipArchive(self.zip_path)

    def download(self, info):
        """Fetch the zip unless GitHub says the copy we have is still current."""
        headers = {"User-Agent": self.USER_AGENT, "Accept": "application/zip"}
        if info.get("etag"):
            headers["If-None-Match"] = info["etag"]
        else:
            self.notify(f"Downloading archetype data from {self.REPOSITORY}...")
        request = urllib.request.Request(self.URL, headers=headers)
        try:
            with self.opener(request, timeout=self.timeout) as response:
                data = response.read(self.MAX_BYTES + 1)
                etag = response.headers.get("ETag", "")
        except urllib.error.HTTPError as exc:
            if exc.code != 304:  # 304: not modified, the copy we have is current
                raise
            self.write_info(dict(info, checked=self.now()))
            return
        if len(data) > self.MAX_BYTES:
            raise ValueError("the download is far bigger than expected")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:  # check it before keeping it
            if not any("/Formats/" in name or name.startswith("Formats/")
                       for name in archive.namelist()):
                raise ValueError("the download has no format data in it")
        os.makedirs(self.folder, exist_ok=True)
        part = self.zip_path + ".part"
        with open(part, "wb") as fh:
            fh.write(data)
        os.replace(part, self.zip_path)
        self.write_info({"source": self.URL, "etag": etag, "downloaded": self.now(),
                         "checked": self.now()})

    def read_info(self):
        try:
            with open(self.info_path, encoding="utf-8") as fh:
                info = json.load(fh)
            return info if isinstance(info, dict) else {}
        except (OSError, ValueError):
            return {}

    def write_info(self, info):
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(self.info_path, "w", encoding="utf-8") as fh:
                json.dump(info, fh, indent=2)
        except OSError:
            pass  # it only saves a download next time

    @staticmethod
    def now():
        return dt.datetime.now().isoformat(timespec="seconds")

    @staticmethod
    def parse_time(text):
        try:
            return dt.datetime.fromisoformat(text)
        except (TypeError, ValueError):
            return None
