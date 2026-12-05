"""Evaluation runner.

Asks every question in eval/questions.json to the real agent (real LLM),
executes the hand-written reference SQL, and compares the two result sets
(execution accuracy — the standard Text-to-SQL metric):

- floats are rounded to 2 decimals before comparison;
- comparison is order-insensitive, UNLESS the reference SQL contains an
  ORDER BY, in which case row order must match too.

Writes eval/results.md with the real numbers — pass or fail, nothing is
adjusted by hand.

Usage (from the project root):
    python eval/run_eval.py [--database-url postgresql://…] \
        [--out eval/results.md] [--backend-label "PostgreSQL 16"]

The agent answers against the selected database (SQLite file by
default). The reference SQL always runs against the canonical SQLite
dataset (data/sales.db): both backends hold the identical seeded
dataset (same generator, same seed), so the reference result sets are
the expected answers for either backend. The comparison logic itself
does not depend on the backend.

Requires GROQ_API_KEY in the environment or in a .env file.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

from app.agent import Text2SQLAgent
from app.llm import DEFAULT_MODEL, GroqLLM

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS_FILE = ROOT / "eval" / "questions.json"
RESULTS_FILE = ROOT / "eval" / "results.md"
DB_PATH = ROOT / "data" / "sales.db"


def _normalize(rows: list[list]) -> list[tuple]:
    out = []
    for row in rows:
        norm = []
        for v in row:
            if isinstance(v, float):
                norm.append(round(v, 2))
            elif isinstance(v, int):
                norm.append(v)
            else:
                norm.append(v)
        out.append(tuple(norm))
    return out


def results_match(agent_rows: list[list], ref_rows: list[list], reference_sql: str) -> bool:
    a, b = _normalize(agent_rows), _normalize(ref_rows)
    if re.search(r"\bORDER\s+BY\b", reference_sql, re.IGNORECASE):
        return a == b
    return sorted(map(repr, a)) == sorted(map(repr, b))


def run_reference_sql(sql: str) -> list[list]:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        return [list(r) for r in conn.execute(sql).fetchall()]
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=None,
        help="Database the AGENT answers against (default: the local "
             "SQLite file). Reference SQL always runs on SQLite.",
    )
    parser.add_argument("--out", default=str(RESULTS_FILE),
                        help="Where to write the Markdown report.")
    parser.add_argument("--backend-label", default="SQLite (local file)",
                        help="Backend name written into the report header.")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    agent = Text2SQLAgent(
        llm=GroqLLM(), db_path=DB_PATH, database_url=args.database_url
    )

    lines = [
        "# Evaluation results",
        "",
        f"- Date: {date.today().isoformat()}",
        f"- Model: `{__import__('os').environ.get('GROQ_MODEL', DEFAULT_MODEL)}` (Groq)",
        f"- Agent database: {args.backend_label}",
        f"- Questions: {len(questions)}",
        f"- Metric: execution accuracy (agent result set vs reference SQL result set)",
        "",
    ]

    import time

    passed = 0
    total_attempts = 0
    table = []
    for i, item in enumerate(questions, start=1):
        question, ref_sql = item["question"], item["reference_sql"]
        try:
            ref_rows = run_reference_sql(ref_sql)
        except Exception as exc:
            table.append((i, question, False, 0, f"reference SQL error: {exc}"))
            continue
        result, exc_note = None, ""
        for try_no in (1, 2):  # one retry, only for provider-side failures
            try:
                result = agent.ask(question)
                break
            except Exception as exc:  # rate limit, quota, network...
                exc_note = f"provider exception: {exc}"
                if try_no == 1:
                    time.sleep(20)
        if result is None:
            attempts, ok, note = 0, False, exc_note
        else:
            attempts = result["attempts"]
            ok = bool(result["success"]) and results_match(
                result["rows"], ref_rows, ref_sql
            )
            note = "" if ok else (result["error"] or "result set differs from reference")
        total_attempts += attempts
        passed += ok
        table.append((i, question, ok, attempts, note))
        print(f"[{i:>2}/{len(questions)}] {'PASS' if ok else 'FAIL'} "
              f"(attempts={attempts}) {question}", flush=True)
        time.sleep(2)  # stay well under the provider's rate limits

    accuracy = passed / len(questions) * 100 if questions else 0.0
    mean_attempts = total_attempts / len(questions) if questions else 0.0

    lines += [
        f"## Score: {passed}/{len(questions)} — execution accuracy {accuracy:.1f}%",
        "",
        f"Mean attempts per question: {mean_attempts:.2f} "
        f"(max {agent.max_attempts}; >1 means the agent had to self-correct)",
        "",
        "| # | Question | Result | Attempts | Note |",
        "|---|----------|--------|----------|------|",
    ]
    for i, question, ok, attempts, note in table:
        safe_note = (note or "").replace("|", "/").replace("\n", " ")[:120]
        lines.append(
            f"| {i} | {question} | {'✅ PASS' if ok else '❌ FAIL'} | {attempts} | {safe_note} |"
        )
    lines.append("")

    out_path = Path(args.out)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nAccuracy: {passed}/{len(questions)} = {accuracy:.1f}%")
    print(f"Mean attempts: {mean_attempts:.2f}")
    print(f"Written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
