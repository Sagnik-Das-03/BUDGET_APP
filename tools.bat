@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all. "window" tells the copy in
REM the new window that Quit may close it.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Budget Tracker - tools" cmd /k "%~f0" window
    exit /b
)

setlocal
cd /d "%~dp0"

REM Each choice runs one script from scripts\, which can also be run on its own.
REM They pause when done, then this menu comes back.
:menu
cls
echo ============================================
echo  Budget Tracker - tools
echo ============================================
echo.
echo   1  Start with Windows    (turn on, turn off, or status)
echo   2  Sync now              (one sync, without opening the app)
echo   3  Fill demo profiles    (the demo account only)
echo   6  Redact a statement    (a masked copy, safe to share for a new parser)
echo.
echo   Phone app
echo   4  Install on the phone  (connected by USB, keeps its data)
echo   5  Publish to GitHub     (after a version tag; phones update from there)
echo.
echo   Windows app
echo   7  Publish to GitHub     (after a version tag; the setup file to send to others)
echo.
echo   Q  Quit
echo.
choice /c 12345Q67 /n /m "Choose: "
if errorlevel 8 (call "scripts\release_windows.bat" & goto :menu)
if errorlevel 7 (call "scripts\redact.bat" & goto :menu)
if errorlevel 6 goto :quit
if errorlevel 5 (call "scripts\release_phone.bat" & goto :menu)
if errorlevel 4 (call "scripts\install_phone.bat" & goto :menu)
if errorlevel 3 (call "scripts\load_demo.bat" & goto :menu)
if errorlevel 2 (call "scripts\sync_now.bat" & goto :menu)
if errorlevel 1 (call "scripts\autostart.bat" & goto :menu)
goto :menu

:quit
endlocal
if "%~1"=="window" exit
exit /b 0
