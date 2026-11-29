from __future__ import annotations

import math
from typing import Dict, List

from PyQt5.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QWidget

from core.config import ASSETS_DIR


class RoundBaTiaoAvatarWidget(QWidget):
    """Large round BaTiao avatar in the top-left sidebar with playful bounce on click."""

    clicked = pyqtSignal()

    def __init__(self, size: int = 86, parent=None) -> None:
        super().__init__(parent)
        raw = QPixmap(str(ASSETS_DIR / "batiao_round_avatar.png"))
        self.avatar_pix = raw.scaled(160, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not raw.isNull() else raw
        self._scale = 1.0
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)

        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._tick)

    def set_avatar_size(self, size: int) -> None:
        if self.width() != size:
            self.setFixedSize(size, size)
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._scale = 0.88
            self._timer.start()
            self.clicked.emit()
            event.accept()

    def _tick(self) -> None:
        self._scale += (1.0 - self._scale) * 0.25
        if abs(self._scale - 1.0) < 0.005:
            self._scale = 1.0
            self._timer.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        s = min(self.width(), self.height())
        # Soft pastel circular backdrop matching XiaoJingYu aesthetics
        p.setPen(QPen(QColor("#DCE7F9"), 2.0))
        p.setBrush(QColor("#FFFDF7"))
        p.drawEllipse(QRectF(2, 2, s - 4, s - 4))

        if not self.avatar_pix.isNull():
            avail = (s - 10) * self._scale
            aspect = self.avatar_pix.width() / float(max(1, self.avatar_pix.height()))
            if aspect >= 1.0:
                rw, rh = avail, avail / aspect
            else:
                rw, rh = avail * aspect, avail
            x = (self.width() - rw) / 2.0
            y = (self.height() - rh) / 2.0
            p.drawPixmap(QRectF(x, y, rw, rh).toRect(), self.avatar_pix)


