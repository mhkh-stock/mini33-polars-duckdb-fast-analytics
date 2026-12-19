"""Lesson 04 -- group_by_dynamic + rolling windows (SAMPLE data).

Question: daily recognised revenue in 2025 with 7-day and 28-day
rolling sums. Two traps handled explicitly: (1) the calendar must be
complete before rolling, or a missing day silently stretches the
window -- both sides build a date spine; rolling values stay NULL until
the window is full (Polars default; SQL needs an explicit CASE, since
ROWS BETWEEN happily sums a partial window at the series start). and left-join revenue onto it;
(2) rolling_sum in Polars and ROWS BETWEEN in SQL agree only because
the spine guarantees one row per day.
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import run_lesson, scan_lines

TITLE = "group_by_dynamic + 7d/28d rolling revenue"
QUESTION = "Daily 2025 recognised revenue with 7-day and 28-day rolling sums"
CONCEPT = "group_by_dynamic(every='1d'); calendar spine; rolling_sum vs ROWS BETWEEN"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")


def polars_result() -> pl.DataFrame:
    daily = (
        scan_lines()
        .filter((pl.col("status") == "completed")
                & (pl.col("order_ts_utc") >= pl.datetime(2025, 1, 1, time_zone="UTC"))
                & (pl.col("order_ts_utc") < pl.datetime(2026, 1, 1, time_zone="UTC")))
        .sort("order_ts_utc")
        .group_by_dynamic("order_ts_utc", every="1d")
        .agg(NET.sum().alias("revenue_pkr"))
        .with_columns(pl.col("order_ts_utc").dt.date().alias("day"))
        .select(["day", "revenue_pkr"])
    )
    spine = pl.DataFrame({"day": pl.date_range(dt.date(2025, 1, 1),
                                               dt.date(2025, 12, 31), "1d",
                                               eager=True)}).lazy()
    return (
        spine.join(daily, on="day", how="left")
        .with_columns(pl.col("revenue_pkr").fill_null(0))
        .sort("day")
        .with_columns(
            pl.col("revenue_pkr").rolling_sum(7).alias("rolling_7d_pkr"),
            pl.col("revenue_pkr").rolling_sum(28).alias("rolling_28d_pkr"),
        )
        .collect()
    )


SQL = """
WITH spine AS (
  SELECT CAST(d AS DATE) AS day
  FROM generate_series(DATE '2025-01-01', DATE '2025-12-31', INTERVAL 1 DAY) t(d)
), daily AS (
  SELECT CAST(order_ts_utc AT TIME ZONE 'UTC' AS DATE) AS day,
         SUM(qty * unit_price_pkr - discount_pkr) AS revenue_pkr
  FROM order_lines
  WHERE status = 'completed'
    AND order_ts_utc >= TIMESTAMPTZ '2025-01-01 00:00:00+00'
    AND order_ts_utc <  TIMESTAMPTZ '2026-01-01 00:00:00+00'
  GROUP BY 1
)
SELECT s.day,
       COALESCE(d.revenue_pkr, 0) AS revenue_pkr,
       CASE WHEN ROW_NUMBER() OVER (ORDER BY s.day) >= 7 THEN
         SUM(COALESCE(d.revenue_pkr, 0)) OVER
           (ORDER BY s.day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
       END AS rolling_7d_pkr,
       CASE WHEN ROW_NUMBER() OVER (ORDER BY s.day) >= 28 THEN
         SUM(COALESCE(d.revenue_pkr, 0)) OVER
           (ORDER BY s.day ROWS BETWEEN 27 PRECEDING AND CURRENT ROW)
       END AS rolling_28d_pkr
FROM spine s LEFT JOIN daily d USING (day) ORDER BY s.day
"""


def result():
    df, digest = run_lesson("04", polars_result(), SQL)
    return df, digest, {"days": df.height,
                        "zero_revenue_days": int((df["revenue_pkr"] == 0).sum()),
                        "first_full_28d_day": str(df.filter(
                            pl.col("rolling_28d_pkr").is_not_null())["day"][0])}


if __name__ == "__main__":
    df, digest, ev = result()
    print(df.head(10)); print("Polars == DuckDB, sha256:", digest); print(ev)
