"""Shared helpers for Mini #33 -- Polars + DuckDB Fast Analytics Pack.

SAMPLE data only: Kestrel & Pine Outfitters is fictional.
"""
import hashlib
from pathlib import Path

import duckdb
import polars as pl

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "outputs"
LINES_PARQUET = RAW / "order_lines_SAMPLE.parquet"

# Canonical recognised-revenue rule used by every lesson:
# status='completed' only; net_pkr = qty*unit_price_pkr - discount_pkr
# (integer PKR, so Polars/DuckDB/pandas results compare exactly).
# Cancelled / refunded / pending lines never count as revenue.
# Exact duplicate lines (same line_id, planted) are deduped first.


def scan_lines() -> pl.LazyFrame:
    """Lazy scan of the SAMPLE order lines, deduped on line_id."""
    return pl.scan_parquet(LINES_PARQUET).unique(subset=["line_id"], keep="first")


def scan_dim(name: str) -> pl.LazyFrame:
    return pl.scan_csv(RAW / f"{name}_SAMPLE.csv", try_parse_dates=True)


def duck() -> duckdb.DuckDBPyConnection:
    """DuckDB connection with views over the same SAMPLE files.

    `order_lines` is the deduped view (exact duplicates removed);
    `order_lines_raw` keeps every row so lessons can show the trap.
    """
    con = duckdb.connect()
    con.execute(
        f"CREATE VIEW order_lines_raw AS SELECT * FROM read_parquet('{LINES_PARQUET}')"
    )
    con.execute(
        "CREATE VIEW order_lines AS SELECT * EXCLUDE (rn) FROM ("
        "  SELECT *, ROW_NUMBER() OVER (PARTITION BY line_id) AS rn"
        "  FROM order_lines_raw) WHERE rn = 1"
    )
    for name in ("products", "customers", "stores", "price_history"):
        con.execute(
            f"CREATE VIEW {name} AS SELECT * FROM "
            f"read_csv_auto('{RAW / (name + '_SAMPLE.csv')}')"
        )
    return con


def canonical_hash(df: pl.DataFrame) -> str:
    """SHA-256 over an unambiguous encoding of the ordered rows.

    Values are length-prefixed and NULL has its own marker, so
    'a|b' vs ('a','b') style collisions cannot occur. Floats are
    rounded to 6dp before encoding (lessons avoid floats where an
    exact integer answer exists; shares/averages state the rounding).
    """
    h = hashlib.sha256()
    h.update(("|".join(df.columns) + "\n").encode())
    for row in df.iter_rows():
        for v in row:
            if v is None:
                h.update(b"N;")
            elif isinstance(v, float):
                s = f"{round(v, 6):.6f}"
                h.update(f"F{len(s)}:{s};".encode())
            else:
                s = str(v)
                h.update(f"V{len(s)}:{s};".encode())
        h.update(b"\n")
    return h.hexdigest()


def assert_equivalent(name: str, polars_df: pl.DataFrame, duck_df: pl.DataFrame) -> str:
    """Sort both frames identically, compare hashes, return the hash."""
    cols = polars_df.columns
    assert cols == duck_df.columns, f"{name}: columns {cols} != {duck_df.columns}"
    p = polars_df.sort(cols)
    d = duck_df.sort(cols)
    hp, hd = canonical_hash(p), canonical_hash(d)
    assert hp == hd, f"{name}: Polars hash {hp} != DuckDB hash {hd}"
    return hp


def run_lesson(name: str, polars_df: pl.DataFrame, sql: str) -> tuple[pl.DataFrame, str]:
    con = duck()
    duck_df = pl.from_arrow(con.sql(sql).to_arrow_table())
    digest = assert_equivalent(name, polars_df, duck_df)
    return polars_df.sort(polars_df.columns), digest
