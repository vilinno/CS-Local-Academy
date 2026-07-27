$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$distRoot = Join-Path $repoRoot "apps\desktop\src-tauri\bin"
$workRoot = Join-Path $repoRoot "build\pyinstaller"
$serviceRoot = Join-Path $repoRoot "services\academy-core"
$schemaFile = Join-Path $repoRoot "packages\course-schema\schema\1.0\course.schema.json"
$entryPoint = Join-Path $repoRoot "scripts\academy_core_sidecar.py"

python -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Missing build dependency. Run: python -m pip install -e '.[build]'"
}

New-Item -ItemType Directory -Force -Path $distRoot | Out-Null
New-Item -ItemType Directory -Force -Path $workRoot | Out-Null

python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --name academy-core `
    --distpath $distRoot `
    --workpath $workRoot `
    --specpath $workRoot `
    --paths $serviceRoot `
    --hidden-import academy_core.db_models `
    --add-data "$serviceRoot\alembic.ini;." `
    --add-data "$serviceRoot\migrations;migrations" `
    --add-data "$schemaFile;course-schema\schema\1.0" `
    $entryPoint
if ($LASTEXITCODE -ne 0) {
    throw "Python Sidecar onedir build failed"
}

$sidecar = Join-Path $distRoot "academy-core\academy-core.exe"
if (-not (Test-Path -LiteralPath $sidecar -PathType Leaf)) {
    throw "Sidecar artifact not found: $sidecar"
}
Write-Output $sidecar
