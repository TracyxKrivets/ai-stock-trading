from decimal import Decimal
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_env: str = "development"
    app_secret_key: str = "dev-secret-change-in-production"
    api_port: int = 8000
    log_level: str = "INFO"

    # Database
    database_url: str = "sqlite+aiosqlite:///./trading.db"
    postgres_user: str = "trading_user"
    postgres_password: str = "trading_pass"
    postgres_db: str = "trading_db"

    # Paper trading
    paper_trading_enabled: bool = True
    paper_initial_capital_krw: Decimal = Decimal("1000000")
    paper_day_trading_pct: Decimal = Decimal("0.20")
    paper_swing_pct: Decimal = Decimal("0.30")
    paper_longterm_pct: Decimal = Decimal("0.30")
    paper_cash_reserve_pct: Decimal = Decimal("0.20")

    # Toss Securities
    toss_app_key: str = ""
    toss_app_secret: str = ""
    toss_base_url: str = "https://openapi.tossinvest.com"
    toss_real_money_enabled: bool = False  # Hard-locked off by default

    # CORS (comma-separated origins)
    cors_origins: str = "http://localhost:3000,http://localhost:3001"

    # AI providers
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    ai_default_provider: str = "none"

    # Risk management
    risk_per_trade_pct: Decimal = Decimal("0.005")
    max_daily_loss_pct: Decimal = Decimal("0.015")
    max_weekly_loss_pct: Decimal = Decimal("0.04")
    leverage_enabled: bool = False  # Always False
    margin_enabled: bool = False    # Always False

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def is_sqlite(self) -> bool:
        return "sqlite" in self.database_url


settings = Settings()
