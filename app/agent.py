"""The Text-to-SQL agent.

Agentic loop:
  1. The LLM receives the schema documentation + few-shot examples and
     writes a SQL query for the user's question.
  2. The query is validated by app.sql_guard (SELECT-only, whitelisted
     tables, single statement).
  3. The query runs read-only (app.db: SQLite opened with URI mode=ro,
     or PostgreSQL as a SELECT-only role inside a read-only session),
     with an execution timeout.
  4. If validation or execution fails, the error is sent back to the LLM
     and it tries again — up to `max_attempts` times. This self-correction
     history is returned to the caller: it is the proof the agent worked.
  5. On success, a chart is chosen from the result shape and everything
     is returned as one answer object.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .charts import choose_chart
from .db import DatabaseConfig, QueryExecutionError, execute_readonly, resolve_config
from .llm import LLMClient
from .schema_doc import build_schema_doc
from .sql_guard import SqlGuardError, validate_sql

DEFAULT_DB_PATH = os.environ.get("DB_PATH", "data/sales.db")
MAX_ATTEMPTS = 3

_DIALECT_NAMES = {"sqlite": "SQLite", "postgresql": "PostgreSQL"}

_MONTH_EXAMPLE = {
    "sqlite": """Question: Chiffre d'affaires par mois ?
```sql
SELECT strftime('%Y-%m', o.order_date) AS month,
       SUM(oi.quantity * oi.unit_price) AS revenue
FROM orders o
JOIN order_items oi ON oi.order_id = o.id
WHERE o.status = 'completed'
GROUP BY month
ORDER BY month
```""",
    "postgresql": """Question: Chiffre d'affaires par mois ?
```sql
SELECT substr(o.order_date, 1, 7) AS month,
       SUM(oi.quantity * oi.unit_price) AS revenue
FROM orders o
JOIN order_items oi ON oi.order_id = o.id
WHERE o.status = 'completed'
GROUP BY month
ORDER BY month
```""",
}


def build_system_prompt(dialect: str = "sqlite") -> str:
    """The full system prompt for one SQL dialect: schema documentation,
    safety/business rules, and few-shot examples."""
    schema_doc = build_schema_doc(dialect)
    month_example = _MONTH_EXAMPLE[dialect]
    dialect_name = _DIALECT_NAMES[dialect]
    return f"""You are a data analyst agent for a Moroccan e-commerce company.
Your only job: translate the user's question into ONE {dialect_name} SELECT query.

{schema_doc}

