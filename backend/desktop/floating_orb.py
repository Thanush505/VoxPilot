"""
VoxPilot - Global Floating Voice Orb Controller
Manages a frameless, DWM-rounded, always-on-top, non-focus-stealing PyWebView
companion window that displays system-wide voice status across Windows apps.
"""

from __future__ import annotations

import logging
import sys
import threading
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("voxpilot.desktop.floating_orb")

ORB_WINDOW_TITLE = "VoxPilot Voice Orb"
ORB_COLLAPSED_SIZE: Tuple[int, int] = (228, 60)
ORB_EXPANDED_SIZE: Tuple[int, int] = (308, 296)
ORB_SCREEN_MARGIN = 20
ORB_BACKGROUND_COLOR = "#0D1321"

ORB_STATE_BORDER_COLORS: Dict[str, str] = {
    "idle": "#2A354C",
    "starting": "#38BDF8",
    "listening": "#10B981",
    "transcribing": "#A855F7",
    "processing": "#A855F7",
    "planning": "#A855F7",
    "executing": "#3B82F6",
    "speaking": "#F59E0B",
    "error": "#EF4444",
}

VALID_ORB_CORNERS = frozenset({"top_left", "top_right", "bottom_left", "bottom_right", "custom"})


def _hex_to_colorref(hex_color: str) -> int:
    """Convert a #RRGGBB hex string into a Win32 COLORREF integer (0x00BBGGRR)."""
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return 0x0021130D  # Default #0D1321
    r = int(cleaned[0:2], 16)
    g = int(cleaned[2:4], 16)
    b = int(cleaned[4:6], 16)
    return (b << 16) | (g << 8) | r


@dataclass(frozen=True)
class MonitorWorkArea:
    """Represents a Windows monitor work area (excluding taskbar) in physical pixels."""
    index: int
    left: int
    top: int
    right: int
    bottom: int
    is_primary: bool = False
    dpi: int = 96

    @property
    def width(self) -> int:
        return max(1, self.right - self.left)

    @property
    def height(self) -> int:
        return max(1, self.bottom - self.top)

    @property
    def scale(self) -> float:
        return max(0.5, float(self.dpi) / 96.0)


def scale_logical_size(size: Tuple[int, int], scale: float) -> Tuple[int, int]:
    """Scale a logical (CSS/96-DPI) (width, height) tuple into physical pixels."""
    safe_scale = max(0.5, float(scale))
    return (
        max(1, int(round(size[0] * safe_scale))),
        max(1, int(round(size[1] * safe_scale))),
    )


def get_display_monitors() -> List[MonitorWorkArea]:
    """Enumerate display monitor work areas and per-monitor DPI via Win32."""
    if sys.platform != "win32":
        return [MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True, dpi=96)]

    try:
        import ctypes
        from ctypes import wintypes

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        shcore = getattr(ctypes.windll, "shcore", None)
        MDT_EFFECTIVE_DPI = 0

        monitors: List[MonitorWorkArea] = []
        MonitorEnumProc = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.POINTER(wintypes.RECT),
            wintypes.LPARAM,
        )

        def _callback(hmonitor, _hdc, _rect, _data) -> bool:
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            if ctypes.windll.user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
                work = info.rcWork
                dpi = 96
                if shcore is not None:
                    try:
                        dpi_x = ctypes.c_uint(96)
                        dpi_y = ctypes.c_uint(96)
                        hr = shcore.GetDpiForMonitor(
                            hmonitor,
                            MDT_EFFECTIVE_DPI,
                            ctypes.byref(dpi_x),
                            ctypes.byref(dpi_y),
                        )
                        if hr == 0 and dpi_x.value > 0:
                            dpi = int(dpi_x.value)
                    except Exception:
                        dpi = 96
                monitors.append(
                    MonitorWorkArea(
                        index=len(monitors),
                        left=int(work.left),
                        top=int(work.top),
                        right=int(work.right),
                        bottom=int(work.bottom),
                        is_primary=bool(info.dwFlags & 1),
                        dpi=dpi,
                    )
                )
            return True

        cb = MonitorEnumProc(_callback)
        ctypes.windll.user32.EnumDisplayMonitors(None, None, cb, 0)
        if monitors:
            # Keep primary monitor first so default corner resolves on primary display
            monitors.sort(key=lambda m: (not m.is_primary, m.index))
            return monitors
    except Exception as err:
        logger.debug("Monitor enumeration fallback: %s", err)

    return [MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True, dpi=96)]


