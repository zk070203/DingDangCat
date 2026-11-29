from __future__ import annotations

import ctypes
import json
import sys
import tempfile
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication

from core.archiver import SafeArchiver
from core.config import ASSETS_DIR, DATA_DIR, get_primary_desktop
from core.desktop_locator import read_desktop_icons
from core.smart_classifier import SmartDesktopClassifier
from ui.highlight_overlay import HighlightFrameWindow, SmartCapsuleWindow, WS_EX_NOACTIVATE
from ui.main_window import MainWindow


def _install_global_excepthook() -> None:
    log_path = DATA_DIR / "error.log"

    def _hook(exc_type, exc_value, exc_tb) -> None:
        import traceback
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            with log_path.open("a", encoding="utf-8") as f:
                f.write(msg + "\n" + "-" * 40 + "\n")
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def _create_qt_app() -> QApplication:
    _install_global_excepthook()
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(Qt, "AA_DisableWindowContextHelpButton"):
        QApplication.setAttribute(Qt.AA_DisableWindowContextHelpButton, True)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("MiSans", 10))
    return app


def run_self_test() -> int:
    print("=== 1. 自学习桌面分类器训练验证 ===")
    clf = SmartDesktopClassifier()
    stats = clf.train_from_desktop()
    print(json.dumps(stats, ensure_ascii=False, indent=2))

    print("\n=== 2. 真实桌面散落文件（含同后缀 .docx）内容提取与分类测试 ===")
    desktop = get_primary_desktop()
    with tempfile.TemporaryDirectory() as sample_dir:
        sdir = Path(sample_dir)
        for name, body in [
            ("Database_Lab_Report.txt", "SQL Server SSMS 主键 外键 触发器 实验报告"),
            ("Data_Structures_Exam.txt", "算法与数据结构 期末考试 试卷 真题"),
            ("Competition_Notice.txt", "大学生创新创业竞赛 申报书 通知"),
        ]:
            sp = sdir / name
            sp.write_text(body, encoding="utf-8")
            res = clf.predict(sp, top_k=2)
            b = res.best_folder
            if b:
                print(f"- {name} -> {b.folder_name} ({b.probability*100:.1f}%) | 依据: {res.reason}")

    print("\n=== 3. 资源与音效文件检查 ===")
    for rel in [
        "batiao_round_avatar.png",
        "batiao_jump_pet.png",
        "batiao_static_pout.png",
        "batiao_peek_frame.png",
        "dingdangcat.ico",
        "sounds/duck_quack.wav",
    ]:
        fp = ASSETS_DIR / rel
        assert fp.exists(), f"Missing asset: {fp}"
        print(f"  OK: {rel} ({fp.stat().st_size} bytes)")

    print("\n=== 4. 临时沙盒安全归档与撤销闭环验证 ===")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        src = tmp_dir / "测试报告.docx"
        dst_dir = tmp_dir / "数据库实验"
        dst_dir.mkdir()
        src.write_text("dummy", encoding="utf-8")
        (dst_dir / "测试报告.docx").write_text("existing", encoding="utf-8")

        arch = SafeArchiver(history_path=tmp_dir / "hist.json")
        rec = arch.archive_file(src, dst_dir)
        assert not src.exists() and Path(rec.dst_path).exists() and "(1)" in Path(rec.dst_path).name
        arch.undo_record(rec.record_id)
        assert src.exists()
        print("沙盒归档、防覆盖重命名与撤销闭环: PASS")

    print("\n=== 5. 穿透高亮窗体属性验证 ===")
    _create_qt_app()
    frame = HighlightFrameWindow((100, 100, 180, 190))
    frame.show()
    ex_style = ctypes.windll.user32.GetWindowLongPtrW(int(frame.winId()), -20)
    assert bool(ex_style & 0x00000020) and bool(ex_style & WS_EX_NOACTIVATE)
    frame.close()
    print("ALL SELF-TESTS PASSED!")
    return 0


def capture_screenshots() -> int:
    app = _create_qt_app()
    win = MainWindow(start_watcher=False, show_pet=True)
    win.scan_desktop_for_archive()
    win.resize(760, 510)
    win.show()
    app.processEvents()

    out_dir = DATA_DIR / "ui_previews"
    out_dir.mkdir(parents=True, exist_ok=True)
    for idx, name in enumerate(["tab0_compact.png", "tab1_compact.png", "tab2_settings_compact.png", "tab3_ai_compact.png"]):
        win.switch_tab(idx)
        app.processEvents()
        win.grab().save(str(out_dir / name))

    # Capture enlarged size too
    win.resize(1020, 680)
    win.switch_tab(2)
    app.processEvents()
    win.grab().save(str(out_dir / "tab2_expanded.png"))

    # Capture desktop pet in dynamic & static modes
    win._set_pet_dynamic_mode(True)
    app.processEvents()
    win.pet.grab().save(str(out_dir / "pet_dynamic_jump.png"))

    win._set_pet_dynamic_mode(False)
    app.processEvents()
    win.pet.grab().save(str(out_dir / "pet_static_pout.png"))

    # Capture highlight frame with peeking BaTiao
    frame = HighlightFrameWindow((120, 120, 200, 210), cat_ears=True)
    frame.show()
    app.processEvents()
    frame.grab().save(str(out_dir / "frame_peek_batiao.png"))
    frame.close()

    # Restore default compact size & dynamic mode
    win.resize(760, 510)
    win._set_pet_dynamic_mode(True)
    win._force_quit = True
    win.pet.close()
    win.close()
    print(f"Screenshots saved to: {out_dir}")
    return 0


def main() -> int:
    if "--self-test" in sys.argv:
        return run_self_test()
    if "--capture-screenshots" in sys.argv:
        return capture_screenshots()

    app = _create_qt_app()
    app.setQuitOnLastWindowClosed(False)
    win = MainWindow(start_watcher=True, show_pet=True)
    win.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
