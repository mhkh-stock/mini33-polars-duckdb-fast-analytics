# Mini #33 guide -- Polars + DuckDB fast analytics

SAMPLE data only (fictional Kestrel & Pine Outfitters, seed 33). 280,000 unique order lines (280,840 rows in the Parquet file including 840 planted exact duplicates), 154,080 orders, Jan 2023 - Dec 2025 (UTC). Recognised revenue (completed lines only): PKR 16,270,112,720.

## The evidence standard

Every lesson computes the same answer twice -- Polars lazy expressions and DuckDB SQL over the same Parquet/CSV files -- and asserts an identical SHA-256 over the ordered result rows. Money is integer PKR end to end, so equality is exact, not approximate; the only rounded values are shares/averages, rounded identically (6dp / 2dp) on both sides. Benchmark medians are supporting evidence only and machine-dependent wherever they appear.

## The 10 lessons

| # | Lesson | Rows | Polars == DuckDB sha256 (first 12) |
|---|---|---|---|
| 01 | Lazy scan + predicate/projection pushdown (`lessons/lesson_01_lazy_scan_pushdown.py`) | 30 | `f768c6c5fc9d` |
| 02 | Expressions + when/then revenue recognition (`lessons/lesson_02_expressions_when_then.py`) | 4 | `b41727f8e933` |
| 03 | group_by: monthly revenue by channel (`lessons/lesson_03_group_by_monthly_channel.py`) | 108 | `80d7ebc837cc` |
| 04 | group_by_dynamic + 7d/28d rolling revenue (`lessons/lesson_04_dynamic_rolling_windows.py`) | 365 | `798456215f5a` |
| 05 | Dimension join + asof join (price in force) (`lessons/lesson_05_joins_asof_price_history.py`) | 8 | `e942f23a77ac` |
| 06 | Window over(): top-3 products per category + share (`lessons/lesson_06_window_over_rank_share.py`) | 24 | `481a5a38f8e2` |
| 07 | Pivot category x quarter + unpivot round trip (`lessons/lesson_07_pivot_unpivot.py`) | 8 | `d48f67db9161` |
| 08 | Streaming collect + categorical/narrow dtypes (`lessons/lesson_08_streaming_and_dtypes.py`) | 12 | `8b2eb346ab3b` |
| 09 | String normalisation + UTC->Asia/Karachi dates (`lessons/lesson_09_string_date_timezone.py`) | 5 | `cae8859556b6` |
| 10 | Arrow interchange: Polars -> DuckDB -> Polars (`lessons/lesson_10_arrow_interchange.py`) | 10 | `c3dd75c04c7b` |

## Benchmark (median of 7, machine-dependent)

| Task | Polars ms | DuckDB ms | pandas ms | Fastest |
|---|---|---|---|---|
| A_filter_groupby_monthly_channel_incl_parquet_read | 207.86 | 206.76 | 453.82 | duckdb |
| B_join_products_category_revenue_incl_parquet_read | 111.28 | 109.74 | 310.27 | duckdb |
| C_window_top5_per_channel_in_memory | 12.02 | 15.69 | 27.99 | polars |

Tasks A/B include reading the Parquet file; DuckDB one-time connection/view setup is excluded. Task C starts from in-memory frames. All engines' revenue totals are asserted equal before timing. Read these as 'on the build machine, this data size' -- at 280k rows everything is fast; the durable lessons are pushdown, expression design and dtype choices, not the millisecond ranking.

## Rules this pack teaches

1. Scan lazily, filter before barriers (dedupe/sort) so predicates reach the Parquet scan as SELECTION.
2. Write the revenue rule once as a when/then expression; never filter excluded statuses out of the audit trail.
3. Cast money to Int64 before summing -- Polars sum() of Int32 stays Int32 and overflows silently at scale.
4. Complete the calendar spine before rolling windows; decide NULL-vs-partial-window semantics explicitly.
5. Asof joins answer 'price in force on that date'; equality joins cannot.
6. Break window ties explicitly or 'top N' is undefined.
7. Pivot for presentation; prove it with an unpivot round trip.
8. Streaming collect is a memory tool, not a speed claim; categorical + narrow dtypes shrink frames first.
9. Normalise messy strings before grouping; convert timezones before dating business days.
10. Arrow moves frames between Polars and DuckDB with value/type fidelity -- prove it, don't assume zero-copy.
