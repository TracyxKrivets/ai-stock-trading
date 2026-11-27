# AI Stock Trading API

Automated stock trading system for Korean and US stocks.
**Currently in PAPER TRADING mode — no real money is used.**

---

## Quick Start (Windows PowerShell)

### Step 1 — Open PowerShell and go to the project folder

```powershell
cd D:\ai-stock-trading
```

### Step 2 — Run the startup script

```powershell
.\start.ps1
```

That's it. The script will:
- Create a `.env` file from the example
- Create a Python virtual environment
- Install all packages
- Start the API at http://localhost:8000

### Step 3 — Open the API in your browser

- **API documentation (interactive):** http://localhost:8000/docs
- **Health check:** http://localhost:8000/health
- **API root:** http://localhost:8000

---

## First-Time Setup

### If the script fails with "execution policy" error

Run this once in PowerShell as Administrator:
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### If you see "Python not found"

Download Python from https://python.org/downloads — choose **Python 3.11 or newer**.
During installation, check "Add Python to PATH".

---

## Project Structure

```
D:\ai-stock-trading\
├── app\
│   ├── main.py          ← FastAPI app entry point
│   ├── config.py        ← All settings (reads from .env)
│   ├── database.py      ← Database connection
│   ├── models\          ← Database table definitions
│   ├── api\             ← API endpoints
│   ├── strategies\      ← Trading strategy modules
│   ├── risk\            ← Risk management (cannot be overridden)
│   ├── paper\           ← Paper trading engine
│   ├── backtesting\     ← Historical testing engine
│   ├── brokers\toss\    ← Toss Securities API client
│   └── ai\providers\    ← Optional AI analysis
├── tests\               ← Automated tests
├── .env.example         ← Configuration template
├── .env                 ← Your configuration (DO NOT commit this)
├── start.ps1            ← One-command startup script
├── requirements.txt     ← Python packages
├── docker-compose.yml   ← Docker setup
└── PROJECT_STATUS.md    ← Milestone progress
```

---

## Configuration (.env file)

After running `.\start.ps1` once, a `.env` file is created automatically.
Open it with Notepad to add your API keys:

```
D:\ai-stock-trading\.env
```

### Where to get API keys

| Key | Where to get it |
|-----|----------------|
| `TOSS_APP_KEY` | https://developers.tossinvest.com → Create App |
| `TOSS_APP_SECRET` | Same page as above |
| `OPENAI_API_KEY` | https://platform.openai.com/api-keys (optional) |
| `GEMINI_API_KEY` | https://aistudio.google.com/app/apikey (optional) |
| `ANTHROPIC_API_KEY` | https://console.anthropic.com/settings/keys (optional) |

**Important:** AI keys are optional. The trading system works without them.

---

## Safety Features

- **Paper trading is ON by default.** No real money is ever used.
- **Live trading is permanently disabled** until you explicitly enable it (requires code change + API key with trading permission).
- **Risk limits are hard-coded:** 0.5% risk per trade, 1.5% max daily loss, 4% max weekly loss.
- **Leverage and margin are disabled.**
- **API keys are never shown in the browser.**

---

## Running Tests

```powershell
cd D:\ai-stock-trading
.\.venv\Scripts\Activate.ps1
pytest
```

---

## Docker Setup (Optional — for PostgreSQL)

If you want to use PostgreSQL instead of the default SQLite:

### Step 1 — Install Docker Desktop
Download from https://www.docker.com/products/docker-desktop

### Step 2 — Start the database

```powershell
cd D:\ai-stock-trading
docker-compose up db -d
```

### Step 3 — Update .env

Change this line in `.env`:
```
DATABASE_URL=postgresql+asyncpg://trading_user:trading_pass@localhost:5432/trading_db
```

### Step 4 — Start normally

```powershell
.\start.ps1
```

---

## Development Milestones

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Project Foundation | ✅ Done |
| 2 | Toss Market Data | ⏳ Next |
| 3 | Strategy Modules | ⏳ Pending |
| 4 | Risk Management | ⏳ Pending |
| 5 | Backtesting | ⏳ Pending |
| 6 | Paper Trading Engine | ⏳ Pending |
| 7 | AI Research | ⏳ Pending |
| 8 | Dashboard | ⏳ Pending |
| 9 | Cloud Deployment | ⏳ Pending |

See `PROJECT_STATUS.md` for detailed progress.

---

## Stopping the API

Press `Ctrl+C` in the PowerShell window where the API is running.

---

## Getting Help

If you see an error you don't understand:
1. Copy the error message
2. Check `PROJECT_STATUS.md` for known issues
3. The API logs everything — look at the PowerShell output for clues

**Never share your `.env` file with anyone.**
