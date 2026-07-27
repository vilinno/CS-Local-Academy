$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$installer = Get-ChildItem `
    -LiteralPath (Join-Path $repoRoot "apps\desktop\src-tauri\target\release\bundle\nsis") `
    -Filter "*-setup.exe" `
    -File |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1
if (-not $installer) { throw "NSIS installer was not generated" }

$tempRoot = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd("\")
$installRoot = Join-Path $tempRoot ("CSAcademyCandidate-" + [guid]::NewGuid().ToString("N"))
$resolvedInstallParent = [System.IO.Path]::GetFullPath((Split-Path -Parent $installRoot)).TrimEnd("\")
if ($resolvedInstallParent -ne $tempRoot) {
    throw "Installer smoke target escaped the temporary directory"
}

$installArgs = @("/S", "/D=$installRoot")
$firstInstall = Start-Process -FilePath $installer.FullName -ArgumentList $installArgs -Wait -PassThru -WindowStyle Hidden
if ($firstInstall.ExitCode -ne 0) { throw "Silent install failed" }
$secondInstall = Start-Process -FilePath $installer.FullName -ArgumentList $installArgs -Wait -PassThru -WindowStyle Hidden
if ($secondInstall.ExitCode -ne 0) { throw "Silent upgrade install failed" }

$desktopExe = Get-ChildItem -LiteralPath $installRoot -Filter "*.exe" -File |
    Where-Object { $_.Name -notmatch "uninstall" } |
    Select-Object -First 1
if (-not $desktopExe) { throw "Installed desktop executable was not found" }

$dataRoot = Join-Path $installRoot "smoke-data"
$env:ACADEMY_DATA_DIR = $dataRoot
$desktop = Start-Process -FilePath $desktopExe.FullName -WorkingDirectory $installRoot -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 10
if ($desktop.HasExited) { throw "Installed desktop exited before smoke validation" }
$sidecar = Get-CimInstance Win32_Process |
    Where-Object { $_.ParentProcessId -eq $desktop.Id -and $_.Name -eq "academy-core.exe" } |
    Select-Object -First 1
if (-not $sidecar) { throw "Installed desktop did not launch the packaged Sidecar" }

$desktop.CloseMainWindow() | Out-Null
if (-not $desktop.WaitForExit(10000)) {
    Stop-Process -Id $desktop.Id -Force
    throw "Installed desktop did not stop gracefully"
}
Start-Sleep -Seconds 2
if (Get-Process -Id $sidecar.ProcessId -ErrorAction SilentlyContinue) {
    Stop-Process -Id $sidecar.ProcessId -Force -ErrorAction SilentlyContinue
    throw "Packaged Sidecar remained after desktop shutdown"
}

$uninstaller = Get-ChildItem -LiteralPath $installRoot -Filter "*uninstall*.exe" -File |
    Select-Object -First 1
if (-not $uninstaller) { throw "Uninstaller was not found" }
$uninstall = Start-Process -FilePath $uninstaller.FullName -ArgumentList "/S" -Wait -PassThru -WindowStyle Hidden
if ($uninstall.ExitCode -ne 0) { throw "Silent uninstall failed" }
Start-Sleep -Seconds 2
if (Test-Path -LiteralPath $desktopExe.FullName -PathType Leaf) {
    throw "Desktop executable remained after uninstall"
}

Write-Output "Install, same-version upgrade, packaged Sidecar lifecycle, and uninstall smoke passed."
