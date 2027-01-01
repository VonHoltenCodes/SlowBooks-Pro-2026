# ============================================================================
# SlowBooks Pro - Server Edition automatic update: the apply step (#1991)
#
# The running server never replaces itself. When an administrator has turned
# on "Update this server overnight" and the server is quiet, it verifies the
# new installer, keeps it in C:\ProgramData\SlowBooksPro\updates, writes this
# script and plan.json beside it, and starts a one-shot scheduled task
# (SlowBooksProUpdate, as SYSTEM) whose whole command line is
#
#   powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "<this file>"
#
# This script takes NO arguments. Everything it needs it finds itself:
#   - its own folder ($PSScriptRoot), which only SYSTEM and Administrators
#     can write to
#   - plan.json in that folder: the SHA-256 the installer must have, the
#     two version numbers, and the address the server's health check answers
#     on. Each is checked against a strict pattern before it is used, and
#     none of them is ever placed in a command line.
#   - the installed program's folder, read from the all-users uninstall key
#     in the registry
#
# What it does, in order:
#   1. checks the installer again, immediately before running it, holding
#      the file open so it cannot be replaced in between: the SHA-256, a
#      valid Authenticode signature, the publisher's subject, and a product
#      version that is the plan's
#   2. stops the server and copies the program folder to updates\app-backup
#   3. runs the installer with no windows
#   4. waits for the server to answer its health check on the new version
#   5. if it does not come back: puts the program folder back ONLY when no
#      company file was brought up to the new version (the launcher writes
#      updates\migrated.log before it upgrades a file); otherwise it leaves
#      the new version in place and says so
#   6. writes the result into update-state.json, then updates\apply-done.json,
#      and deletes its own task
#
# A power cut part-way is picked up at the next start of Windows (the task
# has a start-up trigger too): updates\apply-progress.json says how far it
# got, and the second run carries on from there. There is no third run.
#
# Windows PowerShell 5.1. ASCII only in this file - Windows PowerShell 5.1
# parses BOM-less scripts as ANSI and em-dashes break the parser.
# ============================================================================

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

# Fixed values. tests/test_auto_update_server_1991.py keeps them equal to the
# app's own (app_update.WINDOWS_SIGNER_SUBJECT and the rest).
$Signer = "CN=trenton von holten, O=trenton von holten, L=Shorewood, S=il, C=US"
$ServerTask = "SlowBooksProServer"
$UpdateTask = "SlowBooksProUpdate"
$InstallerName = "SlowBooksPro-Setup-x64.exe"
$ProcessName = "SlowBooksPro"
$UninstallKey = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{f67ccf1c-2072-4f4a-9102-4e3897758a97}_is1"
$AppPathValue = "Inno Setup: App Path"
$MaxRuns = 2
$InstallMinutes = 30
$HealthSeconds = 600
$RestoreHealthSeconds = 300
$StopSeconds = 120
$VersionPattern = "^\d{1,4}\.\d{1,4}\.\d{1,4}$"
$RunningPattern = "^\d{1,4}\.\d{1,4}\.\d{1,4}[0-9A-Za-z.\-]{0,24}$"
$ShaPattern = "^[0-9a-f]{64}$"

$Updates = $PSScriptRoot
$HomeDir = Split-Path -Parent $Updates
$StatePath = Join-Path $HomeDir "update-state.json"
$PlanPath = Join-Path $Updates "plan.json"
$ProgressPath = Join-Path $Updates "apply-progress.json"
$DonePath = Join-Path $Updates "apply-done.json"
$MigratedPath = Join-Path $Updates "migrated.log"
$LogPath = Join-Path $Updates "apply.log"
$InstallLog = Join-Path $Updates "install.log"
$Installer = Join-Path $Updates $InstallerName
$Backup = Join-Path $Updates "app-backup"
$System32 = [Environment]::SystemDirectory
$Schtasks = Join-Path $System32 "schtasks.exe"
$Robocopy = Join-Path $System32 "robocopy.exe"
$Utf8 = New-Object System.Text.UTF8Encoding($false)

$script:Held = $null
$script:HealthHost = "127.0.0.1"
$script:Port = 0

function Write-Log([string]$Text) {
    $line = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss") + " " + $Text
    try { [System.IO.File]::AppendAllText($LogPath, $line + "`r`n", $Utf8) } catch { }
}

function Write-TextFile([string]$Path, [string]$Text) {
    # beside the file, then moved into place: a reader never sees half of it
    $tmp = $Path + ".tmp"
    [System.IO.File]::WriteAllText($tmp, $Text, $Utf8)
    Move-Item -LiteralPath $tmp -Destination $Path -Force
}