def _pick_monitor_for_point(
    x: int,
    y: int,
    monitors: List[MonitorWorkArea],
) -> MonitorWorkArea:
    """Select the monitor containing (x, y), or the nearest monitor work area."""
    for mon in monitors:
        if mon.left <= x < mon.right and mon.top <= y < mon.bottom:
            return mon

    def _dist_sq(mon: MonitorWorkArea) -> int:
        cx = min(max(x, mon.left), mon.right)
        cy = min(max(y, mon.top), mon.bottom)
        return (x - cx) ** 2 + (y - cy) ** 2

    return min(monitors, key=_dist_sq)


def compute_orb_window_rect(
    corner: str = "bottom_right",
    width: int = ORB_COLLAPSED_SIZE[0],
    height: int = ORB_COLLAPSED_SIZE[1],
    custom_x: Optional[int] = None,
    custom_y: Optional[int] = None,
    monitors: Optional[List[MonitorWorkArea]] = None,
    monitor_index: int = 0,
    margin: int = ORB_SCREEN_MARGIN,
) -> Tuple[int, int, int, int, MonitorWorkArea]:
    """Compute DPI-scaled physical window rect (x, y, w, h, monitor) clamped to the target work area."""
    active_monitors = monitors if monitors else get_display_monitors()
    if not active_monitors:
        active_monitors = [MonitorWorkArea(index=0, left=0, top=0, right=1920, bottom=1040, is_primary=True, dpi=96)]

    safe_corner = (corner or "bottom_right").strip().lower()
    if safe_corner == "custom" and custom_x is not None and custom_y is not None:
        target = _pick_monitor_for_point(int(custom_x), int(custom_y), active_monitors)
        scaled_w, scaled_h = scale_logical_size((width, height), target.scale)
        phys_w = min(scaled_w, target.width)
        phys_h = min(scaled_h, target.height)
        max_x = max(target.left, target.right - phys_w)
        max_y = max(target.top, target.bottom - phys_h)
        clamped_x = min(max(int(custom_x), target.left), max_x)
        clamped_y = min(max(int(custom_y), target.top), max_y)
        return clamped_x, clamped_y, phys_w, phys_h, target

    idx = monitor_index if 0 <= monitor_index < len(active_monitors) else 0
    mon = active_monitors[idx]
    scaled_w, scaled_h = scale_logical_size((width, height), mon.scale)
    phys_w = min(scaled_w, mon.width)
    phys_h = min(scaled_h, mon.height)
    phys_margin = int(round(margin * mon.scale))

    if safe_corner == "top_left":
        x = mon.left + phys_margin
        y = mon.top + phys_margin
    elif safe_corner == "top_right":
        x = mon.right - phys_w - phys_margin
        y = mon.top + phys_margin
    elif safe_corner == "bottom_left":
        x = mon.left + phys_margin
        y = mon.bottom - phys_h - phys_margin
    else:
        # Default: bottom_right
        x = mon.right - phys_w - phys_margin
        y = mon.bottom - phys_h - phys_margin

    max_x = max(mon.left, mon.right - phys_w)
    max_y = max(mon.top, mon.bottom - phys_h)
    clamped_x = min(max(x, mon.left), max_x)
    clamped_y = min(max(y, mon.top), max_y)
    return clamped_x, clamped_y, phys_w, phys_h, mon


def compute_orb_position(
    corner: str = "bottom_right",
    width: int = ORB_COLLAPSED_SIZE[0],
    height: int = ORB_COLLAPSED_SIZE[1],
    custom_x: Optional[int] = None,
    custom_y: Optional[int] = None,
    monitors: Optional[List[MonitorWorkArea]] = None,
    monitor_index: int = 0,
    margin: int = ORB_SCREEN_MARGIN,
) -> Tuple[int, int]:
    """Compute clamped physical screen coordinates for the floating orb across single/multi-monitor setups."""
    x, y, _w, _h, _mon = compute_orb_window_rect(
        corner=corner,
        width=width,
        height=height,
        custom_x=custom_x,
        custom_y=custom_y,
        monitors=monitors,
        monitor_index=monitor_index,
        margin=margin,
    )
    return x, y


