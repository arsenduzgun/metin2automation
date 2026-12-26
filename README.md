# metin2automation

A compact Windows desktop utility for scheduling repeated keyboard input. It was
created for repetitive actions such as skill activation, item use and looting in
Metin2, where automation is permitted.

> Use automation only where the applicable game or service rules allow it.
> Randomized timing does not guarantee that automated input will go undetected.

> **Important for Metin2:** Run metin2automation **as administrator** when using
> it with the game. In the reported setup, normal mode works in Notepad but
> does not send input to Metin2. Windows User Interface Privilege Isolation
> (UIPI) prevents lower-privileged processes from injecting input into elevated
> applications. Administrator mode addresses this privilege mismatch; it does
> not guarantee compatibility with every game or system.
> See [Microsoft's SendInput documentation](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput).

## Features

- Nine permanent keys: **Z, 1, 2, 3, 4, F1, F2, F3, F4**.
- All keys are **Off** when the application starts.
- Independently configurable press counts and time units for each key.
- Whole-number rate limits:

  | Time unit | Allowed press count |
  | --- | --- |
  | Second | 1–8 |
  | Minute | 1–60 |
  | Hour | 1–60 |

- A calculated base interval for each key, displayed in the interface.
- Independently randomized press intervals and key hold durations on every cycle.
- Centered **Start / Stop** button and global **F6** shortcut.
- Compact, always-on-top window with a fixed width; only vertical resizing is allowed.
  The key list scrolls when the window is shortened.
  The maximum window height is limited to the height needed for all nine rows
  (or the window manager's display limit).
- Configuration is locked while running; stopping interrupts long waits and
  releases held keys.

## Requirements

- **Windows** (the application uses Windows keyboard input).
- **Python 3.11 or newer**, with pip and Tkinter, to run or build from source.
  Install Python from [python.org](https://www.python.org/downloads/) if necessary.
- **Git**, if cloning the repository.
- Internet access to install Python dependencies.

Check the required tools in PowerShell or Command Prompt:

```powershell
py --version
py -m pip --version
git --version
```

Git is optional if you download the source ZIP instead.

## 1. Get the project

Open PowerShell or Command Prompt and run:

```powershell
git clone https://github.com/arsenduzgun/metin2automation.git
cd metin2automation
```

Alternatively, extract the source ZIP and open a terminal in the extracted
project directory (the folder containing `main.py`, `run.bat` and `build.bat`).

## 2. Run from source

**Option A — Launcher (easiest)**

Right-click `run.bat` in File Explorer and select **Run as administrator** for
use with Metin2. Approve the Windows UAC prompt if you trust the project files.
The script installs the dependencies and launches the application.

For a normal Notepad test, double-clicking `run.bat` is sufficient.

**Option B — Terminal**

Open PowerShell or Command Prompt **as administrator**, navigate to the project
directory, then run:

```powershell
py -m pip install -r requirements.txt
py main.py
```

These commands install the required `pynput` package and start the Tkinter
application. Python must be available through the Windows `py` launcher.

## 3. Use the application

1. Choose a press count and time unit for each desired key.
2. Set that key to **On**. Leave unused keys **Off**.
3. Focus the application that should receive the input.
4. Press **F6** to start immediately. You can also use the centered Start button.
5. Press **F6** again or click Stop to stop. Stop before editing rates, switching
   to an unrelated window, or closing the application.

The app sends keyboard input to the **currently active window**, not to a fixed
background game window. Test with Notepad first (such as enabling Z at 1 per
second), and stop automation before changing the active window.

The Presses field temporarily allows a blank while editing, restores a valid
value when focus leaves the field, and clamps the rate when switching to a time
unit with a smaller permitted range.

## 4. Build a standalone Windows executable

Run the build on Windows. PyInstaller bundles the Python runtime and dependencies
into a standalone executable.

**Option A — Build script (easiest)**

Double-click `build.bat`. Wait for the build to finish.

**Option B — Terminal**

From the project directory:

```powershell
py -m pip install -r requirements.txt pyinstaller
py -m PyInstaller --onefile --windowed --name metin2automation main.py
```

The executable will be created at:

```text
dist\metin2automation.exe
```

Right-click this file and select **Run as administrator** to use it with Metin2.
It does not require a separate Python installation on the target Windows machine. Rebuild it after changing source
files. The distributed source ZIP does not include a prebuilt executable.

## 5. Run the automated tests

From the project directory:

```powershell
py -m unittest -v test_engine
```

The 40-test suite covers input validation, randomized timing, independent key
scheduling, stop/release behavior, the F6 hotkey router and simulated UI layout.
The tests use simulated keyboard input; live game compatibility and automation
detection have not been verified.

## Timing and randomization

The base press interval is the time unit divided by the requested press count.
The base hold duration is **60 ms**. Each key cycle draws two independent integer
offsets in the inclusive range **-10 to +10 ms**:

- `base_interval_ms = time_unit_ms / press_count`
- `hold_ms = 60 + hold_offset_ms`
- `wait_ms = base_interval_ms + frequency_offset_ms - 60`
- `cycle_ms = hold_ms + wait_ms`

For example, 5 presses per second gives a 200 ms base interval. With a frequency
offset of -3 ms and a hold offset of +4 ms, the key is held for 64 ms, released,
and the app waits 137 ms, producing a programmed cycle of 201 ms.

The hold is always 50–70 ms, and the total programmed cycle varies by up to
±20 ms from the base interval. Fresh offsets are drawn for every cycle and key.
This avoids a perfectly uniform cadence, but actual timing can also vary due to
Windows scheduling and input overhead. It is not a guarantee of undetectability
or a way to bypass game rules. Missed presses are not replayed in bursts.

## Project structure

| File | Purpose |
| --- | --- |
| `main.py` | Tkinter interface, configuration and controls |
| `engine.py` | Rate validation, randomized timing and independent scheduling |
| `windows_input.py` | Windows scan-code input and physical F6 hotkey handling |
| `test_engine.py` | Automated tests using simulated input and UI controls |
| `requirements.txt` | Python dependencies |
| `run.bat` | Install dependencies and launch from source |
| `build.bat` | Build the standalone executable |
| `Report.pdf` | Project overview, UI and timing explanation |
| `LICENSE.txt` | MIT license |

## Troubleshooting

- **`py` is not recognized:** install Python for Windows with the launcher enabled,
  then reopen the terminal.
- **Clone fails:** install Git or use the source ZIP.
- **Start is disabled:** enable at least one key with a valid press count.
- **Works in Notepad but not Metin2:** stop the app and launch it with
  **Run as administrator**. This is required for the reported Metin2 setup.
  Windows blocks simulated input from lower-privileged processes to elevated
  applications. If the problem continues, confirm the intended window is active;
  administrator mode does not guarantee that a game accepts synthetic input.
- **Build fails:** confirm Python and pip are installed and read the error shown
  by the build script.

## License

MIT. See [LICENSE.txt](LICENSE.txt).
