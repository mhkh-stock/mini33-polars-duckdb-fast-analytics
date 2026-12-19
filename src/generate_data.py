"""Deterministic SAMPLE data generator for Mini #33 (seed 33).

Fictional business: Kestrel & Pine Outfitters (outdoor retail).
Never real client work. Regenerating reproduces identical files.

Planted traps (all counted in outputs/summary.json):
- exact duplicate order lines (same line_id, appended copies)
- cancelled / refunded / pending lines that must not count as revenue
- NULL promo_code, NULL payment_method, NULL customer_id (guest checkout)
- messy promo codes (mixed case, stray spaces) needing normalisation
- timestamps stored in UTC; some fall near midnight PKT (UTC+5), so the
  UTC calendar date and the Pakistan calendar date disagree
- boundary rows on 2023-01-01 / 2025-12-31 (half-open range lesson)
"""
import datetime as dt
import numpy as np
import polars as pl

from common import RAW

SEED = 33
N_LINES = 280_000
N_CUSTOMERS = 20_000
N_PRODUCTS = 800
CATEGORIES = ["Tents", "Footwear", "Jackets", "Backpacks",
              "Climbing", "Cycling", "Winter", "Accessories"]
CHANNELS = ["online", "store", "app"]
STATUSES = ["completed", "cancelled", "refunded", "pending"]
STATUS_P = [0.86, 0.07, 0.04, 0.03]
PROMOS = ["WINTER10", " winter10 ", "Winter10", "EID15", "eid15",
          "STUDENT5", " student5", "FLASH20", "Flash20 "]


