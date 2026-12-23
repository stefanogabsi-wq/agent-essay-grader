@echo off
rem Agent Essay Grader - start file for Windows.
rem Double-click this file. The first time, Windows may ask you to confirm (see docs\install-windows.md).
rem It installs "uv" (the free tool that runs the app) if it is missing, then starts the app
rem and opens your browser. Keep this window open while you mark; close it to stop the app.
rem
rem Your work is saved in:  Documents\Agent Essay Grader
rem Your settings (AI key): %APPDATA%\Agent Essay Grader\.env

setlocal
chcp 65001 >nul
title Agent Essay Grader
cd /d "%~dp0"

echo.
echo   Agent Essay Grader
echo   ------------------
echo.

rem uv installs into %USERPROFILE%\.local\bin (older versions: %USERPROFILE%\.cargo\bin)
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"

where uv >nul 2>nul
if errorlevel 1 goto install_uv
goto run_app

:install_uv
echo   First start: installing uv, the free tool that runs the app (about one minute).
echo   It comes from astral.sh, the makers of uv.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if errorlevel 1 goto install_failed
where uv >nul 2>nul
if errorlevel 1 goto not_found
goto run_app

:run_app
echo   Starting the app. The first start downloads what it needs and takes a few minutes.
echo   Your browser opens by itself when the app is ready.
echo.
rem Shown, not quiet: the first download takes minutes and must not look frozen.
uv sync --frozen --no-dev
if errorlevel 1 goto download_failed
uv run --quiet --frozen --no-dev python packaging\launcher.py
if errorlevel 1 goto app_failed
goto end

:install_failed
echo.
echo   Could not install uv. Check your internet connection and try again.
echo   If it still fails, follow docs\install-windows.md, section "If something goes wrong".
goto pause_end

:not_found
echo.
echo   uv was installed but cannot be found. Close this window and double-click the file again.
goto pause_end

:download_failed
echo.
echo   The download did not finish. Check your internet connection and double-click the file again.
goto pause_end

:app_failed
echo.
echo   The app stopped with an error. The message above says why.
goto pause_end

:pause_end
echo.
pause
exit /b 1

:end
endlocal
