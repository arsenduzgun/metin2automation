# metin2automation — configurable multi-key edition

A Windows desktop key-pressing utility. It starts with an empty list on every launch. Add physical keys, set their individual frequencies, and enable only the keys you want to use.

## Run on Windows

Install Python 3.11+ with Tkinter, extract this ZIP and double-click `run.bat`. Alternatively, from the extracted project's directory:

    py -m pip install -r requirements.txt
    py main.py

## Usage

1. Click **+ Add key**, then physically press the key you want to assign.
2. Set the number of presses and choose **second**, **minute** or **hour**. New rows default to 1 press/second.
3. Click **On / Off** to enable or disable a row. Click its key name to reassign it or **Remove** to delete it.
4. Click **Start** or press **F6** to begin immediately.
5. Press **F6** again or click **Stop** to stop all enabled keys.

The title is centered and the Add key and Start/Stop controls are always in the bottom row. Only the key list scrolls; the scrollbar appears when the rows exceed the available viewport. The minimum window height is calculated from the actual rendered controls.

Only enabled rows are scheduled. Each starts with an immediate press and then repeats at its own interval. Frequencies, unit selectors, assignments, enable switches, Add and Remove controls can be changed while stopped; they are disabled during a run and unlocked after held keys are released. There is no start delay, focus lock, or automatic stopping when switching windows. Input goes to the currently active Windows application (including the editor if active). Stop with F6 before switching windows if you do not want keys sent elsewhere. If the global F6 listener fails, the macro stops for safety. The shortcuts are not suppressed and can also reach the foreground application.

F6 is reserved and cannot be assigned as an output key. Pause and Print Screen use special hardware sequences and are not supported. Duplicate physical keys are rejected, including keys with the same scan code and extended flag. Normal keys, function keys, and extended keys such as arrows are captured by physical scan code, not by typing their name. This version supports individual keys, not chords.

## Frequency and hold timing

| Desired frequency | Enter | Start-to-start interval |
| --- | --- | --- |
| 10 times a second | 10 / second | 100 ms |
| 5 times a minute | 5 / minute | 12 sec |
| Once every five minutes | 12 / hour | 5 min |
| Once an hour | 1 / hour | 1 hr |

The hold duration is fixed at **50 ms** for every key and is included in each interval. Rates must be positive whole numbers and the calculated interval must exceed 50 ms (for example, at most 19 presses/second).

A single interruptible scheduler handles each key independently, including overlapping key holds for different keys. A long interval for one key does not block faster keys. Windows scheduling and input API overhead may lengthen actual intervals or holds; missed deadlines are not replayed as bursts. Stopping can shorten a hold.

## Build a Windows executable

Double-click `build.bat` on Windows, or run:

    py -m pip install -r requirements.txt pyinstaller
    py -m PyInstaller --onefile --windowed --name metin2automation main.py

The executable is created at `dist\metin2automation.exe`. This updated ZIP intentionally contains the source and build scripts, not the outdated executable or build caches from the prior version.

## Project files

- `main.py` — Tkinter key list, capture dialog and F6 start/stop controls.
- `engine.py` — validated frequency conversion, independent scheduling and interruptible waits.
- `windows_input.py` — ordinary Windows SendInput operations and keyboard event routing.
- `test_engine.py` — offline mock-input tests.
- `requirements.txt`, `run.bat`, `build.bat` — dependency, launch and build scripts.

## Validation and limitations

Run the offline tests with `py -m unittest -v test_engine`. The scheduler and routing can be tested without sending live keyboard input. Windows-specific keyboard capture, Tkinter interaction, executable packaging, and delivery to actual target apps require a Windows smoke test. First test with Notepad to verify F6, physical key capture, enable/disable, scrolling, operation across window switches and actual timing.

The application uses ordinary software-generated keyboard input. Use it only where automation is allowed; some games may block simulated input or disallow automation. It does not emulate hardware, bypass anti-cheat, or guarantee input acceptance. An OS-level failure or forced shutdown can prevent key-up delivery. If a release fails, click Stop or press F6 to retry; physically press and release the affected key if needed.

Original v2 application credited to Halil Ural. This version retains the source project's Python/Tkinter architecture.
