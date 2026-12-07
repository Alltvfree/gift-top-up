from fastapi import FastAPI, HTTPException
import redis
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.config import settings
from app.db import engine
from app.routes.auth import router as auth_router

_dev = settings.app_env == "development"
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs" if _dev else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _dev else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

@app.get("/health/live", tags=["health"])
def live():
    return {"status": "alive", "service": "kb-trader-api"}

@app.get("/health/ready", tags=["health"])
def ready():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="database unavailable")
    try:
        redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2).ping()
    except Exception:
        raise HTTPException(status_code=503, detail="redis unavailable")
    return {
        "status": "ready",
        "database": "connected",
        "redis": "connected",
        "trading_mode": settings.trading_mode,
        "live_trading_enabled": settings.live_trading_enabled,
        "crypto_futures_enabled": settings.crypto_futures_enabled,
    }

app.include_router(auth_router)
