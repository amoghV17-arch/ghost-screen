import ctypes
from ctypes import wintypes

WDA_EXCLUDEFROMCAPTURE = 0x11
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
_user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowDisplayAffinity.restype = wintypes.BOOL
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT]
_user32.SetWindowPos.restype = wintypes.BOOL


def exclude_from_capture(hwnd: int) -> bool:
    affinity = wintypes.DWORD()
    return bool(
        _user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
        and _user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(affinity))
        and affinity.value == WDA_EXCLUDEFROMCAPTURE
    )


def reassert_topmost(hwnd: int) -> bool:
    # HWND_TOPMOST, no move, no resize, no activation.
    return bool(_user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010))
