$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

python scripts\m0_verify.py --strict
npm run typecheck --workspace apps/desktop
npm run build --workspace apps/desktop
Push-Location apps\desktop\src-tauri
try {
    cargo fmt -- --check
    cargo check --locked --message-format=short
    cargo test --locked
} finally {
    Pop-Location
}

$executable = Join-Path $repoRoot "apps\desktop\src-tauri\target\release\cs-academy-local.exe"
if (-not (Test-Path -LiteralPath $executable)) {
    throw "Tauri release executable not found: $executable"
}
$env:ACADEMY_SERVICE_ROOT = Join-Path $repoRoot "services\academy-core"
$env:ACADEMY_DATA_DIR = Join-Path $repoRoot "data\windows-m0"
$desktop = Start-Process -FilePath $executable -WorkingDirectory $repoRoot -WindowStyle Hidden -PassThru
try {
    Start-Sleep -Seconds 8
    if ($desktop.HasExited) { throw "Tauri exited before the lifecycle smoke check completed" }
    $children = Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $desktop.Id }
    if (-not ($children | Where-Object { $_.Name -eq "python.exe" })) {
        throw "Tauri did not start the FastAPI Sidecar"
    }
} finally {
    if (-not $desktop.HasExited) {
        $desktop.CloseMainWindow() | Out-Null
        if (-not $desktop.WaitForExit(5000)) {
            Stop-Process -Id $desktop.Id -Force
            $desktop.WaitForExit()
        }
    }
}

if (Get-Process -Name python -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Get-Command python).Source }) {
    Write-Warning "A Python process remains; inspect its parent before treating lifecycle cleanup as passed."
}

Write-Output "M0 Windows checks passed."
