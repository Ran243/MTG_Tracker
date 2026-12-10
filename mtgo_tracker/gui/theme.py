"""The window's look: colours for dark and light mode, fonts, line icons, the
style sheet, and a Qt style with thinner arrows.

The colours are the reference palette of the data-viz guidelines this window
was designed with: their chart chrome and inks, categorical slot 1 (blue) as
the accent, that blue's sequential ramp for meter tracks (the fill clears 3:1
on its track in both modes), and the fixed status scale for wins and losses.
Dark mode has its own steps, not an inverted copy of light mode.
"""

import string
import sys

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter,
                           QPalette, QPen, QPixmap, QPolygonF)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

ALIGN = {"left": Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
         "right": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
         "center": Qt.AlignmentFlag.AlignCenter}


def rgba(code, alpha=1.0):
    color = QColor(code)
    color.setAlphaF(alpha)
    return color


class Theme:
    """The colours, fonts and icons in use. There's one, `theme` below, that
    every widget paints with: theme["ink"], theme.font(10), theme.icon("search").
    apply() switches it between dark and light and restyles the application."""

    PALETTES = {
        "light": {
            "page": rgba("#f9f9f9"), "surface": rgba("#ffffff"), "ink": rgba("#191919"),
            "ink2": rgba("#666666"), "grid": rgba("#e7e7e7"), "axis": rgba("#c2c2c2"),
            "border": rgba("#0b0b0b", 0.10), "hover": rgba("#0b0b0b", 0.04),
            "field": rgba("#ffffff"), "button": rgba("#0b0b0b", 0.05),
            "button2": rgba("#0b0b0b", 0.08), "button3": rgba("#0b0b0b", 0.12),
            "accent": rgba("#257de0"), "accent2": rgba("#2370cd"), "wash": rgba("#257de0", 0.12),
            "track": rgba("#cce3fd"), "good": rgba("#0aac23"), "bad": rgba("#dc3c3d"),
            "neutral": rgba("#c2c2c2"), "on_neutral": rgba("#191919"), "on_fill": rgba("#ffffff"),
            "scroll": rgba("#0b0b0b", 0.20), "scroll2": rgba("#0b0b0b", 0.34),
        },
        "dark": {
            "page": rgba("#0b0b0b"), "surface": rgba("#191919"), "ink": rgba("#efefef"),
            "ink2": rgba("#9c9c9c"), "grid": rgba("#303030"), "axis": rgba("#474747"),
            "border": rgba("#ffffff", 0.10), "hover": rgba("#ffffff", 0.05),
            "field": rgba("#ffffff", 0.04), "button": rgba("#ffffff", 0.07),
            "button2": rgba("#ffffff", 0.11), "button3": rgba("#ffffff", 0.15),
            "accent": rgba("#338ced"), "accent2": rgba("#519ced"), "wash": rgba("#338ced", 0.18),
            "track": rgba("#0e3d7e"), "good": rgba("#0aac23"), "bad": rgba("#dc3c3d"),
            "neutral": rgba("#474747"), "on_neutral": rgba("#efefef"), "on_fill": rgba("#ffffff"),
            "scroll": rgba("#ffffff", 0.18), "scroll2": rgba("#ffffff", 0.30),
        },
    }

    STYLE_SHEET = string.Template("""
QMainWindow, QDialog { background: $page; }
QFrame#Sidebar { background: $page; border: none; border-right: 1px solid $border; }
QLabel { color: $ink; }
QLabel[role="title"] { font-family: "$display"; font-size: 17pt; font-weight: 600; }
QLabel[role="heading"] { font-size: 11pt; font-weight: 600; }
QLabel[role="brand"] { font-size: 12pt; font-weight: 600; }
QLabel[role="muted"] { color: $ink2; }
QLabel[role="small"] { color: $ink2; font-size: 9pt; }
QLabel[role="section"] { color: $ink2; font-size: 9pt; font-weight: 600; }
QLabel#Toast { background: $ink; color: $page; border-radius: 10px; padding: 10px 18px;
               font-weight: 600; }
QFrame#Card { background: $surface; border: 1px solid $border; border-radius: 12px; }
QPushButton { background: $button; color: $ink; border: 1px solid $border; border-radius: 8px;
              padding: 7px 14px; }
QPushButton:hover { background: $button2; }
QPushButton:pressed { background: $button3; }
QPushButton:disabled { color: $ink2; }
QPushButton:focus { border-color: $accent; }
QPushButton[kind="primary"] { background: $accent; border-color: $accent; color: $on_fill;
                              font-weight: 600; }
QPushButton[kind="primary"]:hover { background: $accent2; border-color: $accent2; }
QPushButton[kind="primary"]:pressed { background: $accent; }
QPushButton[kind="primary"]:focus { border-color: $ink; }
QPushButton[kind="primary"]:disabled { background: $wash; border-color: transparent; color: $ink2; }
QPushButton[kind="nav"] { background: transparent; border: 1px solid transparent; color: $ink2;
                          text-align: left; padding: 8px 10px; }
QPushButton[kind="nav"]:hover { background: $hover; color: $ink; }
QPushButton[kind="nav"]:checked { background: $wash; color: $ink; font-weight: 600; }
QPushButton[kind="nav"]:focus { border-color: $accent; }
QPushButton[kind="segment"] { background: transparent; border: 1px solid transparent;
                              color: $ink2; border-radius: 6px; padding: 1px 10px;
                              font-size: 9pt; }
QPushButton[kind="segment"]:hover { color: $ink; }
QPushButton[kind="segment"]:checked { background: $wash; color: $ink; font-weight: 600; }
QPushButton[kind="segment"]:focus { border-color: $accent; }
QPushButton[kind="link"] { background: transparent; border: 1px solid transparent; color: $accent;
                           border-radius: 6px; padding: 1px 2px; font-weight: 600; }
QPushButton[kind="link"]:hover { color: $accent2; }
QPushButton[kind="link"]:pressed { background: transparent; }
QPushButton[kind="link"]:focus { border-color: $accent; }
QPushButton[kind="icon"] { background: transparent; border: 1px solid transparent;
                           border-radius: 6px; padding: 4px; }
QPushButton[kind="icon"]:hover { background: $hover; }
QPushButton[kind="icon"]:pressed { background: $wash; }
QPushButton[kind="icon"]:focus { border-color: $accent; }
QLineEdit#TitleEntry { padding: 0px 6px; border-radius: 6px; }
QFrame#Segments { background: $button; border: 1px solid $border; border-radius: 8px; }
QLineEdit, QComboBox, QDateTimeEdit { background: $field; color: $ink; border: 1px solid $border;
    border-radius: 8px; padding: 6px 10px; selection-background-color: $accent;
    selection-color: $on_fill; }
QComboBox { combobox-popup: 0; padding-right: 30px; }
QLineEdit:focus, QComboBox:focus, QDateTimeEdit:focus { border-color: $accent; }
QLineEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled { color: $ink2; }
QComboBox::drop-down, QDateTimeEdit::drop-down { border: none; width: 28px; }
QComboBox::down-arrow, QDateTimeEdit::down-arrow { image: none; width: 0; height: 0; }
QComboBox QAbstractItemView, QListView#SearchList { background: $surface; color: $ink;
                              border: 1px solid $border; outline: 0; padding: 4px; }
QComboBox QAbstractItemView::item, QListView#SearchList::item { min-height: 30px;
                              padding: 0 10px; border-radius: 6px; }
QListView#SearchList::item:hover { background: $hover; }
QListView#SearchList::item:selected { background: $wash; color: $ink; }
QFrame#NameSearch, QFrame#AskPopup, QFrame#RangePopup { background: $surface;
                                                       border: 1px solid $border; }
QLineEdit#NameSearchLine, QLineEdit#NameSearchLine:focus { background: transparent; border: none;
    border-bottom: 1px solid $border; border-radius: 0px; padding: 8px 10px; }
QListView#NameSearchList { background: transparent; border: none; outline: 0; padding: 0px; }
QListView#NameSearchList::item { min-height: 30px; padding: 0 10px; border-radius: 6px; }
QListView#NameSearchList::item:hover { background: $hover; }
QListView#NameSearchList::item:selected { background: $wash; color: $ink; }
QFrame#NameSearchFooter { background: transparent; border: none; border-top: 1px solid $border; }
QComboBox QAbstractItemView::item:hover { background: $hover; }
QComboBox QAbstractItemView::item:selected { background: $wash; color: $ink; }
QTableView { background: $surface; border: none; outline: 0;
             selection-background-color: transparent; selection-color: $ink; }
QHeaderView { background: $surface; border: none; }
QAbstractScrollArea#Clear, QAbstractScrollArea#Clear > QWidget#qt_scrollarea_viewport,
QWidget#ScrollBody { background: transparent; border: none; }
QTextBrowser, QPlainTextEdit { background: $surface; color: $ink; border: none; padding: 8px;
    selection-background-color: $accent; selection-color: $on_fill; }
QPlainTextEdit#DeckText { background: $field; border: 1px solid $border; border-radius: 8px;
    padding: 6px 8px; }
QPlainTextEdit#DeckText:focus { border-color: $accent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 2px; }
QScrollBar::handle { background: $scroll; border-radius: 2px; }
QScrollBar::handle:hover { background: $scroll2; }
QScrollBar::handle:vertical { min-height: 32px; }
QScrollBar::handle:horizontal { min-width: 32px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSplitter::handle { background: transparent; }
QToolTip { background: $surface; color: $ink; border: 1px solid $border; padding: 6px 8px; }
QSlider::groove:horizontal { height: 4px; background: $track; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 2px; }
QSlider::handle:horizontal { background: $surface; border: 2px solid $accent; width: 12px;
                             height: 12px; margin: -6px 0; border-radius: 8px; }
""")

    # Line icons on a 24-unit grid, stroked in one of the theme's colours
    ICONS = {
        "overview": '<rect x="3.5" y="3.5" width="7" height="8" rx="1.5"/>'
                    '<rect x="13.5" y="3.5" width="7" height="5" rx="1.5"/>'
                    '<rect x="13.5" y="11.5" width="7" height="9" rx="1.5"/>'
                    '<rect x="3.5" y="14.5" width="7" height="6" rx="1.5"/>',
        "decks": '<rect x="8" y="3" width="12" height="15.5" rx="2"/>'
                 '<path d="M5 6.5v12a2.5 2.5 0 0 0 2.5 2.5H15"/>',
        "deckstats": '<path d="M4 20.5h16"/><rect x="5.5" y="11.5" width="3.2" height="6.5" rx="1"/>'
                     '<rect x="10.4" y="5.5" width="3.2" height="12.5" rx="1"/>'
                     '<rect x="15.3" y="8.5" width="3.2" height="9.5" rx="1"/>',
        "flip": '<path d="M7 7h11l-3-3M17 17H6l3 3"/>',
        "open": '<path d="M14 4h6v6M20 4l-8.5 8.5"/>'
                '<path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
        "matches": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.5" cy="6.5" r="0.75"/>'
                   '<circle cx="4.5" cy="12" r="0.75"/><circle cx="4.5" cy="17.5" r="0.75"/>',
        "log": '<rect x="3" y="4" width="18" height="16" rx="2.5"/>'
               '<path d="M7 9.5l3 2.5-3 2.5M12.5 15h4.5"/>',
        "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/>'
                    '<circle cx="9" cy="17" r="2"/>',
        "refresh": '<path d="M4 12a8 8 0 0 1 13.66-5.66L20 8.5M20 4v4.5h-4.5"/>'
                   '<path d="M20 12a8 8 0 0 1-13.66 5.66L4 15.5M4 20v-4.5h4.5"/>',
        "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="2"/>',
        "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.3-4.3"/>',
        "clear": '<path d="M7.5 7.5l9 9M16.5 7.5l-9 9"/>',
        "scroll": '<path d="M14 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-10z"/>'
                  '<path d="M14 3.5v5h5M8.5 13h7M8.5 16.5h4.5"/>',
        "add": '<path d="M12 5v14M5 12h14"/>',
        "addmany": '<path d="M4 6.5h11M4 11.5h11M4 16.5h7"/><path d="M17.5 13v7M14 16.5h7"/>',
        "edit": '<path d="M4.5 19.5l1-4.2L15.8 5a2.1 2.1 0 0 1 3 3L8.7 18.5z"/>'
                '<path d="M13.8 7l3 3"/>',
        "remove": '<path d="M4.5 6.5h15M9.5 6.5V4.5h5v2"/>'
                  '<path d="M6.5 6.5l.9 12.2a2 2 0 0 0 2 1.8h5.2a2 2 0 0 0 2-1.8l.9-12.2"/>'
                  '<path d="M10.2 10.5v6M13.8 10.5v6"/>',
        "restore": '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3L4.5 9"/><path d="M4.5 4.5V9H9"/>',
        "import": '<path d="M12 3.5v11M7.5 10l4.5 4.5 4.5-4.5"/>'
                  '<path d="M4.5 15.5v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3"/>',
        "export": '<path d="M12 14.5v-11M7.5 8l4.5-4.5 4.5 4.5"/>'
                  '<path d="M4.5 15.5v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3"/>',
    }

    def __init__(self):
        self.mode = "dark"
        self.colors = dict(self.PALETTES["dark"])
        self.fonts = {"ui": "", "display": "", "mono": ""}

    def __getitem__(self, key):
        """A colour of the mode in use, like theme["ink"]."""
        return self.colors[key]

    @property
    def is_dark(self):
        return self.colors["page"].lightness() < 128

    # Fonts

    def pick_fonts(self):
        """Choose the nicest fonts this computer has (call once a QApplication exists)."""
        families = set(QFontDatabase.families())

        def first(*names):
            return next((name for name in names if name in families), "")

        default = QApplication.font().family()
        self.fonts["ui"] = first("Segoe UI Variable Text", "Segoe UI", "Inter",
                                 "Helvetica Neue") or default
        self.fonts["display"] = first("Segoe UI Variable Display", "Segoe UI", "Inter",
                                      "Helvetica Neue") or self.fonts["ui"]
        self.fonts["mono"] = first("Cascadia Mono", "Consolas", "SF Mono", "Menlo",
                                   "DejaVu Sans Mono") or "monospace"

    def font(self, size, weight=QFont.Weight.Normal, family="ui"):
        result = QFont(self.fonts[family] or QApplication.font().family())
        result.setPointSizeF(size)
        result.setWeight(weight)
        return result

    # Modes

    def resolve(self, choice):
        """ "light" or "dark" for a choice of "light", "dark" or "system"."""
        if choice in self.PALETTES:
            return choice
        scheme = QGuiApplication.styleHints().colorScheme()
        return "light" if scheme == Qt.ColorScheme.Light else "dark"

    def apply(self, mode):
        """Switch to a mode and restyle the whole application."""
        self.mode = mode
        self.colors = dict(self.PALETTES[mode])
        app = QApplication.instance()
        app.setPalette(self.palette())
        values = {key: self.css(color) for key, color in self.colors.items()}
        app.setStyleSheet(self.STYLE_SHEET.substitute(
            values, display=self.fonts["display"] or self.fonts["ui"]))

    @staticmethod
    def css(color):
        return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha()})"

    def palette(self):
        """The mode as a Qt palette, for what the style sheet doesn't reach
        (menus, the calendar, message boxes)."""
        palette = QPalette()
        role = QPalette.ColorRole
        for name, key in (("Window", "page"), ("WindowText", "ink"), ("Base", "surface"),
                          ("AlternateBase", "page"), ("Text", "ink"), ("Button", "surface"),
                          ("ButtonText", "ink"), ("BrightText", "on_fill"),
                          ("Highlight", "accent"), ("HighlightedText", "on_fill"),
                          ("ToolTipBase", "surface"), ("ToolTipText", "ink"),
                          ("PlaceholderText", "ink2"), ("Link", "accent"),
                          ("Light", "surface"), ("Midlight", "grid"), ("Mid", "axis"),
                          ("Dark", "axis"), ("Shadow", "page")):
            palette.setColor(getattr(role, name), self.colors[key])
        for name in ("WindowText", "Text", "ButtonText"):
            palette.setColor(QPalette.ColorGroup.Disabled, getattr(role, name), self.colors["ink2"])
        return palette

    def style_frame(self, window):
        """A dark or light window frame to go with the mode (Windows 10 and 11)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            value = ctypes.c_int(1 if self.is_dark else 0)
            hwnd = ctypes.c_void_p(int(window.winId()))
            for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE, from 20H1 and before
                if not ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)):
                    break
        except (AttributeError, OSError, ValueError):
            pass

    # Icons

    def icon_pixmap(self, name, color, size=48):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
               f'stroke="{color.name()}" stroke-width="1.8" stroke-linecap="round" '
               f'stroke-linejoin="round">{self.ICONS[name]}</svg>')
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter)
        painter.end()
        return pixmap

    def icon(self, name, color="ink2", checked=None):
        """A line icon in one of the colours (and another when checked)."""
        icon = QIcon(self.icon_pixmap(name, self.colors[color]))
        if checked:
            icon.addPixmap(self.icon_pixmap(name, self.colors[checked]), QIcon.Mode.Normal,
                           QIcon.State.On)
        return icon

    def logo(self, size=64):
        """The app's mark: a card on an accent-blue tile."""
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.colors["accent"])
        painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.26, size * 0.26)
        glyph = self.icon_pixmap("decks", QColor("#ffffff"), size)
        inset = size * 0.18
        painter.drawPixmap(QRectF(inset, inset, size - 2 * inset, size - 2 * inset), glyph,
                           QRectF(glyph.rect()))
        painter.end()
        return pixmap

    def sharp_logo(self, size):
        """The logo drawn at twice the size, for a crisp label on high-DPI screens."""
        logo = self.logo(size * 2)
        logo.setDevicePixelRatio(2.0)
        return logo

    def chevron_pen(self, enabled=True):
        return QPen(self.colors["ink2"] if enabled else self.colors["axis"], 1.5,
                    Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


theme = Theme()


class Style(QProxyStyle):
    """Fusion, with thin chevrons for its arrows and a clear button in the
    theme's ink. Views whose PAINTS_OWN_ROWS is true get no row background
    from it (their delegate paints the whole row, selection included)."""

    CHEVRONS = {
        QStyle.PrimitiveElement.PE_IndicatorArrowDown: ((-1, -0.5), (0, 0.5), (1, -0.5)),
        QStyle.PrimitiveElement.PE_IndicatorArrowUp: ((-1, 0.5), (0, -0.5), (1, 0.5)),
        QStyle.PrimitiveElement.PE_IndicatorArrowLeft: ((0.5, -1), (-0.5, 0), (0.5, 1)),
        QStyle.PrimitiveElement.PE_IndicatorArrowRight: ((-0.5, -1), (0.5, 0), (-0.5, 1)),
    }

    def standardIcon(self, icon, option=None, widget=None):
        if icon == QStyle.StandardPixmap.SP_LineEditClearButton:
            return theme.icon("clear")
        return super().standardIcon(icon, option, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        if (element == QStyle.PrimitiveElement.PE_PanelItemViewRow
                and getattr(widget, "PAINTS_OWN_ROWS", False)):
            return
        shape = self.CHEVRONS.get(element)
        if shape is None:
            super().drawPrimitive(element, option, painter, widget)
            return
        center = QRectF(option.rect).center()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(theme.chevron_pen(bool(option.state & QStyle.StateFlag.State_Enabled)))
        painter.drawPolyline(QPolygonF([QPointF(center.x() + dx * 3.5, center.y() + dy * 3.5)
                                        for dx, dy in shape]))
        painter.restore()
