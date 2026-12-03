"""Small Windows-only helpers (no-ops elsewhere)."""
import sys

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]


def tarkov_focused() -> bool:
    if not IS_WIN:
        return True
    hwnd = _user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    _user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value.startswith("EscapeFromTarkov")


def tarkov_window_rect():
    """(left, top, right, bottom) of the Tarkov window if it is in front, else None."""
    if not IS_WIN:
        return None
    hwnd = _user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    _user32.GetWindowTextW(hwnd, buf, 256)
    if not buf.value.startswith("EscapeFromTarkov"):
        return None
    r = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return (r.left, r.top, r.right, r.bottom)


def exclude_from_capture(hwnd: int) -> bool:
    """Hide our overlay from screen captures so we never OCR our own labels.
    WDA_EXCLUDEFROMCAPTURE needs Windows 10 2004+."""
    if not IS_WIN:
        return False
    WDA_EXCLUDEFROMCAPTURE = 0x11
    return bool(_user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE))


def make_click_through(hwnd: int):
    """Belt-and-braces click-through + hide from alt-tab."""
    if not IS_WIN:
        return
    GWL_EXSTYLE = -20
    WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000
    get = _user32.GetWindowLongW
    set_ = _user32.SetWindowLongW
    style = get(wintypes.HWND(hwnd), GWL_EXSTYLE)
    set_(wintypes.HWND(hwnd), GWL_EXSTYLE,
         style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
