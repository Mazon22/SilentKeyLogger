"""
Keyboard and mouse tracking powered by pynput.

Architecture:
- The mouse listener always stays alive while the app is running, so XButton1
  can toggle tracking at any moment.
- The keyboard listener is enabled only while tracking is active.
"""

import ctypes
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from pynput import keyboard, mouse
from pynput.keyboard import Key, KeyCode
from pynput.mouse import Button


MODIFIER_KEYS = {
    Key.alt,
    Key.alt_l,
    Key.alt_r,
    Key.alt_gr,
    Key.ctrl,
    Key.ctrl_l,
    Key.ctrl_r,
    Key.shift,
    Key.shift_l,
    Key.shift_r,
    Key.cmd,
    Key.cmd_l,
    Key.cmd_r,
}

MODIFIER_NAME_MAP = {
    Key.alt: "alt",
    Key.alt_l: "alt",
    Key.alt_r: "alt",
    Key.alt_gr: "alt_gr",
    Key.ctrl: "ctrl",
    Key.ctrl_l: "ctrl",
    Key.ctrl_r: "ctrl",
    Key.shift: "shift",
    Key.shift_l: "shift",
    Key.shift_r: "shift",
    Key.cmd: "win",
    Key.cmd_l: "win",
    Key.cmd_r: "win",
}

MODIFIER_ORDER = ("ctrl", "alt", "alt_gr", "win", "shift")

SPECIAL_KEY_NAMES = {
    "caps_lock": "caps_lock",
    "enter": "enter",
    "esc": "esc",
    "space": "space",
    "tab": "tab",
    "backspace": "backspace",
    "delete": "delete",
    "insert": "insert",
    "home": "home",
    "end": "end",
    "page_up": "page_up",
    "page_down": "page_down",
    "left": "left",
    "right": "right",
    "up": "up",
    "down": "down",
    "menu": "menu",
    "pause": "pause",
    "print_screen": "print_screen",
    "scroll_lock": "scroll_lock",
    "num_lock": "num_lock",
}

VK_NAME_MAP = {
    44: "print_screen",
    91: "win",
    92: "win",
    93: "menu",
    160: "shift",
    161: "shift",
    162: "ctrl",
    163: "ctrl",
    164: "alt",
    165: "alt",
}

IS_WINDOWS = sys.platform.startswith("win")
HKL = getattr(wintypes, "HKL", wintypes.HANDLE)

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14
VK_LCONTROL = 0xA2
VK_RMENU = 0xA5
MAPVK_VK_TO_VSC = 0

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
    user32.GetKeyboardLayout.restype = HKL
    user32.GetKeyState.argtypes = [ctypes.c_int]
    user32.GetKeyState.restype = wintypes.SHORT
    user32.MapVirtualKeyExW.argtypes = [wintypes.UINT, wintypes.UINT, HKL]
    user32.MapVirtualKeyExW.restype = wintypes.UINT
    user32.ToUnicodeEx.argtypes = [
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_ubyte),
        wintypes.LPWSTR,
        ctypes.c_int,
        wintypes.UINT,
        HKL,
    ]
    user32.ToUnicodeEx.restype = ctypes.c_int


def _vk_display_name(vk: int | None) -> str:
    """Return a readable key name for a virtual-key code."""
    if vk is None:
        return "<unknown>"

    if vk in VK_NAME_MAP:
        return VK_NAME_MAP[vk]

    if 48 <= vk <= 57 or 65 <= vk <= 90:
        return chr(vk).lower()

    if 112 <= vk <= 123:
        return f"f{vk - 111}"

    if 96 <= vk <= 105:
        return f"num{vk - 96}"

    return f"<vk:{vk}>"


def _foreground_keyboard_layout():
    """Return the active keyboard layout for the foreground window."""
    if not IS_WINDOWS:
        return None

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return user32.GetKeyboardLayout(0)

    process_id = wintypes.DWORD()
    thread_id = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
    return user32.GetKeyboardLayout(thread_id)


