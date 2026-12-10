"""Card pictures: fetching them for the window without holding it up
(CardPictures), and showing one (CardPicture).

A card you show in foil gets FoilShine's shine over its picture.

CardPictures keeps two threads: one asks Scryfall's API for cards' printings,
one request at a time as it asks, and the other downloads pictures. They never
touch Qt; what they finish is picked up on the window's thread, which then says
so. What was asked for last is fetched first, so the cards on screen come
before the ones scrolled past. All of it is kept in the results folder (see
scryfall), so a deck seen once shows without the network after that.
"""

import collections
import itertools
import os
import queue
import threading
import time

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QGradient, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..results import ResultsFolder
from ..scryfall import ChosenPrintings, Printing, ScryfallApi, ScryfallCards, ScryfallUnavailable
from .theme import theme


class Worker:
    """A thread that does jobs one at a time, the one put last first, leaving
    (key, result, error) in done for the window's thread to pick up."""

    def __init__(self, done, name):
        self.jobs = queue.PriorityQueue()
        self.done = done
        self.order = itertools.count()
        self.thread = threading.Thread(target=self.run, name=name, daemon=True)
        self.thread.start()

    def put(self, key, job):
        self.jobs.put((-next(self.order), key, job))

    def stop(self):
        self.jobs.put((float("-inf"), None, None))

    def run(self):
        while True:
            _, key, job = self.jobs.get()
            if job is None:
                return
            try:
                self.done.put((key, job(), None))
            except Exception as exc:  # whatever it was, the window hears of it
                self.done.put((key, None, exc))


