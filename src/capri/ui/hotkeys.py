"""Global hotkeys on Windows via the documented ``RegisterHotKey`` API.

Hotkeys are registered to the main window's HWND, so ``WM_HOTKEY`` arrives in
``MainWindow.nativeEvent``. No keyboard hooks are installed and no keystrokes
are observed other than the registered combinations.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Callable

log = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_NAMED_KEYS = {
    "SPACE": 0x20, "ESC": 0x1B, "ESCAPE": 0x1B, "ENTER": 0x0D, "TAB": 0x09, "BACKSPACE": 0x08, "PAUSE": 0x13,
    "HOME": 0x24, "END": 0x23, "INSERT": 0x2D, "DELETE": 0x2E, "PAGEUP": 0x21, "PAGEDOWN": 0x22,
    "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
}


def parse_hotkey(text: str) -> tuple[int, int]:
    """'Ctrl+Alt+O' → (modifiers, virtual-key code)."""
    modifiers = MOD_NOREPEAT
    key = None
    for part in (p.strip().upper() for p in text.split("+") if p.strip()):
        if part in ("CTRL", "CONTROL"):
            modifiers |= MOD_CONTROL
        elif part == "ALT":
            modifiers |= MOD_ALT
        elif part == "SHIFT":
            modifiers |= MOD_SHIFT
        elif part in ("WIN", "META", "SUPER"):
            modifiers |= MOD_WIN
        elif len(part) == 1 and part.isalnum():
            key = ord(part)
        elif part.startswith("F") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            key = 0x6F + int(part[1:])
        elif part in _NAMED_KEYS:
            key = _NAMED_KEYS[part]
        else:
            raise ValueError(f"Unknown key '{part}' in hotkey '{text}'")
    if key is None or modifiers == MOD_NOREPEAT:
        raise ValueError(f"Hotkey '{text}' needs at least one modifier and one key")
    return modifiers, key


class GlobalHotkeys:
    def __init__(self) -> None:
        self._hwnd = 0
        self._handlers: dict[int, Callable[[], None]] = {}
        self._next_id = 0xC0A0
        self.failures: list[str] = []

    @staticmethod
    def supported() -> bool:
        return sys.platform == "win32"

    def attach(self, hwnd: int) -> None:
        self._hwnd = int(hwnd)

    def register(self, combo: str, handler: Callable[[], None]) -> bool:
        if not self.supported() or not self._hwnd:
            return False
        try:
            modifiers, key = parse_hotkey(combo)
        except ValueError as exc:
            self.failures.append(str(exc))
            return False
        hotkey_id = self._next_id
        self._next_id += 1
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        if not user32.RegisterHotKey(ctypes.c_void_p(self._hwnd), hotkey_id, modifiers, key):
            self.failures.append(f"{combo} is already used by another application")
            log.warning("Could not register hotkey %s", combo)
            return False
        self._handlers[hotkey_id] = handler
        return True

    def handle_native(self, message_address: int) -> bool:
        if not self._handlers:
            return False
        from ctypes import wintypes

        msg = wintypes.MSG.from_address(message_address)
        if msg.message != WM_HOTKEY:
            return False
        handler = self._handlers.get(int(msg.wParam))
        if handler is None:
            return False
        try:
            handler()
        except Exception:
            log.exception("Hotkey handler failed")
        return True

    def unregister_all(self) -> None:
        if not self.supported() or not self._hwnd:
            return
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        for hotkey_id in list(self._handlers):
            user32.UnregisterHotKey(ctypes.c_void_p(self._hwnd), hotkey_id)
        self._handlers.clear()
