"""Database configuration tests — URL parsing, precedence, and the
agent running against a sqlite:/// URL. No live server needed.

One opt-in test (marked ``pgtest``) exercises a real PostgreSQL server
through the read-only role; it is skipped unless TEXT2SQL_PG_TEST_URL
points at it.
"""
import os
import sqlite3

import pytest

from app.agent import Text2SQLAgent
from app.db import (
    QueryExecutionError,
    execute_readonly,
    parse_database_url,
    resolve_config,
)
from scripts.generate_data import create_schema, populate

GOOD_SQL = "```sql\nSELECT COUNT(*) AS n FROM orders\n```"


class ScriptedLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def chat(self, messages):
        self.calls += 1
        idx = min(self.calls - 1, len(self.replies) - 1)
        return self.replies[idx]


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "test_sales.db"
    conn = sqlite3.connect(path)
    create_schema(conn)
    populate(conn, seed=7, n_customers=20, n_orders=50)
    conn.close()
    return path


# -- parsing ------------------------------------------------------------

def test_parse_none_defaults_to_sqlite():
    cfg = parse_database_url(None)
    assert cfg.backend == "sqlite"
    assert cfg.dialect == "sqlite"
    assert cfg.sqlite_path  # some default path


def test_parse_bare_path_is_sqlite():
    cfg = parse_database_url("some/dir/sales.db")
    assert cfg.backend == "sqlite"
    assert cfg.sqlite_path == "some/dir/sales.db"


def test_parse_sqlite_relative_url():
    cfg = parse_database_url("sqlite:///data/sales.db")
    assert cfg.backend == "sqlite"
    assert cfg.sqlite_path == "data/sales.db"


def test_parse_sqlite_absolute_url():
    cfg = parse_database_url("sqlite:////tmp/sales.db")
    assert cfg.backend == "sqlite"
    assert cfg.sqlite_path == "/tmp/sales.db"


@pytest.mark.parametrize("scheme", ["postgresql", "postgres"])
def test_parse_postgresql_urls(scheme):
    url = f"{scheme}://text2sql_ro@127.0.0.1:5432/text2sql"
    cfg = parse_database_url(url)
    assert cfg.backend == "postgresql"
    assert cfg.dialect == "postgresql"
    assert cfg.label == "PostgreSQL"
    assert cfg.pg_dsn == url


def test_parse_unsupported_scheme_raises():
    with pytest.raises(ValueError):
        parse_database_url("mysql://user@host/db")


# -- precedence ----------------------------------------------------------

def test_resolve_explicit_url_beats_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://ro@h/prod")
    cfg = resolve_config(database_url="sqlite:///local.db", db_path="ignored.db")
    assert cfg.backend == "sqlite"
    assert cfg.sqlite_path == "local.db"


def test_resolve_env_url_beats_db_path(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://ro@h/prod")
    cfg = resolve_config(db_path="local.db")
    assert cfg.backend == "postgresql"


def test_resolve_db_path_fallback(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    cfg = resolve_config(db_path="local.db")
    assert cfg.backend == "sqlite"
    assert cfg.sqlite_path == "local.db"


# -- agent over a sqlite:/// URL -----------------------------------------

def test_agent_runs_against_sqlite_url(db_path):
    agent = Text2SQLAgent(
        llm=ScriptedLLM([GOOD_SQL]), database_url=f"sqlite:///{db_path}"
    )
    assert agent.config.backend == "sqlite"
    result = agent.ask("Combien de commandes ?")
    assert result["success"] is True
    assert result["rows"][0][0] == 50


def test_agent_postgresql_prompt_uses_pg_dialect(db_path):
    agent = Text2SQLAgent(
        llm=ScriptedLLM([GOOD_SQL]),
        database_url="postgresql://text2sql_ro@127.0.0.1:9/text2sql",
    )
    assert agent.config.backend == "postgresql"
    assert "PostgreSQL" in agent.system_prompt
    assert "strftime" not in agent.system_prompt or "never use it" in agent.system_prompt


# -- opt-in: live PostgreSQL through the read-only role ------------------

PG_TEST_URL = os.environ.get("TEXT2SQL_PG_TEST_URL")


@pytest.mark.pgtest
@pytest.mark.skipif(not PG_TEST_URL, reason="TEXT2SQL_PG_TEST_URL not set")
def test_postgresql_readonly_execution():
    cfg = parse_database_url(PG_TEST_URL)
    assert cfg.backend == "postgresql"

    columns, rows = execute_readonly(cfg, "SELECT COUNT(*) AS n FROM orders")
    assert columns == ["n"]
    assert rows[0][0] > 0

    # The read-only session + SELECT-only role must refuse writes at the
    # database layer itself (no SQL guard involved here).
    with pytest.raises(QueryExecutionError):
        execute_readonly(cfg, "DELETE FROM orders")
