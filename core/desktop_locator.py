from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from .config import get_desktop_paths

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Constants for 64-bit ListView cross-process memory reading
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_QUERY_INFORMATION = 0x0400

MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04

LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4
LVM_GETITEMRECT = LVM_FIRST + 14
LVM_GETITEMTEXTW = LVM_FIRST + 115
LVIR_BOUNDS = 0


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class LVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", wintypes.UINT),
        ("iItem", ctypes.c_int),
        ("iSubItem", ctypes.c_int),
        ("state", wintypes.UINT),
        ("stateMask", wintypes.UINT),
        ("pszText", ctypes.c_uint64),
        ("cchTextMax", ctypes.c_int),
        ("iImage", ctypes.c_int),
        ("lParam", ctypes.c_uint64),
        ("iIndent", ctypes.c_int),
        ("iGroupId", ctypes.c_int),
        ("cColumns", wintypes.UINT),
        ("puColumns", ctypes.c_uint64),
        ("piColFmt", ctypes.c_uint64),
        ("iGroup", ctypes.c_int),
    ]


# Configure 64-bit pointer signatures properly
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.VirtualAllocEx.restype = ctypes.c_uint64
kernel32.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
kernel32.VirtualFreeEx.restype = wintypes.BOOL
kernel32.VirtualFreeEx.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_size_t, wintypes.DWORD]
kernel32.WriteProcessMemory.restype = wintypes.BOOL
kernel32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_uint64]


