"""API tests: the FastAPI app wired to an agent with a fake LLM."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.agent import Text2SQLAgent
from app.api import app, get_agent
from scripts.generate_data import create_schema, populate


class StaticLLM:
    def chat(self, messages):
        return "```sql\nSELECT city, COUNT(*) AS n FROM customers GROUP BY city\n```"


@pytest.fixture()
def client(tmp_path):
    db = tmp_path / "api_sales.db"
    conn = sqlite3.connect(db)
    create_schema(conn)
    populate(conn, seed=3, n_customers=15, n_orders=30)
    conn.close()

    fake_agent = Text2SQLAgent(llm=StaticLLM(), db_path=db)
    app.dependency_overrides[get_agent] = lambda: fake_agent
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ask_returns_answer_object(client):
    r = client.post("/api/ask", json={"question": "Clients par ville ?"})
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["sql"].lower().startswith("select")
    assert body["columns"] == ["city", "n"]
    assert sum(row[1] for row in body["rows"]) == 15
    assert body["attempts"] == 1
