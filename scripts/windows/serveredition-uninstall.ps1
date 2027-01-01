# ============================================================================
# SlowBooks Pro - Server Edition uninstall (Windows)
#
# Removes the startup task and firewall rule. Books and keys under
# C:\ProgramData\SlowBooksPro are deliberately left in place - delete
# that folder yourself if you're sure.
#
# The app's own "Stop serving the office" runs this same file, elevated, with
# -FromApp and -KeepProcessId and nothing else: the window that started it is
# left open so it can say how it ended, and the exit code is 14 when the
# startup task is still there afterwards (0 otherwise). Run by hand, with
# neither, it does what it always did.
# ============================================================================
#Requires -RunAsAdministrator
param(
    [switch]$FromApp,
    [int]$KeepProcessId = 0
)
$ErrorActionPreference = "SilentlyContinue"

# The books are wherever the task served them from (an install made with
# -DataDir keeps them elsewhere than the default).
$ServerData = "$env:ProgramData\SlowBooksPro\data"
$task = Get-ScheduledTask -TaskName "SlowBooksProServer"
if ($task -and $task.Actions.Count -gt 0 -and $task.Actions[0].Arguments -match '--data-dir "([^"]+)"') {
    $ServerData = $Matches[1]
}
$DataDir = Split-Path -Parent $ServerData

Stop-ScheduledTask -TaskName "SlowBooksProServer"
Get-Process -Name SlowBooksPro | Where-Object { $_.Id -ne $KeepProcessId } | Stop-Process -Force
schtasks /Delete /TN "SlowBooksProServer" /F | Out-Null
netsh advfirewall firewall delete rule name="SlowBooks Pro Server Edition" | Out-Null

if ($FromApp) {
    if (Get-ScheduledTask -TaskName "SlowBooksProServer") { exit 14 }
    exit 0
}

Write-Host "Server Edition task + firewall rule removed." -ForegroundColor Green
Write-Host "Your books are untouched at $ServerData (keys in $DataDir\.env)."
