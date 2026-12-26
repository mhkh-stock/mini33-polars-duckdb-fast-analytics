"""Independent checks for Mini #33 -- Polars + DuckDB pack (SAMPLE).

Headline numbers are recomputed from the Parquet file with PyArrow
column reads + plain Python loops (no Polars/DuckDB aggregation), then
every lesson is re-run and its Polars==DuckDB hash compared with
outputs/summary.json and its CSV. Variant inputs (empty slice,
NULL-heavy slice, boundary dates) and file/README consistency are
asserted too. Benchmark medians are machine-dependent: checked only
for presence/positivity, never equality.

Run: python3 src/checks.py   (exit 0 = all checks pass)
"""
import csv
import datetime as dt
import hashlib
import importlib.util
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polars as pl
import pyarrow.parquet as pq

from common import LINES_PARQUET, OUT, ROOT, scan_lines

PASSED, FAILED = 0, []


def check(name, ok, detail=""):
    global PASSED
    if ok:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILED.append(name)
        print(f"FAIL {name} {detail}")


def main() -> int:
    summary = json.loads((OUT / "summary.json").read_text())
    h = summary["headline"]

    # --- independent recomputation, plain Python over Arrow columns ---
    table = pq.read_table(LINES_PARQUET)
    cols = {name: table.column(name).to_pylist() for name in table.column_names}
    raw_n = table.num_rows
    seen, rows = set(), []
    for i in range(raw_n):
        if cols["line_id"][i] in seen:
            continue
        seen.add(cols["line_id"][i])
        rows.append(i)
    status_counts = Counter(cols["status"][i] for i in rows)
    revenue = sum(cols["qty"][i] * cols["unit_price_pkr"][i]
                  - cols["discount_pkr"][i]
                  for i in rows if cols["status"][i] == "completed")
    orders = len({cols["order_id"][i] for i in rows})
    guest = sum(1 for i in rows if cols["customer_id"][i] is None)
    null_promo = sum(1 for i in rows if cols["promo_code"][i] is None)
    null_pay = sum(1 for i in rows if cols["payment_method"][i] is None)
    shifted = sum(1 for i in rows
                  if cols["order_ts_utc"][i].date()
                  != (cols["order_ts_utc"][i] + dt.timedelta(hours=5)).date())
    promo_rev = defaultdict(int)
    for i in rows:
        if cols["status"][i] == "completed":
            code = (cols["promo_code"][i] or "").strip().upper() or "NO_PROMO"
            promo_rev[code] += (cols["qty"][i] * cols["unit_price_pkr"][i]
                                - cols["discount_pkr"][i])

    check("raw rows match summary", raw_n == h["raw_lines_incl_duplicates"])
    check("unique lines match", len(rows) == h["unique_lines"])
    check("duplicates planted match",
          raw_n - len(rows) == h["duplicate_lines_planted"] > 0)
    check("distinct orders match", orders == h["distinct_orders"])
    check("status counts match", dict(status_counts) == h["lines_by_status"])
    check("recognised revenue recomputed in plain Python",
          revenue == h["recognised_revenue_pkr"], f"{revenue}")
    check("guest/null-promo/null-payment counts match",
          (guest, null_promo, null_pay) == (h["guest_lines_null_customer"],
                                            h["null_promo_lines"],
                                            h["null_payment_lines"]))
    check("UTC vs PKT date-shifted lines match lesson 09 evidence",
          shifted == summary["lessons"]["lesson_09_string_date_timezone"]
          ["evidence"]["lines_where_utc_date_ne_pkt_date"], f"{shifted}")
    check("parquet under 3MB", LINES_PARQUET.stat().st_size < 3_000_000
          and LINES_PARQUET.stat().st_size == h["parquet_bytes"])

    # --- every lesson re-run: hash + rows + CSV agree with summary ---
    for path in sorted((ROOT / "lessons").glob("lesson_*.py")):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        df, digest, _ = mod.result()  # asserts Polars == DuckDB inside
        entry = summary["lessons"][path.stem]
        check(f"{path.stem} hash+rows match summary",
              digest == entry["sha256"] and df.height == entry["rows"])
        with open(OUT / f"{path.stem}.csv") as fh:
            csv_rows = list(csv.reader(fh))
        check(f"{path.stem} CSV rows match", len(csv_rows) - 1 == df.height)

    # lesson 09 promo revenue vs plain-Python recomputation
    l09 = {r["promo"]: int(r["revenue_pkr"]) for r in
           csv.DictReader(open(OUT / "lesson_09_string_date_timezone.csv"))}
    check("lesson 09 promo revenue matches plain Python",
          l09 == dict(promo_rev), f"{l09} vs {dict(promo_rev)}")
    # lesson 03 monthly total == headline revenue
    l03_total = sum(int(r["revenue_pkr"]) for r in
                    csv.DictReader(open(OUT / "lesson_03_group_by_monthly_channel.csv")))
    check("lesson 03 total == headline revenue", l03_total == revenue)

    # --- variant inputs ------------------------------------------------
    empty = (scan_lines()
             .filter(pl.col("order_ts_utc")
                     >= pl.datetime(2027, 1, 1, time_zone="UTC"))
             .select(pl.len()).collect().item())
    check("empty slice (2027) returns 0, no crash", empty == 0)
    null_heavy = (scan_lines().filter(pl.col("promo_code").is_null())
                  .select(pl.len()).collect().item())
    check("NULL-heavy slice count matches", null_heavy == null_promo)
    first_day = (scan_lines()
                 .filter((pl.col("order_ts_utc")
                          >= pl.datetime(2023, 1, 1, time_zone="UTC"))
                         & (pl.col("order_ts_utc")
                            < pl.datetime(2023, 1, 2, time_zone="UTC")))
                 .select(pl.len()).collect().item())
    expected_first = sum(1 for i in rows
                         if cols["order_ts_utc"][i].date() == dt.date(2023, 1, 1))
    check("boundary first day half-open count matches",
          first_day == expected_first and first_day > 0)
    last_day = (scan_lines()
                .filter((pl.col("order_ts_utc")
                         >= pl.datetime(2025, 12, 31, time_zone="UTC"))
                        & (pl.col("order_ts_utc")
                           < pl.datetime(2026, 1, 1, time_zone="UTC")))
                .select(pl.len()).collect().item())
    expected_last = sum(1 for i in rows
                        if cols["order_ts_utc"][i].date() == dt.date(2025, 12, 31))
    check("boundary last day half-open count matches",
          last_day == expected_last and last_day > 0)
    # Int64-overflow regression: completed revenue exceeds Int32 range
    check("revenue exceeds Int32 (overflow regression guard)",
          revenue > 2**31 - 1)

    # --- files, license, README consistency ----------------------------
    for name in ["chart_monthly_revenue.png", "chart_benchmark_median_ms.png",
                 "chart_lines_by_status.png", "polars_duckdb_guide.md",
                 "polars_duckdb_guide.pdf", "summary.json"]:
        p = OUT / name
        check(f"outputs/{name} exists and non-empty",
              p.exists() and p.stat().st_size > 0)
    lic = (ROOT / "LICENSE").read_bytes()
    check("LICENSE is 270 bytes", len(lic) == 270)
    canonical = ROOT.parent.parent.parent.parent / "LICENSE-all-rights-reserved.txt"
    if canonical.exists():
        check("LICENSE byte-identical to canonical",
              lic == canonical.read_bytes())
    readme = (ROOT / "README.md").read_text()
    for token in [f"{h['unique_lines']:,}", f"{h['recognised_revenue_pkr']:,}",
                  f"{h['duplicate_lines_planted']:,}", "SAMPLE",
                  "machine-dependent"]:
        check(f"README contains {token!r}", token in readme)
    # Benchmark medians are machine-dependent: a rebuild regenerates
    # summary.json and the guide with THIS machine's medians, while the
    # README table is the shipped run's snapshot. Pin medians against
    # the regenerated guide, never against the README, or the
    # documented rebuild fails checks on every other machine.
    guide = (OUT / "polars_duckdb_guide.md").read_text()
    for b in summary["benchmarks"]:
        for engine, ms in b["median_ms"].items():
            check(f"benchmark {b['task'][:1]} {engine} median in guide",
                  str(ms) in guide)
            check(f"benchmark {b['task'][:1]} {engine} median positive", ms > 0)
    req = (ROOT / "requirements.txt").read_text()
    check("requirements pin polars/duckdb versions used",
          f"polars=={summary['versions']['polars']}" in req
          and f"duckdb=={summary['versions']['duckdb']}" in req)
    check("no PACKAGE-NOTE (mini)", not (ROOT / "PACKAGE-NOTE.md").exists())
    print(f"\n{PASSED} passed, {len(FAILED)} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
