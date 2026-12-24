@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all. A statement dropped on this
REM file comes in as %*.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 if "%~1"=="" (
    start "Budget Tracker - redact a statement" cmd /k "%~f0"
    exit /b
)

setlocal
cd /d "%~dp0.."

echo ============================================
echo  Budget Tracker - redact a statement
echo ============================================
echo.
echo Makes a masked copy of a bank statement (PDF, TXT or CSV) to share when
echo a new format needs a parser: names become xxxx, every number gets other
echo digits, dates and the bank's own words stay. The copy is written beside
echo it as ^<name^>.redacted.txt. Look it over before sharing it.
echo.

set "FILES=%*"
if "%FILES%"=="" set /p "FILES=Drag the statement here and press Enter: "
if "%FILES%"=="" (
    echo Nothing chosen.
    pause
    exit /b 0
)

cd backend
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: backend\.venv isn't set up yet - run run.bat at least once first.
    cd ..
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m app.imports.redact %FILES%
cd ..
echo.
pause
endlocal
