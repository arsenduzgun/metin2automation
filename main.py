"""metin2automation — configurable multi-key Windows interface."""

import queue
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from engine import FIXED_KEYS, MAX_PRESSES, KeyPlan, Macro, valid_rate
from windows_input import HotkeyRouter, WindowsBackend

BACKGROUND = "#162433"
PANEL = "#22364a"
FIELD = "#30475e"
TEXT = "#f3f7fa"
MUTED = "#a8bbce"
ACCENT = "#78d8c5"
DANGER = "#f3a3aa"
FONT = ("Segoe UI", 10)
OUTER_PAD = 5
HEADER_PAD = (4, 3)
FOOTER_PAD = (4, 5)
CELL_PAD_X = 3
CELL_PAD_Y = 2
TABLE_PAD_Y = 2


def button(parent, text, command, bg=FIELD, fg=TEXT, **kwargs):
    return tk.Button(
        parent, text=text, command=command, bg=bg, fg=fg,
        activebackground=bg, activeforeground=fg, disabledforeground=MUTED,
        relief="flat", bd=0, cursor="hand2", font=FONT, padx=5, pady=3,
        **kwargs
    )


def interval_text(seconds):
    if seconds < 1:
        return f"{seconds * 1000:.1f}".rstrip("0").rstrip(".") + " ms"
    if seconds < 60:
        return f"{seconds:.3f}".rstrip("0").rstrip(".") + " sec"
    if seconds < 3600:
        return f"{seconds / 60:.3f}".rstrip("0").rstrip(".") + " min"
    return f"{seconds / 3600:.3f}".rstrip("0").rstrip(".") + " hr"


class KeyRow:
    def __init__(self, app, key):
        self.app = app
        self.key = key
        self.enabled = False
        self.rate = tk.StringVar(value="1")
        self.unit = tk.StringVar(value="second")
        self.last_rate = self.rate.get()
        self.last_unit = self.unit.get()
        self.restoring = False
        parent = app.table
        self.key_label = tk.Label(parent, text=key.name, bg=PANEL, fg=TEXT,
                                  font=("Segoe UI", 10, "bold"), anchor="w")
        self.rate_entry = tk.Entry(
            parent, textvariable=self.rate, width=4, justify="center",
            bg=FIELD, fg=TEXT, insertbackground=TEXT, disabledbackground=FIELD,
            disabledforeground=MUTED, relief="flat", font=FONT,
            validate="key", validatecommand=(parent.register(self.validate_rate), "%P")
        )
        self.rate_entry.bind("<FocusOut>", self.restore_rate)
        self.unit_box = ttk.Combobox(
            parent, textvariable=self.unit, values=("second", "minute", "hour"),
            state="readonly", width=7, style="Rate.TCombobox", font=FONT
        )
        self.preview = tk.Label(parent, bg=PANEL, fg=MUTED, font=FONT, anchor="w")
        self.switch = button(parent, "Off", self.toggle_enabled, bg=FIELD, fg=MUTED, width=3)
        self.widgets = (self.key_label, self.rate_entry, self.unit_box,
                        self.preview, self.switch)
        self.traces = [
            (self.rate, self.rate.trace_add("write", self.changed)),
            (self.unit, self.unit.trace_add("write", self.changed))
        ]
        self.update_preview()

    def validate_rate(self, proposed):
        # Allow an empty field temporarily so the user can replace a number.
        return not proposed or valid_rate(proposed, self.unit.get())

    def restore_rate(self, _event=None):
        if not self.app.locked and not valid_rate(self.rate.get(), self.unit.get()):
            self.rate.set(self.last_rate if valid_rate(self.last_rate, self.unit.get()) else "1")

    def plan(self):
        unit = self.unit.get()
        if not valid_rate(self.rate.get(), unit):
            raise ValueError(f"Enter a whole number from 1 to {MAX_PRESSES[unit]} per {unit}.")
        return KeyPlan(self.key, int(self.rate.get()), unit)

    def update_preview(self):
        try:
            self.preview.configure(text=interval_text(self.plan().interval), fg=MUTED)
        except ValueError:
            self.preview.configure(text="Invalid rate", fg=DANGER)

    def changed(self, *_):
        if self.restoring:
            return
        if self.app.locked:
            # A combobox popup or stale keyboard event must not mutate a
            # configuration once the scheduler has been started.
            self.restoring = True
            try:
                if self.rate.get() != self.last_rate:
                    self.rate.set(self.last_rate)
                if self.unit.get() != self.last_unit:
                    self.unit.set(self.last_unit)
            finally:
                self.restoring = False
            return
        unit = self.unit.get()
        if unit != self.last_unit:
            # Clamp when switching from a larger range to a smaller one.
            rate = self.rate.get()
            if not valid_rate(rate, unit):
                value = min(int(rate), MAX_PRESSES[unit]) if rate.isascii() and rate.isdecimal() else 1
                self.restoring = True
                try:
                    self.rate.set(str(max(1, value)))
                finally:
                    self.restoring = False
        if valid_rate(self.rate.get(), unit):
            self.last_rate = self.rate.get()
        self.last_unit = unit
        self.update_preview()
        self.app.config_changed()

    def toggle_enabled(self):
        if self.app.locked:
            return
        self.enabled = not self.enabled
        self.switch.configure(
            text="On" if self.enabled else "Off",
            bg=ACCENT if self.enabled else FIELD,
            fg=BACKGROUND if self.enabled else MUTED,
            activebackground=ACCENT if self.enabled else FIELD,
            activeforeground=BACKGROUND if self.enabled else MUTED,
        )
        self.app.config_changed()

    def place(self, number):
        for column, widget in enumerate(self.widgets):
            widget.grid(row=number, column=column, padx=CELL_PAD_X, pady=CELL_PAD_Y,
                        sticky="ew" if column < 4 else "")

    def set_locked(self, locked):
        state = "disabled" if locked else "normal"
        for widget in (self.rate_entry, self.switch):
            widget.configure(state=state)
        self.unit_box.configure(state="disabled" if locked else "readonly")