def _get_win32_user32():
    """Return ctypes user32 with explicit 64-bit-safe argtypes/restypes for window APIs."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    try:
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = wintypes.LONG
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
        user32.SetWindowLongW.restype = wintypes.LONG
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
        user32.SetWindowRgn.restype = ctypes.c_int
    except Exception:
        pass
    return user32


def _get_win32_dwmapi():
    """Return ctypes dwmapi with explicit 64-bit-safe argtypes/restypes."""
    import ctypes
    from ctypes import wintypes

    dwmapi = ctypes.windll.dwmapi
    try:
        dwmapi.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    except Exception:
        pass
    return dwmapi


def _hwnd_topmost():
    """Return a 64-bit-safe HWND_TOPMOST (-1) handle value."""
    from ctypes import wintypes

    return wintypes.HWND(-1)


def find_orb_window_hwnd(title: str = ORB_WINDOW_TITLE) -> Optional[int]:
    """Locate the Win32 HWND for this process's floating orb window by title."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        import os
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        current_pid = os.getpid()
        matched_hwnd: Optional[int] = None

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _enum_cb(hwnd, _lp) -> bool:
            nonlocal matched_hwnd
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == title:
                proc_id = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
                if proc_id.value == current_pid:
                    matched_hwnd = int(hwnd)
                    return False
            return True

        cb = WNDENUMPROC(_enum_cb)
        user32.EnumWindows(cb, 0)
        if matched_hwnd:
            return matched_hwnd

        # Fallback only if the matched window belongs to the current process
        hwnd = user32.FindWindowW(None, title)
        if hwnd:
            proc_id = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
            if proc_id.value == current_pid:
                return int(hwnd)
        return None
    except Exception:
        return None


def apply_no_activate_topmost_style(hwnd: int) -> bool:
    """Apply WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST so the orb never steals focus."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        GWL_EXSTYLE = -20
        WS_EX_TOPMOST = 0x00000008
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010

        user32 = _get_win32_user32()
        ex_style = int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE) or 0)
        new_style = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
        return bool(
            user32.SetWindowPos(
                hwnd,
                _hwnd_topmost(),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        )
    except Exception as err:
        logger.debug("Failed to apply WS_EX_NOACTIVATE on orb HWND %s: %s", hwnd, err)
        return False


def apply_rounded_window_shape(
    hwnd: int,
    width: int = 0,
    height: int = 0,
    radius: int = 0,
    border_color_hex: Optional[str] = None,
) -> bool:
    """Apply Windows 11 DWM rounded corners, drop shadow, dark border, and disable Mica backdrop."""
    if sys.platform != "win32" or not hwnd:
        return False
    applied = False
    try:
        import ctypes

        user32 = _get_win32_user32()
        # Clear any legacy GDI region so DWM owns anti-aliased rounded corners & floating drop shadows.
        try:
            user32.SetWindowRgn(hwnd, None, True)
        except Exception:
            pass

        dwmapi = _get_win32_dwmapi()
        DWMWA_NCRENDERING_POLICY = 2
        DWMNCRP_ENABLED = 2
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        DWMWCP_ROUND = 2
        DWMWA_BORDER_COLOR = 34
        DWMWA_CAPTION_COLOR = 35
        DWMWA_SYSTEMBACKDROP_TYPE = 38
        DWMSBT_NONE = 1

        border_ref = _hex_to_colorref(border_color_hex or ORB_STATE_BORDER_COLORS["idle"])
        bg_ref = _hex_to_colorref(ORB_BACKGROUND_COLOR)

        for attr, val in (
            (DWMWA_NCRENDERING_POLICY, DWMNCRP_ENABLED),
            (DWMWA_USE_IMMERSIVE_DARK_MODE, 1),
            (DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND),
            (DWMWA_BORDER_COLOR, border_ref),
            (DWMWA_CAPTION_COLOR, bg_ref),
            (DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NONE),
        ):
            try:
                c_val = ctypes.c_int(val)
                dwmapi.DwmSetWindowAttribute(
                    hwnd,
                    attr,
                    ctypes.byref(c_val),
                    ctypes.sizeof(c_val),
                )
                applied = True
            except Exception:
                pass
    except Exception as err:
        logger.debug("DWM rounded window style fallback on HWND %s: %s", hwnd, err)
    return applied


def apply_orb_window_bounds(
    hwnd: int,
    x: int,
    y: int,
    width: int,
    height: int,
    show: bool = False,
) -> bool:
    """Atomically move and resize the orb window in physical pixels without stealing focus."""
    if sys.platform != "win32" or not hwnd or width <= 0 or height <= 0:
        return False
    try:
        SWP_NOACTIVATE = 0x0010
        SWP_NOOWNERZORDER = 0x0200
        SWP_SHOWWINDOW = 0x0040

        user32 = _get_win32_user32()
        apply_no_activate_topmost_style(hwnd)
        flags = SWP_NOACTIVATE | SWP_NOOWNERZORDER
        if show:
            flags |= SWP_SHOWWINDOW
        return bool(
            user32.SetWindowPos(
                hwnd,
                _hwnd_topmost(),
                int(x),
                int(y),
                int(width),
                int(height),
                flags,
            )
        )
    except Exception as err:
        logger.debug("Failed to apply bounds on orb HWND %s: %s", hwnd, err)
        return False


def show_window_no_activate(hwnd: int) -> bool:
    """Show an existing Win32 window topmost without stealing keyboard or mouse focus."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        SW_SHOWNOACTIVATE = 4
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010
        SWP_SHOWWINDOW = 0x0040

        user32 = _get_win32_user32()
        apply_no_activate_topmost_style(hwnd)
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        return bool(
            user32.SetWindowPos(
                hwnd,
                _hwnd_topmost(),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
            )
        )
    except Exception as err:
        logger.debug("Failed to show orb HWND %s without activation: %s", hwnd, err)
        return False


