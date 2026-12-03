"""Full-screen picker: drag a rectangle over Tarkov's loot (container) panel."""
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QWidget


class AreaPicker(QWidget):
    picked = pyqtSignal(list)   # [x0, y0, x1, y1] as fractions of the screen

    def __init__(self, current, screen=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)
        screen = screen or QGuiApplication.primaryScreen()
        self.setGeometry(screen.geometry())
        g = self.geometry()
        x0, y0, x1, y1 = current
        self.rect_ = QRectF(x0 * g.width(), y0 * g.height(), (x1 - x0) * g.width(), (y1 - y0) * g.height())
        self.start = None

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 90))
        r = self.rect_.normalized()
        p.fillRect(r, QColor(61, 220, 84, 45))
        p.setPen(QPen(QColor("#3ddc54"), 3))
        p.drawRect(r)
        f = QFont("Segoe UI"); f.setPixelSize(20); f.setBold(True)
        p.setFont(f); p.setPen(QColor("white"))
        p.drawText(self.rect().adjusted(0, 40, 0, 0), Qt.AlignmentFlag.AlignHCenter,
                   "Drag a box over the area where Tarkov shows the CONTAINER / BODY you're looting.\n"
                   "Enter = save    Esc = cancel")
        p.end()

    def mousePressEvent(self, e):
        self.start = e.position()
        self.rect_ = QRectF(self.start, self.start)
        self.update()

    def mouseMoveEvent(self, e):
        if self.start is not None:
            self.rect_ = QRectF(self.start, e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        self.start = None

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            r, g = self.rect_.normalized(), self.geometry()
            if r.width() > 20 and r.height() > 20:
                self.picked.emit([round(r.left() / g.width(), 4), round(r.top() / g.height(), 4),
                                  round(r.right() / g.width(), 4), round(r.bottom() / g.height(), 4)])
            self.close()
        elif e.key() == Qt.Key.Key_Escape:
            self.close()
