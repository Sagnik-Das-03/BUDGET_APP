@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Sync Android App" cmd /k "%~f0"
    exit /b
)

setlocal
cd /d "%~dp0"

echo ============================================
echo  Budget Tracker (Android) - sync frontend + backend
echo ============================================
echo.
echo There is only ONE frontend and ONE backend - the Gradle build copies both
echo into the Android app, which hosts the real app read-only (see
echo android\app\build.gradle.kts and android\app\src\main\python\server.py).
echo The finished APK is then copied into your Google Drive folder, so it's
echo one step from here to installing it on your phone.
echo.

echo.
echo Building the frontend, syncing both into the Android app, building the APK...
cd android
REM --no-daemon: otherwise Gradle may borrow the one VS Code's Java extension
REM keeps running, whose cut-down Java can't build Android apps (no jlink).
call gradlew.bat assembleDebug --no-daemon
if errorlevel 1 (
    echo.
    echo ERROR: Gradle build failed. See output above.
    cd ..
    pause
    exit /b 1
)
cd ..

set APK_SRC=android\app\build\outputs\apk\debug\app-debug.apk
REM Where the APK is copied. Set APK_DRIVE_DIR (e.g. "setx APK_DRIVE_DIR D:\Drive")
REM to use another Drive letter or folder instead of editing this file.
set "DRIVE_DIR=G:\My Drive"
if defined APK_DRIVE_DIR set "DRIVE_DIR=%APK_DRIVE_DIR%"
if not exist "%APK_SRC%" (
    echo.
    echo ERROR: Build reported success but %APK_SRC% wasn't found.
    pause
    exit /b 1
)
if not exist "%DRIVE_DIR%" (
    echo.
    echo WARNING: %DRIVE_DIR% doesn't exist - is Google Drive for desktop running?
    echo The APK is still available locally at %APK_SRC%.
    pause
    exit /b 1
)
REM Each build gets its own timestamped filename (batch's %date%/%time% vary
REM by Windows locale and can't be trusted to parse the same way on every
REM machine, so PowerShell's Get-Date formats it instead) - lets you tell
REM builds apart in Drive, e.g. if you need to grab a specific one later.
for /f %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmm"') do set BUILD_VERSION=%%T
set APK_NAME=BudgetTracker-debug-%BUILD_VERSION%.apk

copy /y "%APK_SRC%" "%DRIVE_DIR%\%APK_NAME%" >nul
if errorlevel 1 (
    echo.
    echo ERROR: Failed to copy the APK into %DRIVE_DIR%.
    pause
    exit /b 1
)
echo Done - %DRIVE_DIR%\%APK_NAME%

REM Only delete older builds AFTER the new one is confirmed in place, so a
REM failed upload never leaves you with zero APKs in Drive. Keeps exactly
REM one copy there at a time instead of accumulating one per sync run forever.
for %%F in ("%DRIVE_DIR%\BudgetTracker-debug-*.apk") do (
    if /i not "%%~nxF"=="%APK_NAME%" (
        del /f /q "%%F"
        echo Removed old build: %%~nxF
    )
)

echo.
echo ============================================
echo  Sync complete - APK built and copied to Google Drive
echo ============================================
echo.
pause
endlocal
