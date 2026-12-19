"""Lesson 06 -- Window functions with over() (SAMPLE data).

Question: top 3 products per category by 2025 recognised revenue, each
with its share of the category and the running cumulative share.
Polars expresses this as expressions with .over("category") -- no
separate window-syntax sublanguage. Determinism trap: ties are broken
by product_id in BOTH implementations (ROW_NUMBER / rank with an
explicit sort), otherwise 'top 3' is not a well-defined set.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import run_lesson, scan_dim, scan_lines

TITLE = "Window over(): top-3 products per category + share"
QUESTION = "Top 3 products per category (2025) with share & cumulative share"
CONCEPT = "rank/row_number over partition; sum().over(); cum_sum().over()"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")


def polars_result() -> pl.DataFrame:
    per_product = (
        scan_lines()
        .filter((pl.col("status") == "completed")
                & (pl.col("order_ts_utc") >= pl.datetime(2025, 1, 1, time_zone="UTC")))
        .join(scan_dim("products").select(["product_id", "category"]),
              on="product_id", how="left")
        .group_by(["category", "product_id"])
        .agg(NET.sum().alias("revenue_pkr"))
        .sort(["category", "revenue_pkr", "product_id"],
              descending=[False, True, False])
    )
    return (
        per_product.with_columns(
            pl.int_range(1, pl.len() + 1).over("category").alias("rank_in_category"),
            (pl.col("revenue_pkr") / pl.col("revenue_pkr").sum().over("category"))
            .round(6).alias("share_of_category"),
        )
        .filter(pl.col("rank_in_category") <= 3)
        .with_columns(
            pl.col("share_of_category").cum_sum().over("category")
            .round(6).alias("cumulative_share_top3")
        )
        .sort(["category", "rank_in_category"])
        .collect()
    )


SQL = """
WITH per_product AS (
  SELECT p.category, l.product_id,
         SUM(l.qty * l.unit_price_pkr - l.discount_pkr) AS revenue_pkr
  FROM order_lines l JOIN products p USING (product_id)
  WHERE l.status = 'completed'
    AND l.order_ts_utc >= TIMESTAMPTZ '2025-01-01 00:00:00+00'
  GROUP BY 1, 2
), ranked AS (
  SELECT category, product_id, revenue_pkr,
         ROW_NUMBER() OVER (PARTITION BY category
                            ORDER BY revenue_pkr DESC, product_id) AS rank_in_category,
         ROUND(revenue_pkr / SUM(revenue_pkr) OVER (PARTITION BY category), 6)
             AS share_of_category
  FROM per_product
)
SELECT category, product_id, revenue_pkr, rank_in_category, share_of_category,
       ROUND(SUM(share_of_category) OVER (PARTITION BY category
                                          ORDER BY rank_in_category), 6)
           AS cumulative_share_top3
FROM ranked WHERE rank_in_category <= 3
ORDER BY category, rank_in_category
"""


def result():
    df, digest = run_lesson("06", polars_result(), SQL)
    return df, digest, {"categories": int(df["category"].n_unique()),
                        "rows": df.height}


if __name__ == "__main__":
    df, digest, ev = result()
    print(df); print("Polars == DuckDB, sha256:", digest); print(ev)
