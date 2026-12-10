"""App and database configuration, loaded from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    database: str
    user: str
    password: str
    pool_size: int
    pool_timeout_seconds: float


@dataclass(frozen=True)
class AppConfig:
    db: DatabaseConfig
    environment: str
    log_level: str
    interest_accrual_enabled: bool


def load_config() -> AppConfig:
    db = DatabaseConfig(
        host=os.getenv("NEOBANK_DB_HOST", "localhost"),
        port=int(os.getenv("NEOBANK_DB_PORT", "5432")),
        database=os.getenv("NEOBANK_DB_NAME", "neobank"),
        user=os.getenv("NEOBANK_DB_USER", "neobank"),
        password=os.getenv("NEOBANK_DB_PASSWORD", ""),
        pool_size=int(os.getenv("NEOBANK_DB_POOL_SIZE", "10")),
        pool_timeout_seconds=float(os.getenv("NEOBANK_DB_POOL_TIMEOUT_SECONDS", "5")),
    )
    return AppConfig(
        db=db,
        environment=os.getenv("NEOBANK_ENV", "local"),
        log_level=os.getenv("NEOBANK_LOG_LEVEL", "INFO"),
        interest_accrual_enabled=os.getenv("NEOBANK_INTEREST_ACCRUAL_ENABLED", "true").lower() == "true",
    )
