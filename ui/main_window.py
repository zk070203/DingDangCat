from __future__ import annotations

import json
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QAction,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.archiver import SafeArchiver
from core.config import (
    ASSETS_DIR,
    RECENT_PATH,
    THEME_PRESETS,
    AppSettings,
    get_primary_desktop,
    load_settings,
    save_settings,
)
from core.desktop_locator import DualModeDesktopLocator, is_fullscreen_busy
from core.desktop_watcher import DesktopWatcherThread, is_ignored_file
from core.smart_classifier import PredictionResult, SmartDesktopClassifier
from core.sound_fx import SOUND_PRESETS, play_effect
from ui.desktop_pet import DesktopPetWidget
from ui.highlight_overlay import OverlaySession
from ui.styles import FLUENT_QSS
from ui.widgets import (
    FolderBarChart,
    RoundBaTiaoAvatarWidget,
    ThemePreviewWidget,
    TrainingCurveChart,
)


@dataclass
class RecentEventItem:
    file_path: str
    file_name: str
    arrived_at: str
    suggested_folder: str
    suggested_path: str
    confidence: float
    reason: str
    engine: str = "win32_listview"


def _create_sample_docx(target_path: Path, title: str, body: str) -> None:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        f"<w:p><w:r><w:t>{title}</w:t></w:r></w:p>"
        f"<w:p><w:r><w:t>{body}</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    with zipfile.ZipFile(target_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc_xml)


def _app_icon() -> QIcon:
    ico = ASSETS_DIR / "dingdangcat.ico"
    if ico.exists():
        return QIcon(str(ico))
    png = ASSETS_DIR / "batiao_round_avatar.png"
    return QIcon(str(png)) if png.exists() else QIcon()


