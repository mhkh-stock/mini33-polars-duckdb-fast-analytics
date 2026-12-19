"""Rebuild Mini #33 end to end (SAMPLE data, seed 33, deterministic
except benchmark medians, which are machine-dependent).

Run: python3 src/build.py
Writes data/raw/*, outputs/lesson_*.csv, outputs/chart_*.png,
outputs/polars_duckdb_guide.md/.pdf, outputs/summary.json.
README numbers must match summary.json (checks.py asserts this).
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polars as pl

import generate_data
from benchmark import run_benchmarks
from common import LINES_PARQUET, OUT, ROOT, duck, scan_lines

LESSON_FILES = sorted((ROOT / "lessons").glob("lesson_*.py"))


def load_lesson(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def headline() -> dict:
    con = duck()
    raw = con.sql("SELECT COUNT(*) FROM order_lines_raw").fetchall()[0][0]
    row = con.sql("""
        SELECT COUNT(*), COUNT(DISTINCT order_id),
               SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END),
               SUM(CASE WHEN status='completed'
                        THEN qty*unit_price_pkr-discount_pkr ELSE 0 END),
               SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END),
               SUM(CASE WHEN promo_code IS NULL THEN 1 ELSE 0 END),
               SUM(CASE WHEN payment_method IS NULL THEN 1 ELSE 0 END)
        FROM order_lines""").fetchall()[0]
    by_status = dict(con.sql(
        "SELECT status, COUNT(*) FROM order_lines GROUP BY 1").fetchall())
    return {
        "business": "Kestrel & Pine Outfitters (fictional, SAMPLE)",
        "seed": generate_data.SEED,
        "raw_lines_incl_duplicates": int(raw),
        "unique_lines": int(row[0]),
        "duplicate_lines_planted": int(raw - row[0]),
        "distinct_orders": int(row[1]),
        "completed_lines": int(row[2]),
        "recognised_revenue_pkr": int(row[3]),
        "guest_lines_null_customer": int(row[4]),
        "null_promo_lines": int(row[5]),
        "null_payment_lines": int(row[6]),
        "lines_by_status": {k: int(v) for k, v in sorted(by_status.items())},
        "parquet_bytes": LINES_PARQUET.stat().st_size,
        "date_range_utc": ["2023-01-01", "2025-12-31"],
    }


def charts(lessons: dict, benchmarks: list) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    monthly = pl.read_csv(OUT / "lesson_03_group_by_monthly_channel.csv",
                          try_parse_dates=True)
    fig, ax = plt.subplots(figsize=(10, 4.2))
    for ch in sorted(monthly["channel"].unique()):
        sub = monthly.filter(pl.col("channel") == ch).sort("month")
        ax.plot(sub["month"], sub["revenue_pkr"] / 1e6, marker="o", ms=3, label=ch)
    ax.set_title("Monthly recognised revenue by channel (SAMPLE, PKR millions)")
    ax.set_ylabel("PKR millions"); ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(OUT / "chart_monthly_revenue.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.2))
    tasks = [b["task"].split("_")[0] for b in benchmarks]
    engines = ["polars", "duckdb", "pandas"]
    x = range(len(tasks))
    for i, e in enumerate(engines):
        vals = [b["median_ms"][e] for b in benchmarks]
        ax.bar([v + (i - 1) * 0.25 for v in x], vals, width=0.25, label=e)
    ax.set_xticks(list(x)); ax.set_xticklabels(
        ["A filter+groupby\n(incl. read)", "B join+category\n(incl. read)",
         "C window top-5\n(in-memory)"])
    ax.set_ylabel("median ms of 7 (machine-dependent)")
    ax.set_title("Benchmark medians -- same SAMPLE data, same answer asserted")
    ax.legend(); ax.grid(axis="y", alpha=0.3)
    fig.tight_layout(); fig.savefig(OUT / "chart_benchmark_median_ms.png", dpi=130)
    plt.close(fig)

    status = pl.read_csv(OUT / "lesson_02_expressions_when_then.csv")
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.bar(status["status"], status["lines"] / 1000)
    ax.set_ylabel("lines (thousands)")
    ax.set_title("Order lines by status (SAMPLE) -- only 'completed' is revenue")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout(); fig.savefig(OUT / "chart_lines_by_status.png", dpi=130)
    plt.close(fig)


def guide(summary: dict) -> str:
    h = summary["headline"]
    lines = [
        "# Mini #33 guide -- Polars + DuckDB fast analytics",
        "",
        f"SAMPLE data only (fictional Kestrel & Pine Outfitters, seed {h['seed']}). "
        f"{h['unique_lines']:,} unique order lines "
        f"({h['raw_lines_incl_duplicates']:,} rows in the Parquet file including "
        f"{h['duplicate_lines_planted']:,} planted exact duplicates), "
        f"{h['distinct_orders']:,} orders, Jan 2023 - Dec 2025 (UTC). "
        f"Recognised revenue (completed lines only): PKR "
        f"{h['recognised_revenue_pkr']:,}.",
        "",
        "## The evidence standard",
        "",
        "Every lesson computes the same answer twice -- Polars lazy "
        "expressions and DuckDB SQL over the same Parquet/CSV files -- "
        "and asserts an identical SHA-256 over the ordered result rows. "
        "Money is integer PKR end to end, so equality is exact, not "
        "approximate; the only rounded values are shares/averages, "
        "rounded identically (6dp / 2dp) on both sides. Benchmark "
        "medians are supporting evidence only and machine-dependent "
        "wherever they appear.",
        "",
        "## The 10 lessons",
        "",
        "| # | Lesson | Rows | Polars == DuckDB sha256 (first 12) |",
        "|---|---|---|---|",
    ]
    for i, (name, les) in enumerate(summary["lessons"].items(), 1):
        lines.append(f"| {i:02d} | {les['title']} (`lessons/{name}.py`) | "
                     f"{les['rows']} | `{les['sha256'][:12]}` |")
    lines += ["", "## Benchmark (median of 7, machine-dependent)", "",
              "| Task | Polars ms | DuckDB ms | pandas ms | Fastest |",
              "|---|---|---|---|---|"]
    for b in summary["benchmarks"]:
        m = b["median_ms"]
        lines.append(f"| {b['task']} | {m['polars']} | {m['duckdb']} | "
                     f"{m['pandas']} | {b['fastest']} |")
    lines += [
        "",
        "Tasks A/B include reading the Parquet file; DuckDB one-time "
        "connection/view setup is excluded. Task C starts from "
        "in-memory frames. All engines' revenue totals are asserted "
        "equal before timing. Read these as 'on the build machine, "
        "this data size' -- at 280k rows everything is fast; the "
        "durable lessons are pushdown, expression design and dtype "
        "choices, not the millisecond ranking.",
        "",
        "## Rules this pack teaches",
        "",
        "1. Scan lazily, filter before barriers (dedupe/sort) so "
        "predicates reach the Parquet scan as SELECTION.",
        "2. Write the revenue rule once as a when/then expression; "
        "never filter excluded statuses out of the audit trail.",
        "3. Cast money to Int64 before summing -- Polars sum() of "
        "Int32 stays Int32 and overflows silently at scale.",
        "4. Complete the calendar spine before rolling windows; "
        "decide NULL-vs-partial-window semantics explicitly.",
        "5. Asof joins answer 'price in force on that date'; "
        "equality joins cannot.",
        "6. Break window ties explicitly or 'top N' is undefined.",
        "7. Pivot for presentation; prove it with an unpivot "
        "round trip.",
        "8. Streaming collect is a memory tool, not a speed claim; "
        "categorical + narrow dtypes shrink frames first.",
        "9. Normalise messy strings before grouping; convert "
        "timezones before dating business days.",
        "10. Arrow moves frames between Polars and DuckDB with "
        "value/type fidelity -- prove it, don't assume zero-copy.",
        "",
    ]
    return "\n".join(lines)


def guide_pdf(md_text: str) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    story = []
    for raw in md_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("|---"):
            continue
        esc = (line.replace("&", "&amp;").replace("<", "&lt;")
               .replace("`", "").replace("**", ""))
        if line.startswith("# "):
            story.append(Paragraph(esc[2:], styles["Title"]))
        elif line.startswith("## "):
            story.append(Paragraph(esc[3:], styles["Heading2"]))
        elif line.startswith("|"):
            story.append(Paragraph(esc.replace("|", " · "), styles["Code"]))
        else:
            story.append(Paragraph(esc, styles["BodyText"]))
        story.append(Spacer(1, 2 * mm))
    SimpleDocTemplate(str(OUT / "polars_duckdb_guide.pdf"),
                      pagesize=A4).build(story)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    generate_data.main()
    lessons = {}
    for path in LESSON_FILES:
        mod = load_lesson(path)
        df, digest, evidence = mod.result()
        df.write_csv(OUT / f"{path.stem}.csv")
        lessons[path.stem] = {
            "title": mod.TITLE, "question": mod.QUESTION,
            "concept": mod.CONCEPT, "rows": df.height,
            "sha256": digest, "evidence": evidence,
        }
        print(path.stem, df.height, digest[:12])
    benchmarks = run_benchmarks()
    summary = {"headline": headline(), "lessons": lessons,
               "benchmarks": benchmarks,
               "versions": {"polars": pl.__version__}}
    import duckdb
    import pandas as pd
    summary["versions"].update({"duckdb": duckdb.__version__,
                                "pandas": pd.__version__})
    charts(lessons, benchmarks)
    md = guide(summary)
    (OUT / "polars_duckdb_guide.md").write_text(md)
    guide_pdf(md)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["headline"], indent=2))
    print(benchmarks)


if __name__ == "__main__":
    main()
