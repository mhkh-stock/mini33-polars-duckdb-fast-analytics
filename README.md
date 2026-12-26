# Mini #33 — Python Polars + DuckDB Fast Analytics Pack

**SAMPLE / DEMO data only.** I invented Kestrel & Pine Outfitters
for this pack (a fresh fictional name, not reused from my earlier
minis). I never claim this as real client work.

**Why I built this pack:** my earlier minis taught pandas and SQL
separately. This one teaches the modern pair together — Polars lazy
expressions and DuckDB SQL over the same Parquet files — and holds
every lesson to a proof standard: the same question computed both
ways must produce a byte-identical result hash, or the build fails.

## Business question

"Can we analyse three years of order lines fast, in two engines,
and prove both engines give the same answer — including the traps:
duplicates, cancelled/refunded lines, guest checkouts, messy promo
codes and UTC-vs-Pakistan dates?"

## Headline numbers (verified, SAMPLE data)

| Measure | Value |
|---|---|
| Order lines | 280,000 unique (280,840 rows in Parquet incl. 840 planted exact duplicates) · 154,080 orders · Jan 2023 – Dec 2025 (UTC) |
| Lines by status | 240,903 completed · 19,592 cancelled · 11,227 refunded · 8,278 pending |
| Recognised revenue | PKR 16,270,112,720 (completed lines only; cancelled/refunded/pending contribute exactly 0) |
| Planted traps | 840 duplicate lines · 11,279 guest lines (NULL customer) · 201,488 NULL promo codes · 8,325 NULL payment methods · 58,853 lines whose UTC date ≠ Asia/Karachi date |
| Parquet file | 2,849,130 bytes for 280,840 rows × 13 columns (zstd + dictionary + delta encoding, 40k row groups) |
| Pushdown evidence (L1) | optimised plan: `SELECTION` pushed into Parquet scan, `PROJECT 7/13 COLUMNS`; unoptimised: `PROJECT */13` |
| Dtype memory (L8) | frame 13,866,475 bytes as stored (Categorical + narrow ints) vs 19,975,818 as Utf8/Int64 — 1.44x |
| Equivalence | all 10 lessons Polars == DuckDB by SHA-256 over ordered rows (hashes in `outputs/summary.json`) |

## Benchmark vs pandas (median of 7 runs, machine-dependent)

Same SAMPLE data, same task, revenue totals asserted equal across
engines before timing. Tasks A/B include reading the Parquet file;
DuckDB one-time connection/view setup is excluded. Task C starts
from in-memory frames. **These medians are machine-dependent** and
move between runs on the same machine; at 280k rows Polars and
DuckDB are effectively tied on A/B (DuckDB ahead by ~1% in this
run — inside run-to-run noise, not a claim), and in the shipped
run below both are roughly 2–3x faster than pandas on these three
tasks. I do not claim a general speedup beyond what was measured
here. The table is that shipped run's snapshot: rebuilding
(`python3 src/build.py`) regenerates `outputs/summary.json` and
the guide with your machine's medians, which will differ — on a
loaded machine even the task-C ordering can flip.

| Task | Polars ms | DuckDB ms | pandas ms |
|---|---|---|---|
| A filter + groupby monthly×channel (incl. read) | 207.86 | 206.76 | 453.82 |
| B join products, category revenue (incl. read) | 111.28 | 109.74 | 310.27 |
| C window top-5 per channel (in-memory) | 12.02 | 15.69 | 27.99 |

## The 10 lessons

Each lesson in `lessons/` is a runnable script: question, Polars
lazy-expression version, DuckDB SQL version, equivalence proof.

1. **Lazy scan + pushdown** — `scan_parquet`, SELECTION/PROJECT in `explain()`; filter before the dedupe barrier.
2. **Expressions + when/then** — the revenue-recognition rule written once.
3. **group_by** — monthly × channel revenue, distinct orders (`n_unique` vs `COUNT(DISTINCT)`).
4. **group_by_dynamic + rolling** — daily 2025 revenue, 7d/28d rolling, calendar spine, NULL-until-full-window.
5. **Joins + asof** — category dimension join; charged vs list-price-in-force via `join_asof` / `ASOF JOIN`.
6. **Window `over()`** — top-3 products per category, share + cumulative share, explicit tiebreak.
7. **Pivot/unpivot** — category × quarter wide form, unpivot round-trip proof.
8. **Streaming + dtypes** — `collect(engine="streaming")` identical result; Categorical/narrow-int memory.
9. **Strings + timezones** — promo normalisation; UTC → Asia/Karachi business dates.
10. **Arrow interchange** — Polars → Arrow → DuckDB → Arrow → Polars, both directions proven equal.

## How to run

```bash
pip install -r requirements.txt
python3 src/build.py    # regenerate data + outputs + summary.json
python3 src/checks.py   # independent verification (exit 0 = pass)
python3 lessons/lesson_01_lazy_scan_pushdown.py   # any single lesson
```

Versions used: Polars 2.2.0, DuckDB 2.0.1, pandas 2.2.3 (pinned
in `requirements.txt`). Polars 2.x API notes that bit during the
build are in `DOCUMENTATION.md` — e.g. `collect(streaming=True)`
was removed in 2.0; use `collect(engine="streaming")`.

## Outputs

`outputs/` holds per-lesson result CSVs, three charts
(monthly revenue, benchmark medians, lines by status), the guide
(`polars_duckdb_guide.md` + PDF) and `summary.json` — every number
above comes from that file.

## Honest limits

- 280k rows fits easily in RAM: streaming (L8) is demonstrated for
  correctness, not needed for size, and no streaming speedup is
  claimed.
- Benchmarks are one machine, one data size, three tasks;
  machine-dependent, supporting evidence only. The durable
  evidence is plan nodes, row counts and identical hashes.
- Arrow interchange is proven for value/type fidelity, not
  zero-copy internals.
- Revenue scale is fictional SAMPLE data (premium outdoor retail
  prices); the methods, not the amounts, are the point.