Rules:
- Output ONLY the SQL query, inside a ```sql code block. No explanations.
- Exactly one SELECT statement. Never modify data.
- Respect the business rules above (revenue = completed orders only).
- Ranking questions: when the question asks WHICH entity ranks first or in
  the top N (quel produit…, quel client…, quelle ville…, le plus…, les N
  meilleurs…), ALWAYS select the entity label AND the value used in
  ORDER BY (the aggregated measure, or the plain column for a catalogue
  ranking such as price) — never return the label alone.
- Grouping by an entity: when you aggregate per customer, product or
  category, GROUP BY the entity's id AND its name (e.g.
  GROUP BY c.id, c.name) and select the name only for display — NEVER
  group by the name alone: two different customers can share exactly the
  same name, and grouping by name would merge them into one fictitious
  entity with summed amounts.
- Status filter: filter orders.status ONLY for revenue / sold quantities
  (business rules above) or when the question explicitly names a status.
  Plain counts of orders include every status — no status filter.
- "Never sold / never ordered / has no …" questions: test membership in
  the FACT table that records the event — a product was sold iff it
  appears in order_items, a customer ordered iff they appear in orders.
  Use LEFT JOIN <fact table> … WHERE <fact table>.id IS NULL (or
  NOT EXISTS against the fact table), joining only the tables needed to
  reach that fact table. NEVER route the test through orders with a
  status condition: "never sold" means absent from order_items entirely,
  whatever the orders' statuses. Never use NOT IN.

Examples:

Question: Quel est le chiffre d'affaires total ?
```sql
SELECT SUM(oi.quantity * oi.unit_price) AS revenue
FROM orders o
JOIN order_items oi ON oi.order_id = o.id
WHERE o.status = 'completed'
```

Question: Quels sont les 5 produits les plus vendus en quantité ?
```sql
SELECT p.name, SUM(oi.quantity) AS total_quantity
FROM order_items oi
JOIN products p ON p.id = oi.product_id
JOIN orders o ON o.id = oi.order_id
WHERE o.status = 'completed'
GROUP BY p.id, p.name
ORDER BY total_quantity DESC
LIMIT 5
```

{month_example}

Question: Quelle catégorie rapporte le plus de chiffre d'affaires ?
```sql
SELECT cat.name, SUM(oi.quantity * oi.unit_price) AS revenue
FROM categories cat
JOIN products p ON p.category_id = cat.id
JOIN order_items oi ON oi.product_id = p.id
JOIN orders o ON o.id = oi.order_id
WHERE o.status = 'completed'
GROUP BY cat.id, cat.name
ORDER BY revenue DESC
LIMIT 1
```

Question: Quel client a passé le plus de commandes ?
```sql
SELECT c.name, COUNT(o.id) AS n_orders
FROM customers c
JOIN orders o ON o.customer_id = c.id
GROUP BY c.id, c.name
ORDER BY n_orders DESC
LIMIT 1
```

Question: Quels clients n'ont jamais passé de commande ?
```sql
SELECT c.name
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.id
WHERE o.id IS NULL
```

Question: Quelles catégories n'ont jamais été vendues ?
```sql
SELECT cat.name
FROM categories cat
WHERE NOT EXISTS (
    SELECT 1
    FROM products p
    JOIN order_items oi ON oi.product_id = p.id
    WHERE p.category_id = cat.id
)
```

Question: Combien de commandes ont été annulées ?
```sql
SELECT COUNT(*) FROM orders WHERE status = 'cancelled'
```
"""


# Default (SQLite) prompt, kept for backward compatibility.
SYSTEM_PROMPT = build_system_prompt("sqlite")

_SQL_BLOCK_RE = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_THINK_RE = re.compile(r"\x3cthink\x3e.*?\x3c/think\x3e", re.DOTALL | re.IGNORECASE)


def extract_sql(text: str) -> str | None:
    """Pull the SQL out of a model reply: prefer a ```sql block, tolerate
    reasoning tags and plain raw SQL."""
    if not text:
        return None
    text = _THINK_RE.sub("", text)
    m = _SQL_BLOCK_RE.search(text)
    if m:
        return m.group(1).strip()
    m = re.search(r"\b(WITH|SELECT)\b.*", text, re.DOTALL | re.IGNORECASE)
    if m:
        candidate = m.group(0).strip()
        return candidate.split("```")[0].strip()
    return None


class Text2SQLAgent:
    def __init__(
        self,
        llm: LLMClient,
        db_path: str | Path = DEFAULT_DB_PATH,
        database_url: str | None = None,
        max_attempts: int = MAX_ATTEMPTS,
    ):
        self.llm = llm
        # Backend selection: explicit database_url > DATABASE_URL env >
        # db_path (SQLite file). See app.db.resolve_config.
        self.config: DatabaseConfig = resolve_config(database_url, db_path)
        self.db_path = self.config.sqlite_path
        self.max_attempts = max_attempts
        self.system_prompt = build_system_prompt(self.config.dialect)

    # -- database ------------------------------------------------------
    def _execute(self, sql: str) -> tuple[list[str], list[list]]:
        """Run a validated query read-only, with a timeout (app.db)."""
        return execute_readonly(self.config, sql)

    # -- main loop -----------------------------------------------------
    def ask(self, question: str) -> dict:
        messages: list[dict] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": f"Question: {question}"},
        ]
        history: list[dict] = []
        last_sql: str | None = None
        last_error: str | None = None

        for attempt in range(1, self.max_attempts + 1):
            reply = self.llm.chat(messages)
            messages.append({"role": "assistant", "content": reply})
            sql = extract_sql(reply)

            if sql is None:
                last_error = "No SQL query found in the model reply."
                history.append({"attempt": attempt, "sql": None, "error": last_error})
                messages.append({
                    "role": "user",
                    "content": f"Error: {last_error} Reply with a single SELECT "
                               "query inside a ```sql code block.",
                })
                continue

            last_sql = sql
            try:
                validated = validate_sql(sql)
            except SqlGuardError as exc:
                last_error = f"Query rejected by the safety validator: {exc}"
                history.append({"attempt": attempt, "sql": sql, "error": last_error})
                messages.append({
                    "role": "user",
                    "content": f"Error: {last_error} Fix the query and reply "
                               "with a single SELECT inside a ```sql code block.",
                })
                continue

            try:
                columns, rows = self._execute(validated)
            except QueryExecutionError as exc:
                last_error = f"{self.config.label} execution error: {exc}"
                history.append({"attempt": attempt, "sql": sql, "error": last_error})
                messages.append({
                    "role": "user",
                    "content": f"Error: {last_error} Fix the query and reply "
                               "with a single SELECT inside a ```sql code block.",
                })
                continue

            history.append({"attempt": attempt, "sql": sql, "error": None})
            return {
                "question": question,
                "success": True,
                "sql": sql,
                "columns": columns,
                "rows": rows,
                "chart": choose_chart(columns, rows),
                "attempts": attempt,
                "history": history,
                "error": None,
            }

        return {
            "question": question,
            "success": False,
            "sql": last_sql,
            "columns": [],
            "rows": [],
            "chart": None,
            "attempts": self.max_attempts,
            "history": history,
            "error": last_error,
        }
