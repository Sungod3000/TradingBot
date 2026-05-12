@echo off
setlocal

rem --- Trading Research Workbench launcher --------------------------------
rem Activates the conda env (so numpy/TA-Lib DLLs resolve), then starts the
rem Streamlit app and opens it in the default browser.
rem -------------------------------------------------------------------------

set "CONDA_ROOT=C:\Users\fried\miniconda3"
set "CONDA_ENV=equity-research"
set "PROJECT_DIR=%~dp0"
set "APP_FILE=app.py"
set "PORT=8520"

if not exist "%CONDA_ROOT%\Scripts\activate.bat" (
    echo [start.bat] ERROR: conda not found at "%CONDA_ROOT%".
    echo Edit start.bat and update CONDA_ROOT to your miniconda/anaconda install path.
    pause
    exit /b 1
)

if not exist "%CONDA_ROOT%\envs\%CONDA_ENV%" (
    echo [start.bat] ERROR: conda env "%CONDA_ENV%" not found.
    echo Create it with:
    echo     conda create -n %CONDA_ENV% python=3.11 -y
    echo     conda activate %CONDA_ENV%
    echo     conda install -c conda-forge ta-lib -y
    echo     pip install streamlit plotly backtrader yfinance scikit-learn pandas numpy requests
    pause
    exit /b 1
)

cd /d "%PROJECT_DIR%"

if not exist "%APP_FILE%" (
    echo [start.bat] ERROR: %APP_FILE% not found in "%PROJECT_DIR%".
    pause
    exit /b 1
)

echo [start.bat] Activating conda env "%CONDA_ENV%"...
call "%CONDA_ROOT%\Scripts\activate.bat" "%CONDA_ENV%"
if errorlevel 1 (
    echo [start.bat] ERROR: failed to activate conda env "%CONDA_ENV%".
    pause
    exit /b 1
)

echo [start.bat] Launching Streamlit on http://localhost:%PORT% ...
echo [start.bat] Press Ctrl+C in this window to stop the server.
echo.

streamlit run "%APP_FILE%" --server.port %PORT% --server.headless false
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo [start.bat] Streamlit exited with code %RC%.
    pause
)

endlocal
exit /b %RC%
