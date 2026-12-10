"""The main window: the sidebar, a header with the archetype, venue and period menus, and the
pages.

MainWindow is the controller. The pages, the sidebar, the settings and the
update runner send signals; it decides what happens (another page, an update,
other results, a new theme) and tells the views what to show.
"""

import collections
import os

from PySide6.QtCore import QByteArray, QSize, QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

from ..logs import LogFile
from ..mana import color_words
from ..recency import RecentDecks
from .bulkform import BulkMatchForm
from .choosedecks import ArchetypeDecksDialog
from .data import NameTaken, Results, Scope
from .deckforms import DeckExportForm, DeckImportForm
from .gamelog import GameLogDialog
from .matchform import MatchForm
from .pages import (CardStatsPage, DeckStatsPage, DeckViewPage, LogPage, MatchesPage,
                    OverviewPage, SettingsPage)
from .periods import PeriodMenu
from .pictures import CardPictures
from .printings import PrintingDialog
from .theme import theme
from .update import ScraperCommand, UpdateRunner
from .widgets import BusyBar, Button, Combo, ElidedLabel, HBox, SearchBox, Text, Toast, quietly
from .wording import nice_date, opponent_name, plural, their_deck_text, tip_text


class Sidebar(QFrame):
    """The column on the left: the app's name, a button per page, Update
    results, and how fresh the results are."""

    page_chosen = Signal(str)
    update_clicked = Signal()

    def __init__(self, top_pages, bottom_pages):
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(224)
        self.running = False
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 20, 14, 18)
        box.setSpacing(4)
        self.logo = QLabel()
        self.logo.setFixedSize(34, 34)
        names = QWidget()
        stack = QVBoxLayout(names)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(0)
        stack.addWidget(Text("MTGO", "brand"))
        stack.addWidget(Text("Match history", "small"))
        box.addWidget(HBox(self.logo, names, None, spacing=10))
        box.addSpacing(24)
        self.nav = {}
        for page in top_pages:
            box.addWidget(self.nav_button(page))
        box.addStretch(1)
        for page in bottom_pages:
            box.addWidget(self.nav_button(page))
        box.addSpacing(16)
        self.update_button = Button()
        self.update_button.setMinimumHeight(40)
        self.update_button.setIconSize(QSize(18, 18))
        self.update_button.clicked.connect(self.update_clicked.emit)
        box.addWidget(self.update_button)
        box.addSpacing(6)
        self.status = Text("", "small", wrap=True)
        box.addWidget(self.status)

    def nav_button(self, page):
        button = Button(f"  {page.title}", "nav")
        button.setCheckable(True)
        button.setAutoExclusive(True)
        button.setIconSize(QSize(18, 18))
        button.setMinimumHeight(38)
        button.clicked.connect(lambda _=False, key=page.key: self.page_chosen.emit(key))
        self.nav[page.key] = button
        return button

    def set_page(self, key):
        self.nav[key].setChecked(True)

    def set_running(self, running):
        self.running = running
        self.update_button.setText("  Stop updating" if running else "  Update results")
        self.update_button.setIcon(theme.icon("stop", "ink") if running
                                   else theme.icon("refresh", "on_fill"))
        self.update_button.set_kind("" if running else "primary")

    def set_status(self, text):
        self.status.setText(text)

    def restyle(self):
        for key, button in self.nav.items():  # each page has an icon of its name
            button.setIcon(theme.icon(key, "ink2", "accent"))
        self.logo.setPixmap(theme.sharp_logo(34))
        self.set_running(self.running)


