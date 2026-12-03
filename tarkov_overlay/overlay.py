"""Transparent, click-through, always-on-top window that draws outlines + labels.

Tarkov must run in *Borderless* (or Windowed) mode - Windows can't draw other
windows on top of exclusive fullscreen games.
"""
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from .config import TAG_COLORS
from .rules import classify, label
from .winutil import exclude_from_capture, make_click_through


class Overlay(QWidget):
    def __init__(self, store):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.store = store
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.matches = []
        self.mon_rect = None
        self._dpr = 1.0

    def showEvent(self, e):
        super().showEvent(e)
        hwnd = int(self.winId())
        make_click_through(hwnd)
        exclude_from_capture(hwnd)

    def place_on(self, mon_rect):
        """mon_rect is in physical pixels (mss). Find the matching QScreen."""
        if mon_rect == self.mon_rect or mon_rect[2] == 0:
            return
        self.mon_rect = mon_rect
        left, top, w, h = mon_rect
        screen = QGuiApplication.primaryScreen()
        for sc in QGuiApplication.screens():
            g, d = sc.geometry(), sc.devicePixelRatio()
            if abs(g.x() * d - left) < 4 and abs(g.y() * d - top) < 4 \
                    and abs(g.width() * d - w) < 4:
                screen = sc
                break
        self._dpr = screen.devicePixelRatio()
        self.setGeometry(screen.geometry())

    def set_matches(self, matches, mon_rect):
        if mon_rect[2]:
            self.place_on(mon_rect)
        self.matches = matches
        self.update()

    def paintEvent(self, _):
        if not self.matches:
            return
        s = self.store.settings
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont("Segoe UI", -1, QFont.Weight.Bold)
        font.setPixelSize(max(8, s.label_font_px))
        p.setFont(font)
        fm = QFontMetrics(font)
        k = 1.0 / self._dpr

        for m in self.matches:
            tag = classify(m.item, s)
            if tag is None and not s.show_untagged:
                continue
            color = QColor(TAG_COLORS[tag])
            text = label(m.item, s)
            if m.ambiguous:
                text += " ?"
            if tag == "purple" and m.item.hideout_need:
                text += f" HO x{m.item.hideout_need}"

            if m.tile_rect:
                x, y, w, h = (v * k for v in m.tile_rect)
                pen = QPen(color, s.outline_px if tag else 1)
                if tag is None:
                    pen.setStyle(Qt.PenStyle.DotLine)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(x + 1, y + 1, w - 2, h - 2))
                # wrap the label inside the tile, anchored to its bottom edge
                flags = int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft)
                br = fm.boundingRect(0, 0, max(20, int(w - 8)), 1000, flags, text)
                bg = QRectF(x + 2, y + h - br.height() - 4, br.width() + 6, br.height() + 2)
            else:  # full-name hit (tooltip / inspect) -> label to the right of text
                x, y, w, h = (v * k for v in m.text_rect)
                flags = int(Qt.AlignmentFlag.AlignVCenter)
                bg = QRectF(x + w + 6, y, fm.horizontalAdvance(text) + 6, fm.height() + 1)

            p.fillRect(bg, QColor(0, 0, 0, 190))
            p.setPen(color if tag else QColor("#e8e8e8"))
            p.drawText(bg.adjusted(3, 1, 0, 0), flags, text)
        p.end()
