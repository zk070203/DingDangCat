from __future__ import annotations

import struct
import sys
from pathlib import Path

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import ASSETS_DIR, SOUNDS_DIR
from core.sound_fx import generate_builtin_sounds

UPLOAD_DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else (PROJECT_ROOT / "raw_inputs")
SRC_ROUND = UPLOAD_DIR / "media_1795879119635_8d127ab1.jpg"
SRC_JUMP = UPLOAD_DIR / "media_1795879114126_02e71154.jpg"
SRC_POUT = UPLOAD_DIR / "media_1795879235520_d85739da.jpg"
SRC_PEEK = UPLOAD_DIR / "media_1795879447932_0a2b6340.jpg"


def _load_bgr(path: Path) -> np.ndarray:
    img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Cannot load image: {path}")
    return img


def _save_rgba(path: Path, rgba: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".png", rgba)
    if not ok:
        raise RuntimeError(f"Failed to encode PNG: {path}")
    buf.tofile(str(path))


def _crop_phone_white_canvas(bgr: np.ndarray, trim_bottom_yellow: bool = False) -> np.ndarray:
    row_means = bgr.mean(axis=(1, 2))
    bright_rows = np.where(row_means > 190)[0]
    if len(bright_rows) > 20:
        y0 = int(bright_rows[0]) + 4
        y1 = int(bright_rows[-1]) - 4
        bgr = bgr[y0:y1, :]

    if trim_bottom_yellow:
        b, g, r = bgr[:, :, 0], bgr[:, :, 1], bgr[:, :, 2]
        # Detect the warm yellow horizontal bar at the bottom of the peeking cat screenshot
        yellow_row_ratio = np.mean((r > 205) & (g > 175) & (b < 165), axis=1)
        y_hits = np.where(yellow_row_ratio > 0.35)[0]
        if len(y_hits) > 0:
            # Cut slightly above the yellow bar so the chin sits flush on the highlight frame
            cut_y = max(40, int(y_hits[0]) - 2)
            bgr = bgr[:cut_y, :]
    return bgr


