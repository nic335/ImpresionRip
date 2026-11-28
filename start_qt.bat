@echo off
rem Start the EXPERIMENTAL modern ImpresionRip interface (Qt). Double-click this file.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.10+ and tick "Add python.exe to PATH".
    pause
    exit /b 1
)

python -c "import PySide6" >nul 2>nul
if errorlevel 1 (
    echo Installing PySide6 for the new interface...
    python -m pip install -r requirements.txt
)

python -m impresionrip.qt_ui %*
if errorlevel 1 (
    echo.
    echo ImpresionRip closed with an error. See the messages above.
    pause
)