class Header(QWidget):
    """The top of the page: its title and note, the page's own buttons if it
    has any (add_actions), and the menus that pick what the data pages show:
    the deck, where the matches were played (only when the results have
    matches played online and on paper) and the period."""

    deck_chosen = Signal(str)  # a deck's name, "" for every deck
    venue_chosen = Signal(str)  # "online", "paper", or "" for both
    period_chosen = Signal(int)  # how many days back it goes, 0 for all time
    range_chosen = Signal(object, object)  # a range of days of your own: its first and last

    def __init__(self):
        super().__init__()
        titles = QWidget()
        stack = QVBoxLayout(titles)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(2)
        self.title = Text("", "title")
        self.note = ElidedLabel("", "muted")  # shortened when the menus leave it too little room
        stack.addWidget(self.title)
        stack.addWidget(self.note)
        self.deck = Combo()
        self.deck.setMinimumContentsLength(18)
        self.deck.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.deck.setToolTip("Which archetype the overview and the matches are of")
        self.find = SearchBox("Find an archetype")
        self.find.setToolTip("Type part of an archetype's name to pick it")
        self.find.chosen.connect(self.deck_chosen.emit)
        self.venue = Combo(Scope.VENUES)
        self.venue.setMinimumWidth(176)
        self.venue.setToolTip("Which matches count: those played online, those on paper, or both")
        self.has_venues = False  # whether the results have matches of both, to pick from
        self.wants_find = False  # whether the page has the archetype search, room allowing
        self.period = PeriodMenu()
        self.page_actions = []  # each page's buttons (Page.actions), shown with the page
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(titles, 1)
        row.addWidget(self.find, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.deck, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.venue, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.period, 0, Qt.AlignmentFlag.AlignVCenter)
        self.deck.currentIndexChanged.connect(
            lambda _: self.deck_chosen.emit(self.deck.currentData() or ""))
        self.venue.currentIndexChanged.connect(
            lambda _: self.venue_chosen.emit(self.venue.currentData() or ""))
        self.period.days_chosen.connect(self.period_chosen.emit)
        self.period.range_chosen.connect(self.range_chosen.emit)

    def add_actions(self, widget):
        """Have a page's buttons beside the title, shown with the page."""
        self.layout().insertWidget(1 + len(self.page_actions), widget, 0,
                                   Qt.AlignmentFlag.AlignVCenter)
        self.page_actions.append(widget)
        widget.hide()

    def show_scope(self, scope):
        """The menus as the scope has them: its period, the decks it lists and
        the one picked."""
        self.period.show_scope(scope)
        venue = max(0, self.venue.findData(scope.venue))
        if self.venue.currentIndex() != venue:
            quietly(self.venue, lambda: self.venue.setCurrentIndex(venue))
        self.has_venues = scope.has_venues

        def fill():
            self.deck.clear()
            self.deck.addItem("All archetypes", "")
            for deck in scope.menu_decks:
                self.deck.add_item(f"{deck.name}  ({deck.count})", deck.name, deck.colors)
            self.deck.setCurrentIndex(max(0, self.deck.findData(scope.deck.name))
                                      if scope.deck else 0)
        quietly(self.deck, fill)
        decks = scope.menu_decks
        self.find.set_names([deck.name for deck in decks], {deck.name: deck.colors for deck in decks})

    def show_page(self, page):
        self.title.setText(page.title)
        note = page.note()
        self.note.setText(note)
        self.note.setToolTip(tip_text(note))
        self.period.setVisible(page.shows_period)
        self.venue.setVisible(page.shows_period and self.has_venues)
        self.deck.setVisible(page.shows_deck and self.deck.count() > 1)
        self.wants_find = page.shows_deck and self.deck.count() > 2  # worth finding among
        for widget in self.page_actions:
            widget.setVisible(widget is page.actions)
        self.fit()

    def fit(self):
        """Show the archetype search while there's room for it beside the
        menus (the archetype menu lists the same archetypes)."""
        if not self.wants_find:
            self.find.hide()
            return
        menus = [menu for menu in [self.deck, self.venue, self.period] + self.page_actions
                 if not menu.isHidden()]
        spacing = self.layout().spacing()
        needed = (self.title.minimumSizeHint().width() + self.find.sizeHint().width()
                  + sum(menu.minimumSizeHint().width() for menu in menus)
                  + spacing * (len(menus) + 1))
        self.find.setVisible(needed <= self.width())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def restyle(self):
        self.find.restyle()


