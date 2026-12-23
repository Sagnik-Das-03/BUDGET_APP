@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Budget Tracker - start with Windows" cmd /k "%~f0" %*
    exit /b
)

setlocal
cd /d "%~dp0.."

echo ============================================
echo  Budget Tracker - start with Windows
echo ============================================
echo.
echo When it's on, the app starts hidden each time you log in to Windows, and
echo starts again by itself if it ever stops. Open it at http://127.0.0.1:8000
echo as usual. Why it stopped is written to backend\data\logs, one file a day.
echo.

set "BT_ROOT=%CD%\"
set "PY=%CD%\backend\.venv\Scripts\python.exe"
REM It runs the venv's console python.exe under "conhost --headless": no window
REM to close by mistake (the venv's windowless Python opens one on Python 3.13.0,
REM and closing it stopped the app).
set "CONHOST=%SystemRoot%\System32\conhost.exe"
REM BT_STARTUP_DIR is only for testing this script somewhere harmless.
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
if defined BT_STARTUP_DIR set "STARTUP=%BT_STARTUP_DIR%"
set "LINK=%STARTUP%\Budget Tracker.lnk"

set "CHOICE_=%~1"
if not defined CHOICE_ (
    if exist "%LINK%" (echo Now: ON) else (echo Now: OFF)
    echo.
    choice /C NFSC /N /M "[N] turn it on   [F] turn it off   [S] show status   [C] cancel: "
    if errorlevel 4 goto :done
    if errorlevel 3 set "CHOICE_=status"
    if errorlevel 2 if not defined CHOICE_ set "CHOICE_=off"
    if errorlevel 1 if not defined CHOICE_ set "CHOICE_=on"
)

if /i "%CHOICE_%"=="on" goto :on
if /i "%CHOICE_%"=="off" goto :off
if /i "%CHOICE_%"=="status" goto :status
echo Use: autostart.bat on ^| off ^| status
goto :failed

:on
if not exist "%PY%" (
    echo ERROR: backend\.venv isn't set up yet. Run run.bat once first.
    goto :failed
)
if not exist "frontend\dist\index.html" (
    echo ERROR: the website isn't built yet. Run run.bat once first.
    goto :failed
)
powershell -NoProfile -Command ^
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK);" ^
    "$s.TargetPath = $env:CONHOST; $s.Arguments = ('--headless \"{0}\" -m app.core.keeper' -f $env:PY);" ^
    "$s.WorkingDirectory = (Join-Path $env:BT_ROOT 'backend');" ^
    "$s.Description = 'Keeps Budget Tracker running'; $s.Save()"
if not exist "%LINK%" (
    echo ERROR: couldn't add it to the Startup folder.
    goto :failed
)
echo On: it starts with Windows from now on.
REM And now, unless it's already running (then it's left alone).
REM Fully on its own, so it outlives this window.
powershell -NoProfile -Command "Start-Process -FilePath $env:CONHOST -ArgumentList ('--headless \"{0}\" -m app.core.keeper' -f $env:PY) -WorkingDirectory (Join-Path $env:BT_ROOT 'backend') -WindowStyle Hidden"
echo Starting it in the background now...
goto :status

:off
if exist "%LINK%" del /f /q "%LINK%"
pushd backend
"%PY%" -m app.core.keeper stop
popd
echo Off: it won't start with Windows. Start it yourself with run.bat.
goto :done

:status
ping -n 4 127.0.0.1 >nul
if exist "%LINK%" (echo Start with Windows: ON) else (echo Start with Windows: OFF)
pushd backend
"%PY%" -m app.core.keeper status
popd
goto :done

:failed
echo.
pause
endlocal
exit /b 1

:done
echo.
pause
endlocal
exit /b 0
