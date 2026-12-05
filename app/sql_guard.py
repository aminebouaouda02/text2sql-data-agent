"""SQL validation layer.

Every query produced by the LLM must pass this guard before it is allowed
anywhere near the database. The rules:

1. Exactly ONE statement (a single trailing semicolon is tolerated).
2. The statement must be a SELECT (a WITH ... SELECT CTE is accepted, but
   the statement after the CTE definitions must be a SELECT).
3. No forbidden keyword anywhere: INSERT, UPDATE, DELETE, DROP, ALTER,
   CREATE, PRAGMA, REPLACE, TRUNCATE, ATTACH, DETACH, VACUUM, REINDEX,
   GRANT, INTO, ...
4. Every table referenced in FROM / JOIN must be whitelisted
   (app.schema_doc.ALLOWED_TABLES) or be a CTE name defined by the query.
"""
from __future__ import annotations

import re

from .schema_doc import ALLOWED_TABLES

FORBIDDEN_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "PRAGMA",
    "REPLACE", "TRUNCATE", "ATTACH", "DETACH", "VACUUM", "REINDEX",
    "GRANT", "REVOKE", "INTO", "EXEC", "EXECUTE", "CALL",
}


class SqlGuardError(ValueError):
    """Raised when a query fails validation. The message is fed back to
    the LLM so it can correct itself."""


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return sql


def _cte_names(sql: str) -> set[str]:
    """Names defined by WITH name AS (...) clauses."""
    return {m.group(1).lower() for m in re.finditer(r"(?:WITH|,)\s*([A-Za-z_][\w]*)\s+AS\s*\(", sql, re.IGNORECASE)}


def _referenced_tables(sql: str) -> list[str]:
    """Table identifiers appearing right after FROM or JOIN."""
    tables = []
    for m in re.finditer(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w]*)", sql, re.IGNORECASE):
        tables.append(m.group(1).lower())
    return tables


def validate_sql(sql: str) -> str:
    """Return the cleaned SQL if it is a safe read-only query, else raise
    SqlGuardError with an explanation."""
    if not sql or not sql.strip():
        raise SqlGuardError("Empty query.")

    cleaned = _strip_comments(sql).strip()

    # 1. Single statement.
    body = cleaned.rstrip().rstrip(";").strip()
    if ";" in body:
        raise SqlGuardError("Multiple statements are not allowed; provide a single SELECT.")
    cleaned = body

    # Token-level checks. String literals are blanked first so that a word
    # like 'delete' inside a quoted value cannot trigger a false positive.
    no_literals = re.sub(r"'[^']*'", "''", cleaned)
    words = re.findall(r"[A-Za-z_]+", no_literals.upper())

    if not words:
        raise SqlGuardError("Empty query.")

    # 2. Must be a SELECT (possibly behind a WITH).
    if words[0] == "SELECT":
        pass
    elif words[0] == "WITH":
        # The main statement verb is the first SELECT/INSERT/UPDATE/DELETE
        # keyword occurring at parenthesis depth 0 (i.e. outside the CTE
        # definitions). Require it to be SELECT.
        main_verb = None
        depth = 0
        for token in re.finditer(r"\(|\)|[A-Za-z_]+", no_literals):
            tok = token.group(0)
            if tok == "(":
                depth += 1
            elif tok == ")":
                depth -= 1
            elif depth == 0 and tok.upper() in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                main_verb = tok.upper()
                break
        if main_verb != "SELECT":
            raise SqlGuardError("Only WITH ... SELECT queries are allowed.")
    else:
        raise SqlGuardError(f"Only SELECT queries are allowed, got: {words[0]}.")

    # 3. Forbidden keywords anywhere.
    found = FORBIDDEN_KEYWORDS.intersection(words)
    if found:
        raise SqlGuardError(
            f"Forbidden keyword(s) in query: {', '.join(sorted(found))}. "
            "Only read-only SELECT queries are allowed."
        )

    # 4. Whitelisted tables only.
    allowed = ALLOWED_TABLES | _cte_names(cleaned)
    for table in _referenced_tables(cleaned):
        if table not in allowed:
            raise SqlGuardError(
                f"Table '{table}' is not in the allowed list: "
                f"{', '.join(sorted(ALLOWED_TABLES))}."
            )

    return cleaned
