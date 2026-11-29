from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, Set

from PyQt5.QtCore import QThread, pyqtSignal
from watchfiles import Change, watch

from .config import get_desktop_paths

IGNORED_EXTS = {".tmp", ".crdownload", ".part", ".downloading", ".opdownload"}


def is_ignored_file(path: Path) -> bool:
    name = path.name
    if not name or name.startswith(".") or name.startswith("~$"):
        return True
    if name.lower() in {"desktop.ini", "thumbs.db"}:
        return True
    if path.suffix.lower() in IGNORED_EXTS:
        return True
    return False


class DesktopWatcherThread(QThread):
    """Event-driven background watcher using OS directory change notifications (near-0% idle CPU)."""

    file_arrived = pyqtSignal(str)
    file_removed = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stop_flag = False
        self._paused = False
        self._recent_seen: Dict[str, float] = {}

    def set_paused(self, paused: bool) -> None:
        self._paused = paused

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        roots = [str(p) for p in get_desktop_paths() if p.exists()]
        if not roots:
            return
        known_files: Set[str] = set()
        for r in roots:
            try:
                for item in Path(r).iterdir():
                    known_files.add(str(item).lower())
            except Exception:
                pass

        for changes in watch(
            *roots,
            recursive=False,
            stop_event=None,
            step=120,
            rust_timeout=400,
        ):
            if self._stop_flag:
                break
            if self._paused:
                continue

            now = time.monotonic()
            # Prune old debounce entries
            self._recent_seen = {k: t for k, t in self._recent_seen.items() if now - t < 4.0}

            for change_type, raw_path in changes:
                p = Path(raw_path)
                # Only monitor direct children of desktop roots
                if str(p.parent) not in roots:
                    continue
                key = str(p).lower()

                if change_type == Change.deleted:
                    known_files.discard(key)
                    self.file_removed.emit(str(p))
                    continue

                if is_ignored_file(p) or not p.exists():
                    continue

                is_new = (change_type == Change.added) or (key not in known_files)
                if is_new:
                    known_files.add(key)
                    if now - self._recent_seen.get(key, 0.0) >= 2.5:
                        self._recent_seen[key] = now
                        self.file_arrived.emit(str(p))
