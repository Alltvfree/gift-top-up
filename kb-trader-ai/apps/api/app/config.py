from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "KB Trader AI"
    app_env: str = "development"
    database_url: str
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 20
    session_hours: int = 12  # absolute session lifetime; the access token is refreshed inside it
    web_origin: str = "http://localhost:3000"
    trading_mode: str = "demo"
    live_trading_enabled: bool = False
    crypto_futures_enabled: bool = False
    login_max_failures: int = 5
    login_window_seconds: int = 900

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, v: str) -> str:
        if len(v) < 32 or "CHANGE_ME" in v.upper():
            raise ValueError("JWT_SECRET must be a random value of at least 32 characters (not the CHANGE_ME placeholder).")
        return v

    @field_validator("jwt_algorithm")
    @classmethod
    def _hmac_only(cls, v: str) -> str:
        if v not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be HS256, HS384 or HS512.")
        return v

    @field_validator("live_trading_enabled")
    @classmethod
    def _no_live(cls, v: bool) -> bool:
        if v:
            raise ValueError("Live trading is not implemented in Phase 1; LIVE_TRADING_ENABLED must be false.")
        return v


settings = Settings()
