"""The settings page: the scraper's options, where files are, and the theme.

It edits the Settings it's given and shows them as they change, whoever
changes them; what the window does about a change is up to the window."""

import os

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QSlider,
                               QVBoxLayout, QWidget)

from ..theme import theme
from ..widgets import Button, Card, Combo, DateEdit, HBox, ScrollPane, Text, Toggle, quietly
from .base import Page


class SettingsPage(Page):
    key, title = "settings", "Settings"
    fixed_note = "How Update results reads your logs, and how this window looks"
    open_folder_requested = Signal()

    THEMES = [("Follow the system", "system"), ("Dark", "dark"), ("Light", "light")]
    DATE = "yyyy-MM-dd"

    def __init__(self, settings, workspace):
        super().__init__()
        self.settings, self.workspace = settings, workspace
        self.show_value = {}  # setting -> what shows a new value of it
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        scroll = ScrollPane()
        layout.addWidget(scroll)
        outer = QHBoxLayout(scroll.body)
        outer.setContentsMargins(0, 0, 6, 0)
        holder = QWidget()
        holder.setMaximumWidth(880)
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(16)
        outer.addWidget(holder, 1)
        outer.addStretch(0)
        for card in (self.reading_card(), self.files_card(), self.look_card()):
            column.addWidget(card)
        column.addStretch(1)
        settings.changed.connect(self.setting_changed)

    # The cards

    def reading_card(self):
        s = self.settings
        card = Card("Reading your logs")
        form = self.form(card)
        self.user = self.line_edit("user", "Found from your logs")
        self.add(form, 0, "Your MTGO name", self.user,
                 "Leave it blank and the player in the most matches counts as you.")
        self.since_on = Toggle(s["since_on"])
        self.since = DateEdit()
        self.since.setMinimumWidth(150)
        date = QDate.fromString(s["since"], self.DATE)
        self.since.setDate(date if date.isValid() else QDate.currentDate().addMonths(-3))
        self.since.setEnabled(s["since_on"])
        self.since_on.toggled.connect(self.since_toggled)
        self.since.dateChanged.connect(lambda day: s.set("since", day.toString(self.DATE)))
        self.show_value["since_on"] = self.show_since
        self.show_value["since"] = self.show_since
        self.add(form, 1, "Only matches since", HBox(self.since_on, self.since, None),
                 "Off: every match in your logs.")
        self.bundle = QSlider(Qt.Orientation.Horizontal)
        self.bundle.setRange(0, 100)
        self.bundle.setPageStep(5)
        self.bundle.setValue(s["bundle"])
        self.bundle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bundle_value = Text(f"{s['bundle']}%")
        self.bundle_value.setMinimumWidth(44)
        self.bundle.valueChanged.connect(lambda value: s.set("bundle", value))
        self.show_value["bundle"] = self.show_bundle
        self.add(form, 2, "Group similar decks", HBox(self.bundle, self.bundle_value),
                 "Decks whose main decks share more than this much of their cards count toward "
                 "one archetype, so re-imports and small edits of a list add up under one name. "
                 "The decks you chose for an archetype yourself (Choose decks, on the Deck stats "
                 "page) stay in it.")
        self.archetypes = self.toggle("archetypes")
        self.add(form, 3, "Name archetypes", HBox(self.archetypes, None),
                 "Names your decks and your opponents' by the archetypes in MTGOFormatData, "
                 "the community's list on GitHub. It downloads them to the results folder at "
                 "most once a day; nothing about you is sent.")
        self.backup = self.toggle("backup")
        self.add(form, 4, "Back up raw logs", HBox(self.backup, None),
                 "Copies MTGO's logs into the results folder too. A clean reinstall of MTGO "
                 "deletes them.")
        return card

    def files_card(self):
        card = Card("Files")
        form = self.form(card)
        self.out = QLineEdit(self.settings["out"])
        self.out.setCursorPosition(0)
        self.out.editingFinished.connect(self.out_edited)  # not every keystroke: it reloads
        self.show_value["out"] = self.show_out
        browse_out = Button("Browse…")
        browse_out.clicked.connect(self.browse_out)
        open_out = Button("Open")
        open_out.clicked.connect(self.open_folder_requested.emit)
        self.add(form, 0, "Results folder", HBox(self.out, browse_out, open_out),
                 "Update results writes matches.csv, games.csv, decks.csv and summary.txt here, "
                 "and this window shows what's in it.")
        self.logs = self.line_edit("logs_dir", "MTGO's own folder")
        browse_logs = Button("Browse…")
        browse_logs.clicked.connect(self.browse_logs)
        self.add(form, 1, "Logs folder", HBox(self.logs, browse_logs),
                 "Where to look for Match_GameLog files. Your saved decks are always read from "
                 "MTGO's own folder.")
        self.decks = self.line_edit("decks", "None")
        browse_decks = Button("Browse…")
        browse_decks.clicked.connect(self.browse_decks)
        self.add(form, 2, "Deck signatures", HBox(self.decks, browse_decks),
                 "Optional: a decks.txt that names your opponents' decks from cards they played. "
                 "A line for each deck: its name, a colon, then cards split by semicolons "
                 "(Burn: Lava Spike; Rift Bolt).")
        return card

    def look_card(self):
        s = self.settings
        card = Card("Display")
        form = self.form(card)
        self.theme = Combo(self.THEMES)
        self.theme.setCurrentIndex(max(0, self.theme.findData(s["theme"])))
        self.theme.currentIndexChanged.connect(
            lambda _: s.set("theme", self.theme.currentData()))
        self.show_value["theme"] = self.show_theme
        self.add(form, 0, "Theme", HBox(self.theme, None), None)
        self.recent = QSlider(Qt.Orientation.Horizontal)
        self.recent.setRange(0, s.MAX_RECENT_MONTHS)
        self.recent.setPageStep(1)
        self.recent.setValue(s["recent_months"])
        self.recent.setCursor(Qt.CursorShape.PointingHandCursor)
        self.recent_value = Text(self.months_text(s["recent_months"]))
        self.recent_value.setMinimumWidth(110)
        self.recent.valueChanged.connect(lambda value: s.set("recent_months", value))
        self.show_value["recent_months"] = self.show_recent
        self.add(form, 1, "Hide old archetypes", HBox(self.recent, self.recent_value),
                 "Archetypes without a match in this long stay out of the lists and the "
                 "archetype menu, so the ones you play now are easy to find, and out of "
                 "summary.txt from the next update. Their matches still count under All "
                 "archetypes.")
        return card

    @staticmethod
    def months_text(months):
        if not months:
            return "never"
        return "after 1 month" if months == 1 else f"after {months} months"

    # Controls bound to a setting

    def line_edit(self, key, placeholder):
        """A text field for a setting, saved as it's typed (without the spaces around it)."""
        field = QLineEdit(self.settings[key])
        field.setPlaceholderText(placeholder)
        field.textChanged.connect(lambda text: self.settings.set(key, text.strip()))

        def show():
            if field.text().strip() != self.settings[key]:
                quietly(field, lambda: field.setText(self.settings[key]))
        self.show_value[key] = show
        return field

    def toggle(self, key):
        switch = Toggle(self.settings[key])
        switch.toggled.connect(lambda on: self.settings.set(key, on))
        self.show_value[key] = lambda: quietly(switch, lambda: switch.setChecked(
            self.settings[key]))
        return switch

    def setting_changed(self, key):
        show = self.show_value.get(key)
        if show is not None:
            show()

    def show_since(self):
        s = self.settings
        quietly(self.since_on, lambda: self.since_on.setChecked(s["since_on"]))
        self.since.setEnabled(s["since_on"])
        date = QDate.fromString(s["since"], self.DATE)
        if date.isValid() and date != self.since.date():
            quietly(self.since, lambda: self.since.setDate(date))

    def show_bundle(self):
        value = self.settings["bundle"]
        self.bundle_value.setText(f"{value}%")
        if self.bundle.value() != value:
            quietly(self.bundle, lambda: self.bundle.setValue(value))

    def show_recent(self):
        months = self.settings["recent_months"]
        self.recent_value.setText(self.months_text(months))
        if self.recent.value() != months:
            quietly(self.recent, lambda: self.recent.setValue(months))

    def show_theme(self):
        index = max(0, self.theme.findData(self.settings["theme"]))
        quietly(self.theme, lambda: self.theme.setCurrentIndex(index))

    def show_out(self):
        if self.out.text().strip() != self.settings["out"]:
            quietly(self.out, lambda: self.out.setText(self.settings["out"]))
            self.out.setCursorPosition(0)

    def since_toggled(self, on):
        self.settings.set("since_on", on)
        self.settings.set("since", self.since.date().toString(self.DATE))

    def out_edited(self):
        self.settings.set("out", self.out.text().strip())

    # Layout

    @staticmethod
    def form(card):
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        grid.setColumnMinimumWidth(0, 170)
        card.body.addLayout(grid)
        return grid

    @staticmethod
    def add(grid, index, title, control, help_text):
        top = 3 * index
        name = Text(title)
        name.setFont(theme.font(10, QFont.Weight.DemiBold))
        grid.addWidget(name, top, 0)
        grid.addWidget(control, top, 1)
        if help_text:
            grid.addWidget(Text(help_text, "small", wrap=True), top + 1, 1)
        grid.setRowMinimumHeight(top + 2, 14)

    # Browsing for files

    def browse_out(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Results folder", self.workspace.results_folder(self.out.text()))
        if folder:
            self.out.setText(os.path.normpath(folder))
            self.out.setCursorPosition(0)
            self.out_edited()

    def browse_logs(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Folder with your MTGO logs",
            self.workspace.resolve(self.logs.text()) or self.workspace.folder)
        if folder:
            self.logs.setText(os.path.normpath(folder))

    def browse_decks(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Deck signature file",
            self.workspace.resolve(self.decks.text()) or self.workspace.folder,
            "Text files (*.txt);;All files (*)")
        if path:
            self.decks.setText(os.path.normpath(path))