def _cutout_pout_character(bgr: np.ndarray) -> np.ndarray:
    """Specialized cutout for pouting BaTiao: clears white pockets under steam puffs & tail motion lines."""
    h, w = bgr.shape[:2]
    b = bgr[:, :, 0].astype(np.int16)
    g = bgr[:, :, 1].astype(np.int16)
    r = bgr[:, :, 2].astype(np.int16)
    min_c = np.minimum(np.minimum(r, g), b)
    max_c = np.maximum(np.maximum(r, g), b)
    sat_diff = max_c - min_c

    # Seal only dark ink outlines with a compact kernel so small pockets between steam/tail stay open
    ink = (max_c < 145).astype(np.uint8) * 255
    ink_closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    fg_seed = ((ink_closed > 0) | (min_c < 236) | (sat_diff > 14)).astype(np.uint8) * 255

    pad = 12
    padded = np.zeros((h + pad * 2, w + pad * 2), dtype=np.uint8)
    padded[pad:-pad, pad:-pad] = fg_seed
    ff_mask = np.zeros((h + pad * 2 + 2, w + pad * 2 + 2), dtype=np.uint8)
    cv2.floodFill(padded, ff_mask, (0, 0), 128)
    exterior = padded[pad:-pad, pad:-pad] == 128

    near_white = (min_c > 238) & (sat_diff < 14)
    dil_fg = cv2.dilate((~exterior).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    bg_mask = (~dil_fg) | (exterior & near_white)

    alpha = np.where(bg_mask, 0, 255).astype(np.uint8)
    alpha = cv2.erode(alpha, np.ones((3, 3), np.uint8), iterations=1)
    edge_band = (alpha > 0) & (cv2.erode(alpha, np.ones((5, 5), np.uint8), iterations=1) == 0)
    bgr_clean = bgr.copy()
    near_pale = edge_band & (min_c > 175)
    bgr_clean[near_pale] = np.clip(bgr_clean[near_pale].astype(np.int16) - 85, 28, 255).astype(np.uint8)

    alpha_blur = cv2.GaussianBlur(alpha, (3, 3), 0.55)
    alpha = np.where(alpha == 0, 0, alpha_blur).astype(np.uint8)

    rgba = np.dstack([bgr_clean, alpha])
    ys, xs = np.where(alpha > 15)
    if len(ys) > 0:
        y0 = max(0, int(ys.min()) - 4)
        y1 = min(h, int(ys.max()) + 5)
        x0 = max(0, int(xs.min()) - 4)
        x1 = min(w, int(xs.max()) + 5)
        rgba = rgba[y0:y1, x0:x1]
    return rgba


def _cutout_white_bg_character(bgr: np.ndarray, close_ksize: int = 33) -> np.ndarray:
    h, w = bgr.shape[:2]
    b = bgr[:, :, 0].astype(np.int16)
    g = bgr[:, :, 1].astype(np.int16)
    r = bgr[:, :, 2].astype(np.int16)
    min_c = np.minimum(np.minimum(r, g), b)
    max_c = np.maximum(np.maximum(r, g), b)
    sat_diff = max_c - min_c

    # Foreground ink / colored regions
    seed = ((min_c < 238) | (sat_diff > 14)).astype(np.uint8) * 255
    # Close line-art gaps so white fur & cheeks stay solid
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close_ksize, close_ksize))
    closed = cv2.morphologyEx(seed, cv2.MORPH_CLOSE, kernel)

    # Flood-fill from corners on padded canvas to find exterior background
    pad = 12
    padded = np.zeros((h + pad * 2, w + pad * 2), dtype=np.uint8)
    padded[pad:-pad, pad:-pad] = closed
    ff_mask = np.zeros((h + pad * 2 + 2, w + pad * 2 + 2), dtype=np.uint8)
    cv2.floodFill(padded, ff_mask, (0, 0), 128)
    exterior_closed = padded[pad:-pad, pad:-pad] == 128

    # Refine near boundary: keep any pixel that isn't near-white AND connected to exterior
    near_white = (min_c > 240) & (sat_diff < 14)
    # Erode exterior slightly to allow tight hugging around outlines without eating white fur
    dil_fg = cv2.dilate((~exterior_closed).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    bg_mask = (~dil_fg) | (exterior_closed & near_white)

    alpha = np.where(bg_mask, 0, 255).astype(np.uint8)
    # Trim 1px outer fringe and decontaminate white halo on dark backgrounds
    alpha = cv2.erode(alpha, np.ones((3, 3), np.uint8), iterations=1)
    edge_band = (alpha > 0) & (cv2.erode(alpha, np.ones((5, 5), np.uint8), iterations=1) == 0)
    bgr_clean = bgr.copy()
    near_pale = edge_band & (min_c > 175)
    bgr_clean[near_pale] = np.clip(bgr_clean[near_pale].astype(np.int16) - 85, 28, 255).astype(np.uint8)

    alpha_blur = cv2.GaussianBlur(alpha, (3, 3), 0.55)
    alpha = np.where(alpha == 0, 0, alpha_blur).astype(np.uint8)

    rgba = np.dstack([bgr_clean, alpha])
    # Tight bounding crop with 4px margin
    ys, xs = np.where(alpha > 15)
    if len(ys) > 0:
        y0 = max(0, int(ys.min()) - 4)
        y1 = min(h, int(ys.max()) + 5)
        x0 = max(0, int(xs.min()) - 4)
        x1 = min(w, int(xs.max()) + 5)
        rgba = rgba[y0:y1, x0:x1]
    return rgba


def _cutout_black_bg_sticker(bgr: np.ndarray) -> np.ndarray:
    h, w = bgr.shape[:2]
    max_c = bgr.max(axis=2)
    is_black = (max_c < 28).astype(np.uint8) * 255

    # Flood fill from all 4 corners to remove ONLY exterior black background
    pad = 8
    padded = np.full((h + pad * 2, w + pad * 2), 255, dtype=np.uint8)
    padded[pad:-pad, pad:-pad] = is_black
    # Mark non-black as 0 barrier
    barrier = np.where(padded == 255, 0, 255).astype(np.uint8)
    ff_mask = np.zeros((h + pad * 2 + 2, w + pad * 2 + 2), dtype=np.uint8)
    cv2.floodFill(barrier, ff_mask, (0, 0), 128)
    exterior_black = barrier[pad:-pad, pad:-pad] == 128

    alpha = np.where(exterior_black, 0, 255).astype(np.uint8)
    alpha = cv2.GaussianBlur(alpha, (3, 3), 0.65)
    alpha[exterior_black] = 0

    rgba = np.dstack([bgr, alpha])
    ys, xs = np.where(alpha > 20)
    if len(ys) > 0:
        y0 = max(0, int(ys.min()) - 4)
        y1 = min(h, int(ys.max()) + 5)
        x0 = max(0, int(xs.min()) - 4)
        x1 = min(w, int(xs.max()) + 5)
        rgba = rgba[y0:y1, x0:x1]
    # Upscale cleanly for crisp High-DPI rendering
    rgba = cv2.resize(rgba, (320, 320), interpolation=cv2.INTER_LANCZOS4)
    return rgba


def _write_ico_from_rgba(rgba: np.ndarray, ico_path: Path) -> None:
    # Make square padded canvas
    h, w = rgba.shape[:2]
    side = max(h, w)
    sq = np.zeros((side, side, 4), dtype=np.uint8)
    y0 = (side - h) // 2
    x0 = (side - w) // 2
    sq[y0 : y0 + h, x0 : x0 + w] = rgba

    sizes = [256, 64, 32]
    png_blobs = []
    for sz in sizes:
        resized = cv2.resize(sq, (sz, sz), interpolation=cv2.INTER_AREA if sz < side else cv2.INTER_LANCZOS4)
        ok, buf = cv2.imencode(".png", resized)
        if not ok:
            raise RuntimeError("ICO PNG encode failed")
        png_blobs.append((sz, buf.tobytes()))

    header = struct.pack("<HHH", 0, 1, len(png_blobs))
    offset = 6 + 16 * len(png_blobs)
    entries = []
    data_chunks = []
    for sz, blob in png_blobs:
        dim = 0 if sz >= 256 else sz
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        data_chunks.append(blob)
        offset += len(blob)

    ico_path.parent.mkdir(parents=True, exist_ok=True)
    ico_path.write_bytes(header + b"".join(entries) + b"".join(data_chunks))


def _build_waving_sheet_from_video(video_path: Path, out_sheet: Path, out_meta: Path) -> None:
    import json
    cap = cv2.VideoCapture(str(video_path))
    raw_frames = []
    # Crop exact chat sticker box where BaTiao waves & hops
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        roi = frame[990:1368, 585:875]
        raw_frames.append(roi)
    cap.release()
    if not raw_frames:
        return

    # Deduplicate static frames so we capture the active waving/jumping cycle cleanly
    selected = [raw_frames[0]]
    for f in raw_frames[1:]:
        diff = float(np.mean(np.abs(f.astype(np.int16) - selected[-1].astype(np.int16))))
        if diff > 1.35:
            selected.append(f)
    # Sample evenly to ~18 crisp frames (compact memory <1.5MB)
    if len(selected) > 18:
        idxs = np.linspace(0, len(selected) - 1, 18, dtype=int)
        selected = [selected[i] for i in idxs]
    elif len(selected) < 6:
        selected = raw_frames[:: max(1, len(raw_frames) // 16)][:16]

    tile_size = 152
    sheet = np.zeros((tile_size, tile_size * len(selected), 4), dtype=np.uint8)
    for i, bgr in enumerate(selected):
        h, w = bgr.shape[:2]
        # WeChat chat background is uniform light warm-gray ~[241, 238, 239]
        bg_dist = np.max(np.abs(bgr.astype(np.int16) - np.array([241, 238, 239], dtype=np.int16)), axis=2)
        b_ch = bgr[:, :, 0].astype(np.int16)
        g_ch = bgr[:, :, 1].astype(np.int16)
        r_ch = bgr[:, :, 2].astype(np.int16)
        min_c = np.minimum(np.minimum(r_ch, g_ch), b_ch)
        sat_d = np.maximum(np.maximum(r_ch, g_ch), b_ch) - min_c
        seed = ((bg_dist > 18) & ((min_c < 235) | (sat_d > 10))).astype(np.uint8) * 255
        closed = cv2.morphologyEx(seed, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (29, 29)))

        pad = 10
        padded = np.zeros((h + pad * 2, w + pad * 2), dtype=np.uint8)
        padded[pad:-pad, pad:-pad] = closed
        ff = np.zeros((h + pad * 2 + 2, w + pad * 2 + 2), dtype=np.uint8)
        cv2.floodFill(padded, ff, (0, 0), 128)
        ext_bg = padded[pad:-pad, pad:-pad] == 128
        dil_fg = cv2.dilate((~ext_bg).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        near_bg = bg_dist <= 18
        bg_mask = (~dil_fg) | (ext_bg & near_bg)

        alpha = np.where(bg_mask, 0, 255).astype(np.uint8)
        alpha = cv2.GaussianBlur(alpha, (3, 3), 0.7)
        alpha[bg_mask] = 0
        rgba = np.dstack([bgr, alpha])

        scale = min((tile_size - 8) / float(w), (tile_size - 8) / float(h))
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        rs = cv2.resize(rgba, (nw, nh), interpolation=cv2.INTER_AREA)
        ox = i * tile_size + (tile_size - nw) // 2
        oy = (tile_size - nh) // 2
        sheet[oy : oy + nh, ox : ox + nw] = rs

    _save_rgba(out_sheet, sheet)
    out_meta.write_text(json.dumps({"frame_count": len(selected), "tile_size": tile_size}), encoding="utf-8")

    # Save first 6 frames on checkerboard for visual verification
    chk = np.zeros((tile_size, tile_size * min(6, len(selected)), 3), dtype=np.uint8)
    for y in range(0, chk.shape[0], 16):
        for x in range(0, chk.shape[1], 16):
            chk[y : y + 16, x : x + 16] = 225 if ((x // 16 + y // 16) % 2 == 0) else 195
    sub = sheet[:, : chk.shape[1]]
    a = sub[:, :, 3:4].astype(np.float32) / 255.0
    chk = (sub[:, :, :3] * a + chk * (1.0 - a)).astype(np.uint8)
    ok, buf = cv2.imencode(".png", chk)
    if ok:
        buf.tofile(str(ASSETS_DIR / "wave_verify.png"))


def _build_real_duck_wavs(sounds_dir: Path) -> None:
    import shutil, wave, miniaudio
    sounds_dir.mkdir(parents=True, exist_ok=True)
    raw_sounds_dir = UPLOAD_DIR / "sounds"
    pairs = [
        (raw_sounds_dir / "duck-press.mp3", sounds_dir / "duck_press.wav", sounds_dir / "duck-press.mp3"),
        (raw_sounds_dir / "duck-release.mp3", sounds_dir / "duck_release.wav", sounds_dir / "duck-release.mp3"),
    ]
    for src_mp3, dst_wav, dst_mp3 in pairs:
        if src_mp3.exists():
            shutil.copy2(src_mp3, dst_mp3)
            dec = miniaudio.decode_file(str(src_mp3), output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=44100)
            arr = np.array(dec.samples, dtype=np.int16)
            with wave.open(str(dst_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(arr.tobytes())
            print(f"Converted original duck sound: {src_mp3.name} -> {dst_wav.name} ({len(arr)} samples)")

    # Also write dark-bg verification composite for pout & peek cutouts
    pout = cv2.imdecode(np.fromfile(str(ASSETS_DIR / "batiao_static_pout.png"), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if pout is not None:
        h, w = pout.shape[:2]
        dark = np.full((h + 24, w + 24, 3), 18, dtype=np.uint8)
        a = pout[:, :, 3:4].astype(np.float32) / 255.0
        dark[12 : 12 + h, 12 : 12 + w] = (pout[:, :, :3] * a + dark[12 : 12 + h, 12 : 12 + w] * (1.0 - a)).astype(np.uint8)
        ok, buf = cv2.imencode(".png", dark)
        if ok:
            buf.tofile(str(ASSETS_DIR / "dark_bg_verify.png"))


def build_all_assets() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    generate_builtin_sounds(SOUNDS_DIR)

    # 1. Round BaTiao avatar + ICO
    round_bgr = _crop_phone_white_canvas(_load_bgr(SRC_ROUND))
    round_rgba = _cutout_white_bg_character(round_bgr, close_ksize=35)
    _save_rgba(ASSETS_DIR / "batiao_round_avatar.png", round_rgba)
    _write_ico_from_rgba(round_rgba, ASSETS_DIR / "dingdangcat.ico")

    # 2. Jumping BaTiao (dynamic desktop pet)
    jump_rgba = _cutout_black_bg_sticker(_load_bgr(SRC_JUMP))
    _save_rgba(ASSETS_DIR / "batiao_jump_pet.png", jump_rgba)

    # 3. Pouting BaTiao (static/squish desktop pet)
    pout_bgr = _crop_phone_white_canvas(_load_bgr(SRC_POUT))
    pout_rgba = _cutout_pout_character(pout_bgr)
    _save_rgba(ASSETS_DIR / "batiao_static_pout.png", pout_rgba)

    # 4. Peeking BaTiao (small top ornament for file highlight frame)
    peek_bgr = _crop_phone_white_canvas(_load_bgr(SRC_PEEK), trim_bottom_yellow=True)
    # Add a thin dark barrier at bottom edge before cutout so the white chin stays 100% solid
    ph_b, pw_b = peek_bgr.shape[:2]
    peek_seed_bgr = peek_bgr.copy()
    peek_seed_bgr[-3:, int(pw_b * 0.14) : int(pw_b * 0.86)] = 40
    peek_rgba = _cutout_white_bg_character(peek_seed_bgr, close_ksize=31)
    # Restore original bottom-row pixels where alpha is opaque
    if peek_rgba.shape[0] >= 3 and peek_bgr.shape[1] >= peek_rgba.shape[1]:
        pass
    # Better: compute mask with bottom barrier, apply to untouched peek_bgr!
    b_ch = peek_bgr[:, :, 0].astype(np.int16)
    g_ch = peek_bgr[:, :, 1].astype(np.int16)
    r_ch = peek_bgr[:, :, 2].astype(np.int16)
    min_c = np.minimum(np.minimum(r_ch, g_ch), b_ch)
    sat_d = np.maximum(np.maximum(r_ch, g_ch), b_ch) - min_c
    seed = ((min_c < 238) | (sat_d > 14)).astype(np.uint8) * 255
    seed[-3:, int(pw_b * 0.14) : int(pw_b * 0.86)] = 255
    closed = cv2.morphologyEx(seed, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (33, 33)))
    pad = 12
    padded = np.zeros((ph_b + pad * 2, pw_b + pad * 2), dtype=np.uint8)
    padded[pad:-pad, pad:-pad] = closed
    ff = np.zeros((ph_b + pad * 2 + 2, pw_b + pad * 2 + 2), dtype=np.uint8)
    cv2.floodFill(padded, ff, (0, 0), 128)
    ext_bg = padded[pad:-pad, pad:-pad] == 128
    dil_fg = cv2.dilate((~ext_bg).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    near_w = (min_c > 240) & (sat_d < 14)
    bg_m = (~dil_fg) | (ext_bg & near_w)
    a_ch = np.where(bg_m, 0, 255).astype(np.uint8)
    peek_rgba = np.dstack([peek_bgr, a_ch])
    ys, xs = np.where(a_ch > 15)
    if len(ys) > 0:
        peek_rgba = peek_rgba[max(0, int(ys.min()) - 3) : int(ys.max()) + 1, max(0, int(xs.min()) - 4) : min(pw_b, int(xs.max()) + 5)]
    _save_rgba(ASSETS_DIR / "batiao_peek_frame.png", peek_rgba)

    # Build a checkerboard composite preview to visually verify cutouts
    checker = np.zeros((220, 880, 3), dtype=np.uint8)
    for y in range(0, 220, 16):
        for x in range(0, 880, 16):
            c = 225 if ((x // 16 + y // 16) % 2 == 0) else 195
            checker[y : y + 16, x : x + 16] = c

    for i, img_rgba in enumerate([round_rgba, jump_rgba, pout_rgba, peek_rgba]):
        ih, iw = img_rgba.shape[:2]
        scale = min(190.0 / ih, 190.0 / iw)
        nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
        rs = cv2.resize(img_rgba, (nw, nh), interpolation=cv2.INTER_AREA)
        bx = i * 220 + (220 - nw) // 2
        by = (220 - nh) // 2
        a = rs[:, :, 3:4].astype(np.float32) / 255.0
        roi = checker[by : by + nh, bx : bx + nw].astype(np.float32)
        checker[by : by + nh, bx : bx + nw] = (rs[:, :, :3] * a + roi * (1.0 - a)).astype(np.uint8)

    # 5. Extract waving & jumping BaTiao sprite sheet from user screen recording
    video_path = UPLOAD_DIR / "media_1795882446915_80a101e6.mp4"
    if video_path.exists():
        _build_waving_sheet_from_video(video_path, ASSETS_DIR / "batiao_wave_sheet.png", ASSETS_DIR / "batiao_wave_meta.json")

    # 6. Build authentic rubber duck press/release WAVs from real CC0 rubber duck squeak
    _build_real_duck_wavs(SOUNDS_DIR)


if __name__ == "__main__":
    build_all_assets()
