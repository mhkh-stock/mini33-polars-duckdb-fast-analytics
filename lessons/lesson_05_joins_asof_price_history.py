"""Lesson 05 -- Joins: dimension join + asof join on price history.

Question: per category, how does the price actually charged compare
with the list price in force on the order date? A normal equality join
cannot answer this -- the list price is the last price_history row with
effective_from <= order date, per product. That is an asof join
(Polars join_asof, DuckDB ASOF JOIN). Guest-checkout lines (NULL
customer_id) are counted separately: an inner join to customers would
silently drop them, which is why revenue joins here never touch the
customer dimension.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import duck, run_lesson, scan_dim, scan_lines

TITLE = "Dimension join + asof join (price in force)"
QUESTION = "Charged vs list price variance by category, completed lines"
CONCEPT = "join (many-to-one); join_asof / ASOF JOIN; NULL-key join trap"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")


def polars_result() -> pl.DataFrame:
    lines = (
        scan_lines()
        .filter(pl.col("status") == "completed")
        .with_columns(pl.col("order_ts_utc").dt.date().alias("order_date"))
        .sort("order_date")
    )
    prices = (scan_dim("price_history")
              .with_columns(pl.col("product_id").cast(pl.Int16))
              .sort("effective_from"))
    return (
        lines.join_asof(prices, left_on="order_date", right_on="effective_from",
                        by="product_id", strategy="backward")
        .join(scan_dim("products").select(
                  [pl.col("product_id").cast(pl.Int16), "category"]),
              on="product_id", how="left")
        .group_by("category")
        .agg(
            pl.len().alias("lines"),
            NET.sum().alias("revenue_pkr"),
            (pl.col("qty").cast(pl.Int64) * pl.col("list_price_pkr")).sum().alias("list_value_pkr"),
            (pl.col("qty").cast(pl.Int64) * (pl.col("unit_price_pkr") - pl.col("list_price_pkr")))
            .sum().alias("price_variance_pkr"),
            pl.col("list_price_pkr").null_count().alias("unmatched_price_lines"),
        )
        .sort("category")
        .collect()
    )


SQL = """
SELECT p.category,
       COUNT(*) AS lines,
       SUM(l.qty * l.unit_price_pkr - l.discount_pkr) AS revenue_pkr,
       SUM(l.qty * h.list_price_pkr) AS list_value_pkr,
       SUM(l.qty * (l.unit_price_pkr - h.list_price_pkr)) AS price_variance_pkr,
       COUNT(*) - COUNT(h.list_price_pkr) AS unmatched_price_lines
FROM order_lines l
ASOF LEFT JOIN price_history h
  ON l.product_id = h.product_id
 AND CAST(l.order_ts_utc AT TIME ZONE 'UTC' AS DATE) >= h.effective_from
LEFT JOIN products p ON p.product_id = l.product_id
WHERE l.status = 'completed'
GROUP BY p.category ORDER BY p.category
"""


def result():
    df, digest = run_lesson("05", polars_result(), SQL)
    con = duck()
    guest = con.sql("SELECT COUNT(*) FROM order_lines "
                    "WHERE customer_id IS NULL").fetchall()[0][0]
    return df, digest, {"guest_checkout_lines_null_customer": int(guest),
                        "unmatched_price_lines_total": int(
                            df["unmatched_price_lines"].sum())}


if __name__ == "__main__":
    df, digest, ev = result()
    print(df); print("Polars == DuckDB, sha256:", digest); print(ev)
