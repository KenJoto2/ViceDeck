@echo off
setlocal EnableExtensions
title ViceDeck Launcher
cd /d "%~dp0"

set "VD_PORT=18420"
set "VD_DEV="
set "VD_BROWSER="
set "VD_INSTALL_EXTRAS="
set "VD_PAUSE="
rem Double-clicked from Explorer runs as "cmd.exe /c ...": keep the window open on errors.
echo(%CMDCMDLINE%| findstr /i /c:" /c " >nul 2>nul && set "VD_PAUSE=1"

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
    set "VD_PORT=%~2"
    shift
    shift
    goto parse_args
)
echo [ViceDeck] Ignoring unknown option: %1
shift
goto parse_args

:after_args
call :validate_port
if errorlevel 1 goto fail

if not exist "app\server.py" (
    echo [ViceDeck] Missing app\server.py next to this launcher.
    echo [ViceDeck] Extract the WHOLE ViceDeck ZIP to a folder first ^(do not run it from inside the ZIP^).
    goto fail
)

call :find_python
if errorlevel 1 (
    echo [ViceDeck] Python 3.10 or newer was not found.
    echo [ViceDeck] Fix: install Python 3.10+ from https://www.python.org/downloads/windows/
    echo [ViceDeck]      and tick "Add python.exe to PATH" ^(the "py" launcher is installed by default^).
    echo [ViceDeck]      Then close this window and run Launch-ViceDeck.bat again.
    goto fail
)
echo [ViceDeck] Using Python: %PY_CMD%

if not exist "workspace" mkdir "workspace" >nul 2>nul
if not exist "workspace\mods\overlay" mkdir "workspace\mods\overlay" >nul 2>nul
if not exist "workspace\data\overlay" mkdir "workspace\data\overlay" >nul 2>nul
if not exist "workspace\saves" mkdir "workspace\saves" >nul 2>nul
if not exist "workspace\cache" mkdir "workspace\cache" >nul 2>nul

if not "%VD_INSTALL_EXTRAS%"=="1" goto after_extras
echo [ViceDeck] Installing optional pywebview embedded window package...
%PY_CMD% -m pip install -r app\requirements.txt
if errorlevel 1 echo [ViceDeck] Warning: pip install failed; ViceDeck will fall back to the browser/tk host.
:after_extras

echo [ViceDeck] Starting ViceDeck on http://127.0.0.1:%VD_PORT%/ ...
if "%VD_DEV%"=="" goto run_window
echo [ViceDeck] Dev live-reload mode enabled.
%PY_CMD% app\dev.py --port %VD_PORT%
goto finish

:run_window
%PY_CMD% app\vicedeck_window.py --port %VD_PORT% %VD_BROWSER%

:finish
set "VD_RC=%ERRORLEVEL%"
if "%VD_RC%"=="0" exit /b 0
echo [ViceDeck] ViceDeck exited with code %VD_RC%. See the messages above ^(and workspace\logs^) for details.
if defined VD_PAUSE pause
exit /b %VD_RC%

:fail
if defined VD_PAUSE pause
exit /b 1

rem ---------------------------------------------------------------------------
rem Subroutines (errorlevel is checked after CALL, outside parenthesized blocks)
rem ---------------------------------------------------------------------------

:validate_port
if "%VD_PORT%"=="" goto bad_port
set "VD_PORT_REST="
for /f "delims=0123456789" %%A in ("%VD_PORT%") do set "VD_PORT_REST=%%A"
if defined VD_PORT_REST goto bad_port
if %VD_PORT% LSS 1 goto bad_port
if %VD_PORT% GTR 65535 goto bad_port
exit /b 0
:bad_port
echo [ViceDeck] Invalid --port value "%VD_PORT%". Use a number between 1 and 65535, e.g. --port 18420
exit /b 1

:find_python
set "PY_CMD="
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 goto try_python
set "PY_CMD=py -3"
exit /b 0
:try_python
where python >nul 2>nul
if errorlevel 1 exit /b 1
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 exit /b 1
set "PY_CMD=python"
exit /b 0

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
