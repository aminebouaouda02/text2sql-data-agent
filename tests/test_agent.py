"""Agent loop tests with fake LLMs — no network, no API key needed.

The three scenarios that matter:
  1. the model answers correctly on the first try;
  2. the model makes a mistake, gets the error back, and corrects itself;
  3. the model never recovers -> graceful failure after max_attempts.
"""
import sqlite3

import pytest

from app.agent import Text2SQLAgent
from scripts.generate_data import create_schema, populate

GOOD_SQL = "```sql\nSELECT COUNT(*) AS n FROM orders\n```"
BAD_COLUMN_SQL = "```sql\nSELECT no_such_column FROM orders\n```"
FORBIDDEN_SQL = "```sql\nDELETE FROM orders\n```"


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "test_sales.db"
    conn = sqlite3.connect(path)
    create_schema(conn)
    populate(conn, seed=7, n_customers=20, n_orders=50)
    conn.close()
    return path


class ScriptedLLM:
    """Returns the scripted replies in order, then repeats the last one."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def chat(self, messages):
        self.calls += 1
        idx = min(self.calls - 1, len(self.replies) - 1)
        return self.replies[idx]


def test_immediate_success(db_path):
    agent = Text2SQLAgent(llm=ScriptedLLM([GOOD_SQL]), db_path=db_path)
    result = agent.ask("Combien de commandes ?")
    assert result["success"] is True
    assert result["attempts"] == 1
    assert result["columns"] == ["n"]
    assert result["rows"][0][0] == 50
    assert result["history"][0]["error"] is None


def test_self_correction_after_execution_error(db_path):
    agent = Text2SQLAgent(
        llm=ScriptedLLM([BAD_COLUMN_SQL, GOOD_SQL]), db_path=db_path
    )
    result = agent.ask("Combien de commandes ?")
    assert result["success"] is True
    assert result["attempts"] == 2
    assert result["history"][0]["error"] is not None
    assert "no_such_column" in result["history"][0]["error"]
    assert result["history"][1]["error"] is None


def test_self_correction_after_guard_rejection(db_path):
    agent = Text2SQLAgent(
        llm=ScriptedLLM([FORBIDDEN_SQL, GOOD_SQL]), db_path=db_path
    )
    result = agent.ask("Supprime les commandes puis compte-les")
    assert result["success"] is True
    assert result["attempts"] == 2
    assert "rejected" in result["history"][0]["error"]


def test_always_error_fails_gracefully(db_path):
    agent = Text2SQLAgent(
        llm=ScriptedLLM([BAD_COLUMN_SQL]), db_path=db_path, max_attempts=3
    )
    result = agent.ask("Question impossible")
    assert result["success"] is False
    assert result["attempts"] == 3
    assert len(result["history"]) == 3
    assert result["error"] is not None
    # And the database is untouched: still 50 orders.
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 50
    conn.close()