class MainWindow(QMainWindow):
    """The window, and what ties its parts together."""

    TITLE = "MTGO Match History"
    # pages that are views of the deck stats page now, as settings from before have them
    OLD_PAGES = {"decks": DeckStatsPage.STATS, "cardstats": DeckStatsPage.STATS,
                 "deckview": DeckStatsPage.LIST}

    def __init__(self, workspace, settings):
        super().__init__()
        self.workspace, self.settings = workspace, settings
        self.runner = UpdateRunner(self)
        self.run_out = ""  # the results folder the running update writes
        self.old_ids = set()  # the matches in it before, to count the new ones
        self.closing = False
        self.page = None  # the key of the page shown
        self.update_again = False  # whether to update once the update running is done
        self.waiting_for = ""  # a deck you imported, until an update has counted it
        self.waiting_for_lands = False  # lands to remove, until an update says which cards are
        # where a deck list's file is opened from or saved to
        self.deck_folder = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation)
        self.setWindowTitle(self.TITLE)
        self.setMinimumSize(1120, 700)
        theme.apply(theme.resolve(settings["theme"]))
        # cards' printings and pictures, from Scryfall, kept in the results folder
        self.pictures = CardPictures(workspace.results_folder(settings["out"]))
        self.build()
        self.connect_signals()
        self.restyle()
        self.results = Results(workspace.results_folder(settings["out"]))
        self.scope = None
        self.refresh_pages()
        self.show_page(settings["page"])
        self.restore_size()
        theme.style_frame(self)
        self.add_shortcuts()

    # Building

    def build(self):
        nonlands = self.settings["faced_nonlands"]
        self.overview = OverviewPage(nonlands)
        self.matches = MatchesPage()
        self.card_stats = CardStatsPage(self.pictures, nonlands)  # the deck stats' views
        self.deck_view = DeckViewPage(self.pictures, self.settings["deck_view"])
        self.deck_stats = DeckStatsPage(self.card_stats, self.deck_view,
                                        DeckStatsPage.VIEWS.index(self.settings["deck_stats_view"]))
        self.log = LogPage()
        self.settings_page = SettingsPage(self.settings, self.workspace)
        self.data_pages = [self.overview, self.deck_stats, self.matches]
        tools = [self.log, self.settings_page]
        self.pages = {page.key: page for page in self.data_pages + tools}
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.sidebar = Sidebar(self.data_pages, tools)
        layout.addWidget(self.sidebar)
        content = QWidget()
        layout.addWidget(content, 1)
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.busy = BusyBar()
        column.addWidget(self.busy)
        inner = QVBoxLayout()
        inner.setContentsMargins(28, 16, 28, 24)
        inner.setSpacing(18)
        column.addLayout(inner, 1)
        self.header = Header()
        for page in self.pages.values():
            if page.actions is not None:
                self.header.add_actions(page.actions)
        inner.addWidget(self.header)
        self.stack = QStackedWidget()
        for page in self.pages.values():
            self.stack.addWidget(page)
        inner.addWidget(self.stack, 1)
        self.toast = Toast(content)

    def connect_signals(self):
        self.sidebar.page_chosen.connect(self.show_page)
        self.sidebar.update_clicked.connect(self.update_clicked)
        self.overview.update_requested.connect(self.start_update)
        self.overview.lands_wanted.connect(self.update_for_lands, Qt.ConnectionType.QueuedConnection)
        self.overview.nonlands_changed.connect(lambda on: self.settings.set("faced_nonlands", on))
        self.matches.log_requested.connect(self.show_game_log)
        # queued: a change redraws the match panel, buttons and drop-down and all, so it's
        # made once their signals are over
        queued = Qt.ConnectionType.QueuedConnection
        self.matches.archetype_chosen.connect(self.set_archetype, queued)
        self.matches.add_requested.connect(self.add_match, queued)
        self.matches.bulk_add_requested.connect(self.add_matches, queued)
        self.matches.edit_requested.connect(self.edit_match, queued)
        self.matches.remove_requested.connect(self.remove_match, queued)
        self.matches.restore_requested.connect(self.restore_match, queued)
        self.deck_stats.view_changed.connect(self.deck_stats_view_changed)
        self.deck_view.printing_requested.connect(self.pick_printing, queued)
        self.deck_view.foil_requested.connect(self.set_foil, queued)
        self.deck_view.retry_requested.connect(self.retry_scryfall)
        self.deck_view.update_requested.connect(self.start_update)
        self.deck_view.scryfall_requested.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.deck_view.mode_chosen.connect(lambda mode: self.settings.set("deck_view", mode))
        self.deck_view.note_changed.connect(self.update_header)
        self.deck_view.import_requested.connect(self.import_deck, queued)
        self.deck_view.export_requested.connect(self.export_deck, queued)
        self.deck_view.remove_requested.connect(self.remove_imported_deck, queued)
        self.pictures.card_changed.connect(self.deck_view.card_changed)
        self.pictures.picture_ready.connect(self.deck_view.picture_ready)
        self.card_stats.deck_requested.connect(self.show_in_deck_view)
        self.card_stats.update_requested.connect(self.start_update)
        self.card_stats.note_changed.connect(self.update_header)
        self.card_stats.rename_requested.connect(self.rename_deck, queued)
        self.card_stats.choose_decks.connect(self.choose_archetype_decks, queued)
        self.card_stats.matches_requested.connect(self.show_matches_with)
        self.card_stats.nonlands_changed.connect(
            lambda on: self.settings.set("faced_nonlands", on))
        self.card_stats.lands_wanted.connect(self.update_for_lands, queued)
        self.pictures.card_changed.connect(self.card_stats.card_changed)
        self.pictures.picture_ready.connect(self.card_stats.picture_ready)
        self.pictures.progress.connect(self.deck_view.show_progress)
        self.settings_page.open_folder_requested.connect(self.open_results_folder)
        self.header.period_chosen.connect(self.settings.set_period)
        self.header.range_chosen.connect(
            lambda first, last: self.settings.set_period(Scope.CUSTOM, (first, last)))
        self.header.venue_chosen.connect(lambda venue: self.settings.set("venue", venue))
        self.header.deck_chosen.connect(lambda name: self.settings.set("deck", name))
        self.settings.changed.connect(self.setting_changed)
        self.runner.output.connect(self.log.add)
        self.runner.progress.connect(self.sidebar.set_status)
        self.runner.finished.connect(self.update_finished)
        self.runner.failed_to_start.connect(self.update_failed_to_start)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.system_theme_changed)

    def add_shortcuts(self):
        for keys, action in (("F5", self.start_update), ("Ctrl+R", self.start_update),
                             ("Ctrl+F", self.find_matches)):
            QShortcut(QKeySequence(keys), self).activated.connect(action)
        for i, key in enumerate(self.pages, 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self).activated.connect(
                lambda key=key: self.show_page(key))

    def restore_size(self):
        saved = self.settings["geometry"]
        if saved and self.restoreGeometry(QByteArray.fromBase64(saved.encode("ascii"))):
            return
        screen = QGuiApplication.primaryScreen().availableGeometry()
        width = min(1440, int(screen.width() * 0.92))
        height = min(920, int(screen.height() * 0.9))
        self.resize(width, height)
        self.move(screen.x() + (screen.width() - width) // 2,
                  screen.y() + (screen.height() - height) // 2)

    # Settings and theme

    def setting_changed(self, key):
        if key == "theme":
            self.apply_theme()
        elif key == "out":
            self.load_results(self.workspace.results_folder(self.settings["out"]))
        elif key in ("period_days", "deck", "venue", "recent_months"):
            self.refresh_pages()
        elif key == "faced_nonlands":  # one switch was flipped: the other says the same
            on = self.settings[key]
            self.overview.set_nonlands(on)
            self.card_stats.set_nonlands(on)

    def apply_theme(self):
        theme.apply(theme.resolve(self.settings["theme"]))
        theme.style_frame(self)
        self.restyle()
        self.refresh_pages()
        for widget in QApplication.allWidgets():
            widget.update()

    def system_theme_changed(self, *_):
        if self.settings["theme"] == "system":
            self.apply_theme()

    def restyle(self):
        self.sidebar.restyle()
        self.header.restyle()
        for page in self.pages.values():
            page.restyle()
        self.setWindowIcon(QIcon(theme.logo(64)))

    # Pages and what they show

    def show_page(self, key):
        if key in self.OLD_PAGES:
            self.deck_stats.show_view(self.OLD_PAGES[key])
            key = self.deck_stats.key
        if key not in self.pages:
            key = "overview"
        self.page = key
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.sidebar.set_page(key)
        self.update_header()
        self.settings.set("page", key)

    def update_header(self):
        if self.page is None:
            return
        self.header.show_page(self.pages[self.page])

    def refresh_pages(self):
        s = self.settings
        self.scope = Scope(self.results, s["period_days"], s["deck"],
                           RecentDecks(s["recent_months"]), s["venue"], s.period_span())
        for page in self.data_pages:
            page.refresh(self.scope)
        self.header.show_scope(self.scope)
        self.update_header()
        self.sidebar.set_status(self.results.status())

    def load_results(self, folder, results=None):
        """Show the results in a folder (results, if given, read from it already)."""
        self.results = results if results is not None else Results(folder)
        if os.path.normcase(os.path.abspath(folder)) != os.path.normcase(
                os.path.abspath(self.pictures.folder)):
            self.pictures.set_folder(folder)  # its Scryfall cache and picks are kept there
        self.refresh_pages()
        if self.results.problems:
            self.toast.show_message("Couldn't read all of the results: "
                                    + "; ".join(self.results.problems))

    def show_deck_matches(self, name):
        self.matches.clear_filters()
        self.settings.set("deck", name)  # the pages show that deck from now on
        self.show_page("matches")

    def show_matches_with(self, name, words):
        """The matches page: an archetype's matches, those with words in them
        (an opponent's card or archetype) if any."""
        self.matches.search_for(words)
        self.settings.set("deck", name)  # the pages show that deck from now on
        self.show_page("matches")

    def deck_stats_view_changed(self, view):
        self.settings.set("deck_stats_view", DeckStatsPage.VIEWS[view])
        self.update_header()

    def find_matches(self):
        self.show_page("matches")
        self.matches.focus_search()

    def rename_deck(self, name, typed):
        """Call one of your decks by the name typed from now on ("" for the
        one it had before you gave it one); every page has it at once."""
        try:
            now = self.results.rename_deck(name, typed)
        except NameTaken as exc:
            self.toast.show_message(f"You already have an archetype called {exc.name}")
            self.card_stats.rename_again(typed)
            return
        except KeyError:
            return  # the results were read again since, without that deck
        except (OSError, ValueError) as exc:
            self.cant_save("the archetype's name", self.results.given_names.path, exc)
            return
        back = now == self.results.default_name(name)  # its own name again
        self.follow_archetype(name, now)
        self.load_results(self.results.folder)
        self.toast.show_message(f"{name} goes by {now} again" if back else
                                f"{name} is called {now} now")

    def follow_archetype(self, old, new):
        """Have the pages and the archetype menu go on showing an archetype
        that's called new once the results are read again."""
        if not new or new == old:
            return
        self.deck_view.deck_renamed(old, new)
        self.card_stats.deck_renamed(old, new)
        if self.settings["deck"] == old:  # the menu keeps it, by its new name
            blocked = self.settings.blockSignals(True)  # the pages wait for the new results
            try:
                self.settings.set("deck", new)
            finally:
                self.settings.blockSignals(blocked)

    def choose_archetype_decks(self, name):
        """Pick which of your decks count toward an archetype, and count them
        so from now on; every page has it at once."""
        results = self.results
        before = results.archetype_decks(name)
        if not before:
            return  # the results were read again since, without it
        chosen = self.ask_archetype_decks(name)
        if chosen is None or set(chosen) == set(before):
            return
        try:
            results.set_archetype_decks(name, chosen)
        except KeyError:
            return
        except (OSError, ValueError) as exc:
            self.cant_save("which decks count toward it", results.chosen.path, exc)
            return
        joined = [deck for deck in chosen if deck not in before]
        left = [deck for deck in before if deck not in chosen]
        fresh = Results(results.folder)
        now = fresh.archetype_holding(chosen)
        self.follow_archetype(name, now)
        self.load_results(results.folder, fresh)
        parts = []
        if joined:
            parts.append(f"{plural(len(joined), 'deck')} joined")
        if left:
            parts.append(f"{plural(len(left), 'deck')} left, each an archetype of its own"
                         if len(left) > 1 else f"{left[0]} left, an archetype of its own")
        self.toast.show_message(f"{now or name}: " + "; ".join(parts))

    def ask_archetype_decks(self, name):
        """The names of the decks picked to count toward an archetype, or None."""
        results = self.results
        played = collections.Counter(m.your_list for m in results.matches if m.your_list)
        info = results.deck_info(name)
        dialog = ArchetypeDecksDialog(self, name, results.saved_decks(),
                                      results.archetype_decks(name), played,
                                      info.archetype if info else "")
        return dialog.chosen if dialog.exec() == QDialog.DialogCode.Accepted else None

    def show_in_deck_view(self, archetype, deck, card):
        """The deck stats' decklist, showing one of an archetype's decks (""
        for the one played last) with a card of it picked ("" for none)."""
        if self.deck_view.show_deck(archetype, deck, card):
            self.deck_stats.show_view(DeckStatsPage.LIST, follow=False)
            self.show_page(self.deck_stats.key)

    # Cards' printings

    def pick_printing(self, name):
        """Have a card show another printing, picked from all of its printings."""
        dialog = PrintingDialog(self, self.pictures, name)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        choice = dialog.choice
        try:
            self.pictures.pick(name, choice)
            if dialog.foil != self.pictures.picks.is_foil(name):
                self.pictures.set_foil(name, dialog.foil)
        except (OSError, ValueError) as exc:
            self.cant_keep_printing(exc)
            self.deck_view.card_changed(name)
            return
        self.deck_view.card_changed(name)
        foil = " in foil" if self.pictures.foiled(name) else ""
        self.toast.show_message(f"{name} shows its {choice.set_name} printing{foil} now"
                                if choice is not None else
                                f"{name} shows its newest printing{foil} now")

    def set_foil(self, name, on):
        """Show a card in foil from now on, or not."""
        try:
            self.pictures.set_foil(name, on)
        except (OSError, ValueError) as exc:
            self.cant_keep_printing(exc)
            self.deck_view.card_changed(name)  # its switch as it was
            return
        self.toast.show_message(f"{name} shows in foil now" if on else
                                f"{name} shows without foil now")

    def cant_keep_printing(self, exc):
        hint = ("\n\nIf it's open in another program, close it and try again."
                if isinstance(exc, PermissionError) else "")
        QMessageBox.warning(self, self.TITLE, "Couldn't keep what you picked in "
                            f"{self.pictures.picks.path}:\n{exc}{hint}")

    def retry_scryfall(self):
        """Try Scryfall again for what it couldn't send."""
        self.pictures.retry()
        self.deck_view.ask_again()

    # Changing matches (the changes are saved beside the results; see edits)

    def set_archetype(self, match_id, name, colors=""):
        """Count a match's opponent as the archetype picked ("" for the one
        found); one you added, with their deck's colors as you said them."""
        match = self.results.by_id.get(match_id)
        if match is None:
            return  # the results were read again since, without that match
        before = match.added
        try:
            match = self.results.set_archetype(match_id, name, colors)
        except KeyError:
            return
        except (OSError, ValueError) as exc:
            self.cant_save("their deck's archetype", self.results.store_path(match), exc)
            return
        self.refresh_pages()
        theirs = their_deck_text(match.opponent)
        after = match.added
        if (before is not None and after is not None and match.opp_archetype
                and after.opp_archetype == before.opp_archetype):  # the same name: new colors
            said = color_words(after.opp_colors)
            self.toast.show_message(f"{theirs} is {said} now" if said
                                    else f"{theirs} has no colors said now")
        elif match.manual_archetype:
            self.toast.show_message(f"{theirs} counts as {match.manual_archetype} now")
        elif match.added_by_you:
            self.toast.show_message(f"{theirs} has no archetype now")
        else:
            self.toast.show_message(f"{theirs} is back to "
                                    f"{match.found_archetype or 'no archetype'}, as found")

    def add_match(self):
        added = self.ask_for_match()
        if added is not None:
            self.save_match(added, new=True)

    def edit_match(self, match):
        if match.added is None or match.match_id not in self.results.by_id:
            return
        added = self.ask_for_match(match)
        if added is not None:
            self.save_match(added, new=False)

    def ask_for_match(self, match=None):
        """What the match form is filled in with: a new AddedMatch, or match's
        changed; None if it's cancelled."""
        deck = self.scope.deck.key if self.scope and self.scope.deck else ""
        form = MatchForm(self, self.results, match, deck)
        return form.match() if form.exec() == QDialog.DialogCode.Accepted else None

    def save_match(self, added, new=True):
        """Save a match you added, or a change to one, and show it."""
        try:
            match = self.results.add_match(added) if new else self.results.update_match(added)
        except KeyError:
            return
        except (OSError, ValueError) as exc:
            self.cant_save("the match", self.results.added.path, exc)
            return
        self.refresh_pages()
        shown = self.matches.show_saved(match.match_id)
        text = (f"{'Added' if new else 'Saved'} your match against "
                f"{opponent_name(match.opponent)}")
        self.toast.show_message(text if shown else
                                f"{text}. The menus at the top leave it out.")

    def add_matches(self):
        """Add several matches at once (the rounds of an event, say), from
        the form for them, and show the last."""
        deck = self.scope.deck.key if self.scope and self.scope.deck else ""
        form = BulkMatchForm(self, self.results, deck)
        if form.exec() != QDialog.DialogCode.Accepted or not form.matches():
            return
        try:
            matches = self.results.add_matches(form.matches())
        except (OSError, ValueError) as exc:
            self.cant_save("the matches", self.results.added.path, exc)
            return
        self.refresh_pages()
        shown = self.matches.show_saved(matches[-1].match_id)
        text = f"Added {plural(len(matches), 'match')}"
        self.toast.show_message(text if shown else f"{text}. The menus at the top leave them out.")

    def remove_match(self, match):
        """Take a match out of every figure, once you've said so: one you
        added is deleted, one from a log can be put back."""
        if match.match_id not in self.results.by_id:
            return
        when = nice_date(match.when) or match.date
        if match.added_by_you:
            asked = self.confirm(
                f"Delete your match against {match.opponent_text} on {when}?\n\nThis match "
                "didn't come from a game log, so there's no copy to restore it from. This can't "
                "be undone.", "Delete")
        else:
            asked = self.confirm(
                f"Remove your match against {match.opponent_text} on {when}?\n\nIt won't count "
                "in your stats anymore. You can put it back any time: on the Matches page, pick "
                "“Removed by you” in the results menu.", "Remove")
        if not asked:
            return
        self.matches.table.keep_place()
        try:
            self.results.remove_match(match.match_id)
        except KeyError:
            return
        except (OSError, ValueError) as exc:
            path = (self.results.added.path if match.added_by_you
                    else self.results.removed_matches.path)
            self.cant_save("the change", path, exc)
            return
        self.refresh_pages()
        self.toast.show_message(f"{'Deleted' if match.added_by_you else 'Removed'} your match "
                                f"against {match.opponent_text}")

    def restore_match(self, match):
        """Have a match you removed count again."""
        self.matches.table.keep_place()
        try:
            self.results.restore_match(match.match_id)
        except KeyError:
            return  # the results were read again since, without it
        except (OSError, ValueError) as exc:
            self.cant_save("the change", self.results.removed_matches.path, exc)
            return
        self.refresh_pages()
        self.toast.show_message(f"Put back your match against {match.opponent_text}")

    # Decks you import, and lists you export

    def import_deck(self):
        """Import a deck list as a deck of yours, from the form for it, and
        update the results so it counts (the deck view shows it then)."""
        formats = self.results.format_names()
        shown = self.deck_view.deck_list
        if shown is not None and shown.format:  # the format of the deck shown first
            formats = [shown.format] + [name for name in formats if name != shown.format]
        form = DeckImportForm(self, self.results.list_names(), formats, self.deck_folder)
        accepted = form.exec() == QDialog.DialogCode.Accepted
        self.deck_folder = form.folder
        if not accepted:
            return
        deck = form.deck()
        try:
            self.results.import_deck(deck)
        except (OSError, ValueError) as exc:
            self.cant_save("the deck", self.results.imported.path, exc)
            return
        self.waiting_for = deck.name
        self.toast.show_message(f"Imported {deck.name}. Updating the results to count it…")
        self.update_decks()

    def export_deck(self):
        """Show the list of the deck the deck view shows, to copy or save."""
        deck_list = self.deck_view.deck_list
        if deck_list is None:
            return
        form = DeckExportForm(self, deck_list, self.deck_folder)
        form.exec()
        self.deck_folder = form.folder

    def remove_imported_deck(self, name):
        """Remove a deck you imported, once you've said so, and update the
        results without it."""
        if not self.results.is_imported(name) or not self.confirm(
                f"Remove {name}, the deck you imported?\n\nThe update this starts leaves it "
                "out of your decks. The matches you added with it stay.", "Remove"):
            return
        try:
            self.results.delete_imported_deck(name)
        except KeyError:
            return
        except (OSError, ValueError) as exc:
            self.cant_save("the change", self.results.imported.path, exc)
            return
        if self.waiting_for == name:
            self.waiting_for = ""
        self.toast.show_message(f"Removed {name}. Updating the results…")
        self.update_decks()

    def update_decks(self):
        """Update the results after a change to your decks: now, or if an update
        is running (it may have read them already), once it's done."""
        if self.runner.running:
            self.update_again = True
        else:
            self.start_update()

    def deck_news(self):
        """What a finished update did with the deck you imported, for the toast;
        "" if you didn't import one."""
        name, self.waiting_for = self.waiting_for, ""
        if not name:
            return ""
        deck = self.results.deck_lists.deck_with(name)
        if deck is None:
            return f"Kept {name}, but the update couldn't count it. The Log says why."
        if deck == name:
            return f"{name} is in your decks now"
        return f"{name} counts toward {deck} now"

    def update_for_lands(self):
        """Update the results so they say which cards are lands (results from
        before cards.csv don't), for the opponents' cards to leave them out:
        now, or if an update is running, with it (it writes cards.csv too)."""
        self.waiting_for_lands = True
        self.overview.lands_asked()  # every Remove lands switch shows on meanwhile
        self.card_stats.lands_asked()
        if self.runner.running:
            self.toast.show_message("The lands go once this update is done")
            return
        self.start_update()
        if self.runner.running:
            self.toast.show_message("Updating the results to tell the lands apart…")

    def lands_news(self):
        """What a finished update did for the lands you asked to remove, for the
        toast; "" if you didn't ask."""
        wanted, self.waiting_for_lands = self.waiting_for_lands, False
        if not wanted:
            return ""
        if self.results.card_kinds.known:
            return "Removed the lands from your opponents' cards"
        return "The update couldn't tell the lands apart. The Log says why."

    def confirm(self, question, action):
        """Ask before a change; whether to go ahead with it."""
        box, go = self.question_box(question, action)
        box.exec()
        return box.clickedButton() is go

    def question_box(self, question, action):
        """A box asking a question, with Cancel (the default) and a button that
        does it: (the box, that button)."""
        box = QMessageBox(QMessageBox.Icon.Question, self.TITLE, question,
                          QMessageBox.StandardButton.Cancel, self)
        go = box.addButton(action, QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return box, go

    def cant_save(self, what, path, exc):
        """Say a change couldn't be saved, and show the match as it was."""
        hint = ("\n\nIf it's open in another program, close it and try again."
                if isinstance(exc, PermissionError) else "")
        QMessageBox.warning(self, self.TITLE, f"Couldn't save {what} in {path}:\n{exc}{hint}")
        self.matches.table.place = None
        self.matches.show_match(self.matches.table.selected())  # as it was

    def show_game_log(self, match):
        path = self.results.log_path(match)
        if path is None:
            QMessageBox.information(
                self, self.TITLE, f"This match's log isn't on this computer any more:\n"
                f"{match.log_file}\n\nTurn on “Back up raw logs” in Settings to keep a copy "
                "of every log.")
            return
        try:
            lines = LogFile(path).readable_lines()
        except OSError as exc:
            QMessageBox.warning(self, self.TITLE, f"Couldn't read {path}:\n{exc}")
            return
        GameLogDialog(self, match, lines).show()

    def open_results_folder(self):
        folder = self.workspace.results_folder(self.settings["out"])
        if not os.path.isdir(folder):
            QMessageBox.information(self, self.TITLE, f"{folder} doesn't exist yet. Press "
                                    "Update results to make it.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # Updating

    def set_running(self, running):
        self.sidebar.set_running(running)
        self.overview.set_running(running)
        if running:
            self.busy.start()
        else:
            self.busy.stop()

    def update_clicked(self):
        if self.runner.running:
            self.runner.stop()
        else:
            self.start_update()

    def start_update(self):
        if self.runner.running:
            return
        command = ScraperCommand(self.settings, self.workspace)
        if command.problem:
            self.show_page("settings")
            QMessageBox.warning(self, self.TITLE, command.problem)
            return
        self.settings.save()
        self.run_out = command.out
        same = os.path.normcase(command.out) == os.path.normcase(self.results.folder)
        self.old_ids = {m.match_id for m in self.results.matches} if same else set()
        self.log.begin(command.text())
        self.set_running(True)
        self.sidebar.set_status("Reading your MTGO logs…")
        self.runner.start(command)

    def update_failed_to_start(self, python):
        self.set_running(False)
        self.sidebar.set_status(self.results.status())
        QMessageBox.warning(self, self.TITLE, f"Couldn't start Python to run "
                            f"{self.workspace.SCRAPER}:\n{python}")

    def update_finished(self, outcome):
        self.set_running(False)
        again, self.update_again = self.update_again, False  # only after one that succeeded
        if self.closing:
            return
        if outcome.stopped:
            self.log.add("\nStopped.\n")
            self.load_results(self.run_out)
            self.toast.show_message("Update stopped")
        elif outcome.succeeded:
            if self.waiting_for:
                self.deck_view.expect(self.waiting_for)
            self.load_results(self.run_out)
            if again:  # your decks changed while it ran
                self.start_update()
                return
            deck, lands = self.deck_news(), self.lands_news()  # both done with, said or not
            self.toast.show_message(deck or lands or self.update_news())
        else:
            self.sidebar.set_status(self.results.status())
            self.show_page("log")
            QMessageBox.warning(self, "The update didn't finish", outcome.failure_message())
            if outcome.needs_user_name:
                self.show_page("settings")
                self.settings_page.user.setFocus()
                self.settings_page.user.selectAll()

    def update_news(self):
        """What a finished update found, for the toast."""
        if not self.old_ids:
            return f"Updated: {plural(len(self.results.matches), 'match')}"
        new = len({m.match_id for m in self.results.matches} - self.old_ids)
        return "Updated: " + (plural(new, "new match") if new else "no new matches")

    # Qt events

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.toast.isVisible():
            self.toast.place()

    def closeEvent(self, event):
        if self.runner.running:
            answer = QMessageBox.question(self, self.TITLE, "An update is still running. Stop it "
                                          "and quit?")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.closing = True
            self.runner.stop(wait_ms=3000)
        self.settings.set("geometry", bytes(self.saveGeometry().toBase64()).decode("ascii"))
        self.settings.save()
        self.pictures.stop()
        event.accept()