def enable_dpi_awareness() -> None:
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def find_desktop_listview() -> Optional[int]:
    result: List[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def enum_cb(hwnd: int, _lparam: int) -> bool:
        defview = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
        if defview:
            lv = user32.FindWindowExW(defview, 0, "SysListView32", None)
            if lv:
                result.append(int(lv))
                return False
        return True

    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    if result:
        return result[0]
    progman = user32.FindWindowW("Progman", None)
    if progman:
        defview = user32.FindWindowExW(progman, 0, "SHELLDLL_DefView", None)
        if defview:
            lv = user32.FindWindowExW(defview, 0, "SysListView32", None)
            if lv:
                return int(lv)
    return None


def is_desktop_foreground() -> bool:
    lv = find_desktop_listview()
    if not lv or not user32.IsWindowVisible(lv):
        return False
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    root = user32.GetAncestor(lv, 2)  # GA_ROOT
    shell = user32.GetShellWindow()
    parent = user32.GetParent(lv)
    return fg in (root, shell, lv, parent)


def is_fullscreen_busy() -> bool:
    """Detect whether a non-desktop foreground window covers the entire monitor (for DnD mode)."""
    if is_desktop_foreground():
        return False
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    rect = RECT()
    if not user32.GetWindowRect(fg, ctypes.byref(rect)):
        return False
    w = user32.GetSystemMetrics(0)
    h = user32.GetSystemMetrics(1)
    return (rect.right - rect.left) >= w - 4 and (rect.bottom - rect.top) >= h - 4


@dataclass
class DesktopIcon:
    name: str
    rect: Tuple[int, int, int, int]  # screen coordinates: left, top, right, bottom


@dataclass
class LocateOutcome:
    found: bool
    rect: Optional[Tuple[int, int, int, int]] = None
    ambiguous: bool = False
    engine: str = "win32_listview"
    detail: str = ""


def read_desktop_icons() -> List[DesktopIcon]:
    lv = find_desktop_listview()
    if not lv:
        return []
    count = int(user32.SendMessageW(lv, LVM_GETITEMCOUNT, 0, 0))
    if count <= 0:
        return []
    count = min(count, 2000)

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(lv, ctypes.byref(pid))
    if not pid.value:
        return []

    hproc = kernel32.OpenProcess(
        PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_QUERY_INFORMATION,
        False,
        pid.value,
    )
    if not hproc:
        return []

    icons: List[DesktopIcon] = []
    remote_item = 0
    remote_text = 0
    remote_rect = 0
    try:
        remote_item = kernel32.VirtualAllocEx(hproc, 0, ctypes.sizeof(LVITEMW), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
        remote_text = kernel32.VirtualAllocEx(hproc, 0, 520, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
        remote_rect = kernel32.VirtualAllocEx(hproc, 0, ctypes.sizeof(RECT), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
        if not remote_item or not remote_text or not remote_rect:
            return []

        text_buf = ctypes.create_unicode_buffer(260)
        written = ctypes.c_size_t(0)
        read_bytes = ctypes.c_size_t(0)

        for i in range(count):
            lv_item = LVITEMW()
            lv_item.mask = 0x0001  # LVIF_TEXT
            lv_item.iItem = i
            lv_item.iSubItem = 0
            lv_item.pszText = remote_text
            lv_item.cchTextMax = 259

            kernel32.WriteProcessMemory(hproc, remote_item, ctypes.byref(lv_item), ctypes.sizeof(LVITEMW), ctypes.byref(written))
            user32.SendMessageW(lv, LVM_GETITEMTEXTW, i, remote_item)
            kernel32.ReadProcessMemory(hproc, remote_text, text_buf, 520, ctypes.byref(read_bytes))
            name = text_buf.value.strip()
            if not name:
                continue

            rc = RECT()
            rc.left = LVIR_BOUNDS
            kernel32.WriteProcessMemory(hproc, remote_rect, ctypes.byref(rc), ctypes.sizeof(RECT), ctypes.byref(written))
            ok = user32.SendMessageW(lv, LVM_GETITEMRECT, i, remote_rect)
            if not ok:
                continue
            kernel32.ReadProcessMemory(hproc, remote_rect, ctypes.byref(rc), ctypes.sizeof(RECT), ctypes.byref(read_bytes))

            pt1 = POINT(rc.left, rc.top)
            pt2 = POINT(rc.right, rc.bottom)
            user32.ClientToScreen(lv, ctypes.byref(pt1))
            user32.ClientToScreen(lv, ctypes.byref(pt2))
            if pt2.x > pt1.x and pt2.y > pt1.y:
                icons.append(DesktopIcon(name=name, rect=(pt1.x, pt1.y, pt2.x, pt2.y)))
    finally:
        if remote_item:
            kernel32.VirtualFreeEx(hproc, remote_item, 0, MEM_RELEASE)
        if remote_text:
            kernel32.VirtualFreeEx(hproc, remote_text, 0, MEM_RELEASE)
        if remote_rect:
            kernel32.VirtualFreeEx(hproc, remote_rect, 0, MEM_RELEASE)
        kernel32.CloseHandle(hproc)

    return icons


def display_name_counts() -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for d in get_desktop_paths():
        try:
            for entry in d.iterdir():
                if entry.name.startswith("."):
                    continue
                lower_full = entry.name.lower()
                counts[lower_full] = counts.get(lower_full, 0) + 1
                if entry.is_file():
                    stem = entry.stem.lower()
                    if stem and stem != lower_full:
                        counts[stem] = counts.get(stem, 0) + 1
        except Exception:
            continue
    return counts


class VisualFallbackLocator:
    """OpenCV screen-diff + fallback grid-box engine when desktop shell is non-standard or isolated."""

    def __init__(self) -> None:
        self._baseline: Optional[np.ndarray] = None

    @staticmethod
    def capture_desktop_frame() -> Optional[np.ndarray]:
        try:
            from PyQt5.QtWidgets import QApplication
            screen = QApplication.primaryScreen()
            if screen is None:
                return None
            qimg = screen.grabWindow(0).toImage()
            w, h = qimg.width(), qimg.height()
            ptr = qimg.bits()
            ptr.setsize(h * w * 4)
            arr = np.frombuffer(ptr, dtype=np.uint8).reshape((h, w, 4))
            return arr[:, :, :3].copy()
        except Exception:
            return None

    def update_baseline(self) -> None:
        if is_desktop_foreground():
            frame = self.capture_desktop_frame()
            if frame is not None:
                self._baseline = frame

    def detect_new_icon_rect(self) -> Optional[Tuple[int, int, int, int]]:
        if self._baseline is None or not is_desktop_foreground():
            return None
        current = self.capture_desktop_frame()
        if current is None or current.shape != self._baseline.shape:
            return None
        diff = cv2.absdiff(current, self._baseline)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 24, 255, cv2.THRESH_BINARY)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11))
        dilated = cv2.dilate(mask, kernel, iterations=2)
        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best_rect = None
        best_score = 0.0
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if 36 <= w <= 220 and 44 <= h <= 240:
                area = float(w * h)
                if area > best_score:
                    best_score = area
                    best_rect = (x, y, x + w, y + h)
        return best_rect


class DualModeDesktopLocator:
    def __init__(self) -> None:
        self.visual_fallback = VisualFallbackLocator()

    def locate_file(self, file_path: str | Path, ambiguous_skip: bool = True) -> LocateOutcome:
        p = Path(file_path)
        if not p.exists():
            return LocateOutcome(found=False, detail="文件已移出桌面")

        icons = read_desktop_icons()
        counts = display_name_counts()
        full_name = p.name.lower()
        short_name = p.name.lower() if p.is_dir() else p.stem.lower()

        exact_matches = [ic.rect for ic in icons if ic.name.lower() == full_name]
        short_matches = [ic.rect for ic in icons if ic.name.lower() == short_name]

        if exact_matches:
            if ambiguous_skip and (len(exact_matches) > 1 or counts.get(full_name, 0) > 1):
                return LocateOutcome(found=False, ambiguous=True, detail="存在同名桌面图标，按消歧规则跳过高亮")
            return LocateOutcome(found=True, rect=exact_matches[0], engine="win32_listview", detail="Win32 ListView 精确坐标命中")

        if short_matches:
            if ambiguous_skip and (len(short_matches) > 1 or counts.get(short_name, 0) > 1):
                return LocateOutcome(found=False, ambiguous=True, detail="隐藏扩展名后存在同名图标，按消歧规则跳过")
            return LocateOutcome(found=True, rect=short_matches[0], engine="win32_listview", detail="Win32 ListView 去扩展名命中")

        # Visual fallback if ListView returned nothing
        if not icons:
            v_rect = self.visual_fallback.detect_new_icon_rect()
            if v_rect is not None:
                return LocateOutcome(found=True, rect=v_rect, engine="opencv_visual", detail="OpenCV 视觉帧差兜底命中")

        return LocateOutcome(found=False, detail="桌面图标坐标暂不可见或仍在刷新")
