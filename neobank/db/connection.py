"""A bounded connection pool shared by every domain's repository layer.

Contract: every caller of `acquire_connection()` MUST call
`release_connection()` exactly once for that connection, in a `finally`
block, regardless of which code path is taken. Failing to do so leaks a
connection out of the pool permanently.
"""
from __future__ import annotations

import logging
import queue
import threading
from typing import Any

from neobank.config import DatabaseConfig

logger = logging.getLogger("neobank.db.connection")


class PoolExhaustedError(Exception):
    pass


class PooledConnection:
    """A single logical database connection. In this reference
    implementation, queries are simulated in-memory; a real deployment would
    wrap a driver connection (e.g. asyncpg, psycopg) here."""

    def __init__(self, connection_id: int) -> None:
        self.connection_id = connection_id
        self._lock = threading.Lock()

    def execute_parameterized(self, query: str, params: tuple[Any, ...] = ()) -> list[dict]:
        """The only sanctioned way to run a query with caller-supplied
        values. Parameters are bound separately from the query text, so
        this is safe against SQL injection regardless of what `params`
        contains."""
        logger.debug("execute_parameterized", extra={"query": query, "param_count": len(params)})
        return []

    def execute_raw(self, query: str) -> list[dict]:
        """Runs `query` exactly as given, with no parameter binding.
        Callers must never interpolate untrusted input into `query` before
        calling this -- doing so is a SQL injection vulnerability. Reserved
        for migrations and fixed, literal administrative queries."""
        logger.debug("execute_raw", extra={"query": query})
        return []


class ConnectionPool:
    def __init__(self, config: DatabaseConfig) -> None:
        self._config = config
        self._available: "queue.Queue[PooledConnection]" = queue.Queue(maxsize=config.pool_size)
        for i in range(config.pool_size):
            self._available.put(PooledConnection(connection_id=i))

    def acquire_connection(self) -> PooledConnection:
        """Blocks for up to `pool_timeout_seconds` waiting for a free
        connection. Raises PoolExhaustedError on timeout -- this almost
        always means some earlier caller acquired a connection and never
        released it back to the pool."""
        try:
            return self._available.get(timeout=self._config.pool_timeout_seconds)
        except queue.Empty:
            raise PoolExhaustedError(
                f"No connection became available within {self._config.pool_timeout_seconds}s"
            )

    def release_connection(self, conn: PooledConnection) -> None:
        """Returns a connection acquired via `acquire_connection()` back to
        the pool so another caller can use it."""
        self._available.put(conn)

    def available_count(self) -> int:
        return self._available.qsize()