class CardPictures(QObject):
    """Cards' printings and pictures, from Scryfall by way of the results folder.

    printings(), shown() and pixmap() give what's here now, or None, and ask
    for what isn't; card_changed(name) says a card's printings came (or
    couldn't), picture_ready that a picture did, progress that what's left to
    fetch changed. pick() keeps the printing you pick of a card."""

    card_changed = Signal(str)
    picture_ready = Signal()
    progress = Signal()

    PIXMAPS = 400  # pictures kept drawn at a size; the one used longest ago goes first
    CORNER = 0.047  # a card's corner radius, to its width

    def __init__(self, folder, source=None):
        super().__init__()
        self.source = source if source is not None else ScryfallApi()
        self.done = queue.Queue()
        self.asker = Worker(self.done, "scryfall-api")
        self.downloader = Worker(self.done, "scryfall-pictures")
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.collect)
        self.generation = 0
        self.folder = None
        self.set_folder(folder)

    def set_folder(self, folder):
        """Use another results folder. What's still being fetched for the last
        one is dropped when it comes."""
        self.generation += 1
        self.folder = folder
        self.cards = ScryfallCards(os.path.join(folder, "scryfall"), self.source)
        files = ResultsFolder(folder)
        try:
            self.picks = ChosenPrintings.load(files)
            self.problem = ""
        except (OSError, ValueError) as exc:
            self.picks = ChosenPrintings(files, read_only=True)
            self.problem = f"couldn't read {self.picks.path} ({exc})"
        self.known = {}  # card name -> CardPrintings
        self.failed = {}  # card name -> why its printings couldn't be had
        self.pending = set()  # the keys of what's being fetched
        self.on_disk = set()  # the paths of pictures known to be kept
        self.missing = {}  # a picture's path -> why it couldn't be downloaded
        self.broken = set()  # pictures found broken once, and downloaded again
        self.pixmaps = collections.OrderedDict()  # (path, pixels) -> QPixmap
        self.error = ""  # the last thing that went wrong
        self.progress.emit()

    # What's here, and asking for the rest

    def printings(self, name):
        """A card's CardPrintings, or None until they're here (they're asked for)."""
        found = self.known.get(name)
        if found is None and name not in self.failed:
            self.fetch_printings(name)
        return found

    def want(self, names):
        """Ask for these cards' printings, the first first."""
        for name in reversed(list(names)):
            if name not in self.known and name not in self.failed:
                self.fetch_printings(name, again=True)

    def want_every_page(self, name):
        """Ask for every printing of a card, not just the first 175."""
        found = self.known.get(name)
        if found is None or not found.complete:
            self.fetch_printings(name, every_page=True, again=True)

    def shown(self, name):
        """The printing a card shows: the one you picked, else its newest. None
        while its printings aren't here, and when Scryfall has none."""
        picked = self.picks.get(name)
        if picked is not None:
            return picked
        found = self.printings(name)
        return found.newest() if found is not None else None

    def is_picked(self, name):
        return self.picks.get(name) is not None

    def can_foil(self, name):
        """Whether the printing a card shows comes in foil."""
        printing = self.shown(name)
        return printing is not None and printing.foil

    def foiled(self, name):
        """Whether a card shows in foil: its printing comes only in foil, or
        you asked for it and its printing comes in foil."""
        printing = self.shown(name)
        return printing is not None and (printing.foil_only
                                         or (printing.foil and self.picks.is_foil(name)))

    def state(self, name):
        """Where a card stands: "shown" (shown() has its printing), "waiting"
        (its printings are being looked up), "failed" (they couldn't be; see
        failed) or "unknown" (Scryfall has none)."""
        if self.shown(name) is not None:
            return "shown"
        if name in self.failed:
            return "failed"
        return "unknown" if name in self.known else "waiting"

    def picture_trouble(self, printing, face=0, size="normal"):
        """Why a printing's picture couldn't be downloaded; "" while it's here or coming."""
        return self.missing.get(self.cards.picture_path(printing, face, size), "")

    def status(self, names):
        """(how many of these cards are still being looked up, how many
        couldn't be, why the last one couldn't)."""
        waiting = sum(1 for n in names if n not in self.known and n not in self.failed
                      and self.picks.get(n) is None)
        failed = sum(1 for n in names if n in self.failed)
        return waiting, failed, self.error

    def downloading(self):
        """How many pictures are being downloaded."""
        return sum(1 for key in self.pending if key[0] == "picture")

    def pixmap(self, printing, face=0, size="normal", width=146.0, ratio=1.0):
        """A printing's picture, width wide on a screen of this pixel ratio,
        with the card's round corners; None until it's here (it's asked for)."""
        path = self.cards.picture_path(printing, face, size)
        pixels = max(1, round(width * ratio))
        found = self.pixmaps.get((path, pixels))
        if found is not None:
            self.pixmaps.move_to_end((path, pixels))
            return found
        if path not in self.on_disk:
            if not os.path.isfile(path):
                if path not in self.missing:
                    self.fetch_picture(printing, face, size, path)
                return None
            self.on_disk.add(path)
        image = QImage(path)
        if image.isNull() or image.width() < 2:  # a broken file: download it again, once
            self.on_disk.discard(path)
            try:
                os.remove(path)
            except OSError:
                pass
            if path in self.broken:
                self.missing[path] = "the picture Scryfall sent can't be shown"
            else:
                self.broken.add(path)
                self.fetch_picture(printing, face, size, path)
            return None
        found = self.rounded(image, pixels, ratio)
        self.pixmaps[(path, pixels)] = found
        while len(self.pixmaps) > self.PIXMAPS:
            self.pixmaps.popitem(last=False)
        return found

    def rounded(self, image, pixels, ratio):
        height = max(1, round(pixels * image.height() / image.width()))
        scaled = image.scaled(pixels, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)
        result = QPixmap(pixels, height)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QPixmap.fromImage(scaled)))
        radius = pixels * self.CORNER
        painter.drawRoundedRect(QRectF(0, 0, pixels, height), radius, radius)
        painter.end()
        result.setDevicePixelRatio(ratio)
        return result

    def fetch_printings(self, name, every_page=False, again=False):
        key = ("printings", name, every_page)
        if key in self.pending and not again:
            return
        self.pending.add(key)
        cards = self.cards
        self.asker.put((self.generation, key), lambda: cards.printings(name, every_page))
        self.start()

    def fetch_picture(self, printing, face, size, path):
        key = ("picture", path)
        if key in self.pending:
            return
        self.pending.add(key)
        cards = self.cards
        self.downloader.put((self.generation, key), lambda: cards.picture(printing, face, size))
        self.start()

    def start(self):
        if not self.timer.isActive():
            self.timer.start()
            self.progress.emit()

    def collect(self):
        """Take in what the threads have done."""
        changed, pictures = [], False
        while True:
            try:
                (generation, key), result, error = self.done.get_nowait()
            except queue.Empty:
                break
            if generation != self.generation:
                continue
            self.pending.discard(key)
            if key[0] == "printings":
                name = key[1]
                if error is None:
                    old = self.known.get(name)
                    if old is None or not old.complete or result.complete:
                        self.known[name] = result
                    self.failed.pop(name, None)
                else:
                    self.error = self.reason(error)
                    if name not in self.known:
                        self.failed[name] = self.error
                changed.append(name)
            elif error is None:
                self.on_disk.add(key[1])
                pictures = True
            else:
                self.error = self.reason(error)
                self.missing[key[1]] = self.error
        if not self.pending:
            self.timer.stop()
        for name in dict.fromkeys(changed):
            self.card_changed.emit(name)
        if pictures:
            self.picture_ready.emit()
        if changed or pictures or not self.pending:
            self.progress.emit()

    @staticmethod
    def reason(error):
        if isinstance(error, ScryfallUnavailable):
            return str(error)
        return f"{error.__class__.__name__}: {error}"

    def retry(self):
        """Forget what couldn't be fetched, so it's asked for again."""
        self.failed.clear()
        self.missing.clear()
        self.error = ""
        self.progress.emit()

    # What you pick

    def pick(self, name, printing):
        """Have a card show this printing from now on (None: its newest), and
        keep that. Raises OSError or ValueError when it can't be saved."""
        before = dict(self.picks.picked)
        self.picks.set(name, printing)
        try:
            self.picks.save()
        except (OSError, ValueError):
            self.picks.picked = before
            raise

    def set_foil(self, name, on):
        """Show a card in foil from now on, or not, and keep that. Raises
        OSError or ValueError when it can't be saved."""
        before = set(self.picks.foils)
        self.picks.set_foil(name, on)
        try:
            self.picks.save()
        except (OSError, ValueError):
            self.picks.foils = before
            raise
        self.card_changed.emit(name)

    def stop(self):
        """Stop the threads (they're daemons: one stuck on the network can't
        keep the window from closing)."""
        self.timer.stop()
        self.asker.stop()
        self.downloader.stop()


