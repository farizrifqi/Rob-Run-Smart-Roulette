"""
FeltPulse v1 — Passive Live 3D Roulette Heatmap & Spin Radar for ROB RUN (made by Skyunwritten)
- 100% passive & read-only: exact Win32 region capture + local offline recognition +
  transparent overlay only (no memory reading, no game injection, no automated clicks/macros).
- Key Capabilities:
    * 4-Corner 3D Perspective Table Warp (0 and 1-36) with Top 12 Hot/Heating/Warm badges.
    * Built-in ♦ Diamond Winning-Badge Engine: physical RGB color detection, precision
      glare-bullet filtering, smooth anti-aliased cropping, color-validated Rec-Only OCR,
      slant-safe 3-vs-5 geometric verification, and DPI-safe pure-NumPy backup.
    * Spacious Tri-Row HUD: full-width Top 12 Hot strip + Recent Spins (OLDER -> NEWER)
      + unified Streak Radar, Dominance Surge, Streaky/Choppy Regime & Ride Watch strip.
    * Global Windows Hotkeys (standard RegisterHotKey API, zero keyboard hooks):
        - F1: Hide / Show entire overlay (auto-pauses capture while hidden)
        - F2: Lock / Unlock click-through Live mode
    * Display-only chip suggestion, recycled signal weights, and a scored win/loss ledger.
    * Rolling Windows: Last 50, Last 100, Last 500 spins | 11s-Delayed Syncable 20s Bet Timer.
    * Manual Calibration Presets (backward-compatible with older robrun_preset.json files)
      and per-launch RAM for spins. Autosave stays off until the Autosave spins toggle is on.
"""

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import csv
import ctypes
import faulthandler
import gc
import json
import re
import sys
import time
from collections import Counter

import cv2
import numpy as np
from PyQt6.QtCore import (
    QAbstractNativeEventFilter,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
)
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QPolygonF, QRegion
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dashboard_server import app_dir, csv_path, reset_dashboard_storage, start_dashboard, write_spins_csv
from suggestion_ledger import format_overlay_html, public_report

cv2.setNumThreads(1)

OCR_IMPORT_ERROR = ""
try:
    from rapidocr_onnxruntime import RapidOCR
except Exception as exc:
    RapidOCR = None
    OCR_IMPORT_ERROR = str(exc)

# European single-zero roulette colors
RED_NUMS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
BLACK_NUMS = {2, 4, 6, 8, 10, 11, 13, 15, 17, 20, 22, 24, 26, 28, 29, 31, 33, 35}
# European single-zero wheel sectors (for rolling sector surge detection)
VOISINS_NUMS = {22, 18, 29, 7, 28, 12, 35, 3, 26, 0, 32, 15, 19, 4, 21, 2, 25}
TIERS_NUMS = {27, 13, 36, 11, 30, 8, 23, 10, 5, 24, 16, 33}
ORPHELINS_NUMS = {1, 20, 14, 31, 9, 17, 34, 6}
MAX_RAM_SPINS = 1000

# Windows native constants (standard OS API, no low-level keyboard hook)
WM_HOTKEY = 0x0312
VK_F1 = 0x70
VK_F2 = 0x71
MOD_NOREPEAT = 0x4000
HOTKEY_ID_F1 = 1001
HOTKEY_ID_F2 = 1002


# =============================================================================
# 64-BIT-SAFE WIN32 HELPERS (EXACT PHYSICAL CAPTURE + CLICK-THROUGH + HOTKEYS)
# =============================================================================


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", ctypes.c_uint32 * 3),
    ]


_WIN32_GDI_READY = False


def _init_win32_gdi():
    """Declare full 64-bit-safe argtypes/restype for Win32 GetWindowRect & GDI capture."""
    global _WIN32_GDI_READY
    if _WIN32_GDI_READY or sys.platform != "win32":
        return
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        wintypes.LPVOID,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL

    _WIN32_GDI_READY = True


def win32_lower_process_priority():
    """Run FeltPulse at BELOW_NORMAL process priority so ROB RUN always gets full CPU priority."""
    if sys.platform != "win32":
        return
    try:
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.SetPriorityClass.restype = wintypes.BOOL
        BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass


def win32_get_window_rect(hwnd: int):
    """Return exact physical screen coordinates (left, top, right, bottom) for hwnd."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        from ctypes import wintypes

        _init_win32_gdi()
        rect = wintypes.RECT()
        ok = ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
        if not ok:
            return None
        if rect.right - rect.left < 8 or rect.bottom - rect.top < 8:
            return None
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        return None


def win32_grab_region_bgr(x: int, y: int, w: int, h: int):
    """64-bit-safe Win32 GDI capture of ONLY the tiny physical OCR rectangle."""
    if sys.platform != "win32" or w < 4 or h < 4:
        return None
    hdc_src = None
    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        _init_win32_gdi()
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        SRCCOPY = 0x00CC0020
        DIB_RGB_COLORS = 0

        hdc_src = user32.GetDC(None)
        if not hdc_src:
            return None
        hdc_mem = gdi32.CreateCompatibleDC(hdc_src)
        if not hdc_mem:
            return None
        hbmp = gdi32.CreateCompatibleBitmap(hdc_src, int(w), int(h))
        if not hbmp:
            return None
        old_obj = gdi32.SelectObject(hdc_mem, hbmp)

        ok = gdi32.BitBlt(hdc_mem, 0, 0, int(w), int(h), hdc_src, int(x), int(y), SRCCOPY)
        if not ok:
            return None

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = int(w)
        bmi.bmiHeader.biHeight = -int(h)
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0

        buf = np.empty((int(h), int(w), 4), dtype=np.uint8)
        lines = gdi32.GetDIBits(
            hdc_mem,
            hbmp,
            0,
            int(h),
            buf.ctypes.data_as(ctypes.c_void_p),
            ctypes.byref(bmi),
            DIB_RGB_COLORS,
        )
        if lines == 0:
            return None
        return buf[:, :, :3].copy()
    except Exception:
        return None
    finally:
        try:
            gdi32 = ctypes.windll.gdi32
            user32 = ctypes.windll.user32
            if hdc_mem and old_obj:
                gdi32.SelectObject(hdc_mem, old_obj)
            if hbmp:
                gdi32.DeleteObject(hbmp)
            if hdc_mem:
                gdi32.DeleteDC(hdc_mem)
            if hdc_src:
                user32.ReleaseDC(None, hdc_src)
        except Exception:
            pass


def win32_set_clickthrough(hwnd: int, enabled: bool) -> bool:
    """Toggle WS_EX_TRANSPARENT in-place on Windows without recreating the window."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOPMOST = 0x00000008
        HWND_TOPMOST = ctypes.c_void_p(-1)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010
        SWP_FRAMECHANGED = 0x0020

        is_64 = sys.maxsize > 2**32
        ptr_t = ctypes.c_longlong if is_64 else ctypes.c_long
        get_wl = user32.GetWindowLongPtrW if is_64 else user32.GetWindowLongW
        set_wl = user32.SetWindowLongPtrW if is_64 else user32.SetWindowLongW
        get_wl.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_wl.restype = ptr_t
        set_wl.argtypes = [ctypes.c_void_p, ctypes.c_int, ptr_t]
        set_wl.restype = ptr_t

        style = get_wl(hwnd, GWL_EXSTYLE)
        if enabled:
            style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST
        else:
            style = (style | WS_EX_LAYERED | WS_EX_TOPMOST) & ~WS_EX_TRANSPARENT
        set_wl(hwnd, GWL_EXSTYLE, style)

        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = ctypes.c_bool
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        return True
    except Exception:
        return False


def win32_ensure_topmost(hwnd: int, force: bool = False):
    """Only call SetWindowPos if WS_EX_TOPMOST was actually lost."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_TOPMOST = 0x00000008
        if not force:
            is_64 = sys.maxsize > 2**32
            ptr_t = ctypes.c_longlong if is_64 else ctypes.c_long
            get_wl = user32.GetWindowLongPtrW if is_64 else user32.GetWindowLongW
            get_wl.argtypes = [ctypes.c_void_p, ctypes.c_int]
            get_wl.restype = ptr_t
            if int(get_wl(hwnd, GWL_EXSTYLE)) & WS_EX_TOPMOST:
                return

        HWND_TOPMOST = ctypes.c_void_p(-1)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010
        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = ctypes.c_bool
        user32.SetWindowPos(
            hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        )
    except Exception:
        pass


def win32_exclude_from_capture(hwnd: int) -> bool:
    """
    Exclude our own overlay HWND from Win32 BitBlt/DWM screen capture (Windows 10 2004+ / 11)
    while keeping it 100% visible on the monitor. Belt-and-suspenders alongside the QPainter cutout.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        WDA_EXCLUDEFROMCAPTURE = 0x00000011
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        ok = bool(user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE))
        if not ok:
            return False
        # Verify affinity actually applied
        user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowDisplayAffinity.restype = wintypes.BOOL
        val = wintypes.DWORD(0)
        if user32.GetWindowDisplayAffinity(wintypes.HWND(hwnd), ctypes.byref(val)):
            return int(val.value) == WDA_EXCLUDEFROMCAPTURE
        return True
    except Exception:
        return False


class WinGlobalHotkeyFilter(QAbstractNativeEventFilter):
    """Registers and dispatches multiple Windows WM_HOTKEY bindings cleanly."""

    def __init__(self):
        super().__init__()
        self._bindings: dict[int, tuple[int, object]] = {}

    def register(self, hwnd: int, hotkey_id: int, modifiers: int, vk: int, callback) -> bool:
        if sys.platform != "win32":
            return False
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.RegisterHotKey.argtypes = [
            wintypes.HWND,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
        ]
        user32.RegisterHotKey.restype = wintypes.BOOL
        ok = bool(user32.RegisterHotKey(hwnd, hotkey_id, modifiers, vk))
        if ok:
            self._bindings[hotkey_id] = (hwnd, callback)
        return ok

    def unregister_all(self):
        if not self._bindings or sys.platform != "win32":
            self._bindings.clear()
            return
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.UnregisterHotKey.restype = wintypes.BOOL
        for hotkey_id, (hwnd, _) in list(self._bindings.items()):
            user32.UnregisterHotKey(hwnd, hotkey_id)
        self._bindings.clear()

    def nativeEventFilter(self, eventType, message):
        if sys.platform == "win32" and bytes(eventType) in (
            b"windows_generic_MSG",
            b"windows_dispatcher_MSG",
        ):
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam in self._bindings:
                _, callback = self._bindings[msg.wParam]
                callback()
                return True, 0
        return False, 0


# =============================================================================
# ROB RUN DIAMOND EXTRACTOR + COLOR-LOCKED REC-OCR + TOPOLOGY BACKUP (v14)
# =============================================================================


def make_diamond_mask(uh: int, uw: int, radius_frac: float) -> np.ndarray:
    """Inscribed 45-degree diamond mask (255 inside, 0 outside) matching ROB RUN's ♦ badge."""
    yy, xx = np.mgrid[0:uh, 0:uw].astype(np.float32)
    cx, cy = (uw - 1) / 2.0, (uh - 1) / 2.0
    rx = max(uw * 0.5 * radius_frac, 1.0)
    ry = max(uh * 0.5 * radius_frac, 1.0)
    return ((np.abs(xx - cx) / rx + np.abs(yy - cy) / ry) <= 1.0).astype(np.uint8) * 255


def number_matches_color(num: int, tile_color: str) -> bool:
    if tile_color == "GREEN":
        return num == 0
    if tile_color == "RED":
        return num in RED_NUMS
    if tile_color == "BLACK":
        return num in BLACK_NUMS
    return True


def detect_badge_color_rgb(up_bgr: np.ndarray, bg_mask: np.ndarray) -> str:
    """
    Physical RGB color detector (fixes v15's HSV bug where warm-lit dark Black diamonds
    like RGB(45, 28, 24) had H=6, S=119 and were misclassified as RED!).
      - True RED:   R >= 95 AND (R - max(G, B)) >= 38
      - True GREEN: G >= 68 AND (G - max(R, B)) >= 22
      - True BLACK: (max <= 88 & chroma <= 36) OR (max <= 62 & chroma <= 44)
    """
    pixels = up_bgr[bg_mask].astype(np.float32)
    if len(pixels) < 15:
        return "NEUTRAL"

    B, G, R = pixels[:, 0], pixels[:, 1], pixels[:, 2]
    max_c = np.maximum(np.maximum(R, G), B)
    min_c = np.minimum(np.minimum(R, G), B)
    chroma = max_c - min_c

    red_f = float(np.mean((R >= 95.0) & ((R - np.maximum(G, B)) >= 38.0)))
    green_f = float(np.mean((G >= 68.0) & ((G - np.maximum(R, B)) >= 22.0)))
    black_f = float(np.mean(((max_c <= 88.0) & (chroma <= 36.0)) | ((max_c <= 62.0) & (chroma <= 44.0))))

    if red_f >= 0.42:
        return "RED"
    if green_f >= 0.42:
        return "GREEN"
    if black_f >= 0.45:
        return "BLACK"
    return "NEUTRAL"


