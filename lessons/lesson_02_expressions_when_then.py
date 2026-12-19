"""Lesson 02 -- Expressions and when/then/otherwise (SAMPLE data).

Question: how much gross value sits in each order status, and how much
of it is recognised revenue? Cancelled/refunded/pending must contribute
exactly 0 -- the when/then expression is the revenue-recognition rule,
written once and reused, instead of filtering rows away and losing the
audit trail of what was excluded.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import run_lesson, scan_lines

TITLE = "Expressions + when/then revenue recognition"
QUESTION = "Gross, discount and recognised revenue by order status"
CONCEPT = "pl.when().then().otherwise(); expression reuse; horizontal logic"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")
RECOGNISED = pl.when(pl.col("status") == "completed").then(NET).otherwise(0)


def polars_result() -> pl.DataFrame:
    return (
        scan_lines()
        .group_by("status")
        .agg(
            pl.len().alias("lines"),
            (pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr")).sum().alias("gross_pkr"),
            pl.col("discount_pkr").sum().alias("discount_pkr"),
            RECOGNISED.sum().alias("recognised_pkr"),
            pl.when(pl.col("discount_pkr") > 0).then(1).otherwise(0)
            .sum().alias("discounted_lines"),
        )
        .with_columns(
            (pl.col("recognised_pkr") / pl.col("recognised_pkr").sum())
            .round(6).alias("share_of_recognised")
        )
        .sort("status")
        .collect()
    )


SQL = """
SELECT status,
       COUNT(*) AS lines,
       SUM(qty * unit_price_pkr) AS gross_pkr,
       SUM(discount_pkr) AS discount_pkr,
       SUM(CASE WHEN status = 'completed'
                THEN qty * unit_price_pkr - discount_pkr ELSE 0 END)
           AS recognised_pkr,
       SUM(CASE WHEN discount_pkr > 0 THEN 1 ELSE 0 END) AS discounted_lines,
       ROUND(SUM(CASE WHEN status = 'completed'
                      THEN qty * unit_price_pkr - discount_pkr ELSE 0 END)
             / SUM(SUM(CASE WHEN status = 'completed'
                            THEN qty * unit_price_pkr - discount_pkr
                            ELSE 0 END)) OVER (), 6) AS share_of_recognised
FROM order_lines GROUP BY status ORDER BY status
"""


def result():
    df, digest = run_lesson("02", polars_result(), SQL)
    return df, digest, {"non_completed_recognised_pkr": int(
        df.filter(pl.col("status") != "completed")["recognised_pkr"].sum())}


if __name__ == "__main__":
    df, digest, ev = result()
    print(df); print("Polars == DuckDB, sha256:", digest); print(ev)
