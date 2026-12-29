# Installs, uses, updates and removes the real setup file, as a new user would.
# Only for GitHub's throwaway Windows (.github/workflows/installer.yml): on a
# computer with Budget Tracker it would act on that one.
# Newer: the same app calling itself v99.0, to update to from inside the app.
param([Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Newer)
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'Only on GitHub: this would touch the Budget Tracker of this computer.' }

$app = "$env:LOCALAPPDATA\Programs\Budget Tracker"
$data = "$env:LOCALAPPDATA\BudgetTracker"
$url = 'http://127.0.0.1:8100'  # an installed copy's own port (core/config.py)
$startMenu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Budget Tracker.lnk"
$withWindows = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Budget Tracker.lnk"

function Check($what, $ok) { if (-not $ok) { throw "FAILED: $what" }; "ok  $what" }
function Answers { try { (Invoke-RestMethod "$url/health" -TimeoutSec 3).status -eq 'ok' } catch { $false } }
function Install($tasks) {
  $p = Start-Process $Setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', "/TASKS=$tasks", "/LOG=$env:RUNNER_TEMP\setup.log" -Wait -PassThru
  if ($p.ExitCode) { Get-Content "$env:RUNNER_TEMP\setup.log" -Tail 40; Get-Content "$data\data\logs\keeper-*.log" -Tail 10; throw "Setup ended with $($p.ExitCode)" }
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
Check 'the data is outside the program' ((Get-ChildItem "$data\data\profiles\*.db").Count -ge 2)
& "$app\python\python.exe" -c 'import litert_lm'
Check 'its Python can load the AI runtime' ($LASTEXITCODE -eq 0)
Check 'the AI waits for a model, without one' (-not (Invoke-RestMethod "$url/api/llm/status" -WebSession $script:session).available)

foreach ($i in 1..8) {  # keep it busy, as a slow computer would be
  Start-Job { foreach ($n in 1..40) { try { Invoke-RestMethod "$using:url/api/users/stats" -TimeoutSec 20 | Out-Null } catch { } } } | Out-Null
}
Install ''   # an update, while it runs
Get-Job | Stop-Job -PassThru | Remove-Job  # the load was for that update: the rest runs on an idle computer
Check 'the update closed the running app' (-not (Answers))
Open $startMenu
Check 'the account is still there' ((Invoke-RestMethod "$url/api/account" | ConvertTo-Json) -match 'Friend')
$after = (Invoke-RestMethod "$url/api/transactions?limit=1" -WebSession $script:session | ConvertTo-Json -Depth 6)
Check 'and so are its transactions' ($after -eq $before)

# From inside the app: a stand-in for GitHub offers the newer one.
$folder = Split-Path $Newer
@{ tag_name = 'v99.0'; assets = @(@{ name = 'BudgetTracker-Setup.exe'; size = (Get-Item $Newer).Length
      digest = 'sha256:' + (Get-FileHash $Newer -Algorithm SHA256).Hash.ToLower()
      browser_download_url = 'http://127.0.0.1:8899/BudgetTracker-Setup.exe' }) } | ConvertTo-Json -Depth 5 | Set-Content "$folder\latest.json"
$github = Start-Process python -ArgumentList '-m', 'http.server', '8899', '--bind', '127.0.0.1' -WorkingDirectory $folder -PassThru
Check 'this version offers no update by itself' (-not (Invoke-RestMethod "$url/api/update").latest)
Invoke-RestMethod "$url/api/sync/close" -Method Post | Out-Null
foreach ($i in 1..30) { if (-not (Answers)) { break }; Start-Sleep 1 }
Add-Content "$data\.env" "`nUPDATE_URL=http://127.0.0.1:8899/latest.json"
Open $startMenu
$old = (Invoke-RestMethod "$url/api/update").current
Check "the app ($old) sees the newer version" ((Invoke-RestMethod "$url/api/update").latest -eq 'v99.0')
Invoke-RestMethod "$url/api/update" -Method Post | Out-Null
foreach ($i in 1..240) {  # GitHub's computers are sometimes slow: four minutes
  Start-Sleep 1
  try { $now = Invoke-RestMethod "$url/api/update" -TimeoutSec 3 } catch { continue }
  if ($now.current -eq 'v99.0' -or $now.step -eq 'failed') { break }
}
if ($now.current -ne 'v99.0') {  # what it was doing, for whoever looks into it
  foreach ($log in 'setup', 'keeper', 'app') {
    "--- $log log"
    Get-ChildItem "$data\data\logs\$log-*.log" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1 |
      ForEach-Object { Get-Content $_.FullName -Tail 40 }
  }
}
Check "it updated itself and came back ($($now.current) $($now.step) $($now.error))" ($now.current -eq 'v99.0')
Check 'with its transactions' ((Invoke-RestMethod "$url/api/transactions?limit=1" -WebSession $script:session | ConvertTo-Json -Depth 6) -eq $before)
Stop-Process $github

$remove = Start-Process "$app\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait -PassThru
foreach ($i in 1..30) { if (-not (Test-Path $app)) { break }; Start-Sleep 1 }
Check 'removing it ends well' ($remove.ExitCode -eq 0)
Check 'the program is gone' (-not (Test-Path $app))
Check 'it is not running' (-not (Answers))
Check 'the shortcuts are gone' (-not ((Test-Path $startMenu) -or (Test-Path $withWindows)))
Check 'its data is gone too' (-not (Test-Path $data))
