"""Ordinary Windows scan-code input and the physical F6 hotkey."""

import ctypes as C
import sys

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
    """Route F6 once per physical press."""

    def __init__(self):
        self.f6_held = False

    def route(self, message, vk, scan, flags):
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
            return ("toggle",)
        return None


class WindowsBackend:
    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("Live output is available on Windows only.")
        self.user32 = C.WinDLL("user32", use_last_error=True)
        self.user32.SendInput.argtypes = [C.c_uint, C.POINTER(INPUT), C.c_int]
        self.user32.SendInput.restype = C.c_uint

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
