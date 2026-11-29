from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import QWidget


def draw_dingdangcat(
    p: QPainter,
    rect: QRectF,
    frame_hex: str = "#FFB800",
    blink: bool = False,
) -> None:
    """Draw the signature DingDangCat: a cute cat peeking out from a rounded yellow frame."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)

    s = min(rect.width(), rect.height())
    ox = rect.x() + (rect.width() - s) / 2.0
    oy = rect.y() + (rect.height() - s) / 2.0

    def pt(x: float, y: float) -> QPointF:
        return QPointF(ox + x * s, oy + y * s)

    # 1. Rounded highlight frame in the lower-middle area
    fx, fy, fw, fh = ox + 0.14 * s, oy + 0.36 * s, 0.72 * s, 0.54 * s
    frame_rect = QRectF(fx, fy, fw, fh)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFFDF5"))
    p.drawRoundedRect(frame_rect, 0.12 * s, 0.12 * s)

    # Tiny document lines peeking inside frame
    p.setBrush(QColor("#E2E8F0"))
    p.drawRoundedRect(QRectF(ox + 0.28 * s, oy + 0.62 * s, 0.44 * s, 0.055 * s), 2, 2)
    p.drawRoundedRect(QRectF(ox + 0.28 * s, oy + 0.72 * s, 0.32 * s, 0.055 * s), 2, 2)

    # Dark crisp outline + thick primary yellow frame border
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#1E2B58"), max(1.6, 0.055 * s)))
    p.drawRoundedRect(frame_rect, 0.12 * s, 0.12 * s)
    p.setPen(QPen(QColor(frame_hex), max(1.4, 0.045 * s)))
    p.drawRoundedRect(frame_rect.adjusted(1.5, 1.5, -1.5, -1.5), 0.10 * s, 0.10 * s)

    # 2. Cat ears peeking above frame
    outline_pen = QPen(QColor("#1E2B58"), max(1.5, 0.042 * s), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    left_ear = QPainterPath()
    left_ear.moveTo(pt(0.25, 0.30))
    left_ear.quadTo(pt(0.22, 0.08), pt(0.38, 0.18))
    left_ear.closeSubpath()

    right_ear = QPainterPath()
    right_ear.moveTo(pt(0.75, 0.30))
    right_ear.quadTo(pt(0.78, 0.08), pt(0.62, 0.18))
    right_ear.closeSubpath()

    p.setPen(outline_pen)
    p.setBrush(QColor("#FFF8EE"))
    p.drawPath(left_ear)
    p.drawPath(right_ear)

    # Pink inner ears
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FDA4AF"))
    l_in = QPainterPath()
    l_in.moveTo(pt(0.27, 0.27))
    l_in.quadTo(pt(0.26, 0.14), pt(0.35, 0.20))
    l_in.closeSubpath()
    r_in = QPainterPath()
    r_in.moveTo(pt(0.73, 0.27))
    r_in.quadTo(pt(0.74, 0.14), pt(0.65, 0.20))
    r_in.closeSubpath()
    p.drawPath(l_in)
    p.drawPath(r_in)

    # 3. Cat round head peeking over the top edge of the frame
    head_rect = QRectF(ox + 0.23 * s, oy + 0.16 * s, 0.54 * s, 0.36 * s)
    p.setPen(outline_pen)
    p.setBrush(QColor("#FFFDF9"))
    p.drawEllipse(head_rect)

    # Warm orange forehead patch + stripes
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FDBA74"))
    p.drawEllipse(QRectF(ox + 0.43 * s, oy + 0.175 * s, 0.14 * s, 0.075 * s))
    p.setBrush(QColor("#F59E0B"))
    p.drawRoundedRect(QRectF(ox + 0.485 * s, oy + 0.175 * s, 0.03 * s, 0.07 * s), 1.5, 1.5)

    # Rosy cheeks
    p.setBrush(QColor(253, 164, 175, 145))
    p.drawEllipse(QRectF(ox + 0.27 * s, oy + 0.35 * s, 0.085 * s, 0.055 * s))
    p.drawEllipse(QRectF(ox + 0.645 * s, oy + 0.35 * s, 0.085 * s, 0.055 * s))

    # Eyes
    if blink:
        p.setPen(QPen(QColor("#1E2B58"), max(1.4, 0.035 * s), Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(ox + 0.33 * s, oy + 0.29 * s, 0.08 * s, 0.06 * s), 0, 180 * 16)
        p.drawArc(QRectF(ox + 0.59 * s, oy + 0.29 * s, 0.08 * s, 0.06 * s), 0, 180 * 16)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1E2B58"))
        p.drawEllipse(QRectF(ox + 0.335 * s, oy + 0.28 * s, 0.075 * s, 0.085 * s))
        p.drawEllipse(QRectF(ox + 0.59 * s, oy + 0.28 * s, 0.075 * s, 0.085 * s))
        # Eye sparkles
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(ox + 0.35 * s, oy + 0.295 * s, 0.028 * s, 0.028 * s))
        p.drawEllipse(QRectF(ox + 0.605 * s, oy + 0.295 * s, 0.028 * s, 0.028 * s))

    # Pink nose & 'w' cat mouth
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FB7185"))
    p.drawEllipse(QRectF(ox + 0.48 * s, oy + 0.355 * s, 0.04 * s, 0.028 * s))

    p.setPen(QPen(QColor("#1E2B58"), max(1.2, 0.025 * s), Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(ox + 0.43 * s, oy + 0.375 * s, 0.07 * s, 0.05 * s), 190 * 16, 160 * 16)
    p.drawArc(QRectF(ox + 0.50 * s, oy + 0.375 * s, 0.07 * s, 0.05 * s), 190 * 16, 160 * 16)

    # 4. Two little paws gripping the top bar of the frame
    p.setPen(outline_pen)
    p.setBrush(QColor("#FFFDF9"))
    p.drawEllipse(QRectF(ox + 0.28 * s, oy + 0.44 * s, 0.125 * s, 0.085 * s))
    p.drawEllipse(QRectF(ox + 0.595 * s, oy + 0.44 * s, 0.125 * s, 0.085 * s))

    p.restore()


def draw_cat_ears_topper(p: QPainter, center_x: float, top_y: float, primary_color: QColor) -> None:
    """Draw cute peeking cat ears + tiny paws perched on top of the highlight frame."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(QColor("#1E2B58"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    # Left & right ears
    for sign in (-1.0, 1.0):
        ear = QPainterPath()
        ear.moveTo(QPointF(center_x + sign * 24, top_y + 2))
        ear.quadTo(QPointF(center_x + sign * 21, top_y - 17), QPointF(center_x + sign * 9, top_y - 2))
        ear.closeSubpath()
        p.setPen(pen)
        p.setBrush(QColor("#FFFDF9"))
        p.drawPath(ear)

        inner = QPainterPath()
        inner.moveTo(QPointF(center_x + sign * 21, top_y))
        inner.quadTo(QPointF(center_x + sign * 19, top_y - 11), QPointF(center_x + sign * 12, top_y - 1))
        inner.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FDA4AF"))
        p.drawPath(inner)

    # Tiny peeking paws on the frame edge
    p.setPen(pen)
    p.setBrush(QColor("#FFFDF9"))
    p.drawEllipse(QRectF(center_x - 20, top_y - 3, 13, 9))
    p.drawEllipse(QRectF(center_x + 7, top_y - 3, 13, 9))

    # Small golden bell dot between ears
    p.setPen(QPen(QColor("#1E2B58"), 1.5))
    p.setBrush(primary_color)
    p.drawEllipse(QRectF(center_x - 4, top_y - 5, 8, 8))
    p.restore()


