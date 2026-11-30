@echo off
setlocal
cd /d "%~dp0"

:: If CLI arguments were passed (--headless, --print-config, --show-env, etc.),
:: run synchronously in the console so output is visible.
if not "%~1"=="" goto :cli

:: GUI double-click mode: prefer pyw / pythonw so no black console window lingers.
py -3 -c "import tkinter" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    where pyw >nul 2>&1
    if %ERRORLEVEL% EQU 0 (
        start "" pyw -3 tools\launcher\mlb16_launcher.py
        exit /b 0
    )
    start "" py -3 tools\launcher\mlb16_launcher.py
    exit /b 0
)

python -c "import tkinter" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    where pythonw >nul 2>&1
    if %ERRORLEVEL% EQU 0 (
        start "" pythonw tools\launcher\mlb16_launcher.py
        exit /b 0
    )
    start "" python tools\launcher\mlb16_launcher.py
    exit /b 0
)

:: Check if Python is installed but missing tkinter
py -3 --version >nul 2>&1
if %ERRORLEVEL% EQU 0 goto :missing_tk
python --version >nul 2>&1
if %ERRORLEVEL% EQU 0 goto :missing_tk

echo.
echo [MLB 16 Launcher] Python 3 was not found on your PATH.
echo Install Python 3.10+ from https://www.python.org/downloads/
echo (or run: winget install Python.Python.3.12)
echo Make sure "Add Python to PATH" and "tcl/tk and IDLE" are checked.
echo.
pause
exit /b 1

:missing_tk
echo.
echo [MLB 16 Launcher] Python is installed, but Tkinter (GUI support) is missing.
echo Re-run the Python installer, choose Modify, and check "tcl/tk and IDLE".
echo.
pause
exit /b 1

:cli
py -3 --version >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    py -3 tools\launcher\mlb16_launcher.py %*
    exit /b %ERRORLEVEL%
)
python tools\launcher\mlb16_launcher.py %*
if %ERRORLEVEL% NEQ 0 pause
exit /b %ERRORLEVEL%
