param(
    # Connect key from the dashboard: My Machines -> Add machine.
    [Parameter(Mandatory = $true)][string]$Key,
    [string]$ApiUrl = "http://localhost:8000",
    # 0 = use the CPU/RAM limits from the dashboard Settings page (recommended).
    [int]$MaxCpu = 0,
    [int]$MaxRam = 0
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$WorkerDir = Join-Path $RepoRoot "services\worker-agent"
$VenvPython = Join-Path $WorkerDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment for services/worker-agent..."
    python -m venv (Join-Path $WorkerDir ".venv")
    & $VenvPython -m pip install -r (Join-Path $WorkerDir "requirements.txt")
}

$WorkerArgs = @("main.py", "--key", $Key, "--api-url", $ApiUrl)
if ($MaxCpu -gt 0) { $WorkerArgs += @("--max-cpu", $MaxCpu) }
if ($MaxRam -gt 0) { $WorkerArgs += @("--max-ram", $MaxRam) }

Set-Location $WorkerDir
Write-Host "Starting LendR worker -> $ApiUrl ..."
& $VenvPython @WorkerArgs
