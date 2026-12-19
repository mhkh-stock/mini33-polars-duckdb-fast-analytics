# Data — Mini #33 (SAMPLE)

All data is fictional SAMPLE data for "Kestrel & Pine Outfitters",
generated deterministically by `src/generate_data.py` (seed 33).
Never real client work. Regenerating reproduces identical files.

| File | Rows | Notes |
|---|---|---|
| `raw/order_lines_SAMPLE.parquet` | 280,840 | 280,000 unique lines + 840 planted exact duplicates; 2023-01-01–2025-12-31 UTC; zstd + dictionary + delta encoding, 40k row groups, 2,849,130 bytes |
| `raw/products_SAMPLE.csv` | 800 | product_id, name, category (8), brand, base price |
| `raw/customers_SAMPLE.csv` | 20,000 | segment, city, signup_date |
| `raw/stores_SAMPLE.csv` | 12 | store_id, name, city |
| `raw/price_history_SAMPLE.csv` | 1,980 | product_id, effective_from, list_price_pkr (asof-join lesson) |

Order-line columns: `line_id, order_id, customer_id (NULL = guest),
product_id, store_id, channel, status, order_ts_utc (timestamptz
UTC), qty, unit_price_pkr, discount_pkr, promo_code (messy case/
spaces, often NULL), payment_method (sometimes NULL)`.

Planted traps: exact duplicate lines; cancelled (19,592) /
refunded (11,227) / pending (8,278) lines that are not revenue;
11,279 guest lines; 201,488 NULL promo codes; timestamps near
midnight PKT so UTC and Asia/Karachi dates disagree on 58,853
lines; boundary rows at the range start/end.
