@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Install on phone" cmd /k "%~f0"
    exit /b
)

setlocal
cd /d "%~dp0.."

echo ============================================
echo  Budget Tracker - install on the connected phone
echo ============================================
echo.

set "PACKAGE=com.sd.budgetdashboard"
REM The same signed build GitHub releases carry, so either can update the other.
set "APK=android\app\build\outputs\apk\release\app-release.apk"
set "ADB="
if defined ANDROID_HOME if exist "%ANDROID_HOME%\platform-tools\adb.exe" set "ADB=%ANDROID_HOME%\platform-tools\adb.exe"
if not defined ADB if exist "%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe" set "ADB=%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"
if not defined ADB (
    echo ERROR: adb not found. Install "Android SDK Platform-Tools" from Android Studio's SDK Manager.
    goto :failed
)

REM The phone is checked before the build, so a missing cable shows at once.
echo [1/3] Looking for the phone...
"%ADB%" start-server >nul 2>&1
set "PHONE="
set "UNAUTHORIZED="
set /a PHONES=0
for /f "skip=1 tokens=1,2" %%A in ('""%ADB%" devices"') do (
    if "%%B"=="unauthorized" set "UNAUTHORIZED=1"
    if "%%B"=="device" (
        set /a PHONES+=1
        if not defined ANDROID_SERIAL set "PHONE=%%A"
        if "%%A"=="%ANDROID_SERIAL%" set "PHONE=%%A"
    )
)
if not defined ANDROID_SERIAL if %PHONES% gtr 1 (
    echo ERROR: More than one phone is connected:
    "%ADB%" devices -l
    echo Unplug the others, or choose one first: set ANDROID_SERIAL=its id from the list
    goto :failed
)
if not defined PHONE (
    if defined UNAUTHORIZED (
        echo ERROR: The phone hasn't allowed this computer. Unlock it, accept "Allow USB debugging", and run this again.
    ) else (
        echo ERROR: No phone found. Connect it by USB, unlock it, and turn on USB debugging in its Developer options.
    )
    goto :failed
)
echo Found %PHONE%

echo.
echo [2/3] Building the app...
pushd android
REM --no-daemon: otherwise Gradle may borrow the one VS Code's Java extension
REM keeps running, whose cut-down Java can't build Android apps (no jlink).
call .\gradlew.bat assembleRelease --no-daemon
if errorlevel 1 (
    popd
    echo.
    echo ERROR: The build failed. See output above.
    goto :failed
)
popd
if not exist "%APK%" (
    echo ERROR: The build reported success but %APK% wasn't found.
    goto :failed
)

REM -r replaces the app and keeps its data. Never uninstall to get past an
REM error: that erases the accounts and the Google keys saved on the phone.
echo.
echo [3/3] Installing. Keep the phone unlocked, it may ask you to allow this...
"%ADB%" -s "%PHONE%" install -r "%APK%"
if errorlevel 1 (
    echo.
    echo ERROR: The phone didn't install it. The app already on it and its data are unchanged.
    echo   USER_RESTRICTED:      allow "Install via USB" in Developer options, and accept on the phone.
    echo   UPDATE_INCOMPATIBLE:  that app is signed with another key. Don't uninstall it, that erases its data.
    echo   VERSION_DOWNGRADE:    the phone already has a newer version.
    goto :failed
)

echo.
echo Installed, with its data kept. Version on the phone:
"%ADB%" -s "%PHONE%" shell dumpsys package %PACKAGE% | findstr versionName
echo Open Budget Tracker on the phone to start it.
echo.
pause
endlocal
exit /b 0

:failed
echo.
pause
endlocal
exit /b 1
