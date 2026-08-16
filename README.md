# Kidde Product & Competitive Intelligence Hub

This repository currently implements the first ingestion vertical slice: public First Alert product listings from Lowe's into the Azure SQL schema created by migrations `001`–`004`.

## Safety and scope

The default command is a dry run. It collects public pages, normalizes and validates records, and prints JSON. It does not connect to Azure SQL. Database writes require both the `--write-db` argument and `ALLOW_AZURE_SQL_WRITES=true` in the local `.env` file. No credentials, cookies, CAPTCHA handling, or anti-bot circumvention are used.

When Lowe's public pages are inaccessible, a reviewed local fixture can prove the same downstream path without any HTTP request:

```bash
python scripts/import_product_fixture.py \
  --file data/manual/lowes_first_alert_sample.json
```

The fixture loader emits the same `CollectedProduct` model as the live collector. It then uses the same normalization, observation deduplication, collection-run tracking, repository, and Azure SQL ingestion service. The preview labels the exact canonical product, SKU, listing, observations, specifications, and manual-review decision that would flow to the repository.

Copy `.env.example` to `.env` and fill in only local, uncommitted configuration. Microsoft Entra access-token authentication and ODBC Driver 18 are the defaults.

Azure SQL authentication uses `DefaultAzureCredential` to obtain a short-lived token for `https://database.windows.net/.default`, then passes it to ODBC Driver 18 through `SQL_COPT_SS_ACCESS_TOKEN`. The ODBC connection string intentionally has no `Authentication`, `UID`, or `PWD` field and enforces `Encrypt=yes;TrustServerCertificate=no`. For local macOS development:

```bash
az login
python scripts/test_database_connection.py
```

The connectivity command executes only `SELECT DB_NAME()` and performs no ingestion or writes. Remove the obsolete `AZURE_SQL_AUTHENTICATION` entry from an existing local `.env`; no token or password belongs in that file.

```bash
python scripts/collect_lowes_first_alert.py --max-products 10 --output tmp/lowes_first_alert.json
python scripts/collect_lowes_first_alert.py \
  --url-file config/lowes_first_alert_urls.txt \
  --max-products 10 \
  --output tmp/lowes_first_alert.json
python -m unittest discover -s tests -v
```

Discovery strategies are tried in order and stop after the first successful source:

1. Lightweight public Lowe's category HTML.
2. Optional Agent Reach/Exa discovery with `--use-exa-discovery`. This invokes only Agent Reach's documented `mcporter` backend, without a shell, and fails safely when it is not installed or configured.
3. Reviewed URLs from `--url-file`.

The URL file accepts blank lines and comments, normalizes HTTP to HTTPS, removes query strings/fragments, and deduplicates while preserving order. It rejects non-Lowe's hosts, credentials, custom ports, category/search pages, and paths outside Lowe's `/pd/<product-name>/<numeric-id>` pattern. A category-page 403 is local to that discovery strategy and causes a safe fallback; a 403/CAPTCHA from an actual product page still stops collection immediately.

After a dry-run file has been reviewed and live insertion is approved, the exact captured file can be replayed deterministically:

```bash
ALLOW_AZURE_SQL_WRITES=true python scripts/collect_lowes_first_alert.py \
  --input-file tmp/lowes_first_alert.json --write-db
```

A reviewed manual fixture can later be written through the same ingestion service only with both gates:

```bash
ALLOW_AZURE_SQL_WRITES=true python scripts/import_product_fixture.py \
  --file data/manual/lowes_first_alert_sample.json \
  --write-db
```

## Ingestion flow

1. Discover validated `/pd/` product links through the ordered discovery strategies above.
2. Request public HTML sequentially with a configurable delay and stop on HTTP 401/403/429, CAPTCHA, or access challenges.
3. Prefer Schema.org `Product` JSON-LD, then use visible page text for Lowe's item/model identifiers and tables for specifications.
4. Normalize URLs, identifiers, seeded category names, observations, and validation state.
5. On an approved live write, resolve the seeded `First Alert` brand and approved `Lowe's` retailer source and create a `collection_runs` row before the first source request, so collection failures are recorded. Snapshot replays create the run before record ingestion.
6. In a transaction per record, resolve an existing listing first, then exact GTIN/model/manufacturer SKU. Create a canonical product only when identifiers and category are confident.
7. Upsert the SKU, listing, and listing-to-SKU mapping. Append price, rating/review-count, and specification observations only when the latest stored value differs.
8. Commit each record, route ambiguous mappings to `manual_review_queue`, and finish the run as `succeeded`, `partial`, or `failed` with counts.

Pricing and inventory are often ZIP/store-dependent on Lowe's. The collector records them only when structured public page data states them; otherwise they remain absent/`unknown`. Direct Playwright rendering is an opt-in fallback (`LOWES_USE_PLAYWRIGHT=true`) when successful public HTML needs JavaScript; it still stops on challenges. Jina was not added because Lowe's JSON-LD preserves more field structure than readable-page Markdown. The implementation stops and reports a limitation if those public methods are insufficient.

## Layout

- `config/settings.py` — environment-only settings and write gate
- `src/collectors/` — reusable collector/discovery contracts, ordered fallbacks, Lowe's URL validation, and collector implementation
- `src/models/` — validated source and normalized product models
- `src/processing/` — identifier/category normalization and observation dedupe rules
- `src/database/` — Entra/ODBC connection, schema-exact repository, and run orchestration
- `src/intelligence/` — intentionally empty placeholder for later scoped work
- `scripts/collect_lowes_first_alert.py` — dry-run/write entry point
- `scripts/import_product_fixture.py` — local fixture preview and gated write entry point
- `data/manual/` — reviewed local product fixtures that require no retailer access
- `tests/` — parser, normalization, and deduplication unit tests