def _build_keyboard_state(active_modifiers: set[str]):
    """Build a keyboard-state array for ToUnicodeEx using current modifiers."""
    state = (ctypes.c_ubyte * 256)()

    if IS_WINDOWS and user32.GetKeyState(VK_CAPITAL) & 0x0001:
        state[VK_CAPITAL] = 0x01

    if "shift" in active_modifiers:
        state[VK_SHIFT] = 0x80

    if "alt_gr" in active_modifiers:
        state[VK_CONTROL] = 0x80
        state[VK_LCONTROL] = 0x80
        state[VK_MENU] = 0x80
        state[VK_RMENU] = 0x80

    return state


def _translated_vk_name(vk: int | None, active_modifiers: set[str]) -> str | None:
    """Translate a virtual key to a printable character using active layout/state."""
    if not IS_WINDOWS or vk is None:
        return None

    layout = _foreground_keyboard_layout()
    if layout is None:
        return None

    state = _build_keyboard_state(active_modifiers)
    scan_code = user32.MapVirtualKeyExW(vk, MAPVK_VK_TO_VSC, layout)
    buffer = ctypes.create_unicode_buffer(8)
    result = user32.ToUnicodeEx(vk, scan_code, state, buffer, len(buffer), 0, layout)

    if result == 0:
        return None

    if result < 0:
        text = buffer.value[:1]
    else:
        text = buffer.value[:result]

    text = text.replace("\x00", "")
    if not text:
        return None

    if text == " ":
        return "space"

    if text.isprintable() and not text.isspace():
        return text

    return None


def _key_display_name(key, active_modifiers: set[str] | None = None) -> str:
    """Return the most readable name for the key."""
    active_modifiers = active_modifiers or set()

    if isinstance(key, Key):
        if key in MODIFIER_NAME_MAP:
            return MODIFIER_NAME_MAP[key]

        key_name = key.name or key._name_ or str(key)
        if key_name in SPECIAL_KEY_NAMES:
            return SPECIAL_KEY_NAMES[key_name]

        vk = getattr(getattr(key, "value", None), "vk", None)
        translated = _translated_vk_name(vk, active_modifiers)
        if translated:
            return translated

        return _vk_display_name(vk) if vk is not None else key_name

    if isinstance(key, KeyCode):
        translated = _translated_vk_name(key.vk, active_modifiers)
        if translated:
            return translated

        if key.char:
            if key.char == " ":
                return "space"
            if key.char.isprintable() and not key.char.isspace():
                return key.char
        return _vk_display_name(key.vk)

    return str(key)


def _key_token(key) -> str:
    """Return a stable token used to track currently pressed physical keys."""
    if isinstance(key, Key):
        return f"key:{key.name or key._name_ or str(key)}"

    if isinstance(key, KeyCode):
        if key.vk is not None:
            return f"vk:{key.vk}"
        if key.char is not None:
            return f"char:{repr(key.char)}"

    return str(key)


def _modifier_name(key) -> str | None:
    """Return the canonical modifier name or None."""
    if isinstance(key, Key):
        return MODIFIER_NAME_MAP.get(key)
    return None


def _mouse_button_name(button) -> str:
    """Readable mouse button name."""
    names = {
        Button.left: "LMB",
        Button.right: "RMB",
        Button.middle: "MMB",
        Button.x1: "XButton1 (back)",
        Button.x2: "XButton2 (forward)",
    }
    return names.get(button, str(button))


