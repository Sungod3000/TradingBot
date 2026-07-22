@echo off
setlocal
title Trading Research Workbench

rem ===========================================================================
rem  Trading Research Workbench - launcher
rem
rem  Double-click this file to start the app. If the environment has not been
rem  set up yet it runs install.bat for you first.
rem
rem  Stop the app with Ctrl+C in this window, or just close it.
rem ===========================================================================

set "PROJECT_DIR=%~dp0"
cd /d "%PROJECT_DIR%"

set "VENV_PY=%PROJECT_DIR%.venv\Scripts\python.exe"
set "APP_FILE=app.py"
set "PORT=8520"

if not exist "%APP_FILE%" goto missing_app

rem --- First run? Set up the environment before launching. -------------------
if exist "%VENV_PY%" goto launch

echo.
echo  No environment found yet - running the setup first.
echo.
call "%PROJECT_DIR%install.bat" core
if errorlevel 1 goto setup_failed
if not exist "%VENV_PY%" goto setup_failed

:launch
echo.
echo  ===============================================================
echo    Trading Research Workbench
echo    Starting on http://localhost:%PORT%
echo    Your browser opens automatically in a moment.
echo    Press Ctrl+C in this window to stop the app.
echo  ===============================================================
echo.

"%VENV_PY%" -m streamlit run "%APP_FILE%" --server.port %PORT% --server.headless false
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" goto run_failed
exit /b 0

rem ===========================================================================

:missing_app
echo.
echo   ERROR: %APP_FILE% was not found in
echo     "%PROJECT_DIR%"
echo.
echo   If you downloaded the ZIP from GitHub, make sure you extracted it
echo   first and are running start.bat from inside the extracted folder.
echo.
pause
exit /b 1

:setup_failed
echo.
echo   Setup did not finish, so the app was not started.
echo   Please read the messages above, then run install.bat again.
echo.
pause
exit /b 1

:run_failed
echo.
echo   The app exited with code %RC%.
echo.
echo   If this happened right at startup, the environment may be
echo   incomplete - running install.bat again usually fixes it.
echo   If port %PORT% is already in use, edit the PORT line near the
echo   top of this file and pick another number, e.g. 8521.
echo.
pause
exit /b %RC%
