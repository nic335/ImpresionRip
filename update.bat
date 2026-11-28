@echo off
rem Get the latest version of ImpresionRip from GitHub. Double-click this file.
cd /d "%~dp0"

where git >nul 2>nul
if errorlevel 1 (
    echo Git was not found. Install Git for Windows: https://git-scm.com/download/win
    pause
    exit /b 1
)

echo Updating ImpresionRip...
git pull
if errorlevel 1 (
    echo.
    echo Update failed. See the messages above.
    pause
    exit /b 1
)

echo.
echo Done.
pause