class KeyTracker(QObject):
    """
    Track keyboard and mouse activity.

    XButton1 toggles keyboard tracking.
    """

    key_pressed = Signal(str)
    tracking_started = Signal()
    tracking_stopped = Signal()
    error_occurred = Signal(str)

    def __init__(self):
        super().__init__()
        self._is_tracking = False
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()

        self._kbd_listener: keyboard.Listener | None = None
        self._ms_listener: mouse.Listener | None = None

        self._pressed_tokens: set[str] = set()
        self._modifier_counts: dict[str, int] = {}
        self._used_modifiers: set[str] = set()

        self._last_toggle_time = 0.0
        self._toggle_debounce = 0.3

    def start(self) -> None:
        """Start the app-level mouse listener."""
        try:
            self._ms_listener = mouse.Listener(on_click=self._on_mouse_click)
            self._ms_listener.start()
        except Exception as exc:
            self.error_occurred.emit(f"Mouse startup error: {exc}")

    def stop(self) -> None:
        """Fully stop listeners when the app exits."""
        self._stop_tracking_internal()
        if self._ms_listener:
            self._ms_listener.stop()
            self._ms_listener = None

    def start_tracking(self) -> None:
        with self._lock:
            if self._is_tracking:
                return
            self._start_tracking_internal()

    def stop_tracking(self) -> None:
        with self._lock:
            if not self._is_tracking:
                return
            self._stop_tracking_internal()

    def toggle_tracking(self) -> None:
        if self._is_tracking:
            self.stop_tracking()
        else:
            self.start_tracking()

    def is_tracking(self) -> bool:
        return self._is_tracking

    def _start_tracking_internal(self) -> None:
        """Start the keyboard listener."""
        try:
            self._reset_keyboard_state()
            self._kbd_listener = keyboard.Listener(
                on_press=self._on_key_press,
                on_release=self._on_key_release,
                suppress=False,
            )
            self._kbd_listener.start()
            self._is_tracking = True
            self.tracking_started.emit()
        except Exception as exc:
            self.error_occurred.emit(f"Keyboard startup error: {exc}")

    def _stop_tracking_internal(self) -> None:
        """Stop the keyboard listener."""
        self._reset_keyboard_state()
        if self._kbd_listener:
            self._kbd_listener.stop()
            self._kbd_listener = None
        self._is_tracking = False
        self.tracking_stopped.emit()

    def _reset_keyboard_state(self) -> None:
        """Drop all pressed-key state when tracking restarts/stops."""
        with self._state_lock:
            self._pressed_tokens.clear()
            self._modifier_counts.clear()
            self._used_modifiers.clear()

    def _emit_key_entry(self, label: str) -> None:
        """Emit a formatted keyboard log row."""
        ts = datetime.now().strftime("%H:%M:%S")
        self.key_pressed.emit(f"[{ts}] KEY {label}")

    def _active_modifiers(self) -> list[str]:
        """Return currently held modifiers in a stable display order."""
        return [name for name in MODIFIER_ORDER if self._modifier_counts.get(name, 0) > 0]

    def _on_key_press(self, key) -> None:
        """Keyboard press callback from pynput."""
        token = _key_token(key)
        modifier = _modifier_name(key)

        with self._state_lock:
            is_repeat = token in self._pressed_tokens

            if modifier:
                if is_repeat:
                    return
                self._pressed_tokens.add(token)
                self._modifier_counts[modifier] = self._modifier_counts.get(modifier, 0) + 1
                return

            active_modifiers = self._active_modifiers()
            display_name = _key_display_name(key, set(active_modifiers))

            if is_repeat:
                if active_modifiers:
                    return
                self._emit_key_entry(display_name)
                return

            self._pressed_tokens.add(token)

            if active_modifiers:
                self._used_modifiers.update(active_modifiers)
                combo = " + ".join([*active_modifiers, display_name])
                self._emit_key_entry(combo)
                return

            self._emit_key_entry(display_name)

    def _on_key_release(self, key) -> None:
        """Keyboard release callback from pynput."""
        token = _key_token(key)
        modifier = _modifier_name(key)

        with self._state_lock:
            self._pressed_tokens.discard(token)

            if not modifier:
                return

            current_count = self._modifier_counts.get(modifier, 0)
            if current_count <= 1:
                self._modifier_counts.pop(modifier, None)
                self._used_modifiers.discard(modifier)
                return

            self._modifier_counts[modifier] = current_count - 1

    def _on_mouse_click(self, x, y, button, pressed) -> None:
        """
        Mouse click callback.

        XButton1 toggles tracking.
        Other mouse clicks are logged only while tracking is active.
        """
        if not pressed:
            return

        if button == Button.x1:
            now = time.monotonic()
            if now - self._last_toggle_time < self._toggle_debounce:
                return
            self._last_toggle_time = now
            self.toggle_tracking()
            return

        if self._is_tracking:
            display = _mouse_button_name(button)
            ts = datetime.now().strftime("%H:%M:%S")
            self.key_pressed.emit(f"[{ts}] MOUSE {display} ({x}, {y})")
