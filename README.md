# metin2automation

A configurable Windows desktop application for automating keyboard input.

## Current version

- Fixed key list: **Z, 1, 2, 3, 4, F1, F2, F3, F4**. Keys cannot be added, removed, or reassigned.
- All rows start **Off**. Set the desired rate and time unit, then switch on the desired keys.
- Start/Stop is centered below the list. Press **F6** or click the button to start or stop.
- The compact window fits the natural column widths and can be resized vertically.
  A scrollbar appears automatically when the key list does not fit; the title and Start/Stop button remain visible.
  Maximum height is limited to the height needed to display all nine rows, or the available display limit.
- Only whole-number rates are accepted: 1–8 per second, 1–60 per minute, and 1–60 per hour.
  A blank entry is allowed only while editing; leaving it restores a valid rate. Switching to a
  smaller range clamps the number to its maximum.
- Keys have independent schedules and may be held concurrently.

### Timing

Each cycle draws two independent inclusive integer offsets, each from −10 to +10 ms:

1. Calculate the base interval = time unit in milliseconds / press count.
2. Draw the frequency offset and set the post-release wait = base interval + frequency offset − 60 ms.
3. Draw the hold offset and hold the key for 60 ms + hold offset.
4. Release the key, wait for the calculated post-release delay, and repeat with new random offsets.

Example: 5 presses per second gives a base interval of 200 ms. With offsets −3 and +4,
the hold is 64 ms and the wait is 137 ms, for a 201 ms cycle. The programmed total is
always within ±20 ms of the base interval and the hold is 50–70 ms. Windows scheduling
and input overhead may add a small amount of time. Missed presses are not caught up in bursts.

The included `Report.pdf` is the original historical project report and describes the previous version.
This README supersedes its interface and timing details.

## Requirements

- **Windows**
- **Python 3.11+** with Tkinter and pip (to run or build from source)
- **Git** (optional, to clone the repository)

## Clone the Project

```powershell
git clone https://github.com/arsenduzgun/metin2automation.git
cd metin2automation
```

Alternatively, download and extract the updated source ZIP. Open the project folder containing `main.py` in a terminal.

## Run the Application

### Install Dependencies

```powershell
py -m pip install -r requirements.txt
```

### Start

```powershell
py main.py
```

Alternatively, double-click `run.bat` to install the dependency and launch the application.

If administrator privileges are required, open Visual Studio Code as administrator and run the same commands.

### Stop

Press **F6** to stop automation, then close the application.

## Create a Windows Executable

The source ZIP does not contain a prebuilt EXE. Build it on Windows using the steps below.

### Install Build Dependencies

```powershell
py -m pip install -r requirements.txt pyinstaller
```

### Build the Executable

```powershell
py -m PyInstaller --onefile --windowed --name metin2automation main.py
```

Alternatively, double-click `build.bat` to install the build dependencies and create the executable.

### Run the Executable

Open:

```text
dist\metin2automation.exe
```

The generated executable can run on Windows without a separate Python installation.

## Run the Automated Tests

```powershell
py -m unittest -v test_engine
```

The tests use simulated keyboard input. Test the application in Notepad before using it in a game, and use automation only where permitted.
