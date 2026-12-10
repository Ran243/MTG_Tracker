"""A match's log, laid out to read: a heading per game and turn, each game's
result set apart, and the players and cards in bold."""

import html
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QTextBrowser, QVBoxLayout

from ..logs import MATCH_SCORE_RE
from .theme import theme
from .widgets import Card, Text
from .wording import long_date, nice_date


class LogFormatter:
    """Turns a log's readable lines (LogFile.readable_lines) into HTML."""

    TURN_LINE = re.compile(r"Turn \d+:")
    CARD_NAME = re.compile(r"\[([^\[\]]+)\]")  # readable lines put card names in brackets
    JOINED = " joined the game"
    GAME = '<p style="margin: {}px 0 4px 0; font-size: 13pt; font-weight: 600;">Game {}</p>'
    TURN = '<p style="margin: 16px 0 6px 0; font-size: 11pt; font-weight: 600;">{}</p>'
    SCORE = '<p style="margin: 12px 0 3px 0; font-weight: 600;">{}</p>'
    LINE = '<p style="margin: 3px 0;">{}</p>'

    def __init__(self, ink):
        self.ink = ink  # the text colour, as "#rrggbb"

    def players(self, lines):
        """The players' names as they appear in the HTML, longest first (so
        one name that starts another doesn't win)."""
        names = {line.split(self.JOINED)[0] for line in lines if self.JOINED in line}
        return [html.escape(name, quote=False) for name in sorted(names, key=len, reverse=True)
                if name]

    def html(self, lines):
        names = self.players(lines)
        parts = [self.GAME.format(0, 1)]
        game, between = 1, False
        for line in lines:
            text = html.escape(line, quote=False)
            if between and self.JOINED in line:  # the next game begins
                game += 1
                between = False
                parts.append(self.GAME.format(34, game))
            if self.TURN_LINE.match(line):
                parts.append(self.TURN.format(text))
            elif MATCH_SCORE_RE.fullmatch(line):  # "Alice leads the match 1-0"
                between = True
                parts.append(self.SCORE.format(text))
            else:
                parts.append(self.LINE.format(self.emphasize(text, names)))
        return f'<div style="color: {self.ink}; font-size: 10pt;">{"".join(parts)}</div>'

    def emphasize(self, text, names):
        """Cards and the player who starts the line in bold."""
        text = self.CARD_NAME.sub(r"<b>\1</b>", text)
        name = next((n for n in names if text.startswith(n)), None)
        return f"<b>{name}</b>{text[len(name):]}" if name else text


class GameLogDialog(QDialog):
    """A match's whole log, turn by turn."""

    def __init__(self, parent, match, lines):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        when = nice_date(match.when) or match.date
        self.setWindowTitle(f"Game log: vs {match.opponent}, {when}")
        self.resize(780, 860)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(4)
        title = Text(f"vs {match.opponent}")
        title.setFont(theme.font(15, QFont.Weight.DemiBold, "display"))
        layout.addWidget(title)
        layout.addWidget(Text(f"{long_date(match.when) or match.date} · {match.outcome_text}",
                              "muted"))
        layout.addSpacing(12)
        card = Card(margins=(6, 6, 6, 6))
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setHtml(LogFormatter(theme["ink"].name()).html(lines))
        card.body.addWidget(self.view)
        layout.addWidget(card, 1)
        theme.style_frame(self)
