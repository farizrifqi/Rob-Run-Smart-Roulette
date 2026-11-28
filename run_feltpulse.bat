@echo off
setlocal
cd /d "%~dp0"

set "PYCMD="
py -3 --version >nul 2>&1 && set "PYCMD=py -3"
if "%PYCMD%"=="" (
    python --version >nul 2>&1 && set "PYCMD=python"
)

if "%PYCMD%"=="" (
    echo [ERROR] Python 3.10+ was not found.
    echo Install Python from https://www.python.org/downloads/ and check "Add python.exe to PATH".
    pause
    exit /b 1
)

echo Starting FeltPulse overlay and dashboard.
echo Autosave spins is off until you turn the toggle on.
%PYCMD% -m pip install PyQt6 opencv-python numpy rapidocr-onnxruntime > run_log.txt 2>&1
if errorlevel 1 (
    echo [ERROR] Package installation failed. See run_log.txt in this folder.
    pause
    exit /b 1
)
%PYCMD% feltpulse.py
if errorlevel 1 pause
