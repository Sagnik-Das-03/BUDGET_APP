@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Budget Tracker Demo Data" cmd /k "%~f0" %*
    exit /b
)

setlocal
cd /d "%~dp0..\backend"

echo ============================================
echo  Budget Tracker - fill the demo profiles
echo ============================================
echo.
echo Adds made-up transactions up to today to the demo account's profiles.
echo Other accounts are never touched. The app can stay open.
echo.

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: backend\.venv isn't set up yet - run run.bat at least once first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m scripts.load_demo %*
set LOAD_RESULT=%errorlevel%

echo.
if not "%LOAD_RESULT%"=="0" (
    echo ERROR: Nothing was added. See output above.
) else (
    echo Done. Reload the page in the browser to see it.
)
echo.
pause
endlocal
