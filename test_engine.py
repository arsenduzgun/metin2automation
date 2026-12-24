"""Offline tests: simulated keyboard only, no actual input is sent."""

import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from engine import HOLD_SECONDS, Key, KeyPlan, Macro
from main import App, KeyRow, interval_text
from windows_input import (HotkeyRouter, KEY_DOWN_MESSAGES, KEY_UP_MESSAGES,
                           LLKHF_EXTENDED, LLKHF_INJECTED, VK_F6, WindowsBackend)

Z = Key(0x2C, False, "Z")
E = Key(0x12, False, "E")
F5 = Key(0x3F, False, "F5")


class FakeKeyboard:
    def __init__(self):
        self.events = []
        self.held = set()
        self.fail_release = set()
        self.fail_down = set()

    def down(self, key):
        if key in self.held:
            raise AssertionError("Duplicate key-down")
        self.held.add(key)
        self.events.append(("down", key, time.perf_counter()))
        if key in self.fail_down:
            raise OSError("Mock key-down failure")

    def up(self, key):
        if key in self.fail_release:
            raise OSError("Mock release failure")
        self.held.discard(key)
        self.events.append(("up", key, time.perf_counter()))


def wait_for(condition, timeout=3):
    end = time.perf_counter() + timeout
    while not condition():
        if time.perf_counter() >= end:
            raise AssertionError("Timed out")
        time.sleep(0.002)


class PlanTests(unittest.TestCase):
    def test_rate_conversions(self):
        self.assertAlmostEqual(KeyPlan(Z, 10, "second").interval, .1)
        self.assertEqual(KeyPlan(Z, 5, "minute").interval, 12)
        self.assertEqual(KeyPlan(Z, 12, "hour").interval, 300)
        self.assertEqual(KeyPlan(Z, 1, "hour").interval, 3600)

    def test_invalid_frequencies(self):
        for rate, unit in [(0, "second"), (-1, "minute"), (1.5, "hour"),
                           (20, "second"), (1200, "minute"), (72000, "hour"),
                           (1, "millisecond")]:
            with self.subTest(rate=rate, unit=unit), self.assertRaises(ValueError):
                KeyPlan(Z, rate, unit)
        self.assertGreater(KeyPlan(Z, 19, "second").interval, HOLD_SECONDS)

    def test_physical_key_identity(self):
        self.assertEqual(Z, Key(Z.scan_code, Z.extended, "Other display name"))
        self.assertNotEqual(Z, Key(Z.scan_code, True, "Extended"))

    def test_interval_labels(self):
        for seconds, expected in [(.1, "100 ms"), (12, "12 sec"),
                                  (300, "5 min"), (3600, "1 hr")]:
            self.assertEqual(interval_text(seconds), expected)


