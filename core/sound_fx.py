from __future__ import annotations

import io
import wave
from pathlib import Path
from typing import Dict, Optional

import numpy as np
from PyQt5.QtCore import QTimer, QUrl
from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer, QSoundEffect

from .config import SOUNDS_DIR

SOUND_PRESETS = {
    "duck": "🦆 小黄鸭（小鲸鱼同款）",
    "meow": "🐱 软萌喵呜",
    "pop": "🫧 清脆气泡音",
    "mute": "🔇 静音",
}


def _pcm_to_wav_bytes(samples: np.ndarray, sample_rate: int = 44100) -> bytes:
    samples = np.clip(samples, -1.0, 1.0)
    pcm = (samples * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def generate_builtin_sounds(out_dir: Path = SOUNDS_DIR) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    sr = 44100

    # Fallback duck quack if real WAVs don't exist yet
    if not (out_dir / "duck_quack.wav").exists():
        dur = 0.14
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        f0 = 580.0 + 210.0 * np.sin(np.pi * (t / dur))
        ph = 2.0 * np.pi * np.cumsum(f0) / sr
        sig = sum((1.0 / k) * np.sin(k * ph) for k in range(1, 7))
        env = np.sin(np.pi * (t / dur)) ** 0.6
        (out_dir / "duck_quack.wav").write_bytes(_pcm_to_wav_bytes(np.tanh(sig * 0.5) * env * 0.72, sr))

    # Cute cat meow
    if not (out_dir / "cat_meow.wav").exists():
        dur_m = 0.28
        t_m = np.linspace(0.0, dur_m, int(sr * dur_m), endpoint=False)
        f_m = 620.0 + 360.0 * np.sin(np.pi * (t_m / dur_m) ** 0.75) - 180.0 * (t_m / dur_m)
        ph_m = 2.0 * np.pi * np.cumsum(f_m) / sr
        env_m = np.sin(np.pi * (t_m / dur_m)) ** 0.7
        meow_wave = (0.65 * np.sin(ph_m) + 0.28 * np.sin(2 * ph_m) + 0.12 * np.sin(3 * ph_m)) * env_m * 0.65
        (out_dir / "cat_meow.wav").write_bytes(_pcm_to_wav_bytes(meow_wave, sr))

    # Crisp bubble pop
    if not (out_dir / "pop_bubble.wav").exists():
        dur_p = 0.095
        t_p = np.linspace(0.0, dur_p, int(sr * dur_p), endpoint=False)
        f_p = 420.0 * np.exp(t_p * 14.0)
        ph_p = 2.0 * np.pi * np.cumsum(f_p) / sr
        env_p = np.exp(-t_p * 26.0) * np.minimum(1.0, t_p * 180.0)
        pop_wave = np.sin(ph_p) * env_p * 0.72
        (out_dir / "pop_bubble.wav").write_bytes(_pcm_to_wav_bytes(pop_wave, sr))


class _SoundManager:
    """Zero-crash singleton sound manager using Qt QSoundEffect on local WAV files."""

    def __init__(self) -> None:
        self._effects: Dict[str, QSoundEffect] = {}
        self._player: Optional[QMediaPlayer] = None

    def _get_effect(self, wav_path: Path) -> Optional[QSoundEffect]:
        if not wav_path.exists():
            return None
        key = str(wav_path.resolve())
        eff = self._effects.get(key)
        if eff is None:
            eff = QSoundEffect()
            eff.setSource(QUrl.fromLocalFile(key))
            self._effects[key] = eff
        return eff

    def play_wav(self, wav_path: Path, volume: int) -> None:
        try:
            if volume <= 0:
                return
            eff = self._get_effect(wav_path)
            if eff is None:
                return
            eff.setVolume(max(0.0, min(1.0, volume / 100.0)))
            if eff.isPlaying():
                eff.stop()
            eff.play()
        except Exception:
            pass

    def play_custom(self, custom_path: str, volume: int) -> None:
        try:
            p = Path(custom_path)
            if not p.exists() or volume <= 0:
                return
            if p.suffix.lower() == ".wav":
                self.play_wav(p, volume)
                return
            if self._player is None:
                self._player = QMediaPlayer()
            self._player.setMedia(QMediaContent(QUrl.fromLocalFile(str(p.resolve()))))
            self._player.setVolume(max(0, min(100, int(volume))))
            self._player.play()
        except Exception:
            pass


_MANAGER: Optional[_SoundManager] = None


def _mgr() -> _SoundManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = _SoundManager()
    return _MANAGER


def play_press(preset: str, volume: int = 80, custom_path: str = "") -> None:
    if preset == "mute" or volume <= 0:
        return
    if custom_path and Path(custom_path).exists():
        _mgr().play_custom(custom_path, volume)
        return
    if preset == "duck":
        wav = SOUNDS_DIR / "duck_press.wav"
        if not wav.exists():
            wav = SOUNDS_DIR / "duck_quack.wav"
        _mgr().play_wav(wav, volume)


def play_release(preset: str, volume: int = 80, custom_path: str = "") -> None:
    if preset == "mute" or volume <= 0:
        return
    if custom_path and Path(custom_path).exists():
        return
    if preset == "duck":
        wav = SOUNDS_DIR / "duck_release.wav"
        if wav.exists():
            _mgr().play_wav(wav, volume)
    elif preset == "meow":
        _mgr().play_wav(SOUNDS_DIR / "cat_meow.wav", volume)
    elif preset == "pop":
        _mgr().play_wav(SOUNDS_DIR / "pop_bubble.wav", volume)


def play_effect(preset: str, volume: int = 80, custom_path: str = "") -> None:
    """Play full press + release pair safely (for preview button or avatar click)."""
    if preset == "mute" or volume <= 0:
        return
    if custom_path and Path(custom_path).exists():
        _mgr().play_custom(custom_path, volume)
        return
    if preset == "duck":
        play_press(preset, volume, custom_path)
        QTimer.singleShot(145, lambda: play_release(preset, volume, custom_path))
    else:
        play_release(preset, volume, custom_path)
