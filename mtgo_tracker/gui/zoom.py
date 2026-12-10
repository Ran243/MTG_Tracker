"""A card's picture shown big while the pointer rests on it, so the words on
it can be read: CardZoom watches a CardPicture and opens a ZoomedCard beside
it, a window of its own that takes no clicks, keys or focus.

The big one is Scryfall's normal picture at its own size (488 pixels wide)
where the screen has room for it, so it's sharp; the small picture is drawn
from it too, so it's here already, with nothing more to fetch.
"""

from PySide6.QtCore import (QEvent, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt,
                            QTimer)
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from ..scryfall import Printing
from .pictures import CardPictures, shine


def zoom_width(shown, room, most, gap, margin):
    """How wide a zoomed card is drawn beside the picture shown (both on the
    screen; room is its free part): most, or less if the screen's height or
    the room on either side of the picture is less. margin is the room its
    window has round the card, gap the room between the two."""
    beside = max(shown.left() - room.left(), room.right() - shown.right()) - gap - 2 * margin
    return min(most, (room.height() - 2 * margin) / Printing.RATIO, beside)


def zoom_place(shown, size, room, gap):
    """Where a zoomed card's window (of size) goes beside the picture shown
    (both on the screen; room is its free part): to its left if there's
    room there, else to its right if there's room there, else on the side
    with more room; level with the picture's middle; within room either way."""
    left = shown.left() - gap - size.width()
    right = shown.right() + 1 + gap
    if left >= room.left():
        x = left
    elif right + size.width() <= room.right() + 1:
        x = right
    else:
        x = left if shown.left() - room.left() >= room.right() - shown.right() else right
    x = max(room.left(), min(x, room.right() + 1 - size.width()))
    y = shown.center().y() - size.height() // 2
    y = max(room.top(), min(y, room.bottom() + 1 - size.height()))
    return QRect(QPoint(x, y), size)


class ZoomedCard(QWidget):
    """A printing's picture drawn big, with a soft shadow round it, in a
    window of its own over the others that takes no clicks, keys or focus.
    It fades in (appear)."""

    SPREAD = 12  # how far its shadow spreads
    DROP = 4  # how far down the shadow falls
    MARGIN = SPREAD + DROP  # the room round the card, for its shadow
    FADE_MS = 120
    SIZE = "normal"  # which of Scryfall's pictures: the one 488 pixels wide

    def __init__(self, pictures, parent=None):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.pictures = pictures
        self.printing, self.face, self.foil = None, 0, False
        self.drawn = None, None  # (what for, the picture drawn): only the card shown's is kept
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(self.FADE_MS)
        self.fade.setStartValue(0.0)
        self.fade.setEndValue(1.0)

    def card_rect(self):
        """Where the card goes: all of it but the room for the shadow."""
        margin = self.MARGIN
        return QRectF(self.rect()).adjusted(margin, margin, -margin, -margin)

    def show_card(self, printing, face=0, foil=False):
        """Draw this printing, as wide as the window has room for; whether its
        picture is here to draw (it's asked for if it isn't)."""
        self.printing, self.face, self.foil = printing, face, foil
        self.update()
        return self.picture(self.devicePixelRatioF()) is not None

    def picture(self, ratio):
        """The card's picture as wide as it's drawn, on a screen of this pixel
        ratio; None while it isn't here."""
        width = self.card_rect().width()
        key = (self.printing, self.face, round(width * ratio), ratio)
        if self.drawn[0] != key:
            found = self.pictures.pixmap(self.printing, self.face, self.SIZE, width, ratio,
                                         keep=False)
            if found is None:
                return None
            self.drawn = key, found
        return self.drawn[1]

    def appear(self):
        """Show it, fading in."""
        self.fade.stop()
        self.setWindowOpacity(0.0)
        self.show()
        self.fade.start()

    def hideEvent(self, event):
        self.fade.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        picture = self.picture(self.devicePixelRatioF()) if self.printing is not None else None
        if picture is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = self.card_rect()
        radius = card.width() * CardPictures.CORNER
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 9))
        for spread in range(self.SPREAD, 0, -2):  # faint layers, darkest where they all meet
            painter.drawRoundedRect(card.adjusted(-spread, self.DROP - spread, spread,
                                                  self.DROP + spread),
                                    radius + spread, radius + spread)
        painter.drawPixmap(card.topLeft(), picture)
        if self.foil:
            shine().paint(painter, card, self)
        painter.end()


class CardZoom(QObject):
    """Shows a CardPicture's card big beside it (a ZoomedCard) once the
    pointer has rested on it a moment, if it shows a picture and the screen
    has room for one much bigger. It goes when the pointer leaves, a button
    is pressed or the wheel turned over the picture, the picture's hidden, or
    you go to another app; while it's open, it follows the picture to
    another card."""

    DELAY_MS = 300  # how long the pointer rests on the picture first
    WIDTH = 488  # the card's width at most: Scryfall's normal picture at its own size
    GAP = 10  # between the picture and the zoomed card's window
    LEAST = 1.5  # it opens only if it can be this many times the picture's width

    def __init__(self, picture, view=None):
        super().__init__(picture)
        self.picture = picture
        self.view = view if view is not None else ZoomedCard(picture.pictures, picture)
        self.inside = False  # whether the pointer's on the picture
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(self.DELAY_MS)
        self.timer.timeout.connect(self.open)
        picture.installEventFilter(self)
        picture.printing_shown.connect(self.follow)
        picture.pictures.picture_ready.connect(self.picture_came)
        QGuiApplication.instance().applicationStateChanged.connect(self.app_changed)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.Enter:
            self.inside = True
            self.timer.start()
        elif kind in (QEvent.Type.Leave, QEvent.Type.Hide):
            self.inside = False
            self.close()
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick,
                      QEvent.Type.Wheel):
            self.close()  # out of the way; it's back when the pointer comes again
        return False

    def open(self):
        """Show the card big, if the pointer's still on its picture and
        there's room beside it."""
        picture = self.picture
        if not self.inside or picture.printing is None or not picture.isVisible():
            return
        place = self.place()
        if place is None:
            self.view.hide()
            return
        self.view.setGeometry(place)
        if not self.view.show_card(picture.printing, picture.face, picture.foil):
            self.view.hide()  # its picture isn't here yet: it opens when it comes
            return
        if not self.view.isVisible():
            self.view.appear()

    def close(self):
        self.timer.stop()
        self.view.hide()

    def follow(self):
        """The picture shows another card, or none: so does the zoomed one."""
        if not self.view.isVisible():
            return
        if self.picture.printing is None:
            self.view.hide()
        else:
            self.open()

    def picture_came(self):
        """A picture came: open, if the pointer's been waiting on it."""
        if self.inside and not self.timer.isActive() and not self.view.isVisible():
            self.open()

    def app_changed(self, state):
        if state != Qt.ApplicationState.ApplicationActive:
            self.inside = False
            self.close()

    def place(self):
        """Where the zoomed card's window goes on the screen; None if there's
        no room for it to be much bigger than the picture."""
        picture = self.picture
        screen = picture.screen()
        if screen is None:
            return None
        card = picture.card_rect()
        shown = QRect(picture.mapToGlobal(card.topLeft().toPoint()), card.size().toSize())
        room = screen.availableGeometry()
        margin = ZoomedCard.MARGIN
        width = zoom_width(shown, room, self.WIDTH, self.GAP, margin)
        if width < shown.width() * self.LEAST:
            return None
        size = QSize(round(width) + 2 * margin, round(width * Printing.RATIO) + 2 * margin)
        return zoom_place(shown, size, room, self.GAP)
