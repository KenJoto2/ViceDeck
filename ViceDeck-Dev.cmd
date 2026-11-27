@echo off
title ViceDeck (Dev Hot-Reload)
setlocal
where py >nul 2>nul && (py -3 "%~dp0dev.py" --port 18420 %* & exit /b %ERRORLEVEL%)
python "%~dp0dev.py" --port 18420 %*
