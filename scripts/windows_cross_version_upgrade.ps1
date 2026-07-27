param(
    [Parameter(Mandatory = $true)]
    [string]$PreviousInstaller,
    [Parameter(Mandatory = $true)]
    [string]$CurrentInstaller,
    [string]$ExpectedPreviousRevision = "0005_course_package_lifecycle",
    [string]$ExpectedCurrentRevision = "0006_notebook_recovery_reports"
)

$ErrorActionPreference = "Stop"
$previous = (Resolve-Path -LiteralPath $PreviousInstaller).Path
$current = (Resolve-Path -LiteralPath $CurrentInstaller).Path
if ($previous -eq $current) { throw "Previous and current installers must differ." }
$previousHash = (Get-FileHash -LiteralPath $previous -Algorithm SHA256).Hash
$currentHash = (Get-FileHash -LiteralPath $current -Algorithm SHA256).Hash
if ($previousHash -eq $currentHash) { throw "Installer payloads must have different hashes." }

$tempRoot = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd("\")
$runId = [guid]::NewGuid().ToString("N")
$installRoot = Join-Path $tempRoot ("CSAcademyUpgradeInstall-" + $runId)
$dataRoot = Join-Path $tempRoot ("CSAcademyUpgradeData-" + $runId)
foreach ($target in @($installRoot, $dataRoot)) {
    $parent = [System.IO.Path]::GetFullPath((Split-Path -Parent $target)).TrimEnd("\")
    if ($parent -ne $tempRoot) { throw "Upgrade target escaped the temporary directory." }
}

function Install-App([string]$installerPath) {
    $result = Start-Process `
        -FilePath $installerPath `
        -ArgumentList @("/S", "/D=$installRoot") `
        -Wait `
        -PassThru `
        -WindowStyle Hidden
    if ($result.ExitCode -ne 0) { throw "Silent install failed." }
}

function Start-And-Stop-App {
    $desktopExe = Get-ChildItem -LiteralPath $installRoot -Filter "*.exe" -File |
        Where-Object { $_.Name -notmatch "uninstall" } |
        Select-Object -First 1
    if (-not $desktopExe) { throw "Installed desktop executable was not found." }
    $env:ACADEMY_DATA_DIR = $dataRoot
    $desktop = Start-Process `
        -FilePath $desktopExe.FullName `
        -WorkingDirectory $installRoot `
        -PassThru `
        -WindowStyle Hidden
    Start-Sleep -Seconds 10
    if ($desktop.HasExited) { throw "Installed desktop exited during upgrade smoke." }
    $desktop.CloseMainWindow() | Out-Null
    if (-not $desktop.WaitForExit(10000)) {
        Stop-Process -Id $desktop.Id -Force
        throw "Installed desktop did not stop gracefully."
    }
}

function Get-Database-State {
    $database = Join-Path $dataRoot "academy.db"
    if (-not (Test-Path -LiteralPath $database -PathType Leaf)) {
        throw "Application database was not created."
    }
    $script = @'
import json
import sqlite3
import sys

with sqlite3.connect(sys.argv[1]) as connection:
    state = {
        "revision": connection.execute("SELECT version_num FROM alembic_version").fetchone()[0],
        "integrity": connection.execute("PRAGMA integrity_check").fetchone()[0],
        "foreign_keys": connection.execute("PRAGMA foreign_key_check").fetchall(),
        "profile_count": connection.execute("SELECT COUNT(*) FROM user_profile").fetchone()[0],
    }
print(json.dumps(state, separators=(",", ":")))
'@
    $state = ($script | python - $database | ConvertFrom-Json)
    if ($LASTEXITCODE -ne 0) { throw "Database inspection failed." }
    return $state
}

Install-App $previous
Start-And-Stop-App
$before = Get-Database-State
if ($before.revision -ne $ExpectedPreviousRevision) {
    throw "Previous installer schema revision did not match expectation."
}
$marker = Join-Path $dataRoot "upgrade-preservation.marker"
Set-Content -LiteralPath $marker -Value $previousHash -Encoding ASCII

Install-App $current
Start-And-Stop-App
$after = Get-Database-State
if ($after.revision -ne $ExpectedCurrentRevision) {
    throw "Current installer schema revision did not match expectation."
}
if ($after.integrity -ne "ok" -or $after.foreign_keys.Count -ne 0) {
    throw "Upgraded database integrity validation failed."
}
if ($before.profile_count -ne $after.profile_count) {
    throw "Core profile evidence changed during upgrade."
}
if ((Get-Content -LiteralPath $marker -Raw).Trim() -ne $previousHash) {
    throw "Upgrade preservation marker changed."
}

$uninstaller = Get-ChildItem -LiteralPath $installRoot -Filter "*uninstall*.exe" -File |
    Select-Object -First 1
if (-not $uninstaller) { throw "Uninstaller was not found." }
$uninstall = Start-Process `
    -FilePath $uninstaller.FullName `
    -ArgumentList "/S" `
    -Wait `
    -PassThru `
    -WindowStyle Hidden
if ($uninstall.ExitCode -ne 0) { throw "Silent uninstall failed." }
if (-not (Test-Path -LiteralPath $marker -PathType Leaf)) {
    throw "External application data was removed by uninstall."
}

Write-Output "Cross-version install, migration, preservation, lifecycle, and uninstall passed."
Write-Output "PREVIOUS_SHA256=$previousHash"
Write-Output "CURRENT_SHA256=$currentHash"
Write-Output "SCHEMA=$($before.revision)->$($after.revision)"
