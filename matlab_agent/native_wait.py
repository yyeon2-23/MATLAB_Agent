"""Render the installed Windows wait cursor, including its animation frames."""
import ctypes
from ctypes import wintypes as W

from PySide6.QtGui import QImage


class BitmapInfoHeader(ctypes.Structure):
    _fields_ = [('size', W.DWORD), ('width', W.LONG), ('height', W.LONG),
                ('planes', W.WORD), ('bits', W.WORD), ('compression', W.DWORD),
                ('image_size', W.DWORD), ('xppm', W.LONG), ('yppm', W.LONG),
                ('colors', W.DWORD), ('important', W.DWORD)]


def wait_cursor_frames(size=32):
    user = ctypes.WinDLL('user32', use_last_error=True)
    gdi = ctypes.WinDLL('gdi32', use_last_error=True)
    user.LoadCursorW.argtypes = [W.HINSTANCE, ctypes.c_void_p]
    user.LoadCursorW.restype = W.HANDLE
    user.DrawIconEx.argtypes = [W.HDC, ctypes.c_int, ctypes.c_int, W.HANDLE,
                               ctypes.c_int, ctypes.c_int, W.UINT, W.HBRUSH, W.UINT]
    user.DrawIconEx.restype = W.BOOL
    gdi.CreateCompatibleDC.argtypes = [W.HDC]
    gdi.CreateCompatibleDC.restype = W.HDC
    gdi.CreateDIBSection.argtypes = [W.HDC, ctypes.POINTER(BitmapInfoHeader),
                                   W.UINT, ctypes.POINTER(ctypes.c_void_p), W.HANDLE, W.DWORD]
    gdi.CreateDIBSection.restype = W.HBITMAP
    gdi.SelectObject.argtypes = [W.HDC, W.HANDLE]
    gdi.SelectObject.restype = W.HANDLE
    gdi.DeleteObject.argtypes = [W.HANDLE]
    gdi.DeleteDC.argtypes = [W.HDC]
    # IDC_WAIT is shared and follows the user's Windows cursor scheme.
    cursor = user.LoadCursorW(None, ctypes.c_void_p(32514))
    if not cursor:
        raise ctypes.WinError(ctypes.get_last_error())
    dc = gdi.CreateCompatibleDC(None)
    info = BitmapInfoHeader(ctypes.sizeof(BitmapInfoHeader), size, -size, 1, 32)
    bits = ctypes.c_void_p()
    bitmap = gdi.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    if not dc or not bitmap:
        if dc:
            gdi.DeleteDC(dc)
        raise ctypes.WinError(ctypes.get_last_error())
    previous = gdi.SelectObject(dc, bitmap)
    frames = []
    try:
        for step in range(256):
            ctypes.memset(bits, 0, size * size * 4)
            if not user.DrawIconEx(dc, 0, 0, cursor, size, size, step, None, 3):
                break
            data = ctypes.string_at(bits, size * size * 4)
            # Static cursors ignore the frame index; a repeated first frame
            # also marks the end of a cyclic animation on some providers.
            if frames and data == first:
                break
            if not frames:
                first = data
            frames.append(QImage(data, size, size, size * 4,
                                 QImage.Format.Format_ARGB32_Premultiplied).copy())
    finally:
        gdi.SelectObject(dc, previous)
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(dc)
    if not frames:
        raise RuntimeError('Windows wait cursor could not be rendered')
    return frames
