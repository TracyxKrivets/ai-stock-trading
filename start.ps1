# =============================================================
# AI Stock Trading API - One-Command Startup Script
# =============================================================
# Usage: .\start.ps1
# =============================================================

$ErrorActionPreference = "Stop"
$ProjectDir = $PSScriptRoot

Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  AI Stock Trading API - Starting Up" -ForegroundColor Cyan
Write-Host "  Mode: PAPER TRADING (no real money)" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

Set-Location $ProjectDir

# --- Check Python ---
try {
    $pythonVersion = python --version 2>&1
    Write-Host "[OK] $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "[ERROR] Python not found. Download from https://python.org" -ForegroundColor Red
    exit 1
}

# --- Create .env if missing ---
if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") {
        Copy-Item ".env.example" ".env"
        Write-Host "[SETUP] Created .env from .env.example" -ForegroundColor Yellow
        Write-Host "        You can edit .env to add your API keys later." -ForegroundColor Yellow
    } else {
        Write-Host "[ERROR] .env.example not found. Please reinstall the project." -ForegroundColor Red
        exit 1
    }
}

# --- Create/activate virtual environment ---
if (-not (Test-Path ".venv")) {
    Write-Host "[SETUP] Creating Python virtual environment..." -ForegroundColor Yellow
    python -m venv .venv
    Write-Host "[OK] Virtual environment created" -ForegroundColor Green
}

$activateScript = ".\.venv\Scripts\Activate.ps1"
if (Test-Path $activateScript) {
    & $activateScript
    Write-Host "[OK] Virtual environment activated" -ForegroundColor Green
} else {
    Write-Host "[ERROR] Cannot activate virtual environment. Try running as Administrator." -ForegroundColor Red
    exit 1
}

# --- Install dependencies ---
Write-Host "[SETUP] Installing/checking Python packages..." -ForegroundColor Yellow
pip install -r requirements.txt --quiet
Write-Host "[OK] Dependencies ready" -ForegroundColor Green

# --- Start the API ---
Write-Host ""
Write-Host "[START] Launching API on http://localhost:8000" -ForegroundColor Cyan
Write-Host "        API docs:    http://localhost:8000/docs" -ForegroundColor Cyan
Write-Host "        Health:      http://localhost:8000/health" -ForegroundColor Cyan
Write-Host ""
Write-Host "        Press Ctrl+C to stop." -ForegroundColor Yellow
Write-Host ""

uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
