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
service. Remote activation/refresh and rollback adapters are still required.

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
