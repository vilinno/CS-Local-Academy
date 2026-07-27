param(
    [string]$ImageTag = "cs-academy-notebook-runner:0.1.0"
)

$ErrorActionPreference = "Stop"
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$buildContext = Join-Path $repositoryRoot "packages\runner\notebook"

docker build --pull=false --network=default --tag $ImageTag $buildContext
if ($LASTEXITCODE -ne 0) {
    throw "Notebook Runner image build failed."
}

$imageId = (docker image inspect $ImageTag --format '{{.Id}}').Trim()
if ($LASTEXITCODE -ne 0 -or -not $imageId.StartsWith("sha256:")) {
    throw "Notebook Runner image digest lookup failed."
}

Write-Output "Notebook Runner is ready."
Write-Output "ACADEMY_NOTEBOOK_RUNNER_IMAGE=$imageId"
