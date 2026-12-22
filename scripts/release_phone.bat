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
echo Builds the signed app from the tagged commit and attaches it to that tag's
echo GitHub release. Phones find it there with "Check" on the app's home screen.
echo.

set "GH=gh"
where gh >nul 2>&1 || set "GH=%ProgramFiles%\GitHub CLI\gh.exe"

REM Only a tagged, committed version: the phone shows that tag as its version.
set "TAG="
for /f %%T in ('git describe --tags --exact-match --match "v*" 2^>nul') do set "TAG=%%T"
if not defined TAG (
    echo ERROR: This commit has no version tag. Tag it first ^(git tag -a v1.x^), then run this again.
    goto :failed
)
git diff --quiet HEAD
if errorlevel 1 (
    echo ERROR: There are uncommitted changes. The app would not match %TAG%.
    goto :failed
)
for /f %%C in ('git rev-list --count HEAD') do set "CODE=%%C"
set "NAME=budget-tracker-%TAG%-%CODE%.apk"

echo [1/2] Building %TAG% ^(update number %CODE%^)...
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
set "OUT=android\app\build\outputs\apk\release"
copy /y "%OUT%\app-release.apk" "%OUT%\%NAME%" >nul || goto :failed

echo.
echo [2/2] Attaching %NAME% to the %TAG% release on GitHub...
"%GH%" release view %TAG% >nul 2>&1
if errorlevel 1 (
    "%GH%" release create %TAG% "%OUT%\%NAME%" --verify-tag --notes-from-tag --title "%TAG%"
) else (
    "%GH%" release upload %TAG% "%OUT%\%NAME%" --clobber
)
if errorlevel 1 (
    echo ERROR: GitHub refused it. Is gh logged in ^(gh auth status^)?
    goto :failed
)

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
