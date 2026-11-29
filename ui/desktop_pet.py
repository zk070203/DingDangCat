from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import List, Optional

from PyQt5.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QMovie, QPainter, QPixmap
from PyQt5.QtWidgets import QAction, QApplication, QMenu, QWidget

from core.config import ASSETS_DIR, AppSettings
from core.sound_fx import play_press, play_release


class DesktopPetWidget(QWidget):
    """Floating BaTiao pet with two distinct animated personalities:
    1) Wave & Hop BaTiao (dynamic_mode=True): plays 18-frame waving/hopping animation on click.
    2) Squish & Pout BaTiao (dynamic_mode=False): breathes gently, squishes flat when pressed,
       and springs back elastically on release — NEVER switches into waving frames on click!
    """

    open_main_requested = pyqtSignal()
    mode_toggled = pyqtSignal(bool)
    hide_requested = pyqtSignal()
    position_changed = pyqtSignal(int, int)

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.PointingHandCursor)

        self.pout_pix = self._load_compact_pix(ASSETS_DIR / "batiao_static_pout.png", 170)
        self.jump_pix = self._load_compact_pix(ASSETS_DIR / "batiao_jump_pet.png", 170)
        self.wave_frames: List[QPixmap] = self._load_wave_sheet()
        self.movie: Optional[QMovie] = None

        self._wave_idx = -1
        self._wave_playing = False

        # Spring physics for squish & bounce
        self._sx = 1.0
        self._sy = 1.0
        self._vx = 0.0
        self._vy = 0.0
        self._target_sx = 1.0
        self._target_sy = 1.0
        self._breath_phase = 0.0

        self._bubble_text = ""
        self._bubble_alpha = 0.0
        self._drag_origin: Optional[QPoint] = None
        self._press_global = QPoint()
        self._dragging = False
        self._pressed_down = False

        self._apply_size()
        self._place_initial_position()
        self._reload_custom_gif()

        # 30fps spring/frame timer when active
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(32)
        self._anim_timer.timeout.connect(self._tick_anim)

        # Gentle breathing timer (12fps low CPU) for pouting dynamic feel
        self._breath_timer = QTimer(self)
        self._breath_timer.setInterval(85)
        self._breath_timer.timeout.connect(self._tick_breath)
        if not self.settings.pet_dynamic_mode:
            self._breath_timer.start()

        # Occasional playful wave in waving mode
        self._auto_timer = QTimer(self)
        self._auto_timer.timeout.connect(self._auto_wave)
        self._schedule_next_auto()

    @staticmethod
    def _load_compact_pix(path: Path, max_side: int) -> QPixmap:
        pix = QPixmap(str(path))
        if not pix.isNull() and (pix.width() > max_side or pix.height() > max_side):
            pix = pix.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        return pix

    @staticmethod
    def _load_wave_sheet() -> List[QPixmap]:
        sheet_path = ASSETS_DIR / "batiao_wave_sheet.png"
        meta_path = ASSETS_DIR / "batiao_wave_meta.json"
        if not sheet_path.exists() or not meta_path.exists():
            return []
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            count = int(meta.get("frame_count", 0))
            tile = int(meta.get("tile_size", 152))
            sheet = QPixmap(str(sheet_path))
            if sheet.isNull() or count <= 0:
                return []
            return [sheet.copy(i * tile, 0, tile, tile) for i in range(count)]
        except Exception:
            return []

    def _pet_pixel_size(self) -> int:
        lvl = max(1, min(10, self.settings.pet_size_level))
        return 64 + lvl * 10

    def _apply_size(self) -> None:
        sz = self._pet_pixel_size()
        # Extra horizontal room so squishing to 1.30x never clips!
        self.setFixedSize(int(sz * 1.42) + 20, sz + 52)

    def _place_initial_position(self) -> None:
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        sx = geo.left() if geo else 0
        sy = geo.top() if geo else 0
        sw = geo.width() if geo else 1707
        sh = geo.height() if geo else 1067

        if self.settings.pet_x >= sx - 60 and self.settings.pet_y >= sy - 60:
            x = max(sx - 12, min(self.settings.pet_x, sx + sw - self.width() + 12))
            y = max(sy - 12, min(self.settings.pet_y, sy + sh - self.height() + 12))
            self.move(x, y)
        else:
            x = max(sx + 20, sx + sw - self.width() - 250)
            y = max(sy + 20, sy + sh - self.height() - 120)
            self.move(x, y)

    def _reload_custom_gif(self) -> None:
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None
        gif_path = self.settings.pet_custom_gif
        if gif_path and Path(gif_path).exists() and self.settings.pet_dynamic_mode:
            mv = QMovie(gif_path)
            mv.frameChanged.connect(lambda _idx: self.update())
            mv.start()
            self.movie = mv

    def sync_settings(self, settings: AppSettings) -> None:
        old_gif = self.settings.pet_custom_gif
        old_dyn = self.settings.pet_dynamic_mode
        self.settings = settings
        self._apply_size()
        if old_gif != settings.pet_custom_gif or old_dyn != settings.pet_dynamic_mode:
            self._wave_playing = False
            self._wave_idx = -1
            self._reload_custom_gif()

        if settings.pet_dynamic_mode:
            self._breath_timer.stop()
        elif settings.pet_enabled:
            self._breath_timer.start()

        if settings.pet_enabled:
            if not self.isVisible():
                self.show()
        else:
            self.hide()
            self._breath_timer.stop()
        self.update()

    def _schedule_next_auto(self) -> None:
        self._auto_timer.start(random.randint(5500, 9000))

    def _auto_wave(self) -> None:
        self._schedule_next_auto()
        if not self.settings.pet_dynamic_mode or not self.isVisible() or self._dragging or self._wave_playing:
            return
        self.trigger_wave(with_sound=False)

    def _tick_breath(self) -> None:
        if self.settings.pet_dynamic_mode or self._pressed_down or self._anim_timer.isActive():
            return
        self._breath_phase += 0.22
        b = math.sin(self._breath_phase) * 0.032
        self._sx = 1.0 + b
        self._sy = 1.0 - b * 0.85
        self.update()

    def trigger_wave(self, with_sound: bool = True) -> None:
        """Play wave animation in waving mode, or spring bounce in pouting mode (never crosses sprites!)."""
        if with_sound:
            bubble_map = {
                "duck": "嘎~!",
                "meow": "喵~!",
                "pop": "啵~!",
                "mute": "",
            }
            self._bubble_text = bubble_map.get(self.settings.sound_preset, "嘎~!")
            if not self.settings.pet_dynamic_mode and self.settings.sound_preset == "mute":
                self._bubble_text = "哼~!"
            self._bubble_alpha = 1.0 if self._bubble_text else 0.0

        if self.settings.pet_dynamic_mode and self.wave_frames:
            self._wave_playing = True
            self._wave_idx = 0
            self._target_sx, self._target_sy = 1.0, 1.0
            self._sx, self._sy = 1.06, 0.94
        else:
            # Pouting squish-bounce: keep pout_pix, spring back from squished state
            self._wave_playing = False
            self._target_sx, self._target_sy = 1.0, 1.0
            self._vx = -0.11
            self._vy = 0.14

        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def _tick_anim(self) -> None:
        still_busy = False
        if self.settings.pet_dynamic_mode and self._wave_playing and self.wave_frames:
            self._wave_idx += 1
            if self._wave_idx >= len(self.wave_frames):
                self._wave_idx = -1
                self._wave_playing = False
            else:
                still_busy = True

        # Underdamped spring physics for Q-elastic squish & rebound
        k_spring = 0.34
        damping = 0.68
        ax = (self._target_sx - self._sx) * k_spring
        ay = (self._target_sy - self._sy) * k_spring
        self._vx = (self._vx + ax) * damping
        self._vy = (self._vy + ay) * damping
        self._sx += self._vx
        self._sy += self._vy

        if (
            abs(self._target_sx - self._sx) > 0.004
            or abs(self._target_sy - self._sy) > 0.004
            or abs(self._vx) > 0.004
            or abs(self._vy) > 0.004
        ):
            still_busy = True
        else:
            self._sx = self._target_sx
            self._sy = self._target_sy
            self._vx = 0.0
            self._vy = 0.0

        if self._bubble_alpha > 0.0:
            self._bubble_alpha = max(0.0, self._bubble_alpha - 0.04)
            still_busy = True

        if self._pressed_down:
            still_busy = True

        if not still_busy:
            self._anim_timer.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        sz = self._pet_pixel_size()
        cx = self.width() / 2.0
        base_y = self.height() - 10.0

        # Ground shadow widens as pet squishes
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(30, 43, 88, 36))
        sw = sz * 0.58 * self._sx
        sh = max(6.0, sz * 0.10)
        p.drawEllipse(QRectF(cx - sw / 2.0, base_y - sh / 2.0, sw, sh))

        # Sprite selection strictly respects current mode
        if self.settings.pet_dynamic_mode:
            if self._wave_playing and 0 <= self._wave_idx < len(self.wave_frames):
                pix = self.wave_frames[self._wave_idx]
            elif self.movie and not self.movie.currentPixmap().isNull():
                pix = self.movie.currentPixmap()
            elif self.wave_frames:
                pix = self.wave_frames[0]
            else:
                pix = self.jump_pix
        else:
            # Never switch to waving frames in pouting mode!
            pix = self.pout_pix

        if not pix.isNull():
            draw_w = sz * self._sx
            draw_h = sz * self._sy
            aspect = pix.width() / float(max(1, pix.height()))
            if aspect >= 1.0:
                rw, rh = draw_w, draw_h / aspect
            else:
                rw, rh = draw_w * aspect, draw_h
            anchor_y = base_y - 4.0
            rect = QRectF(cx - rw / 2.0, anchor_y - rh, rw, rh).toRect()
            p.drawPixmap(rect, pix)

        if self._bubble_alpha > 0.03 and self._bubble_text:
            alpha_i = int(240 * self._bubble_alpha)
            by = max(4.0, base_y - sz * self._sy - 26.0)
            b_rect = QRectF(cx - 28, by, 56, 25)
            p.setPen(QColor(30, 43, 88, alpha_i))
            p.setBrush(QColor(255, 251, 235, alpha_i))
            p.drawRoundedRect(b_rect, 10, 10)
            p.setFont(QFont("幼圆", 10, QFont.Bold))
            p.drawText(b_rect, Qt.AlignCenter, self._bubble_text)

    # ------------------------------------------------------------------ Mouse interactions
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_origin = event.globalPos() - self.frameGeometry().topLeft()
            self._press_global = event.globalPos()
            self._dragging = False
            self._pressed_down = True
            # Squish flat while held down!
            self._target_sx = 1.28 if not self.settings.pet_dynamic_mode else 1.16
            self._target_sy = 0.66 if not self.settings.pet_dynamic_mode else 0.80
            if not self._anim_timer.isActive():
                self._anim_timer.start()
            play_press(self.settings.sound_preset, self.settings.sound_volume, self.settings.sound_custom_path)
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.LeftButton and self._drag_origin is not None:
            if (event.globalPos() - self._press_global).manhattanLength() > 5:
                self._dragging = True
            if self._dragging:
                self.move(event.globalPos() - self._drag_origin)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            was_pressed = self._pressed_down
            self._pressed_down = False
            self._target_sx, self._target_sy = 1.0, 1.0
            if self._dragging:
                pos = self.pos()
                self.position_changed.emit(pos.x(), pos.y())
                if not self._anim_timer.isActive():
                    self._anim_timer.start()
            elif was_pressed:
                play_release(self.settings.sound_preset, self.settings.sound_volume, self.settings.sound_custom_path)
                self.trigger_wave(with_sound=True)
            self._drag_origin = None
            self._dragging = False
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.open_main_requested.emit()
            event.accept()

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        open_act = QAction("🏠 打开盯档猫主面板", self)
        open_act.triggered.connect(self.open_main_requested.emit)
        menu.addAction(open_act)

        menu.addSeparator()
        dyn_act = QAction("👋 挥手跳跃八条", self, checkable=True)
        dyn_act.setChecked(self.settings.pet_dynamic_mode)
        dyn_act.triggered.connect(lambda: self.mode_toggled.emit(True))
        menu.addAction(dyn_act)

        stat_act = QAction("😤 气鼓鼓按扁八条", self, checkable=True)
        stat_act.setChecked(not self.settings.pet_dynamic_mode)
        stat_act.triggered.connect(lambda: self.mode_toggled.emit(False))
        menu.addAction(stat_act)

        menu.addSeparator()
        hide_act = QAction("🙈 暂时隐藏桌面八条", self)
        hide_act.triggered.connect(self.hide_requested.emit)
        menu.addAction(hide_act)

        menu.exec_(event.globalPos())
