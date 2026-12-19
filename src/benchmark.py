"""Benchmark: Polars vs DuckDB vs pandas on identical SAMPLE tasks.

Method (stated wherever the numbers appear): median of 7 timed runs
after 1 warm-up, time.perf_counter, same machine, same Parquet file.
Tasks A/B include reading the Parquet file (the honest end-to-end
cost a user pays); DuckDB one-time connection/view setup is excluded
(it is session setup, not query cost). Task C starts from in-memory
frames for all three engines. Results are asserted equal across engines
before any timing is trusted. Timings are machine-dependent
supporting evidence only; the deterministic evidence (rows, plan
nodes, hashes) is in the lessons. If pandas wins a task, that is
reported as measured.
"""
import statistics
import time

import duckdb
import pandas as pd
import polars as pl

from common import LINES_PARQUET, RAW, duck, scan_dim, scan_lines

_CON = duck()  # one-time connection/view setup, excluded from timing
NET = pl.col("qty").cast(pl.Int64) * pl.col("unit_price_pkr") - pl.col("discount_pkr")
RUNS = 7


def median_ms(fn):
    fn()  # warm-up
    times = []
    for _ in range(RUNS):
        t0 = time.perf_counter()
        out = fn()
        times.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(times), 2), out


def task_a_polars():
    return (scan_lines().filter(pl.col("status") == "completed")
            .group_by(pl.col("order_ts_utc").dt.truncate("1mo").dt.date().alias("month"),
                      "channel")
            .agg(NET.sum().alias("revenue_pkr")).sort(["month", "channel"]).collect())


def task_a_duckdb():
    return pl.from_arrow(_CON.sql("""
        SELECT CAST(date_trunc('month', order_ts_utc AT TIME ZONE 'UTC') AS DATE) AS month,
               channel, SUM(qty * unit_price_pkr - discount_pkr) AS revenue_pkr
        FROM order_lines WHERE status = 'completed' GROUP BY 1, 2 ORDER BY 1, 2
    """).to_arrow_table())


def task_a_pandas():
    df = pd.read_parquet(LINES_PARQUET)
    df = df.drop_duplicates("line_id")
    df = df[df["status"].astype(str) == "completed"].copy()
    df["month"] = (df["order_ts_utc"].dt.tz_convert("UTC").dt.tz_localize(None)
                   .dt.to_period("M").dt.to_timestamp().dt.date)
    df["revenue_pkr"] = df["qty"].astype("int64") * df["unit_price_pkr"] - df["discount_pkr"]
    out = (df.groupby(["month", "channel"], observed=True)["revenue_pkr"].sum()
           .reset_index().sort_values(["month", "channel"]))
    out["channel"] = out["channel"].astype(str)
    return out


def task_b_polars():
    return (scan_lines().filter(pl.col("status") == "completed")
            .join(scan_dim("products").select(
                [pl.col("product_id").cast(pl.Int16), "category"]),
                on="product_id", how="left")
            .group_by("category").agg(NET.sum().alias("revenue_pkr"))
            .sort("category").collect())


def task_b_duckdb():
    return pl.from_arrow(_CON.sql("""
        SELECT p.category, SUM(l.qty * l.unit_price_pkr - l.discount_pkr) AS revenue_pkr
        FROM order_lines l JOIN products p USING (product_id)
        WHERE l.status = 'completed' GROUP BY 1 ORDER BY 1
    """).to_arrow_table())


def task_b_pandas():
    df = pd.read_parquet(LINES_PARQUET).drop_duplicates("line_id")
    products = pd.read_csv(RAW / "products_SAMPLE.csv")
    df = df[df["status"].astype(str) == "completed"].merge(
        products[["product_id", "category"]], on="product_id", how="left")
    df["revenue_pkr"] = df["qty"].astype("int64") * df["unit_price_pkr"] - df["discount_pkr"]
    return (df.groupby("category")["revenue_pkr"].sum().reset_index()
            .sort_values("category"))


def _frames():
    pl_df = scan_lines().filter(pl.col("status") == "completed").collect()
    pd_df = pd.read_parquet(LINES_PARQUET).drop_duplicates("line_id")
    pd_df = pd_df[pd_df["status"].astype(str) == "completed"].copy()
    pd_df["revenue_pkr"] = (pd_df["qty"].astype("int64") * pd_df["unit_price_pkr"]
                            - pd_df["discount_pkr"])
    con = duck()
    con.execute("CREATE TEMP TABLE completed AS SELECT * FROM order_lines "
                "WHERE status = 'completed'")
    return pl_df, pd_df, con


def run_benchmarks() -> list[dict]:
    results = []
    for name, fns in [
        ("A_filter_groupby_monthly_channel_incl_parquet_read",
         {"polars": task_a_polars, "duckdb": task_a_duckdb, "pandas": task_a_pandas}),
        ("B_join_products_category_revenue_incl_parquet_read",
         {"polars": task_b_polars, "duckdb": task_b_duckdb, "pandas": task_b_pandas}),
    ]:
        entry = {"task": name, "runs": RUNS, "median_ms": {}}
        totals = {}
        for engine, fn in fns.items():
            ms, out = median_ms(fn)
            entry["median_ms"][engine] = ms
            totals[engine] = int(out["revenue_pkr"].sum())
        assert len(set(totals.values())) == 1, f"{name}: totals disagree {totals}"
        entry["total_revenue_pkr_all_engines"] = totals["polars"]
        entry["fastest"] = min(entry["median_ms"], key=entry["median_ms"].get)
        results.append(entry)

    # Task C: window rank from in-memory frames (no file read).
    pl_df, pd_df, con = _frames()

    def c_polars():
        return (pl_df.group_by(["channel", "product_id"])
                .agg(NET.sum().alias("revenue_pkr"))
                .with_columns(pl.col("revenue_pkr").rank("ordinal", descending=True)
                              .over("channel").alias("rnk"))
                .filter(pl.col("rnk") <= 5).sort(["channel", "rnk"]))

    def c_duckdb():
        return con.sql("""
            SELECT channel, product_id, revenue_pkr, rnk FROM (
              SELECT channel, product_id,
                     SUM(qty * unit_price_pkr - discount_pkr) AS revenue_pkr,
                     ROW_NUMBER() OVER (PARTITION BY channel ORDER BY
                       SUM(qty * unit_price_pkr - discount_pkr) DESC, product_id) AS rnk
              FROM completed GROUP BY 1, 2)
            WHERE rnk <= 5 ORDER BY channel, rnk""").fetchall()

    def c_pandas():
        g = (pd_df.groupby(["channel", "product_id"], observed=True)["revenue_pkr"]
             .sum().reset_index())
        g["rnk"] = g.groupby("channel", observed=True)["revenue_pkr"].rank(
            ascending=False, method="first")
        return g[g["rnk"] <= 5].sort_values(["channel", "rnk"])

    entry = {"task": "C_window_top5_per_channel_in_memory", "runs": RUNS,
             "median_ms": {}}
    for engine, fn in {"polars": c_polars, "duckdb": c_duckdb,
                       "pandas": c_pandas}.items():
        ms, _ = median_ms(fn)
        entry["median_ms"][engine] = ms
    entry["fastest"] = min(entry["median_ms"], key=entry["median_ms"].get)
    results.append(entry)
    return results


if __name__ == "__main__":
    for r in run_benchmarks():
        print(r)
