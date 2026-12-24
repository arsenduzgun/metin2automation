"""metin2automation — configurable multi-key Windows interface."""

import queue
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from engine import KeyPlan, Macro
from windows_input import HotkeyRouter, WindowsBackend

BACKGROUND = "#162433"
PANEL = "#22364a"
FIELD = "#30475e"
TEXT = "#f3f7fa"
MUTED = "#a8bbce"
ACCENT = "#78d8c5"
DANGER = "#f3a3aa"
FONT = ("Segoe UI", 10)


def button(parent, text, command, bg=FIELD, fg=TEXT, **kwargs):
    return tk.Button(
        parent, text=text, command=command, bg=bg, fg=fg,
        activebackground=bg, activeforeground=fg, disabledforeground=MUTED,
        relief="flat", bd=0, cursor="hand2", font=FONT, padx=12, pady=7,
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
        self.enabled = True
        self.rate = tk.StringVar(value="1")
        self.unit = tk.StringVar(value="second")
        self.last_rate = self.rate.get()
        self.last_unit = self.unit.get()
        self.restoring = False
        parent = app.table
        self.key_button = button(parent, key.name, lambda: app.choose_key(self), width=13)
        self.rate_entry = tk.Entry(
            parent, textvariable=self.rate, width=8, justify="center",
            bg=FIELD, fg=TEXT, insertbackground=TEXT, disabledbackground=FIELD,
            disabledforeground=MUTED, relief="flat", font=FONT
        )
        self.unit_box = ttk.Combobox(
            parent, textvariable=self.unit, values=("second", "minute", "hour"),
            state="readonly", width=10, style="Rate.TCombobox", font=FONT
        )
        self.preview = tk.Label(parent, bg=PANEL, fg=MUTED, font=FONT, anchor="w")
        self.switch = button(parent, "On", self.toggle_enabled, bg=ACCENT, fg=BACKGROUND, width=4)
        self.remove = button(parent, "Remove", lambda: app.remove_row(self), fg=DANGER)
        self.widgets = (self.key_button, self.rate_entry, self.unit_box,
                        self.preview, self.switch, self.remove)
        self.traces = [
            (self.rate, self.rate.trace_add("write", self.changed)),
            (self.unit, self.unit.trace_add("write", self.changed))
        ]
        self.update_preview()

    def plan(self):
        try:
            presses = int(self.rate.get())
        except ValueError:
            raise ValueError("Enter a positive whole number of presses.") from None
        return KeyPlan(self.key, presses, self.unit.get())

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
        self.last_rate = self.rate.get()
        self.last_unit = self.unit.get()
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

    def assign_key(self, key):
        if self.app.locked:
            return
        self.key = key
        self.key_button.configure(text=key.name)
        self.app.config_changed()

    def place(self, number):
        for column, widget in enumerate(self.widgets):
            widget.grid(row=number, column=column, padx=5, pady=6,
                        sticky="ew" if column < 4 else "")

    def set_locked(self, locked):
        state = "disabled" if locked else "normal"
        for widget in (self.key_button, self.rate_entry, self.switch, self.remove):
            widget.configure(state=state)
        self.unit_box.configure(state="disabled" if locked else "readonly")

    def destroy(self):
        for variable, trace in self.traces:
            variable.trace_remove("write", trace)
        for widget in self.widgets:
            widget.destroy()


class App:
    def __init__(self, root):
        self.root = root
        self.keyboard = WindowsBackend()
        self.macro = Macro(self.keyboard)
        self.commands = queue.SimpleQueue()
        self.router = HotkeyRouter()
        self.rows = []
        self.closing = False
        self.capture_token = None
        self.capture_serial = 0
        self.capture_dialog = None
        self.capture_row = None
        self.last_controls = None
        self.last_error = None
        self.showing_error = False
        self.scrollable = False
        self.scroll_job = None
        self.scroll_to_end = False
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
                        selectforeground=TEXT, padding=5)
        style.map("Rate.TCombobox",
                  fieldbackground=[("readonly", FIELD), ("disabled", FIELD)],
                  foreground=[("disabled", MUTED), ("readonly", TEXT)],
                  selectbackground=[("readonly", FIELD)])
        root.option_add("*TCombobox*Listbox.background", FIELD)
        root.option_add("*TCombobox*Listbox.foreground", TEXT)

        self.header = tk.Label(root, text="metin2automation", bg=BACKGROUND, fg=TEXT,
                               font=("Segoe UI", 19, "bold"), anchor="center")
        self.header.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 10))

        # Only this middle row is flexible: the title and footer never compete
        # with the key list for vertical space.
        list_frame = tk.Frame(root, bg=PANEL)
        list_frame.grid(row=1, column=0, sticky="nsew", padx=16)
        list_frame.grid_columnconfigure(0, weight=1)
        list_frame.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(list_frame, bg=PANEL, highlightthickness=0,
                                width=1, height=1, yscrollincrement=1)
        self.scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.scrollbar.grid_remove()
        self.table = tk.Frame(self.canvas, bg=PANEL, padx=8, pady=5)
        self.table_window = self.canvas.create_window(0, 0, anchor="nw", window=self.table)
        self.canvas.bind("<Configure>", self.canvas_resized)
        self.table.bind("<Configure>", self.schedule_scroll_sync)
        self.canvas.bind("<MouseWheel>", self.scroll)
        self.table.bind("<MouseWheel>", self.scroll)

        for i, (title, weight) in enumerate(zip(
            ("Key", "Presses", "Per", "Interval", "Enabled", ""), (2, 1, 1, 1, 0, 0)
        )):
            self.table.grid_columnconfigure(i, weight=weight)
            tk.Label(self.table, text=title, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 9, "bold"), anchor="w").grid(
                        row=0, column=i, sticky="ew", padx=5, pady=(8, 6))
        self.empty = tk.Label(
            self.table, bg=PANEL, fg=MUTED, font=FONT,
            text="No keys added yet.\nClick + Add key and press the key you want to assign.",
            justify="center", pady=16, wraplength=480
        )
        self.empty.bind("<MouseWheel>", self.scroll)

        self.footer = tk.Frame(root, bg=BACKGROUND)
        self.footer.grid(row=2, column=0, sticky="ew", padx=16, pady=(10, 12))
        self.footer.grid_columnconfigure(1, weight=1)
        self.add_button = button(self.footer, "+ Add key", self.choose_key, bg=FIELD)
        self.add_button.grid(row=0, column=0, sticky="w")
        self.toggle_button = button(self.footer, "Start  ·  F6", self.toggle,
                                    bg=ACCENT, fg=BACKGROUND, width=16)
        # Avoid a simulated Space/Enter activating the button if the app is
        # foreground during an immediate run. The global physical F6 still works.
        self.toggle_button.bind("<KeyPress>", self.guard_toggle_key)
        self.toggle_button.bind("<KeyRelease>", self.guard_toggle_key)
        self.toggle_button.grid(row=0, column=2, sticky="e")

        self.listener = self.install_hotkeys()
        self.reflow()
        self.configure_window_size()
        self.root.after(25, self.poll)

    def guard_toggle_key(self, _event):
        return "break" if self.macro.running else None

    def configure_window_size(self):
        """Reserve the natural title/footer height, accounting for DPI scaling."""
        self.root.update_idletasks()
        available_width = max(1, self.root.winfo_screenwidth() - 32)
        available_height = max(1, self.root.winfo_screenheight() - 100)
        # Include the empty list's natural height so it does not scroll.
        chrome_height = self.header.winfo_reqheight() + self.footer.winfo_reqheight() + 44
        ideal_min_height = chrome_height + max(90, self.table.winfo_reqheight())
        # On very short displays, let the middle list shrink instead of
        # pushing the footer below the desktop. The title/footer are reserved.
        min_height = max(chrome_height + 20, min(ideal_min_height, available_height))
        footer_width = self.footer.winfo_reqwidth() + 32
        min_width = max(footer_width, min(650, available_width))
        self.root.minsize(min_width, min_height)
        self.root.geometry(f"{max(min_width, min(760, available_width))}x"
                           f"{max(min_height, min(390, available_height))}")

    @property
    def locked(self):
        return (self.macro.running or bool(self.macro.held) or self.closing
                or self.capture_dialog is not None)

    def install_hotkeys(self):
        from pynput import keyboard

        def win32_event_filter(message, data):
            # Never call Tkinter here (the keyboard hook runs on another thread).
            token = self.capture_token
            if token is not None and not self.keyboard.own_foreground():
                token = None
            command = self.router.route(message, data.vkCode, data.scanCode, data.flags, token)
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
            if self.scroll_to_end:
                self.canvas.yview_moveto(1)
        else:
            self.canvas.yview_moveto(0)
            self.scrollbar.grid_remove()
        self.scroll_to_end = False

    def scroll(self, event):
        if self.scrollable:
            steps = int(event.delta / 120)
            if steps == 0 and event.delta:
                steps = 1 if event.delta > 0 else -1
            self.canvas.yview_scroll(-steps * 42, "units")
        return "break"

    def reflow(self):
        if self.rows:
            self.empty.grid_forget()
            for i, row in enumerate(self.rows, 1):
                row.place(i)
                for widget in row.widgets:
                    widget.bind("<MouseWheel>", self.scroll)
        else:
            self.empty.grid(row=1, column=0, columnspan=6, sticky="ew")
        self.schedule_scroll_sync()
        self.config_changed()

    def choose_key(self, row=None):
        if self.locked:
            return
        if not self.listener.is_alive():
            self.show_error("Keyboard listener unavailable", "Restart the application and try again.")
            return
        dialog = tk.Toplevel(self.root)
        self.capture_dialog = dialog
        self.capture_row = row
        dialog.title("Assign key")
        dialog.configure(bg=PANEL)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.attributes("-topmost", True)
        dialog.geometry(
            f"340x175+{self.root.winfo_rootx() + (self.root.winfo_width()-340)//2}"
            f"+{self.root.winfo_rooty() + (self.root.winfo_height()-175)//2}"
        )
        dialog.protocol("WM_DELETE_WINDOW", self.cancel_capture)
        tk.Label(dialog, text="Press a key", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 16, "bold")).pack(pady=(16, 6))
        self.capture_hint = tk.StringVar(value="The next physical key will be assigned.\nF6 is reserved for Start / Stop.")
        tk.Label(dialog, textvariable=self.capture_hint, bg=PANEL, fg=MUTED,
                 font=FONT, justify="center", wraplength=315).pack(pady=(0, 10))
        button(dialog, "Cancel", self.cancel_capture).pack()
        dialog.bind("<KeyPress>", lambda event: "break")
        dialog.grab_set()
        dialog.focus_force()
        self.capture_serial += 1
        self.capture_token = self.capture_serial
        self.refresh_controls()

    def cancel_capture(self):
        self.capture_token = None
        if self.capture_dialog is not None:
            dialog = self.capture_dialog
            self.capture_dialog = None
            self.capture_row = None
            dialog.grab_release()
            dialog.destroy()
        self.refresh_controls()

    def capture_key(self, token, vk, scan, extended):
        if token != self.capture_token or self.capture_dialog is None:
            return
        if not self.keyboard.own_foreground():
            return
        try:
            key = self.keyboard.captured_key(vk, scan, extended)
            if any(row.key == key and row is not self.capture_row for row in self.rows):
                raise ValueError(f"{key.name} is already in the key list.")
        except ValueError as error:
            self.capture_hint.set(str(error))
            return
        row = self.capture_row
        self.cancel_capture()
        if row is None:
            self.rows.append(KeyRow(self, key))
            self.reflow()
            self.scroll_to_end = True
            self.schedule_scroll_sync()
        else:
            row.assign_key(key)

    def remove_row(self, row):
        if self.locked:
            return
        self.rows.remove(row)
        row.destroy()
        self.reflow()

    def enabled_plans(self):
        plans = []
        for row in self.rows:
            if row.enabled:
                try:
                    plans.append(row.plan())
                except ValueError as error:
                    raise ValueError(f"{row.key.name}: {error}") from None
        if not plans:
            raise ValueError("Add and enable at least one key.")
        return plans

    def config_changed(self):
        self.refresh_controls()

    def refresh_controls(self):
        locked = self.locked
        self.add_button.configure(state="disabled" if locked else "normal")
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
            state="disabled" if (self.closing or self.capture_dialog is not None or
                                 not (can_stop or can_start)) else "normal"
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
        if self.closing or self.capture_dialog is not None or self.showing_error:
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
            elif command[0] == "capture" and not self.closing:
                self.capture_key(*command[1:])

        listener_alive = self.listener.is_alive()
        if not listener_alive:
            was_running = self.macro.running
            if was_running:
                self.stop()
            if self.capture_dialog is not None:
                self.capture_hint.set("Keyboard listener stopped. Cancel and restart the app.")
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
        if not self.macro.running and not self.closing and self.capture_dialog is None:
            error = self.macro.status
            if error.startswith(("Error:", "Release failed:")) and error != self.last_error:
                self.last_error = error
                self.show_error("Automation error", error)
        self.root.after(25, self.poll)

    def close(self):
        if self.capture_dialog is not None:
            self.cancel_capture()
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
