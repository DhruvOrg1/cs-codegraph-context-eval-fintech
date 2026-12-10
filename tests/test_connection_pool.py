import pytest

from neobank.config import DatabaseConfig
from neobank.db.connection import ConnectionPool, PoolExhaustedError


def _config(pool_size: int = 2, timeout: float = 0.1) -> DatabaseConfig:
    return DatabaseConfig(
        host="localhost", port=5432, database="test", user="test", password="",
        pool_size=pool_size, pool_timeout_seconds=timeout,
    )


def test_pool_starts_with_configured_size():
    pool = ConnectionPool(_config(pool_size=3))
    assert pool.available_count() == 3


def test_acquire_reduces_available_count():
    pool = ConnectionPool(_config(pool_size=2))
    pool.acquire_connection()
    assert pool.available_count() == 1


def test_release_returns_connection_to_pool():
    pool = ConnectionPool(_config(pool_size=1))
    conn = pool.acquire_connection()
    pool.release_connection(conn)
    assert pool.available_count() == 1


def test_pool_exhausted_raises_after_timeout():
    pool = ConnectionPool(_config(pool_size=1, timeout=0.05))
    pool.acquire_connection()  # the only connection, never released
    with pytest.raises(PoolExhaustedError):
        pool.acquire_connection()


def test_execute_parameterized_does_not_raise():
    pool = ConnectionPool(_config())
    conn = pool.acquire_connection()
    try:
        result = conn.execute_parameterized("SELECT 1", ())
        assert result == []
    finally:
        pool.release_connection(conn)