function Read-JsonFile([string]$Path) {
    $text = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
    return ($text | ConvertFrom-Json)
}

function Get-Progress {
    $found = @{ runs = 0; phase = "" }
    if (Test-Path -LiteralPath $ProgressPath -PathType Leaf) {
        try {
            $kept = Read-JsonFile $ProgressPath
            $found.runs = [int]$kept.runs
            $found.phase = [string]$kept.phase
        } catch { }
    }
    return $found
}

function Set-Progress([int]$Runs, [string]$Phase) {
    $text = (@{ runs = $Runs; phase = $Phase } | ConvertTo-Json)
    Write-TextFile $ProgressPath $text
    Write-Log ("phase: " + $Phase)
}

function Invoke-Tool([string]$Exe, [string[]]$Arguments) {
    # A Windows tool by its full path, with a fixed argument list; its exit code.
    $p = Start-Process -FilePath $Exe -ArgumentList $Arguments -PassThru -Wait -WindowStyle Hidden
    return $p.ExitCode
}

function Quote([string]$Path) {
    # A path as one argument. No path here ends in a backslash or holds a quote.
    return '"' + $Path.TrimEnd('\') + '"'
}

function Get-RunningVersion {
    # The version the server's health check reports, "" when nothing answers.
    try {
        $uri = "http://" + $script:HealthHost + ":" + $script:Port + "/health"
        $r = Invoke-WebRequest -Uri $uri -UseBasicParsing -TimeoutSec 5
        if ($r.StatusCode -ne 200) { return "" }
        $seen = [string](($r.Content | ConvertFrom-Json).version)
        if ($seen -cmatch $RunningPattern) { return $seen }
    } catch { }
    return ""
}

function Wait-ForServer([string]$Want, [int]$Seconds) {
    # Waits until the health check reports $Want ("" = any version); returns
    # the last version seen, "" when nothing answered.
    $seen = ""
    $until = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $until) {
        $now = Get-RunningVersion
        if ($now -ne "") {
            $seen = $now
            if ($Want -eq "" -or $now -eq $Want) { return $seen }
        }
        Start-Sleep -Seconds 3
    }
    return $seen
}

function Stop-Server {
    # The server's task is ended, and anything of the program still running
    # after $StopSeconds is stopped outright. The server was quiet when it
    # handed over, and it made a backup of every company first.
    Invoke-Tool $Schtasks @("/End", "/TN", $ServerTask) | Out-Null
    $until = (Get-Date).AddSeconds($StopSeconds)
    while ((Get-Date) -lt $until) {
        if (-not (Get-Process -Name $ProcessName -ErrorAction SilentlyContinue)) { break }
        Start-Sleep -Seconds 2
    }
    Get-Process -Name $ProcessName -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
}

function Start-Server {
    Invoke-Tool $Schtasks @("/Run", "/TN", $ServerTask) | Out-Null
}

function Copy-Folder([string]$From, [string]$To) {
    # robocopy /MIR: exit codes under 8 are success.
    $code = Invoke-Tool $Robocopy @((Quote $From), (Quote $To), "/MIR", "/R:2", "/W:2", "/NFL", "/NDL", "/NJH", "/NJS", "/NP")
    return ($code -ge 0 -and $code -lt 8)
}

function Test-Migrated {
    # The new version's launcher writes a line here before it upgrades a
    # company file. Any line at all means a file may have been upgraded.
    if (-not (Test-Path -LiteralPath $MigratedPath -PathType Leaf)) { return $false }
    return ((Get-Item -LiteralPath $MigratedPath).Length -gt 0)
}

function Open-VerifiedInstaller([string]$Sha, [string]$ToVersion) {
    # Every check, on the file as it is now, with the file held open for
    # reading only: nothing can write to it, replace it or delete it until
    # the handle is closed. Returns "" when it passes, else the reason.
    if (-not (Test-Path -LiteralPath $Installer -PathType Leaf)) { return "the staged installer is gone" }
    $item = Get-Item -LiteralPath $Installer -Force
    if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { return "the staged installer is a link" }
    $script:Held = [System.IO.File]::Open($Installer, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::Read)
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = ([System.BitConverter]::ToString($hasher.ComputeHash($script:Held))).Replace("-", "").ToLowerInvariant()
    } finally {
        $hasher.Dispose()
    }
    if ($hash -cne $Sha) { return "the staged installer's SHA-256 is not the published one" }
    $signature = Get-AuthenticodeSignature -LiteralPath $Installer
    if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) { return "the staged installer's signature is not valid" }
    if ($null -eq $signature.SignerCertificate) { return "the staged installer has no signer" }
    if ([string]$signature.SignerCertificate.Subject -cne $Signer) { return "the staged installer is not signed by the SlowBooks Pro publisher" }
    $product = ([string]$item.VersionInfo.ProductVersion).Trim()
    if ($product -cnotmatch $VersionPattern) { return "the staged installer's own version could not be read" }
    if ([version]$product -ne [version]$ToVersion) { return "the staged installer's own version is not the published version" }
    return ""
}

