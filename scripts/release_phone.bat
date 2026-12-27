@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Release phone app" cmd /k "%~f0"
    exit /b
)

setlocal
cd /d "%~dp0.."

echo ============================================
echo  Budget Tracker - publish the phone app to GitHub
echo ============================================
echo.
echo Builds the signed app from the tagged commit, checks its signature and version,
echo and attaches it to that tag's GitHub release. Phones find it there with "Check" on the app's home screen.
echo.

REM The checks, build, signature check and upload: scripts\release.py.
py -3.13 -I scripts\release.py
if errorlevel 1 goto :failed

echo.
echo Published. Phones on an older version offer it within six hours, or at once with "Check".
echo.
pause
endlocal
exit /b 0

:failed
echo.
pause
endlocal
exit /b 1