class App:
    def __init__(self, root):
        self.root = root
        self.keyboard = WindowsBackend()
        self.macro = Macro(self.keyboard)
        self.commands = queue.SimpleQueue()
        self.router = HotkeyRouter()
        self.rows = []
        self.closing = False
        self.last_controls = None
        self.last_error = None
        self.showing_error = False
        self.scrollable = False
        self.scroll_job = None
        self.listener_failure_reported = False

        root.title("metin2automation")
        root.configure(bg=BACKGROUND)
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(1, weight=1)
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", self.close)

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Rate.TCombobox", fieldbackground=FIELD, background=FIELD,
                        foreground=TEXT, arrowcolor=TEXT, bordercolor=FIELD,
                        lightcolor=FIELD, darkcolor=FIELD, selectbackground=FIELD,
                        selectforeground=TEXT, padding=2)
        style.map("Rate.TCombobox",
                  fieldbackground=[("readonly", FIELD), ("disabled", FIELD)],
                  foreground=[("disabled", MUTED), ("readonly", TEXT)],
                  selectbackground=[("readonly", FIELD)])
        root.option_add("*TCombobox*Listbox.background", FIELD)
        root.option_add("*TCombobox*Listbox.foreground", TEXT)

        self.header = tk.Label(root, text="metin2automation", bg=BACKGROUND, fg=TEXT,
                               font=("Segoe UI", 15, "bold"), anchor="center")
        self.header.grid(row=0, column=0, sticky="ew", padx=OUTER_PAD, pady=HEADER_PAD)

        # Only this middle row is flexible: the title and footer never compete
        # with the key list for vertical space.
        list_frame = tk.Frame(root, bg=PANEL)
        list_frame.grid(row=1, column=0, sticky="nsew", padx=OUTER_PAD)
        list_frame.grid_columnconfigure(0, weight=1)
        list_frame.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(list_frame, bg=PANEL, highlightthickness=0,
                                width=1, height=1, yscrollincrement=1)
        self.scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.scrollbar.grid_remove()
        self.table = tk.Frame(self.canvas, bg=PANEL, padx=2, pady=TABLE_PAD_Y)
        self.table_window = self.canvas.create_window(0, 0, anchor="nw", window=self.table)
        self.canvas.bind("<Configure>", self.canvas_resized)
        self.table.bind("<Configure>", self.schedule_scroll_sync)
        self.canvas.bind("<MouseWheel>", self.scroll)
        self.table.bind("<MouseWheel>", self.scroll)

        for i, (title, weight) in enumerate(zip(
            ("Key", "Presses", "Per", "Base interval", "Enabled"), (0, 0, 0, 1, 0)
        )):
            self.table.grid_columnconfigure(i, weight=weight)
            tk.Label(self.table, text=title, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 9, "bold"), anchor="w").grid(
                        row=0, column=i, sticky="ew", padx=CELL_PAD_X, pady=(3, 2))
        self.footer = tk.Frame(root, bg=BACKGROUND)
        self.footer.grid(row=2, column=0, sticky="ew", padx=OUTER_PAD, pady=FOOTER_PAD)
        self.footer.grid_columnconfigure(0, weight=1)
        self.toggle_button = button(self.footer, "Start  ·  F6", self.toggle,
                                    bg=ACCENT, fg=BACKGROUND, width=13)
        # Avoid a simulated Space/Enter activating the button if the app is
        # foreground during an immediate run. The global physical F6 still works.
        self.toggle_button.bind("<KeyPress>", self.guard_toggle_key)
        self.toggle_button.bind("<KeyRelease>", self.guard_toggle_key)
        self.toggle_button.grid(row=0, column=0)

        self.listener = self.install_hotkeys()
        self.rows = [KeyRow(self, key) for key in FIXED_KEYS]
        self.reflow()
        self.configure_window_size()
        self.root.after(25, self.poll)

    def guard_toggle_key(self, _event):
        return "break" if self.macro.running else None

    def configure_window_size(self):
        """Fit natural column widths and cap height at the full key list."""
        self.root.update_idletasks()
        available_height = max(1, self.root.winfo_screenheight() - 100)

        # Measure the actual font/widget sizes instead of imposing a wide
        # fixed minimum. Reserve scrollbar width even when it is hidden,
        # so the columns still fit when the window is shortened.
        min_width = max(
            self.header.winfo_reqwidth(),
            self.footer.winfo_reqwidth(),
            self.table.winfo_reqwidth() + self.scrollbar.winfo_reqwidth(),
        ) + 2 * OUTER_PAD

        chrome_height = (self.header.winfo_reqheight() + self.footer.winfo_reqheight()
                         + sum(HEADER_PAD) + sum(FOOTER_PAD))
        list_height = self.table.winfo_reqheight()
        # Keep the column headings and two complete rows visible at the
        # minimum height. The other rows remain accessible by scrolling.
        # On a particularly short display, permit an even smaller viewport.
        short_list_height = min(list_height, self.table.grid_bbox(0, 0, 4, 2)[3]
                                + 2 * TABLE_PAD_Y)
        min_height = chrome_height + max(20, min(short_list_height,
                                                 available_height - chrome_height))
        # Keep horizontal resizing available, but stop vertical enlargement
        # when all rows fit. Respect the window manager's screen-size limit.
        native_max_width, native_max_height = self.root.maxsize()
        max_height = max(min_height, min(chrome_height + list_height, native_max_height))
        initial_height = max(min_height, min(max_height, available_height))
        self.root.minsize(min_width, min_height)
        self.root.maxsize(max(min_width, native_max_width), max_height)
        self.root.geometry(f"{min_width}x{initial_height}")

    @property
    def locked(self):
        return self.macro.running or bool(self.macro.held) or self.closing

    def install_hotkeys(self):
        from pynput import keyboard

        def win32_event_filter(message, data):
            # Never call Tkinter here (the keyboard hook runs on another thread).
            command = self.router.route(message, data.vkCode, data.scanCode, data.flags)
            if command is not None:
                self.commands.put(command)
            # Do not suppress events in Windows or the foreground application.
            return False

        listener = keyboard.Listener(win32_event_filter=win32_event_filter)
        listener.start()
        return listener

    def canvas_resized(self, event):
        self.canvas.itemconfigure(self.table_window, width=event.width)
        self.schedule_scroll_sync()

    def schedule_scroll_sync(self, _event=None):
        if self.scroll_job is None:
            self.scroll_job = self.root.after_idle(self.sync_scroll)

    def sync_scroll(self):
        """Do not permit scrolling when the entire list fits in the viewport."""
        self.scroll_job = None
        viewport = max(1, self.canvas.winfo_height())
        content = max(1, self.table.winfo_reqheight())
        self.scrollable = content > viewport
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(),
                                            max(content, viewport)))
        if self.scrollable:
            self.scrollbar.grid()
        else:
            self.canvas.yview_moveto(0)
            self.scrollbar.grid_remove()

    def scroll(self, event):
        if self.scrollable:
            steps = int(event.delta / 120)
            if steps == 0 and event.delta:
                steps = 1 if event.delta > 0 else -1
            self.canvas.yview_scroll(-steps * 42, "units")
        return "break"

    def reflow(self):
        for i, row in enumerate(self.rows, 1):
            row.place(i)
            for widget in row.widgets:
                widget.bind("<MouseWheel>", self.scroll)
        self.schedule_scroll_sync()
        self.config_changed()

    def enabled_plans(self):
        plans = []
        for row in self.rows:
            if row.enabled:
                try:
                    plans.append(row.plan())
                except ValueError as error:
                    raise ValueError(f"{row.key.name}: {error}") from None
        if not plans:
            raise ValueError("Enable at least one key.")
        return plans

    def config_changed(self):
        self.refresh_controls()

    def refresh_controls(self):
        locked = self.locked
        for row in self.rows:
            row.set_locked(locked)
        can_start = any(row.enabled for row in self.rows)
        can_stop = self.macro.running or bool(self.macro.held)
        self.toggle_button.configure(
            text="Stop  ·  F6" if can_stop else "Start  ·  F6",
            bg="#a74f5d" if can_stop else ACCENT,
            fg=TEXT if can_stop else BACKGROUND,
            activebackground="#ba6470" if can_stop else ACCENT,
            activeforeground=TEXT if can_stop else BACKGROUND,
            state="disabled" if (self.closing or not (can_stop or can_start)) else "normal"
        )
        self.last_controls = (locked, can_stop, self.closing)

    def show_error(self, title, detail):
        if self.showing_error:
            return
        self.showing_error = True
        try:
            messagebox.showerror(title, detail, parent=self.root)
        finally:
            self.showing_error = False

    def toggle(self):
        if self.closing or self.showing_error:
            return
        if self.macro.running or self.macro.held:
            self.stop()
            return
        if not any(row.enabled for row in self.rows):
            return
        try:
            plans = self.enabled_plans()
            if not self.listener.is_alive():
                raise RuntimeError("Global F6 listener is unavailable. Restart the application.")
            self.last_error = None
            # No countdown, no captured target window and no foreground check.
            self.macro.start(plans)
        except Exception as error:
            self.show_error("Cannot start", str(error))
        self.refresh_controls()

    def stop(self):
        self.macro.stop()
        if not self.macro.running and not self.macro.held:
            self.macro.status = "Stopped"
        self.refresh_controls()

    def poll(self):
        while not self.commands.empty():
            command = self.commands.get()
            if command[0] == "toggle":
                self.toggle()

        listener_alive = self.listener.is_alive()
        if not listener_alive:
            was_running = self.macro.running
            if was_running:
                self.stop()
            if was_running and not self.listener_failure_reported:
                self.listener_failure_reported = True
                self.show_error("F6 listener stopped",
                                "Automation was stopped. Restart the application.")

        controls = (self.locked, self.macro.running or bool(self.macro.held), self.closing)
        if controls != self.last_controls:
            self.refresh_controls()

        if self.closing and not self.macro.running:
            if self.macro.held:
                self.closing = False
                self.refresh_controls()
                self.last_error = self.macro.status
                self.show_error("Could not release all keys",
                                "Press Stop or F6 to retry before closing.")
            else:
                self.listener.stop()
                if self.scroll_job is not None:
                    self.root.after_cancel(self.scroll_job)
                    self.scroll_job = None
                self.root.destroy()
                return

        # No persistent status labels. Only exceptional failures need a dialog.
        if not self.macro.running and not self.closing:
            error = self.macro.status
            if error.startswith(("Error:", "Release failed:")) and error != self.last_error:
                self.last_error = error
                self.show_error("Automation error", error)
        self.root.after(25, self.poll)

    def close(self):
        self.closing = True
        self.stop()


if __name__ == "__main__":
    root = tk.Tk()
    try:
        if sys.platform != "win32":
            raise RuntimeError("Live keyboard input requires Windows.")
        App(root)
        root.mainloop()
    except Exception as error:
        messagebox.showerror("metin2automation", str(error))
        root.destroy()
