param(
    [switch]$SkipInstallerSmoke
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Python tests failed" }

python scripts\generate_contracts.py
if ($LASTEXITCODE -ne 0) { throw "Contract generation failed" }

npm run typecheck --workspace apps/desktop
if ($LASTEXITCODE -ne 0) { throw "Frontend typecheck failed" }
npm run build --workspace apps/desktop
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }

Push-Location apps\desktop\src-tauri
try {
    cargo fmt -- --check
    if ($LASTEXITCODE -ne 0) { throw "Rust formatting check failed" }
    cargo check --locked --message-format=short
    if ($LASTEXITCODE -ne 0) { throw "Rust check failed" }
    cargo test --locked
    if ($LASTEXITCODE -ne 0) { throw "Rust tests failed" }
} finally {
    Pop-Location
}

powershell -ExecutionPolicy Bypass -File scripts\build_sidecar.ps1
if ($LASTEXITCODE -ne 0) { throw "Packaged Sidecar build failed" }
powershell -ExecutionPolicy Bypass -File scripts\measure_sidecar.ps1
if ($LASTEXITCODE -ne 0) { throw "Packaged Sidecar measurement failed" }

npm run tauri:build --workspace apps/desktop
if ($LASTEXITCODE -ne 0) { throw "Tauri installer build failed" }

$installer = Get-ChildItem `
    -LiteralPath (Join-Path $repoRoot "apps\desktop\src-tauri\target\release\bundle\nsis") `
    -Filter "*-setup.exe" `
    -File |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1
if (-not $installer) { throw "NSIS installer was not generated" }

if (-not $SkipInstallerSmoke) {
    powershell -ExecutionPolicy Bypass -File scripts\windows_installer_smoke.ps1
    if ($LASTEXITCODE -ne 0) { throw "Installer smoke failed" }
}

Write-Output "Engineering release checks passed."
Write-Output "Product Candidate remains blocked until the four-week real-use gate is complete."
