"""Ordinary Windows scan-code input and physical-key capture."""

import ctypes as C
import os
import sys

from engine import Key

WORD = C.c_uint16
DWORD = C.c_uint32
LONG = C.c_int32
ULONG_PTR = C.c_size_t

# Low-level keyboard event constants (used by the existing pynput hook).
KEY_DOWN_MESSAGES = (0x0100, 0x0104)
KEY_UP_MESSAGES = (0x0101, 0x0105)
VK_F6 = 0x75
LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10
LLKHF_LOWER_IL_INJECTED = 0x02


class MOUSEINPUT(C.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("mouseData", DWORD),
                ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(C.Structure):
    _fields_ = [("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD),
                ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(C.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]


class INPUTUNION(C.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(C.Structure):
    _fields_ = [("type", DWORD), ("u", INPUTUNION)]


class HotkeyRouter:
    """Route F6 once per physical press; capture only while explicitly armed."""

    def __init__(self):
        self.f6_held = False

    def route(self, message, vk, scan, flags, capture_token=None):
        # Ignore synthetic input (including our own generated key presses).
        if flags & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED):
            return None
        if message in KEY_UP_MESSAGES:
            if vk == VK_F6:
                self.f6_held = False
            return None
        if message not in KEY_DOWN_MESSAGES:
            return None
        if vk == VK_F6:
            if self.f6_held:
                return None
            self.f6_held = True
            if capture_token is None:
                return ("toggle",)
        if capture_token is not None:
            return ("capture", capture_token, vk, scan, bool(flags & LLKHF_EXTENDED))
        return None


class WindowsBackend:
    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("Live output is available on Windows only.")
        self.user32 = C.WinDLL("user32", use_last_error=True)
        self.user32.SendInput.argtypes = [C.c_uint, C.POINTER(INPUT), C.c_int]
        self.user32.SendInput.restype = C.c_uint
        self.user32.GetForegroundWindow.argtypes = []
        self.user32.GetForegroundWindow.restype = C.c_void_p
        self.user32.GetWindowThreadProcessId.argtypes = [C.c_void_p, C.POINTER(DWORD)]
        self.user32.GetWindowThreadProcessId.restype = DWORD
        self.user32.GetKeyNameTextW.argtypes = [LONG, C.POINTER(C.c_wchar), C.c_int]
        self.user32.GetKeyNameTextW.restype = C.c_int

    def foreground(self):
        return self.user32.GetForegroundWindow()

    def _window_pid(self, hwnd):
        pid = DWORD()
        if not hwnd or not self.user32.GetWindowThreadProcessId(hwnd, C.byref(pid)):
            return None
        return pid.value

    def own_foreground(self):
        return self._window_pid(self.foreground()) == os.getpid()

    def captured_key(self, vk, scan, extended):
        if vk == VK_F6 or (scan == 0x40 and not extended):
            raise ValueError("F6 is reserved for Start / Stop. Choose another key.")
        if vk in (0x13, 0x2C) or not 0 < scan <= 0xFF:
            raise ValueError("This special key is not supported. Choose another key.")
        buffer = C.create_unicode_buffer(128)
        lparam = (scan << 16) | (int(extended) << 24)
        result = self.user32.GetKeyNameTextW(lparam, buffer, len(buffer))
        name = buffer.value if result else f"Scan 0x{scan:02X}" + (" (E0)" if extended else "")
        return Key(scan, extended, name)

    @staticmethod
    def input_event(key, release):
        event = INPUT()
        event.type = 1  # INPUT_KEYBOARD
        # KEYEVENTF_SCANCODE, optionally EXTENDEDKEY and KEYUP.
        flags = 0x0008 | (0x0001 if key.extended else 0) | (0x0002 if release else 0)
        event.u.ki = KEYBDINPUT(0, key.scan_code, flags, 0, 0)
        return event

    def _send(self, key, release):
        event = self.input_event(key, release)
        C.set_last_error(0)
        if self.user32.SendInput(1, C.byref(event), C.sizeof(INPUT)) != 1:
            raise RuntimeError(f"Windows rejected input (error {C.get_last_error()}).")

    def down(self, key):
        self._send(key, False)

    def up(self, key):
        self._send(key, True)
