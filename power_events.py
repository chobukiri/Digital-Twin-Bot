# power_events.py
"""Tell the bot when Windows is about to sleep or shut down, so it can say so in Discord first.

A windowless program (pythonw) gets no console events, so this creates one hidden window in a
background thread. Windows sends every top-level window:
  * WM_POWERBROADCAST / PBT_APMSUSPEND  - the PC is going to sleep or hibernate
  * WM_QUERYENDSESSION                  - the user is logging off, or the PC is shutting down
`on_event("sleep" | "shutdown")` is called in that thread and may block for a few seconds while
the bot posts its notice. A sleep that this misses is still caught afterwards by the bot's
clock-jump check (see main_bot._status_loop).
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Callable

logger = logging.getLogger(__name__)

WM_POWERBROADCAST = 0x0218
PBT_APMSUSPEND = 0x0004
WM_QUERYENDSESSION = 0x0011

_window: dict = {}  # hwnd, and references that must stay alive while the window exists


def start(on_event: Callable[[str], None]) -> bool:
    """Start listening (Windows only). Returns False where it is not supported."""
    if sys.platform != "win32" or _window:
        return False
    ready = threading.Event()
    thread = threading.Thread(target=_run, args=(on_event, ready), name="power-events", daemon=True)
    thread.start()
    ready.wait(5)
    return bool(_window.get("hwnd"))


def hwnd() -> int | None:
    return _window.get("hwnd")


def _run(on_event: Callable[[str], None], ready: threading.Event) -> None:
    from ctypes import wintypes

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
            ]

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user32.RegisterClassW.restype = wintypes.ATOM
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = LRESULT
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        def wndproc(hwnd, msg, wparam, lparam):
            try:
                if msg == WM_POWERBROADCAST and wparam == PBT_APMSUSPEND:
                    on_event("sleep")
                    return 1
                if msg == WM_QUERYENDSESSION:
                    on_event("shutdown")
                    return 1  # allow the shutdown; we only wanted the chance to say goodbye
            except Exception:
                logger.exception("Power event handler failed")
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        proc = WNDPROC(wndproc)
        hinstance = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = proc
        wc.hInstance = hinstance
        wc.lpszClassName = "DigitalTwinBotPowerWatcher"
        if not user32.RegisterClassW(ctypes.byref(wc)):
            raise OSError(ctypes.get_last_error(), "RegisterClassW failed")
        # A normal (never shown) top-level window: message-only windows don't get these broadcasts.
        window = user32.CreateWindowExW(0, wc.lpszClassName, "Digital Twin bot", 0,
                                        0, 0, 0, 0, None, None, hinstance, None)
        if not window:
            raise OSError(ctypes.get_last_error(), "CreateWindowExW failed")
        _window.update(hwnd=window, proc=proc, wc=wc)
    except Exception:
        logger.exception("Could not watch for sleep/shutdown")
        ready.set()
        return
    ready.set()
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
