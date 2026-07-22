@echo off
setlocal
title Trading Research Workbench - Setup

rem ===========================================================================
rem  Trading Research Workbench - one-click setup
rem
rem  Prerequisite: Python 3.10 or newer from https://www.python.org/downloads/
rem                (tick "Add python.exe to PATH" in the installer)
rem
rem  Everything else is handled here: this creates a private virtual
rem  environment in .venv\ and installs all dependencies from prebuilt
rem  wheels. No conda, no compiler, no system libraries.
rem
rem  Usage:  install.bat        - core install, asks about the AI extras
rem          install.bat ai     - core install + AI forecast models, no prompt
rem          install.bat core   - core install only, no prompt
rem ===========================================================================

set "PROJECT_DIR=%~dp0"
cd /d "%PROJECT_DIR%"

set "VENV_DIR=%PROJECT_DIR%.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "WANT_AI=0"
set "ASK_AI=1"
if /i "%~1"=="ai"   set "WANT_AI=1" & set "ASK_AI=0"
if /i "%~1"=="core" set "WANT_AI=0" & set "ASK_AI=0"

rem Version probe, kept in a variable so no quoted parentheses ever land
rem inside an if-block (cmd.exe mis-parses those).
set VERCHECK=-c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"

echo.
echo  ===============================================================
echo    Trading Research Workbench - Setup
echo  ===============================================================
echo.

rem --- [1/5] Locate a usable Python -----------------------------------------
echo [1/5] Looking for Python 3.10+ ...

py -3 %VERCHECK% >nul 2>&1
if not errorlevel 1 goto use_py_launcher

python %VERCHECK% >nul 2>&1
if not errorlevel 1 goto use_python

goto no_python

:use_py_launcher
set "PY_CMD=py -3"
goto python_found

:use_python
set "PY_CMD=python"
goto python_found

:python_found
for /f "delims=" %%v in ('%PY_CMD% -c "import sys; print(sys.version.split()[0])"') do set "PY_VER=%%v"
echo       Found Python %PY_VER%.

rem --- [2/5] Create the virtual environment ---------------------------------
echo.
echo [2/5] Preparing virtual environment in .venv\ ...
if exist "%VENV_PY%" goto venv_ready

%PY_CMD% -m venv "%VENV_DIR%"
if errorlevel 1 goto venv_failed
if not exist "%VENV_PY%" goto venv_failed
echo       Created.
goto venv_done

:venv_ready
echo       Existing environment found - reusing it.

:venv_done

rem --- [3/5] Update the installer tooling ------------------------------------
echo.
echo [3/5] Updating pip ...
"%VENV_PY%" -m pip install --upgrade pip --quiet --disable-pip-version-check
if errorlevel 1 goto pip_failed
echo       Done.

rem --- [4/5] Install dependencies -------------------------------------------
if "%ASK_AI%"=="0" goto skip_prompt
echo.
echo  ---------------------------------------------------------------
echo   Optional: AI forecast models ^(Kronos / TimesFM^).
echo   These add roughly 2.5 GB of downloads and take a while.
echo   The app runs fine without them - the Forecast tab simply keeps
echo   its lightweight baseline. You can add them later by running:
echo       install.bat ai
echo  ---------------------------------------------------------------
set /p "AI_ANSWER=  Install the AI forecast models now? [y/N]: "
if /i "%AI_ANSWER%"=="y" set "WANT_AI=1"

:skip_prompt
echo.
if "%WANT_AI%"=="1" goto install_ai

echo [4/5] Installing core packages ^(a few minutes on first run^) ...
"%VENV_PY%" -m pip install -r requirements.txt --disable-pip-version-check
if errorlevel 1 goto install_failed
goto install_done

:install_ai
echo [4/5] Installing core + AI packages ^(large download, please wait^) ...
"%VENV_PY%" -m pip install -r requirements-ai.txt --disable-pip-version-check
if errorlevel 1 goto install_failed

:install_done
echo       Packages installed.

rem --- [5/5] Verify ----------------------------------------------------------
echo.
echo [5/5] Verifying the installation ...
"%VENV_PY%" scripts\verify_install.py
if errorlevel 1 goto verify_failed

echo.
echo  ===============================================================
echo    Setup complete.
echo.
echo    Start the app by double-clicking:  start.bat
echo  ===============================================================
echo.
pause
exit /b 0

rem ===========================================================================
rem  Failure paths - each one says what to do next, in plain language.
rem ===========================================================================

:no_python
echo.
echo  ---------------------------------------------------------------
echo   Python 3.10 or newer was not found.
echo.
echo   1. Download Python from  https://www.python.org/downloads/
echo   2. Run the installer and TICK the box
echo         "Add python.exe to PATH"
echo      on the very first screen.
echo   3. Close this window, open a new one, and run install.bat again.
echo.
echo   Note: the "Python" from the Microsoft Store app does not work
echo   reliably here - please use the installer from python.org.
echo  ---------------------------------------------------------------
echo.
pause
exit /b 1

:venv_failed
echo.
echo   ERROR: could not create the virtual environment in .venv\
echo.
echo   Most likely causes:
echo     - the folder is read-only or synced while locked
echo     - a previous half-finished .venv folder is in the way
echo.
echo   Try deleting the .venv folder, then run install.bat again.
echo.
pause
exit /b 1

:pip_failed
echo.
echo   ERROR: could not update pip. This is almost always a blocked
echo   network connection ^(proxy, VPN or firewall^).
echo   Check your connection and run install.bat again.
echo.
pause
exit /b 1

:install_failed
echo.
echo   ERROR: installing the packages failed. The pip output above
echo   shows which package caused it.
echo.
echo   Most common cause is an interrupted download - simply running
echo   install.bat again resolves it, since finished packages are kept.
echo.
pause
exit /b 1

:verify_failed
echo.
echo   ERROR: the packages installed but the check above failed.
echo   The line marked FAIL names the package that did not load.
echo   Running install.bat again usually repairs a partial install.
echo.
pause
exit /b 1
