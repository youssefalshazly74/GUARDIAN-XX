@echo off
setlocal EnableExtensions
set "SCRIPT_DIR=%~dp0"
set "REPO_ROOT=%SCRIPT_DIR%.."
set "TOOL=%REPO_ROOT%\agent\tools\upload_epochs_n8n.py"
set "CONFIG=%SCRIPT_DIR%n8n_upload_config.json"

title GuardianX - Upload Data to n8n

echo ============================================================
echo  GuardianX - Upload Collected Epochs to n8n
echo ============================================================
echo.

set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" (
    set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
)
if not defined PY (
    where py >nul 2>&1
    if %errorlevel%==0 set "PY=py -3"
)
if not defined PY (
    where python >nul 2>&1
    if %errorlevel%==0 set "PY=python"
)

if not defined PY (
    echo ERROR: Python 3 was not found on this computer.
    echo Install Python 3 from https://www.python.org/downloads/ and try again.
    echo.
    pause
    exit /b 1
)

set "PYTHONDONTWRITEBYTECODE=1"
%PY% -B "%TOOL%" --config "%CONFIG%" %*
set "RC=%errorlevel%"

echo.
if %RC%==0 (
    echo Done.
) else (
    echo Upload did not complete ^(exit code %RC%^). See the message above.
)
echo.
pause
exit /b %RC%
