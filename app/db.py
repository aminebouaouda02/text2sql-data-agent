"""Database configuration and read-only query execution.

Two backends, selected by ``DATABASE_URL``:

- **SQLite** (default — local development and the unit tests): a plain
  file path, a ``sqlite:///`` URL, or no URL at all (then ``DB_PATH`` /
  ``data/sales.db``). Queries run through a connection opened with URI
  ``mode=ro`` plus ``PRAGMA query_only`` and a progress-handler timeout.
- **PostgreSQL** (production): a ``postgresql://`` URL. The agent is
  expected to connect as a role holding SELECT-only grants on the sales
  tables; on top of that, the session is switched to read-only and given
  a ``statement_timeout``, so even a bug elsewhere cannot write.

``execute_readonly`` is the single door to the database: the agent's SQL
guard validates first, this module executes read-only, and any failure is
raised as :class:`QueryExecutionError` with the backend's own message —
the agent feeds that message back to the LLM for self-correction.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_SQLITE_PATH = os.environ.get("DB_PATH", "data/sales.db")
SQLITE_TIMEOUT_SECONDS = 5.0
PG_STATEMENT_TIMEOUT_MS = 5000


class QueryExecutionError(Exception):
    """A validated query failed at execution time (either backend)."""


@dataclass(frozen=True)
class DatabaseConfig:
    backend: str  # "sqlite" | "postgresql"
    sqlite_path: str | None = None
    pg_dsn: str | None = None

    @property
    def dialect(self) -> str:
        """SQL dialect name, used to pick the right prompt/schema doc."""
        return self.backend

    @property
    def label(self) -> str:
        return "SQLite" if self.backend == "sqlite" else "PostgreSQL"


def parse_database_url(
    url: str | None,
    default_sqlite_path: str = DEFAULT_SQLITE_PATH,
) -> DatabaseConfig:
    """Parse a DATABASE_URL (or bare SQLite path) into a DatabaseConfig."""
    if not url:
        return DatabaseConfig(backend="sqlite", sqlite_path=default_sqlite_path)
    scheme = urlparse(url).scheme.lower()
    if scheme in ("postgresql", "postgres"):
        return DatabaseConfig(backend="postgresql", pg_dsn=url)
    if scheme == "sqlite":
        # sqlite:///rel.db -> path "/rel.db" -> rel.db
        # sqlite:////abs.db -> path "//abs.db" -> /abs.db
        path = urlparse(url).path
        if path.startswith("/"):
            path = path[1:]
        return DatabaseConfig(backend="sqlite", sqlite_path=path or default_sqlite_path)
    if scheme == "" or len(scheme) == 1:  # bare path (or Windows drive)
        return DatabaseConfig(backend="sqlite", sqlite_path=url)
    raise ValueError(
        f"Unsupported DATABASE_URL scheme {scheme!r}: "
        "use postgresql://…, sqlite:///… or a plain SQLite file path."
    )


def resolve_config(
    database_url: str | None = None,
    db_path: str | Path | None = None,
) -> DatabaseConfig:
    """Precedence: explicit ``database_url`` > ``DATABASE_URL`` env var >
    explicit ``db_path`` > ``DB_PATH`` env var > ``data/sales.db``."""
    url = database_url or os.environ.get("DATABASE_URL")
    if url:
        return parse_database_url(url)
    return DatabaseConfig(
        backend="sqlite",
        sqlite_path=str(db_path) if db_path is not None else DEFAULT_SQLITE_PATH,
    )


def execute_readonly(
    config: DatabaseConfig, sql: str
) -> tuple[list[str], list[list]]:
    """Execute one already-validated SELECT, read-only, with a timeout."""
    if config.backend == "sqlite":
        return _execute_sqlite(config, sql)
    return _execute_postgresql(config, sql)


def _execute_sqlite(
    config: DatabaseConfig, sql: str
) -> tuple[list[str], list[list]]:
    uri = f"file:{Path(config.sqlite_path).resolve()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=SQLITE_TIMEOUT_SECONDS)
    except sqlite3.Error as exc:
        raise QueryExecutionError(str(exc)) from exc
    try:
        conn.execute("PRAGMA query_only = ON")
        ticks = {"n": 0}

        def _progress() -> int:
            ticks["n"] += 1
            # ~1000 VM instructions per tick; abort well past the timeout.
            return 1 if ticks["n"] > 50_000 else 0

        conn.set_progress_handler(_progress, 1000)
        cur = conn.execute(sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = [list(r) for r in cur.fetchall()]
        return columns, rows
    except sqlite3.Error as exc:
        raise QueryExecutionError(str(exc)) from exc
    finally:
        conn.close()


def _execute_postgresql(
    config: DatabaseConfig, sql: str
) -> tuple[list[str], list[list]]:
    import psycopg  # lazy: pure-SQLite users don't need the driver

    try:
        with psycopg.connect(
            config.pg_dsn,
            connect_timeout=5,
            options=f"-c statement_timeout={PG_STATEMENT_TIMEOUT_MS}",
        ) as conn:
            # Second line of defence after the role's SELECT-only grants:
            # this session can never write, whatever SQL reaches it.
            conn.set_read_only(True)
            with conn.cursor() as cur:
                cur.execute(sql)
                columns = (
                    [d.name for d in cur.description] if cur.description else []
                )
                rows = [list(r) for r in cur.fetchall()]
                return columns, rows
    except psycopg.Error as exc:
        raise QueryExecutionError(str(exc).strip()) from exc
