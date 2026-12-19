# Mini #33 — Documentation

SAMPLE data only (fictional Kestrel & Pine Outfitters, seed 33).
Built 19 Dec 2026. Local build; publishing is a separate step.

## Layout

- `lessons/lesson_01..10_*.py` — runnable lessons; each exposes
  `result()` returning (DataFrame, sha256, evidence) and asserts
  Polars == DuckDB internally via `src/common.py`.
- `src/generate_data.py` — deterministic SAMPLE generator (seed 33).
- `src/common.py` — paths, deduped lazy scan, DuckDB views,
  canonical result hash (length-prefixed values, explicit NULL
  marker, floats rounded to 6dp before encoding).
- `src/benchmark.py` — Polars vs DuckDB vs pandas, median of 7
  after 1 warm-up; totals asserted equal before timing.
- `src/build.py` — regenerate everything (data, lesson CSVs,
  charts, guide MD/PDF, `outputs/summary.json`).
- `src/checks.py` — independent verification: headline numbers
  recomputed with PyArrow column reads + plain Python loops (no
  Polars/DuckDB aggregation), every lesson re-run and hash/CSV
  compared with summary.json, variant inputs (empty 2027 slice,
  NULL-heavy slice, first/last-day half-open boundaries), LICENSE
  byte-identity, README↔summary number consistency. Benchmark
  medians checked for presence/positivity only (machine-dependent).

## Data model

`data/raw/order_lines_SAMPLE.parquet` (280,840 rows incl. 840
planted exact duplicates; 280,000 unique lines, 154,080 orders,
2023-01-01–2025-12-31 UTC) + dimension CSVs: products (800),
customers (20,000), stores (12), price_history (per-product list
price changes for the asof lesson). Recognised revenue =
`status='completed'` only, `qty*unit_price_pkr - discount_pkr`,
integer PKR throughout so cross-engine equality is exact.
Duplicates are deduped on `line_id` in every lesson (Polars
`.unique()`, DuckDB `ROW_NUMBER()` view in `common.duck()`).

Parquet writing: PyArrow writer with zstd, dictionary encoding for
low-cardinality strings and `DELTA_BINARY_PACKED` for integer/
timestamp columns, 40k row groups — 2,849,130 bytes. Polars
2.2.0 `write_parquet` does not expose per-column encodings, hence
PyArrow for the write; both engines read the file natively.

## Bugs found and fixed during the build (deep review)

1. **Int32 sum overflow (the big one).** Polars `sum()` of an
   Int32 expression stays Int32; recognised revenue
   (PKR 16,270,112,720) overflowed to negative values while
   DuckDB `SUM` widened — caught immediately by the hash
   equivalence assertion in lessons 02/04/08/09. Fix: cast
   `qty` to Int64 in every net-revenue expression; regression
   guard in checks.py asserts revenue > Int32 max.
2. **Asof join key dtype mismatch.** `join_asof(by="product_id")`
   requires identical dtypes (Int16 in Parquet vs Int64 from CSV);
   regular joins upcast, asof does not. Fix: explicit cast.
3. **Rolling-window semantics.** Polars `rolling_sum` returns NULL
   until the window is full; SQL `ROWS BETWEEN` sums partial
   windows at the series start. Fix: explicit `CASE` on
   `ROW_NUMBER()` in SQL; semantics documented in the lesson.
4. **DuckDB 2.0.1 relation API.** `fetchone()` no longer exists on
   relations; use `fetchall()[0][0]`. `con.sql(...).to_arrow_table()`
   is the Arrow exit; `con.execute(...)` relations differ.
5. **Polars 2.2.0 API.** `collect(streaming=True)` was removed in
   2.0 (raises `ArgumentRemovedError`); use
   `collect(engine="streaming")`. `pl.date(...)`/`pl.datetime(...)`
   are expressions, not Python dates. `dt.cast_time_unit` accepts
   only ns/us/ms.
6. **Benchmark fairness.** Timing DuckDB connection + view setup
   (incl. `read_csv_auto` sniffing) inside every run inflated
   DuckDB ~4x. Fix: one-time setup excluded and disclosed;
   Parquet read still included in tasks A/B.

## Honest limits

- Benchmark medians vary run to run on the same machine (Polars
  and DuckDB swap the lead on tasks A/B within noise); README
  reports the summary.json run and says so. Re-running
  `src/build.py` rewrites medians — update README numbers from
  the new summary.json (checks.py fails until they match).
- 280k rows is in-memory scale; nothing here proves behaviour at
  100M+ rows, and streaming is shown for correctness only.
- `estimated_size()` is Polars' own estimate, used for the dtype
  comparison ratio, not an RSS measurement.
