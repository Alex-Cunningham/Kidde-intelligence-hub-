# Kidde Product & Competitive Intelligence Hub

[Send these exact handoff instructions](HANDOFF.md) — repository, required sign-ins and the complete setup route.

**New host: [copy the exact Codex setup prompt](CODEX_SETUP_PROMPT.md).** The full prompt also appears in the shared Word SOP.

**Team installation and handover: [START_HERE.md](START_HERE.md).** Use that entry point for the shipping dashboard, repository skills and current automation boundaries. The catalog examples below describe earlier engineering components.

This repository implements manufacturer-side Kidde catalog collection and the proven First Alert/Lowe's ingestion vertical slice into the Azure SQL schema created by migrations `001`–`004`.

## Safety and scope

The default command is a dry run. It collects public pages, normalizes and validates records, and prints JSON. It does not connect to Azure SQL. Database writes require both the `--write-db` argument and `ALLOW_AZURE_SQL_WRITES=true` in the local `.env` file. No credentials, cookies, CAPTCHA handling, or anti-bot circumvention are used.

## Kidde manufacturer catalog

Kidde.com is the authoritative manufacturer-side source. The collector prefers
public category pages, then the public sitemap, with optional Agent Reach/Exa
discovery and a reviewed URL-file mode. Product pages are requested sequentially
with a configurable delay. Schema.org `Product` JSON-LD and Kidde's structured
page payload supply model IDs, categories, images, lifecycle markers,
specifications, features, product lines, and support resources. Playwright is an
opt-in fallback only when a normal public response cannot be parsed; access
challenges stop collection without invoking the fallback.

```bash
python scripts/collect_kidde_products.py \
  --max-products 10 \
  --output tmp/kidde_products.json

python scripts/collect_kidde_products.py \
  --url-file config/kidde_product_urls.txt \
  --max-products 10 \
  --output tmp/kidde_products.json
```

Run the catalog completeness auditor separately to union the public product
index, every configured or index-discovered category (including bounded
pagination), sitemap indexes/sitemaps, and the reviewed URL file. It reuses the
normal Kidde product parser, writes a provenance-preserving manifest and diff,
and has no database-write mode or database imports:

```bash
.venv/bin/python scripts/audit_kidde_catalog.py
```

The default outputs are `data/manifests/kidde_product_manifest.json` and
`exports/kidde_catalog_audit.json`. An optional `--max-parse-products N` cap is
available for controlled checks; discovery remains exhaustive and unparsed URLs
are explicitly marked `not_attempted`. A URL absent from a later run is retained
as `not_observed` and is never inferred to be discontinued.

### Resumable Kidde catalog ingestion

The audited manifest can be preflighted and ingested through the same
`CollectedProduct` → normalization → `ProductIngestionService` → `HubRepository`
pipeline. Dry-run is the default and reads only manifest/checkpoint metadata; it
does not fetch Kidde pages or create an Azure SQL connection:

```bash
.venv/bin/python scripts/ingest_kidde_catalog.py \
  --batch-size 25 \
  --start-offset 0
```

After reviewing that preflight, the first conservative Azure batch is:

```bash
ALLOW_AZURE_SQL_WRITES=true .venv/bin/python scripts/ingest_kidde_catalog.py \
  --batch-size 25 \
  --start-offset 0 \
  --write-db
```

Successful records are atomically recorded after their database transaction in
`data/checkpoints/kidde_catalog_ingestion_checkpoint.json`, keyed by the SHA-256
identity of the exact manifest. The checkpoint stores only URL, model/SKU,
status, timestamp, collection-run ID, and manual-review outcome—never
credentials. Failed records remain retryable. Resume the same batch after a
partial run; successful records are skipped and failures are attempted again:

```bash
ALLOW_AZURE_SQL_WRITES=true .venv/bin/python scripts/ingest_kidde_catalog.py \
  --batch-size 25 \
  --start-offset 0 \
  --write-db
```

The final JSON result includes a sanitized `failures` array for every failed
record. Each entry reports its URL, parsed title/model/SKU when available,
failure stage and type, concise message, manual-review create/reuse action and
queue ID when applicable, and whether an unchanged retry is appropriate. It
does not include tracebacks, credentials, tokens, or connection-string values.

To select the full manifest while retrying only checkpoint-unfinished records,
omit `--ignore-checkpoint` and `--reset-checkpoint`:

```bash
ALLOW_AZURE_SQL_WRITES=true .venv/bin/python scripts/ingest_kidde_catalog.py \
  --batch-size 206 \
  --start-offset 0 \
  --write-db
```

