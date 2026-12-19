"""Lesson 07 -- Pivot / unpivot (SAMPLE data).

Question: category x quarter recognised revenue for 2025, wide form
for a report. Pivot is a presentation reshape, not an analysis step:
the proof here is a round trip -- unpivot the wide frame and check it
reproduces the long aggregation exactly, and check the wide frame
against DuckDB conditional-sum SQL cell for cell.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import canonical_hash, run_lesson, scan_dim, scan_lines

TITLE = "Pivot category x quarter + unpivot round trip"
QUESTION = "2025 recognised revenue, category rows x quarter columns"
CONCEPT = "pivot(on=, index=, values=); unpivot; round-trip hash proof"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")


def long_form() -> pl.DataFrame:
    return (
        scan_lines()
        .filter((pl.col("status") == "completed")
                & (pl.col("order_ts_utc") >= pl.datetime(2025, 1, 1, time_zone="UTC"))
                & (pl.col("order_ts_utc") < pl.datetime(2026, 1, 1, time_zone="UTC")))
        .join(scan_dim("products").select(["product_id", "category"]),
              on="product_id", how="left")
        .group_by("category",
                  pl.format("Q{}", pl.col("order_ts_utc").dt.quarter()).alias("quarter"))
        .agg(NET.sum().alias("revenue_pkr"))
        .sort(["category", "quarter"])
        .collect()
    )


def polars_result() -> pl.DataFrame:
    return (long_form()
            .pivot(on="quarter", index="category", values="revenue_pkr",
                   aggregate_function="sum", sort_columns=True)
            .sort("category"))


SQL = """
SELECT p.category,
  SUM(CASE WHEN EXTRACT(QUARTER FROM l.order_ts_utc AT TIME ZONE 'UTC') = 1
           THEN l.qty * l.unit_price_pkr - l.discount_pkr ELSE 0 END) AS "Q1",
  SUM(CASE WHEN EXTRACT(QUARTER FROM l.order_ts_utc AT TIME ZONE 'UTC') = 2
           THEN l.qty * l.unit_price_pkr - l.discount_pkr ELSE 0 END) AS "Q2",
  SUM(CASE WHEN EXTRACT(QUARTER FROM l.order_ts_utc AT TIME ZONE 'UTC') = 3
           THEN l.qty * l.unit_price_pkr - l.discount_pkr ELSE 0 END) AS "Q3",
  SUM(CASE WHEN EXTRACT(QUARTER FROM l.order_ts_utc AT TIME ZONE 'UTC') = 4
           THEN l.qty * l.unit_price_pkr - l.discount_pkr ELSE 0 END) AS "Q4"
FROM order_lines l JOIN products p USING (product_id)
WHERE l.status = 'completed'
  AND l.order_ts_utc >= TIMESTAMPTZ '2025-01-01 00:00:00+00'
  AND l.order_ts_utc <  TIMESTAMPTZ '2026-01-01 00:00:00+00'
GROUP BY p.category ORDER BY p.category
"""


def result():
    wide = polars_result()
    df, digest = run_lesson("07", wide, SQL)
    back = (wide.unpivot(index="category", variable_name="quarter",
                         value_name="revenue_pkr")
            .sort(["category", "quarter"]))
    long = long_form()
    round_trip = canonical_hash(back) == canonical_hash(long)
    assert round_trip, "unpivot(pivot(long)) != long"
    return df, digest, {"unpivot_round_trip_identical": round_trip,
                        "wide_total_pkr": int(wide.select(
                            pl.sum_horizontal(pl.all().exclude("category"))).sum().item())}


if __name__ == "__main__":
    df, digest, ev = result()
    print(df); print("Polars == DuckDB, sha256:", digest); print(ev)
