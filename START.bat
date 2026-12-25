@echo off
setlocal EnableExtensions

title Student Expense Tracker Server

rem Resolve project directory (handles spaces in folder paths)
set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"

set "PYTHON_EXE=%APP_DIR%\runtime\python.exe"
set "LAUNCHER=%APP_DIR%\server_launcher.py"

if not exist "%PYTHON_EXE%" (
    echo ========================================
    echo   STUDENT EXPENSE TRACKER - START ERROR
    echo ========================================
    echo.
    echo [ERROR] Bundled Python runtime was not found:
    echo         "%PYTHON_EXE%"
    echo.
    echo Please make sure you extracted the ENTIRE ZIP archive
    echo using "Extract All" before double-clicking START.bat.
    echo.
    pause
    exit /b 1
)

if not exist "%LAUNCHER%" (
    echo [ERROR] Launcher script missing: "%LAUNCHER%"
    pause
    exit /b 1
)

pushd "%APP_DIR%"
"%PYTHON_EXE%" "%LAUNCHER%"
set "EXIT_CODE=%ERRORLEVEL%"
popd

if not "%EXIT_CODE%"=="0" (
    echo.
    echo Startup exited with error code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