function Close-Installer {
    if ($null -ne $script:Held) {
        try { $script:Held.Dispose() } catch { }
        $script:Held = $null
    }
}

function Save-Result([hashtable]$Result) {
    # Into update-state.json, keeping what the server wrote there. If that
    # file cannot be read, it is set aside and a new one holds the result.
    $Result.at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss") + "+00:00"
    Write-Log ("result: " + $Result.result + " - " + $Result.detail)
    $state = $null
    if (Test-Path -LiteralPath $StatePath -PathType Leaf) {
        try {
            $state = Read-JsonFile $StatePath
        } catch {
            try { Move-Item -LiteralPath $StatePath -Destination ($StatePath + ".unreadable") -Force } catch { }
        }
    }
    if ($null -eq $state -or $state -isnot [System.Management.Automation.PSCustomObject]) {
        $state = New-Object PSObject
    }
    $state | Add-Member -NotePropertyName "apply_result" -NotePropertyValue $Result -Force
    Write-TextFile $StatePath ($state | ConvertTo-Json -Depth 12)
}

function Remove-Quietly([string]$Path) {
    try {
        if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Recurse -Force }
    } catch { }
}

function Complete-Run([hashtable]$Result) {
    # The result, then the marker the server waits for, then the clean-up.
    # Nothing is written to update-state.json after the marker.
    Close-Installer
    try { Save-Result $Result } catch { Write-Log ("the result could not be written: " + $_.Exception.Message) }
    try { Write-TextFile $DonePath ($Result | ConvertTo-Json) } catch { }
    Remove-Quietly $Installer
    Remove-Quietly $PlanPath
    Remove-Quietly $ProgressPath
    if ($Result.result -eq "installed") { Remove-Quietly $Backup }
    Invoke-Tool $Schtasks @("/Delete", "/TN", $UpdateTask, "/F") | Out-Null
}

# ----------------------------------------------------------------------------

$result = @{
    result = "failed"; detail = ""; from_version = ""; to_version = ""
    running_version = ""; restored = $false; migrated = $false; installer_exit = $null
}

