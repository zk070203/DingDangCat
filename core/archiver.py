from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .config import DATA_DIR, HISTORY_PATH

RECYCLE_HOLD_DIR = DATA_DIR / "recycle_hold"


@dataclass
class ArchiveRecord:
    record_id: str
    file_name: str
    src_path: str
    dst_path: str
    target_folder_name: str
    timestamp: str
    undone: bool = False


class SafeArchiver:
    """Handles safe file archiving/cleaning with collision renaming and single/batch Undo."""

    def __init__(self, history_path: Path = HISTORY_PATH) -> None:
        self.history_path = history_path
        self.records: List[ArchiveRecord] = self._load_history()

    def _load_history(self) -> List[ArchiveRecord]:
        if self.history_path.exists():
            try:
                raw = json.loads(self.history_path.read_text(encoding="utf-8"))
                return [ArchiveRecord(**item) for item in raw]
            except Exception:
                pass
        return []

    def _save_history(self) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        self.history_path.write_text(
            json.dumps([asdict(r) for r in self.records[-120:]], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _resolve_unique_dest(target_dir: Path, filename: str) -> Path:
        candidate = target_dir / filename
        if not candidate.exists():
            return candidate
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        idx = 1
        while True:
            alt = target_dir / f"{stem} ({idx}){suffix}"
            if not alt.exists():
                return alt
            idx += 1

    def archive_file(self, src_path: str | Path, target_folder: str | Path, label: Optional[str] = None) -> ArchiveRecord:
        src = Path(src_path)
        dst_dir = Path(target_folder)
        if not src.exists():
            raise FileNotFoundError(f"源文件不存在: {src}")
        dst_dir.mkdir(parents=True, exist_ok=True)

        dst = self._resolve_unique_dest(dst_dir, src.name)
        shutil.move(str(src), str(dst))

        rec = ArchiveRecord(
            record_id=uuid.uuid4().hex[:10],
            file_name=src.name,
            src_path=str(src),
            dst_path=str(dst),
            target_folder_name=label or dst_dir.name,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            undone=False,
        )
        self.records.append(rec)
        self._save_history()
        return rec

    def clean_to_hold(self, src_path: str | Path) -> ArchiveRecord:
        return self.archive_file(src_path, RECYCLE_HOLD_DIR, label="清理暂存区")

    def undo_record(self, record_id: str) -> ArchiveRecord:
        target_rec: Optional[ArchiveRecord] = None
        for rec in reversed(self.records):
            if rec.record_id == record_id and not rec.undone:
                target_rec = rec
                break
        if target_rec is None:
            raise ValueError("未找到可撤回的归档记录")

        dst = Path(target_rec.dst_path)
        src = Path(target_rec.src_path)
        if not dst.exists():
            raise FileNotFoundError(f"已归档文件不存在，无法撤回: {dst}")

        restore_path = src if not src.exists() else self._resolve_unique_dest(src.parent, src.name)
        shutil.move(str(dst), str(restore_path))
        target_rec.undone = True
        self._save_history()
        return target_rec

    def undo_last(self) -> Optional[ArchiveRecord]:
        for rec in reversed(self.records):
            if not rec.undone and Path(rec.dst_path).exists():
                return self.undo_record(rec.record_id)
        return None

    def active_records(self) -> List[ArchiveRecord]:
        return [r for r in reversed(self.records) if not r.undone and Path(r.dst_path).exists()]

    def undo_batch(self, record_ids: List[str]) -> int:
        moved = 0
        for rid in record_ids:
            try:
                self.undo_record(rid)
                moved += 1
            except Exception:
                pass
        return moved

    def undo_all(self) -> int:
        ids = [r.record_id for r in self.active_records()]
        return self.undo_batch(ids)

    def active_count(self) -> int:
        return len(self.active_records())
