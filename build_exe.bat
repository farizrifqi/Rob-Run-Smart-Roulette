@echo off
setlocal
cd /d "%~dp0"

set "PYCMD="
py -3 --version >nul 2>&1 && set "PYCMD=py -3"
if "%PYCMD%"=="" (
    python --version >nul 2>&1 && set "PYCMD=python"
)

if "%PYCMD%"=="" (
    echo [ERROR] Python 3.10+ was not found on this PC.
    echo Download Python from https://www.python.org/downloads/
    echo Check "Add python.exe to PATH" during installation, then re-run this file.
    pause
    exit /b 1
)

echo Building FeltPulse. This can take a few minutes.
echo Installing packages only if they are missing. Existing versions are left as they are.
%PYCMD% -m pip install PyQt6 opencv-python numpy rapidocr-onnxruntime pyinstaller > build_log.txt 2>&1
if errorlevel 1 (
    echo [ERROR] Package installation failed. See build_log.txt in this folder.
    pause
    exit /b 1
)

%PYCMD% -m PyInstaller --noconfirm --windowed --onedir --name "FeltPulse" --collect-all rapidocr_onnxruntime --collect-all onnxruntime --add-data "public;public" feltpulse.py >> build_log.txt 2>&1
if errorlevel 1 (
    echo [ERROR] Build failed. See build_log.txt in this folder.
    pause
    exit /b 1
)

echo.
echo ================================================================
echo DONE. Double-click dist\FeltPulse\FeltPulse.exe
echo That starts the overlay and the dashboard together.
echo Autosave spins is off until you turn the toggle on.
echo ================================================================
pause