class FloatingOrbController:
    """Coordinates the single floating voice orb window, visibility, and multi-monitor placement."""

    def __init__(self, title: str = ORB_WINDOW_TITLE) -> None:
        self.title = title
        self._lock = threading.RLock()
        self._window: Any = None
        self._is_visible: bool = False
        self._panel_expanded: bool = False
        self._last_phase: str = "idle"
        self._last_is_active: bool = False
        self._last_position: Optional[Tuple[int, int]] = None
        self._destroyed: bool = False

    @property
    def has_window(self) -> bool:
        with self._lock:
            return self._window is not None and not self._destroyed

    @property
    def is_visible(self) -> bool:
        with self._lock:
            return self._is_visible

    @property
    def panel_expanded(self) -> bool:
        with self._lock:
            return self._panel_expanded

    def attach_window(self, window: Any) -> bool:
        """Attach the single floating orb PyWebView window (refuses duplicate attachment)."""
        with self._lock:
            if self._window is not None and not self._destroyed:
                return False
            self._window = window
            self._destroyed = False
            return True

    def create_orb_window(
        self,
        webview_module: Any,
        html_content: str,
        settings: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Create the single frameless, DWM-shadowed, always-on-top, no-focus orb window."""
        with self._lock:
            if self._window is not None and not self._destroyed:
                return self._window

            cfg = settings or {}
            corner = str(cfg.get("floating_orb_corner", "bottom_right"))
            custom_x = cfg.get("floating_orb_x")
            custom_y = cfg.get("floating_orb_y")
            w, h = ORB_COLLAPSED_SIZE
            phys_x, phys_y, _phys_w, _phys_h, mon = compute_orb_window_rect(
                corner=corner,
                width=w,
                height=h,
                custom_x=custom_x,
                custom_y=custom_y,
            )
            # PyWebView WinForms multiplies initial_x/initial_y by GetDpiForWindow/96
            initial_x = int(round(phys_x / mon.scale))
            initial_y = int(round(phys_y / mon.scale))
            self._last_position = (phys_x, phys_y)

            win = webview_module.create_window(
                title=self.title,
                html=html_content,
                js_api=None,
                width=w,
                height=h,
                x=initial_x,
                y=initial_y,
                min_size=(160, 48),
                resizable=False,
                hidden=True,
                frameless=True,
                easy_drag=True,
                shadow=True,
                focus=False,
                on_top=True,
                transparent=False,
                background_color=ORB_BACKGROUND_COLOR,
                text_select=False,
            )
            self._window = win
            self._destroyed = False
            return win

    def load_url(self, url: str) -> None:
        with self._lock:
            win = self._window
        if win is not None and hasattr(win, "load_url"):
            try:
                win.load_url(url)
            except Exception as err:
                logger.debug("Failed to load orb URL %s: %s", url, err)

    def _border_color_for_phase(self, phase: str) -> str:
        return ORB_STATE_BORDER_COLORS.get((phase or "idle").strip().lower(), ORB_STATE_BORDER_COLORS["idle"])

    def _resolve_hwnd(self) -> Optional[int]:
        """Resolve the owned Win32 HWND from the attached PyWebView form, falling back to PID-scoped title lookup."""
        with self._lock:
            win = self._window
        if win is not None:
            native = getattr(win, "native", None)
            handle = getattr(native, "Handle", None) if native is not None else None
            if handle is not None:
                try:
                    to_int64 = getattr(handle, "ToInt64", None)
                    raw = to_int64() if callable(to_int64) else handle
                    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                        return raw
                except Exception:
                    pass
        return find_orb_window_hwnd(self.title)

    def refresh_window_style(self) -> None:
        """Re-apply non-activating topmost flags and DWM rounded dark chrome after WebView2 load."""
        with self._lock:
            phase = self._last_phase
        hwnd = self._resolve_hwnd()
        if hwnd:
            apply_no_activate_topmost_style(hwnd)
            apply_rounded_window_shape(
                hwnd,
                border_color_hex=self._border_color_for_phase(phase),
            )

    def _apply_geometry(self, settings: Dict[str, Any]) -> None:
        with self._lock:
            win = self._window
            expanded = self._panel_expanded
            phase = self._last_phase
        if win is None:
            return

        w, h = ORB_EXPANDED_SIZE if expanded else ORB_COLLAPSED_SIZE
        corner = str(settings.get("floating_orb_corner", "bottom_right"))
        custom_x = settings.get("floating_orb_x")
        custom_y = settings.get("floating_orb_y")
        phys_x, phys_y, phys_w, phys_h, _mon = compute_orb_window_rect(
            corner=corner,
            width=w,
            height=h,
            custom_x=custom_x,
            custom_y=custom_y,
        )
        border_hex = self._border_color_for_phase(phase)

        hwnd = self._resolve_hwnd()
        if hwnd:
            apply_orb_window_bounds(hwnd, phys_x, phys_y, phys_w, phys_h, show=False)
            apply_rounded_window_shape(
                hwnd,
                phys_w,
                phys_h,
                border_color_hex=border_hex,
            )
        else:
            resize_fn = getattr(win, "resize", None)
            if callable(resize_fn):
                try:
                    resize_fn(w, h)
                except Exception:
                    pass
            move_fn = getattr(win, "move", None)
            if callable(move_fn):
                try:
                    move_fn(phys_x, phys_y)
                except Exception:
                    pass
        with self._lock:
            self._last_position = (phys_x, phys_y)

    def _show_no_focus(self) -> None:
        with self._lock:
            win = self._window
            phase = self._last_phase
        if win is None:
            return
        border_hex = self._border_color_for_phase(phase)
        hwnd = self._resolve_hwnd()
        if hwnd:
            apply_rounded_window_shape(hwnd, border_color_hex=border_hex)
            if show_window_no_activate(hwnd):
                apply_rounded_window_shape(hwnd, border_color_hex=border_hex)
                return
        show_fn = getattr(win, "show", None)
        if callable(show_fn):
            try:
                show_fn()
            except Exception:
                pass
        if hwnd:
            apply_no_activate_topmost_style(hwnd)
            apply_rounded_window_shape(hwnd, border_color_hex=border_hex)

    def _hide_window(self) -> None:
        with self._lock:
            win = self._window
        if win is None:
            return
        hide_fn = getattr(win, "hide", None)
        if callable(hide_fn):
            try:
                hide_fn()
            except Exception:
                pass

    def should_display(self, phase: str, is_active: bool, settings: Dict[str, Any]) -> bool:
        """Determine whether the floating orb window should currently be visible."""
        enabled = bool(settings.get("floating_orb_enabled", True))
        user_visible = bool(settings.get("floating_orb_visible", True))
        show_when_idle = bool(settings.get("floating_orb_show_when_idle", False))
        if not enabled or not user_visible:
            return False
        if is_active or phase in ("starting", "listening", "transcribing", "processing", "planning", "executing", "speaking", "error"):
            return True
        return show_when_idle

    def sync_state(
        self,
        phase: str,
        is_active: bool,
        settings: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Synchronize floating orb visibility and position with live VoiceService state."""
        cfg = settings or {}
        target_visible = self.should_display(phase, is_active, cfg)

        with self._lock:
            if self._destroyed:
                return False
            self._last_phase = phase
            self._last_is_active = is_active
            if not target_visible:
                self._panel_expanded = False
            was_visible = self._is_visible
            self._is_visible = target_visible
            win = self._window

        if win is None:
            return target_visible

        if target_visible:
            self._apply_geometry(cfg)
            if not was_visible:
                self._show_no_focus()
        elif was_visible:
            self._hide_window()

        return target_visible

    def set_panel_expanded(self, expanded: bool, settings: Optional[Dict[str, Any]] = None) -> bool:
        """Expand or collapse the compact orb status panel."""
        cfg = settings or {}
        with self._lock:
            self._panel_expanded = bool(expanded)
            visible = self._is_visible
        if visible:
            self._apply_geometry(cfg)
        return bool(expanded)

    def destroy(self) -> None:
        """Cleanly destroy the floating orb window on application shutdown."""
        with self._lock:
            win = self._window
            self._window = None
            self._is_visible = False
            self._panel_expanded = False
            self._destroyed = True
        if win is not None:
            destroy_fn = getattr(win, "destroy", None)
            if callable(destroy_fn):
                try:
                    destroy_fn()
                except Exception:
                    pass
