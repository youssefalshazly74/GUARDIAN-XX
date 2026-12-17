@echo off
setlocal EnableExtensions
set "ROOT=%~dp0"
set "TOOL=%ROOT%requirements.txt"
set "DIAG=%USERPROFILE%\Desktop\GuardianX-problem-report.txt"
if not exist "%USERPROFILE%\Desktop\" set "DIAG=%USERPROFILE%\GuardianX-problem-report.txt"
title GuardianX - First-Time Setup

echo  ============================================================
echo   GuardianX - first-time setup
echo  ============================================================
echo.
echo  This installs the three libraries GuardianX needs. Run it once
echo  per laptop, before the Phase 0 and Phase 1 tests.
echo.

REM Running from inside a zip looks exactly like a crash: Windows copies the
REM one file you double-clicked into a temp folder and runs it there, alone.
echo "%ROOT%" | findstr /i "AppData\Local\Temp" >nul
if %errorlevel%==0 goto :insidezip
if not exist "%TOOL%" goto :nofiles

set "PY="
python -c "import sys" >nul 2>&1
if %errorlevel%==0 set "PY=python"
if defined PY goto :havepy
py -c "import sys" >nul 2>&1
if %errorlevel%==0 set "PY=py"
:havepy
if not defined PY goto :nopython

echo  Using:
%PY% -c "import sys; print('   Python ' + sys.version.split()[0] + '  at  ' + sys.executable)"
echo.
echo  Installing libraries...
echo  ------------------------------------------------------------
%PY% -m pip install --disable-pip-version-check -r "%TOOL%"
echo  ------------------------------------------------------------
echo.

REM Verify rather than trust pip's exit code: a partially satisfied install
REM still exits 0 often enough that "pip said fine" is not "the import works".
%PY% -c "import pynput, psutil, yaml; print('OK - hooks, process info and config parsing all import cleanly.')"
if errorlevel 1 goto :verifyfailed

echo.
echo  ============================================================
echo   Setup complete. You can now run:
echo     TEST Phase 0 - Sensor Accuracy.bat
echo     TEST Phase 1 - Agent Overhead.bat
echo  ============================================================
goto :done

:verifyfailed
> "%DIAG%" (
  echo ============================================================
  echo  Setup did NOT complete - the libraries still will not load.
  echo ============================================================
  echo.
  echo pip appeared to run, but the libraries still cannot be imported.
  echo.
  echo The most common cause is having more than one Python installed,
  echo so pip installs into one of them and the launcher runs another.
  echo.
  echo Send back the pip output shown in the window above this line.
)
goto :failed

:insidezip
> "%DIAG%" (
  echo ============================================================
  echo  GuardianX is being run from INSIDE the zip file.
  echo ============================================================
  echo.
  echo It is running from here:
  echo   %ROOT%
  echo ...which is a temporary folder Windows made for one single file.
  echo.
  echo When you double-click a file inside a zip, Windows copies ONLY
  echo that one file somewhere temporary and runs it alone. The rest of
  echo the program is not there, so nothing can possibly work.
  echo.
  echo FIX: close this window. Right-click GuardianX-Tester-Package.zip,
  echo      choose "Extract All", and run the launcher from the folder
  echo      that extracting creates.
)
goto :failed

:nofiles
> "%DIAG%" (
  echo ============================================================
  echo  GuardianX is not fully copied to this computer.
  echo ============================================================
  echo.
  echo This launcher looks for the program next to itself, at:
  echo   %TOOL%
  echo.
  echo That file is not there. You have the launcher but not the program.
  echo.
  echo This is what happens when the .bat files are downloaded one at a
  echo time from Drive instead of downloading the single zip package.
  echo.
  echo FIX: get GuardianX-Tester-Package.zip, extract it, and run this
  echo      from inside the extracted folder. That folder MUST contain
  echo      sub-folders named 'agent' and 'shared'. If you cannot see
  echo      those two folders, you do not have the program yet.
  echo.
  echo What this folder actually contains right now:
  echo ------------------------------------------------------------
)
dir /b "%ROOT%" >> "%DIAG%"
echo ------------------------------------------------------------ >> "%DIAG%"
goto :failed

:nopython
> "%DIAG%" (
  echo ============================================================
  echo  Python is not installed, or was installed without PATH.
  echo ============================================================
  echo.
  echo Install Python 3.11 or newer from:
  echo   https://www.python.org/downloads/
  echo.
  echo On the FIRST screen of the installer, tick this box:
  echo   [x] Add python.exe to PATH
  echo.
  echo If Python IS already installed, it was almost certainly installed
  echo without that box ticked. Re-run the installer, choose Modify, and
  echo enable it. You do not need to uninstall anything.
  echo.
  echo Then run: SETUP - First Time On This Laptop.bat
)
goto :failed

:nodeps
> "%DIAG%" (
  echo ============================================================
  echo  Python works, but GuardianX's libraries are missing.
  echo ============================================================
  echo.
  echo Run this first, in this same folder:
  echo   SETUP - First Time On This Laptop.bat
  echo.
  echo It takes about a minute and is only needed once per laptop.
)
goto :failed

:failed
type "%DIAG%"
echo.
echo ------------------------------------------------------------
echo  THIS IS NOT A CRASH. The problem is explained above.
echo  The same text was saved to:
echo  %DIAG%
echo  Send that file back if you are stuck.
echo ------------------------------------------------------------
goto :done

:done
echo.
pause
endlocal