class MacroTests(unittest.TestCase):
    def setUp(self):
        self.keyboard = FakeKeyboard()
        self.macro = Macro(self.keyboard)

    def tearDown(self):
        self.keyboard.fail_release.clear()
        self.macro.stop()
        if self.macro.thread:
            self.macro.thread.join(2)
        self.macro.stop()
        self.assertFalse(self.macro.running)
        self.assertFalse(self.keyboard.held)

    def start(self, *plans):
        self.macro.start(plans)

    def downs(self, key):
        return [when for kind, k, when in self.keyboard.events if kind == "down" and k == key]

    def test_independent_schedules_and_fixed_hold(self):
        self.start(KeyPlan(Z, 10, "second"), KeyPlan(E, 5, "second"),
                   KeyPlan(F5, 12, "hour"))
        wait_for(lambda: len(self.downs(Z)) >= 6 and len(self.downs(E)) >= 3)
        # Let the final press complete before stopping.
        wait_for(lambda: not self.keyboard.held)
        self.macro.stop()
        self.macro.thread.join(1)
        self.assertEqual(len(self.downs(F5)), 1)  # Five-minute schedule does not block others.
        for key, interval in [(Z, .1), (E, .2)]:
            starts = self.downs(key)
            self.assertGreaterEqual(len(starts), 3)
            for first, second in zip(starts, starts[1:]):
                self.assertGreaterEqual(second-first, interval-.005)
                self.assertLess(second-first, interval+.15)
            events = [(kind, when) for kind, k, when in self.keyboard.events if k == key]
            self.assertEqual([kind for kind, _ in events], ["down", "up"] * len(starts))
            for i in range(0, len(events), 2):
                self.assertGreaterEqual(events[i+1][1]-events[i][1], HOLD_SECONDS-.005)

    def test_stop_releases_all_keys(self):
        self.start(KeyPlan(Z, 1, "hour"), KeyPlan(E, 1, "hour"))
        wait_for(lambda: self.keyboard.held == {Z, E})
        self.macro.stop()
        self.macro.thread.join(1)
        self.assertFalse(self.keyboard.held)

    def test_stop_interrupts_long_interval(self):
        self.start(KeyPlan(Z, 1, "hour"))
        wait_for(lambda: len(self.keyboard.events) == 2)
        self.macro.stop()
        self.macro.thread.join(.5)
        self.assertFalse(self.macro.running)

    def test_scheduler_has_no_foreground_dependency(self):
        # The backend offers no window/focus operations at all; it must keep
        # sending independently until an explicit stop.
        self.start(KeyPlan(Z, 10, "second"))
        wait_for(lambda: len(self.downs(Z)) >= 3)
        self.assertTrue(self.macro.running)
        self.macro.stop()
        self.macro.thread.join(1)
        self.assertFalse(self.keyboard.held)

    def test_no_overlapping_workers(self):
        self.start(KeyPlan(Z, 1, "second"))
        worker = self.macro.thread
        self.start(KeyPlan(E, 1, "second"))
        self.assertIs(worker, self.macro.thread)
        self.assertEqual(self.downs(E), [])

    def test_empty_and_duplicate_plans_rejected(self):
        with self.assertRaises(ValueError):
            self.start()
        with self.assertRaises(ValueError):
            self.start(KeyPlan(Z, 1, "second"),
                       KeyPlan(Key(Z.scan_code, False, "z"), 1, "minute"))

    def test_failed_release_can_be_retried_and_other_keys_released(self):
        self.keyboard.fail_release.add(Z)
        self.start(KeyPlan(Z, 1, "hour"), KeyPlan(E, 1, "hour"))
        wait_for(lambda: self.keyboard.held == {Z, E})
        self.macro.stop()
        self.macro.thread.join(1)
        self.assertEqual(self.macro.held, {Z})
        self.assertEqual(self.keyboard.held, {Z})
        with self.assertRaises(RuntimeError):
            self.start(KeyPlan(Z, 1, "second"))
        self.keyboard.fail_release.clear()
        self.macro.stop()
        self.assertFalse(self.macro.held)

    def test_failed_key_down_cleanup(self):
        self.keyboard.fail_down.add(E)
        self.start(KeyPlan(Z, 1, "hour"), KeyPlan(E, 1, "hour"))
        self.macro.thread.join(1)
        self.assertFalse(self.keyboard.held)
        self.assertIn("Mock key-down failure", self.macro.status)

    def test_restart_after_stop(self):
        self.start(KeyPlan(Z, 1, "hour"))
        wait_for(lambda: self.keyboard.held)
        self.macro.stop()
        self.macro.thread.join(1)
        self.start(KeyPlan(E, 1, "hour"))
        wait_for(lambda: self.keyboard.held == {E})
        self.assertEqual(len(self.downs(Z)), 1)


class HotkeyTests(unittest.TestCase):
    def setUp(self):
        self.router = HotkeyRouter()
        self.down = KEY_DOWN_MESSAGES[0]
        self.up = KEY_UP_MESSAGES[0]

    def test_f6_toggle_once_per_physical_press(self):
        self.assertEqual(self.router.route(self.down, VK_F6, 0x40, 0), ("toggle",))
        self.assertIsNone(self.router.route(self.down, VK_F6, 0x40, 0))
        self.assertIsNone(self.router.route(self.up, VK_F6, 0x40, 0))
        self.assertEqual(self.router.route(self.down, VK_F6, 0x40, 0), ("toggle",))

    def test_other_keys_are_ignored_unless_assigning(self):
        self.assertIsNone(self.router.route(self.down, 0x5A, 0x2C, 0))
        self.assertEqual(self.router.route(self.down, 0x27, 0x4D, LLKHF_EXTENDED, 12),
                         ("capture", 12, 0x27, 0x4D, True))

    def test_f6_during_capture_routes_to_reserved_key_validation(self):
        self.assertEqual(self.router.route(self.down, VK_F6, 0x40, 0, 1),
                         ("capture", 1, VK_F6, 0x40, False))

    def test_injected_input_does_not_toggle_or_capture(self):
        self.assertIsNone(self.router.route(self.down, VK_F6, 0x40, LLKHF_INJECTED))
        self.assertIsNone(self.router.route(self.down, 0x5A, 0x2C, LLKHF_INJECTED, 1))

    def test_scan_code_encoding(self):
        for key in [Z, Key(0x4D, True, "Right")]:
            for release in [True, False]:
                event = WindowsBackend.input_event(key, release)
                self.assertEqual(event.type, 1)
                self.assertEqual(event.u.ki.wVk, 0)
                self.assertEqual(event.u.ki.wScan, key.scan_code)
                expected_flags = 0x8 | (0x1 if key.extended else 0) | (0x2 if release else 0)
                self.assertEqual(event.u.ki.dwFlags, expected_flags)


