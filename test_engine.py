"""Offline tests: simulated keyboard only, no actual input is sent."""

import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from contextlib import ExitStack

from engine import (FIXED_KEYS, HOLD_SECONDS, MAX_PRESSES, Key, KeyPlan, Macro,
                    cycle_timing, valid_rate)
from main import App, KeyRow, interval_text
from windows_input import (HotkeyRouter, KEY_DOWN_MESSAGES, KEY_UP_MESSAGES,
                           LLKHF_INJECTED, VK_F6, WindowsBackend)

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
        self.assertAlmostEqual(KeyPlan(Z, 8, "second").interval, .125)
        self.assertEqual(KeyPlan(Z, 5, "minute").interval, 12)
        self.assertEqual(KeyPlan(Z, 12, "hour").interval, 300)
        self.assertEqual(KeyPlan(Z, 1, "hour").interval, 3600)

    def test_invalid_frequencies(self):
        for rate, unit in [(0, "second"), (-1, "minute"), (1.5, "hour"),
                           (20, "second"), (1200, "minute"), (72000, "hour"),
                           (1, "millisecond")]:
            with self.subTest(rate=rate, unit=unit), self.assertRaises(ValueError):
                KeyPlan(Z, rate, unit)
        self.assertGreater(KeyPlan(Z, 8, "second").interval, HOLD_SECONDS)

    def test_fixed_keys_and_scan_codes(self):
        self.assertEqual([k.name for k in FIXED_KEYS], ["Z", "1", "2", "3", "4", "F1", "F2", "F3", "F4"])
        self.assertEqual([k.scan_code for k in FIXED_KEYS], [0x2C, 2, 3, 4, 5, 0x3B, 0x3C, 0x3D, 0x3E])
        self.assertTrue(all(not k.extended for k in FIXED_KEYS))

    def test_every_unit_bound_and_integer_validation(self):
        for unit, limit in MAX_PRESSES.items():
            for n in range(1, limit+1):
                self.assertTrue(valid_rate(str(n), unit))
                KeyPlan(Z, n, unit)
            for n in (0, -1, limit+1, 1.5, True, "1"):
                with self.subTest(unit=unit, n=n), self.assertRaises(ValueError):
                    KeyPlan(Z, n, unit)
            for raw in ("", "0", "-1", "+1", "1.0", "1e0", " 1", "١", str(limit+1)):
                self.assertFalse(valid_rate(raw, unit))

    def test_randomizer_examples_and_extremes(self):
        for unit, limit in MAX_PRESSES.items():
            for count in range(1, limit+1):
                interval = KeyPlan(Z, count, unit).interval
                for frequency, duration in [(-10,-10), (10,10), (-10,10), (10,-10), (-3,4)]:
                    rng = Mock(side_effect=[frequency, duration])
                    hold, wait = cycle_timing(interval, rng)
                    self.assertAlmostEqual(hold, (60+duration)/1000)
                    self.assertAlmostEqual(wait, interval+(frequency-60)/1000)
                    self.assertAlmostEqual(hold+wait, interval+(frequency+duration)/1000)
                    self.assertGreater(wait, 0)
                    self.assertEqual([c.args for c in rng.call_args_list], [(-10,10),(-10,10)])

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

    def test_independent_schedules_and_randomized_hold(self):
        self.start(KeyPlan(Z, 8, "second"), KeyPlan(E, 5, "second"),
                   KeyPlan(F5, 12, "hour"))
        wait_for(lambda: len(self.downs(Z)) >= 6 and len(self.downs(E)) >= 3)
        # Let the final press complete before stopping.
        wait_for(lambda: not self.keyboard.held)
        self.macro.stop()
        self.macro.thread.join(1)
        self.assertEqual(len(self.downs(F5)), 1)  # Five-minute schedule does not block others.
        for key, interval in [(Z, .125), (E, .2)]:
            starts = self.downs(key)
            self.assertGreaterEqual(len(starts), 3)
            for first, second in zip(starts, starts[1:]):
                self.assertGreaterEqual(second-first, interval-.025)
                self.assertLess(second-first, interval+.15)
            events = [(kind, when) for kind, k, when in self.keyboard.events if k == key]
            self.assertEqual([kind for kind, _ in events], ["down", "up"] * len(starts))
            for i in range(0, len(events), 2):
                self.assertGreaterEqual(events[i+1][1]-events[i][1], HOLD_SECONDS-.015)

    def test_scheduler_draws_new_offsets_for_every_press(self):
        with patch("engine.random.randint", side_effect=[-10, -10, 10, 10, -3, 4] * 10) as rng:
            self.start(KeyPlan(Z, 5, "second"))
            wait_for(lambda: len(self.keyboard.events) >= 6)
            self.macro.stop()
            self.macro.thread.join(1)
            events = self.keyboard.events[:6]
            for i, (hold, gap) in enumerate([(0.050, 0.130), (0.070, 0.150), (0.064, 0.137)]):
                self.assertAlmostEqual(events[2*i+1][2] - events[2*i][2], hold, delta=.04)
                if i < 2:
                    self.assertAlmostEqual(events[2*i+2][2] - events[2*i+1][2], gap, delta=.04)
            self.assertGreaterEqual(rng.call_count, 6)
            self.assertTrue(all(call.args == (-10, 10) for call in rng.call_args_list))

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
        self.start(KeyPlan(Z, 8, "second"))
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

    def test_other_keys_are_ignored(self):
        for key in FIXED_KEYS:
            self.assertIsNone(self.router.route(self.down, 0x5A, key.scan_code, 0))

    def test_injected_input_does_not_toggle(self):
        self.assertIsNone(self.router.route(self.down, VK_F6, 0x40, LLKHF_INJECTED))
        self.assertIsNone(self.router.route(self.down, 0x5A, 0x2C, LLKHF_INJECTED))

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

    def test_fixed_rows_cannot_be_added_removed_or_reassigned(self):
        for method in ("choose_key", "capture_key", "remove_row"):
            self.assertFalse(hasattr(App, method))
        self.assertFalse(hasattr(KeyRow, "assign_key"))

    def test_row_defaults_to_off_and_uses_static_label(self):
        self.app.table = Mock()
        with patch("main.tk.StringVar", side_effect=lambda value: Mock(get=Mock(return_value=value))), \
             patch("main.tk.Label") as label, patch("main.tk.Entry"), \
             patch("main.ttk.Combobox"), patch("main.button") as button:
            row = KeyRow(self.app, Z)
            self.assertFalse(row.enabled)
            self.assertEqual(label.call_args_list[0].kwargs["text"], "Z")
            self.assertEqual(button.call_args.args[1], "Off")
            self.assertEqual(len(row.widgets), 5)

    def test_switch_is_guarded_while_running(self):
        row = KeyRow.__new__(KeyRow)
        row.app = self.app
        row.enabled = True
        row.switch = Mock()
        self.app.macro.running = True
        row.toggle_enabled()
        self.assertTrue(row.enabled)
        row.switch.configure.assert_not_called()

    def test_row_edit_controls_lock_and_unlock(self):
        row = KeyRow.__new__(KeyRow)
        for name in ("rate_entry", "switch", "unit_box"):
            setattr(row, name, Mock())
        row.set_locked(True)
        for widget in (row.rate_entry, row.switch, row.unit_box):
            widget.configure.assert_called_with(state="disabled")
        row.set_locked(False)
        for widget in (row.rate_entry, row.switch):
            widget.configure.assert_called_with(state="normal")
        row.unit_box.configure.assert_called_with(state="readonly")

    def test_clamp_rate_when_switching_to_seconds(self):
        row = KeyRow.__new__(KeyRow)
        row.app = self.app
        row.restoring = False
        row.last_rate = "60"
        row.last_unit = "minute"
        row.rate, row.unit = Mock(), Mock()
        row.rate.get.side_effect = ["60", "8", "8"]
        row.unit.get.return_value = "second"
        row.update_preview = Mock()
        self.app.config_changed = Mock()
        row.changed()
        row.rate.set.assert_called_once_with("8")
        self.assertEqual(row.last_rate, "8")
        self.assertEqual(row.last_unit, "second")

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
        self.app.toggle_button = Mock()
        self.app.rows = [self.row(Z, True)]
        self.app.rows[0].set_locked = Mock()
        self.app.macro.running = True
        App.refresh_controls(self.app)
        self.app.rows[0].set_locked.assert_called_once_with(True)
        self.assertEqual(self.app.toggle_button.configure.call_args.kwargs["state"], "normal")
        self.assertIn("Stop", self.app.toggle_button.configure.call_args.kwargs["text"])
        self.app.macro.running = False
        App.refresh_controls(self.app)
        self.app.rows[0].set_locked.assert_called_with(False)
        self.assertIn("Start", self.app.toggle_button.configure.call_args.kwargs["text"])


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.app = App.__new__(App)
        self.app.scroll_job = None
        self.app.canvas, self.app.table, self.app.scrollbar = Mock(), Mock(), Mock()
        self.app.canvas.winfo_width.return_value = 600
        self.app.canvas.winfo_height.return_value = 200

    def test_startup_creates_all_nine_rows_and_centers_start_button(self):
        root = Mock()
        with ExitStack() as stack:
            for name in ("tk.Frame", "tk.Canvas", "tk.Label", "tk.Entry", "ttk.Style",
                         "ttk.Scrollbar", "ttk.Combobox", "WindowsBackend"):
                stack.enter_context(patch("main." + name))
            stack.enter_context(patch("main.tk.StringVar",
                side_effect=lambda value: Mock(get=Mock(return_value=value))))
            stack.enter_context(patch("main.button", side_effect=lambda *a, **kw: Mock()))
            stack.enter_context(patch.object(App, "install_hotkeys"))
            stack.enter_context(patch.object(App, "configure_window_size"))
            app = App(root)
        self.assertEqual(tuple(row.key for row in app.rows), FIXED_KEYS)
        self.assertTrue(all(not row.enabled for row in app.rows))
        app.footer.grid_columnconfigure.assert_any_call(0, weight=1)
        app.toggle_button.grid.assert_called_once_with(row=0, column=0)
        self.assertEqual(app.toggle_button.configure.call_args.kwargs["state"], "disabled")
        self.assertFalse(hasattr(app, "add_button"))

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

    def test_scroll_only_with_overflow(self):
        self.app.table.winfo_reqheight.return_value = 460
        self.app.sync_scroll()
        self.assertTrue(self.app.scrollable)
        self.app.canvas.configure.assert_called_with(scrollregion=(0, 0, 600, 460))
        self.app.scrollbar.grid.assert_called_once()
        self.app.scroll(SimpleNamespace(delta=-120))
        self.app.canvas.yview_scroll.assert_called_once_with(42, "units")
        self.app.table.winfo_reqheight.return_value = 100
        self.app.sync_scroll()
        self.assertFalse(self.app.scrollable)
        self.app.canvas.yview_moveto.assert_called_with(0)
        self.app.scrollbar.grid_remove.assert_called_once()

    def configure_mock_window(self, *, screen_height, header_height, footer_height,
                              header_width, footer_width, table_width, table_height,
                              scrollbar_width, short_rows_height):
        self.app.root, self.app.header, self.app.footer = Mock(), Mock(), Mock()
        self.app.root.winfo_screenheight.return_value = screen_height
        self.app.root.maxsize.return_value = (1200, screen_height)
        self.app.header.winfo_reqheight.return_value = header_height
        self.app.footer.winfo_reqheight.return_value = footer_height
        self.app.header.winfo_reqwidth.return_value = header_width
        self.app.footer.winfo_reqwidth.return_value = footer_width
        self.app.table.winfo_reqwidth.return_value = table_width
        self.app.table.winfo_reqheight.return_value = table_height
        self.app.table.grid_bbox.return_value = (2, 2, table_width - 4, short_rows_height)
        self.app.scrollbar.winfo_reqwidth.return_value = scrollbar_width

    def test_natural_compact_width_reserves_scrollbar(self):
        self.configure_mock_window(screen_height=900, header_height=32, footer_height=28,
                                   header_width=200, footer_width=120, table_width=310,
                                   table_height=270, scrollbar_width=15, short_rows_height=75)
        self.app.configure_window_size()
        # 310 + 15 + 2*5 width; 32 + 28 + 7 + 9 chrome height;
        # minimum has 2 rows + headings, startup has all nine rows.
        self.app.root.minsize.assert_called_once_with(335, 155)
        self.app.root.geometry.assert_called_once_with("335x346")
        self.app.root.maxsize.assert_called_with(335, 346)
        self.app.root.resizable.assert_called_once_with(False, True)

    def test_window_minimum_reserves_footer_height_on_high_dpi(self):
        self.configure_mock_window(screen_height=900, header_height=60, footer_height=48,
                                   header_width=320, footer_width=250, table_width=490,
                                   table_height=440, scrollbar_width=25, short_rows_height=126)
        self.app.configure_window_size()
        self.app.root.minsize.assert_called_once_with(525, 254)
        self.app.root.geometry.assert_called_once_with("525x564")
        self.app.root.maxsize.assert_called_with(525, 564)
        self.app.root.resizable.assert_called_once_with(False, True)

    def test_short_screen_sacrifices_list_space_not_footer(self):
        self.configure_mock_window(screen_height=250, header_height=36, footer_height=30,
                                   header_width=220, footer_width=120, table_width=330,
                                   table_height=280, scrollbar_width=15, short_rows_height=80)
        self.app.configure_window_size()
        self.app.root.minsize.assert_called_once_with(355, 150)
        self.app.root.geometry.assert_called_once_with("355x150")
        self.app.root.maxsize.assert_called_with(355, 250)
        self.app.root.resizable.assert_called_once_with(False, True)

    def test_resize_from_full_height_to_short_and_back(self):
        self.app.table.winfo_reqheight.return_value = 280
        for viewport, expected in [(280, False), (90, True), (400, False)]:
            self.app.canvas.winfo_height.return_value = viewport
            self.app.sync_scroll()
            self.assertEqual(self.app.scrollable, expected)
        self.app.scrollbar.grid.assert_called_once()
        self.assertEqual(self.app.scrollbar.grid_remove.call_count, 2)

    def test_rows_have_compact_padding(self):
        row = KeyRow.__new__(KeyRow)
        row.widgets = [Mock() for _ in range(5)]
        row.place(1)
        for column, widget in enumerate(row.widgets):
            self.assertEqual(widget.grid.call_args.kwargs["column"], column)
            self.assertEqual(widget.grid.call_args.kwargs["padx"], 3)
            self.assertEqual(widget.grid.call_args.kwargs["pady"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
