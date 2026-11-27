import structlog
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.router import api_router
from app.database import init_db
from app.config import settings
from app.brokers.toss.client import toss_client

log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Starting AI Stock Trading API", env=settings.app_env, paper_mode=settings.paper_trading_enabled)
    await init_db()
    log.info("Database initialized")
    yield
    await toss_client.close()
    log.info("Shutting down AI Stock Trading API")


app = FastAPI(
    title="AI Stock Trading API",
    description="Automated stock trading system — PAPER TRADING MODE ONLY",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

_cors_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/", tags=["System"])
async def root():
    return {
        "name": "AI Stock Trading API",
        "version": "1.0.0",
        "mode": "PAPER TRADING",
        "docs": "/docs",
        "health": "/health",
        "warning": "This system is in paper trading mode. No real money is at risk.",
    }
