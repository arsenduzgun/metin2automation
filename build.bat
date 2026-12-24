@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fail
py -m PyInstaller --onefile --windowed --name metin2automation main.py
if errorlevel 1 goto fail
echo Build completed. Open dist\metin2automation.exe
pause
exit /b 0
:fail
echo Build failed. See the error above.
pause
exit /b 1
