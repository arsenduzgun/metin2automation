"""Independent, interruptible key schedules; no platform-specific dependencies."""

from dataclasses import dataclass, field
import random
import threading
import time

HOLD_SECONDS = 0.060
JITTER_MS = 10
UNIT_SECONDS = {"second": 1, "minute": 60, "hour": 3600}
MAX_PRESSES = {"second": 8, "minute": 60, "hour": 60}


@dataclass(frozen=True)
class Key:
    """A physical Windows scan code; its display name is not its identity."""

    scan_code: int
    extended: bool
    name: str = field(compare=False)

    def __post_init__(self):
        if not 0 < self.scan_code <= 0xFF:
            raise ValueError("Unsupported keyboard scan code.")


# Standard Windows scan codes for the permanent rows (top-row digits).
FIXED_KEYS = (
    Key(0x2C, False, "Z"),
    Key(0x02, False, "1"),
    Key(0x03, False, "2"),
    Key(0x04, False, "3"),
    Key(0x05, False, "4"),
    Key(0x3B, False, "F1"),
    Key(0x3C, False, "F2"),
    Key(0x3D, False, "F3"),
    Key(0x3E, False, "F4"),
)


def valid_rate(text, unit):
    """Accept only ASCII decimal integers within the selected unit's range."""
    return (unit in MAX_PRESSES and bool(text) and text.isascii()
            and text.isdecimal() and len(text) <= 2
            and 1 <= int(text) <= MAX_PRESSES[unit])


@dataclass(frozen=True)
class KeyPlan:
    key: Key
    presses: int
    unit: str

    def __post_init__(self):
        if self.unit not in UNIT_SECONDS:
            raise ValueError("Choose second, minute or hour.")
        limit = MAX_PRESSES[self.unit]
        if type(self.presses) is not int or not 1 <= self.presses <= limit:
            raise ValueError(f"Enter a whole number from 1 to {limit} per {self.unit}.")

    @property
    def interval(self):
        """Seconds from one key-down to the next, including key hold."""
        return UNIT_SECONDS[self.unit] / self.presses


def cycle_timing(interval, randint=None):
    """Return (hold, wait) in seconds with independent ±10 ms offsets."""
    if randint is None:
        randint = random.randint
    frequency_offset = randint(-JITTER_MS, JITTER_MS) / 1000
    hold_offset = randint(-JITTER_MS, JITTER_MS) / 1000
    return HOLD_SECONDS + hold_offset, interval + frequency_offset - HOLD_SECONDS


class Macro:
    def __init__(self, keyboard):
        self.keyboard = keyboard
        self.stop_event = threading.Event()
        self.thread = None
        self.held = set()
        self.status = "Stopped"

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, plans):
        """Start one scheduler with a snapshot of the enabled key plans."""
        if self.running:
            return
        if self.held:
            raise RuntimeError("Previous key release failed. Stop again to retry.")
        plans = tuple(plans)
        if not plans:
            raise ValueError("Enable at least one key before starting.")
        if len({plan.key for plan in plans}) != len(plans):
            raise ValueError("The same physical key cannot have multiple schedules.")
        self.stop_event.clear()
        self.status = "Running"
        self.thread = threading.Thread(
            target=self._run, args=(plans,), daemon=True
        )
        try:
            self.thread.start()
        except Exception:
            self.status = "Stopped"
            raise

    def stop(self):
        """Interrupt all waits; retry failed key releases if already stopped."""
        self.stop_event.set()
        if not self.running and self.held:
            try:
                self._release_all()
                self.status = "Stopped"
            except Exception as error:
                self.status = f"Release failed: {error}"

    def _release(self, key):
        if key not in self.held:
            return
        error = None
        for _ in range(3):
            try:
                self.keyboard.up(key)
                self.held.remove(key)
                return
            except Exception as exc:
                error = exc
        raise RuntimeError(f"Could not release {key.name}: {error}")

    def _release_all(self):
        """A failed release must not prevent trying to release other keys."""
        errors = []
        for key in tuple(self.held):
            try:
                self._release(key)
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError("; ".join(errors))

    def _run(self, plans):
        intervals = {plan.key: plan.interval for plan in plans}
        next_down = dict.fromkeys(intervals, time.perf_counter())
        release_at = {}
        waits = {}

        try:
            while not self.stop_event.is_set():
                # Release all due keys first. Other keys can be held concurrently.
                for key, deadline in tuple(release_at.items()):
                    if time.perf_counter() >= deadline:
                        self._release(key)
                        del release_at[key]
                        # The full randomized wait begins after release.
                        next_down[key] = time.perf_counter() + waits.pop(key)

                for key, interval in intervals.items():
                    if self.stop_event.is_set():
                        break
                    if key in self.held or time.perf_counter() < next_down[key]:
                        continue
                    hold, wait = cycle_timing(interval)
                    # Mark for cleanup even if the input operation raises.
                    self.held.add(key)
                    self.keyboard.down(key)
                    pressed_at = time.perf_counter()
                    release_at[key] = pressed_at + hold
                    waits[key] = wait

                if self.stop_event.is_set():
                    break
                deadlines = list(release_at.values())
                deadlines.extend(deadline for key, deadline in next_down.items()
                                 if key not in self.held)
                remaining = min(deadlines) - time.perf_counter()
                self.stop_event.wait(max(0, remaining))

            self.status = "Stopped"
        except Exception as error:
            self.status = f"Error: {error}"
        finally:
            try:
                self._release_all()
            except Exception as error:
                self.status = f"Release failed: {error}"
