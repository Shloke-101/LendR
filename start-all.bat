@echo off
title LendR Starter
cd /d "%~dp0"

echo ===================================================
echo  Starting LendR (coordinator, dashboard, 2 lenders)
echo ===================================================

echo [1/4] Starting PostgreSQL + Redis (Docker)...
docker compose -f infrastructure/docker-compose.yml up -d
if errorlevel 1 (
  echo Docker failed to start the containers. Is Docker Desktop running?
  pause
  exit /b 1
)

echo [2/4] Backend on http://localhost:8000 ...
start "LendR Backend" powershell -NoExit -ExecutionPolicy Bypass -File start-backend.ps1

echo [3/4] Frontend on http://localhost:5173 ...
start "LendR Frontend" powershell -NoExit -ExecutionPolicy Bypass -File start-frontend.ps1

timeout /t 6 /nobreak >nul

echo [4/4] Two lender workers under two separate accounts (peer-to-peer demo)...
start "LendR Worker alpha" powershell -NoExit -ExecutionPolicy Bypass -File start-worker.ps1 -Email provider1@lendr.dev -Password Password123! -WorkerName node-alpha
start "LendR Worker beta" powershell -NoExit -ExecutionPolicy Bypass -File start-worker.ps1 -Email provider2@lendr.dev -Password Password123! -WorkerName node-beta

echo ===================================================
echo  Dashboard: http://localhost:5173
echo  API:       http://localhost:8000  (health: /health)
echo ===================================================
