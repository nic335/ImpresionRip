"""Native Windows file dialogs.

DearPyGui's own file dialog breaks on folder or file names with accented
characters (é, è, à, ç...): it shows them garbled and returns a path that
does not exist. The Windows dialogs below are fully Unicode, so paths like
"C:\\Users\\Élise\\Images\\été.png" come back exactly as they are on disk.

Each function returns the chosen path, "" if the user cancelled, or None if
native dialogs are not available (not Windows), so the caller can fall back.
"""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from typing import Optional, Sequence

IS_WINDOWS = sys.platform == "win32"

_BUFFER_CHARS = 32768  # long-path limit

if IS_WINDOWS:
    _comdlg32 = ctypes.WinDLL("comdlg32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)

    _OFN_OVERWRITEPROMPT = 0x00000002
    _OFN_HIDEREADONLY = 0x00000004
    _OFN_NOCHANGEDIR = 0x00000008
    _OFN_PATHMUSTEXIST = 0x00000800
    _OFN_FILEMUSTEXIST = 0x00001000
    _OFN_EXPLORER = 0x00080000

    _BIF_RETURNONLYFSDIRS = 0x00000001
    _BIF_NEWDIALOGSTYLE = 0x00000040

    class _OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD),
            ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE),
            ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR),
            ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD),
            ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD),
            ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD),
            ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR),
            ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD),
            ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR),
            ("lCustData", wintypes.LPARAM),
            ("lpfnHook", ctypes.c_void_p),
            ("lpTemplateName", wintypes.LPCWSTR),
            ("pvReserved", ctypes.c_void_p),
            ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]

    class _BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR),
            ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT),
            ("lpfn", ctypes.c_void_p),
            ("lParam", wintypes.LPARAM),
            ("iImage", ctypes.c_int),
        ]

    _comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(_OPENFILENAMEW)]
    _comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
    _comdlg32.GetSaveFileNameW.argtypes = [ctypes.POINTER(_OPENFILENAMEW)]
    _comdlg32.GetSaveFileNameW.restype = wintypes.BOOL
    _shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(_BROWSEINFOW)]
    _shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    _shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    _shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    _ole32.CoInitialize.argtypes = [ctypes.c_void_p]
    _ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowW.restype = wintypes.HWND


def _owner(window_title: Optional[str]) -> Optional[int]:
    """Handle of the app window, so the dialog stays on top of it."""
    if not window_title:
        return None
    return _user32.FindWindowW(None, window_title) or None


def _filter_string(extensions: Sequence[str], label: str) -> str:
    """Build the double-NUL-terminated filter, e.g. 'Images\\0*.png;*.jpg\\0...'."""
    parts = []
    exts = [e for e in extensions if e.startswith(".") and e != ".*"]
    if exts:
        patterns = ";".join("*" + e for e in exts)
        parts += [f"{label} ({patterns})", patterns]
    parts += ["All files (*.*)", "*.*"]
    return "\0".join(parts) + "\0\0"


def _file_dialog(save: bool, title: str, extensions: Sequence[str], filter_label: str,
                 start_dir: str, default_filename: str,
                 window_title: Optional[str]) -> Optional[str]:
    if not IS_WINDOWS:
        return None
    buf = ctypes.create_unicode_buffer(default_filename, _BUFFER_CHARS)
    exts = [e for e in extensions if e.startswith(".") and e != ".*"]
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    ofn.hwndOwner = _owner(window_title)
    ofn.lpstrFilter = _filter_string(extensions, filter_label)
    ofn.nFilterIndex = 1
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = _BUFFER_CHARS
    ofn.lpstrInitialDir = start_dir if start_dir and os.path.isdir(start_dir) else None
    ofn.lpstrTitle = title
    ofn.Flags = _OFN_EXPLORER | _OFN_NOCHANGEDIR | _OFN_HIDEREADONLY | _OFN_PATHMUSTEXIST
    if save:
        ofn.Flags |= _OFN_OVERWRITEPROMPT
        if exts:
            ofn.lpstrDefExt = exts[0].lstrip(".")
        ok = _comdlg32.GetSaveFileNameW(ctypes.byref(ofn))
    else:
        ofn.Flags |= _OFN_FILEMUSTEXIST
        ok = _comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    return buf.value if ok else ""


def open_file(title: str, extensions: Sequence[str] = (), filter_label: str = "Files",
              start_dir: str = "", window_title: Optional[str] = None) -> Optional[str]:
    return _file_dialog(False, title, extensions, filter_label, start_dir, "", window_title)


def save_file(title: str, extensions: Sequence[str] = (), filter_label: str = "Files",
              start_dir: str = "", default_filename: str = "",
              window_title: Optional[str] = None) -> Optional[str]:
    return _file_dialog(True, title, extensions, filter_label, start_dir,
                        default_filename, window_title)


def choose_folder(title: str, window_title: Optional[str] = None) -> Optional[str]:
    if not IS_WINDOWS:
        return None
    _ole32.CoInitialize(None)  # needed for the new-style folder dialog; harmless if repeated
    display = ctypes.create_unicode_buffer(260)
    info = _BROWSEINFOW()
    info.hwndOwner = _owner(window_title)
    info.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
    info.lpszTitle = title
    info.ulFlags = _BIF_RETURNONLYFSDIRS | _BIF_NEWDIALOGSTYLE
    pidl = _shell32.SHBrowseForFolderW(ctypes.byref(info))
    if not pidl:
        return ""
    try:
        path = ctypes.create_unicode_buffer(_BUFFER_CHARS)
        if _shell32.SHGetPathFromIDListW(pidl, path):
            return path.value
        return ""
    finally:
        _ole32.CoTaskMemFree(pidl)