def build_dingdangcat_icon(frame_hex: str = "#FFB800") -> QIcon:
    icon = QIcon()
    for sz in (32, 64, 128):
        pix = QPixmap(sz, sz)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        draw_dingdangcat(p, QRectF(0, 0, sz, sz), frame_hex=frame_hex, blink=False)
        p.end()
        icon.addPixmap(pix)
    return icon


class CatMascotWidget(QWidget):
    """Animated blinking DingDangCat badge for the sidebar."""

    def __init__(self, frame_hex: str = "#FFB800", size: int = 62, parent=None) -> None:
        super().__init__(parent)
        self.frame_hex = frame_hex
        self._blink = False
        self.setFixedSize(size, size)

        self._timer = QTimer(self)
        self._timer.setInterval(3400)
        self._timer.timeout.connect(self._trigger_blink)
        self._timer.start()

    def set_frame_color(self, frame_hex: str) -> None:
        self.frame_hex = frame_hex
        self.update()

    def _trigger_blink(self) -> None:
        self._blink = True
        self.update()
        QTimer.singleShot(160, self._end_blink)

    def _end_blink(self) -> None:
        self._blink = False
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_dingdangcat(p, QRectF(0, 0, self.width(), self.height()), frame_hex=self.frame_hex, blink=self._blink)