class ControllerTests(unittest.TestCase):
    """Exercise the UI commands without opening Tk windows or injecting input."""

    def setUp(self):
        self.app = App.__new__(App)
        self.app.rows = []
        self.app.closing = False
        self.app.capture_dialog = None
        self.app.showing_error = False
        self.app.last_error = None
        self.app.keyboard = Mock()
        self.app.macro = Mock(running=False, held=set(), status="Stopped")
        self.app.listener = Mock()
        self.app.listener.is_alive.return_value = True
        self.app.root = Mock()
        self.app.refresh_controls = Mock()
        self.app.show_error = Mock()

    def row(self, key, enabled):
        return SimpleNamespace(
            key=key, enabled=enabled, plan=Mock(return_value=KeyPlan(key, 1, "second"))
        )

    def test_starts_empty_and_ignores_disabled_rows(self):
        with self.assertRaises(ValueError):
            self.app.enabled_plans()
        enabled = self.row(Z, True)
        disabled = self.row(E, False)
        disabled.plan.side_effect = AssertionError("Disabled plan evaluated")
        self.app.rows = [enabled, disabled]
        self.assertEqual(self.app.enabled_plans(), [KeyPlan(Z, 1, "second")])

    def test_f6_starts_immediately_without_querying_focus(self):
        self.app.rows = [self.row(Z, True), self.row(E, False)]
        self.app.toggle()
        self.app.macro.start.assert_called_once_with([KeyPlan(Z, 1, "second")])
        self.app.root.after.assert_not_called()
        self.assertEqual(self.app.keyboard.method_calls, [])

    def test_empty_or_disabled_configuration_does_not_start(self):
        self.app.toggle()
        self.app.rows = [self.row(Z, False)]
        self.app.toggle()
        self.app.macro.start.assert_not_called()

    def test_f6_again_stops_running_macro(self):
        self.app.macro.running = True
        self.app.toggle()
        self.app.macro.stop.assert_called_once()
        self.app.macro.start.assert_not_called()

    def test_running_configuration_cannot_add_or_remove(self):
        row = self.row(Z, True)
        row.destroy = Mock()
        self.app.rows = [row]
        self.app.macro.running = True
        self.assertTrue(self.app.locked)
        self.app.choose_key()
        self.app.remove_row(row)
        self.assertEqual(self.app.rows, [row])
        row.destroy.assert_not_called()

    def test_row_assignment_and_switch_are_guarded_while_running(self):
        row = KeyRow.__new__(KeyRow)
        row.app = self.app
        row.key = Z
        row.enabled = True
        row.key_button = Mock()
        row.switch = Mock()
        self.app.macro.running = True
        row.assign_key(E)
        row.toggle_enabled()
        self.assertEqual(row.key, Z)
        self.assertTrue(row.enabled)
        row.key_button.configure.assert_not_called()
        row.switch.configure.assert_not_called()

    def test_row_edit_controls_lock_and_unlock(self):
        row = KeyRow.__new__(KeyRow)
        for name in ("key_button", "rate_entry", "switch", "remove", "unit_box"):
            setattr(row, name, Mock())
        row.set_locked(True)
        for widget in (row.key_button, row.rate_entry, row.switch, row.remove, row.unit_box):
            widget.configure.assert_called_with(state="disabled")
        row.set_locked(False)
        for widget in (row.key_button, row.rate_entry, row.switch, row.remove):
            widget.configure.assert_called_with(state="normal")
        row.unit_box.configure.assert_called_with(state="readonly")

    def test_stale_selection_is_reverted_during_run(self):
        row = KeyRow.__new__(KeyRow)
        row.app = self.app
        row.restoring = False
        row.last_rate = "10"
        row.last_unit = "second"
        row.rate, row.unit = Mock(), Mock()
        row.rate.get.return_value = "999"
        row.unit.get.return_value = "hour"
        row.update_preview = Mock()
        self.app.macro.running = True
        row.changed()
        row.rate.set.assert_called_once_with("10")
        row.unit.set.assert_called_once_with("second")
        row.update_preview.assert_not_called()

    def test_footer_buttons_and_rows_are_locked_while_running(self):
        self.app.add_button, self.app.toggle_button = Mock(), Mock()
        self.app.rows = [self.row(Z, True)]
        self.app.rows[0].set_locked = Mock()
        self.app.macro.running = True
        App.refresh_controls(self.app)
        self.app.add_button.configure.assert_called_once_with(state="disabled")
        self.app.rows[0].set_locked.assert_called_once_with(True)
        self.assertEqual(self.app.toggle_button.configure.call_args.kwargs["state"], "normal")
        self.assertIn("Stop", self.app.toggle_button.configure.call_args.kwargs["text"])
        self.app.macro.running = False
        App.refresh_controls(self.app)
        self.app.add_button.configure.assert_called_with(state="normal")
        self.app.rows[0].set_locked.assert_called_with(False)
        self.assertIn("Start", self.app.toggle_button.configure.call_args.kwargs["text"])


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.app = App.__new__(App)
        self.app.scroll_job = None
        self.app.scroll_to_end = False
        self.app.canvas, self.app.table, self.app.scrollbar = Mock(), Mock(), Mock()
        self.app.canvas.winfo_width.return_value = 600
        self.app.canvas.winfo_height.return_value = 200

    def test_no_scroll_if_content_fits_or_exactly_matches_viewport(self):
        for height in (100, 200):
            self.app.table.winfo_reqheight.return_value = height
            self.app.sync_scroll()
            self.assertFalse(self.app.scrollable)
            self.app.canvas.configure.assert_called_with(scrollregion=(0, 0, 600, 200))
            self.app.canvas.yview_moveto.assert_called_with(0)
            self.app.scrollbar.grid_remove.assert_called()
            self.assertEqual(self.app.scroll(SimpleNamespace(delta=-120)), "break")
            self.app.canvas.yview_scroll.assert_not_called()

    def test_scroll_only_with_overflow_and_show_last_added_row(self):
        self.app.table.winfo_reqheight.return_value = 460
        self.app.scroll_to_end = True
        self.app.sync_scroll()
        self.assertTrue(self.app.scrollable)
        self.app.canvas.configure.assert_called_with(scrollregion=(0, 0, 600, 460))
        self.app.scrollbar.grid.assert_called_once()
        self.app.canvas.yview_moveto.assert_called_once_with(1)
        self.app.scroll(SimpleNamespace(delta=-120))
        self.app.canvas.yview_scroll.assert_called_once_with(42, "units")
        self.app.table.winfo_reqheight.return_value = 100
        self.app.sync_scroll()
        self.assertFalse(self.app.scrollable)
        self.app.canvas.yview_moveto.assert_called_with(0)
        self.app.scrollbar.grid_remove.assert_called_once()

    def test_window_minimum_reserves_footer_height_on_high_dpi(self):
        self.app.root, self.app.header, self.app.footer = Mock(), Mock(), Mock()
        self.app.root.winfo_screenwidth.return_value = 800
        self.app.root.winfo_screenheight.return_value = 600
        self.app.header.winfo_reqheight.return_value = 60
        self.app.footer.winfo_reqheight.return_value = 90
        self.app.footer.winfo_reqwidth.return_value = 440
        self.app.table.winfo_reqheight.return_value = 160
        self.app.configure_window_size()
        self.app.root.minsize.assert_called_once_with(650, 354)
        self.app.root.geometry.assert_called_once_with("760x390")


    def test_short_screen_sacrifices_list_space_not_footer(self):
        self.app.root, self.app.header, self.app.footer = Mock(), Mock(), Mock()
        self.app.root.winfo_screenwidth.return_value = 640
        self.app.root.winfo_screenheight.return_value = 330
        self.app.header.winfo_reqheight.return_value = 45
        self.app.footer.winfo_reqheight.return_value = 65
        self.app.footer.winfo_reqwidth.return_value = 300
        self.app.table.winfo_reqheight.return_value = 170
        self.app.configure_window_size()
        self.app.root.minsize.assert_called_once_with(608, 230)
        self.app.root.geometry.assert_called_once_with("608x230")


if __name__ == "__main__":
    unittest.main(verbosity=2)
