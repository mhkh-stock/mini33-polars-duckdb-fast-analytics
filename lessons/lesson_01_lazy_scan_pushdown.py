"""Lesson 01 -- Lazy scan, predicate + projection pushdown (SAMPLE data).

Question: daily recognised revenue for online orders in June 2025 --
without loading 280,840 rows x 13 columns into memory first.
Concept: pl.scan_parquet builds a query plan, not a DataFrame. The
optimiser pushes the filter into the Parquet scan (SELECTION in the
plan, so row groups outside June can be skipped via statistics) and
projects only the columns the query needs (PROJECT n/13). Filtering
BEFORE .unique() matters: dedupe is a barrier the filter cannot cross,
so the predicate is applied first and dedupe runs on the survivors.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import LINES_PARQUET, run_lesson

TITLE = "Lazy scan + predicate/projection pushdown"
QUESTION = "Daily online recognised revenue, June 2025 (UTC dates)"
CONCEPT = "scan_parquet lazy plan; SELECTION + PROJECT pushdown in explain()"


def lazy_query() -> pl.LazyFrame:
    return (
        pl.scan_parquet(LINES_PARQUET)
        .filter(
            (pl.col("order_ts_utc") >= pl.datetime(2025, 6, 1, time_zone="UTC"))
            & (pl.col("order_ts_utc") < pl.datetime(2025, 7, 1, time_zone="UTC"))
            & (pl.col("status") == "completed")
            & (pl.col("channel") == "online")
        )
        .unique(subset=["line_id"], keep="first")  # after filter: see docstring
        .group_by(pl.col("order_ts_utc").dt.date().alias("day_utc"))
        .agg(
            pl.len().alias("lines"),
            (pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr"))
            .sum().alias("revenue_pkr"),
        )
        .sort("day_utc")
    )


SQL = """
SELECT CAST(order_ts_utc AT TIME ZONE 'UTC' AS DATE) AS day_utc,
       COUNT(*) AS lines,
       SUM(qty * unit_price_pkr - discount_pkr) AS revenue_pkr
FROM order_lines
WHERE order_ts_utc >= TIMESTAMPTZ '2025-06-01 00:00:00+00'
  AND order_ts_utc <  TIMESTAMPTZ '2025-07-01 00:00:00+00'
  AND status = 'completed' AND channel = 'online'
GROUP BY 1 ORDER BY 1
"""


def evidence() -> dict:
    plan = lazy_query().explain(optimized=True)
    raw_plan = lazy_query().explain(optimized=False)
    return {
        "plan_has_selection_pushdown": "SELECTION" in plan,
        "plan_project_line": [ln.strip() for ln in plan.splitlines()
                              if "PROJECT" in ln and "/13" in ln],
        "unoptimized_projects_all_columns": "PROJECT */13" in raw_plan,
    }


def result():
    df, digest = run_lesson("01", lazy_query().collect(), SQL)
    return df, digest, evidence()


if __name__ == "__main__":
    df, digest, ev = result()
    print(df)
    print("Polars == DuckDB, sha256:", digest)
    print(ev)
    print(lazy_query().explain(optimized=True))