class ThemePreviewWidget(QWidget):
    """Compact live animated preview of the file highlight frame with peeking BaTiao."""

    def __init__(
        self,
        primary_hex: str = "#FFB800",
        glow_hex: str = "#FDE68A",
        breathing: bool = True,
        cat_ears: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(230, 134)
        self.primary_color = QColor(primary_hex)
        self.glow_color = QColor(glow_hex)
        self.breathing = breathing
        self.cat_ears = cat_ears
        raw_peek = QPixmap(str(ASSETS_DIR / "batiao_peek_frame.png"))
        self.peek_pix = raw_peek.scaled(84, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not raw_peek.isNull() else raw_peek
        self._step = 0
        self._timer = QTimer(self)
        self._timer.setInterval(75)
        self._timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def set_theme(self, primary_hex: str, glow_hex: str, breathing: bool, cat_ears: bool = True) -> None:
        self.primary_color = QColor(primary_hex)
        self.glow_color = QColor(glow_hex)
        self.breathing = breathing
        self.cat_ears = cat_ears
        self.update()

    def _tick(self) -> None:
        self._step = (self._step + 1) % 120
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()

        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1E293B"))
        p.drawRoundedRect(0, 0, w, h, 14, 14)

        ix, iy, iw, ih = 66, 36, 98, 86
        phase = 0.5 + 0.5 * math.sin(self._step * 0.14) if self.breathing else 1.0
        glow = QColor(self.glow_color)
        glow.setAlpha(int(70 + 100 * phase))
        p.setPen(QPen(glow, 6.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(ix, iy, iw, ih, 12, 12)

        p.setPen(QPen(self.primary_color, 3.0))
        p.drawRoundedRect(ix + 2, iy + 2, iw - 4, ih - 4, 10, 10)

        if self.cat_ears and not self.peek_pix.isNull():
            pw = 42.0
            ph = pw * (self.peek_pix.height() / float(max(1, self.peek_pix.width())))
            px = ix + (iw - pw) / 2.0
            py = iy + 2 - ph + 2.0
            p.drawPixmap(QRectF(px, py, pw, ph).toRect(), self.peek_pix)

        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#F8FAFC"))
        p.drawRoundedRect(ix + 31, iy + 14, 34, 40, 5, 5)
        p.setBrush(QColor("#3B82F6"))
        p.drawRoundedRect(ix + 31, iy + 14, 34, 10, 3, 3)

        p.setPen(QColor("#F1F5F9"))
        p.setFont(QFont("MiSans", 9))
        p.drawText(ix - 10, iy + 58, iw + 20, 24, Qt.AlignCenter, "实验报告.docx")


class TrainingCurveChart(QWidget):
    """Vector QPainter chart showing MLP neural network training Loss & Accuracy curves."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(195)
        self.loss_hist: List[float] = []
        self.acc_hist: List[float] = []

    def set_history(self, loss_hist: List[float], acc_hist: List[float]) -> None:
        self.loss_hist = loss_hist or []
        self.acc_hist = acc_hist or []
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        pad_l, pad_r, pad_t, pad_b = 50, 20, 32, 30
        pw = max(40, w - pad_l - pad_r)
        ph = max(40, h - pad_t - pad_b)

        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#F7FAFF"))
        p.drawRoundedRect(0, 0, w, h, 12, 12)

        p.setPen(QPen(QColor("#E2E8F0"), 1, Qt.DashLine))
        for i in range(5):
            y = pad_t + int(ph * i / 4.0)
            p.drawLine(pad_l, y, pad_l + pw, y)

        if not self.acc_hist:
            p.setPen(QColor("#64748B"))
            p.setFont(QFont("MiSans", 10))
            p.drawText(self.rect(), Qt.AlignCenter, "暂无训练曲线数据")
            return

        n = len(self.acc_hist)
        max_loss = max(max(self.loss_hist), 1.0)

        p.setPen(QPen(QColor("#10B981"), 2.8))
        for i in range(n - 1):
            x1 = pad_l + int(pw * i / max(1, n - 1))
            y1 = pad_t + int(ph * (1.0 - min(1.0, self.acc_hist[i])))
            x2 = pad_l + int(pw * (i + 1) / max(1, n - 1))
            y2 = pad_t + int(ph * (1.0 - min(1.0, self.acc_hist[i + 1])))
            p.drawLine(x1, y1, x2, y2)

        p.setPen(QPen(QColor("#3B82F6"), 2.8))
        for i in range(n - 1):
            x1 = pad_l + int(pw * i / max(1, n - 1))
            y1 = pad_t + int(ph * (1.0 - min(1.0, self.loss_hist[i] / max_loss)))
            x2 = pad_l + int(pw * (i + 1) / max(1, n - 1))
            y2 = pad_t + int(ph * (1.0 - min(1.0, self.loss_hist[i + 1] / max_loss)))
            p.drawLine(x1, y1, x2, y2)

        p.setFont(QFont("MiSans", 9, QFont.Bold))
        p.setPen(QColor("#059669"))
        p.drawText(pad_l, 20, f"● 准确率: {self.acc_hist[-1] * 100:.1f}%")
        p.setPen(QColor("#2563EB"))
        p.drawText(pad_l + 140, 20, f"● Loss: {self.loss_hist[-1]:.3f}")

        p.setPen(QColor("#64748B"))
        p.setFont(QFont("MiSans", 8))
        p.drawText(8, pad_t + 6, "100%")
        p.drawText(18, pad_t + ph, "0%")
        p.drawText(pad_l, h - 8, "Epoch 1")
        p.drawText(pad_l + pw - 62, h - 8, "Epoch 90")


class FolderBarChart(QWidget):
    """Horizontal bar chart of learned desktop category folders."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(195)
        self.items: List[tuple[str, int]] = []

    def set_data(self, counts: Dict[str, int]) -> None:
        self.items = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:7]
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#F7FAFF"))
        p.drawRoundedRect(0, 0, w, h, 12, 12)

        if not self.items:
            p.setPen(QColor("#64748B"))
            p.setFont(QFont("MiSans", 10))
            p.drawText(self.rect(), Qt.AlignCenter, "尚未扫描桌面文件夹")
            return

        max_val = max(v for _, v in self.items) or 1
        row_h = max(22, (h - 20) // len(self.items))
        palette = ["#3B82F6", "#6366F1", "#10B981", "#FFB800", "#EC4899", "#06B6D4", "#8B5CF6"]

        for idx, (name, cnt) in enumerate(self.items):
            y = 10 + idx * row_h
            label = name if len(name) <= 8 else name[:7] + "…"
            p.setPen(QColor("#1E2B58"))
            p.setFont(QFont("MiSans", 9))
            p.drawText(10, y, 122, row_h, Qt.AlignVCenter | Qt.AlignLeft, label)

            bar_max_w = max(30, w - 190)
            bar_w = max(10, int(bar_max_w * (cnt / float(max_val))))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(palette[idx % len(palette)]))
            p.drawRoundedRect(136, y + 4, bar_w, max(10, row_h - 10), 5, 5)

            p.setPen(QColor("#52627A"))
            p.drawText(142 + bar_w, y, 48, row_h, Qt.AlignVCenter | Qt.AlignLeft, f"{cnt}个")
