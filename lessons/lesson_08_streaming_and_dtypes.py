"""Lesson 08 -- Streaming collect + memory-efficient dtypes (SAMPLE).

Question: revenue by channel x status, computed three ways: in-memory
collect, streaming collect, and DuckDB SQL. Honest scope note: at
280k rows everything fits in RAM, so streaming is NOT needed here and
this lesson does not claim a speedup for it -- it proves the streaming
engine returns the identical result and shows the dtype memory lever
(Categorical + narrow ints vs Utf8 + Int64) that matters before
streaming does. Polars 2.2.0 API: collect(engine="streaming"); the
old collect(streaming=True) argument was removed in 2.0.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import LINES_PARQUET, canonical_hash, run_lesson, scan_lines

TITLE = "Streaming collect + categorical/narrow dtypes"
QUESTION = "Revenue by channel x status: in-memory vs streaming vs DuckDB"
CONCEPT = "collect(engine='streaming'); Categorical; estimated_size()"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")


def lazy_query() -> pl.LazyFrame:
    return (scan_lines().group_by(["channel", "status"])
            .agg(pl.len().alias("lines"), NET.sum().alias("net_pkr"))
            .sort(["channel", "status"]))


SQL = """
SELECT channel, status, COUNT(*) AS lines,
       SUM(qty * unit_price_pkr - discount_pkr) AS net_pkr
FROM order_lines GROUP BY 1, 2 ORDER BY 1, 2
"""


def result():
    in_memory = lazy_query().collect()
    streaming = lazy_query().collect(engine="streaming")
    assert canonical_hash(in_memory) == canonical_hash(streaming), \
        "streaming result differs from in-memory"
    df, digest = run_lesson("08", in_memory, SQL)
    raw = pl.read_parquet(LINES_PARQUET)
    bloated = raw.with_columns(
        pl.col("channel").cast(pl.Utf8), pl.col("status").cast(pl.Utf8),
        pl.col("promo_code").cast(pl.Utf8), pl.col("payment_method").cast(pl.Utf8),
        pl.col("line_id").cast(pl.Int64), pl.col("order_id").cast(pl.Int64),
        pl.col("customer_id").cast(pl.Int64), pl.col("product_id").cast(pl.Int64),
    )
    ev = {
        "streaming_identical_to_in_memory": True,
        "frame_bytes_as_stored": raw.estimated_size(),
        "frame_bytes_utf8_int64": bloated.estimated_size(),
        "rows": raw.height,
    }
    ev["dtype_memory_ratio_x"] = round(
        ev["frame_bytes_utf8_int64"] / ev["frame_bytes_as_stored"], 2)
    return df, digest, ev


if __name__ == "__main__":
    df, digest, ev = result()
    print(df); print("Polars == DuckDB, sha256:", digest); print(ev)
