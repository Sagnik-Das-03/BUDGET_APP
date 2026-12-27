@echo off

REM Same double-click-vs-typed-in-a-terminal handling as run.bat - see the
REM comment there for why this is needed at all.
echo %cmdcmdline% | find /i "/c" >nul
if not errorlevel 1 (
    start "Release Windows app" cmd /k "%~f0"
    exit /b
)

setlocal
cd /d "%~dp0.."

echo ============================================
echo  Budget Tracker - publish the Windows setup file
echo ============================================
echo.
echo GitHub makes BudgetTracker-Setup.exe from the tagged commit, tries it on a
echo clean Windows, and attaches it to that tag's release. That takes a few minutes.
echo.

set "GH=gh"
where gh >nul 2>&1 || set "GH=%ProgramFiles%\GitHub CLI\gh.exe"
set "SETUP=BudgetTracker-Setup.exe"

REM Only a tagged, committed version: the app shows that tag as its version.
set "TAG="
for /f %%T in ('git describe --tags --exact-match --match "v*" 2^>nul') do set "TAG=%%T"
if not defined TAG (
    echo ERROR: This commit has no version tag. Tag it first ^(git tag -a v1.x^), then run this again.
    goto :failed
)
git diff --quiet HEAD
if errorlevel 1 (
    echo ERROR: There are uncommitted changes. They would not be in %TAG%.
    goto :failed
)
if not exist ".github\workflows\installer.yml" (
    echo ERROR: %TAG% is older than the setup file. Use a newer version.
    goto :failed
)

echo [1/3] The %TAG% release on GitHub...
call "%GH%" release view %TAG% >nul 2>&1
if errorlevel 1 goto :create
call "%GH%" release view %TAG% --json assets --jq ".assets[].name" 2>nul | find "%SETUP%" >nul
if not errorlevel 1 (
    echo %SETUP% is already in it.
    goto :published
)
REM Published before, by the phone app's script say: that started GitHub's work
REM too. Only start it again if that one isn't running.
call :find_run
if defined RUN goto :watch
echo Already published, without the setup file: asking GitHub to make it...
call "%GH%" workflow run installer.yml --ref %TAG%
if errorlevel 1 goto :refused
goto :wait

:create
REM Publishing starts GitHub's work by itself (.github\workflows\installer.yml).
call "%GH%" release create %TAG% --verify-tag --notes-from-tag --title "%TAG%"
if errorlevel 1 goto :refused

:wait
echo.
echo [2/3] Waiting for GitHub to start...
set "TRIES=0"
:wait_again
call :find_run
if defined RUN goto :watch
set /a TRIES+=1
if %TRIES% geq 20 (
    echo ERROR: GitHub didn't start. See the Actions page of the repository.
    goto :failed
)
ping -n 4 127.0.0.1 >nul
goto :wait_again

:watch
echo.
echo [3/3] Making and trying the setup file...
call "%GH%" run watch %RUN% --exit-status --interval 15
if errorlevel 1 (
    echo.
    echo ERROR: It didn't pass, so nothing was attached. What went wrong:
    echo   gh run view %RUN% --log-failed
    goto :failed
)

:published
echo.
echo Published. The link to send, always the newest version:
echo   https://github.com/Sagnik-Das-03/budget-tracker/releases/latest/download/%SETUP%
echo Phones get their update from tools.bat, 5: this doesn't include it.
echo.
pause
endlocal
exit /b 0

:find_run
REM The run for this tag that hasn't ended yet, if there is one.
set "RUN="
for /f %%R in ('call "%GH%" run list --workflow installer.yml --branch %TAG% --limit 5 --json databaseId^,status --jq "[.[] | select(.status != \"completed\")][0].databaseId // empty" 2^>nul') do set "RUN=%%R"
exit /b 0

:refused
echo ERROR: GitHub refused it. Is gh logged in ^(gh auth status^), and is %TAG% pushed?

:failed
echo.
pause
endlocal
exit /b 1
