"""Resolve save destinations without creating directories or writing files."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import date
import os
from pathlib import Path
import uuid


def local_date():
    return date.today()


def documents_directory():
    """Ask Windows for this user's actual, possibly redirected Documents path."""
    if os.name != 'nt':
        raise OSError('无法定位 Windows 文档目录，请手动选择保存位置。')
    folder_id = (ctypes.c_ubyte * 16).from_buffer_copy(
        uuid.UUID('FDD39AD0-238F-46AF-ADB4-6C85480369C7').bytes_le)
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    ole = ctypes.WinDLL('ole32', use_last_error=True)
    query = shell.SHGetKnownFolderPath
    query.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE,
                      ctypes.POINTER(ctypes.c_void_p)]
    query.restype = ctypes.c_long
    release = ole.CoTaskMemFree
    release.argtypes = [ctypes.c_void_p]
    release.restype = None
    allocated = ctypes.c_void_p()
    try:
        # No KF_FLAG_CREATE: resolving a destination must never create it.
        result = query(ctypes.byref(folder_id), 0, None, ctypes.byref(allocated))
        if result != 0 or not allocated.value:
            raise OSError(f'无法读取系统文档目录（0x{result & 0xffffffff:08X}），请手动选择保存位置。')
        path = ctypes.wstring_at(allocated.value)
        if not path:
            raise OSError('系统文档目录为空，请手动选择保存位置。')
        return Path(path)
    finally:
        if allocated.value:
            release(allocated)


def default_output_directory(today=None):
    day = local_date() if today is None else today
    return documents_directory() / day.isoformat()


def resolve_output_directory(output_dir=None, today=None):
    if output_dir is not None:
        return Path(output_dir).expanduser().resolve()
    return default_output_directory(today=today)
