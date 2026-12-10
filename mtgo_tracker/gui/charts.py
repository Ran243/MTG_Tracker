"""The win-rate-over-time chart."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from .theme import ALIGN, theme
from .wording import nice_date


class WinRateAxis:
    """A win-rate chart's y axis, in tenths: the values with some room, always
    50% (break-even), at least 30 points tall; 0-100% when there's nothing to
    show or the values spread over more than 60 points."""

    def __init__(self, values=()):
        self.lo, self.hi = self.span(list(values))

    @staticmethod
    def span(values):
        if not values:
            return 0, 10
        lo = max(0, math.floor((min(min(values), 0.5) - 0.03) * 10 + 1e-9))
        hi = min(10, math.ceil((max(max(values), 0.5) + 0.03) * 10 - 1e-9))
        while hi - lo < 3:
            if lo > 0 and (hi == 10 or 5 - lo <= hi - 5):
                lo -= 1
            else:
                hi += 1
        return (lo, hi) if hi - lo <= 6 else (0, 10)

    @property
    def whole(self):
        return (self.lo, self.hi) == (0, 10)

    def marks(self):
        """Where the gridlines go, in tenths."""
        return (0, 2.5, 5, 7.5, 10) if self.whole else range(self.lo, self.hi + 1)

    def y_at(self, plot, value):
        return plot.bottom() - (10 * value - self.lo) / (self.hi - self.lo) * plot.height()


class TrendChart(QWidget):
    """A line of your match win rate over a sliding run of matches, shaded
    above and below break-even. Pointing at it shows the value, record and
    date at that match. The y axis spans the values, not always 0-100%."""

    def __init__(self, height=220):
        super().__init__()
        self.setMinimumHeight(height)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.points = []
        self.empty = ""
        self.hover = None
        self.axis = WinRateAxis()

    def set_points(self, points, empty):
        """points: (win rate, date, detail) per match."""
        self.points, self.empty, self.hover = points, empty, None
        self.axis = WinRateAxis([value for value, _, _ in points] if len(points) > 1 else [])
        self.update()

    def plot_area(self):
        metrics = QFontMetrics(theme.font(9))
        left = metrics.horizontalAdvance("100%") + 12
        return QRectF(left, 10, max(0, self.width() - left - 46),
                      max(0, self.height() - 10 - metrics.height() - 14))

    def x_at(self, plot, i):
        return plot.left() + plot.width() * i / max(1, len(self.points) - 1)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        plot = self.plot_area()
        small = theme.font(9)
        metrics = QFontMetrics(small)
        painter.setFont(small)
        for tenths in self.axis.marks():  # solid hairlines; 0% and 50% a step stronger
            y = round(self.axis.y_at(plot, tenths / 10)) + 0.5
            painter.setPen(QPen(theme["axis"] if tenths in (0, 5) else theme["grid"], 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(theme["ink2"])
            painter.drawText(QRectF(0, y - metrics.height() / 2, plot.left() - 8, metrics.height()),
                             ALIGN["right"], f"{tenths * 10:g}%")
        if len(self.points) < 2:
            painter.setFont(theme.font(10))
            painter.drawText(plot, ALIGN["center"], self.empty)
            painter.end()
            return
        self.paint_dates(painter, plot, metrics)
        line = QPainterPath()
        for i, (value, _, _) in enumerate(self.points):
            point = QPointF(self.x_at(plot, i), self.axis.y_at(plot, value))
            if i:
                line.lineTo(point)
            else:
                line.moveTo(point)
        area = QPainterPath(line)  # the stretch between the line and break-even
        area.lineTo(plot.right(), self.axis.y_at(plot, 0.5))
        area.lineTo(plot.left(), self.axis.y_at(plot, 0.5))
        area.closeSubpath()
        wash = QColor(theme["accent"])
        wash.setAlphaF(0.10)
        painter.fillPath(area, wash)
        painter.setPen(QPen(theme["accent"], 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(line)
        last = self.points[-1][0]
        end = QPointF(plot.right(), self.axis.y_at(plot, last))
        self.paint_dot(painter, end)
        painter.setPen(theme["ink"])
        painter.setFont(theme.font(9, QFont.Weight.DemiBold))
        painter.drawText(QRectF(end.x() + 10, end.y() - 10, 40, 20), ALIGN["left"], f"{last:.0%}")
        if self.hover is not None:
            self.paint_hover(painter, plot)
        painter.end()

    def paint_dates(self, painter, plot, metrics):
        dates = [point[1] for point in self.points]
        known = [when for when in dates if when]
        if not known:
            return
        by_month = (known[-1] - known[0]).days > 330
        painter.setPen(theme["ink2"])
        right_edge, shown = float("-inf"), set()
        for k in range(5):
            i = round(k * (len(dates) - 1) / 4)
            when = dates[i]
            if when is None:
                continue
            text = f"{when:%b} {when.year}" if by_month else f"{when:%b} {when.day}"
            width = metrics.horizontalAdvance(text)
            left = min(max(self.x_at(plot, i) - width / 2, plot.left()), plot.right() - width)
            if text in shown or left < right_edge + 12:
                continue
            painter.drawText(QRectF(left, plot.bottom() + 6, width + 2, metrics.height()),
                             ALIGN["left"], text)
            right_edge = left + width
            shown.add(text)

    @staticmethod
    def paint_dot(painter, center):
        painter.setPen(QPen(theme["surface"], 2))  # a ring in the surface colour
        painter.setBrush(theme["accent"])
        painter.drawEllipse(center, 5, 5)

    def paint_hover(self, painter, plot):
        value, when, detail = self.points[self.hover]
        x = self.x_at(plot, self.hover)
        painter.setPen(QPen(theme["axis"], 1))
        painter.drawLine(QPointF(round(x) + 0.5, plot.top()), QPointF(round(x) + 0.5, plot.bottom()))
        self.paint_dot(painter, QPointF(x, self.axis.y_at(plot, value)))
        lines = [(f"{value * 100:.1f}%", theme.font(11, QFont.Weight.DemiBold), theme["ink"]),
                 (detail, theme.font(9), theme["ink2"])]
        if when:
            lines.append((nice_date(when), theme.font(9), theme["ink2"]))
        width = max(QFontMetrics(f).horizontalAdvance(text) for text, f, _ in lines) + 24
        height = sum(QFontMetrics(f).height() for _, f, _ in lines) + 18
        left = x + 14 if x + 14 + width <= self.width() - 4 else x - 14 - width
        box = QRectF(left, plot.top() + 2, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 90 if theme.is_dark else 28))
        painter.drawRoundedRect(box.translated(0, 3), 8, 8)
        painter.setPen(QPen(theme["border"], 1))
        painter.setBrush(theme["surface"])
        painter.drawRoundedRect(box, 8, 8)
        y = box.top() + 9
        for text, f, color in lines:  # the value leads, the labels follow
            painter.setFont(f)
            painter.setPen(color)
            line_height = QFontMetrics(f).height()
            painter.drawText(QRectF(box.left() + 12, y, box.width() - 24, line_height),
                             ALIGN["left"], text)
            y += line_height

    def mouseMoveEvent(self, event):
        plot = self.plot_area()
        if len(self.points) < 2 or plot.width() <= 0:
            return
        i = round((event.position().x() - plot.left()) / plot.width() * (len(self.points) - 1))
        i = max(0, min(len(self.points) - 1, i))
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()
