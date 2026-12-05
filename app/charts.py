"""Automatic chart selection from a query result's shape.

Rules (first match wins):
- a date/month column + a numeric column            -> line chart
- a categorical column + a numeric column:
    - 2..6 categories and all values >= 0           -> pie chart (share)
    - otherwise                                     -> bar chart (top 15)
- anything else (single value, no numeric column,
  fewer than 2 rows)                                -> no chart

Returns {"type": ..., "figure": <Plotly JSON dict>} or None.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

_DATE_VALUE_RE = re.compile(r"^\d{4}(-\d{2}){0,2}([ T]\d{2}:\d{2}(:\d{2})?)?$")
_DATE_NAME_HINTS = ("date", "month", "mois", "day", "jour", "year", "annee", "année")


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _looks_like_date_column(name: str, values: list) -> bool:
    sample = [v for v in values if v is not None][:5]
    if not sample:
        return False
    if all(isinstance(v, str) and _DATE_VALUE_RE.match(v.strip()) for v in sample):
        # Also accept plain names like 'month' holding '2026-03'.
        return True
    name_l = name.lower()
    return any(h in name_l for h in _DATE_NAME_HINTS) and all(
        isinstance(v, str) for v in sample
    )


def choose_chart(columns: list[str], rows: list[list]) -> dict | None:
    if not columns or len(rows) < 2:
        return None

    import plotly.graph_objects as go

    col_values = {c: [r[i] for r in rows] for i, c in enumerate(columns)}
    numeric_cols = [
        c for c in columns
        if col_values[c] and all(v is None or _is_number(v) for v in col_values[c])
        and any(_is_number(v) for v in col_values[c])
    ]
    if not numeric_cols:
        return None

    date_cols = [c for c in columns if _looks_like_date_column(c, col_values[c])]
    value_col = numeric_cols[0]

    # 1. Time series -> line.
    if date_cols:
        x_col = date_cols[0]
        pairs = sorted(
            ((r[columns.index(x_col)], r[columns.index(value_col)]) for r in rows),
            key=lambda p: str(p[0]),
        )
        fig = go.Figure(go.Scatter(
            x=[str(p[0]) for p in pairs], y=[p[1] for p in pairs],
            mode="lines+markers",
        ))
        fig.update_layout(title=f"{value_col} par {x_col}",
                          xaxis_title=x_col, yaxis_title=value_col)
        return {"type": "line", "figure": json.loads(fig.to_json())}

    # 2. Categorical + numeric.
    cat_cols = [c for c in columns if c != value_col and c not in date_cols]
    if not cat_cols:
        return None
    cat_col = cat_cols[0]
    ci, vi = columns.index(cat_col), columns.index(value_col)
    pairs = [(str(r[ci]), r[vi]) for r in rows if _is_number(r[vi])]

    if 2 <= len(pairs) <= 6 and all(v >= 0 for _, v in pairs):
        fig = go.Figure(go.Pie(labels=[p[0] for p in pairs],
                               values=[p[1] for p in pairs]))
        fig.update_layout(title=f"Répartition de {value_col} par {cat_col}")
        return {"type": "pie", "figure": json.loads(fig.to_json())}

    pairs.sort(key=lambda p: p[1], reverse=True)
    top = pairs[:15]
    fig = go.Figure(go.Bar(x=[p[0] for p in top], y=[p[1] for p in top]))
    fig.update_layout(title=f"{value_col} par {cat_col}",
                      xaxis_title=cat_col, yaxis_title=value_col)
    return {"type": "bar", "figure": json.loads(fig.to_json())}