class MainWindow(QMainWindow):
    def __init__(self, start_watcher: bool = True, show_pet: bool = True) -> None:
        super().__init__()
        self.settings: AppSettings = load_settings()
        self.setWindowTitle("盯档猫 · 桌面新文件高亮与智能归档")
        self.setWindowIcon(_app_icon())
        # Compact ~2/3 size by default, freely resizable down to 520x360 and up to fullscreen
        w = max(520, self.settings.window_width)
        h = max(360, self.settings.window_height)
        self.resize(w, h)
        self.setMinimumSize(520, 360)
        self.setStyleSheet(FLUENT_QSS)

        self.classifier = SmartDesktopClassifier(excluded_folders=self.settings.excluded_folders)
        self.classifier.load_or_train()
        self.locator = DualModeDesktopLocator()
        self.archiver = SafeArchiver()

        self.recent_items: List[RecentEventItem] = self._load_recent()
        self.active_overlays: List[OverlaySession] = []
        self.archive_rows: List[PredictionResult] = []
        self.paused = False
        self._force_quit = False

        self._resize_save_timer = QTimer(self)
        self._resize_save_timer.setSingleShot(True)
        self._resize_save_timer.setInterval(400)
        self._resize_save_timer.timeout.connect(self._persist_window_size)

        self._init_ui()
        self._init_tray()
        self._init_pet(show_pet)
        self._refresh_all_views()
        self._apply_responsive_layout()

        self.watcher: Optional[DesktopWatcherThread] = None
        if start_watcher:
            self.watcher = DesktopWatcherThread(self)
            self.watcher.file_arrived.connect(self._on_file_arrived)
            self.watcher.file_removed.connect(self._on_file_removed)
            self.watcher.start()

    # ------------------------------------------------------------------ Responsive Resize
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout()
        self._resize_save_timer.start()

    def _persist_window_size(self) -> None:
        self.settings.window_width = self.width()
        self.settings.window_height = self.height()
        save_settings(self.settings)

    def _apply_responsive_layout(self) -> None:
        w = self.width()
        if w < 660:
            self.sidebar.setFixedWidth(156)
            self.avatar_widget.set_avatar_size(68)
            self.brand_sub.setVisible(False)
        elif w < 880:
            self.sidebar.setFixedWidth(180)
            self.avatar_widget.set_avatar_size(84)
            self.brand_sub.setVisible(True)
        else:
            self.sidebar.setFixedWidth(216)
            self.avatar_widget.set_avatar_size(94)
            self.brand_sub.setVisible(True)

        # Adapt settings buttons/preview so 760x510 fits cleanly with zero horizontal overflow
        narrow = w < 860
        if hasattr(self, "preview_widget"):
            self.preview_widget.setVisible(not narrow)
        if hasattr(self, "btn_mode_dyn") and hasattr(self, "btn_mode_stat"):
            if narrow:
                self.btn_mode_dyn.setText("👋 挥手跳跃")
                self.btn_mode_stat.setText("😤 气鼓按扁")
            else:
                self.btn_mode_dyn.setText("👋 挥手跳跃八条")
                self.btn_mode_stat.setText("😤 气鼓鼓按扁八条")

    # ------------------------------------------------------------------ UI setup
    def _init_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootCanvas")
        self.setCentralWidget(root)
        main_lay = QHBoxLayout(root)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # Sidebar
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(198)
        sb_lay = QVBoxLayout(self.sidebar)
        sb_lay.setContentsMargins(14, 16, 14, 14)
        sb_lay.setSpacing(8)

        # Top-left enlarged Round BaTiao Avatar (matching user screenshot region)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(6)
        brand_col.setAlignment(Qt.AlignHCenter)

        self.avatar_widget = RoundBaTiaoAvatarWidget(size=84)
        self.avatar_widget.clicked.connect(
            lambda: play_effect(self.settings.sound_preset, self.settings.sound_volume, self.settings.sound_custom_path)
        )
        brand_col.addWidget(self.avatar_widget, 0, Qt.AlignHCenter)

        brand = QLabel("盯档猫")
        brand.setObjectName("BrandTitle")
        brand.setAlignment(Qt.AlignCenter)
        self.brand_sub = QLabel("专盯桌面新文件")
        self.brand_sub.setObjectName("BrandSub")
        self.brand_sub.setAlignment(Qt.AlignCenter)
        brand_col.addWidget(brand)
        brand_col.addWidget(self.brand_sub)
        sb_lay.addLayout(brand_col)
        sb_lay.addSpacing(8)

        self.nav_buttons: List[QPushButton] = []
        nav_specs = [
            ("🐾 逮住新文件", 0),
            ("🗂️ 桌面一键归档", 1),
            ("🐱 猫猫设置", 2),
            ("✨ 成长日记", 3),
        ]
        for label, idx in nav_specs:
            btn = QPushButton(label)
            btn.setProperty("nav", "true")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c, i=idx: self.switch_tab(i))
            sb_lay.addWidget(btn)
            self.nav_buttons.append(btn)

        sb_lay.addStretch()

        self.guard_pill = QLabel("🟢 紧盯桌面中")
        self.guard_pill.setAlignment(Qt.AlignCenter)
        self.guard_pill.setStyleSheet(
            "background:#ECFDF5;color:#047857;border:1px solid #A7F3D0;"
            "border-radius:10px;padding:7px 8px;font-size:13px;font-weight:700;"
        )
        sb_lay.addWidget(self.guard_pill)

        self.pause_btn = QPushButton("打个盹（暂停）")
        self.pause_btn.setObjectName("SecondaryBtn")
        self.pause_btn.setCursor(Qt.PointingHandCursor)
        self.pause_btn.clicked.connect(self.toggle_pause)
        sb_lay.addWidget(self.pause_btn)

        main_lay.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        main_lay.addWidget(self.stack, 1)

        self.stack.addWidget(self._wrap_scroll(self._build_radar_page()))
        self.stack.addWidget(self._build_archive_page())
        self.stack.addWidget(self._wrap_scroll(self._build_settings_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_ai_page()))

        self.switch_tab(0)

    @staticmethod
    def _wrap_scroll(inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner.setStyleSheet("background:transparent;")
        sc.setWidget(inner)
        return sc

    def switch_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 1 and not self.archive_rows:
            self.scan_desktop_for_archive()

    def _make_big_metric_card(self, title: str, value: str, extra: str = "") -> tuple[QFrame, QLabel, Optional[QLabel]]:
        card = QFrame()
        card.setProperty("card", "true")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 13, 18, 13)
        lay.setSpacing(4)
        lbl = QLabel(title)
        lbl.setObjectName("MetricLabel")
        lay.addWidget(lbl)

        val_row = QHBoxLayout()
        val = QLabel(value)
        val.setObjectName("MetricValue")
        val_row.addWidget(val)
        extra_lbl = None
        if extra:
            extra_lbl = QLabel(extra)
            extra_lbl.setStyleSheet(
                "background:#EEF4FF;color:#1E40AF;border-radius:8px;padding:3px 9px;font-size:12px;font-weight:600;"
            )
            val_row.addSpacing(8)
            val_row.addWidget(extra_lbl)
        val_row.addStretch()
        lay.addLayout(val_row)
        return card, val, extra_lbl

    # ------------------------------------------------------------------ Page 0: Radar
    def _build_radar_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        top_hdr = QHBoxLayout()
        top_hdr.setSpacing(8)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t = QLabel("盯档猫雷达")
        t.setObjectName("PageTitle")
        s = QLabel("不挡点击、不改壁纸，错过 12 秒可重亮")
        s.setObjectName("PageSubtitle")
        s.setWordWrap(True)
        title_col.addWidget(t)
        title_col.addWidget(s)
        top_hdr.addLayout(title_col, 1)

        tips_btn = QPushButton("小贴士")
        tips_btn.setObjectName("PlayfulLinkBtn")
        tips_btn.setCursor(Qt.PointingHandCursor)
        tips_btn.clicked.connect(self._show_tips_dialog)
        top_hdr.addWidget(tips_btn)

        demo_btn = QPushButton("✨ 测试文件")
        demo_btn.setObjectName("AmberBtn")
        demo_btn.setCursor(Qt.PointingHandCursor)
        demo_btn.clicked.connect(self.trigger_demo_file)
        top_hdr.addWidget(demo_btn)
        lay.addLayout(top_hdr)

        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(12)
        c1, self.m_captured, self.m_engine_tag = self._make_big_metric_card(
            "累计逮住新文件", f"{self.settings.total_captured} 个", "双模盯梢"
        )
        c2, self.m_folders, self.m_archived_tag = self._make_big_metric_card(
            "已学桌面猫窝", f"{len(self.classifier.class_names)} 个", f"已回窝 {self.archiver.active_count()} 次"
        )
        metrics_row.addWidget(c1, 1)
        metrics_row.addWidget(c2, 1)
        lay.addLayout(metrics_row)

        card = QFrame()
        card.setProperty("card", "true")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 14, 16, 14)
        c_lay.setSpacing(10)

        head = QHBoxLayout()
        hl = QLabel("最近溜上桌面的文件（最多记 10 个）")
        hl.setObjectName("CardSectionTitle")
        head.addWidget(hl, 1)

        clear_btn = QPushButton("清空")
        clear_btn.setObjectName("SecondaryBtn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self.clear_recent)
        head.addWidget(clear_btn)
        c_lay.addLayout(head)

        self.recent_empty_lbl = QLabel(
            "🐱 八条正趴在桌角待命呢～\n"
            "往桌面粘贴文件，或点右上角「✨ 扔个测试文件」试试！"
        )
        self.recent_empty_lbl.setAlignment(Qt.AlignCenter)
        self.recent_empty_lbl.setStyleSheet(
            "background:#F7FAFF;border:2px dashed #CFE0FA;border-radius:13px;"
            "color:#4B5E86;font-size:15px;padding:24px;line-height:1.5;"
        )
        c_lay.addWidget(self.recent_empty_lbl, 1)

        self.recent_table = QTableWidget(0, 4)
        self.recent_table.setHorizontalHeaderLabels(["时间", "文件名", "猜去向", "操作"])
        self.recent_table.verticalHeader().setVisible(False)
        self.recent_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.recent_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hdr = self.recent_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        self.recent_table.setColumnWidth(3, 148)
        self.recent_table.setMinimumHeight(170)
        c_lay.addWidget(self.recent_table, 1)

        lay.addWidget(card, 1)
        return page

    # ------------------------------------------------------------------ Page 1: Smart Archiver
    def _build_archive_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        top_bar = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel("桌面一键归档（按内容分进对应文件夹）")
        t.setObjectName("PageTitle")
        s = QLabel("① 扫描桌面散落文件(不动快捷方式) ➔ ② 读正文匹配桌面已有文件夹 ➔ ③ 你点「移进去」才移动，可随时退回")
        s.setObjectName("PageSubtitle")
        s.setWordWrap(True)
        col.addWidget(t)
        col.addWidget(s)
        top_bar.addLayout(col, 1)

        retrain_btn = QPushButton("🔄 重新学习目录")
        retrain_btn.setObjectName("SecondaryBtn")
        retrain_btn.setCursor(Qt.PointingHandCursor)
        retrain_btn.clicked.connect(self.retrain_model)
        top_bar.addWidget(retrain_btn)

        scan_btn = QPushButton("🔍 扫描桌面文件")
        scan_btn.setObjectName("PrimaryBtn")
        scan_btn.setCursor(Qt.PointingHandCursor)
        scan_btn.clicked.connect(self.scan_desktop_for_archive)
        top_bar.addWidget(scan_btn)
        lay.addLayout(top_bar)

        card = QFrame()
        card.setProperty("card", "true")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(14, 14, 14, 14)
        c_lay.setSpacing(10)

        self.archive_table = QTableWidget(0, 6)
        self.archive_table.setHorizontalHeaderLabels(
            ["选", "桌面文件", "正文/画面特征", "推荐猫窝（可改选）", "把握", "操作"]
        )
        self.archive_table.verticalHeader().setVisible(False)
        self.archive_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hdr = self.archive_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Fixed)
        self.archive_table.setColumnWidth(0, 38)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        self.archive_table.setColumnWidth(3, 175)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.Fixed)
        self.archive_table.setColumnWidth(5, 96)
        c_lay.addWidget(self.archive_table, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.archive_hint = QLabel("提示：只有你点「移进去/清理」才会移动。")
        self.archive_hint.setStyleSheet("color:#52627A;font-size:13px;")
        bottom.addWidget(self.archive_hint, 1)

        pick_btn = QPushButton("✅ 勾选推荐项")
        pick_btn.setObjectName("SecondaryBtn")
        pick_btn.setCursor(Qt.PointingHandCursor)
        pick_btn.clicked.connect(self.check_recommended_archive_items)
        bottom.addWidget(pick_btn)

        self.open_last_dir_btn = QPushButton("📂 打开目标")
        self.open_last_dir_btn.setObjectName("SecondaryBtn")
        self.open_last_dir_btn.setCursor(Qt.PointingHandCursor)
        self.open_last_dir_btn.setVisible(False)
        self.open_last_dir_btn.clicked.connect(self._open_last_archived_dir)
        bottom.addWidget(self.open_last_dir_btn)

        undo_btn = QPushButton("↩ 撤回上步")
        undo_btn.setObjectName("SecondaryBtn")
        undo_btn.setCursor(Qt.PointingHandCursor)
        undo_btn.clicked.connect(self.undo_last_archive)
        bottom.addWidget(undo_btn)

        self.batch_undo_btn = QPushButton(f"⏪ 批量移回 ({self.archiver.active_count()})")
        self.batch_undo_btn.setObjectName("SecondaryBtn")
        self.batch_undo_btn.setCursor(Qt.PointingHandCursor)
        self.batch_undo_btn.clicked.connect(self.open_batch_undo_dialog)
        bottom.addWidget(self.batch_undo_btn)

        batch_btn = QPushButton("📦 批量执行已选")
        batch_btn.setObjectName("PrimaryBtn")
        batch_btn.setCursor(Qt.PointingHandCursor)
        batch_btn.clicked.connect(self.batch_archive_checked)
        bottom.addWidget(batch_btn)
        c_lay.addLayout(bottom)

        lay.addWidget(card, 1)
        return page

    # ------------------------------------------------------------------ Page 2: Settings (XiaoJingYu style)
    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        hdr_row = QHBoxLayout()
        t = QLabel("猫猫设置")
        t.setObjectName("PageTitle")
        hdr_row.addWidget(t)
        hdr_row.addStretch()
        slogan = QLabel("顺手又可爱 ~")
        slogan.setObjectName("PlayfulTag")
        hdr_row.addWidget(slogan)
        lay.addLayout(hdr_row)

        # Card 1: 桌面八条挂件 (XiaoJingYu 挂件显示 + 动态跳跃/静态气鼓鼓切换 + 小黄鸭音效!)
        c_pet = QFrame()
        c_pet.setProperty("card", "true")
        cp_lay = QVBoxLayout(c_pet)
        cp_lay.setContentsMargins(18, 15, 18, 15)
        cp_lay.setSpacing(11)

        pet_hdr = QHBoxLayout()
        cp_title = QLabel("桌面八条挂件")
        cp_title.setObjectName("CardSectionTitle")
        pet_hdr.addWidget(cp_title)
        pet_hdr.addStretch()

        self.cb_pet_enabled = QCheckBox("在桌面上显示八条")
        self.cb_pet_enabled.setChecked(self.settings.pet_enabled)
        self.cb_pet_enabled.stateChanged.connect(self._on_pet_toggle)
        pet_hdr.addWidget(self.cb_pet_enabled)
        cp_lay.addLayout(pet_hdr)

        # Mode switch row (Dynamic jumping vs Static pouting)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        ml = QLabel("挂件模式")
        ml.setFixedWidth(74)
        self.btn_mode_dyn = QPushButton("👋 挥手跳跃八条")
        self.btn_mode_dyn.setCursor(Qt.PointingHandCursor)
        self.btn_mode_dyn.clicked.connect(lambda: self._set_pet_dynamic_mode(True))
        self.btn_mode_stat = QPushButton("😤 气鼓鼓按扁八条")
        self.btn_mode_stat.setCursor(Qt.PointingHandCursor)
        self.btn_mode_stat.clicked.connect(lambda: self._set_pet_dynamic_mode(False))
        gif_btn = QPushButton("导入GIF")
        gif_btn.setObjectName("SecondaryBtn")
        gif_btn.setCursor(Qt.PointingHandCursor)
        gif_btn.clicked.connect(self._choose_custom_gif)
        mode_row.addWidget(ml)
        mode_row.addWidget(self.btn_mode_dyn, 1)
        mode_row.addWidget(self.btn_mode_stat, 1)
        mode_row.addWidget(gif_btn)
        cp_lay.addLayout(mode_row)

        # Row: 挂件大小
        pr1 = QHBoxLayout()
        pl1 = QLabel("大小")
        pl1.setFixedWidth(74)
        self.pet_size_slider = QSlider(Qt.Horizontal)
        self.pet_size_slider.setRange(1, 10)
        self.pet_size_slider.setValue(self.settings.pet_size_level)
        self.pet_size_slider.valueChanged.connect(self._on_pet_size_changed)
        self.pet_size_lbl = QLabel(str(self.settings.pet_size_level))
        self.pet_size_lbl.setFixedWidth(44)
        self.pet_size_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        pr1.addWidget(pl1)
        pr1.addWidget(self.pet_size_slider, 1)
        pr1.addWidget(self.pet_size_lbl)
        cp_lay.addLayout(pr1)

        # Row: 音效 (XiaoJingYu style)
        pr2 = QHBoxLayout()
        pl2 = QLabel("音效")
        pl2.setFixedWidth(64)
        self.sound_combo = QComboBox()
        self._sound_keys = list(SOUND_PRESETS.keys())
        for k in self._sound_keys:
            self.sound_combo.addItem(SOUND_PRESETS[k])
        if self.settings.sound_preset in self._sound_keys:
            self.sound_combo.setCurrentIndex(self._sound_keys.index(self.settings.sound_preset))
        self.sound_combo.currentIndexChanged.connect(self._on_sound_changed)
        test_snd_btn = QPushButton("试听")
        test_snd_btn.setObjectName("SecondaryBtn")
        test_snd_btn.setCursor(Qt.PointingHandCursor)
        test_snd_btn.clicked.connect(
            lambda: play_effect(self.settings.sound_preset, self.settings.sound_volume, self.settings.sound_custom_path)
        )
        cust_snd_btn = QPushButton("自定义")
        cust_snd_btn.setObjectName("SecondaryBtn")
        cust_snd_btn.setCursor(Qt.PointingHandCursor)
        cust_snd_btn.clicked.connect(self._choose_custom_sound)
        pr2.addWidget(pl2)
        pr2.addWidget(self.sound_combo, 1)
        pr2.addWidget(test_snd_btn)
        pr2.addWidget(cust_snd_btn)
        cp_lay.addLayout(pr2)

        # Row: 音量
        pr3 = QHBoxLayout()
        pl3 = QLabel("音量")
        pl3.setFixedWidth(74)
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(self.settings.sound_volume)
        self.vol_slider.valueChanged.connect(self._on_volume_changed)
        self.vol_lbl = QLabel(f"{self.settings.sound_volume}%")
        self.vol_lbl.setFixedWidth(44)
        self.vol_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        pr3.addWidget(pl3)
        pr3.addWidget(self.vol_slider, 1)
        pr3.addWidget(self.vol_lbl)
        cp_lay.addLayout(pr3)
        lay.addWidget(c_pet)

        # Card 2: 文件亮框外观 + 内嵌实时预览
        c_frame = QFrame()
        c_frame.setProperty("card", "true")
        cf_lay = QVBoxLayout(c_frame)
        cf_lay.setContentsMargins(18, 15, 18, 15)
        cf_lay.setSpacing(10)
        cf_title = QLabel("文件亮框外观（趴框小八条）")
        cf_title.setObjectName("CardSectionTitle")
        cf_lay.addWidget(cf_title)

        top_split = QHBoxLayout()
        top_split.setSpacing(14)

        left_ctrl = QVBoxLayout()
        left_ctrl.setSpacing(10)
        theme_grid = QGridLayout()
        theme_grid.setSpacing(8)
        self.theme_btns: Dict[str, QPushButton] = {}
        for idx, (key, info) in enumerate(THEME_PRESETS.items()):
            b = QPushButton(info["name"])
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c, k=key: self._select_theme(k))
            theme_grid.addWidget(b, idx // 2, idx % 2)
            self.theme_btns[key] = b
        left_ctrl.addLayout(theme_grid)

        dr = QHBoxLayout()
        dl = QLabel("亮框时长")
        dl.setFixedWidth(74)
        self.dur_slider = QSlider(Qt.Horizontal)
        self.dur_slider.setRange(5, 30)
        self.dur_slider.setValue(self.settings.duration_seconds)
        self.dur_slider.valueChanged.connect(self._on_duration_changed)
        self.dur_val_lbl = QLabel(f"{self.settings.duration_seconds} 秒")
        self.dur_val_lbl.setFixedWidth(46)
        self.dur_val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        dr.addWidget(dl)
        dr.addWidget(self.dur_slider, 1)
        dr.addWidget(self.dur_val_lbl)
        left_ctrl.addLayout(dr)

        self.cb_peek = QCheckBox("亮框顶沿趴着一只小八条（小巧不挡视线）")
        self.cb_peek.setChecked(self.settings.cat_ears_enabled)
        self.cb_peek.stateChanged.connect(self._save_toggles)
        left_ctrl.addWidget(self.cb_peek)

        self.cb_breath = QCheckBox("柔和呼吸光晕动效")
        self.cb_breath.setChecked(self.settings.breathing_animation)
        self.cb_breath.stateChanged.connect(self._save_toggles)
        left_ctrl.addWidget(self.cb_breath)

        top_split.addLayout(left_ctrl, 1)

        th = self.settings.theme()
        self.preview_widget = ThemePreviewWidget(
            th["primary"],
            th["glow"],
            self.settings.breathing_animation,
            self.settings.cat_ears_enabled,
        )
        top_split.addWidget(self.preview_widget, 0, Qt.AlignCenter)
        cf_lay.addLayout(top_split)
        lay.addWidget(c_frame)

        # Card 3: 猫猫守则
        c_rules = QFrame()
        c_rules.setProperty("card", "true")
        cr_lay = QVBoxLayout(c_rules)
        cr_lay.setContentsMargins(18, 14, 18, 14)
        cr_lay.setSpacing(8)
        cr_title = QLabel("猫猫守则")
        cr_title.setObjectName("CardSectionTitle")
        cr_lay.addWidget(cr_title)

        self.cb_capsule = QCheckBox("亮框时弹出「送回猫窝」小气泡")
        self.cb_capsule.setChecked(self.settings.smart_capsule_enabled)
        self.cb_capsule.stateChanged.connect(self._save_toggles)
        cr_lay.addWidget(self.cb_capsule)

        self.cb_ambig = QCheckBox("遇到同名图标分不清时跳过（宁可不框也不框错）")
        self.cb_ambig.setChecked(self.settings.ambiguous_skip)
        self.cb_ambig.stateChanged.connect(self._save_toggles)
        cr_lay.addWidget(self.cb_ambig)

        self.cb_dnd = QCheckBox("全屏看剧或打游戏时乖乖安静免打扰")
        self.cb_dnd.setChecked(self.settings.fullscreen_dnd)
        self.cb_dnd.stateChanged.connect(self._save_toggles)
        cr_lay.addWidget(self.cb_dnd)
        lay.addWidget(c_rules)
        lay.addStretch()

        self._update_theme_buttons()
        self._update_pet_mode_buttons()
        return page

    # ------------------------------------------------------------------ Page 3: AI & Vibe Coding
    def _build_ai_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        t = QLabel("盯档猫的成长日记")
        t.setObjectName("PageTitle")
        s = QLabel("AI 大脑学习曲线、桌面猫窝分布与 Vibe Coding 11 轮演进故事。")
        s.setObjectName("PageSubtitle")
        lay.addWidget(t)
        lay.addWidget(s)

        charts_row = QHBoxLayout()
        charts_row.setSpacing(12)

        c1 = QFrame()
        c1.setProperty("card", "true")
        c1_lay = QVBoxLayout(c1)
        c1_lay.setContentsMargins(14, 12, 14, 12)
        c1_t = QLabel("MLP 神经网络学习曲线")
        c1_t.setObjectName("CardSectionTitle")
        c1_lay.addWidget(c1_t)
        self.curve_chart = TrainingCurveChart()
        c1_lay.addWidget(self.curve_chart)
        charts_row.addWidget(c1, 1)

        c2 = QFrame()
        c2.setProperty("card", "true")
        c2_lay = QVBoxLayout(c2)
        c2_lay.setContentsMargins(14, 12, 14, 12)
        c2_t = QLabel("桌面猫窝分布（Top 7）")
        c2_t.setObjectName("CardSectionTitle")
        c2_lay.addWidget(c2_t)
        self.folder_chart = FolderBarChart()
        c2_lay.addWidget(self.folder_chart)
        charts_row.addWidget(c2, 1)
        lay.addLayout(charts_row)

        vibe_card = QFrame()
        vibe_card.setProperty("card", "true")
        v_lay = QVBoxLayout(vibe_card)
        v_lay.setContentsMargins(18, 14, 18, 14)
        v_lay.setSpacing(6)
        vt = QLabel("Vibe Coding 11 轮进化历程")
        vt.setObjectName("CardSectionTitle")
        v_lay.addWidget(vt)

        rounds = [
            "第 1~4 轮（V1.0 基础原型）：明确「桌面新文件定位」，同名消歧跳过、穿透点击与托盘控制。",
            "第 5~6 轮（防错过与读懂内容）：最近到达记录板 + 多格式正文提取与自学习 MLP 神经网络。",
            "第 7~8 轮（双模定位与安全闭环）：Win32+OpenCV 双保险定位、推荐气泡、防覆盖与一键撤销。",
            "第 9~10 轮（盯档猫 & 呆猫八条）：小鲸鱼风自适应紧凑大字号 UI，四态八条透明抠图 + 桌面跳跃挂件 + 小黄鸭音效。",
            "第 11 轮（真实语义归档与双态Q弹八条）：确立归入/留桌/清理三类真实桌面意图与密码自动脱敏，新增课堂演示级「批量移回」，接入原版按压/松开双段小黄鸭音效与气鼓鼓按扁回弹动效。",
        ]
        for line in rounds:
            lbl = QLabel("• " + line)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color:#334155;font-size:13px;padding:1px 0;")
            v_lay.addWidget(lbl)

        lay.addWidget(vibe_card)
        return page

    # ------------------------------------------------------------------ Tray & Pet
    def _init_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(_app_icon())
        self.tray.setToolTip("盯档猫（紧盯桌面中）")
        self.tray.activated.connect(self._on_tray_activated)
        self._rebuild_tray_menu()
        self.tray.show()

    def _init_pet(self, show_pet: bool) -> None:
        self.pet = DesktopPetWidget(self.settings)
        self.pet.open_main_requested.connect(self._show_main_window)
        self.pet.mode_toggled.connect(self._set_pet_dynamic_mode)
        self.pet.hide_requested.connect(self._hide_pet_from_menu)
        self.pet.position_changed.connect(self._save_pet_position)
        if show_pet and self.settings.pet_enabled:
            self.pet.show()

    def _rebuild_tray_menu(self) -> None:
        menu = QMenu()
        show_act = QAction("打开盯档猫主界面", self)
        show_act.triggered.connect(self._show_main_window)
        menu.addAction(show_act)

        recent_menu = menu.addMenu("最近溜上桌面的文件（点我重亮）")
        if not self.recent_items:
            empty = QAction("暂无记录喵~", self)
            empty.setEnabled(False)
            recent_menu.addAction(empty)
        else:
            for item in self.recent_items[:5]:
                act = QAction(f"🎯 {item.file_name}", self)
                act.triggered.connect(lambda _c, p=item.file_path: self.relocate_file(p))
                recent_menu.addAction(act)

        menu.addSeparator()
        pet_act = QAction("隐藏桌面八条" if self.settings.pet_enabled else "唤出桌面八条", self)
        pet_act.triggered.connect(self._toggle_pet_visibility)
        menu.addAction(pet_act)

        pause_act = QAction("醒醒继续盯（恢复）" if self.paused else "打个盹（暂停监听）", self)
        pause_act.triggered.connect(self.toggle_pause)
        menu.addAction(pause_act)

        quit_act = QAction("退出盯档猫", self)
        quit_act.triggered.connect(self.quit_application)
        menu.addAction(quit_act)
        self.tray.setContextMenu(menu)

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self._show_main_window()

    def _show_main_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        if not self._force_quit and self.tray.isVisible():
            self.hide()
            self.tray.showMessage("盯档猫", "猫猫已蹲到右下角托盘里继续盯梢啦~", QSystemTrayIcon.Information, 2000)
            event.ignore()
            return
        super().closeEvent(event)

    def quit_application(self) -> None:
        self._force_quit = True
        for ov in list(self.active_overlays):
            ov.close_all()
        if self.pet:
            self.pet.close()
        if self.watcher:
            self.watcher.stop()
            self.watcher.wait(1200)
        self.tray.hide()
        QApplication.quit()

    # ------------------------------------------------------------------ Logic & Handlers
    def _show_tips_dialog(self) -> None:
        QMessageBox.information(
            self,
            "盯档猫使用小贴士",
            "1. 桌面上那只小八条可以随时点它：「挥手跳跃八条」点击会挥手蹦跳；「气鼓鼓按扁八条」按下去变扁、松手Q弹回弹且不会串图，配合原版按压/松开双段小黄鸭音效！\n\n"
            "2. 往桌面粘贴/拖入新文件时，盯档猫会用小巧的趴框八条+彩色方框标出位置，不挡点击，错过 12 秒可在「逮住新文件」里点再盯一下。\n\n"
            "3. 在「桌面一键归档」里，猫猫会按真实意图区分「推荐归入 / 保留桌面 / 空文件建议清理」并自动脱敏密码文本，支持「批量移回」随时复原。",
        )

    def _load_recent(self) -> List[RecentEventItem]:
        if RECENT_PATH.exists():
            try:
                raw = json.loads(RECENT_PATH.read_text(encoding="utf-8"))
                return [RecentEventItem(**item) for item in raw][:10]
            except Exception:
                pass
        return []

    def _save_recent(self) -> None:
        RECENT_PATH.write_text(
            json.dumps([asdict(x) for x in self.recent_items[:10]], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _refresh_all_views(self) -> None:
        self.m_captured.setText(f"{self.settings.total_captured} 个")
        self.m_folders.setText(f"{len(self.classifier.class_names)} 个")
        if self.m_archived_tag:
            self.m_archived_tag.setText(f"已回窝 {self.archiver.active_count()} 次")
        if hasattr(self, "batch_undo_btn"):
            self.batch_undo_btn.setText(f"⏪ 批量移回 ({self.archiver.active_count()})")
        self._refresh_recent_table()
        self.curve_chart.set_history(
            self.classifier.train_history.get("loss", []),
            self.classifier.train_history.get("acc", []),
        )
        self.folder_chart.set_data(self.classifier.folder_sample_counts)
        self._rebuild_tray_menu()

    def _refresh_recent_table(self) -> None:
        has_items = len(self.recent_items) > 0
        self.recent_empty_lbl.setVisible(not has_items)
        self.recent_table.setVisible(has_items)
        self.recent_table.setRowCount(len(self.recent_items))
        for r, item in enumerate(self.recent_items):
            self.recent_table.setItem(r, 0, QTableWidgetItem(item.arrived_at))
            self.recent_table.setItem(r, 1, QTableWidgetItem(item.file_name))
            pct = int(round(item.confidence * 100))
            self.recent_table.setItem(r, 2, QTableWidgetItem(f"🏡 {item.suggested_folder} ({pct}%)"))

            cell = QWidget()
            cl = QHBoxLayout(cell)
            cl.setContentsMargins(3, 3, 3, 3)
            cl.setSpacing(6)
            btn_loc = QPushButton("再盯")
            btn_loc.setObjectName("SmallActionBtn")
            btn_loc.setCursor(Qt.PointingHandCursor)
            btn_loc.clicked.connect(lambda _c, p=item.file_path: self.relocate_file(p))

            btn_arc = QPushButton("回窝")
            btn_arc.setObjectName("SecondaryBtn")
            btn_arc.setCursor(Qt.PointingHandCursor)
            btn_arc.clicked.connect(
                lambda _c, p=item.file_path, d=item.suggested_path: self._archive_with_feedback(p, d)
            )
            cl.addWidget(btn_loc)
            cl.addWidget(btn_arc)
            self.recent_table.setCellWidget(r, 3, cell)
            self.recent_table.setRowHeight(r, 46)

    def _on_file_arrived(self, path_str: str) -> None:
        if self.paused:
            return
        if self.settings.fullscreen_dnd and is_fullscreen_busy():
            return
        QTimer.singleShot(650, lambda p=path_str: self._process_new_file(p))

    def _on_file_removed(self, path_str: str) -> None:
        low = path_str.lower()
        before = len(self.recent_items)
        self.recent_items = [it for it in self.recent_items if it.file_path.lower() != low]
        if len(self.recent_items) != before:
            self._save_recent()
            self._refresh_all_views()

    def _process_new_file(self, path_str: str) -> None:
        p = Path(path_str)
        if not p.exists() or is_ignored_file(p):
            return
        pred = self.classifier.predict(p)
        best = pred.best_folder
        loc = self.locator.locate_file(p, ambiguous_skip=self.settings.ambiguous_skip)

        item = RecentEventItem(
            file_path=str(p),
            file_name=p.name,
            arrived_at=datetime.now().strftime("%H:%M:%S"),
            suggested_folder=best.folder_name if best else "未分类",
            suggested_path=best.folder_path if best else "",
            confidence=best.probability if best else 0.0,
            reason=loc.detail if loc.ambiguous else pred.reason,
            engine=loc.engine,
        )
        self.recent_items = [x for x in self.recent_items if x.file_path.lower() != str(p).lower()]
        self.recent_items.insert(0, item)
        self.recent_items = self.recent_items[:10]
        self.settings.total_captured += 1
        save_settings(self.settings)
        self._save_recent()
        self._refresh_all_views()

        if loc.found and loc.rect is not None:
            self._spawn_overlay(loc.rect, pred)

    def relocate_file(self, path_str: str) -> None:
        p = Path(path_str)
        if not p.exists():
            QMessageBox.information(self, "文件不在桌面啦", f"「{p.name}」已被移出桌面，盯档猫把它从列表清理掉咯。")
            self._on_file_removed(path_str)
            return
        loc = self.locator.locate_file(p, ambiguous_skip=self.settings.ambiguous_skip)
        if not loc.found or loc.rect is None:
            QMessageBox.warning(
                self,
                "暂未看到图标坐标",
                f"暂时没在系统桌面上找到「{p.name}」的图标位置：{loc.detail}\n（可直接在「帮文件回窝」里整理它）",
            )
            return
        pred = self.classifier.predict(p)
        self._spawn_overlay(loc.rect, pred)

    def _spawn_overlay(self, icon_rect: tuple[int, int, int, int], pred: PredictionResult) -> None:
        th = self.settings.theme()
        show_cap = self.settings.smart_capsule_enabled and pred.doc.ext != ".lnk"
        sess = OverlaySession(
            icon_rect=icon_rect,
            prediction=pred,
            primary_hex=th["primary"],
            glow_hex=th["glow"],
            duration_sec=self.settings.duration_seconds,
            breathing=self.settings.breathing_animation,
            cat_ears=self.settings.cat_ears_enabled,
            padding=self.settings.frame_padding,
            show_capsule=show_cap,
            on_archive=self._archive_with_feedback,
            on_undo=self._undo_by_id,
        )
        self.active_overlays = [ov for ov in self.active_overlays if ov.frame.isVisible() or (ov.capsule and ov.capsule.isVisible())]
        self.active_overlays.append(sess)

    def _open_last_archived_dir(self) -> None:
        import os
        for rec in reversed(self.archiver.records):
            if not rec.undone:
                folder = Path(rec.dst_path).parent
                if folder.exists():
                    os.startfile(str(folder))
                    return

    def _archive_with_feedback(self, src_path: str, dst_dir: str) -> Optional[str]:
        if not dst_dir:
            return None
        try:
            pred = self.classifier.predict(src_path)
            rec = self.archiver.archive_file(src_path, dst_dir)
            self.classifier.record_feedback(pred.doc, Path(dst_dir).name)
            self._on_file_removed(src_path)
            self._refresh_all_views()
            if hasattr(self, "open_last_dir_btn"):
                self.open_last_dir_btn.setVisible(True)
            if hasattr(self, "archive_hint"):
                self.archive_hint.setText(f"✅ 已将「{rec.file_name}」移入「{rec.target_folder_name}」！")
            if self.stack.currentIndex() == 1:
                self.scan_desktop_for_archive()
            return rec.record_id
        except Exception as exc:
            QMessageBox.warning(self, "归档失败", str(exc))
            return None

    def _undo_by_id(self, record_id: str) -> bool:
        try:
            self.archiver.undo_record(record_id)
            self._refresh_all_views()
            if self.stack.currentIndex() == 1:
                self.scan_desktop_for_archive()
            return True
        except Exception as exc:
            QMessageBox.warning(self, "撤销失败", str(exc))
            return False

    def undo_last_archive(self) -> None:
        try:
            rec = self.archiver.undo_last()
            if rec is None:
                QMessageBox.information(self, "提示", "最近没有可叼回的文件记录喵~")
                return
            self._refresh_all_views()
            self.scan_desktop_for_archive()
            self.archive_hint.setText(f"✅ 已把「{rec.file_name}」叼回桌面原处！")
        except Exception as exc:
            QMessageBox.warning(self, "撤销失败", str(exc))

    def scan_desktop_for_archive(self) -> None:
        desktop = get_primary_desktop()
        if not desktop.exists():
            return
        files = [
            p for p in sorted(desktop.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)
            if p.is_file() and not is_ignored_file(p) and p.suffix.lower() != ".lnk"
        ]
        self.archive_rows = [self.classifier.predict(p) for p in files[:60]]
        self.archive_table.setRowCount(len(self.archive_rows))
        folder_names = self.classifier.class_names

        for r, pred in enumerate(self.archive_rows):
            chk = QCheckBox()
            chk_wrap = QWidget()
            cw_lay = QHBoxLayout(chk_wrap)
            cw_lay.setContentsMargins(8, 0, 0, 0)
            cw_lay.addWidget(chk)
            self.archive_table.setCellWidget(r, 0, chk_wrap)

            self.archive_table.setItem(r, 1, QTableWidgetItem(pred.doc.name))
            summary_txt = f"{pred.reason}\n{pred.doc.summary_snippet[:38]}"
            self.archive_table.setItem(r, 2, QTableWidgetItem(summary_txt))

            combo = QComboBox()
            if pred.intent == "clean":
                combo.addItem("🗑️ 清理到暂存区（可撤回）")
            elif pred.intent == "keep":
                combo.addItem("📌 保留在桌面（无需整理）")
            combo.addItems(folder_names)
            best = pred.best_folder
            if pred.intent == "move" and best and best.folder_name in folder_names:
                combo.setCurrentText(best.folder_name)
            else:
                combo.setCurrentIndex(0)
            self.archive_table.setCellWidget(r, 3, combo)

            if pred.intent == "clean":
                conf_txt = "建议清理"
            elif pred.intent == "keep":
                conf_txt = "留桌"
            else:
                conf_txt = f"{int(round((best.probability if best else 0.0) * 100))}%"
            self.archive_table.setItem(r, 4, QTableWidgetItem(conf_txt))

            act_wrap = QWidget()
            al = QHBoxLayout(act_wrap)
            al.setContentsMargins(4, 4, 4, 4)
            btn = QPushButton("清理" if pred.intent == "clean" else ("移进去" if pred.intent == "move" else "留桌/移"))
            btn.setObjectName("SmallActionBtn" if pred.intent == "move" else "SecondaryBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda _c, src=pred.doc.path, cb=combo: self._execute_archive_choice(src, cb.currentText())
            )
            al.addWidget(btn)
            self.archive_table.setCellWidget(r, 5, act_wrap)
            self.archive_table.setRowHeight(r, 50)

        move_cnt = sum(1 for p in self.archive_rows if p.intent == "move")
        clean_cnt = sum(1 for p in self.archive_rows if p.intent == "clean")
        keep_cnt = sum(1 for p in self.archive_rows if p.intent == "keep")
        self.archive_hint.setText(f"共 {len(self.archive_rows)} 个：建议归入 {move_cnt}、建议清理 {clean_cnt}、保留桌面 {keep_cnt}。")

    def _execute_archive_choice(self, src_path: str, choice_text: str) -> Optional[str]:
        if choice_text.startswith("📌"):
            QMessageBox.information(self, "保留桌面", "该文件已标记为「保留在桌面」，如需移入某个文件夹请在下拉框改选目标目录。")
            return None
        if choice_text.startswith("🗑️"):
            try:
                rec = self.archiver.clean_to_hold(src_path)
                self._on_file_removed(src_path)
                self._refresh_all_views()
                if hasattr(self, "open_last_dir_btn"):
                    self.open_last_dir_btn.setVisible(True)
                self.archive_hint.setText(f"✅ 已将「{rec.file_name}」移入清理暂存区，可随时撤回。")
                self.scan_desktop_for_archive()
                return rec.record_id
            except Exception as exc:
                QMessageBox.warning(self, "清理失败", str(exc))
                return None
        return self._archive_with_feedback(src_path, self.classifier.class_paths.get(choice_text, ""))

    def check_recommended_archive_items(self) -> None:
        checked = 0
        for r, pred in enumerate(self.archive_rows):
            chk_wrap = self.archive_table.cellWidget(r, 0)
            if not chk_wrap:
                continue
            chk = chk_wrap.findChild(QCheckBox)
            if chk:
                want = pred.intent in ("move", "clean")
                chk.setChecked(want)
                if want:
                    checked += 1
        self.archive_hint.setText(f"已自动勾选 {checked} 个建议整理/清理项（保留桌面的文件未勾选）。")

    def open_batch_undo_dialog(self) -> None:
        records = self.archiver.active_records()
        if not records:
            QMessageBox.information(self, "批量移回桌面", "当前没有已归档或已清理的记录可移回喵~")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("已归档/清理记录 · 批量移回桌面")
        dlg.resize(560, 390)
        dlg.setStyleSheet(FLUENT_QSS)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        tip = QLabel("勾选要放回桌面的文件，或者直接点「一键全部移回桌面」复原：")
        v.addWidget(tip)

        tbl = QTableWidget(len(records), 4)
        tbl.setHorizontalHeaderLabels(["选", "文件名", "当前所在位置", "操作时间"])
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        tbl.setColumnWidth(0, 38)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)

        checks: List[tuple[QCheckBox, str]] = []
        for idx, rec in enumerate(records):
            cb = QCheckBox()
            cb.setChecked(True)
            wrap = QWidget()
            hl = QHBoxLayout(wrap)
            hl.setContentsMargins(8, 0, 0, 0)
            hl.addWidget(cb)
            tbl.setCellWidget(idx, 0, wrap)
            tbl.setItem(idx, 1, QTableWidgetItem(rec.file_name))
            tbl.setItem(idx, 2, QTableWidgetItem(rec.target_folder_name))
            tbl.setItem(idx, 3, QTableWidgetItem(rec.timestamp))
            tbl.setRowHeight(idx, 40)
            checks.append((cb, rec.record_id))
        v.addWidget(tbl, 1)

        btns = QHBoxLayout()
        all_btn = QPushButton("⚡ 一键全部移回桌面")
        all_btn.setObjectName("AmberBtn")
        all_btn.setCursor(Qt.PointingHandCursor)

        sel_btn = QPushButton("⏪ 移回勾选项")
        sel_btn.setObjectName("PrimaryBtn")
        sel_btn.setCursor(Qt.PointingHandCursor)

        def _do_sel() -> None:
            ids = [rid for cb, rid in checks if cb.isChecked()]
            n = self.archiver.undo_batch(ids)
            self._refresh_all_views()
            self.scan_desktop_for_archive()
            self.archive_hint.setText(f"✅ 已批量将 {n} 个文件移回桌面原处！")
            dlg.accept()

        def _do_all() -> None:
            n = self.archiver.undo_all()
            self._refresh_all_views()
            self.scan_desktop_for_archive()
            self.archive_hint.setText(f"✅ 已将全部 {n} 个文件一键复原回桌面！")
            dlg.accept()

        sel_btn.clicked.connect(_do_sel)
        all_btn.clicked.connect(_do_all)
        btns.addStretch()
        btns.addWidget(all_btn)
        btns.addWidget(sel_btn)
        v.addLayout(btns)
        dlg.exec_()

    def batch_archive_checked(self) -> None:
        moved = 0
        for r, pred in enumerate(self.archive_rows):
            chk_wrap = self.archive_table.cellWidget(r, 0)
            combo = self.archive_table.cellWidget(r, 3)
            if not chk_wrap or not isinstance(combo, QComboBox):
                continue
            chk = chk_wrap.findChild(QCheckBox)
            if chk and chk.isChecked() and Path(pred.doc.path).exists():
                choice = combo.currentText()
                if choice.startswith("📌"):
                    continue
                try:
                    if choice.startswith("🗑️"):
                        self.archiver.clean_to_hold(pred.doc.path)
                    else:
                        dst = self.classifier.class_paths.get(choice, "")
                        if not dst:
                            continue
                        self.archiver.archive_file(pred.doc.path, dst)
                        self.classifier.record_feedback(pred.doc, choice)
                    moved += 1
                except Exception:
                    pass
        if moved:
            self._refresh_all_views()
            if hasattr(self, "open_last_dir_btn"):
                self.open_last_dir_btn.setVisible(True)
            self.scan_desktop_for_archive()
            self.archive_hint.setText(f"✅ 已批量处理 {moved} 个文件，随时可点「批量移回」复原。")
        else:
            QMessageBox.information(self, "提示", "请先勾选要移入文件夹或清理的文件（保留桌面的项请先在下拉框选定目标文件夹）。")

    def retrain_model(self) -> None:
        stats = self.classifier.train_from_desktop()
        self._refresh_all_views()
        if self.stack.currentIndex() == 1:
            self.scan_desktop_for_archive()
        QMessageBox.information(
            self,
            "猫猫认窝完成",
            f"盯档猫重新学习了桌面 {stats['num_classes']} 个猫窝（{stats['num_samples']} 组样本），"
            f"学会率 {stats['final_acc']*100:.1f}%！",
        )

    def trigger_demo_file(self) -> None:
        desktop = get_primary_desktop()
        demo_path = desktop / "盯档猫演示_数据库课程实验报告.docx"
        _create_sample_docx(
            demo_path,
            "《数据库系统原理》实验测试报告",
            "本实验基于 SQL Server 与 SSMS 完成图书管理系统的数据表设计、主键外键约束及触发器查询验证。",
        )
        QTimer.singleShot(850, lambda: self._ensure_demo_highlighted(str(demo_path)))

    def _ensure_demo_highlighted(self, path_str: str) -> None:
        if any(x.file_path.lower() == path_str.lower() for x in self.recent_items[:2]):
            return
        self._process_new_file(path_str)

    def clear_recent(self) -> None:
        self.recent_items.clear()
        self._save_recent()
        self._refresh_all_views()

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        if self.watcher:
            self.watcher.set_paused(self.paused)
        if self.paused:
            self.guard_pill.setText("🟡 打盹暂停中")
            self.guard_pill.setStyleSheet(
                "background:#FEF3C7;color:#92400E;border:1px solid #FDE68A;"
                "border-radius:10px;padding:7px 8px;font-size:13px;font-weight:700;"
            )
            self.pause_btn.setText("醒醒继续盯")
            self.tray.setToolTip("盯档猫（打盹暂停中）")
        else:
            self.guard_pill.setText("🟢 紧盯桌面中")
            self.guard_pill.setStyleSheet(
                "background:#ECFDF5;color:#047857;border:1px solid #A7F3D0;"
                "border-radius:10px;padding:7px 8px;font-size:13px;font-weight:700;"
            )
            self.pause_btn.setText("打个盹（暂停）")
            self.tray.setToolTip("盯档猫（紧盯桌面中）")
        self._rebuild_tray_menu()

    # ------------------------------------------------------------------ Pet & Theme Settings Handlers
    def _on_pet_toggle(self) -> None:
        self.settings.pet_enabled = self.cb_pet_enabled.isChecked()
        save_settings(self.settings)
        self.pet.sync_settings(self.settings)
        self._rebuild_tray_menu()

    def _toggle_pet_visibility(self) -> None:
        self.settings.pet_enabled = not self.settings.pet_enabled
        self.cb_pet_enabled.setChecked(self.settings.pet_enabled)
        save_settings(self.settings)
        self.pet.sync_settings(self.settings)
        self._rebuild_tray_menu()

    def _hide_pet_from_menu(self) -> None:
        self.settings.pet_enabled = False
        self.cb_pet_enabled.setChecked(False)
        save_settings(self.settings)
        self.pet.sync_settings(self.settings)
        self._rebuild_tray_menu()

    def _set_pet_dynamic_mode(self, dynamic: bool) -> None:
        self.settings.pet_dynamic_mode = dynamic
        save_settings(self.settings)
        self._update_pet_mode_buttons()
        self.pet.sync_settings(self.settings)

    def _update_pet_mode_buttons(self) -> None:
        dyn = self.settings.pet_dynamic_mode
        for btn, active in ((self.btn_mode_dyn, dyn), (self.btn_mode_stat, not dyn)):
            if active:
                btn.setStyleSheet(
                    "QPushButton{background:#DCE8FF;border:2px solid #3B82F6;border-radius:10px;"
                    "padding:7px 10px;font-size:13px;font-weight:700;color:#1E2B58;}"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton{background:#F8FAFF;border:1px solid #D5E2F5;border-radius:10px;"
                    "padding:7px 10px;font-size:13px;font-weight:600;color:#475569;}"
                )

    def _on_pet_size_changed(self, val: int) -> None:
        self.settings.pet_size_level = val
        self.pet_size_lbl.setText(str(val))
        save_settings(self.settings)
        self.pet.sync_settings(self.settings)

    def _save_pet_position(self, x: int, y: int) -> None:
        self.settings.pet_x = x
        self.settings.pet_y = y
        save_settings(self.settings)

    def _on_sound_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._sound_keys):
            self.settings.sound_preset = self._sound_keys[idx]
            self.settings.sound_custom_path = ""
            save_settings(self.settings)

    def _on_volume_changed(self, val: int) -> None:
        self.settings.sound_volume = val
        self.vol_lbl.setText(f"{val}%")
        save_settings(self.settings)

    def _choose_custom_sound(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择自定义 WAV 音效", "", "WAV 音频 (*.wav)")
        if path:
            self.settings.sound_custom_path = path
            save_settings(self.settings)
            play_effect(self.settings.sound_preset, self.settings.sound_volume, path)

    def _choose_custom_gif(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择八条动态 GIF 素材", "", "GIF 动图 (*.gif)")
        if path:
            self.settings.pet_custom_gif = path
            self.settings.pet_dynamic_mode = True
            save_settings(self.settings)
            self._update_pet_mode_buttons()
            self.pet.sync_settings(self.settings)

    def _select_theme(self, key: str) -> None:
        self.settings.theme_key = key
        save_settings(self.settings)
        self._update_theme_buttons()
        th = self.settings.theme()
        self.preview_widget.set_theme(
            th["primary"], th["glow"], self.settings.breathing_animation, self.settings.cat_ears_enabled
        )

    def _update_theme_buttons(self) -> None:
        for k, b in self.theme_btns.items():
            info = THEME_PRESETS[k]
            active = k == self.settings.theme_key
            border = f"2px solid {info['primary']}" if active else "1px solid #D5E2F5"
            bg = "#FFFBEB" if active and k == "amber" else ("#DCE8FF" if active else "#F8FAFF")
            b.setStyleSheet(
                f"QPushButton{{background:{bg};border:{border};border-radius:10px;padding:7px 8px;font-size:13px;font-weight:700;color:#1E2B58;}}"
            )

    def _on_duration_changed(self, val: int) -> None:
        self.settings.duration_seconds = val
        self.dur_val_lbl.setText(f"{val} 秒")
        save_settings(self.settings)

    def _save_toggles(self) -> None:
        self.settings.cat_ears_enabled = self.cb_peek.isChecked()
        self.settings.breathing_animation = self.cb_breath.isChecked()
        self.settings.smart_capsule_enabled = self.cb_capsule.isChecked()
        self.settings.ambiguous_skip = self.cb_ambig.isChecked()
        self.settings.fullscreen_dnd = self.cb_dnd.isChecked()
        save_settings(self.settings)
        th = self.settings.theme()
        self.preview_widget.set_theme(
            th["primary"], th["glow"], self.settings.breathing_animation, self.settings.cat_ears_enabled
        )