Use `--ignore-checkpoint` to intentionally reprocess the selected batch while
retaining the checkpoint file, or `--reset-checkpoint` to explicitly clear all local
checkpoint history. Both operations remain dry-run unless `--write-db` and the
environment write gate are also present:

```bash
.venv/bin/python scripts/ingest_kidde_catalog.py \
  --batch-size 25 --start-offset 0 --ignore-checkpoint

.venv/bin/python scripts/ingest_kidde_catalog.py \
  --batch-size 25 --start-offset 0 --reset-checkpoint
```

After every approved Azure batch, run the existing read-only integrity report:

```bash
.venv/bin/python scripts/validate_ingestion_batch.py
```

### Governed manual-review resolution

Queue inspection is read-only, does not require the write gate, executes only
`SELECT` statements, and rolls back the connection before closing it:

```bash
.venv/bin/python scripts/review_queue.py list \
  --status new \
  --queue-type product_mapping \
  --source Kidde.com

.venv/bin/python scripts/review_queue.py show --id 123
```

`list` also accepts `--entity-type` and `--priority`. Output includes the linked
product/listing, model and manufacturer SKU, explicit manufacturer product line,
source, timestamps, and any existing family membership. `show` includes the full
stored context and review-history events.

Approval accepts only an existing family code for the linked product's brand. It
never creates a family, never infers Ring or Smart, reuses the unique
product/family membership, and stops on a competing active primary mapping. The
mutation subcommand is the explicit action gate and the environment variable is
the independent write gate:

```bash
ALLOW_AZURE_SQL_WRITES=true .venv/bin/python scripts/review_queue.py \
  approve-family --id 123 --family-code iris_detect \
  --reviewer "analyst@example.com" --note "Approved from reviewed manufacturer evidence"

ALLOW_AZURE_SQL_WRITES=true .venv/bin/python scripts/review_queue.py \
  dismiss --id 123 --reviewer "analyst@example.com" \
  --note "Product line is not a governed family"

ALLOW_AZURE_SQL_WRITES=true .venv/bin/python scripts/review_queue.py \
  reopen --id 123 --reviewer "lead@example.com" --note "Needs another review"
```

Reviewer identity can alternatively come from `REVIEWER_IDENTITY` or the local
OS account. Each action appends a timestamped event to the queue's existing JSON
notes; approvals also populate membership provenance, reviewer, and review time.
This is sufficient for the lightweight workflow without a migration, but it is
not an immutable or tamper-evident audit ledger. A future compliance requirement
for immutable event history would require a new append-only resolution table.

Family membership is confirmed only from the explicit structured Kidde product
line. Exact `DETECT` or `Iris` values map to seeded `Iris / Detect`; the other
seeded names map only from their exact explicit values. Missing product-line data
stays unmapped. Unknown, multiple, low-confidence, or database-conflicting family
signals route to manual review. Discontinued status does not imply `Legacy`.

After reviewing the exact dry-run snapshot, the same file can be replayed through
the existing ingestion service with both write gates:

```bash
ALLOW_AZURE_SQL_WRITES=true python scripts/collect_kidde_products.py \
  --input-file tmp/kidde_products.json \
  --write-db
```

No manufacturer price or review observations are collected in this stage.

When Lowe's public pages are inaccessible, a reviewed local fixture can prove the same downstream path without any HTTP request:

```bash
python scripts/import_product_fixture.py \
  --file data/manual/lowes_first_alert_sample.json
```

The same command accepts a JSON array and reports isolated validation failures,
within-batch identity matches, and append/suppress decisions without contacting Azure SQL:

```bash
python scripts/import_product_fixture.py \
  --file data/manual/lowes_first_alert_batch.json
```

The sample batch contains the verified production-capable record plus explicitly
synthetic examples marked `fixture_metadata.test_only=true`. The ingestion service
rejects test-only records before any product, SKU, listing, observation, or manual-review
write. Malformed records are accounted for as failures in the one collection run used
for an approved batch write; valid records retain per-record transaction boundaries.

The fixture loader emits the same `CollectedProduct` model as the live collector. It then uses the same normalization, observation deduplication, collection-run tracking, repository, and Azure SQL ingestion service. The database-free batch preview summarizes product, SKU, listing, observation, and manual-review decisions using identities found in the input; it explicitly does not claim knowledge of current Azure rows.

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

Run the read-only Azure SQL integrity report separately (it executes only `SELECT`
statements and rolls back the connection):

```bash
python scripts/validate_ingestion_batch.py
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
