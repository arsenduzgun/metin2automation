# metin2automation

A configurable Windows desktop application for automating keyboard input.

## Requirements

- **Windows**
- **Python 3.11+** with Tkinter and pip (to run or build from source)
- **Git** (optional, to clone the repository)

## Clone the Project

```powershell
git clone https://github.com/arsenduzgun/metin2automation.git
cd metin2automation
```

Alternatively, download and extract the project ZIP. Open the project folder containing `main.py` in a terminal.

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

## Credits

Original v2 application credited to Halil Ural.
