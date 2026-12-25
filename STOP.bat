@echo off
setlocal EnableExtensions

title Stop Student Expense Tracker

rem Resolve project directory (handles spaces in folder paths)
set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"

set "PYTHON_EXE=%APP_DIR%\runtime\python.exe"
set "LAUNCHER=%APP_DIR%\server_launcher.py"

if not exist "%PYTHON_EXE%" (
    echo [ERROR] Bundled Python runtime not found at:
    echo         "%PYTHON_EXE%"
    if /I not "%~1"=="--no-wait" pause
    exit /b 1
)

pushd "%APP_DIR%"
"%PYTHON_EXE%" "%LAUNCHER%" --stop
set "STOP_CODE=%ERRORLEVEL%"
popd

echo.
if /I not "%~1"=="--no-wait" timeout /t 3 >nul 2>&1
exit /b %STOP_CODE%
