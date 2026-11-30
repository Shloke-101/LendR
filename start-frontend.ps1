$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$WebDir = Join-Path $RepoRoot "apps\web"

Set-Location $WebDir
if (-not (Test-Path (Join-Path $WebDir "node_modules"))) {
    Write-Host "Installing frontend dependencies..."
    npm install
}

Write-Host "Starting LendR React frontend on http://localhost:5173 ..."
npm run dev