def main() -> None:
    rng = np.random.default_rng(SEED)
    RAW.mkdir(parents=True, exist_ok=True)

    # --- dimensions -------------------------------------------------
    products = pl.DataFrame({
        "product_id": np.arange(1, N_PRODUCTS + 1),
        "product_name": [f"KP-{1000 + i}" for i in range(N_PRODUCTS)],
        "category": [CATEGORIES[i % len(CATEGORIES)] for i in range(N_PRODUCTS)],
        "brand": [f"Brand{chr(65 + i % 9)}" for i in range(N_PRODUCTS)],
        "base_price_pkr": rng.integers(800, 90_000, N_PRODUCTS),
    })
    products.write_csv(RAW / "products_SAMPLE.csv")

    cities = ["Peshawar", "Lahore", "Karachi", "Islamabad", "Faisalabad", "Multan"]
    customers = pl.DataFrame({
        "customer_id": np.arange(1, N_CUSTOMERS + 1),
        "segment": rng.choice(["regular", "premium", "student"], N_CUSTOMERS,
                              p=[0.7, 0.18, 0.12]),
        "city": rng.choice(cities, N_CUSTOMERS),
        "signup_date": pl.date_range(dt.date(2021, 1, 1), dt.date(2025, 12, 1),
                                     "1d", eager=True)[rng.integers(0, 1796, N_CUSTOMERS)],
    })
    customers.write_csv(RAW / "customers_SAMPLE.csv")

    stores = pl.DataFrame({
        "store_id": np.arange(1, 13),
        "store_name": [f"KP Store {i:02d}" for i in range(1, 13)],
        "city": [cities[i % len(cities)] for i in range(12)],
    })
    stores.write_csv(RAW / "stores_SAMPLE.csv")

    # price history: each product repriced 0-3 times (asof-join lesson)
    ph_rows = []
    for pid, base in zip(products["product_id"], products["base_price_pkr"]):
        price, start = int(base), dt.date(2023, 1, 1)
        ph_rows.append((pid, start, price))
        for _ in range(int(rng.integers(0, 4))):
            start = start + dt.timedelta(days=int(rng.integers(120, 500)))
            if start > dt.date(2025, 12, 31):
                break
            price = max(500, int(price * rng.uniform(0.9, 1.18)))
            ph_rows.append((pid, start, price))
    pl.DataFrame(ph_rows, schema=["product_id", "effective_from", "list_price_pkr"],
                 orient="row").write_csv(RAW / "price_history_SAMPLE.csv")

    # --- order lines --------------------------------------------------
    # timestamps: uniform over 2023-01-01..2025-12-31 UTC, second grain
    start_s = int(dt.datetime(2023, 1, 1).timestamp())
    end_s = int(dt.datetime(2026, 1, 1).timestamp())
    ts_s = rng.integers(start_s, end_s, N_LINES)
    # plant 2,000 near-midnight-PKT rows: 18:30-19:30 UTC = 23:30-00:30 PKT
    idx = rng.choice(N_LINES, 2_000, replace=False)
    day0 = (ts_s[idx] // 86_400) * 86_400
    ts_s[idx] = day0 + rng.integers(18 * 3600 + 1800, 19 * 3600 + 1800, 2_000)
    # boundary rows: first/last instants of the range
    ts_s = (ts_s // 60) * 60
    ts_s[:3] = [start_s, start_s + 60, end_s - 60]

    product_id = rng.integers(1, N_PRODUCTS + 1, N_LINES)
    base_price = products["base_price_pkr"].to_numpy()[product_id - 1]
    unit_price = np.maximum(300, (base_price * rng.choice([0.9,0.95,1.0,1.05,1.1], N_LINES) / 10).round().astype(int) * 10)
    qty = rng.choice([1, 2, 3, 4], N_LINES, p=[0.62, 0.24, 0.09, 0.05])
    gross = qty * unit_price
    has_promo = rng.random(N_LINES) < 0.28
    discount = np.where(has_promo, (gross * rng.choice([0.05, 0.10, 0.15, 0.20], N_LINES)).astype(int), 0)
    promo = np.array([PROMOS[i] if h else None
                      for i, h in zip(rng.integers(0, len(PROMOS), N_LINES), has_promo)], dtype=object)
    customer = rng.integers(1, N_CUSTOMERS + 1, N_LINES).astype(object)
    customer[rng.random(N_LINES) < 0.04] = None          # guest checkout
    payment = rng.choice(["card", "cod", "wallet", None], N_LINES,
                         p=[0.45, 0.35, 0.17, 0.03]).astype(object)

    lines = pl.DataFrame({
        "customer_id": pl.Series(customer.tolist(), dtype=pl.Int64),
        "product_id": product_id,
        "store_id": rng.integers(1, 13, N_LINES),
        "channel": rng.choice(CHANNELS, N_LINES, p=[0.48, 0.34, 0.18]),
        "status": rng.choice(STATUSES, N_LINES, p=STATUS_P),
        "order_ts_utc": pl.Series(ts_s * 1_000_000, dtype=pl.Int64)
                          .cast(pl.Datetime("us")).dt.replace_time_zone("UTC"),
        "qty": qty.astype(np.int16),
        "unit_price_pkr": unit_price.astype(np.int32),
        "discount_pkr": discount.astype(np.int32),
        "promo_code": pl.Series(promo.tolist(), dtype=pl.Utf8),
        "payment_method": pl.Series(payment.tolist(), dtype=pl.Utf8),
    }).sort("order_ts_utc").with_columns(
        pl.int_range(1, N_LINES + 1, eager=True).alias("line_id"),
        (500_000 + pl.Series(np.cumsum(rng.choice([0, 1], N_LINES, p=[0.45, 0.55])))).alias("order_id"),
    ).select(["line_id", "order_id", "customer_id", "product_id", "store_id",
              "channel", "status", "order_ts_utc", "qty", "unit_price_pkr",
              "discount_pkr", "promo_code", "payment_method"])
    lines = lines.with_columns(
        pl.col("line_id").cast(pl.Int32), pl.col("order_id").cast(pl.Int32),
        pl.col("customer_id").cast(pl.Int32), pl.col("product_id").cast(pl.Int16),
        pl.col("store_id").cast(pl.Int8),
        pl.col("channel").cast(pl.Categorical), pl.col("status").cast(pl.Categorical),
        pl.col("promo_code").cast(pl.Categorical),
        pl.col("payment_method").cast(pl.Categorical),
        pl.col("order_ts_utc").dt.cast_time_unit("ms"),
    )

    # plant exact duplicates (0.3%): same line_id, byte-identical rows
    dup = lines.sample(fraction=0.003, seed=SEED)
    full = pl.concat([lines, dup]).sort("order_ts_utc")
    # Write via PyArrow so integer/timestamp columns use DELTA_BINARY_PACKED
    # (sorted ids/timestamps delta-encode to a fraction of the size) and the
    # low-cardinality string columns use dictionary encoding. Polars'
    # write_parquet in 2.2.0 does not expose per-column encodings.
    import pyarrow.parquet as pq
    enc = {c: "DELTA_BINARY_PACKED" for c in
           ["line_id", "order_id", "customer_id", "product_id", "store_id",
            "qty", "unit_price_pkr", "discount_pkr", "order_ts_utc"]}
    pq.write_table(full.to_arrow(), RAW / "order_lines_SAMPLE.parquet",
                   compression="zstd", compression_level=9,
                   use_dictionary=["channel", "status", "promo_code",
                                   "payment_method"],
                   column_encoding=enc, data_page_size=1024 * 1024, row_group_size=40_000)
    print(f"lines raw={full.height} unique={lines.height} duplicates={dup.height}")
    print(f"parquet bytes={(RAW / 'order_lines_SAMPLE.parquet').stat().st_size}")


if __name__ == "__main__":
    main()