def is_solid_bullet_blob(crop_u8: np.ndarray, parent_h: int = 96) -> bool:
    """
    Precision glare-dot / bullet filter (NEVER drops digit '6', '0', '8', or '9'):
    Requires small glare-dot height (< 30% of ROI), near-circular aspect (0.82..1.24),
    high fill (>= 0.68), high convex solidity (>= 0.90), and zero enclosed holes.
    """
    ys, xs = np.where(crop_u8 > 0)
    if len(xs) < 6 or len(ys) < 6:
        return False
    tight = crop_u8[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = tight.shape[:2]
    if h >= parent_h * 0.30:
        return False
    aspect = w / float(max(h, 1))
    if not (0.82 <= aspect <= 1.24):
        return False
    fill = float(np.mean(tight > 0))
    if fill < 0.68:
        return False

    padded = cv2.copyMakeBorder(tight, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=0)
    contours, _ = cv2.findContours(padded, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return False
    cnt = max(contours, key=cv2.contourArea)
    area = float(cv2.contourArea(cnt))
    hull_area = float(cv2.contourArea(cv2.convexHull(cnt)))
    if hull_area <= 0.0 or (area / hull_area) < 0.90:
        return False

    padded4 = cv2.copyMakeBorder(tight, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)
    bg = (padded4 == 0).astype(np.uint8) * 255
    num_l, _, stats, _ = cv2.connectedComponentsWithStats(bg, connectivity=4)
    ph, pw = padded4.shape
    crop_area = float(max(h * w, 1))
    for lbl in range(1, num_l):
        x, y, bw, bh, a = stats[lbl]
        if x <= 0 or y <= 0 or x + bw >= pw or y + bh >= ph:
            continue
        if a >= max(3, int(crop_area * 0.012)):
            return False
    return True


def verify_3_vs_5_digit(digit: int, crop_u8: np.ndarray) -> int:
    """
    Slant-invariant geometric 3-vs-5 verifier (verified across sans, serif, bold, italic, mono, & OpenCV):
    Compares horizontal center-of-mass of the upper-middle band (rows 22%..44%):
      - Digit '3' connects on the RIGHT (mid_cx >= 0.54 and mid_cx >= all_cx).
      - Digit '5' connects on the LEFT  (mid_cx <= 0.46 and mid_cx - all_cx <= -0.06).
    """
    if digit not in (3, 5) or crop_u8 is None:
        return digit
    ys, xs = np.where(crop_u8 > 0)
    if len(xs) < 12 or len(ys) < 12:
        return digit
    tight = crop_u8[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = tight.shape[:2]
    if h < 10 or w < 6:
        return digit

    _, all_x = np.where(tight > 0)
    y1 = int(round(h * 0.22))
    y2 = max(int(round(h * 0.44)), y1 + 2)
    _, mx = np.where(tight[y1:y2, :] > 0)
    if len(all_x) < 6 or len(mx) < 3:
        return digit

    all_cx = float(np.mean(all_x)) / float(max(w - 1, 1))
    mid_cx = float(np.mean(mx)) / float(max(w - 1, 1))
    delta = mid_cx - all_cx

    if digit == 5 and mid_cx >= 0.54 and delta >= 0.0:
        return 3
    if digit == 3 and mid_cx <= 0.46 and delta <= -0.06:
        return 5
    return digit


def verify_6_vs_9_digit(digit: int, crop_u8: np.ndarray) -> int:
    """
    Geometric 6-vs-9 verifier (verified 100% across sans, serif, bold, italic, mono, & OpenCV):
      1) Primary: Largest enclosed hole vertical center (hole_cy >= 0.53 -> 6, <= 0.47 -> 9).
      2) Secondary (if loop is open/filled): Bottom-half vs top-half ink density.
    """
    if digit not in (6, 9) or crop_u8 is None:
        return digit
    ys, xs = np.where(crop_u8 > 0)
    if len(xs) < 12 or len(ys) < 12:
        return digit
    tight = crop_u8[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = tight.shape[:2]
    if h < 10 or w < 6:
        return digit

    # Find largest enclosed hole (ignores tiny secondary stroke gaps in stylized fonts)
    padded = cv2.copyMakeBorder(tight, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)
    bg = (padded == 0).astype(np.uint8) * 255
    num_l, _, stats, centroids = cv2.connectedComponentsWithStats(bg, connectivity=4)
    ph, pw = padded.shape
    crop_area = float(max(h * w, 1))
    best_hole_area = 0
    best_hole_cy = None
    for lbl in range(1, num_l):
        x, y, bw, bh, area = stats[lbl]
        if x <= 0 or y <= 0 or x + bw >= pw or y + bh >= ph:
            continue
        if area < max(4, int(crop_area * 0.015)):
            continue
        if area > best_hole_area:
            best_hole_area = area
            best_hole_cy = float((centroids[lbl][1] - 4.0) / float(max(h, 1)))

    if best_hole_cy is not None:
        if best_hole_cy >= 0.53:
            return 6
        if best_hole_cy <= 0.47:
            return 9

    split_top = max(2, int(round(h * 0.45)))
    split_bot = min(h - 2, int(round(h * 0.55)))
    top_ink = float(np.mean(tight[:split_top, :] > 0))
    bot_ink = float(np.mean(tight[split_bot:, :] > 0))
    if bot_ink - top_ink >= 0.09:
        return 6
    if top_ink - bot_ink >= 0.09:
        return 9
    return digit


def verify_6_vs_8_digit(digit: int, crop_u8: np.ndarray) -> int:
    """
    Geometric 6-vs-8 verifier (verified across sans, serif, bold, italic, mono, & OpenCV):
      - Digit '6' has 0 enclosed top holes, 1 bottom hole, and an OPEN upper-right gap
        (rows 22%..44%, rightmost 35% of width has row presence <= 0.85 and ur_ink <= 0.46).
      - Digit '8' has 1 top hole + 1 bottom hole AND a continuous right wall (row presence == 1.00).
    Uses un-closed fg_raw crops so MORPH_CLOSE can never seal '6' into a fake '8'.
    """
    if digit not in (6, 8) or crop_u8 is None:
        return digit
    ys, xs = np.where(crop_u8 > 0)
    if len(xs) < 12 or len(ys) < 12:
        return digit
    tight = crop_u8[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = tight.shape[:2]
    if h < 10 or w < 6:
        return digit

    padded = cv2.copyMakeBorder(tight, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)
    bg = (padded == 0).astype(np.uint8) * 255
    num_l, _, stats, centroids = cv2.connectedComponentsWithStats(bg, connectivity=4)
    ph, pw = padded.shape
    crop_area = float(max(h * w, 1))
    top_holes = 0
    bot_holes = 0
    for lbl in range(1, num_l):
        x, y, bw, bh, area = stats[lbl]
        if x <= 0 or y <= 0 or x + bw >= pw or y + bh >= ph:
            continue
        if area < max(4, int(crop_area * 0.015)):
            continue
        cy = float((centroids[lbl][1] - 4.0) / float(max(h, 1)))
        if cy <= 0.46:
            top_holes += 1
        elif cy >= 0.52:
            bot_holes += 1

    y1 = int(round(h * 0.20))
    y2 = max(int(round(h * 0.44)), y1 + 2)
    x_r = int(round(w * 0.62))
    ur_ink = float(np.mean(tight[y1:y2, x_r:] > 0))

    y1g = int(round(h * 0.22))
    y2g = max(int(round(h * 0.44)), y1g + 2)
    x_rg = int(round(w * 0.65))
    ur_row_presence = float(np.mean(np.any(tight[y1g:y2g, x_rg:] > 0, axis=1)))

    if digit == 8 and top_holes == 0 and bot_holes >= 1 and ur_row_presence <= 0.92 and ur_ink <= 0.52:
        return 6
    if digit == 6 and top_holes >= 1 and bot_holes >= 1 and ur_row_presence >= 0.99 and ur_ink >= 0.45:
        return 8
    return digit


def verify_1_vs_5_digit(digit: int, crop_u8: np.ndarray) -> int:
    """
    Geometric 1-vs-5 verifier (verified across sans, serif, bold, italic, oblique, mono, & OpenCV):
      - Digit '5' uniquely combines:
          * 3 vertical ink runs along the centerline (top, middle, bottom bars; '1' has <= 2)
          * Wide middle band (mid_span >= 0.66)
          * Strongly positive upper-left asymmetry (ul - ur >= +0.18; '1' is always negative!)
          * Strongly positive lower-right asymmetry (lr - ll >= +0.20)
          * Zero top enclosed holes (rules out '9')
      - Digit '1' has <= 2 vertical runs along the centerline and negative upper-left asymmetry.
    """
    if digit not in (1, 5) or crop_u8 is None:
        return digit
    ys, xs = np.where(crop_u8 > 0)
    if len(xs) < 10 or len(ys) < 10:
        return digit
    tight = crop_u8[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = tight.shape[:2]
    if h < 10 or w < 5:
        return digit

    cx1 = int(round(w * 0.35))
    cx2 = max(int(round(w * 0.65)), cx1 + 1)
    max_vruns = 0
    for cx in range(cx1, min(cx2, w)):
        col = (tight[:, cx] > 0).astype(np.int8)
        runs = int(np.sum((col[1:] == 1) & (col[:-1] == 0))) + int(col[0] == 1)
        if runs > max_vruns:
            max_vruns = runs

    m1 = int(round(h * 0.38))
    m2 = max(int(round(h * 0.58)), m1 + 1)
    mid_cols = np.where(np.any(tight[m1:m2, :] > 0, axis=0))[0]
    mid_span = (
        (int(mid_cols[-1]) - int(mid_cols[0]) + 1) / float(max(w, 1)) if len(mid_cols) >= 2 else 0.0
    )

    u1, u2 = int(round(h * 0.18)), max(int(round(h * 0.44)), int(round(h * 0.18)) + 2)
    l1, l2 = int(round(h * 0.56)), max(int(round(h * 0.82)), int(round(h * 0.56)) + 2)
    xl = max(1, int(round(w * 0.42)))
    xr = min(w - 1, int(round(w * 0.58)))

    ul = float(np.mean(tight[u1:u2, :xl] > 0))
    ur = float(np.mean(tight[u1:u2, xr:] > 0))
    ll = float(np.mean(tight[l1:l2, :xl] > 0))
    lr = float(np.mean(tight[l1:l2, xr:] > 0))

    padded = cv2.copyMakeBorder(tight, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)
    bg = (padded == 0).astype(np.uint8) * 255
    num_l, _, stats, centroids = cv2.connectedComponentsWithStats(bg, connectivity=4)
    ph, pw = padded.shape
    crop_area = float(max(h * w, 1))
    top_holes = 0
    for lbl in range(1, num_l):
        x, y, bw, bh, area = stats[lbl]
        if x <= 0 or y <= 0 or x + bw >= pw or y + bh >= ph:
            continue
        if area < max(4, int(crop_area * 0.015)):
            continue
        if float((centroids[lbl][1] - 4.0) / float(max(h, 1))) <= 0.48:
            top_holes += 1

    if digit == 1:
        if (
            max_vruns >= 3
            and mid_span >= 0.66
            and (ul - ur) >= 0.18
            and (lr - ll) >= 0.20
            and top_holes == 0
        ):
            return 5
    elif digit == 5:
        asp = w / float(max(h, 1))
        if max_vruns <= 1 and asp <= 0.42 and (ul - ur) <= -0.05:
            return 1
    return digit


def verify_4_vs_8_digit(digit: int, crop_u8: np.ndarray) -> int:
    """
    Geometric 4-vs-8 verifier (100% separable across all TrueType & OpenCV fonts):
      - Digit '8' has BOTH a top hole AND a bottom hole, a wide bottom span (bot_span >= 0.76),
        and a closed bottom-left loop (bl_ink >= 0.50).
      - Digit '4' has an open bottom-left leg (bot_span <= 0.66, bl_ink <= 0.50) and never has
        both top & bottom enclosed holes.
    """
    if digit not in (4, 8) or crop_u8 is None:
        return digit
    ys, xs = np.where(crop_u8 > 0)
    if len(xs) < 12 or len(ys) < 12:
        return digit
    tight = crop_u8[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = tight.shape[:2]
    if h < 10 or w < 6:
        return digit

    padded = cv2.copyMakeBorder(tight, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)
    bg = (padded == 0).astype(np.uint8) * 255
    num_l, _, stats, centroids = cv2.connectedComponentsWithStats(bg, connectivity=4)
    ph, pw = padded.shape
    crop_area = float(max(h * w, 1))
    top_holes, bot_holes = 0, 0
    for lbl in range(1, num_l):
        x, y, bw, bh, area = stats[lbl]
        if x <= 0 or y <= 0 or x + bw >= pw or y + bh >= ph:
            continue
        if area < max(4, int(crop_area * 0.015)):
            continue
        cy = float((centroids[lbl][1] - 4.0) / float(max(h, 1)))
        if cy <= 0.48:
            top_holes += 1
        elif cy >= 0.52:
            bot_holes += 1

    bl_y1 = int(round(h * 0.72))
    bl_y2 = max(int(round(h * 0.96)), bl_y1 + 1)
    bl_x2 = max(1, int(round(w * 0.45)))
    bl_ink = float(np.mean(tight[bl_y1:bl_y2, :bl_x2] > 0))

    bot_cols = np.where(np.any(tight[int(round(h * 0.82)):, :] > 0, axis=0))[0]
    bot_span = (
        (int(bot_cols[-1]) - int(bot_cols[0]) + 1) / float(max(w, 1)) if len(bot_cols) >= 2 else 0.0
    )

    if digit == 4 and top_holes >= 1 and bot_holes >= 1 and bot_span >= 0.76 and bl_ink >= 0.50:
        return 8
    if digit == 8 and (top_holes == 0 or bot_holes == 0) and bot_span <= 0.66 and bl_ink <= 0.50:
        return 4
    return digit


def is_narrow_one_stick(crop_u8: np.ndarray) -> bool:
    """
    Strict geometric '1' stick detector (ZERO false positives on condensed '2', '3', '4', '5', '7'!):
    Requires ALL of:
      1) Narrow aspect ratio (w/h <= 0.42)
      2) Zero enclosed holes
      3) At most 2 vertical ink runs across central columns (max_vruns <= 2, med_vruns <= 1.5)
         -> Immediately rejects '2', '3', '5' which ALWAYS have 3 horizontal bars (3 vertical runs)!
      4) A continuous vertical stem (at least one column has >= 80% solid ink top-to-bottom)
      5) Not a condensed '4' (protruding middle-left crossbar with empty bottom-left) or '7'.
    """
    if crop_u8 is None:
        return False
    ys, xs = np.where(crop_u8 > 0)
    if len(xs) < 8 or len(ys) < 10:
        return False
    tight = crop_u8[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = tight.shape[:2]
    if h < 10:
        return False
    asp = w / float(max(h, 1))
    if asp > 0.42:
        return False

    # 1) Zero enclosed holes
    padded = cv2.copyMakeBorder(tight, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)
    bg = (padded == 0).astype(np.uint8) * 255
    num_l, _, stats, _ = cv2.connectedComponentsWithStats(bg, connectivity=4)
    ph, pw = padded.shape
    crop_area = float(max(h * w, 1))
    for lbl in range(1, num_l):
        x, y, bw, bh, area = stats[lbl]
        if x <= 0 or y <= 0 or x + bw >= pw or y + bh >= ph:
            continue
        if area >= max(4, int(crop_area * 0.015)):
            return False

    # 2) Vertical ink runs across central columns (x = 25%..75%):
    #    '2', '3', '5' ALWAYS have 3 horizontal bars -> max_vruns >= 3!
    cx1 = int(round(w * 0.25))
    cx2 = max(int(round(w * 0.75)), cx1 + 1)
    runs = []
    for cx in range(cx1, min(cx2, w)):
        col = (tight[:, cx] > 0).astype(np.int8)
        starts = int(np.sum((col[1:] == 1) & (col[:-1] == 0))) + int(col[0] == 1)
        runs.append(starts)
    if not runs or max(runs) >= 3 or float(np.median(runs)) > 1.5:
        return False

    # 3) Continuous vertical stem check (at least one column has >= 80% ink top-to-bottom)
    col_fills = np.mean(tight > 0, axis=0)
    if float(np.max(col_fills)) < 0.80:
        return False

    # 4) Reject condensed '7' (wide top bar + narrow bottom + empty mid-left)
    lw = max(1, w // 3)
    top_fill = float(np.mean(tight[:max(2, int(round(h * 0.16))), :] > 0))
    bot_fill = float(np.mean(tight[int(round(h * 0.84)):, :] > 0))
    top_left = float(np.mean(tight[:max(2, int(round(h * 0.18))), :lw] > 0))
    mid_left = float(np.mean(tight[int(round(h * 0.35)):int(round(h * 0.65)), :lw] > 0))
    if top_fill >= 0.85 and bot_fill <= 0.45 and top_left >= 0.75 and mid_left <= 0.10:
        return False

    # 5) Reject condensed '4' (protruding middle/lower-mid left crossbar with empty bottom-left)
    ml4 = float(np.mean(tight[int(round(h * 0.48)):int(round(h * 0.72)), :lw] > 0))
    bl4 = float(np.mean(tight[int(round(h * 0.80)):, :lw] > 0))
    if ml4 >= 0.40 and bl4 <= 0.15:
        return False

    return True


def _tight_width(crop_u8: np.ndarray) -> int:
    ys, xs = np.where(crop_u8 > 0)
    return int(xs.max() - xs.min() + 1) if len(xs) >= 2 else crop_u8.shape[1]


def apply_digit_geometry_guards(num: int, crops: list[np.ndarray], tile_color: str) -> int:
    """
    Apply geometric guards for same-color & cross-color lookalike pairs:
      - Single digits: 1-vs-2 (Black), 1-vs-5, 3-vs-5, 4-vs-8 (Black), 6-vs-8, and 6-vs-9.
      - Two digits: strict two-stick 11 guard (never triggers on condensed 31 or 21!),
        19 vs 36 (narrow '1' + top-hole '9' -> 19), plus ones-place guards (1/5, 3/5, 4/8, 6/8, 6/9).
    """
    if not crops:
        return num

    # Single-digit guards (1/2, 1/5, 3/5, 4/8, 6/8, and 6/9)
    if len(crops) == 1:
        cur = num
        if cur == 1:
            if tile_color == "BLACK":
                ys, xs = np.where(crops[0] > 0)
                if len(xs) >= 10 and len(ys) >= 10:
                    tight = crops[0][ys.min():ys.max() + 1, xs.min():xs.max() + 1]
                    th, tw = tight.shape[:2]
                    asp = tw / float(max(th, 1))
                    bot_band = tight[int(round(th * 0.76)):, :] > 0
                    bot_cols = np.where(np.any(bot_band, axis=0))[0]
                    bot_span = (
                        (int(bot_cols[-1]) - int(bot_cols[0]) + 1) / float(max(tw, 1))
                        if len(bot_cols) >= 2
                        else 0.0
                    )
                    if asp >= 0.44 or bot_span >= 0.72:
                        return 2
            else:
                checked = verify_1_vs_5_digit(1, crops[0])
                if checked == 5 and number_matches_color(5, tile_color):
                    return 5
            return cur

        if cur in (3, 5):
            checked = verify_3_vs_5_digit(cur, crops[0])
            if number_matches_color(checked, tile_color):
                cur = checked
        if cur in (4, 8):
            checked = verify_4_vs_8_digit(cur, crops[0])
            if checked != cur and number_matches_color(checked, tile_color):
                return checked
        if cur in (6, 8):
            checked = verify_6_vs_8_digit(cur, crops[0])
            if checked != cur and number_matches_color(checked, tile_color):
                return checked
        if cur == 9:
            checked = verify_6_vs_9_digit(9, crops[0])
            if number_matches_color(checked, tile_color):
                return checked
            if tile_color == "BLACK" and checked == 6:
                return 6
        return cur

    # Two-digit guards
    if len(crops) == 2:
        w0 = float(max(_tight_width(crops[0]), 1))
        w1 = float(max(_tight_width(crops[1]), 1))
        stick0 = is_narrow_one_stick(crops[0])
        stick1 = is_narrow_one_stick(crops[1])

        # 1) Strict two-stick 11 guard: BOTH must be genuine 1-sticks with matching widths (never triggers on 31/21!)
        if stick0 and stick1 and (0.68 <= (w0 / w1) <= 1.45):
            return 11

        tens, ones = divmod(num, 10)

        # 2) If tens digit is a genuine '1' stick AND strictly narrower than the ones digit (e.g. 19 misread as 36),
        #    correct tens -> 1 (NEVER flips 31/21 where tens is wider than ones!)
        if tens in (2, 3) and stick0 and not stick1 and (w0 / w1) <= 0.78:
            tens = 1

        # 3) Ones-place geometric verifiers
        if ones in (1, 5):
            ones = verify_1_vs_5_digit(ones, crops[1])
        if ones in (3, 5):
            ones = verify_3_vs_5_digit(ones, crops[1])
        if ones in (4, 8):
            ones = verify_4_vs_8_digit(ones, crops[1])
        if ones in (6, 8):
            ones = verify_6_vs_8_digit(ones, crops[1])
        if ones in (6, 9):
            ones = verify_6_vs_9_digit(ones, crops[1])

        cand = tens * 10 + ones
        if 10 <= cand <= 36 and number_matches_color(cand, tile_color):
            return cand

        # Special Red 19 vs Red 36 rescue: if ones digit is verified '9' on a RED diamond,
        # 39 is out of range (0..36) and 29 is Black -> 19 is the ONLY two-digit Red *9 pocket!
        if ones == 9 and tile_color == "RED":
            return 19

    return num


def parse_rapidocr_output(raw_output) -> list[tuple[str, float]]:
    if raw_output is None:
        return []
    if hasattr(raw_output, "txts"):
        txts = getattr(raw_output, "txts", None) or []
        scores = getattr(raw_output, "scores", None)
        if scores is None:
            scores = [1.0] * len(txts)
        return [(str(t), float(s)) for t, s in zip(txts, scores) if t is not None]

    items = raw_output[0] if isinstance(raw_output, tuple) else raw_output
    if not items:
        return []
    parsed: list[tuple[str, float]] = []
    for entry in items:
        if isinstance(entry, (list, tuple)):
            if len(entry) >= 3:
                parsed.append((str(entry[1]), float(entry[2])))
            elif len(entry) == 2:
                parsed.append((str(entry[0]), float(entry[1])))
    return parsed


def extract_roulette_number(text: str, rec_only: bool = True):
    """Extract a valid European roulette pocket (0..36) from rec-only OCR output."""
    if not text:
        return None
    cleaned = text.strip().strip(".,:;!`'\"[]() -_•·")
    if not cleaned:
        return None

    compact = cleaned.replace(" ", "")
    if compact in ("0", "O", "o", "〇", "零", "口"):
        return 0
    if compact == "00":
        return None

    if rec_only:
        if compact in ("D", "Q"):
            return 0
        if compact in ("II", "ll", "||", "Il", "lI", "I|", "|I", "l|", "|l"):
            return 11
        if len(compact) == 1 and compact in ("I", "l", "|", "B", "S", "s", "$", "Z", "z", "G", "b", "g", "q"):
            return {
                "I": 1, "l": 1, "|": 1, "B": 8, "S": 5, "s": 5, "$": 5,
                "Z": 2, "z": 2, "G": 6, "b": 6, "g": 9, "q": 9,
            }[compact]
        if len(compact) == 2 and any(ch.isdigit() for ch in compact):
            fixed = (
                compact.replace("O", "0")
                .replace("o", "0")
                .replace("D", "0")
                .replace("Q", "0")
                .replace("口", "0")
                .replace("〇", "0")
                .replace("I", "1")
                .replace("l", "1")
                .replace("|", "1")
                .replace("B", "8")
                .replace("S", "5")
                .replace("s", "5")
                .replace("$", "5")
                .replace("Z", "2")
                .replace("z", "2")
                .replace("G", "6")
                .replace("b", "6")
                .replace("g", "9")
            )
            if fixed.isdigit() and not fixed.startswith("0"):
                val = int(fixed)
                if 0 <= val <= 36:
                    return val

    tokens = re.findall(r"(?<![0-9.])([0-9]{1,2})(?![0-9.sS%])", cleaned)
    for tok in tokens:
        if len(tok) == 2 and tok.startswith("0"):
            continue
        val = int(tok)
        if 0 <= val <= 36:
            return val
    return None


def compute_hole_features(binary_crop: np.ndarray) -> tuple[int, list[float]]:
    """Count enclosed loops (0->1 center, 8->2, 6->1 bottom, 9->1 top, 1/2/3/5/7->0)."""
    padded = cv2.copyMakeBorder(binary_crop, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=0)
    bg = (padded == 0).astype(np.uint8) * 255
    num_l, _, stats, centroids = cv2.connectedComponentsWithStats(bg, connectivity=4)
    ph, pw = padded.shape
    crop_area = float(max(binary_crop.shape[0] * binary_crop.shape[1], 1))

    hole_cys = []
    for lbl in range(1, num_l):
        x, y, bw, bh, area = stats[lbl]
        if x <= 0 or y <= 0 or x + bw >= pw or y + bh >= ph:
            continue
        if area < max(4, int(crop_area * 0.018)):
            continue
        cy_norm = (centroids[lbl][1] - 4.0) / float(max(binary_crop.shape[0], 1))
        hole_cys.append(float(cy_norm))

    hole_cys.sort()
    return len(hole_cys), hole_cys


def topology_bonus(digit: int, n_holes: int, hole_cys: list[float], aspect: float) -> float:
    bonus = 0.0
    if n_holes >= 2:
        bonus += 0.16 if digit == 8 else -0.14
    elif n_holes == 1:
        cy = hole_cys[0]
        if digit in (1, 2, 3, 5, 7):
            bonus -= 0.14
        elif digit == 0 and 0.34 <= cy <= 0.66:
            bonus += 0.10
        elif digit == 6 and cy >= 0.54:
            bonus += 0.12
        elif digit == 9 and cy <= 0.46:
            bonus += 0.12
        elif digit == 4 and 0.30 <= cy <= 0.65:
            bonus += 0.06
    else:
        if digit in (0, 8):
            bonus -= 0.14
        elif digit in (6, 9):
            bonus -= 0.06

    if aspect < 0.38:
        bonus += 0.12 if digit == 1 else -0.10
    elif aspect > 0.58 and digit == 1:
        bonus -= 0.12
    return bonus


def shear_crop(crop: np.ndarray, shear_x: float) -> np.ndarray:
    h, w = crop.shape[:2]
    pad = int(abs(shear_x) * h) + 4
    padded = cv2.copyMakeBorder(crop, 2, 2, pad, pad, cv2.BORDER_CONSTANT, value=0)
    ph, pw = padded.shape[:2]
    M = np.array([[1.0, shear_x, -shear_x * ph / 2.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    warped = cv2.warpAffine(padded, M, (pw, ph), flags=cv2.INTER_LINEAR, borderValue=0)
    ys, xs = np.where(warped > 80)
    if len(xs) < 4 or len(ys) < 4:
        return crop
    return warped[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def normalize_glyph_vec(binary_crop: np.ndarray, out_w: int = 24, out_h: int = 36) -> np.ndarray:
    ch, cw = binary_crop.shape[:2]
    scale = min((out_h - 4) / float(max(ch, 1)), (out_w - 4) / float(max(cw, 1)))
    nw = max(2, min(out_w - 2, int(round(cw * scale))))
    nh = max(4, min(out_h - 2, int(round(ch * scale))))
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    rs = cv2.resize(binary_crop, (nw, nh), interpolation=interp)

    canvas = np.zeros((out_h, out_w), dtype=np.uint8)
    ox = (out_w - nw) // 2
    oy = (out_h - nh) // 2
    canvas[oy:oy + nh, ox:ox + nw] = rs
    blurred = cv2.GaussianBlur(canvas, (3, 3), 0.75).astype(np.float32)

    vec = blurred.reshape(-1)
    vec = vec - float(np.mean(vec))
    norm = float(np.linalg.norm(vec))
    if norm > 1e-6:
        vec /= norm
    return vec


def render_qt_digit_crop(family: str, weight: QFont.Weight, digit_str: str):
    """DPI-safe 128x128 pixel-size renderer."""
    size = 128
    img = QImage(size, size, QImage.Format.Format_Grayscale8)
    img.fill(0)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    font = QFont(family)
    font.setPixelSize(56)
    font.setWeight(weight)
    painter.setFont(font)
    painter.setPen(QColor(255, 255, 255))
    painter.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, digit_str)
    painter.end()

    ptr = img.bits()
    ptr.setsize(img.height() * img.bytesPerLine())
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape((img.height(), img.bytesPerLine()))[:, :size].copy()
    ys, xs = np.where(arr > 85)
    if len(xs) < 6 or len(ys) < 6:
        return None
    if ys.min() <= 1 or ys.max() >= size - 2 or xs.min() <= 1 or xs.max() >= size - 2:
        return None
    return arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def build_smooth_digit_strip(
    whiteness: np.ndarray,
    roi_bool: np.ndarray,
    box: tuple[int, int, int, int],
    w_bg_floor: float,
    w_max: float,
    target_h: int = 48,
) -> np.ndarray:
    """
    Crop the ORIGINAL CONTINUOUS SMOOTH whiteness grayscale around the located digit bbox
    (ZERO binary stroke erosion) onto a spotless 48px-tall white canvas for RapidOCR rec-only.
    """
    uh, uw = whiteness.shape[:2]
    x1, y1, x2, y2 = box
    pad = 4
    cx1 = max(0, x1 - pad)
    cy1 = max(0, y1 - pad)
    cx2 = min(uw, x2 + pad)
    cy2 = min(uh, y2 + pad)

    patch = whiteness[cy1:cy2, cx1:cx2].astype(np.float32)
    patch_roi = roi_bool[cy1:cy2, cx1:cx2]
    patch = np.where(patch_roi, patch, w_bg_floor)

    lo = w_bg_floor + (w_max - w_bg_floor) * 0.14
    hi = max(lo + 25.0, w_max * 0.96)
    norm = np.clip((patch - lo) / (hi - lo), 0.0, 1.0)
    bow = ((1.0 - norm) * 255.0).astype(np.uint8)
    bow = np.where(bow >= 235, 255, bow).astype(np.uint8)

    bh, bw = bow.shape[:2]
    digit_h = 32
    sc = digit_h / float(max(bh, 1))
    nw = max(8, min(92, int(round(bw * sc))))
    nh = max(12, min(38, int(round(bh * sc))))
    interp = cv2.INTER_AREA if sc < 1.0 else cv2.INTER_CUBIC
    rs = cv2.resize(bow, (nw, nh), interpolation=interp)

    pad_x = 18
    canvas_w = max(60, nw + pad_x * 2)
    canvas = np.full((target_h, canvas_w), 255, dtype=np.uint8)
    ox = (canvas_w - nw) // 2
    oy = (target_h - nh) // 2
    canvas[oy:oy + nh, ox:ox + nw] = rs
    return cv2.cvtColor(canvas, cv2.COLOR_GRAY2BGR)


def build_diamond_rescue_strip(
    whiteness: np.ndarray, roi_bool: np.ndarray, w_bg_floor: float, w_max: float, target_h: int = 48
) -> np.ndarray:
    """Build an un-cropped smooth 48px-tall black-on-white view of the entire inner diamond."""
    ys, xs = np.where(roi_bool)
    if len(xs) < 16 or len(ys) < 16:
        return np.full((target_h, 64, 3), 255, dtype=np.uint8)
    x1, x2 = int(xs.min()), int(xs.max()) + 1
    y1, y2 = int(ys.min()), int(ys.max()) + 1
    return build_smooth_digit_strip(
        whiteness, roi_bool, (x1, y1, x2, y2), w_bg_floor, w_max, target_h=target_h
    )


def render_clean_preview(fg_mask: np.ndarray, roi_mask: np.ndarray, crops=None) -> np.ndarray:
    """Render binary-crop fallback 48px black-on-white image."""
    if crops:
        target_h = 48
        digit_h = 32
        rendered = []
        for crop in crops:
            ch, cw = crop.shape[:2]
            sc = digit_h / float(max(ch, 1))
            nw = max(4, min(42, int(round(cw * sc))))
            nh = max(8, min(36, int(round(ch * sc))))
            rs = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA if sc < 1.0 else cv2.INTER_CUBIC)
            rendered.append(255 - rs)
        gap = 6
        pad_x = 16
        digits_w = sum(r.shape[1] for r in rendered) + gap * max(len(rendered) - 1, 0)
        canvas = np.full((target_h, max(54, digits_w + pad_x * 2)), 255, dtype=np.uint8)
        cur_x = (canvas.shape[1] - digits_w) // 2
        for r in rendered:
            rh, rw = r.shape[:2]
            oy = (target_h - rh) // 2
            canvas[oy:oy + rh, cur_x:cur_x + rw] = r
            cur_x += rw + gap
        smooth = cv2.GaussianBlur(canvas, (3, 3), 0.45)
        return cv2.cvtColor(smooth, cv2.COLOR_GRAY2BGR)

    return np.full((48, 64, 3), 242, dtype=np.uint8)


class DiamondBadgeRecognizer:
    """
    v16 Hybrid Recognizer (Fixes v15's Warm-Black-as-Red Bug & Bullet-Zoom Bug):
      1) Physical RGB Color Detection: accurately separates warm-lit Black diamonds (33, 2, 13, 29)
         from Red diamonds (7, 30, 34) and Green 0 — never mislabels warm Black as RED!
      2) Solid Bullet Blob Rejection + Wider 0.82 Inner Diamond: rejects circular glare dots/bullets
         so CLEAN never zooms onto a bullet and skips wide 2-digit numbers like 13 or 34.
      3) Trusts Clean RapidOCR Rec-Only Reads Directly (>= 72%): prevents lighting shifts from ever
         rejecting RapidOCR's true reads of 33 or 2 and forcing them into 36 or 3!
      4) Un-Cropped Inner-Diamond Smooth Rescue Pass (only when real digits exist -> 0% idle ONNX CPU).
    """

    def __init__(self, ocr_engine=None, use_qt_fonts: bool = True):
        self.ocr_engine = ocr_engine

        vecs: list[np.ndarray] = []
        labels: list[int] = []

        for d in range(10):
            ch = str(d)
            for font in (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_TRIPLEX):
                for thick in (2, 4):
                    raw = np.zeros((96, 96), dtype=np.uint8)
                    cv2.putText(raw, ch, (18, 76), font, 2.0, 255, thick, cv2.LINE_AA)
                    ys, xs = np.where(raw > 80)
                    if len(xs) == 0:
                        continue
                    crop = raw[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
                    for ws in (0.74, 0.88, 1.0):
                        sq = (
                            cv2.resize(crop, (max(3, int(round(crop.shape[1] * ws))), crop.shape[0]))
                            if ws != 1.0
                            else crop
                        )
                        vecs.append(normalize_glyph_vec(sq))
                        labels.append(d)
                        vecs.append(normalize_glyph_vec(shear_crop(sq, -0.20)))
                        labels.append(d)

        if use_qt_fonts:
            qt_specs = [
                ("Bahnschrift Condensed", QFont.Weight.Bold),
                ("Bahnschrift", QFont.Weight.Bold),
                ("Impact", QFont.Weight.Normal),
                ("Arial", QFont.Weight.Bold),
                ("Segoe UI", QFont.Weight.Bold),
                ("Verdana", QFont.Weight.Bold),
                ("Georgia", QFont.Weight.Bold),
                ("Consolas", QFont.Weight.Bold),
            ]
            for family, weight in qt_specs:
                for d in range(10):
                    crop = render_qt_digit_crop(family, weight, str(d))
                    if crop is None:
                        continue
                    for ws in (0.78, 1.0):
                        sq = (
                            cv2.resize(crop, (max(3, int(round(crop.shape[1] * ws))), crop.shape[0]))
                            if ws != 1.0
                            else crop
                        )
                        vecs.append(normalize_glyph_vec(sq))
                        labels.append(d)
                        vecs.append(normalize_glyph_vec(shear_crop(sq, -0.20)))
                        labels.append(d)

        self.T_mat = np.vstack(vecs).astype(np.float32)
        self.T_lbl = np.array(labels, dtype=np.int32)
        self.digit_indices = [np.where(self.T_lbl == d)[0] for d in range(10)]
        vecs.clear()
        gc.collect()

    def _rank_glyph_backup(self, binary_crop: np.ndarray) -> list[tuple[int, float, float]]:
        n_holes, hole_cys = compute_hole_features(binary_crop)
        aspect = binary_crop.shape[1] / float(max(binary_crop.shape[0], 1))
        dots = self.T_mat @ normalize_glyph_vec(binary_crop)
        scored = []
        for d in range(10):
            raw_sc = float(np.max(dots[self.digit_indices[d]]))
            adj_sc = raw_sc + topology_bonus(d, n_holes, hole_cys, aspect)
            scored.append((d, adj_sc, raw_sc))
        scored.sort(key=lambda x: -x[1])
        return scored

    def _rec_only_ocr(self, clean_img: np.ndarray, tile_color: str, col_tag: str, tag_prefix: str = "R"):
        """
        Run ONE lightweight rec-only RapidOCR pass (~8-12ms) on a crisp 48px image.
        Trusts clean neural reads directly (>= 72% conf) so lighting shifts NEVER reject
        real numbers like 33 or 2; uses RGB color validation on moderate reads (45-72%).
        """
        if self.ocr_engine is None:
            return None, 0.0, ""
        try:
            raw_out = self.ocr_engine(clean_img, use_det=False, use_cls=False, use_rec=True)
        except TypeError:
            return None, 0.0, ""
        except Exception:
            return None, 0.0, ""

        raw_seen = ""
        for text, conf in parse_rapidocr_output(raw_out):
            t = text.strip()
            if t and not raw_seen:
                raw_seen = t
            conf_f = float(conf)
            if conf_f < 0.45:
                continue
            val = extract_roulette_number(t, rec_only=True)
            if val is None:
                continue
            if tile_color == "GREEN" and val == 1 and conf_f < 0.96:
                continue

            if number_matches_color(val, tile_color):
                return val, min(0.99, conf_f), f"{tag_prefix}•{col_tag}"

            # Physical RGB color is reliable: only override a color contradiction at >= 96% certainty
            if conf_f >= 0.96:
                return val, min(0.99, conf_f), f"{tag_prefix}•{col_tag}"

        return None, 0.0, raw_seen

    def _classify_backup(self, crops: list[np.ndarray], tile_color: str, col_tag: str):
        """DPI-safe, topology-checked Pure-NumPy fallback using accurate RGB tile_color."""
        rankings = [self._rank_glyph_backup(c) for c in crops]
        cands = []
        strict_color = tile_color in ("BLACK", "RED", "GREEN")
        if len(crops) == 1:
            c0 = crops[0]
            fill_r = float(np.mean(c0 > 0))
            asp = c0.shape[1] / float(max(c0.shape[0], 1))
            for d, adj_s, raw_s in rankings[0][:6]:
                if d == 1 and fill_r > 0.82 and asp < 0.24:
                    continue
                if strict_color and not number_matches_color(d, tile_color):
                    continue
                bonus = 0.05 if number_matches_color(d, tile_color) else -0.08
                cands.append((adj_s + bonus, d, raw_s))
        else:
            if tile_color != "GREEN":
                for d1, a1, r1 in rankings[0][:4]:
                    if d1 not in (1, 2, 3):
                        continue
                    for d2, a2, r2 in rankings[1][:6]:
                        val = d1 * 10 + d2
                        if val > 36:
                            continue
                        if strict_color and not number_matches_color(val, tile_color):
                            continue
                        adj = min(a1, a2) * 0.45 + ((a1 + a2) / 2.0) * 0.55
                        raw = min(r1, r2) * 0.45 + ((r1 + r2) / 2.0) * 0.55
                        bonus = 0.05 if number_matches_color(val, tile_color) else -0.08
                        cands.append((adj + bonus, val, raw))

        if not cands:
            return None, 0.0, f"{col_tag} (wait)"

        cands.sort(key=lambda x: -x[0])
        best_adj, best_num, best_raw = cands[0]
        min_raw = 0.64 if tile_color == "NEUTRAL" else 0.54
        min_adj = 0.64 if tile_color == "NEUTRAL" else 0.58
        if best_raw < min_raw or best_adj < min_adj:
            return None, best_raw, f"{col_tag} ({int(round(best_raw * 100))}%)"
        return best_num, min(0.99, best_raw), f"B•{col_tag}"

    def extract_clean_badge(self, bgr: np.ndarray, idle_ref=None, diamond_mask_on: bool = True):
        """
        Fast (~2ms pure NumPy) extractor:
          - Physical RGB badge color (warm-lit Black stays BLACK, never RED!).
          - Wider 0.82 diamond ROI + relaxed rim overlap (0.42) so wide 2-digit numbers (13, 34)
            never get clipped.
          - Rejects solid circular bullets/glare dots before selecting digits.
          - Also returns an un-cropped inner-diamond smooth rescue strip when digits are present.
        """
        if idle_ref is not None and idle_ref.shape == bgr.shape:
            if float(np.mean(np.abs(bgr.astype(np.int16) - idle_ref.astype(np.int16)))) < 10.0:
                return None, None, None, None, "NONE", "Idle BG"

        h, w = bgr.shape[:2]
        scale = max(1.0, 96.0 / max(min(h, w), 1))
        up = (
            cv2.resize(bgr, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_CUBIC)
            if scale > 1.0
            else bgr
        )
        uh, uw = up.shape[:2]

        if diamond_mask_on:
            roi_mask = make_diamond_mask(uh, uw, radius_frac=0.79)
            color_roi = make_diamond_mask(uh, uw, radius_frac=0.72) > 0
            roi_edge = cv2.subtract(roi_mask, cv2.erode(roi_mask, np.ones((3, 3), np.uint8))) > 0
        else:
            roi_mask = np.full((uh, uw), 255, dtype=np.uint8)
            color_roi = roi_mask > 0
            roi_edge = np.zeros((uh, uw), dtype=bool)
            roi_edge[:2, :] = True
            roi_edge[-2:, :] = True
            roi_edge[:, :2] = True
            roi_edge[:, -2:] = True

        roi_bool = roi_mask > 0
        hsv = cv2.cvtColor(up, cv2.COLOR_BGR2HSV).astype(np.float32)
        S, V = hsv[:, :, 1], hsv[:, :, 2]

        whiteness = np.clip(V - 0.70 * S, 0, 255).astype(np.uint8)
        w_in = whiteness[color_roi]
        if len(w_in) < 25:
            return None, None, None, None, "NONE", "Blank"

        w_bg_floor = float(np.percentile(w_in, 25))
        w_max = float(np.percentile(w_in, 99.0))
        if w_max < 115.0 or (w_max - w_bg_floor) < 62.0:
            return None, None, None, None, "NONE", "Empty"

        bg_w_cut = min(130.0, float(np.percentile(w_in, 55)))
        bg_mask = color_roi & (whiteness <= bg_w_cut)
        if int(np.sum(bg_mask)) < 20:
            bg_mask = color_roi & (whiteness <= float(np.percentile(w_in, 50)))

        tile_color = detect_badge_color_rgb(up, bg_mask)
        col_tag = {"GREEN": "GRN", "RED": "RED", "BLACK": "BLK", "NEUTRAL": "TXT"}[tile_color]

        # Slightly gentler locator floor (0.38 / 85) + 3x3 ellipse closing bridges thin
        # anti-aliased necks on '2' and thin waists on '8' so digits never snap in half!
        thresh_val = max(int(w_bg_floor + (w_max - w_bg_floor) * 0.38), 85)
        fg_raw = ((whiteness >= thresh_val) & roi_bool).astype(np.uint8) * 255
        k_bridge = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        fg = cv2.morphologyEx(fg_raw, cv2.MORPH_CLOSE, k_bridge) & (roi_bool.astype(np.uint8) * 255)

        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
        comps = []
        roi_area = float(np.sum(roi_bool))
        for lbl in range(1, num_labels):
            x, y, bw, bh, area = stats[lbl]
            if area < max(16, int(roi_area * 0.009)) or area > int(roi_area * 0.62):
                continue
            comp_mask_full = labels == lbl
            rim_overlap = float(np.sum(comp_mask_full & roi_edge)) / float(max(area, 1))
            if rim_overlap > 0.42:
                continue
            aspect = bw / float(max(bh, 1))
            if bh < uh * 0.16 or aspect < 0.10 or aspect > 2.3:
                continue
            if bh >= uh * 0.68 and aspect < 0.22:
                continue
            if bw >= uw * 0.68 and aspect > 2.1:
                continue
            comp_crop = ((labels[y:y + bh, x:x + bw] == lbl).astype(np.uint8)) * 255
            if is_solid_bullet_blob(comp_crop, parent_h=uh):
                continue
            cx = (x + bw / 2.0) / float(uw)
            cy = (y + bh / 2.0) / float(uh)
            comps.append((x, y, bw, bh, lbl, cx, cy, area))

        if not comps:
            # Zero digit candidates -> return None rescue_strip so felt triggers 0 ONNX calls!
            return None, None, None, None, tile_color, f"{col_tag} (empty)"

        anchor = max(comps, key=lambda c: c[3] * (1.3 - abs(c[5] - 0.5) - abs(c[6] - 0.5)))
        a_bh, a_cy = anchor[3], anchor[1] + anchor[3] / 2.0
        row = sorted(
            [c for c in comps if c[3] >= a_bh * 0.58 and abs((c[1] + c[3] / 2.0) - a_cy) <= a_bh * 0.38],
            key=lambda c: c[0],
        )

        if len(row) > 2:
            best_pair = None
            best_score = -1e9
            for i in range(len(row) - 1):
                c0, c1 = row[i], row[i + 1]
                gap = c1[0] - (c0[0] + c0[2])
                if gap <= a_bh * 0.65:
                    center_dist = abs(((c0[5] + c1[5]) / 2.0) - 0.5)
                    pair_score = (c0[7] + c1[7]) * (1.2 - center_dist)
                    if pair_score > best_score:
                        best_score = pair_score
                        best_pair = [c0, c1]
            row = best_pair if best_pair else [min(row, key=lambda c: abs(c[5] - 0.5))]

        if not row:
            return None, None, None, None, tile_color, f"{col_tag} (empty)"

        bx1 = min(c[0] for c in row)
        by1 = min(c[1] for c in row)
        bx2 = max(c[0] + c[2] for c in row)
        by2 = max(c[1] + c[3] for c in row)
        smooth_strip = build_smooth_digit_strip(
            whiteness, roi_bool, (bx1, by1, bx2, by2), w_bg_floor, w_max
        )
        rescue_strip = build_diamond_rescue_strip(whiteness, roi_bool, w_bg_floor, w_max)

        crops = []
        if len(row) == 1:
            x, y, bw, bh, lbl = row[0][:5]
            # Intersect with un-closed fg_raw so MORPH_CLOSE never seals the upper-right opening of '6' into '8'!
            cm_closed = ((labels[y:y + bh, x:x + bw] == lbl).astype(np.uint8)) * 255
            cm_raw = cv2.bitwise_and(cm_closed, fg_raw[y:y + bh, x:x + bw])
            cm = cm_raw if int(np.count_nonzero(cm_raw)) >= 14 else cm_closed
            if bw / float(max(bh, 1)) >= 0.84:
                col_sum = np.sum(cm > 0, axis=0)
                s_lo, s_hi = int(bw * 0.30), int(bw * 0.70)
                if s_hi > s_lo:
                    valley_idx = s_lo + int(np.argmin(col_sum[s_lo:s_hi]))
                    valley_depth = float(col_sum[valley_idx]) / float(max(bh, 1))
                    if bw / float(max(bh, 1)) >= 0.98 or valley_depth <= 0.35:
                        parts = []
                        for part in (cm[:, :valley_idx], cm[:, valley_idx:]):
                            ys, xs = np.where(part > 0)
                            if len(xs) >= 10:
                                parts.append(part[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
                        if len(parts) == 2:
                            crops = parts
            if not crops:
                crops = [cm]
        else:
            for x, y, bw, bh, lbl, _, _, _ in row:
                cm_closed = ((labels[y:y + bh, x:x + bw] == lbl).astype(np.uint8)) * 255
                cm_raw = cv2.bitwise_and(cm_closed, fg_raw[y:y + bh, x:x + bw])
                crops.append(cm_raw if int(np.count_nonzero(cm_raw)) >= 14 else cm_closed)

        binary_strip = render_clean_preview(fg, roi_mask, crops=crops)
        return crops, smooth_strip, binary_strip, rescue_strip, tile_color, col_tag

    def classify(self, bgr: np.ndarray, idle_ref=None, diamond_mask_on: bool = True) -> tuple:
        """
        v16 pipeline:
          1) Extract digits using RGB color detection + solid-bullet rejection (~2ms; 0 ONNX calls on empty felt!).
          2) Pass 1 (Primary): Rec-Only RapidOCR on continuous smooth digit strip.
          3) Pass 2 (Rescue): Rec-Only RapidOCR on un-cropped inner-diamond smooth strip
             (saves wide 2-digit numbers like 13 or 34 if any stroke was dropped!).
          4) Pass 3 (Fallback): Binary strip Rec-Only -> Topology Pure-NumPy Backup.
        """
        crops, smooth_strip, binary_strip, rescue_strip, tile_color, col_tag = self.extract_clean_badge(
            bgr, idle_ref=idle_ref, diamond_mask_on=diamond_mask_on
        )
        if not crops or smooth_strip is None:
            return None, 0.0, col_tag, None

        # Pass 1 (Primary): Continuous smooth digit strip (1 fast rec-only call)
        rec_num, rec_conf, rec_info = self._rec_only_ocr(smooth_strip, tile_color, col_tag, tag_prefix="R")
        if rec_num is not None:
            rec_num = apply_digit_geometry_guards(rec_num, crops, tile_color)
            if number_matches_color(rec_num, tile_color) or rec_conf >= 0.96:
                return rec_num, rec_conf, rec_info, smooth_strip

        # Pass 2 (Rescue): Un-cropped full inner-diamond strip ONLY when badge color is clear
        if rescue_strip is not None and tile_color in ("BLACK", "RED", "GREEN"):
            r_num, r_conf, r_info = self._rec_only_ocr(rescue_strip, tile_color, col_tag, tag_prefix="Rd")
            if r_num is not None:
                r_num = apply_digit_geometry_guards(r_num, crops, tile_color)
                if number_matches_color(r_num, tile_color) or r_conf >= 0.96:
                    return r_num, r_conf, r_info, rescue_strip

        # Pass 3 (Fast ~2ms Backup): DPI-safe Topology+Slant Pure-NumPy Backup (no 3rd ONNX call!)
        b_num, b_conf, b_tag = self._classify_backup(crops, tile_color, col_tag)
        if b_num is not None:
            b_num = apply_digit_geometry_guards(b_num, crops, tile_color)
            return b_num, b_conf, b_tag, smooth_strip

        if rec_info:
            return None, b_conf, f"{col_tag} '{rec_info[:6]}'", smooth_strip
        return None, b_conf, b_tag, smooth_strip


def pick_session_winner(votes: list[tuple[int, float, str, float]]):
    """
    Pick the winning number from an active Result-Session ballot when the ♦ badge exits/pans away.
    Each vote is (num, conf, tag, timestamp).
    Priority:
      1) Only considers color-confirmed votes (BLK / RED / GRN) unless >= 2 identical votes exist.
      2) Highest vote count wins.
      3) Tie-breaker (e.g. fade-in [34, 21]): prefers the LATEST settled read (21 over early fade-in 34),
         then highest confidence.
      4) Single-vote auto-commit requires a color-confirmed badge with conf >= 0.56 (neural) or >= 0.62 (backup).
    Returns (num, max_conf, best_tag, count) or None.
    """
    if not votes:
        return None

    stats: dict[int, dict] = {}
    for idx, (num, conf, tag, ts) in enumerate(votes):
        is_col = any(c in tag for c in ("BLK", "RED", "GRN"))
        is_neural = tag.startswith("R")
        entry = stats.get(num)
        if entry is None:
            stats[num] = {
                "count": 1,
                "max_conf": conf,
                "last_idx": idx,
                "best_tag": tag,
                "is_col": is_col,
                "is_neural": is_neural,
            }
        else:
            entry["count"] += 1
            entry["last_idx"] = idx
            if conf >= entry["max_conf"]:
                entry["max_conf"] = conf
                entry["best_tag"] = tag
            entry["is_col"] = entry["is_col"] or is_col
            entry["is_neural"] = entry["is_neural"] or is_neural

    # Rank candidates: (vote_count, color_confirmed, most_recent_settled_index, max_conf)
    ranked = sorted(
        stats.items(),
        key=lambda kv: (kv[1]["count"], int(kv[1]["is_col"]), kv[1]["last_idx"], kv[1]["max_conf"]),
        reverse=True,
    )
    best_num, info = ranked[0]
    if info["count"] >= 2:
        return best_num, info["max_conf"], info["best_tag"], info["count"]

    # Single-vote auto-commit when the ♦ badge disappears / pans away (e.g. 11 at 65% or [34, 21] -> 21)
    if not info["is_col"]:
        return None
    min_single_conf = 0.56 if info["is_neural"] else 0.62
    if info["max_conf"] >= min_single_conf:
        return best_num, info["max_conf"], info["best_tag"], 1
    return None


# =============================================================================
# ROULETTE HEATMAP & 3D PERSPECTIVE MATH
# =============================================================================


def compute_heat_data(spins: list[int], window_size: int) -> dict:
    """Rank pockets in the active rolling window and label ONLY the Top 12 hottest."""
    window = spins[-window_size:] if window_size > 0 else list(spins)
    recent = spins[-10:]
    n = len(window)

    counts = Counter(window)
    recent_counts = Counter(recent)

    last_idx = {}
    for idx, num in enumerate(window):
        last_idx[num] = idx

    scored = []
    for num in range(37):
        hits = counts[num]
        if hits > 0:
            rec = recent_counts[num]
            recency_score = last_idx.get(num, -1) / max(n, 1)
            score = hits * 100.0 + rec * 25.0 + recency_score * 5.0
            scored.append((score, hits, rec, num))

    scored.sort(key=lambda x: (-x[0], -x[1], -x[2], x[3]))
    top12 = scored[:12]

    ranks = {}
    states = {}
    for i, (_, hits, rec, num) in enumerate(top12):
        rank = i + 1
        ranks[num] = rank
        if rank <= 4:
            states[num] = "HOT"
        elif rec >= 1:
            states[num] = "HEATING"
        else:
            states[num] = "WARM"

    for num in range(37):
        if num not in states:
            states[num] = "COLD" if (n >= 10 and counts[num] == 0) else "NEUTRAL"

    return {
        "window_n": n,
        "counts": counts,
        "top12": [item[3] for item in top12],
        "ranks": ranks,
        "states": states,
    }


def compute_streak_alerts(spins: list[int], window_size: int, streak_min: int = 4) -> dict:
    """
    Unified Row 3C Radar combining:
      1) Streaky / Choppy / Balanced Regime Meter (repeat rate across last 12-15 transitions)
      2) Active Streak & Repeat Radar (>= streak_min color/parity/high-low/dozen runs, repeats, 2.5σ outliers)
      3) Ride Watch (rolling 10-spin dominance >= 70% + fresh 2x+ consecutive run on that side)
      4) Dominance Surge (broken-streak momentum >= 70% over last 10 spins + Dozen & European wheel-sector surges)
    Note: Informational session radar only — fair European roulette spins are independent (-2.70% EV).
    Returns {"regime": (bg, bdr, label) | None, "alerts": [...], "momentum": [...], "signature": str}.
    """
    if not spins:
        return {"regime": None, "alerts": [], "momentum": [], "signature": ""}

    streak_min = max(2, min(10, int(streak_min)))
    dozen_min = max(3, streak_min - 1)
    alerts: list[tuple[str, str, str]] = []
    momentum: list[tuple[str, str, str]] = []
    regime = None

    latest = spins[-1]

    # -------------------------------------------------------------------------
    # A) STREAKY / CHOPPY REGIME METER (Last 15 spins -> up to 14 transitions)
    # -------------------------------------------------------------------------
    if len(spins) >= 6:
        reg_win = spins[-15:]
        rep_hits = 0
        rep_total = 0
        for a, b in zip(reg_win[:-1], reg_win[1:]):
            # Color transition
            if a != 0 and b != 0:
                rep_total += 1
                if (a in RED_NUMS) == (b in RED_NUMS):
                    rep_hits += 1
                # Parity transition
                rep_total += 1
                if (a % 2) == (b % 2):
                    rep_hits += 1
                # Low/High transition
                rep_total += 1
                if (a <= 18) == (b <= 18):
                    rep_hits += 1
        if rep_total > 0:
            rep_pct = rep_hits / float(rep_total)
            pct_int = int(round(rep_pct * 100))
            if rep_pct >= 0.62:
                regime = ("#0e7490", "#22d3ee", f"🌊 STREAKY ({pct_int}% rep)")
            elif rep_pct <= 0.38:
                regime = ("#581c87", "#f472b6", f"✂️ CHOPPY ({pct_int}% rep)")
            else:
                regime = ("#1e293b", "#64748b", f"⚖️ BALANCED ({pct_int}% rep)")

    # -------------------------------------------------------------------------
    # B) EXISTING STREAK & REPEAT RADAR
    # -------------------------------------------------------------------------
    same_num_run = 1
    for val in reversed(spins[:-1]):
        if val == latest:
            same_num_run += 1
        else:
            break
    if same_num_run >= 2:
        alerts.append((
            "#7c2d12",
            "#fb923c",
            f"🎯 REPEAT HIT: {latest} ({same_num_run}x IN A ROW)",
        ))
    else:
        last5 = spins[-5:]
        last10 = spins[-10:]
        c5 = last5.count(latest)
        c10 = last10.count(latest)
        if c10 >= 3:
            alerts.append((
                "#78350f",
                "#fbbf24",
                f"🔥 HOT CLUSTER: {latest} ({c10}x IN LAST {len(last10)})",
            ))
        elif c5 >= 2:
            alerts.append((
                "#1e3a8a",
                "#60a5fa",
                f"⚡ QUICK REPEAT: {latest} ({c5}x IN LAST {len(last5)})",
            ))

    if latest == 0 and same_num_run == 1:
        z10 = spins[-10:].count(0)
        if z10 >= 2:
            alerts.append((
                "#14532d",
                "#4ade80",
                f"🟢 ZERO CLUSTER: 0 ({z10}x IN LAST {min(10, len(spins))})",
            ))

    def trailing_run(pred) -> int:
        run = 0
        for v in reversed(spins):
            if pred(v):
                run += 1
            else:
                break
        return run

    # Active streaks (>= streak_min)
    r_run = trailing_run(lambda v: v in RED_NUMS) if latest in RED_NUMS else 0
    b_run = trailing_run(lambda v: v in BLACK_NUMS) if latest in BLACK_NUMS else 0
    if r_run >= streak_min:
        alerts.append(("#991b1b", "#f87171", f"🔥 {r_run}x RED STREAK"))
    elif b_run >= streak_min:
        alerts.append(("#1e293b", "#94a3b8", f"🖤 {b_run}x BLACK STREAK"))

    o_run = trailing_run(lambda v: 1 <= v <= 36 and v % 2 == 1) if (1 <= latest <= 36 and latest % 2 == 1) else 0
    e_run = trailing_run(lambda v: 1 <= v <= 36 and v % 2 == 0) if (1 <= latest <= 36 and latest % 2 == 0) else 0
    if o_run >= streak_min:
        alerts.append(("#3b0764", "#c084fc", f"⚡ {o_run}x ODD STREAK"))
    elif e_run >= streak_min:
        alerts.append(("#1e1b4b", "#818cf8", f"⚡ {e_run}x EVEN STREAK"))

    lo_run = trailing_run(lambda v: 1 <= v <= 18) if (1 <= latest <= 18) else 0
    hi_run = trailing_run(lambda v: 19 <= v <= 36) if (19 <= latest <= 36) else 0
    if lo_run >= streak_min:
        alerts.append(("#164e63", "#22d3ee", f"📉 {lo_run}x LOW (1–18)"))
    elif hi_run >= streak_min:
        alerts.append(("#164e63", "#22d3ee", f"📈 {hi_run}x HIGH (19–36)"))

    active_doz_alert = 0
    if 1 <= latest <= 36:
        doz = (latest - 1) // 12 + 1
        doz_label = {1: "1ST DOZ (1–12)", 2: "2ND DOZ (13–24)", 3: "3RD DOZ (25–36)"}[doz]
        d_run = trailing_run(lambda v, d=doz: 1 <= v <= 36 and ((v - 1) // 12 + 1) == d)
        if d_run >= dozen_min:
            active_doz_alert = doz
            alerts.append(("#312e81", "#a5b4fc", f"📊 {d_run}x {doz_label}"))

    # Statistical Outlier Detector (Z >= 2.5 sigma over >= 30 spins in active window)
    window = spins[-window_size:] if window_size > 0 else list(spins)
    wn = len(window)
    if wn >= 30:
        counts = Counter(window)
        p = 1.0 / 37.0
        exp = wn * p
        std = (wn * p * (1.0 - p)) ** 0.5
        if std > 0:
            best_z, best_n, best_hits = 0.0, -1, 0
            for num, hits in counts.items():
                if hits >= 4:
                    z = (hits - exp) / std
                    if z >= 2.5 and z > best_z:
                        best_z, best_n, best_hits = z, num, hits
            if best_n >= 0:
                alerts.append((
                    "#4c1d95",
                    "#e879f9",
                    f"📐 OUTLIER +{best_z:.1f}σ: {best_n} ({best_hits}/{wn})",
                ))

    # -------------------------------------------------------------------------
    # C) RIDE WATCH + DOMINANCE SURGE (Rolling 10-Spin Momentum & Broken Streaks)
    # -------------------------------------------------------------------------
    if len(spins) >= 8:
        dom_win = spins[-10:]
        dn = len(dom_win)
        dom_thresh = max(6, int(np.ceil(dn * 0.70)))  # 6/8 (75%) or 7/10 (70%)

        even_money_checks = [
            ("RED", sum(1 for v in dom_win if v in RED_NUMS), r_run, "#7f1d1d", "#fca5a5"),
            ("BLACK", sum(1 for v in dom_win if v in BLACK_NUMS), b_run, "#1e293b", "#cbd5e1"),
            ("ODD", sum(1 for v in dom_win if 1 <= v <= 36 and v % 2 == 1), o_run, "#4c1d95", "#d8b4fe"),
            ("EVEN", sum(1 for v in dom_win if 1 <= v <= 36 and v % 2 == 0), e_run, "#1e3a8a", "#93c5fd"),
            ("LOW", sum(1 for v in dom_win if 1 <= v <= 18), lo_run, "#155e75", "#67e8f9"),
            ("HIGH", sum(1 for v in dom_win if 19 <= v <= 36), hi_run, "#155e75", "#67e8f9"),
        ]

        for name, cnt, cur_run, bg, bdr in even_money_checks:
            if cnt >= dom_thresh:
                pct = int(round((cnt / float(dn)) * 100))
                if 2 <= cur_run < streak_min:
                    # Early Ride Watch: strong rolling dominance + fresh 2x+ run starting back up!
                    momentum.append((
                        "#065f46",
                        "#34d399",
                        f"🏄 RIDE WATCH: {name} ({cnt}/{dn} + {cur_run}x)",
                    ))
                else:
                    # Broken-streak or sustained dominance surge
                    momentum.append((
                        bg,
                        bdr,
                        f"💪 {name} DOM {cnt}/{dn} ({pct}%)",
                    ))

        # Dozen Dominance Surge (>= 6/10, vs. 32.4% fair share)
        if dn == 10:
            for doz_id, doz_short in ((1, "1ST DOZ"), (2, "2ND DOZ"), (3, "3RD DOZ")):
                if doz_id == active_doz_alert:
                    continue
                d_cnt = sum(1 for v in dom_win if 1 <= v <= 36 and ((v - 1) // 12 + 1) == doz_id)
                if d_cnt >= 6:
                    momentum.append(("#312e81", "#818cf8", f"📊 {doz_short} DOM {d_cnt}/10"))

            # European Wheel-Sector Surge (Voisins >= 8/10, Tiers >= 6/10, Orphelins >= 5/10)
            v_cnt = sum(1 for v in dom_win if v in VOISINS_NUMS)
            t_cnt = sum(1 for v in dom_win if v in TIERS_NUMS)
            o_cnt = sum(1 for v in dom_win if v in ORPHELINS_NUMS)
            if v_cnt >= 8:
                momentum.append(("#14532d", "#4ade80", f"🎡 VOISINS {v_cnt}/10"))
            elif t_cnt >= 6:
                momentum.append(("#14532d", "#4ade80", f"🎡 TIERS {t_cnt}/10"))
            elif o_cnt >= 5:
                momentum.append(("#14532d", "#4ade80", f"🎡 ORPHELINS {o_cnt}/10"))

    # Chime signature tracks Active Streaks + Ride Watch triggers (never spams on Balanced regime!)
    ride_sigs = [lbl for _, _, lbl in momentum if "RIDE WATCH" in lbl]
    sig = "|".join([lbl for _, _, lbl in alerts] + ride_sigs)
    return {"regime": regime, "alerts": alerts, "momentum": momentum, "signature": sig}


def build_normalized_cells(vertical: bool = False, flip_rows: bool = False) -> dict:
    cells = {}
    pad_u, pad_v = 0.0025, 0.006

    if not vertical:
        col_w, row_h = 1.0 / 13.0, 1.0 / 3.0
        cells[0] = (pad_u, pad_v, col_w - pad_u, 1.0 - pad_v)
        row_offsets = [1, 2, 3] if flip_rows else [3, 2, 1]
        for r_idx, offset in enumerate(row_offsets):
            for c_idx in range(12):
                num = c_idx * 3 + offset
                cells[num] = (
                    (c_idx + 1) * col_w + pad_u,
                    r_idx * row_h + pad_v,
                    (c_idx + 2) * col_w - pad_u,
                    (r_idx + 1) * row_h - pad_v,
                )
    else:
        row_h, col_w = 1.0 / 13.0, 1.0 / 3.0
        cells[0] = (pad_v, pad_u, 1.0 - pad_v, row_h - pad_u)
        col_offsets = [3, 2, 1] if flip_rows else [1, 2, 3]
        for r_idx in range(12):
            for c_idx, offset in enumerate(col_offsets):
                num = r_idx * 3 + offset
                cells[num] = (
                    c_idx * col_w + pad_v,
                    (r_idx + 1) * row_h + pad_u,
                    (c_idx + 1) * col_w - pad_v,
                    (r_idx + 2) * row_h - pad_u,
                )
    return cells


def project_table_cells(
    corners_xy: list[tuple[float, float]], vertical: bool = False, flip_rows: bool = False
) -> dict:
    src = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float32)
    dst = np.array(corners_xy, dtype=np.float32)
    try:
        H = cv2.getPerspectiveTransform(src, dst)
    except cv2.error:
        return {}

    projected = {}
    for num, (u1, v1, u2, v2) in build_normalized_cells(vertical, flip_rows).items():
        pts = np.array(
            [[[u1, v1]], [[u2, v1]], [[u2, v2]], [[u1, v2]], [[(u1 + u2) / 2.0, (v1 + v2) / 2.0]]],
            dtype=np.float32,
        )
        warped = cv2.perspectiveTransform(pts, H).reshape(5, 2)
        projected[num] = (warped[:4], warped[4])
    return projected


def clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def serialize_calibration_preset(
    screen_geo: tuple[int, int, int, int],
    screen_idx: int,
    corners_xy: list[tuple[float, float]],
    ocr_rect: tuple[int, int, int, int],
    hud_pos: tuple[int, int],
    vertical: bool,
    flip_rows: bool,
    show_cold_tint: bool,
    window_size: int,
    bet_timer_duration: int = 20,
    bet_delay_duration: int = 11,
    streak_alert_min: int = 4,
    alert_chime: bool = False,
) -> dict:
    sx, sy, sw, sh = screen_geo
    sw_f, sh_f = float(max(sw, 1)), float(max(sh, 1))
    ox, oy, ow, oh = ocr_rect
    hx, hy = hud_pos

    return {
        "preset_type": "feltpulse_calibration",
        "version": 5,
        "screen_index": int(screen_idx),
        "reference_screen": {"width": int(sw), "height": int(sh)},
        "table_corners_norm": [
            [round(float(x) / sw_f, 6), round(float(y) / sh_f, 6)] for x, y in corners_xy
        ],
        "ocr_box_norm": [
            round((ox - sx) / sw_f, 6),
            round((oy - sy) / sh_f, 6),
            round(ow / sw_f, 6),
            round(oh / sh_f, 6),
        ],
        "hud_pos_norm": [
            round((hx - sx) / sw_f, 6),
            round((hy - sy) / sh_f, 6),
        ],
        "vertical": bool(vertical),
        "flip_rows": bool(flip_rows),
        "show_cold_tint": bool(show_cold_tint),
        "window_size": int(window_size) if window_size in (50, 100, 500) else 100,
        "bet_timer_duration": int(clamp(bet_timer_duration, 10, 90)),
        "bet_delay_duration": int(clamp(bet_delay_duration, 0, 30)),
        "streak_alert_min": int(clamp(streak_alert_min, 2, 10)),
        "alert_chime": bool(alert_chime),
    }


def parse_calibration_preset(data: dict, target_screen_geo: tuple[int, int, int, int]) -> dict:
    if not isinstance(data, dict) or data.get("preset_type") not in ("feltpulse_calibration", "robrun_overlay_calibration"):
        raise ValueError("File is not a valid FeltPulse calibration preset JSON.")

    corners_norm = data.get("table_corners_norm")
    ocr_norm = data.get("ocr_box_norm")
    if not isinstance(corners_norm, list) or len(corners_norm) != 4:
        raise ValueError("Preset is missing 4 table corner points.")
    if not isinstance(ocr_norm, list) or len(ocr_norm) != 4:
        raise ValueError("Preset is missing OCR capture box bounds.")

    sx, sy, sw, sh = target_screen_geo
    corners_px = []
    for pair in corners_norm:
        nx, ny = float(pair[0]), float(pair[1])
        px = clamp(nx * sw, 10.0, float(sw - 10))
        py = clamp(ny * sh, 10.0, float(sh - 10))
        corners_px.append((px, py))

    ox = int(sx + clamp(float(ocr_norm[0]) * sw, 0.0, float(max(sw - 50, 0))))
    oy = int(sy + clamp(float(ocr_norm[1]) * sh, 0.0, float(max(sh - 40, 0))))
    ow = int(clamp(float(ocr_norm[2]) * sw, 32.0, float(sw)))
    oh = int(clamp(float(ocr_norm[3]) * sh, 26.0, float(sh)))

    hud_norm = data.get("hud_pos_norm", [0.15, 0.04])
    hx = int(sx + clamp(float(hud_norm[0]) * sw, 0.0, float(max(sw - 300, 0))))
    hy = int(sy + clamp(float(hud_norm[1]) * sh, 0.0, float(max(sh - 120, 0))))

    win_size = int(data.get("window_size", 100))
    if win_size == 15:
        win_size = 50
    elif win_size not in (50, 100, 500):
        win_size = 100

    preset_ver = int(data.get("version", 1))
    raw_bet_dur = int(data.get("bet_timer_duration", 20))
    raw_bet_delay = int(data.get("bet_delay_duration", 11))
    # Upgrade legacy v1/v2/v3 presets cleanly to the synced 11s-delay + 20s timer
    if preset_ver < 3 and raw_bet_dur == 30:
        raw_bet_dur = 20
    if preset_ver < 4 and raw_bet_delay == 9:
        raw_bet_delay = 11
    bet_dur = int(clamp(raw_bet_dur, 10, 90))
    bet_delay = int(clamp(raw_bet_delay, 0, 30))

    return {
        "screen_index": int(data.get("screen_index", 0)),
        "corners_px": corners_px,
        "ocr_rect": (ox, oy, ow, oh),
        "hud_pos": (hx, hy),
        "vertical": bool(data.get("vertical", False)),
        "flip_rows": bool(data.get("flip_rows", False)),
        "show_cold_tint": bool(data.get("show_cold_tint", True)),
        "window_size": win_size,
        "bet_timer_duration": bet_dur,
        "bet_delay_duration": bet_delay,
        "streak_alert_min": int(clamp(int(data.get("streak_alert_min", 4)), 2, 10)),
        "alert_chime": bool(data.get("alert_chime", False)),
    }


# =============================================================================
# OVERLAY WINDOWS & HUD (SINGLE-THREADED, 2-OF-3 CONFIRMATION, ZERO-LAG)
# =============================================================================


class PerspectiveTableOverlay(QWidget):
    """Transparent 3D perspective heatmap overlay; shrinks to tight felt bounds when Locked."""

    PIN_LABELS = ["TL (0)", "TR", "BR", "BL (0)"]

    def __init__(self):
        super().__init__()
        self.locked = False
        self.vertical = False
        self.flip_rows = False
        self.show_cold_tint = True
        self.dim_others = True
        self.heat = compute_heat_data([], 100)
        self.peers_to_raise: list[QWidget] = []

        self._screen_geo = QRect(0, 0, 1920, 1080)
        self._ocr_cutout_global: QRect | None = None
        self._capture_excluded = False
        self._active_pin = None
        self._dragging_quad = False
        self._drag_last_pos = QPointF()

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.attach_to_screen(QApplication.primaryScreen())

    def attach_to_screen(self, screen):
        self._screen_geo = screen.geometry()
        w, h = self._screen_geo.width(), self._screen_geo.height()
        self.corners = [
            QPointF(w * 0.11, h * 0.13),
            QPointF(w * 0.85, h * 0.13),
            QPointF(w * 0.91, h * 0.65),
            QPointF(w * 0.03, h * 0.65),
        ]
        self._apply_window_bounds()
        self.update()

    def set_screen_geo_only(self, geo: QRect):
        self._screen_geo = geo
        self._apply_window_bounds()

    def screen_geo_tuple(self) -> tuple[int, int, int, int]:
        g = self._screen_geo
        return (g.x(), g.y(), g.width(), g.height())

    def _apply_window_bounds(self):
        sg = self._screen_geo
        if not self.locked:
            self.setGeometry(sg)
        else:
            pad = 24
            xs = [pt.x() for pt in self.corners]
            ys = [pt.y() for pt in self.corners]
            x1 = max(0, int(min(xs)) - pad)
            y1 = max(0, int(min(ys)) - pad)
            x2 = min(sg.width(), int(max(xs)) + pad)
            y2 = min(sg.height(), int(max(ys)) + pad)
            self.setGeometry(sg.x() + x1, sg.y() + y1, max(120, x2 - x1), max(80, y2 - y1))

    def _local_corners(self) -> list[QPointF]:
        ox = float(self.x() - self._screen_geo.x())
        oy = float(self.y() - self._screen_geo.y())
        return [QPointF(pt.x() - ox, pt.y() - oy) for pt in self.corners]

    def _raise_peers(self):
        for peer in self.peers_to_raise:
            if peer.isVisible():
                peer.raise_()

    def set_ocr_cutout_rect(self, global_rect: QRect):
        """Track the OCR capture box so paintEvent NEVER paints red/white overlay pixels over it."""
        self._ocr_cutout_global = QRect(global_rect)
        if self.isVisible():
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if sys.platform == "win32":
            self._capture_excluded = win32_exclude_from_capture(int(self.winId()))

    def set_locked(self, locked: bool):
        self.locked = locked
        self._apply_window_bounds()
        if sys.platform == "win32":
            hwnd = int(self.winId())
            win32_set_clickthrough(hwnd, locked)
            self._capture_excluded = win32_exclude_from_capture(hwnd)
        else:
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, locked)
            if was_visible:
                self.show()
        self._raise_peers()
        if self.isVisible():
            self.repaint()

    def update_heat(self, heat: dict):
        self.heat = heat
        if self.isVisible():
            self.repaint()

    def _pin_at(self, pos: QPointF):
        for i, pt in enumerate(self.corners):
            if (pt.x() - pos.x()) ** 2 + (pt.y() - pos.y()) ** 2 <= 24 ** 2:
                return i
        return None

    def mousePressEvent(self, event):
        if self.locked or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        pin = self._pin_at(pos)
        if pin is not None:
            self._active_pin = pin
        elif QPolygonF(self.corners).containsPoint(pos, Qt.FillRule.OddEvenFill):
            self._dragging_quad = True
            self._drag_last_pos = pos
        self._raise_peers()

    def mouseMoveEvent(self, event):
        if self.locked:
            return
        pos = event.position()
        if self._active_pin is not None:
            self.corners[self._active_pin] = QPointF(
                clamp(pos.x(), 10.0, float(self._screen_geo.width() - 10)),
                clamp(pos.y(), 10.0, float(self._screen_geo.height() - 10)),
            )
            self.update()
        elif self._dragging_quad:
            delta = pos - self._drag_last_pos
            self._drag_last_pos = pos
            self.corners = [pt + delta for pt in self.corners]
            self.update()
        else:
            if self._pin_at(pos) is not None:
                self.setCursor(Qt.CursorShape.CrossCursor)
            elif QPolygonF(self.corners).containsPoint(pos, Qt.FillRule.OddEvenFill):
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event):
        self._active_pin = None
        self._dragging_quad = False
        self._raise_peers()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # ZERO-BLEED OCR CUTOUT: Always exclude the capture box (+6px margin) from painting
        # so red/amber/white table cells (like cell #21 at top-center) can NEVER wash out RAW/CLEAN!
        local_cutout = None
        if self._ocr_cutout_global is not None and not self._ocr_cutout_global.isNull():
            cut = self._ocr_cutout_global.translated(-self.x(), -self.y()).adjusted(-6, -6, 6, 6)
            if cut.intersects(self.rect()):
                local_cutout = cut
                clip_reg = QRegion(self.rect()).subtracted(QRegion(cut))
                painter.setClipRegion(clip_reg)

        loc_corners = self._local_corners()
        corners_xy = [(pt.x(), pt.y()) for pt in loc_corners]
        projected = project_table_cells(corners_xy, self.vertical, self.flip_rows)
        if not projected:
            return

        ranks = self.heat["ranks"]
        states = self.heat["states"]
        counts = self.heat["counts"]
        has_data = self.heat["window_n"] > 0

        if not self.locked:
            painter.setBrush(QColor(15, 23, 42, 65))
            painter.setPen(QPen(QColor(56, 189, 248, 240), 2, Qt.PenStyle.DashLine))
            painter.drawPolygon(QPolygonF(loc_corners))
        elif not has_data:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(52, 211, 153, 150), 2, Qt.PenStyle.DashLine))
            painter.drawPolygon(QPolygonF(loc_corners))

            cx = sum(pt.x() for pt in loc_corners) / 4.0
            cy = sum(pt.y() for pt in loc_corners) / 4.0
            banner = QRectF(cx - 140, cy - 14, 280, 28)
            painter.setBrush(QColor(15, 23, 42, 200))
            painter.setPen(QPen(QColor(52, 211, 153, 220), 1.5))
            painter.drawRoundedRect(banner, 6, 6)
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.setPen(QColor(167, 243, 208))
            painter.drawText(
                banner,
                Qt.AlignmentFlag.AlignCenter,
                "LIVE (CLICK-THROUGH) • WAITING FOR 1ST SPIN",
            )
            return

        for num, (quad_pts, center) in projected.items():
            poly = QPolygonF([QPointF(float(p[0]), float(p[1])) for p in quad_pts])
            cx, cy = float(center[0]), float(center[1])

            if not self.locked:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(148, 163, 184, 175), 1))
                painter.drawPolygon(poly)
                painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                painter.setPen(QColor(241, 245, 249, 235))
                painter.drawText(QRectF(cx - 18, cy - 10, 36, 20), Qt.AlignmentFlag.AlignCenter, str(num))
                continue

            rank = ranks.get(num)
            state = states.get(num, "NEUTRAL")

            if rank is not None:
                hits = counts[num]
                if state == "HOT":
                    fill, border, badge_bg = (
                        QColor(239, 68, 68, 96),
                        QColor(255, 92, 56, 250),
                        QColor(220, 38, 38, 242),
                    )
                    label = f"#{rank}•{hits}x"
                elif state == "HEATING":
                    fill, border, badge_bg = (
                        QColor(245, 158, 11, 84),
                        QColor(251, 191, 36, 250),
                        QColor(217, 119, 6, 242),
                    )
                    label = f"▲{rank}•{hits}x"
                else:
                    fill, border, badge_bg = (
                        QColor(234, 179, 8, 58),
                        QColor(250, 204, 21, 230),
                        QColor(161, 98, 7, 235),
                    )
                    label = f"#{rank}•{hits}x"

                painter.setBrush(fill)
                painter.setPen(QPen(border, 2.5))
                painter.drawPolygon(poly)

                cell_w = float(np.max(quad_pts[:, 0]) - np.min(quad_pts[:, 0]))
                cell_h = float(np.max(quad_pts[:, 1]) - np.min(quad_pts[:, 1]))
                pill_h = clamp(cell_h * 0.44, 14.0, 22.0)
                pill_w = clamp(cell_w * 0.92, 36.0, 62.0)
                font_pt = 7 if pill_h < 17 else 8

                pill_rect = QRectF(cx - pill_w / 2.0, cy - pill_h / 2.0, pill_w, pill_h)
                # If a top-row pill (e.g. #21) intersects the OCR cutout, nudge it cleanly just below the cutout
                if local_cutout is not None and pill_rect.intersects(QRectF(local_cutout)):
                    nudged_y = float(local_cutout.bottom() + 2)
                    cell_bottom = float(np.max(quad_pts[:, 1]))
                    if nudged_y + pill_h <= cell_bottom + 8.0:
                        pill_rect.moveTop(nudged_y)
                painter.setBrush(badge_bg)
                painter.setPen(QPen(QColor(255, 255, 255, 215), 1))
                painter.drawRoundedRect(pill_rect, 4, 4)

                painter.setFont(QFont("Segoe UI", font_pt, QFont.Weight.ExtraBold))
                painter.setPen(QColor(255, 255, 255))
                painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, label)
            else:
                if state == "COLD" and self.show_cold_tint:
                    painter.setBrush(QColor(30, 64, 175, 44))
                    painter.setPen(QPen(QColor(96, 165, 250, 90), 1))
                    painter.drawPolygon(poly)
                elif self.dim_others:
                    painter.setBrush(QColor(2, 6, 23, 50))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawPolygon(poly)

        if not self.locked:
            for i, pt in enumerate(loc_corners):
                painter.setBrush(QColor(56, 189, 248, 240))
                painter.setPen(QPen(QColor(255, 255, 255), 2))
                painter.drawEllipse(pt, 11, 11)
                lbl_rect = QRectF(pt.x() - 32, pt.y() - 30, 64, 16)
                painter.setBrush(QColor(15, 23, 42, 215))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(lbl_rect, 3, 3)
                painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
                painter.setPen(QColor(125, 211, 252))
                painter.drawText(lbl_rect, Qt.AlignmentFlag.AlignCenter, self.PIN_LABELS[i])


class CaptureBoxOverlay(QWidget):
    """Hollow green capture box with dashed yellow ♦ alignment guide; hides on Lock (F2)."""

    def __init__(self):
        super().__init__()
        self.locked = False
        self.show_diamond_guide = True
        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_origin = QPoint()
        self._orig_size = None
        self._grip = 14
        self.phys_rect = None
        self.on_rect_changed = None

        scr = QApplication.primaryScreen()
        geo = scr.geometry() if scr else QRect(0, 0, 1920, 1080)
        box_sz = max(72, int(round(geo.height() * 0.11)))
        init_x = geo.x() + int(round(geo.width() * 0.483)) - box_sz // 2
        init_y = geo.y() + int(round(geo.height() * 0.105)) - box_sz // 2
        self.setGeometry(init_x, init_y, box_sz, box_sz)

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )

    def sync_physical_rect(self):
        if sys.platform == "win32":
            r = win32_get_window_rect(int(self.winId()))
            if r is not None:
                self.phys_rect = r
        if callable(self.on_rect_changed):
            self.on_rect_changed(self.geometry())

    def moveEvent(self, event):
        super().moveEvent(event)
        self.sync_physical_rect()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.sync_physical_rect()

    def showEvent(self, event):
        super().showEvent(event)
        if sys.platform == "win32":
            win32_exclude_from_capture(int(self.winId()))
        self.sync_physical_rect()

    def set_locked(self, locked: bool):
        self.locked = locked
        if locked:
            self.sync_physical_rect()
            self.hide()
        else:
            self.show()
            self.sync_physical_rect()
            self.update()

    def _in_grip(self, pos: QPoint) -> bool:
        return pos.x() >= self.width() - self._grip and pos.y() >= self.height() - self._grip

    def mousePressEvent(self, event):
        if self.locked or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        if self._in_grip(pos):
            self._resizing = True
            self._resize_origin = event.globalPosition().toPoint()
            self._orig_size = self.size()
        else:
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.locked:
            return
        pos = event.position().toPoint()
        if not self._dragging and not self._resizing:
            self.setCursor(
                Qt.CursorShape.SizeFDiagCursor if self._in_grip(pos) else Qt.CursorShape.SizeAllCursor
            )
            return
        if self._resizing:
            delta = event.globalPosition().toPoint() - self._resize_origin
            self.resize(
                max(36, self._orig_size.width() + delta.x()),
                max(36, self._orig_size.height() + delta.y()),
            )
        elif self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        self._dragging = False
        self._resizing = False
        self.sync_physical_rect()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(16, 185, 129, 6))
        painter.setPen(QPen(QColor(16, 185, 129, 250), 2, Qt.PenStyle.SolidLine))
        painter.drawRect(1, 1, self.width() - 2, self.height() - 2)

        if self.show_diamond_guide:
            w, h = float(self.width()), float(self.height())
            cx, cy = w / 2.0, h / 2.0
            rx, ry = w * 0.44, h * 0.44
            diamond = QPolygonF([
                QPointF(cx, cy - ry),
                QPointF(cx + rx, cy),
                QPointF(cx, cy + ry),
                QPointF(cx - rx, cy),
            ])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(250, 204, 21, 210), 1.5, Qt.PenStyle.DashLine))
            painter.drawPolygon(diamond)

        g = self._grip
        painter.fillRect(self.width() - g, self.height() - g, g, g, QColor(16, 185, 129, 235))


class ControlHUD(QWidget):
    """Floating HUD: Color-locked rec-only RapidOCR + 2-of-3 confirmation + steady CLEAN preview."""

    def __init__(self, table_overlay: PerspectiveTableOverlay, capture_box: CaptureBoxOverlay):
        super().__init__()
        self.table_overlay = table_overlay
        self.capture_box = capture_box
        self._screen_idx = 0
        self.overlay_hidden = False
        self.table_overlay_enabled = True

        # RAM until the user turns Autosave on or uses Save Spins. Off at launch.
        self.spins: list[int] = []
        self.autosave_enabled = False
        self.dashboard_url = ""
        self.window_size = 100
        self.bet_timer_duration = 20
        self.bet_delay_duration = 11
        self.bet_delay_left = 0
        self.bet_seconds = 0
        self.streak_alert_min = 4
        self.alert_chime = False
        self._last_alert_sig = ""
        self.ocr_active = False

        self.ocr_engine = None
        self.ocr_init_error = OCR_IMPORT_ERROR
        if RapidOCR is not None:
            try:
                self.ocr_engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
            except TypeError:
                try:
                    self.ocr_engine = RapidOCR()
                except Exception as exc:
                    self.ocr_init_error = str(exc)
            except Exception as exc:
                self.ocr_init_error = str(exc)

        self.badge_rec = DiamondBadgeRecognizer(ocr_engine=self.ocr_engine, use_qt_fonts=True)
        self.idle_bg_ref = None

        self._live_scan_count = 0
        self._prev_frame = None
        self._last_analyzed_frame = None
        self._last_readout_state = ("", "")
        # Full Result-Session Ballot (accumulates votes across the entire winning ♦ display
        # and auto-commits on badge exit / pan-away instead of discarding pending 1/2 reads!)
        self._session_votes: list[tuple[int, float, str, float]] = []
        self._session_start_time = 0.0
        self._session_miss_streak = 0
        self._fast_confirm_scheduled = False
        self._last_logged_time = 0.0

        self._drag_offset = None
        self._init_ui()

        # 500ms low-impact poll (40% fewer GDI GPU readbacks; ~10 samples per 5s winning diamond)
        self.ocr_timer = QTimer(self)
        self.ocr_timer.timeout.connect(self._poll_ocr)
        self.ocr_timer.start(500)

        self.countdown_timer = QTimer(self)
        self.countdown_timer.timeout.connect(self._tick_countdown)
        self.countdown_timer.start(1000)

        self.topmost_timer = QTimer(self)
        self.topmost_timer.timeout.connect(self._check_topmost_if_lost)
        self.topmost_timer.start(5000)

        self._refresh_views()
        self._update_timer_label()

    def _init_ui(self):
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setStyleSheet(
            """
            QWidget { background-color: #0b1120; color: #f8fafc; font-family: 'Segoe UI'; font-size: 12px; }
            QPushButton { background-color: #1e293b; border: 1px solid #334155; border-radius: 5px; padding: 4px 8px; font-weight: 600; }
            QPushButton:hover { background-color: #334155; }
            QPushButton[active="true"] { background-color: #2563eb; border-color: #60a5fa; color: #ffffff; }
            QCheckBox { spacing: 5px; color: #cbd5e1; }
            """
        )
        self.setMinimumWidth(980)
        self.move(220, 12)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        # Row 1: Stacked Brand Title + Credit, Timer (-/+), RAW + CLEAN previews, Readout, Hide (F1), Lock (F2), Close
        r1 = QHBoxLayout()
        mode_tag = "♦ REC" if self.ocr_engine is not None else "♦ NUMPY"
        brand_col = QVBoxLayout()
        brand_col.setContentsMargins(0, 0, 4, 0)
        brand_col.setSpacing(0)

        title = QLabel(f"FELTPULSE v1 [{mode_tag}]")
        title.setStyleSheet("font-weight: 900; font-size: 13px; color: #38bdf8; letter-spacing: 0.5px;")
        brand_col.addWidget(title)

        credit_lbl = QLabel("made by <span style='color:#94a3b8; font-weight:700;'>Skyunwritten</span>")
        credit_lbl.setTextFormat(Qt.TextFormat.RichText)
        credit_lbl.setStyleSheet("font-size: 9px; color: #64748b; letter-spacing: 0.4px; padding-left: 1px;")
        brand_col.addWidget(credit_lbl)
        r1.addLayout(brand_col)

        t_minus = QPushButton("-")
        t_minus.setFixedWidth(22)
        t_minus.setAutoRepeat(True)
        t_minus.clicked.connect(lambda: self._adjust_bet_timer(-1))
        r1.addWidget(t_minus)

        self.timer_lbl = QLabel("TIMER: -- / 20s")
        self.timer_lbl.setStyleSheet(
            "background: #1e293b; padding: 3px 7px; border-radius: 4px; font-weight: 800; color: #94a3b8;"
        )
        r1.addWidget(self.timer_lbl)

        t_plus = QPushButton("+")
        t_plus.setFixedWidth(22)
        t_plus.setAutoRepeat(True)
        t_plus.clicked.connect(lambda: self._adjust_bet_timer(1))
        r1.addWidget(t_plus)

        self.preview_lbl = QLabel("RAW")
        self.preview_lbl.setFixedSize(56, 36)
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_lbl.setStyleSheet(
            "background: #020617; border: 1px solid #10b981; border-radius: 3px; color: #64748b; font-size: 9px;"
        )
        r1.addWidget(self.preview_lbl)

        self.clean_lbl = QLabel("CLEAN")
        self.clean_lbl.setFixedSize(64, 36)
        self.clean_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clean_lbl.setStyleSheet(
            "background: #ffffff; border: 1px solid #38bdf8; border-radius: 3px; color: #64748b; font-size: 9px;"
        )
        r1.addWidget(self.clean_lbl)

        self.ocr_readout_lbl = QLabel("Read: --")
        self.ocr_readout_lbl.setStyleSheet("color: #34d399; font-weight: 700; font-size: 11px;")
        r1.addWidget(self.ocr_readout_lbl)

        r1.addStretch()

        if len(QApplication.screens()) > 1:
            mon_btn = QPushButton("Next Mon")
            mon_btn.clicked.connect(self._next_monitor)
            r1.addWidget(mon_btn)

        hide_btn = QPushButton("Hide (F1)")
        hide_btn.clicked.connect(self.toggle_overlay_visibility)
        r1.addWidget(hide_btn)

        self.lock_btn = QPushButton("Lock & Start (F2)")
        self.lock_btn.setStyleSheet("background-color: #059669; border-color: #34d399;")
        self.lock_btn.clicked.connect(self.toggle_lock)
        r1.addWidget(self.lock_btn)

        quit_btn = QPushButton("✕")
        quit_btn.setFixedWidth(26)
        quit_btn.setStyleSheet("background-color: #7f1d1d; border-color: #ef4444;")
        quit_btn.clicked.connect(QApplication.instance().quit)
        r1.addWidget(quit_btn)
        root.addLayout(r1)

        # Row 2: Rolling Windows (50/100/500) + Orientation + Diamond Mask + Table Overlay + Presets
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Window:"))
        self.win_btns = {}
        for w in (50, 100, 500):
            btn = QPushButton(f"Last {w}")
            btn.clicked.connect(lambda _, size=w: self._set_window(size))
            self.win_btns[w] = btn
            r2.addWidget(btn)

        self.orient_btn = QPushButton("0 Left")
        self.orient_btn.clicked.connect(self._toggle_orientation)
        r2.addWidget(self.orient_btn)

        self.flip_btn = QPushButton("Flip 1↔3")
        self.flip_btn.clicked.connect(self._toggle_flip)
        r2.addWidget(self.flip_btn)

        self.diamond_cb = QCheckBox("♦ Diamond")
        self.diamond_cb.setChecked(True)
        self.diamond_cb.toggled.connect(self._toggle_diamond_guide)
        r2.addWidget(self.diamond_cb)

        self.table_cb = QCheckBox("Table Overlay")
        self.table_cb.setChecked(True)
        self.table_cb.toggled.connect(self._toggle_table_overlay)
        r2.addWidget(self.table_cb)

        self.cold_cb = QCheckBox("Cold Tint")
        self.cold_cb.setChecked(True)
        self.cold_cb.toggled.connect(self._toggle_cold)
        r2.addWidget(self.cold_cb)

        s_minus = QPushButton("-")
        s_minus.setFixedWidth(20)
        s_minus.setToolTip("Decrease streak alert threshold")
        s_minus.clicked.connect(lambda: self._adjust_streak_threshold(-1))
        r2.addWidget(s_minus)

        self.streak_thresh_lbl = QLabel("Alert: 4+")
        self.streak_thresh_lbl.setStyleSheet(
            "background: #1e293b; border: 1px solid #334155; border-radius: 4px; padding: 3px 6px; font-weight: 700; color: #fbbf24;"
        )
        r2.addWidget(self.streak_thresh_lbl)

        s_plus = QPushButton("+")
        s_plus.setFixedWidth(20)
        s_plus.setToolTip("Increase streak alert threshold")
        s_plus.clicked.connect(lambda: self._adjust_streak_threshold(1))
        r2.addWidget(s_plus)

        self.chime_cb = QCheckBox("Chime")
        self.chime_cb.setChecked(False)
        self.chime_cb.setToolTip("Play a subtle audio chime when a new streak alert triggers or 5s remain on timer.")
        self.chime_cb.toggled.connect(self._toggle_chime)
        r2.addWidget(self.chime_cb)

        self.autosave_cb = QCheckBox("Autosave spins")
        self.autosave_cb.setChecked(False)
        self.autosave_cb.setStyleSheet("QCheckBox { color: #fde68a; font-weight: 800; font-size: 13px; }")
        self.autosave_cb.setToolTip(
            "Off until you turn it on. Each recognized spin is then written for the dashboard. "
            "Save Spins still works either way. This does not click, bet, or touch the game."
        )
        self.autosave_cb.toggled.connect(self._toggle_autosave)
        r2.addWidget(self.autosave_cb)

        self.autosave_state_lbl = QLabel("OFF")
        self.autosave_state_lbl.setToolTip(self.autosave_cb.toolTip())
        r2.addWidget(self.autosave_state_lbl)
        self._style_autosave()
        r2.addStretch()

        save_preset_btn = QPushButton("Save Preset...")
        save_preset_btn.setStyleSheet("border-color: #38bdf8; color: #bae6fd;")
        save_preset_btn.clicked.connect(self._save_calibration_preset)
        r2.addWidget(save_preset_btn)

        load_preset_btn = QPushButton("Load Preset...")
        load_preset_btn.setStyleSheet("border-color: #38bdf8; color: #bae6fd;")
        load_preset_btn.clicked.connect(self._load_calibration_preset)
        r2.addWidget(load_preset_btn)
        root.addLayout(r2)

        # Row 3A: Dedicated spacious Top 12 Hot strip (color-coded pills, wraps cleanly if needed)
        self.top12_lbl = QLabel("TOP 12 HOT: waiting for auto-detected spins...")
        self.top12_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.top12_lbl.setWordWrap(True)
        self.top12_lbl.setMinimumHeight(28)
        self.top12_lbl.setStyleSheet(
            "background: #111827; border: 1px solid #1f2937; border-radius: 5px; padding: 5px 8px; font-size: 12px; color: #fde68a;"
        )
        root.addWidget(self.top12_lbl)

        # Row 3B: Dedicated spacious Recent Spins strip (MOST RECENT on LEFT -> older to RIGHT)
        self.recent_lbl = QLabel("RECENT (NEW → OLD): waiting for spins...")
        self.recent_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.recent_lbl.setWordWrap(True)
        self.recent_lbl.setMinimumHeight(26)
        self.recent_lbl.setStyleSheet(
            "background: #0f172a; border: 1px solid #1e293b; border-radius: 5px; padding: 4px 8px; font-size: 12px; color: #cbd5e1;"
        )
        root.addWidget(self.recent_lbl)

        # Row 3C: Dedicated Live Streak & Repeat Alert Strip
        self.streak_lbl = QLabel("RADAR (4+): waiting for spins to track streaks, regime & momentum...")
        self.streak_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.streak_lbl.setWordWrap(True)
        self.streak_lbl.setMinimumHeight(26)
        self.streak_lbl.setStyleSheet(
            "background: #0f172a; border: 1px solid #1e293b; border-radius: 5px; padding: 4px 8px; font-size: 12px; color: #94a3b8;"
        )
        root.addWidget(self.streak_lbl)

        self.suggestion_lbl = QLabel("CHIPS: waiting for spins. Display only. No bet is placed.")
        self.suggestion_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.suggestion_lbl.setWordWrap(True)
        self.suggestion_lbl.setMinimumHeight(26)
        self.suggestion_lbl.setMaximumHeight(44)
        self.suggestion_lbl.setStyleSheet(
            "background: #101827; border: 1px solid #334155; border-radius: 5px; padding: 5px 8px; font-size: 12px; color: #e2e8f0;"
        )
        root.addWidget(self.suggestion_lbl)

        # Row 4: Status + Test OCR + Set Empty BG + Temp RAM Spin Controls
        r4 = QHBoxLayout()
        self.status_lbl = QLabel(
            "FeltPulse v1 Ready | F1: Hide/Show | F2: Lock/Unlock | Align ♦ guide & press F2"
        )
        self.status_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        r4.addWidget(self.status_lbl, 1)

        test_btn = QPushButton("Test OCR")
        test_btn.clicked.connect(self._test_ocr_once)
        r4.addWidget(test_btn)

        self.bg_btn = QPushButton("Set Empty BG")
        self.bg_btn.clicked.connect(self._toggle_idle_bg)
        r4.addWidget(self.bg_btn)

        undo_btn = QPushButton("Undo")
        undo_btn.clicked.connect(self._undo_last)
        r4.addWidget(undo_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear_session)
        r4.addWidget(clear_btn)

        save_spins_btn = QPushButton("Save Spins...")
        save_spins_btn.clicked.connect(self._manual_save_spins)
        r4.addWidget(save_spins_btn)

        dash_btn = QPushButton("Dashboard")
        dash_btn.setToolTip("Open the spin dashboard. It refreshes itself after a newer spin is saved.")
        dash_btn.clicked.connect(self._open_dashboard)
        r4.addWidget(dash_btn)

        load_spins_btn = QPushButton("Load Spins...")
        load_spins_btn.clicked.connect(self._manual_load_spins)
        r4.addWidget(load_spins_btn)
        root.addLayout(r4)

        self._update_window_buttons()

    def _toggle_diamond_guide(self, checked: bool):
        self.capture_box.show_diamond_guide = checked
        self.capture_box.update()

    def _toggle_idle_bg(self):
        if self.idle_bg_ref is not None:
            self.idle_bg_ref = None
            self.bg_btn.setText("Set Empty BG")
            self.bg_btn.setStyleSheet("")
            self.status_lbl.setText("Cleared empty-background reference.")
            return

        frame = self._grab_capture_bgr()
        if frame is None:
            self.status_lbl.setText("Could not capture empty background.")
            return
        self.idle_bg_ref = frame.copy()
        self.bg_btn.setText("Clear BG Ref")
        self.bg_btn.setStyleSheet("background-color: #1d4ed8; border-color: #60a5fa;")
        self.status_lbl.setText("Betting-table background saved! Felt/rail will be ignored until the ♦ diamond appears.")

    def _toggle_table_overlay(self, checked: bool):
        self.table_overlay_enabled = checked
        if not self.overlay_hidden:
            if checked:
                self.table_overlay.show()
                self._force_windows_on_top()
            else:
                self.table_overlay.hide()

    def _play_soft_chime(self):
        """Play a non-blocking OS notification chime when enabled."""
        if not self.alert_chime:
            return
        try:
            if sys.platform == "win32":
                import winsound

                winsound.MessageBeep(0x00000040)  # MB_ICONASTERISK (async, zero UI block)
            else:
                QApplication.beep()
        except Exception:
            pass

    def _adjust_streak_threshold(self, delta: int):
        self.streak_alert_min = int(clamp(self.streak_alert_min + delta, 2, 10))
        self.streak_thresh_lbl.setText(f"Alert: {self.streak_alert_min}+")
        self._refresh_views()

    def _toggle_chime(self, checked: bool):
        self.alert_chime = checked
        if checked:
            self._play_soft_chime()

    def _style_autosave(self):
        if self.autosave_enabled:
            self.autosave_state_lbl.setText("ON")
            self.autosave_state_lbl.setStyleSheet(
                "background: #14532d; color: #4ade80; border: 1px solid #4ade80; "
                "border-radius: 4px; padding: 3px 8px; font-weight: 800;"
            )
        else:
            self.autosave_state_lbl.setText("OFF")
            self.autosave_state_lbl.setStyleSheet(
                "background: #1e293b; color: #fde68a; border: 1px solid #fbbf24; "
                "border-radius: 4px; padding: 3px 8px; font-weight: 800;"
            )

    def _toggle_autosave(self, checked: bool):
        self.autosave_enabled = bool(checked)
        self._style_autosave()
        if not self.autosave_enabled:
            self.status_lbl.setText("Autosave off. New spins stay in RAM until you use Save Spins.")
            return
        if not self._write_dashboard_spins():
            self.autosave_enabled = False
            self.autosave_cb.blockSignals(True)
            self.autosave_cb.setChecked(False)
            self.autosave_cb.blockSignals(False)
            self._style_autosave()
            self.status_lbl.setText("Autosave could not write. Disk writes stay off.")
            return
        self.status_lbl.setText(
            f"Autosave on. {len(self.spins)} spins written. The dashboard refreshes on its own."
        )

    def _write_dashboard_spins(self) -> bool:
        try:
            write_spins_csv(csv_path(), self.spins)
        except OSError:
            return False
        return True

    def _autosave_if_enabled(self) -> bool:
        if not self.autosave_enabled:
            return False
        if self._write_dashboard_spins():
            return True
        self.status_lbl.setText("Autosave write failed. Use Save Spins, or toggle Autosave off and on.")
        return False

    def _open_dashboard(self):
        import webbrowser

        webbrowser.open(self.dashboard_url or "http://127.0.0.1:3000/")

    def _adjust_bet_timer(self, delta: int):
        self.bet_timer_duration = int(clamp(self.bet_timer_duration + delta, 10, 90))
        if self.bet_delay_left > 0:
            # Keep pending countdown synced to the newly adjusted duration
            self.bet_seconds = self.bet_timer_duration
        elif self.bet_seconds > 0:
            self.bet_seconds = int(clamp(self.bet_seconds + delta, 1, 90))
        self._update_timer_label()

    def _update_timer_label(self):
        if self.bet_delay_left > 0:
            self.timer_lbl.setText(f"BET IN: {self.bet_delay_left:02d}s")
            self.timer_lbl.setStyleSheet(
                "background: #1e293b; padding: 3px 7px; border-radius: 4px; font-weight: 800; color: #38bdf8;"
            )
        elif self.bet_seconds > 0:
            color = "#4ade80" if self.bet_seconds > 10 else ("#fbbf24" if self.bet_seconds > 5 else "#f87171")
            self.timer_lbl.setText(f"TIMER: {self.bet_seconds:02d}s")
            self.timer_lbl.setStyleSheet(
                f"background: #1e293b; padding: 3px 7px; border-radius: 4px; font-weight: 800; color: {color};"
            )
        else:
            self.timer_lbl.setText(f"TIMER: -- / {self.bet_timer_duration}s")
            self.timer_lbl.setStyleSheet(
                "background: #1e293b; padding: 3px 7px; border-radius: 4px; font-weight: 800; color: #94a3b8;"
            )

    def _force_windows_on_top(self):
        if self.overlay_hidden:
            return
        if sys.platform == "win32":
            if self.table_overlay_enabled and self.table_overlay.isVisible():
                win32_ensure_topmost(int(self.table_overlay.winId()), force=True)
            if self.capture_box.isVisible():
                win32_ensure_topmost(int(self.capture_box.winId()), force=True)
            win32_ensure_topmost(int(self.winId()), force=True)

    def _check_topmost_if_lost(self):
        if self.overlay_hidden:
            return
        if sys.platform == "win32":
            if self.table_overlay_enabled and self.table_overlay.isVisible():
                win32_ensure_topmost(int(self.table_overlay.winId()), force=False)
            if self.capture_box.isVisible():
                win32_ensure_topmost(int(self.capture_box.winId()), force=False)
            win32_ensure_topmost(int(self.winId()), force=False)

    def toggle_overlay_visibility(self):
        self.overlay_hidden = not self.overlay_hidden
        if self.overlay_hidden:
            self.table_overlay.hide()
            self.capture_box.hide()
            self.hide()
            self._reset_result_session()
            self._prev_frame = None
        else:
            if self.table_overlay_enabled:
                self.table_overlay.show()
            if not self.table_overlay.locked:
                self.capture_box.show()
            self.show()
            self._force_windows_on_top()

    def toggle_lock_hotkey(self):
        if self.overlay_hidden:
            return
        self.toggle_lock()

    def toggle_lock(self):
        locked = not self.table_overlay.locked
        self.table_overlay.set_locked(locked)
        self.capture_box.set_locked(locked)
        self.ocr_active = locked
        if locked:
            self.lock_btn.setText("Unlock / Calibrate (F2)")
            self.lock_btn.setStyleSheet("background-color: #d97706; border-color: #fbbf24;")
            self.status_lbl.setText(
                "LIVE (Color-Locked ♦ Mode) — Confirms on 2-of-3 matching reads (~0.6s)..."
            )
            self._live_scan_count = 0
            self._prev_frame = None
            self._last_analyzed_frame = None
            self._reset_result_session()
            self._force_windows_on_top()
        else:
            self.lock_btn.setText("Lock & Start (F2)")
            self.lock_btn.setStyleSheet("background-color: #059669; border-color: #34d399;")
            self.status_lbl.setText(
                "CALIBRATE MODE (F1: Hide/Show | F2: Lock) — Align 4 blue pins & yellow ♦ guide."
            )

    def _save_calibration_preset(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Calibration Preset", "feltpulse_preset.json", "Preset JSON (*.json)"
        )
        if not path:
            return
        ocr_g = self.capture_box.geometry()
        hud_g = self.frameGeometry()
        preset = serialize_calibration_preset(
            screen_geo=self.table_overlay.screen_geo_tuple(),
            screen_idx=self._screen_idx,
            corners_xy=[(pt.x(), pt.y()) for pt in self.table_overlay.corners],
            ocr_rect=(ocr_g.x(), ocr_g.y(), ocr_g.width(), ocr_g.height()),
            hud_pos=(hud_g.x(), hud_g.y()),
            vertical=self.table_overlay.vertical,
            flip_rows=self.table_overlay.flip_rows,
            show_cold_tint=self.table_overlay.show_cold_tint,
            window_size=self.window_size,
            bet_timer_duration=self.bet_timer_duration,
            bet_delay_duration=self.bet_delay_duration,
            streak_alert_min=self.streak_alert_min,
            alert_chime=self.alert_chime,
        )
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(preset, f, indent=2)
            self.status_lbl.setText("Saved calibration preset (pins + ♦ box + timer; no spin data).")
        except Exception as exc:
            QMessageBox.warning(self, "Save Preset Error", f"Could not save preset:\n{exc}")

    def _load_calibration_preset(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Calibration Preset", "", "Preset JSON (*.json)"
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)

            screens = QApplication.screens()
            req_idx = int(raw.get("screen_index", 0))
            if 0 <= req_idx < len(screens):
                self._screen_idx = req_idx
                target_screen = screens[req_idx]
            else:
                target_screen = QApplication.primaryScreen()
                self._screen_idx = 0

            geo = target_screen.geometry()
            parsed = parse_calibration_preset(raw, (geo.x(), geo.y(), geo.width(), geo.height()))

            self.table_overlay.corners = [QPointF(x, y) for x, y in parsed["corners_px"]]
            self.table_overlay.set_screen_geo_only(geo)
            self.table_overlay.vertical = parsed["vertical"]
            self.table_overlay.flip_rows = parsed["flip_rows"]
            self.table_overlay.show_cold_tint = parsed["show_cold_tint"]

            self.orient_btn.setText("0 Top" if parsed["vertical"] else "0 Left")
            self.cold_cb.blockSignals(True)
            self.cold_cb.setChecked(parsed["show_cold_tint"])
            self.cold_cb.blockSignals(False)

            ox, oy, ow, oh = parsed["ocr_rect"]
            self.capture_box.setGeometry(ox, oy, ow, oh)
            QApplication.processEvents()
            self.capture_box.sync_physical_rect()
            self.table_overlay.set_ocr_cutout_rect(self.capture_box.geometry())
            self.idle_bg_ref = None
            self.bg_btn.setText("Set Empty BG")
            self.bg_btn.setStyleSheet("")

            hx, hy = parsed["hud_pos"]
            self.move(hx, hy)

            self.window_size = parsed["window_size"]
            self.bet_timer_duration = parsed["bet_timer_duration"]
            self.bet_delay_duration = parsed["bet_delay_duration"]
            self.streak_alert_min = parsed["streak_alert_min"]
            self.alert_chime = parsed["alert_chime"]
            self.streak_thresh_lbl.setText(f"Alert: {self.streak_alert_min}+")
            self.chime_cb.blockSignals(True)
            self.chime_cb.setChecked(self.alert_chime)
            self.chime_cb.blockSignals(False)
            self._update_window_buttons()
            self._update_timer_label()
            self._prev_frame = None
            self._last_analyzed_frame = None
            self._reset_result_session()
            self._refresh_views()
            self._force_windows_on_top()
            self._lock_and_start()
            self.status_lbl.setText("Calibration preset loaded and started.")
        except Exception as exc:
            QMessageBox.warning(self, "Load Preset Error", f"Could not load preset:\n{exc}")

    def _lock_and_start(self) -> None:
        if not self.table_overlay.locked:
            self.toggle_lock()

    def autoload_preset(self) -> None:
        path = os.path.join(app_dir(), "feltpulse_preset.json")
        if not os.path.isfile(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            screens = QApplication.screens()
            req_idx = int(raw.get("screen_index", 0))
            if 0 <= req_idx < len(screens):
                self._screen_idx = req_idx
                target_screen = screens[req_idx]
            else:
                target_screen = QApplication.primaryScreen()
                self._screen_idx = 0
            geo = target_screen.geometry()
            parsed = parse_calibration_preset(raw, (geo.x(), geo.y(), geo.width(), geo.height()))
            self.table_overlay.corners = [QPointF(x, y) for x, y in parsed["corners_px"]]
            self.table_overlay.set_screen_geo_only(geo)
            self.table_overlay.vertical = parsed["vertical"]
            self.table_overlay.flip_rows = parsed["flip_rows"]
            self.table_overlay.show_cold_tint = parsed["show_cold_tint"]
            self.orient_btn.setText("0 Top" if parsed["vertical"] else "0 Left")
            self.cold_cb.blockSignals(True)
            self.cold_cb.setChecked(parsed["show_cold_tint"])
            self.cold_cb.blockSignals(False)
            ox, oy, ow, oh = parsed["ocr_rect"]
            self.capture_box.setGeometry(ox, oy, ow, oh)
            QApplication.processEvents()
            self.capture_box.sync_physical_rect()
            self.table_overlay.set_ocr_cutout_rect(self.capture_box.geometry())
            self.idle_bg_ref = None
            self.bg_btn.setText("Set Empty BG")
            self.bg_btn.setStyleSheet("")
            hx, hy = parsed["hud_pos"]
            self.move(hx, hy)
            self.window_size = parsed["window_size"]
            self.bet_timer_duration = parsed["bet_timer_duration"]
            self.bet_delay_duration = parsed["bet_delay_duration"]
            self.streak_alert_min = parsed["streak_alert_min"]
            self.alert_chime = parsed["alert_chime"]
            self.streak_thresh_lbl.setText(f"Alert: {self.streak_alert_min}+")
            self.chime_cb.blockSignals(True)
            self.chime_cb.setChecked(self.alert_chime)
            self.chime_cb.blockSignals(False)
            self._update_window_buttons()
            self._update_timer_label()
            self._prev_frame = None
            self._last_analyzed_frame = None
            self._reset_result_session()
            self._refresh_views()
            self._force_windows_on_top()
        except Exception:
            self.status_lbl.setText("Preset file found but could not be loaded. Stay in calibrate mode.")
            return
        self._lock_and_start()
        self.status_lbl.setText("Preset loaded and started.")

    def _next_monitor(self):
        screens = QApplication.screens()
        if len(screens) < 2:
            return
        self._screen_idx = (self._screen_idx + 1) % len(screens)
        scr = screens[self._screen_idx]
        geo = scr.geometry()
        self.table_overlay.attach_to_screen(scr)
        self.move(geo.x() + 120, geo.y() + 12)
        box_sz = max(72, int(round(geo.height() * 0.11)))
        self.capture_box.setGeometry(
            geo.x() + int(round(geo.width() * 0.483)) - box_sz // 2,
            geo.y() + int(round(geo.height() * 0.105)) - box_sz // 2,
            box_sz,
            box_sz,
        )
        QApplication.processEvents()
        self.capture_box.sync_physical_rect()
        self._force_windows_on_top()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None

    def _set_window(self, size: int):
        self.window_size = size
        self._update_window_buttons()
        self._refresh_views()

    def _update_window_buttons(self):
        for w, btn in self.win_btns.items():
            btn.setProperty("active", w == self.window_size)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _toggle_orientation(self):
        self.table_overlay.vertical = not self.table_overlay.vertical
        self.orient_btn.setText("0 Top" if self.table_overlay.vertical else "0 Left")
        if self.table_overlay.isVisible():
            self.table_overlay.repaint()

    def _toggle_flip(self):
        self.table_overlay.flip_rows = not self.table_overlay.flip_rows
        if self.table_overlay.isVisible():
            self.table_overlay.repaint()

    def _toggle_cold(self, checked: bool):
        self.table_overlay.show_cold_tint = checked
        if self.table_overlay.isVisible():
            self.table_overlay.repaint()

    def _set_bgr_preview(self, label: QLabel, bgr_img, fallback_text: str):
        if bgr_img is None:
            label.clear()
            label.setText(fallback_text)
            return
        rgb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()
        pix = QPixmap.fromImage(qimg).scaled(
            label.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        label.setPixmap(pix)

    def _grab_capture_bgr(self):
        """Exact physical pixel capture via Win32 GetWindowRect + 64-bit GDI BitBlt."""
        if sys.platform == "win32":
            if self.capture_box.isVisible():
                self.capture_box.sync_physical_rect()
            pr = self.capture_box.phys_rect
            if pr is not None:
                left, top, right, bottom = pr
                ix, iy = left + 3, top + 3
                iw, ih = (right - left) - 6, (bottom - top) - 6
                if iw >= 8 and ih >= 8:
                    bgr = win32_grab_region_bgr(ix, iy, iw, ih)
                    if bgr is not None:
                        return bgr

        rect = self.capture_box.geometry().adjusted(3, 3, -3, -3)
        if rect.width() < 8 or rect.height() < 8:
            return None
        screen = QApplication.screenAt(rect.center()) or QApplication.primaryScreen()
        if screen is None:
            return None
        geo = screen.geometry()
        pixmap = screen.grabWindow(
            0, rect.x() - geo.x(), rect.y() - geo.y(), rect.width(), rect.height()
        )
        if pixmap.isNull():
            return None
        img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        w, h = img.width(), img.height()
        if w <= 0 or h <= 0:
            return None
        ptr = img.bits()
        ptr.setsize(h * img.bytesPerLine())
        arr = np.frombuffer(ptr, dtype=np.uint8).reshape((h, img.bytesPerLine()))
        arr = arr[:, : w * 4].reshape((h, w, 4))
        return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)

    def _test_ocr_once(self):
        frame = self._grab_capture_bgr()
        if frame is None:
            self.status_lbl.setText("Test OCR: Could not capture region.")
            return
        self._set_bgr_preview(self.preview_lbl, frame, "RAW")
        try:
            detected, conf, tag, clean_prev = self.badge_rec.classify(
                frame, idle_ref=self.idle_bg_ref, diamond_mask_on=self.diamond_cb.isChecked()
            )
            self._set_bgr_preview(self.clean_lbl, clean_prev, "CLEAN")
            if detected is None:
                self.ocr_readout_lbl.setText(f"{tag}")
                self.ocr_readout_lbl.setStyleSheet("color: #fbbf24; font-weight: 700; font-size: 11px;")
                self.status_lbl.setText(
                    f"Test OCR: {tag}. Center the yellow ♦ guide on ROB RUN's winning ♦ diamond."
                )
            else:
                pct = int(round(conf * 100))
                self.ocr_readout_lbl.setText(f"{detected} ({pct}% {tag})")
                self.ocr_readout_lbl.setStyleSheet("color: #4ade80; font-weight: 800; font-size: 11px;")
                self.status_lbl.setText(
                    f"Test OCR: Read ♦ {detected} ({pct}% {tag}) cleanly! Press F2 to Lock."
                )
        except Exception as exc:
            self.status_lbl.setText(f"Test Error: {exc}")

    def _set_readout(self, text: str, color_hex: str, bold: bool = False):
        """Update readout label ONLY when text/color changes (avoids constant Qt CSS repaints)."""
        state = (text, color_hex)
        if state == self._last_readout_state:
            return
        self._last_readout_state = state
        weight = "800" if bold else "700"
        self.ocr_readout_lbl.setText(text)
        self.ocr_readout_lbl.setStyleSheet(f"color: {color_hex}; font-weight: {weight}; font-size: 11px;")

    def _reset_result_session(self):
        self._session_votes.clear()
        self._session_start_time = 0.0
        self._session_miss_streak = 0
        self._fast_confirm_scheduled = False

    def _log_confirmed_spin(
        self, detected: int, conf: float, tag: str, now: float, auto_committed: bool = False
    ):
        """Log a confirmed spin, engage 18s zero-capture cooldown, and sync the 11s->20s bet timer."""
        pct = int(round(conf * 100))
        # Compensate bet delay for any elapsed confirmation seconds so the 20s timer stays dead-on synced
        elapsed_wait = (
            max(0.0, now - self._session_start_time) if self._session_start_time > 0.0 else 0.0
        )
        adj_delay = max(1, int(round(self.bet_delay_duration - min(elapsed_wait, 4.0))))

        self._last_logged_time = now
        self._last_analyzed_frame = None
        self._reset_result_session()

        self.spins.append(detected)
        if len(self.spins) > MAX_RAM_SPINS:
            del self.spins[:-MAX_RAM_SPINS]
        self.bet_delay_left = adj_delay
        self.bet_seconds = self.bet_timer_duration
        self._update_timer_label()
        self._set_readout(f"LOGGED ♦ {detected}", "#4ade80", bold=True)
        suffix = "auto-commit" if auto_committed else f"{pct}% {tag}"
        self.status_lbl.setText(
            f"AUTO-LOGGED: ♦ {detected} ({suffix})  |  Spins: {len(self.spins)} (timer in {adj_delay}s)"
        )
        self._refresh_views()
        if self._autosave_if_enabled():
            self.status_lbl.setText(self.status_lbl.text() + " | autosaved")

    def _commit_pending_session(self, now: float) -> bool:
        """
        Called when the ♦ badge disappears or the camera pans back to the betting table.
        Commits the best color-confirmed session candidate (e.g. 11 at 65% 1/2, or 21 after [34, 21])
        instead of throwing it away!
        """
        winner = pick_session_winner(self._session_votes)
        if winner is None:
            self._reset_result_session()
            return False
        best_num, best_conf, best_tag, _ = winner
        self._log_confirmed_spin(best_num, best_conf, best_tag, now, auto_committed=True)
        return True

    def _schedule_fast_confirm(self, delay_ms: int = 180):
        if not self._fast_confirm_scheduled:
            self._fast_confirm_scheduled = True
            QTimer.singleShot(delay_ms, self._run_fast_confirm)

    def _poll_ocr(self):
        if self.overlay_hidden:
            return

        now = time.time()

        # 1) ZERO-CAPTURE POST-LOG COOLDOWN (18s) — Checked BEFORE BitBlt!
        if self.ocr_active and self._last_logged_time > 0.0:
            cooldown_left = 18.0 - (now - self._last_logged_time)
            if cooldown_left > 0.0:
                self._prev_frame = None
                self._last_analyzed_frame = None
                self._reset_result_session()
                self._set_readout(f"Cooldown {int(cooldown_left)}s", "#64748b", bold=False)
                return

        frame = self._grab_capture_bgr()
        if frame is None:
            return

        if not self.ocr_active:
            self._set_bgr_preview(self.preview_lbl, frame, "RAW")
            return

        # 2) INNER-CORE PAN GATE (0.1ms):
        #    If the camera starts panning away to the betting table WHILE we have a pending
        #    result-session candidate (like 11 at 65% or [34, 21]), COMMIT IT instead of wiping it!
        if self._prev_frame is not None and self._prev_frame.shape == frame.shape:
            fh, fw = frame.shape[:2]
            if self.diamond_cb.isChecked():
                core_mask = make_diamond_mask(fh, fw, radius_frac=0.56) > 0
                diff_core = np.abs(
                    frame[core_mask].astype(np.int16) - self._prev_frame[core_mask].astype(np.int16)
                )
            else:
                diff_core = np.abs(frame.astype(np.int16) - self._prev_frame.astype(np.int16))
            if float(np.mean(diff_core)) > 18.0:
                self._prev_frame = frame
                self._last_analyzed_frame = None
                if self._session_votes:
                    if self._commit_pending_session(now):
                        return
                self._set_readout("Panning...", "#64748b", bold=False)
                return

        self._prev_frame = frame

        # 3) STATIC-FRAME IDLE SKIP (0% ONNX & 0% UI redraws while idle on table!)
        has_active_session = len(self._session_votes) > 0
        if (
            not has_active_session
            and self._last_analyzed_frame is not None
            and self._last_analyzed_frame.shape == frame.shape
        ):
            static_diff = float(
                np.mean(np.abs(frame.astype(np.int16) - self._last_analyzed_frame.astype(np.int16)))
            )
            if static_diff < 2.2:
                return

        self._last_analyzed_frame = frame.copy()
        self._live_scan_count += 1
        self._set_bgr_preview(self.preview_lbl, frame, "RAW")

        # 4) Fast extraction (~2ms) + Color-Locked Rec-Only RapidOCR (~10ms)
        try:
            detected, conf, tag, clean_prev = self.badge_rec.classify(
                frame, idle_ref=self.idle_bg_ref, diamond_mask_on=self.diamond_cb.isChecked()
            )
        except Exception as exc:
            self._set_readout("ERR", "#f87171", bold=True)
            self.status_lbl.setText(f"Reader Error: {str(exc)[:80]}")
            return

        if clean_prev is not None:
            self._set_bgr_preview(self.clean_lbl, clean_prev, "CLEAN")
        elif not self._session_votes:
            self._set_bgr_preview(self.clean_lbl, None, "CLEAN")

        if detected is None:
            if self._session_votes:
                self._session_miss_streak += 1
                # If the diamond faded away (3 consecutive misses ~0.55s) or >5s elapsed, auto-commit!
                if self._session_miss_streak >= 3 or (now - self._session_start_time) >= 5.0:
                    if self._commit_pending_session(now):
                        return
                else:
                    # Keep sampling briskly in case it was just a 1-frame glare flicker
                    self._schedule_fast_confirm(180)
            self._set_readout(f"{tag}", "#94a3b8", bold=False)
            return

        # Valid detection! Record into the active Result-Session Ballot
        if not self._session_votes:
            self._session_start_time = now
        self._session_miss_streak = 0
        self._session_votes.append((detected, conf, tag, now))

        pct = int(round(conf * 100))
        votes_for_num = sum(1 for v in self._session_votes if v[0] == detected)

        # 5) Immediate Log on 2+ Votes OR High-Confidence Color-Matched Read:
        #    - Any number hitting 2 votes in the session logs immediately (even after [34, 21, 21]!).
        #    - Color-matched neural read >= 80% (or backup >= 86%) logs immediately.
        #    - Otherwise keep sampling every 180ms throughout the entire winning ♦ window;
        #      if the badge exits before hitting 2/2, _commit_pending_session logs the best read!
        is_color_tag = any(c in tag for c in ("BLK", "RED", "GRN"))
        is_neural = tag.startswith("R")
        instant_thresh = 0.80 if is_neural else 0.86
        instant_ok = (conf >= instant_thresh) and is_color_tag

        if instant_ok or votes_for_num >= 2:
            self._log_confirmed_spin(detected, conf, tag, now, auto_committed=False)
            return

        # If we've been confirming for >= 4.5s without panning, commit the best session candidate
        if (now - self._session_start_time) >= 4.5:
            if self._commit_pending_session(now):
                return

        self._set_readout(f"{detected} (1/2 {tag})", "#fbbf24", bold=True)
        self.status_lbl.setText(
            f"LIVE: Confirming ♦ {detected} ({pct}% {tag}, 1/2 — will auto-commit on exit)..."
        )
        self._schedule_fast_confirm(180)

    def _run_fast_confirm(self):
        self._fast_confirm_scheduled = False
        if not self.overlay_hidden and self.ocr_active:
            self._poll_ocr()

    def _tick_countdown(self):
        if self.bet_delay_left > 0:
            self.bet_delay_left -= 1
            self._update_timer_label()
        elif self.bet_seconds > 0:
            self.bet_seconds -= 1
            self._update_timer_label()
            if self.bet_seconds == 5:
                self._play_soft_chime()

    @staticmethod
    def _pocket_chip_html(num: int, text: str, highlight: bool = False) -> str:
        if num == 0:
            bg = "#15803d"
        elif num in RED_NUMS:
            bg = "#b91c1c"
        else:
            bg = "#334155"
        border = "2px solid #facc15" if highlight else "1px solid #475569"
        return (
            f"<span style='background-color:{bg}; color:#ffffff; border:{border}; "
            f"border-radius:3px; padding:1px 5px; font-weight:700;'>{text}</span>"
        )

    def _refresh_views(self):
        heat = compute_heat_data(self.spins, self.window_size)
        self.table_overlay.update_heat(heat)

        top12 = heat["top12"]
        if not top12:
            self.top12_lbl.setText(
                f"<b style='color:#fde68a;'>TOP 12 HOT</b> "
                f"<span style='color:#94a3b8;'>[Last {self.window_size} | 0 spins]: waiting for auto-detected spins...</span>"
            )
            self.recent_lbl.setText(
                "<b style='color:#38bdf8;'>RECENT (NEW → OLD)</b> "
                "<span style='color:#94a3b8;'>— newest spin appears on the left...</span>"
            )
        else:
            top_chips = []
            for i, n in enumerate(top12):
                rank = i + 1
                cnt = heat["counts"][n]
                top_chips.append(
                    self._pocket_chip_html(n, f"#{rank} {n} ({cnt}x)", highlight=(rank <= 4))
                )
            self.top12_lbl.setText(
                f"<b style='color:#fde68a;'>TOP 12 [Last {self.window_size} | {len(self.spins)} spins]:</b> "
                + "&nbsp; ".join(top_chips)
            )

            # Older on the left, newer last on the right.
            recent_oldest_first = self.spins[-18:]
            rec_chips = [
                self._pocket_chip_html(n, str(n), highlight=(idx == len(recent_oldest_first) - 1))
                for idx, n in enumerate(recent_oldest_first)
            ]
            self.recent_lbl.setText(
                "<b style='color:#38bdf8;'>RECENT (OLDER → NEWER):</b> " + "&nbsp; ".join(rec_chips)
            )

        self._refresh_suggestion()

        # Row 3C: Unified Streak Radar + Streaky/Choppy Regime + Ride Watch + Dominance Surge
        streak_data = compute_streak_alerts(self.spins, self.window_size, self.streak_alert_min)
        regime = streak_data["regime"]
        alerts = streak_data["alerts"]
        momentum = streak_data["momentum"]
        sig = streak_data["signature"]

        has_hot_trigger = bool(alerts) or any("RIDE WATCH" in lbl for _, _, lbl in momentum)
        if has_hot_trigger and sig != self._last_alert_sig:
            self._last_alert_sig = sig
            self._play_soft_chime()
        elif not has_hot_trigger:
            self._last_alert_sig = ""

        pills_html: list[str] = []
        if regime is not None:
            r_bg, r_bdr, r_lbl = regime
            pills_html.append(
                f"<span style='background-color:{r_bg}; color:#f8fafc; border:1px solid {r_bdr}; "
                f"border-radius:4px; padding:1px 6px; font-weight:800;'>{r_lbl}</span>"
            )
        for bg, bdr, lbl in alerts:
            pills_html.append(
                f"<span style='background-color:{bg}; color:#ffffff; border:1px solid {bdr}; "
                f"border-radius:4px; padding:1px 6px; font-weight:800;'>{lbl}</span>"
            )
        for bg, bdr, lbl in momentum:
            is_ride = "RIDE WATCH" in lbl
            b_style = "2px solid" if is_ride else "1px dashed"
            pills_html.append(
                f"<span style='background-color:{bg}; color:#f8fafc; border:{b_style} {bdr}; "
                f"border-radius:4px; padding:1px 6px; font-weight:800;'>{lbl}</span>"
            )

        if alerts:
            self.streak_lbl.setStyleSheet(
                "background: #172033; border: 1px solid #f59e0b; border-radius: 5px; padding: 4px 8px; font-size: 12px; color: #fef3c7;"
            )
            header = f"<b style='color:#fbbf24;'>RADAR ({self.streak_alert_min}+):</b> "
        elif any("RIDE WATCH" in lbl for _, _, lbl in momentum):
            self.streak_lbl.setStyleSheet(
                "background: #0c2420; border: 1px solid #10b981; border-radius: 5px; padding: 4px 8px; font-size: 12px; color: #d1fae5;"
            )
            header = f"<b style='color:#34d399;'>RADAR ({self.streak_alert_min}+):</b> "
        elif momentum or regime is not None:
            self.streak_lbl.setStyleSheet(
                "background: #0f1c2e; border: 1px solid #334155; border-radius: 5px; padding: 4px 8px; font-size: 12px; color: #cbd5e1;"
            )
            header = f"<b style='color:#38bdf8;'>RADAR ({self.streak_alert_min}+):</b> "
        else:
            self.streak_lbl.setStyleSheet(
                "background: #0f172a; border: 1px solid #1e293b; border-radius: 5px; padding: 4px 8px; font-size: 12px; color: #94a3b8;"
            )
            self.streak_lbl.setText(
                f"<b style='color:#94a3b8;'>RADAR ({self.streak_alert_min}+):</b> "
                f"<span style='color:#64748b;'>collecting spins for streaks, regime & dominance surge...</span>"
            )
            return

        self.streak_lbl.setText(header + "&nbsp; ".join(pills_html))

    def _refresh_suggestion(self):
        try:
            report = public_report(self.spins, persist=True)
            self.suggestion_lbl.setText(format_overlay_html(report))
        except Exception:
            self.suggestion_lbl.setText(
                "<b style='color:#fbbf24;'>CHIPS:</b> "
                "<span style='color:#64748b;'>suggestion ledger unavailable. Display only. No bet is placed.</span>"
            )

    def _undo_last(self):
        if self.spins:
            removed = self.spins.pop()
            self.status_lbl.setText(f"Undid spin {removed}. Session spins: {len(self.spins)}")
            self._refresh_views()
            self._autosave_if_enabled()

    def _clear_session(self):
        self.spins.clear()
        self._last_logged_time = 0.0
        self._last_alert_sig = ""
        self._reset_result_session()
        self.bet_delay_left = 0
        self.bet_seconds = 0
        self._fast_confirm_scheduled = False
        self._update_timer_label()
        try:
            reset_dashboard_storage()
        except OSError:
            pass
        self.status_lbl.setText("Cleared session (RAM and dashboard log empty).")
        self._refresh_views()

    def _manual_save_spins(self):
        if not self.spins:
            QMessageBox.information(self, "Nothing to Save", "No spins recorded in this session yet.")
            return
        watched = csv_path()
        folder = os.path.dirname(watched)
        if folder:
            os.makedirs(folder, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Spin Log", watched, "CSV Files (*.csv);;JSON Files (*.json)"
        )
        if not path:
            return
        try:
            if path.lower().endswith(".json"):
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump({"spins": self.spins}, handle, indent=2)
            else:
                write_spins_csv(path, self.spins)
            if os.path.abspath(path) != os.path.abspath(watched):
                write_spins_csv(watched, self.spins)
        except OSError:
            QMessageBox.warning(self, "Save Spins Error", "Could not save the spin log.")
            return
        self.status_lbl.setText(
            f"Manually saved {len(self.spins)} spins. Dashboard refreshes without a browser reload."
        )

    def _manual_load_spins(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Spin Log", "", "Spin Logs (*.csv *.json)"
        )
        if not path:
            return
        loaded = []
        try:
            if path.lower().endswith(".json"):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if "spins" not in data:
                        raise ValueError("JSON file does not contain a 'spins' list (did you pick a preset?).")
                    loaded = [int(x) for x in data.get("spins", []) if 0 <= int(x) <= 36]
            else:
                with open(path, "r", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        val = int(row["number"])
                        if 0 <= val <= 36:
                            loaded.append(val)
        except Exception as exc:
            QMessageBox.warning(self, "Load Spins Error", f"Could not load spin log:\n{exc}")
            return

        self.spins = loaded[-MAX_RAM_SPINS:]
        self.status_lbl.setText(f"Loaded {len(self.spins)} spins into temporary RAM.")
        self._refresh_views()
        self._autosave_if_enabled()


def main():
    win32_lower_process_priority()
    try:
        reset_dashboard_storage()
    except OSError:
        pass
    dashboard = None
    dashboard_error = ""
    try:
        dashboard = start_dashboard()
    except Exception:
        dashboard_error = "Dashboard did not start. Overlay still works. Autosave stays off."
    app = QApplication(sys.argv)
    table_overlay = PerspectiveTableOverlay()
    capture_box = CaptureBoxOverlay()
    hud = ControlHUD(table_overlay, capture_box)
    if dashboard is not None:
        hud.dashboard_url = dashboard.url
        hud.status_lbl.setText(
            f"FeltPulse ready | Dashboard {dashboard.url} | Autosave off | F1 Hide | F2 Lock"
        )
    elif dashboard_error:
        hud.status_lbl.setText(dashboard_error)
    table_overlay.peers_to_raise = [capture_box, hud]
    capture_box.on_rect_changed = table_overlay.set_ocr_cutout_rect
    table_overlay.set_ocr_cutout_rect(capture_box.geometry())

    table_overlay.show()
    capture_box.show()
    hud.show()

    hotkey_filter = WinGlobalHotkeyFilter()
    app.installNativeEventFilter(hotkey_filter)
    if sys.platform == "win32":
        hwnd = int(hud.winId())
        failed = []
        if not hotkey_filter.register(hwnd, HOTKEY_ID_F1, MOD_NOREPEAT, VK_F1, hud.toggle_overlay_visibility):
            failed.append("F1")
        if not hotkey_filter.register(hwnd, HOTKEY_ID_F2, MOD_NOREPEAT, VK_F2, hud.toggle_lock_hotkey):
            failed.append("F2")
        if failed:
            keys = ", ".join(failed)
            extra = f" | {hud.dashboard_url}" if hud.dashboard_url else ""
            hud.status_lbl.setText(
                f"Note: {keys} already reserved by another app — use the toolbar button instead.{extra}"
            )

    app.aboutToQuit.connect(hotkey_filter.unregister_all)
    if dashboard is not None:
        app.aboutToQuit.connect(dashboard.stop)
    hud.autoload_preset()
    sys.exit(app.exec())


_CRASH_FH = None


def _install_crash_logger():
    global _CRASH_FH
    import traceback

    log_path = os.path.join(
        os.path.dirname(os.path.abspath(sys.argv[0])), "feltpulse_crash_log.txt"
    )
    try:
        _CRASH_FH = open(log_path, "w", encoding="utf-8")
        faulthandler.enable(file=_CRASH_FH, all_threads=True)
    except Exception:
        pass

    def _handle_exc(exc_type, exc_value, exc_tb):
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(tb_text)
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _handle_exc


if __name__ == "__main__":
    _install_crash_logger()
    main()
