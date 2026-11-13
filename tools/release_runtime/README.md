# Internal weekly release engine

This is tested release infrastructure, not an activated cloud publication pipeline.
`config/integration.json` records the missing source and Microsoft setup.

The engine seeds a separate SQLite database from an exact hash-verified accepted
snapshot, preserves that snapshot, and creates immutable descendant releases.
It requires qualification bound to exact normalized rows and their proof manifest;
the existing source importer and source-specific provenance checks must generate
that proof. Do not hand-set proof booleans to make an unqualified source pass.

Incoming conflicts and existing holds are excluded without changing accepted
rows. Complete required-field loss aborts the batch. Optional review text stays
null. Source namespace is part of the observation key. The caller must supply
the complete scoped historical hold/alias snapshot, including Walmart423286309;
the engine cannot infer or clear missing historical holds.

Database changes and publication planning commit atomically. Destination adapters
must stage immutable release envelopes. The outbox records attempts before a
write, reconciles an uncertain outcome before retrying, and requires all planned
destination postflights before activating the database release. `activate` changes
only this database's active pointer; it does not magically change a remote
service. Graph source publication, reporting-service publication, cross-service
activation and rollback integration are still required.

`powerbi.py` implements a real HTTPS refresh/postflight adapter, currently offline
tested only. It does not migrate or upload the model. An approved changing source,
ReleaseMetadata query, shared-workspace identity, source credentials, Execute Queries
permission and a durable pre-dispatch journal are prerequisites. Dispatch exactly
once, then poll `verify`; it checks the exact refresh receipt and queries live release
ID, hash and six integer population metrics. A transport failure after POST stays
held without another POST. Never automatically attach a later unrelated refresh
to an uncertain dispatch. Keep the journal durable before dispatch, not merely as
an artifact at job end. The production workflow does not call this adapter yet.

`metrics` reconciles rating counts, written counts, rating sum, top/bottom-two
counts and dated-2026 counts. Reading a fresh output file is not live Power BI
verification. Real refresh completion, numerical postflight and six-page QA
remain separate acceptance requirements.

Run the offline regression suite:

```sh
python -m unittest discover -s tools/release_runtime/tests -v
python tools/release_runtime/readiness.py --output readiness.json --require-ready
```

The second command intentionally returns nonzero until real integration is ready.
The GitHub engineering-checks workflow records this readiness separately from
passing unit tests. No production SQL endpoint or credentials are used here.

Administrator setup: [Microsoft setup](../../docs/automation/MICROSOFT_ADMIN_SETUP.md).

### Qualified weekly batch integration

`weekly.py` validates hash-bound normalized rows, the pinned source contract,
source identity/product/date proofs, the historical-hold reconciliation, and
first-import/duplicate-replay receipts before opening the persistent database.
Amazon is rejected even if a caller supplies a purported qualified contract.
Each batch is retailer scoped; a blocked route does not qualify another route.

The process requires three independently verified destinations: reporting,
SharePoint model source, and the refreshed Power BI model. HTTP 200 or a
successful source upload does not establish dashboard delivery. Endpoint hosts
must be pinned in `machine_publication.destination_endpoints`; endpoint URLs
are supplied only through encrypted secrets, never configuration or logs.
These connections are not live until configured and tested with a real release.

On a lost publication response, reconcile the exact release before another
write. A second batch cannot branch from a release awaiting publication.
Incoming identity conflicts persist as holds across subsequent batches.
No Azure SQL writer is part of this runtime.

`sharepoint.py` is the prepared direct Graph alternative to the failed Power
Automate connection. It uses a caller-provided short-lived token, fixed drive/file
IDs, an ETag precondition, exact accepted-prefix preservation and stored-source
seal verification. It does not obtain credentials, grant permissions or configure
Power BI. See `docs/automation/MICROSOFT_ADMIN_SETUP.md` for the smallest selected-
file permission request. This path is not configured or live-verified yet.