class FoilShine(QObject):
    """The shine of a foil card: a rainbow over its whole picture. While the
    mouse is over the card (paint's moving) the rainbow drifts and a glint
    sweeps across it, and the widget is drawn again for the next frame;
    otherwise it holds still."""

    PERIOD = 7.0  # seconds for the rainbow to drift round once
    GLINT = 2.2  # seconds from one glint to the next
    STILL = 0.18  # where the rainbow rests when the card isn't hovered
    FRAME_MS = 40

    def __init__(self):
        super().__init__()
        self.timer = QTimer(self)
        self.timer.setInterval(self.FRAME_MS)
        self.timer.timeout.connect(self.tick)
        self.areas = {}  # a widget -> where it drew a shine since the last frame
        self.start = time.monotonic()

    def hover_started(self):
        """A card is hovered: its glint starts from the corner."""
        self.start = time.monotonic()

    def paint(self, painter, rect, widget, moving=False):
        now = time.monotonic() - self.start
        drift = (self.STILL + now / self.PERIOD) % 1.0 if moving else self.STILL
        sweep = (now % self.GLINT) / self.GLINT if moving else 1.0
        radius = rect.width() * CardPictures.CORNER
        area = QPainterPath()
        area.addRoundedRect(rect, radius, radius)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(area, Qt.ClipOperation.IntersectClip)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        span = QPointF(rect.width(), rect.height()) * 0.6
        shift = span * drift
        rainbow = QLinearGradient(rect.topLeft() + shift, rect.topLeft() + shift + span)
        rainbow.setSpread(QGradient.Spread.RepeatSpread)
        hues = (0.0, 0.13, 0.3, 0.5, 0.68, 0.83, 1.0)
        for i, hue in enumerate(hues):
            rainbow.setColorAt(i / (len(hues) - 1), QColor.fromHsvF(hue % 1.0, 0.65, 1.0, 0.22))
        painter.fillRect(rect, QBrush(rainbow))
        if sweep < 0.6:  # the glint crosses in the first part of each round
            at = -0.3 + 1.6 * sweep / 0.6
            centre = QPointF(rect.left() + rect.width() * at, rect.top() + rect.height() * at)
            across = QPointF(rect.width(), rect.height()) * 0.16
            glint = QLinearGradient(centre - across, centre + across)
            glint.setColorAt(0.0, QColor(255, 255, 255, 0))
            glint.setColorAt(0.5, QColor(255, 255, 255, 100))
            glint.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(rect, QBrush(glint))
        painter.restore()
        if moving:
            self.areas.setdefault(widget, []).append(
                painter.transform().mapRect(rect).toAlignedRect().adjusted(-1, -1, 1, 1))
            if not self.timer.isActive():
                self.timer.start()

    def tick(self):
        areas, self.areas = self.areas, {}
        if not areas:  # nothing foil was drawn since the last frame: rest
            self.timer.stop()
            return
        for widget, rects in areas.items():
            try:
                if widget.isVisible():
                    for rect in rects:
                        widget.update(rect)
            except RuntimeError:  # it's gone
                pass


