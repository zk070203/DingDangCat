from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
SOUNDS_DIR = ASSETS_DIR / "sounds"
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_PATH = DATA_DIR / "settings.json"
MODEL_PATH = DATA_DIR / "model_weights.npz"
MODEL_META_PATH = DATA_DIR / "model_meta.json"
FEEDBACK_PATH = DATA_DIR / "user_feedback.json"
HISTORY_PATH = DATA_DIR / "archive_history.json"
RECENT_PATH = DATA_DIR / "recent_files.json"

THEME_PRESETS: Dict[str, Dict[str, str]] = {
    "amber": {
        "name": "🧀 芝士叮当黄",
        "primary": "#FFB800",
        "glow": "#FDE68A",
        "dark": "#B45309",
    },
    "emerald": {
        "name": "🍵 薄荷猫草绿",
        "primary": "#10B981",
        "glow": "#A7F3D0",
        "dark": "#047857",
    },
    "indigo": {
        "name": "🫧 海盐苏打蓝",
        "primary": "#3B82F6",
        "glow": "#BFDBFE",
        "dark": "#1D4ED8",
    },
    "coral": {
        "name": "🍑 元气蜜桃橙",
        "primary": "#F97316",
        "glow": "#FED7AA",
        "dark": "#C2410C",
    },
}

DEFAULT_EXCLUDED_FOLDERS: List[str] = [
    "盯档猫",
    "DingDangCat",
    "新建文件夹",
    "New folder",
    "Temp",
]


def get_desktop_paths() -> List[Path]:
    paths: List[Path] = []
    user_desktop = Path(os.path.expandvars(r"%USERPROFILE%\Desktop"))
    if user_desktop.exists():
        paths.append(user_desktop)
    public_desktop = Path(os.path.expandvars(r"%PUBLIC%\Desktop"))
    if public_desktop.exists() and public_desktop != user_desktop:
        paths.append(public_desktop)
    return paths


def get_primary_desktop() -> Path:
    user_desktop = Path(os.path.expandvars(r"%USERPROFILE%\Desktop"))
    return user_desktop


@dataclass
class AppSettings:
    theme_key: str = "amber"
    duration_seconds: int = 12
    frame_padding: int = 10
    cat_ears_enabled: bool = True
    breathing_animation: bool = True
    smart_capsule_enabled: bool = True
    ambiguous_skip: bool = True
    fullscreen_dnd: bool = True
    auto_startup: bool = False
    window_width: int = 760
    window_height: int = 510
    pet_enabled: bool = True
    pet_dynamic_mode: bool = True
    pet_size_level: int = 5
    pet_x: int = -1
    pet_y: int = -1
    pet_custom_gif: str = ""
    sound_preset: str = "duck"
    sound_custom_path: str = ""
    sound_volume: int = 80
    excluded_folders: List[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDED_FOLDERS))
    custom_target_folders: List[str] = field(default_factory=list)
    total_captured: int = 0

    def theme(self) -> Dict[str, str]:
        return THEME_PRESETS.get(self.theme_key, THEME_PRESETS["amber"])


def load_settings() -> AppSettings:
    if SETTINGS_PATH.exists():
        try:
            raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            defaults = asdict(AppSettings())
            defaults.update({k: v for k, v in raw.items() if k in defaults})
            merged_excl = list(
                dict.fromkeys(list(DEFAULT_EXCLUDED_FOLDERS) + list(defaults.get("excluded_folders", [])))
            )
            changed = merged_excl != defaults.get("excluded_folders", [])
            defaults["excluded_folders"] = merged_excl
            settings = AppSettings(**defaults)
            if changed:
                save_settings(settings)
            return settings
        except Exception:
            pass
    settings = AppSettings()
    save_settings(settings)
    return settings


def save_settings(settings: AppSettings) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(
        json.dumps(asdict(settings), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
