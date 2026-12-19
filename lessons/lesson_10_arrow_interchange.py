"""Lesson 10 -- Arrow interchange Polars <-> DuckDB (SAMPLE data).

Question: top 10 customers by recognised revenue, with segment.
Workflow shown both directions: (A) Polars lazy aggregation ->
Arrow table -> DuckDB SQL joins/ranks it; (B) DuckDB SQL result ->
Arrow -> Polars frame. The two directions must agree exactly.
Honest note: this proves type/value fidelity of the interchange, not
zero-copy internals -- whether a given conversion copies depends on
the dtypes involved (categoricals and nulls can force work), so no
zero-copy claim is made. Guest lines (NULL customer) are excluded
from a customer ranking explicitly, and counted.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import assert_equivalent, duck, scan_dim, scan_lines

TITLE = "Arrow interchange: Polars -> DuckDB -> Polars"
QUESTION = "Top 10 customers by recognised revenue, with segment"
CONCEPT = "to_arrow()/from_arrow(); DuckDB over a Polars frame; fidelity proof"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")


def direction_a() -> pl.DataFrame:
    """Polars aggregates, DuckDB finishes (join + rank) over Arrow."""
    per_customer = (
        scan_lines()
        .filter((pl.col("status") == "completed")
                & pl.col("customer_id").is_not_null())
        .group_by("customer_id")
        .agg(pl.len().alias("lines"), NET.sum().alias("revenue_pkr"))
        .collect()
    )
    con = duck()
    arrow_tbl = per_customer.to_arrow()          # Polars -> Arrow
    con.register("per_customer", arrow_tbl)      # DuckDB reads Arrow
    return pl.from_arrow(con.sql("""
        SELECT pc.customer_id, c.segment, pc.lines, pc.revenue_pkr
        FROM per_customer pc JOIN customers c USING (customer_id)
        ORDER BY pc.revenue_pkr DESC, pc.customer_id LIMIT 10
    """).to_arrow_table())                        # DuckDB -> Arrow -> Polars


def direction_b() -> pl.DataFrame:
    """Pure DuckDB SQL over Parquet, result back into Polars via Arrow."""
    con = duck()
    return pl.from_arrow(con.sql("""
        SELECT l.customer_id, c.segment, COUNT(*) AS lines,
               SUM(l.qty * l.unit_price_pkr - l.discount_pkr) AS revenue_pkr
        FROM order_lines l JOIN customers c USING (customer_id)
        WHERE l.status = 'completed' AND l.customer_id IS NOT NULL
        GROUP BY 1, 2 ORDER BY revenue_pkr DESC, l.customer_id LIMIT 10
    """).to_arrow_table())


def result():
    a, b = direction_a(), direction_b()
    digest = assert_equivalent("10", a, b)
    df = a.sort("revenue_pkr", descending=True)
    guest = (scan_lines().filter((pl.col("status") == "completed")
                                 & pl.col("customer_id").is_null())
             .select(pl.len()).collect().item())
    return df, digest, {"guest_completed_lines_excluded": int(guest),
                        "top_customer_revenue_pkr": int(df["revenue_pkr"][0])}


if __name__ == "__main__":
    df, digest, ev = result()
    print(df); print("Direction A == B, sha256:", digest); print(ev)
