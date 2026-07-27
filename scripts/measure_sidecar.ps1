param(
    [int]$Samples = 3
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$sidecar = Join-Path $repoRoot "apps\desktop\src-tauri\bin\academy-core\academy-core.exe"
if (-not (Test-Path -LiteralPath $sidecar -PathType Leaf)) {
    throw "Packaged Sidecar was not built"
}

$measurements = @()
for ($index = 1; $index -le $Samples; $index++) {
    $runRoot = Join-Path $env:TEMP ("academy-sidecar-measure-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $runRoot | Out-Null
    $stdout = Join-Path $runRoot "stdout.log"
    $stderr = Join-Path $runRoot "stderr.log"
    $env:ACADEMY_UI_TOKEN = "measure-ui"
    $env:ACADEMY_CORE_TOKEN = "measure-core"
    $env:ACADEMY_DATA_DIR = Join-Path $runRoot "data"
    $env:ACADEMY_EMIT_READY = "1"

    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    $process = Start-Process `
        -FilePath $sidecar `
        -WorkingDirectory (Split-Path -Parent $sidecar) `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdout `
        -RedirectStandardError $stderr `
        -PassThru
    $ready = $null
    $deadline = (Get-Date).AddSeconds(60)
    while ((Get-Date) -lt $deadline -and -not $process.HasExited -and -not $ready) {
        if (Test-Path -LiteralPath $stdout) {
            $line = Get-Content -LiteralPath $stdout -ErrorAction SilentlyContinue | Select-Object -Last 1
            if ($line) {
                try { $ready = $line | ConvertFrom-Json } catch {}
            }
        }
        Start-Sleep -Milliseconds 100
    }
    $watch.Stop()
    if (-not $ready) {
        $errorText = if (Test-Path -LiteralPath $stderr) { Get-Content -Raw $stderr } else { "" }
        if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force }
        throw "Packaged Sidecar did not become ready: $errorText"
    }

    $process.Refresh()
    $status = Invoke-RestMethod `
        -Method Get `
        -Uri ("http://127.0.0.1:" + $ready.port + "/api/v1/system/status") `
        -Headers @{ Authorization = "Bearer measure-ui" }
    $workingSetMb = [math]::Round($process.WorkingSet64 / 1MB, 1)
    Invoke-RestMethod `
        -Method Post `
        -Uri ("http://127.0.0.1:" + $ready.port + "/bridge/v1/system/shutdown") `
        -Headers @{ Authorization = "Bearer measure-core" } | Out-Null
    if (-not $process.WaitForExit(10000)) {
        Stop-Process -Id $process.Id -Force
        throw "Packaged Sidecar did not stop after measurement"
    }
    $measurements += [pscustomobject]@{
        sample = $index
        ready_ms = $watch.ElapsedMilliseconds
        working_set_mb = $workingSetMb
        sqlite_version = $status.sqlite.version
        journal_mode = $status.sqlite.journal_mode
    }
}

$sortedReady = @($measurements.ready_ms | Sort-Object)
$summary = [pscustomobject]@{
    samples = $measurements
    ready_median_ms = $sortedReady[[math]::Floor(($sortedReady.Count - 1) / 2)]
    ready_max_ms = $sortedReady[-1]
    peak_working_set_mb = ($measurements.working_set_mb | Measure-Object -Maximum).Maximum
}
$summary | ConvertTo-Json -Depth 4
