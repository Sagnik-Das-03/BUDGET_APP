# Installs, uses, updates and removes the real setup file, as a new user would.
# Only for GitHub's throwaway Windows (.github/workflows/installer.yml): on a
# computer with Budget Tracker it would act on that one.
param([Parameter(Mandatory)][string]$Setup)
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'Only on GitHub: this would touch the Budget Tracker of this computer.' }

$app = "$env:LOCALAPPDATA\Programs\Budget Tracker"
$data = "$env:LOCALAPPDATA\BudgetTracker"
$url = 'http://127.0.0.1:8000'
$startMenu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Budget Tracker.lnk"
$withWindows = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Budget Tracker.lnk"

function Check($what, $ok) { if (-not $ok) { throw "FAILED: $what" }; "ok  $what" }
function Answers { try { (Invoke-RestMethod "$url/health" -TimeoutSec 3).status -eq 'ok' } catch { $false } }
function Install($tasks) {
  $p = Start-Process $Setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', "/TASKS=$tasks", "/LOG=$env:RUNNER_TEMP\setup.log" -Wait -PassThru
  if ($p.ExitCode) { Get-Content "$env:RUNNER_TEMP\setup.log" -Tail 40; throw "Setup ended with $($p.ExitCode)" }
}
# Through the shortcut itself, so its paths are tried too.
function Open($shortcut) {
  Start-Process $shortcut
  foreach ($i in 1..90) { if (Answers) { return }; Start-Sleep 1 }
  Get-Content "$data\data\logs\app-*.log" -Tail 40 -ErrorAction SilentlyContinue
  throw 'FAILED: it did not start'
}
function Send($path, $body) {
  Invoke-RestMethod "$url$path" -Method Post -ContentType 'application/json' -Body ($body | ConvertTo-Json) -WebSession $script:session
}

Install 'startup'
Check 'the Start menu has it' (Test-Path $startMenu)
Check 'it starts with Windows when ticked' (Test-Path $withWindows)
Check 'nothing private or for tests came along' (-not (Get-ChildItem $app -Recurse -Include '*.db', '.env', 'credentials*.json', 'test_*.py' -File |
    Where-Object FullName -notlike '*site-packages*'))

Open $withWindows
Check 'the website opens' ((Invoke-WebRequest $url -UseBasicParsing).Content -match '<div id="root">')
Check 'nobody has an account yet' (@(Invoke-RestMethod "$url/api/account" | ForEach-Object { $_ }).Count -eq 0)
$script:session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Send '/api/account' @{ username = 'Friend' } | Out-Null
Send '/api/account/login' @{ username = 'Friend'; password = '' } | Out-Null
Send '/api/account/Friend/tenants' @{ username = 'Example'; seed_demo_data = $true } | Out-Null
Send '/api/users/Example/activate' @{} | Out-Null
$before = (Invoke-RestMethod "$url/api/transactions?limit=1" -WebSession $script:session | ConvertTo-Json -Depth 6)
Check 'the made-up transactions are there' ($before -match 'TXN-')
Check 'the data is outside the program' ((Get-ChildItem "$data\data\*.db").Count -ge 2)

Install ''   # an update, while it runs
Check 'the update closed the running app' (-not (Answers))
Open $startMenu
Check 'the account is still there' ((Invoke-RestMethod "$url/api/account" | ConvertTo-Json) -match 'Friend')
$after = (Invoke-RestMethod "$url/api/transactions?limit=1" -WebSession $script:session | ConvertTo-Json -Depth 6)
Check 'and so are its transactions' ($after -eq $before)

$remove = Start-Process "$app\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait -PassThru
foreach ($i in 1..30) { if (-not (Test-Path $app)) { break }; Start-Sleep 1 }
Check 'removing it ends well' ($remove.ExitCode -eq 0)
Check 'the program is gone' (-not (Test-Path $app))
Check 'it is not running' (-not (Answers))
Check 'the shortcuts are gone' (-not ((Test-Path $startMenu) -or (Test-Path $withWindows)))
Check 'the data was left alone' ((Get-ChildItem "$data\data\*.db").Count -ge 2)
