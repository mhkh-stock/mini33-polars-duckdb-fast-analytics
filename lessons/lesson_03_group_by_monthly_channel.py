"""Lesson 03 -- group_by monthly x channel (SAMPLE data).

Question: monthly recognised revenue, distinct orders and average line
value per channel, 2023-2025. Distinct-order counting is the trap:
COUNT(DISTINCT order_id) in SQL, n_unique() in Polars -- counting lines
instead would overstate orders by the lines-per-order factor.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import run_lesson, scan_lines

TITLE = "group_by: monthly revenue by channel"
QUESTION = "Monthly recognised revenue / orders / avg line value by channel"
CONCEPT = "group_by + agg; dt.truncate month; n_unique vs COUNT(DISTINCT)"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")


def polars_result() -> pl.DataFrame:
    return (
        scan_lines()
        .filter(pl.col("status") == "completed")
        .group_by(
            pl.col("order_ts_utc").dt.truncate("1mo").dt.date().alias("month"),
            "channel",
        )
        .agg(
            pl.len().alias("lines"),
            pl.col("order_id").n_unique().alias("orders"),
            NET.sum().alias("revenue_pkr"),
            NET.mean().round(2).alias("avg_line_pkr"),
        )
        .sort(["month", "channel"])
        .collect()
    )


SQL = """
SELECT CAST(date_trunc('month', order_ts_utc AT TIME ZONE 'UTC') AS DATE) AS month,
       channel,
       COUNT(*) AS lines,
       COUNT(DISTINCT order_id) AS orders,
       SUM(qty * unit_price_pkr - discount_pkr) AS revenue_pkr,
       ROUND(AVG(qty * unit_price_pkr - discount_pkr), 2) AS avg_line_pkr
FROM order_lines WHERE status = 'completed'
GROUP BY 1, 2 ORDER BY 1, 2
"""


def result():
    df, digest = run_lesson("03", polars_result(), SQL)
    return df, digest, {"months": int(df["month"].n_unique()),
                        "total_revenue_pkr": int(df["revenue_pkr"].sum())}


if __name__ == "__main__":
    df, digest, ev = result()
    print(df.head(9)); print("rows", df.height)
    print("Polars == DuckDB, sha256:", digest); print(ev)
