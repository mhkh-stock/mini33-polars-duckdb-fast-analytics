"""Lesson 09 -- String normalisation + timezone-aware dates (SAMPLE).

Two planted traps: (1) promo codes arrive messy (' winter10 ',
'Winter10', NULL) -- grouping raw values fragments one campaign into
three; normalise with strip + upper and label NULL as NO_PROMO instead
of dropping it. (2) Timestamps are stored in UTC; the business day is
Asia/Karachi (UTC+5). Lines near midnight PKT belong to a different
calendar date in each zone -- counted explicitly as evidence.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import polars as pl
from common import duck, run_lesson, scan_lines

TITLE = "String normalisation + UTC->Asia/Karachi dates"
QUESTION = "Recognised revenue & discount by normalised promo code"
CONCEPT = "str.strip_chars/upper; fill_null label; dt.convert_time_zone"

# Int64 cast is load-bearing: Polars sum() of Int32 stays Int32 and
# overflows at this scale (DuckDB SUM widens) -- see DOCUMENTATION.md.
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")
PROMO = (pl.col("promo_code").cast(pl.Utf8).str.strip_chars().str.to_uppercase()
         .fill_null("NO_PROMO"))


def polars_result() -> pl.DataFrame:
    return (
        scan_lines()
        .filter(pl.col("status") == "completed")
        .group_by(PROMO.alias("promo"))
        .agg(pl.len().alias("lines"), NET.sum().alias("revenue_pkr"),
             pl.col("discount_pkr").sum().alias("discount_pkr"))
        .sort("promo")
        .collect()
    )


SQL = """
SELECT COALESCE(NULLIF(TRIM(UPPER(promo_code)), ''), 'NO_PROMO') AS promo,
       COUNT(*) AS lines,
       SUM(qty * unit_price_pkr - discount_pkr) AS revenue_pkr,
       SUM(discount_pkr) AS discount_pkr
FROM order_lines WHERE status = 'completed'
GROUP BY 1 ORDER BY 1
"""


def result():
    df, digest = run_lesson("09", polars_result(), SQL)
    shifted = (
        scan_lines()
        .select(
            (pl.col("order_ts_utc").dt.date()
             != pl.col("order_ts_utc").dt.convert_time_zone("Asia/Karachi").dt.date())
            .sum().alias("shifted"),
            pl.col("promo_code").null_count().alias("null_promo"),
            pl.col("promo_code").cast(pl.Utf8).n_unique().alias("raw_promo_variants"),
        ).collect()
    )
    con = duck()
    shifted_duck = con.sql(
        "SELECT COUNT(*) FROM order_lines WHERE "
        "CAST(order_ts_utc AT TIME ZONE 'UTC' AS DATE) <> "
        "CAST(order_ts_utc AT TIME ZONE 'Asia/Karachi' AS DATE)").fetchall()[0][0]
    assert int(shifted["shifted"][0]) == int(shifted_duck)
    return df, digest, {
        "lines_where_utc_date_ne_pkt_date": int(shifted["shifted"][0]),
        "null_promo_lines": int(shifted["null_promo"][0]),
        "raw_promo_spellings_incl_null_as_value": int(shifted["raw_promo_variants"][0]),
        "normalised_promo_groups": df.height,
    }


if __name__ == "__main__":
    df, digest, ev = result()
    print(df); print("Polars == DuckDB, sha256:", digest); print(ev)