try {
    Write-Log "---- apply started ----"
    if (-not (Test-Path -LiteralPath $PlanPath -PathType Leaf)) {
        # Nothing to do (a start-up run after a finished update): remove the task.
        Write-Log "no plan; removing the task"
        Invoke-Tool $Schtasks @("/Delete", "/TN", $UpdateTask, "/F") | Out-Null
        exit 0
    }

    $plan = Read-JsonFile $PlanPath
    $sha = [string]$plan.sha256
    $toVersion = [string]$plan.to_version
    $fromVersion = [string]$plan.from_version
    $hostText = [string]$plan.health_host
    $port = 0
    $address = $null
    if ($sha -cnotmatch $ShaPattern) { throw "plan.json: the SHA-256 is not one" }
    if ($toVersion -cnotmatch $VersionPattern) { throw "plan.json: the new version is not one" }
    if ($fromVersion -cnotmatch $RunningPattern) { throw "plan.json: the running version is not one" }
    if (-not [int]::TryParse([string]$plan.port, [ref]$port) -or $port -lt 1 -or $port -gt 65535) { throw "plan.json: the port is not one" }
    if (-not [System.Net.IPAddress]::TryParse($hostText, [ref]$address)) { throw "plan.json: the address is not one" }
    if ($address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) { throw "plan.json: the address is not IPv4" }
    $script:HealthHost = $address.ToString()
    $script:Port = $port
    $result.from_version = $fromVersion
    $result.to_version = $toVersion

    $app = [string](Get-ItemProperty -LiteralPath $UninstallKey -ErrorAction Stop).$AppPathValue
    if (-not $app -or -not (Test-Path -LiteralPath (Join-Path $app ($ProcessName + ".exe")) -PathType Leaf)) {
        throw "the all-users install of SlowBooks Pro was not found"
    }

    $progress = Get-Progress
    $runs = $progress.runs + 1
    $phases = @("", "stopping", "copying", "installing", "checking", "restoring")
    $resume = [System.Array]::IndexOf($phases, [string]$progress.phase)
    if ($resume -lt 0) { $resume = 0 }
    if ($runs -gt $MaxRuns) {
        # Interrupted twice. Leave things as they are, start the server, say so.
        Start-Server
        $result.running_version = Wait-ForServer "" 120
        $result.migrated = Test-Migrated
        $result.detail = "The update was interrupted twice and was not tried a third time."
        Complete-Run $result
        exit 1
    }
    if ($resume -gt 0) { Write-Log ("carrying on after an interruption at: " + $progress.phase) }

    $exitCode = $null
    if ($resume -le 3) {
        $problem = Open-VerifiedInstaller $sha $toVersion
        if ($problem -ne "") {
            Close-Installer
            if ($resume -eq 3) {
                # part-way through an install and the installer no longer passes: put the old program back
                $resume = 5
            } else {
                # nothing has been touched: the server keeps running as it is
                Start-Server
                $result.running_version = Wait-ForServer "" 120
                $result.detail = "The installer was not run: " + $problem + "."
                Complete-Run $result
                exit 1
            }
        }
    }

    if ($resume -le 2) {
        Set-Progress $runs "stopping"
        Stop-Server
        Remove-Quietly $MigratedPath
        Set-Progress $runs "copying"
        if (-not (Copy-Folder $app $Backup)) {
            Start-Server
            $result.running_version = Wait-ForServer "" 120
            $result.detail = "The installer was not run: the program folder could not be copied first."
            Complete-Run $result
            exit 1
        }
    }

    if ($resume -le 3) {
        Set-Progress $runs "installing"
        Stop-Server
        $arguments = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/ALLUSERS", ("/LOG=" + (Quote $InstallLog)))
        $setup = Start-Process -FilePath $Installer -ArgumentList $arguments -PassThru
        # asked for now, so the exit code can be read after the process ends
        $null = $setup.Handle
        if ($setup.WaitForExit($InstallMinutes * 60 * 1000)) {
            $exitCode = $setup.ExitCode
        } else {
            try { $setup.Kill() } catch { }
            $exitCode = -1
        }
        $result.installer_exit = $exitCode
        Write-Log ("installer exit code: " + $exitCode)
    }
    Close-Installer

    $seen = ""
    if ($resume -le 4) {
        Set-Progress $runs "checking"
        # The installer starts the server's task itself when it finishes;
        # starting a task that is already running changes nothing.
        Start-Server
        if ($null -eq $exitCode -or $exitCode -eq 0) {
            $seen = Wait-ForServer $toVersion $HealthSeconds
        } else {
            $seen = Wait-ForServer "" 120
        }
        $result.running_version = $seen
        if ($seen -eq $toVersion) {
            $result.result = "installed"
            $result.detail = "Version " + $toVersion + " is installed and the server answers on it."
            Complete-Run $result
            exit 0
        }
    }

    # It did not come back on the new version.
    $result.migrated = Test-Migrated
    if ($seen -ne "" -and $resume -le 4) {
        $result.detail = "The installer did not finish (exit code " + $exitCode + "). The server is running version " + $seen + "."
        Complete-Run $result
        exit 1
    }
    if ($result.migrated) {
        # A company file was brought up to the new version: the old program
        # could not open it, so the new version stays.
        Start-Server
        $result.running_version = Wait-ForServer "" 120
        $result.result = "left"
        $result.detail = "The new version did not start, and a company file had already been brought up to it, so the new version was left in place. The server needs attention at this computer."
        Complete-Run $result
        exit 1
    }

    Set-Progress $runs "restoring"
    Stop-Server
    if (-not (Test-Path -LiteralPath (Join-Path $Backup ($ProcessName + ".exe")) -PathType Leaf)) {
        $result.detail = "The new version did not start and the copy of the program folder is not there to put back. The server needs attention at this computer."
        Complete-Run $result
        exit 1
    }
    $restored = Copy-Folder $Backup $app
    Start-Server
    $result.running_version = Wait-ForServer $fromVersion $RestoreHealthSeconds
    $result.restored = $restored
    if ($restored -and $result.running_version -ne "") {
        $result.result = "restored"
        $result.detail = "The new version did not start. No company file had been changed, so the program folder was put back and the server is running version " + $result.running_version + "."
    } else {
        $result.detail = "The new version did not start, and after putting the program folder back the server did not answer. The server needs attention at this computer."
    }
    Complete-Run $result
    exit 1
} catch {
    $result.detail = "The update stopped: " + $_.Exception.Message
    Write-Log $result.detail
    try { Start-Server } catch { }
    try { $result.running_version = Wait-ForServer "" 120 } catch { }
    try { $result.migrated = Test-Migrated } catch { }
    Complete-Run $result
    exit 1
}