_shine = None


def shine():
    """The one FoilShine every foil card is drawn with."""
    global _shine
    if _shine is None:
        _shine = FoilShine()
    return _shine


def paint_stand_in(painter, rect, name, note=""):
    """What shows where a card's picture will be: a card-shaped frame with its name."""
    painter.save()
    radius = rect.width() * CardPictures.CORNER
    painter.setPen(QPen(theme["border"], 1))
    painter.setBrush(theme["button"])
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    inner = rect.adjusted(rect.width() * 0.1, rect.height() * 0.08, -rect.width() * 0.1,
                          -rect.height() * 0.08)
    painter.setPen(theme["ink"])
    painter.setFont(theme.font(9.5 if rect.width() < 200 else 12, QFont.Weight.DemiBold))
    painter.drawText(inner, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                     | Qt.TextFlag.TextWordWrap, name)
    if note:
        painter.setPen(theme["ink2"])
        painter.setFont(theme.font(8.5 if rect.width() < 200 else 9.5))
        painter.drawText(inner, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom
                         | Qt.TextFlag.TextWordWrap, note)
    painter.restore()


class CardPicture(QWidget):
    """One printing's picture, as wide as it fits (its height follows), with a
    stand-in showing the card's name until the picture's here."""

    def __init__(self, pictures, size="normal"):
        super().__init__()
        self.pictures = pictures
        self.size = size  # which of Scryfall's pictures: "normal" or "small"
        self.printing = None
        self.face = 0
        self.name = ""
        self.note = ""
        self.foil = False  # whether it shines
        self.hovered = False  # the shine moves while the mouse is over it
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def show_printing(self, printing, face=0, name="", note="", foil=False):
        """Show a printing (or, with None, the stand-in: the name and a note),
        in foil if it comes only in foil, or if foil and it comes in foil."""
        self.printing, self.face, self.name, self.note = printing, face, name, note
        self.foil = printing is not None and (printing.foil_only or (foil and printing.foil))
        self.update()

    def enterEvent(self, event):
        self.hovered = True
        shine().hover_started()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered = False
        self.update()
        super().leaveEvent(event)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return round(width * Printing.RATIO)

    def sizeHint(self):
        return QSize(300, self.heightForWidth(300))

    def card_rect(self):
        """Where the card goes: as wide as there's room for, centred."""
        width = min(float(self.width()), self.height() / Printing.RATIO)
        return QRectF((self.width() - width) / 2, 0, width, width * Printing.RATIO)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.card_rect()
        pixmap = None
        if self.printing is not None:
            pixmap = self.pictures.pixmap(self.printing, self.face, self.size, rect.width(),
                                          self.devicePixelRatioF())
        if pixmap is not None:
            painter.drawPixmap(rect.topLeft(), pixmap)
            if self.foil:
                shine().paint(painter, rect, self, self.hovered)
        else:
            paint_stand_in(painter, rect, self.name or (self.printing.name if self.printing else ""),
                           self.note)
        painter.end()
