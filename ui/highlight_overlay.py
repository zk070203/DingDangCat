from __future__ import annotations

import ctypes
import math
import time
from typing import Callable, Optional, Tuple

from PyQt5.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.config import ASSETS_DIR
from core.smart_classifier import PredictionResult

user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080


def _apply_win32_exstyle(widget: QWidget, click_through: bool) -> None:
    try:
        hwnd = int(widget.winId())
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        if click_through:
            style |= WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style)
    except Exception:
        pass


def _phys_to_logical_rect(icon_rect: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    screen = QApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen else 1.0
    if dpr <= 1.01:
        return icon_rect
    l, t, r, b = icon_rect
    return (int(round(l / dpr)), int(round(t / dpr)), int(round(r / dpr)), int(round(b / dpr)))


def draw_peek_batiao_topper(p: QPainter, frame_left: float, frame_top: float, frame_w: float, peek_pix: QPixmap) -> None:
    """Draw a compact, unobtrusive peeking BaTiao sitting flush on top of the highlight frame."""
    if peek_pix.isNull():
        return
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    target_w = max(36.0, min(48.0, frame_w * 0.44))
    target_h = target_w * (peek_pix.height() / float(max(1, peek_pix.width())))
    x = frame_left + (frame_w - target_w) / 2.0
    y = frame_top - target_h + 2.0
    p.drawPixmap(QRectF(x, y, target_w, target_h).toRect(), peek_pix)
    p.restore()


class HighlightFrameWindow(QWidget):
    """Click-through rounded highlight frame with compact peeking BaTiao on top."""

    def __init__(
        self,
        icon_rect: Tuple[int, int, int, int],
        primary_hex: str = "#FFB800",
        glow_hex: str = "#FDE68A",
        duration_sec: int = 12,
        breathing: bool = True,
        cat_ears: bool = True,
        padding: int = 10,
    ) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self.primary_color = QColor(primary_hex)
        self.glow_color = QColor(glow_hex)
        self.duration_ms = max(3000, duration_sec * 1000)
        self.breathing = breathing
        self.cat_ears = cat_ears
        self.elapsed_ms = 0
        self.paused_countdown = False
        raw_peek = QPixmap(str(ASSETS_DIR / "batiao_peek_frame.png"))
        self.peek_pix = raw_peek.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation) if not raw_peek.isNull() else raw_peek
        self.top_headroom = 34 if cat_ears else 0

        l, t, r, b = _phys_to_logical_rect(icon_rect)
        pad = max(6, min(20, padding))
        self.setGeometry(
            l - pad,
            t - pad - self.top_headroom,
            (r - l) + pad * 2,
            (b - t) + pad * 2 + self.top_headroom,
        )

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(40)
        self._anim_timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _apply_win32_exstyle(self, click_through=True)
        self._anim_timer.start()

    def set_countdown_paused(self, paused: bool) -> None:
        self.paused_countdown = paused

    def _tick(self) -> None:
        if not self.paused_countdown:
            self.elapsed_ms += 40
        if self.elapsed_ms >= self.duration_ms:
            self.close()
            return
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        top_y = self.top_headroom

        phase = 0.5 + 0.5 * math.sin(time.monotonic() * 4.2) if self.breathing else 1.0
        glow_alpha = int(75 + 95 * phase)

        glow = QColor(self.glow_color)
        glow.setAlpha(glow_alpha)
        painter.setPen(QPen(glow, 5.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(4, top_y + 4, w - 8, h - top_y - 8, 12, 12)

        painter.setPen(QPen(QColor(30, 43, 88, 200), 4.5))
        painter.drawRoundedRect(6, top_y + 6, w - 12, h - top_y - 12, 11, 11)

        painter.setPen(QPen(self.primary_color, 3.0))
        painter.drawRoundedRect(6, top_y + 6, w - 12, h - top_y - 12, 11, 11)

        if self.cat_ears:
            draw_peek_batiao_topper(painter, 6, top_y + 6, w - 12, self.peek_pix)

        ratio = max(0.0, 1.0 - self.elapsed_ms / float(self.duration_ms))
        bar_w = int((w - 24) * ratio)
        if bar_w > 2:
            bar_color = QColor(self.primary_color)
            bar_color.setAlpha(230)
            painter.setPen(Qt.NoPen)
            painter.setBrush(bar_color)
            painter.drawRoundedRect(12, h - 5, bar_w, 3, 1.5, 1.5)


class SmartCapsuleWindow(QWidget):
    """Interactive non-activating DingDangCat suggestion capsule docked beside the highlight frame."""

    archive_requested = pyqtSignal(str, str)
    undo_requested = pyqtSignal(str)
    closed_by_user = pyqtSignal()
    hover_changed = pyqtSignal(bool)

    def __init__(
        self,
        icon_rect: Tuple[int, int, int, int],
        prediction: PredictionResult,
        accent_hex: str = "#FFB800",
    ) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self.prediction = prediction
        self.src_path = prediction.doc.path
        self.accent_hex = accent_hex
        self._last_record_id: Optional[str] = None

        self._build_ui()
        self.adjustSize()
        self._position_near_icon(_phys_to_logical_rect(icon_rect))

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        card = QFrame()
        card.setObjectName("CapsuleCard")
        card.setStyleSheet(
            f"""
            QFrame#CapsuleCard {{
                background-color: rgba(255, 255, 255, 250);
                border: 2px solid #DCE7F9;
                border-left: 6px solid {self.accent_hex};
                border-radius: 15px;
            }}
            QLabel {{
                font-family: "MiSans", "幼圆", "Microsoft YaHei UI", sans-serif;
                color: #1E2B58;
            }}
            """
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        best = self.prediction.best_folder
        if self.prediction.intent == "keep":
            title_txt = "📌 盯档猫已标出新文件（建议保留桌面）"
        elif self.prediction.intent == "clean":
            title_txt = "🗑️ 盯档猫发现空白/待清理文件"
        elif best:
            pct = int(round(best.probability * 100))
            title_txt = f"🐾 盯档猫猜它属于：{best.folder_name} ({pct}%)"
        else:
            title_txt = "🐾 盯档猫已逮住新文件"

        self.title_lbl = QLabel(title_txt)
        self.title_lbl.setFont(QFont("幼圆", 11, QFont.Bold))
        top.addWidget(self.title_lbl)
        top.addStretch()

        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(
            "QPushButton{border:none;color:#64748B;font-size:17px;border-radius:12px;}"
            "QPushButton:hover{background:#EEF4FF;color:#1E2B58;}"
        )
        close_btn.clicked.connect(self._on_close)
        top.addWidget(close_btn)
        lay.addLayout(top)

        self.reason_lbl = QLabel(self.prediction.reason or self.prediction.doc.summary_snippet[:42])
        self.reason_lbl.setStyleSheet("color:#475569;font-size:13px;")
        self.reason_lbl.setMaximumWidth(350)
        self.reason_lbl.setWordWrap(True)
        lay.addWidget(self.reason_lbl)

        self.btn_row = QHBoxLayout()
        self.btn_row.setSpacing(8)

        if best:
            b1 = QPushButton(f"🏡 送回「{best.folder_name}」")
            b1.setCursor(Qt.PointingHandCursor)
            b1.setStyleSheet(
                "QPushButton{background:#1E2B58;color:#FFFFFF;border:none;"
                "border-radius:9px;padding:6px 13px;font-size:13px;font-weight:700;"
                "font-family:'MiSans','幼圆',sans-serif;}"
                "QPushButton:hover{background:#2563EB;}"
            )
            b1.clicked.connect(lambda: self.archive_requested.emit(self.src_path, best.folder_path))
            self.btn_row.addWidget(b1)

        if len(self.prediction.top_candidates) >= 2:
            alt = self.prediction.top_candidates[1]
            if alt.probability >= 0.08:
                b2 = QPushButton(f"或：{alt.folder_name}")
                b2.setCursor(Qt.PointingHandCursor)
                b2.setStyleSheet(
                    "QPushButton{background:#EEF4FF;color:#1E2B58;border:1px solid #CFE0FA;"
                    "border-radius:9px;padding:6px 11px;font-size:13px;font-weight:600;"
                    "font-family:'MiSans','幼圆',sans-serif;}"
                    "QPushButton:hover{background:#DCE8FF;}"
                )
                b2.clicked.connect(lambda: self.archive_requested.emit(self.src_path, alt.folder_path))
                self.btn_row.addWidget(b2)

        self.btn_row.addStretch()
        lay.addLayout(self.btn_row)
        outer.addWidget(card)

    def _position_near_icon(self, icon_rect: Tuple[int, int, int, int]) -> None:
        l, t, r, b = icon_rect
        w = max(self.width(), 310)
        h = self.height()
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        sx = geo.left() if geo else 0
        sy = geo.top() if geo else 0
        sw = geo.width() if geo else 1920
        sh = geo.height() if geo else 1080

        x = max(sx + 8, min(l - 12, sx + sw - w - 8))
        y = t - h - 36
        if y < sy + 8:
            y = min(b + 12, sy + sh - h - 8)
        self.move(x, y)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _apply_win32_exstyle(self, click_through=False)

    def enterEvent(self, event) -> None:
        self.hover_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.hover_changed.emit(False)
        super().leaveEvent(event)

    def _on_close(self) -> None:
        self.closed_by_user.emit()
        self.close()

    def show_archived_done(self, folder_name: str, record_id: str) -> None:
        self._last_record_id = record_id
        self.title_lbl.setText(f"✅ 已送回「{folder_name}」")
        self.reason_lbl.setText("八条已经帮你放好啦！如果不小心放错了，点下面就能叼回桌面~")
        while self.btn_row.count():
            item = self.btn_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        undo_btn = QPushButton("↩ 叼回桌面（撤销）")
        undo_btn.setCursor(Qt.PointingHandCursor)
        undo_btn.setStyleSheet(
            "QPushButton{background:#FEF3C7;color:#92400E;border:2px solid #FFB800;"
            "border-radius:9px;padding:6px 13px;font-size:13px;font-weight:700;}"
            "QPushButton:hover{background:#FDE68A;}"
        )
        undo_btn.clicked.connect(lambda: self.undo_requested.emit(record_id))
        self.btn_row.addWidget(undo_btn)
        self.btn_row.addStretch()
        self.adjustSize()
        QTimer.singleShot(4200, self.close)


class OverlaySession:
    """Coordinates a pair of HighlightFrameWindow + SmartCapsuleWindow."""

    def __init__(
        self,
        icon_rect: Tuple[int, int, int, int],
        prediction: Optional[PredictionResult],
        primary_hex: str,
        glow_hex: str,
        duration_sec: int,
        breathing: bool,
        cat_ears: bool,
        padding: int,
        show_capsule: bool,
        on_archive: Callable[[str, str], Optional[str]],
        on_undo: Callable[[str], bool],
    ) -> None:
        self.frame = HighlightFrameWindow(
            icon_rect=icon_rect,
            primary_hex=primary_hex,
            glow_hex=glow_hex,
            duration_sec=duration_sec,
            breathing=breathing,
            cat_ears=cat_ears,
            padding=padding,
        )
        self.capsule: Optional[SmartCapsuleWindow] = None
        if show_capsule and prediction is not None:
            self.capsule = SmartCapsuleWindow(icon_rect=icon_rect, prediction=prediction, accent_hex=primary_hex)
            self.capsule.hover_changed.connect(self.frame.set_countdown_paused)
            self.capsule.closed_by_user.connect(self.close_all)

            def _handle_archive(src: str, dst_dir: str) -> None:
                rec_id = on_archive(src, dst_dir)
                if rec_id and self.capsule:
                    self.frame.close()
                    from pathlib import Path
                    self.capsule.show_archived_done(Path(dst_dir).name, rec_id)

            def _handle_undo(rec_id: str) -> None:
                if on_undo(rec_id) and self.capsule:
                    self.capsule.close()

            self.capsule.archive_requested.connect(_handle_archive)
            self.capsule.undo_requested.connect(_handle_undo)

        self.frame.destroyed.connect(self._on_frame_closed)
        self.frame.show()
        if self.capsule:
            self.capsule.show()

    def _on_frame_closed(self) -> None:
        if self.capsule and not self.capsule._last_record_id:
            self.capsule.close()

    def close_all(self) -> None:
        try:
            self.frame.close()
        except Exception:
            pass
        if self.capsule:
            try:
                self.capsule.close()
            except Exception:
                pass
