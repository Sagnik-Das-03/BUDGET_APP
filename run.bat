@echo off

REM Double-clicking a .bat makes Explorer launch it as "cmd.exe /c <path>" - a throwaway
REM console that Windows tears down the instant the script's last line runs, no matter how
REM many "pause" statements are inside it (the window itself is closed by the parent, not
REM by this script). Typing "run.bat" at an already-open cmd/PowerShell prompt does NOT
REM have "/c" in its command line, so this only fires for the double-click case - it
REM relaunches into a "cmd /k" window, which Windows leaves open after the script ends
REM or crashes, until you close it or type "exit" yourself.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Budget Tracker" cmd /k "%~f0"
    exit /b
)

setlocal
cd /d "%~dp0"

echo ============================================
echo  Budget Tracker launcher
echo ============================================
echo.

echo [1/6] Checking for Python 3.13...
py -3.13 --version
if errorlevel 1 (
    echo.
    echo ERROR: Python 3.13 not found via "py -3.13". Install it from python.org, then re-run this script.
    pause
    exit /b 1
)

echo.
echo [2/6] Checking for Node.js / npm...
call npm --version
if errorlevel 1 (
    echo.
    echo ERROR: npm not found. Install Node.js from nodejs.org, then re-run this script.
    pause
    exit /b 1
)

echo.
echo [3/6] Installing frontend dependencies...
cd frontend
call npm install
if errorlevel 1 (
    echo.
    echo ERROR: Frontend dependency install failed. See output above.
    cd ..
    pause
    exit /b 1
)

echo.
echo [4/6] Building frontend...
call npm run build
if errorlevel 1 (
    echo.
    echo ERROR: Frontend build failed. See output above.
    cd ..
    pause
    exit /b 1
)
cd ..

echo.
echo [5/6] Setting up backend virtual environment...
cd backend

REM Checks for Scripts\activate.bat specifically, not just the bare .venv
REM folder - a venv interrupted partway through creation (closed terminal,
REM killed process, disk full) can leave a .venv directory that EXISTS but
REM has no activate.bat/pip.exe/pyvenv.cfg inside, just whatever got copied
REM before the interruption. The old bare "if exist .venv" check treated
REM that as a normal "reuse it" case, so `call activate.bat` failed with a
REM confusing "not recognized" error, silently fell through to whatever
REM `python`/`pip` happened to be on PATH (the SYSTEM install, not this
REM venv), and every install after that ran against the wrong Python
REM entirely - the actual error (e.g. a dependency needing a newer Python
REM than the system one) then looked unrelated to the real cause.
if exist ".venv\Scripts\activate.bat" (
    echo Reusing existing virtual environment from a previous run...
) else (
    if exist ".venv" (
        echo Found an incomplete .venv from an interrupted previous run - removing it first...
        rmdir /s /q ".venv"
    )
    echo Creating virtual environment - Python 3.13...
    py -3.13 -m venv .venv
    if errorlevel 1 (
        echo.
        echo ERROR: Failed to create the virtual environment.
        cd ..
        pause
        exit /b 1
    )
    if not exist ".venv\Scripts\activate.bat" (
        echo.
        echo ERROR: venv creation reported success but .venv\Scripts\activate.bat
        echo is still missing - something is wrong with this Python 3.13 install.
        cd ..
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"

echo Upgrading pip...
python -m pip install --upgrade pip
if errorlevel 1 (
    echo.
    echo ERROR: Failed to upgrade pip.
    call ".venv\Scripts\deactivate.bat" 2>nul
    cd ..
    pause
    exit /b 1
)

echo Installing backend dependencies (fast no-op if already up to date)...
python -m pip install -r requirements.txt && python -m pip install --no-deps -r requirements-nodeps.txt
if errorlevel 1 (
    echo.
    echo ERROR: Failed to install backend dependencies. See output above.
    call ".venv\Scripts\deactivate.bat" 2>nul
    cd ..
    pause
    exit /b 1
)

if not exist ".env" (
    echo Creating .env from .env.example - edit it to add your Google credentials later.
    copy .env.example .env >nul
)

if not exist "data" mkdir data

echo.
REM Already kept running in the background (tools.bat > Start with Windows)? Then the freshly
REM built website is what it serves from now on: just open it.
powershell -NoProfile -Command "try { if ((Invoke-WebRequest -Uri 'http://127.0.0.1:8000/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { exit 0 } } catch {}; exit 1"
if not errorlevel 1 (
    echo Budget Tracker is already running in the background - opening it.
    echo To stop it or change that, use tools.bat ^> Start with Windows.
    start "" http://127.0.0.1:8000
    call ".venv\Scripts\deactivate.bat" 2>nul
    cd ..
    echo.
    pause
    endlocal
    exit /b 0
)
echo [6/6] Starting Budget Tracker...
echo   Its addresses appear below when it is ready.
echo   Press Ctrl+C in this window to stop the server.
echo   (backend\.venv and frontend\node_modules are kept between runs so the
echo    next launch is fast - you'll be asked at the end if you want them cleared.)
echo.
REM Opening the browser right here (before uvicorn below has even started
REM listening) raced it every single launch - the page loaded against
REM nothing yet and showed a connection error until you manually hit
REM refresh once the server came up a few seconds later (local AI model
REM warm-up alone can take several seconds, and uvicorn won't accept any
REM connection - /health included - until that finishes). This spawns a
REM separate, minimized, detached process that pings /health and only
REM opens the browser once it actually gets a response, capped at 30
REM tries (~30s) so it gives up quietly instead of polling forever if
REM startup fails outright - the main script moves straight on to running
REM uvicorn in the foreground below, not blocked by the polling.
start "" /min powershell -NoProfile -WindowStyle Hidden -Command ^
    "for ($i = 0; $i -lt 30; $i++) { try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/health' -UseBasicParsing -TimeoutSec 1; if ($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:8000'; break } } catch {}; Start-Sleep -Seconds 1 }"
python -m app
if errorlevel 1 (
    echo.
    echo ERROR: The backend server exited with an error. See output above.
)

call ".venv\Scripts\deactivate.bat" 2>nul
cd ..

echo.
echo ============================================
echo  Budget Tracker has stopped.
echo ============================================
echo.
choice /C YN /N /M "Clear backend\.venv and frontend\node_modules to free disk space? [Y/N]: "
if errorlevel 2 goto :skip_clear
echo.
echo Removing backend\.venv...
if exist "backend\.venv" rmdir /s /q "backend\.venv" 2>nul
echo Removing frontend\node_modules...
if exist "frontend\node_modules" rmdir /s /q "frontend\node_modules" 2>nul
echo Done - next launch will reinstall both from scratch.

:skip_clear
echo.
pause
endlocal
