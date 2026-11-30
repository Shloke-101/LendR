param(
    [string]$BindHost = "0.0.0.0",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ApiDir = Join-Path $RepoRoot "services\api"
$VenvPython = Join-Path $ApiDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment for services/api..."
    python -m venv (Join-Path $ApiDir ".venv")
    & $VenvPython -m pip install -r (Join-Path $ApiDir "requirements.txt")
}

Set-Location $ApiDir
Write-Host "Starting LendR FastAPI backend on http://${BindHost}:${Port} ..."
& $VenvPython -m uvicorn app.main:app --reload --host $BindHost --port $Port

