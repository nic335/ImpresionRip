@echo off
rem Start ImpresionRip. Double-click this file.
rem Runs from this folder so the "impresionrip" package is found.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.10+ and tick "Add python.exe to PATH".
    pause
    exit /b 1
)

python -m impresionrip.main
if errorlevel 1 (
    echo.
    echo ImpresionRip closed with an error. See the messages above.
    pause
)
