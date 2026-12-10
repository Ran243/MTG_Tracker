"""The Remove lands switch, which takes the lands out of the cards your
opponents showed (the overview's and the deck stats'), so their spells stand
out. The basic lands are left out either way.

Lands are told apart by cards.csv, which MTGO's card database fills in.
Results from before cards.csv don't have it: turning the switch on for those
asks for an update that does (lands_wanted), and it shows on meanwhile.
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ..history import is_basic_land
from .widgets import Text, Toggle, quietly
from .wording import tip_text


class LandsSwitch(QWidget):
    """The switch and its label. changed says it was flipped (on: take the
    lands out); lands_wanted asks for an update that tells the lands apart.
    The window keeps every switch saying the same (set_on, ask)."""

    changed = Signal(bool)
    lands_wanted = Signal()

    TITLE = "Remove lands"
    TIP = "Take the lands out of the list, so the spells opponents showed stand out"
    OLD_RESULTS = ("Take the lands out of the list. These results don't say which cards are "
                   "lands yet, so turning it on updates them first")
    NO_CARD_DATABASE = ("The last update didn't read MTGO's card database (the Log says why), "
                        "so lands can't be told from other cards")

    def __init__(self, on=False):
        super().__init__()
        self.on = on  # what you chose; shown off while lands can't be told apart
        self.asked = False  # turned on for these results, so an update is to tell the lands
        self.results = None
        self.switch = Toggle(on)
        self.switch.setAccessibleName(self.TITLE)
        self.switch.toggled.connect(self.switched)
        self.label = Text(self.TITLE)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(self.switch)
        row.addWidget(self.label)

    @property
    def old_results(self):
        """Whether the results are from before cards.csv, so an update would
        tell the lands apart."""
        return self.results is not None and not self.results.has_card_kinds

    @property
    def removes(self):
        """Whether the lands are out of the list now."""
        return self.on and self.results is not None and self.results.card_kinds.known

    def is_land(self, card):
        """Whether a card is left out of the list: any land while the lands
        are out, else a basic land."""
        return self.results.card_kinds.is_land(card) if self.removes else is_basic_land(card)

    def switched(self, on):
        self.on = on
        if on and self.old_results:
            self.ask()
            self.lands_wanted.emit()
        self.show_state()
        self.changed.emit(on)

    def set_results(self, results):
        if results is not self.results:  # new results: what they say about lands is new too
            self.asked = False
        self.results = results
        self.show_state()

    def set_on(self, on):
        """Turn it on or off without saying so (another switch was flipped)."""
        self.on = on
        self.show_state()

    def ask(self):
        """An update is under way to tell the lands apart: show it on till then."""
        self.asked = True
        self.show_state()

    def show_state(self):
        if self.results is None:
            return
        known = self.results.card_kinds.known
        shown_on = self.removes or (self.on and self.asked and self.old_results)
        quietly(self.switch, lambda: self.switch.setChecked(shown_on))
        tip = (self.TIP if known else self.OLD_RESULTS if self.old_results
               else self.NO_CARD_DATABASE)
        for widget in (self.switch, self.label):
            widget.setEnabled(known or self.old_results)
            widget.setToolTip(tip_text(tip))
