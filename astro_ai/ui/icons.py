"""The apps' own icons for the window, as small picture files."""
from __future__ import annotations

import ctypes
import hashlib
import re
import uuid
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage

from ..apps.index import AppEntry, _steam_root

_FACTORY = uuid.UUID("bcc18b79-ba16-442f-80c4-8a59c30c463b").bytes_le     # IShellItemImageFactory
SIZE = 64


class _Size(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _Info(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("w", ctypes.c_int32), ("h", ctypes.c_int32), ("planes", ctypes.c_uint16),
                ("bits", ctypes.c_uint16), ("rest", ctypes.c_uint32 * 6), ("colors", ctypes.c_uint32 * 4)]


def _picture(bmp: ctypes.c_void_p) -> QImage:
    """The bitmap the right way up and see-through where it should be."""
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    user.GetDC.restype = ctypes.c_void_p
    dc = ctypes.c_void_p(user.GetDC(None))
    try:
        info = _Info(size=40)
        if not gdi.GetDIBits(dc, bmp, 0, 0, None, ctypes.byref(info), 0):
            return QImage()
        w, h = info.w, abs(info.h)
        info = _Info(size=40, w=w, h=-h, planes=1, bits=32)       # minus: the first line is the top one
        buf = ctypes.create_string_buffer(w * h * 4)
        if gdi.GetDIBits(dc, bmp, 0, h, buf, ctypes.byref(info), 0) != h:
            return QImage()
    finally:
        user.ReleaseDC(None, dc)
    solid = not any(buf.raw[3::4])                                # an old icon without any transparency
    kind = QImage.Format.Format_RGB32 if solid else QImage.Format.Format_ARGB32_Premultiplied
    return QImage(buf.raw, w, h, w * 4, kind).copy()


def shell_icon(path: str) -> QImage:
    """The icon Explorer shows for a file, a shortcut or a Store app."""
    ole, sh, gdi = ctypes.windll.ole32, ctypes.windll.shell32, ctypes.windll.gdi32
    started = ole.CoInitializeEx(None, 2) >= 0
    item, bmp = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if sh.SHCreateItemFromParsingName(ctypes.c_wchar_p(path), None, _FACTORY, ctypes.byref(item)) != 0:
            return QImage()
        table = ctypes.cast(ctypes.cast(item, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        get = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, _Size, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(table[3])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
        try:
            if get(item, _Size(SIZE, SIZE), 0x4, ctypes.byref(bmp)) != 0:      # icon only, no preview of the content
                return QImage()
            return _picture(bmp)
        finally:
            release(item)
    finally:
        if bmp:
            gdi.DeleteObject(bmp)
        if started:
            ole.CoUninitialize()


def steam_icon(appid: str) -> QImage:
    root = _steam_root()
    if root is None or not appid.isdigit():
        return QImage()
    for f in (root / "appcache" / "librarycache" / appid).glob("*.jpg"):
        if re.fullmatch(r"[0-9a-f]{40}", f.stem):
            return QImage(str(f))
    return QImage()


def make_icon(entry: AppEntry, folder: Path) -> str:
    """Address of the app's icon as a picture file ('' = it has none). Made once, then kept on this PC.

    Plain files on purpose: a QML image provider written in Python can lock up with the window's own
    picture thread.
    """
    f = folder / (hashlib.sha1(f"{entry.kind}|{entry.target}".encode()).hexdigest()[:20] + ".png")
    if not f.is_file():
        if entry.kind == "steam":
            img = steam_icon(entry.target)
        else:
            path = {"uwp": "shell:AppsFolder\\" + entry.target, "epic": entry.exe}.get(entry.kind, entry.target)
            img = shell_icon(path) if path else QImage()
        if img.isNull() or not img.save(str(f)):
            return ""
    return QUrl.fromLocalFile(str(f)).toString()
