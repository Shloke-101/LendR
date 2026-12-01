@echo off
title LendR (local development)
cd /d "%~dp0"

echo ===================================================
echo  LendR local development: database, API, dashboard
echo  (For the all-in-Docker stack use: docker compose up --build)
echo ===================================================

echo [1/3] Starting PostgreSQL + Redis (Docker)...
docker compose -f infrastructure/docker-compose.yml up -d
if errorlevel 1 (
  echo Docker failed to start the containers. Is Docker Desktop running?
  pause
  exit /b 1
)

echo [2/3] API on http://localhost:8000 ...
start "LendR API" powershell -NoExit -ExecutionPolicy Bypass -File start-backend.ps1

echo [3/3] Dashboard on http://localhost:5173 ...
start "LendR Dashboard" powershell -NoExit -ExecutionPolicy Bypass -File start-frontend.ps1

echo.
echo Next: open http://localhost:5173, create an account, go to My Machines -^> Add machine,
echo then run:  .\start-worker.ps1 -Key ^<connect key^>
echo.
pause
