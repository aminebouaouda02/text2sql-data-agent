"""Chart chooser: one test per result shape."""
from app.charts import choose_chart


def test_date_plus_numeric_gives_line():
    chart = choose_chart(
        ["month", "revenue"],
        [["2026-01", 100.0], ["2026-02", 150.0], ["2026-03", 120.0]],
    )
    assert chart is not None and chart["type"] == "line"


def test_many_categories_give_bar():
    rows = [[f"Ville{i}", 100 - i] for i in range(10)]
    chart = choose_chart(["city", "orders"], rows)
    assert chart is not None and chart["type"] == "bar"


def test_few_categories_give_pie():
    chart = choose_chart(
        ["segment", "revenue"],
        [["Particulier", 800.0], ["Entreprise", 200.0]],
    )
    assert chart is not None and chart["type"] == "pie"


def test_single_value_gives_no_chart():
    assert choose_chart(["count"], [[42]]) is None


def test_no_numeric_column_gives_no_chart():
    assert choose_chart(["name"], [["a"], ["b"]]) is None


def test_empty_rows_give_no_chart():
    assert choose_chart(["city", "n"], []) is None
