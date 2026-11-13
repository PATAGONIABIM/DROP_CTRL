<#
.SYNOPSIS
    Instala, consulta o desinstala el autoarranque silencioso de CTRL-Studio en Windows (sin Admin).
#>
[CmdletBinding()]
param(
    [ValidateSet("Install", "Uninstall", "Status")]
    [string]$Action = "Status",

    [ValidateSet("Shortcut", "Task")]
    [string]$Method = "Shortcut",

    [string]$StartupDir = "",
    [switch]$OpenBrowser,
    [switch]$Json
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$EntryModule = Join-Path $RepoRoot "src\bridge_server.py"
if (-not (Test-Path -LiteralPath $EntryModule)) {
    throw "No se encontro src\bridge_server.py en $RepoRoot"
}

$EnvFile = Join-Path $RepoRoot ".env"
$BridgeHost = "127.0.0.1"
$BridgePort = "18432"
if (Test-Path -LiteralPath $EnvFile) {
    Get-Content -LiteralPath $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $k = $parts[0].Trim()
            $v = $parts[1].Trim()
            if ($k -eq "CTRL_STUDIO_HOST" -and $v) { $BridgeHost = $v }
            if ($k -eq "CTRL_STUDIO_PORT" -and $v) { $BridgePort = $v }
        }
    }
}

$EffectiveStartupDir = if ($StartupDir) { $StartupDir } else { [Environment]::GetFolderPath("Startup") }
$ShortcutPath = Join-Path $EffectiveStartupDir "CTRL-Studio.lnk"
$TaskName = "CTRL-Studio-Bridge"
$LogsDir = Join-Path $RepoRoot "logs"
$LogFile = Join-Path $LogsDir "ctrl_studio.log"

function Resolve-PythonW {
    $venvPythonW = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
    if (Test-Path -LiteralPath $venvPythonW) { return $venvPythonW }

    $cmdPyW = Get-Command pythonw.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmdPyW -and (Test-Path -LiteralPath $cmdPyW.Source)) { return $cmdPyW.Source }

    $cmdPy = Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmdPy -and (Test-Path -LiteralPath $cmdPy.Source)) {
        $siblingPyW = Join-Path (Split-Path -Parent $cmdPy.Source) "pythonw.exe"
        if (Test-Path -LiteralPath $siblingPyW) { return $siblingPyW }
        return $cmdPy.Source
    }
    throw "No se encontro pythonw.exe ni python.exe en el sistema."
}

function Get-AutostartStatus {
    $shortcutExists = Test-Path -LiteralPath $ShortcutPath
    $shortcutTarget = ""
    $shortcutArgs = ""
    if ($shortcutExists) {
        try {
            $shell = New-Object -ComObject WScript.Shell
            $lnk = $shell.CreateShortcut($ShortcutPath)
            $shortcutTarget = [string]$lnk.TargetPath
            $shortcutArgs = [string]$lnk.Arguments
        } catch {
            $shortcutTarget = "(error lectura)"
        }
    }

    $taskExists = $false
    try {
        $taskObj = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        $taskExists = $null -ne $taskObj
    } catch {
        $taskExists = $false
    }

    $bridgeAlive = $false
    try {
        $resp = Invoke-WebRequest -Uri "http://${BridgeHost}:${BridgePort}/api/health" -UseBasicParsing -TimeoutSec 1
        $bridgeAlive = ($resp.StatusCode -eq 200)
    } catch {
        $bridgeAlive = $false
    }

    [PSCustomObject]@{
        action           = $Action
        method           = $Method
        repo_root        = $RepoRoot
        shortcut_path    = $ShortcutPath
        shortcut_exists  = $shortcutExists
        shortcut_target  = $shortcutTarget
        shortcut_args    = $shortcutArgs
        task_name        = $TaskName
        task_exists      = $taskExists
        installed        = ($shortcutExists -or $taskExists)
        bridge_url       = "http://${BridgeHost}:${BridgePort}/"
        bridge_alive     = $bridgeAlive
    }
}

$pyW = Resolve-PythonW
$argList = "-m src.bridge_server --tray --quiet --log-file `"$LogFile`""
if ($OpenBrowser) {
    $argList = "$argList --open-browser"
}

if ($Action -eq "Install") {
    if (-not (Test-Path -LiteralPath $LogsDir)) {
        New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null
    }
    if ($Method -eq "Shortcut") {
        if (-not (Test-Path -LiteralPath $EffectiveStartupDir)) {
            New-Item -ItemType Directory -Path $EffectiveStartupDir -Force | Out-Null
        }
        $shell = New-Object -ComObject WScript.Shell
        $lnk = $shell.CreateShortcut($ShortcutPath)
        $lnk.TargetPath = $pyW
        $lnk.Arguments = $argList
        $lnk.WorkingDirectory = $RepoRoot
        $lnk.WindowStyle = 7
        $lnk.Description = "CTRL-Studio Drop CTRL v2 Daemon & Tray"
        $lnk.Save()
    } else {
        $taskAction = New-ScheduledTaskAction -Execute $pyW -Argument $argList -WorkingDirectory $RepoRoot
        $taskTrigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $taskSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
        Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $taskTrigger -Settings $taskSettings -Description "CTRL-Studio Drop CTRL v2 Daemon & Tray" -Force | Out-Null
    }
}
elseif ($Action -eq "Uninstall") {
    if (Test-Path -LiteralPath $ShortcutPath) {
        Remove-Item -LiteralPath $ShortcutPath -Force
    }
    try {
        $existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($null -ne $existingTask) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        }
    } catch {
        # Sin permisos o sin tarea registrada: ignorar limpiamente
    }
}

$statusObj = Get-AutostartStatus
if ($Json) {
    $statusObj | ConvertTo-Json -Depth 4
} else {
    Write-Host "[CTRL-STUDIO AUTOSTART] Action=$($statusObj.action) | Installed=$($statusObj.installed) | BridgeAlive=$($statusObj.bridge_alive)"
    Write-Host "  Shortcut : $($statusObj.shortcut_path) (exists=$($statusObj.shortcut_exists))"
    if ($statusObj.shortcut_target) {
        Write-Host "  Target   : $($statusObj.shortcut_target) $($statusObj.shortcut_args)"
    }
    Write-Host "  Task     : $($statusObj.task_name) (exists=$($statusObj.task_exists))"
    Write-Host "  Endpoint : $($statusObj.bridge_url)"
}

