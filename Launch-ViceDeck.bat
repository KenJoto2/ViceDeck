@echo off
setlocal EnableExtensions
title ViceDeck Launcher
cd /d "%~dp0"

set "VD_PORT=18420"
set "VD_DEV="
set "VD_BROWSER="
set "VD_INSTALL_EXTRAS="

:parse_args
if "%~1"=="" goto after_args
if /I "%~1"=="--help" goto show_help
if /I "%~1"=="-h" goto show_help
if /I "%~1"=="--dev" (
    set "VD_DEV=--dev"
    shift
    goto parse_args
)
if /I "%~1"=="--browser" (
    set "VD_BROWSER=--browser"
    shift
    goto parse_args
)
if /I "%~1"=="--install-extras" (
    set "VD_INSTALL_EXTRAS=1"
    shift
    goto parse_args
)
if /I "%~1"=="--port" (
    if not "%~2"=="" (
        set "VD_PORT=%~2"
        shift
    )
    shift
    goto parse_args
)
shift
goto parse_args

:after_args
if not exist "app\server.py" (
    echo [ViceDeck] Missing app\server.py. Re-extract the full ViceDeck ZIP folder before running.
    exit /b 1
)

set "PY_CMD="
where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if %ERRORLEVEL%==0 set "PY_CMD=py -3"
)
if "%PY_CMD%"=="" (
    where python >nul 2>nul
    if %ERRORLEVEL%==0 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
        if %ERRORLEVEL%==0 set "PY_CMD=python"
    )
)
if "%PY_CMD%"=="" (
    echo [ViceDeck] Python 3.10+ was not found on PATH.
    echo [ViceDeck] Install Python 3.10+ from https://www.python.org/downloads/ and check "Add Python to PATH".
    pause
    exit /b 1
)

if not exist "workspace" mkdir "workspace" >nul 2>nul
if not exist "workspace\mods\overlay" mkdir "workspace\mods\overlay" >nul 2>nul
if not exist "workspace\data\overlay" mkdir "workspace\data\overlay" >nul 2>nul
if not exist "workspace\saves" mkdir "workspace\saves" >nul 2>nul
if not exist "workspace\cache" mkdir "workspace\cache" >nul 2>nul

if "%VD_INSTALL_EXTRAS%"=="1" (
    echo [ViceDeck] Installing optional pywebview embedded window package...
    %PY_CMD% -m pip install -r app\requirements.txt
)

echo [ViceDeck] Starting ViceDeck on http://127.0.0.1:%VD_PORT%/ ...
if not "%VD_DEV%"=="" (
    echo [ViceDeck] Dev live-reload mode enabled.
    %PY_CMD% app\dev.py --port %VD_PORT%
    exit /b %ERRORLEVEL%
)

%PY_CMD% app\vicedeck_window.py --port %VD_PORT% %VD_BROWSER%
exit /b %ERRORLEVEL%

:show_help
echo.
echo ViceDeck - Zero-Warning Standalone PC Edition Manager
echo.
echo Usage:
echo   Launch-ViceDeck.bat [options]
echo.
echo Options:
echo   --port ^<N^>          Listen port (default: 18420)
echo   --browser           Open directly in default browser with mini host controller
echo   --dev               Start live-reloading backend + desktop window
echo   --install-extras    Install optional pywebview embedded desktop window via pip
echo   --help, -h          Show this help message
echo.
exit /b 0
