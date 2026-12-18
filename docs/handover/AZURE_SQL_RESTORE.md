# Restore the Azure SQL handoff

Keep paid collection and Amazon paused. This procedure restores a **new, isolated database**. It does not authorize changing the original database, importing newly collected reviews, switching dashboard connections or retiring the old services.

## What to download

Download the Azure SQL supplement from the [private December 18 release](https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/releases/tag/azure-sql-handoff-2026-12-18), in addition to the 20 December 15 archives. A clone or source ZIP does not include release attachments. Mirror the supplement into the new host's private repository release; retain its checksums and verification receipt.

The supplement contains a BACPAC (schema **and all table data**), a separate schema-only DACPAC, the read-only source/restore inventories, data fingerprints, Azure configuration inventory, verification receipts and this guide. BACPAC is a logical database export, not an Azure subscription transfer or native point-in-time backup. Do not use the DACPAC alone when restoring data. No passwords, tokens, Azure sign-in cache or provider keys are part of the handoff.

The inventory is for `Kidde-Intelligence` on `kidde-intelligence-sql.database.windows.net`, resource group `Kidde-Intelligence-Hub`, Central US. It contains 59 base tables, 24 views and 15,003 rows in `dbo.reviews`; all base tables together contain 62,208 rows, including mappings and capture records. These are not 62,208 reviews. No year filter was applied: review dates span February 24, 2018–November 27, 2026; the latest recorded collection timestamp is December 1, 2026 at 21:15:02.429 UTC. The export date is not a claim of newly collected December reviews. Keep this database separate from the 38,699-row accepted dashboard source and the older 35,465-observation reporting mirror. Restoring SQL does not update either one.

## 1. Verify the download

Use an authorized GitHub account with access to the private release. Check `azure-sql-archive-index.json` against the copy committed under `docs/handover/azure-sql/`. Verify and extract the ZIP into a new private folder:

```sh
python3 tools/team_handover/archive.py verify --archive PRIVATE_DOWNLOAD/azure-sql-handoff.zip --sha256 HASH_FROM_INDEX --extract PRIVATE_NEW_FOLDER
```

The verifier checks every internal member's size and SHA-256 and rejects changed, duplicate or unsafe members. The payload is under `payload/azure-sql`. Keep the archive private: it contains review text, reviewer display names, historical source payloads and database definitions. A copied GitHub repository needs its own mirrored release assets.

## 2. Prepare the new host's Azure destination

Sign in with the new host's own approved Microsoft account. Create/select its subscription, resource group and Azure SQL logical server. Configure a Microsoft Entra administrator and a narrowly permitted client connection. Do not copy the old firewall, broad Azure-services rule, account credentials or tenant identity as a shortcut.

Create a **new empty** Azure SQL database with a new name. The source uses collation `SQL_Latin1_General_CP1_CI_AS`, compatibility level 170, General Purpose serverless Gen5, maximum 32 GiB, minimum 0.5 vCore and maximum 2 vCores, with a 60-minute auto-pause. At export its used data allocation was about 350 MiB. Choose a supported capacity and review its Azure cost before provisioning; the original free allowance does not transfer. Do not enable collection or spending on retailer providers.

Install Microsoft SqlPackage 170.6.60.2 or a tested compatible version, ODBC Driver 18 and the Python dependencies in `tools/team_handover/sql/requirements.txt`. The verified Mac export used the ARM64 .NET SDK plus the `Microsoft.SqlPackage` tool, rather than the x64 standalone executable. The backup is platform independent. Sign in through Azure CLI (`az login` and select the intended subscription); SqlPackage's Active Directory Default authentication uses the new host's account. Never put passwords or tokens into commands or Git.

## 3. Import only into that empty destination

Replace the two destination placeholders. Check the selected server and database in the command before running it. Never use the original source address/database or an existing populated destination. SqlPackage rejects a conflicting nonempty target; investigate rather than deleting its tables.

```sh
sqlpackage /Action:Import /SourceFile:PRIVATE_NEW_FOLDER/payload/azure-sql/Kidde-Intelligence-2026-12-18.bacpac "/TargetConnectionString:Server=tcp:NEW_SERVER.database.windows.net,1433;Initial Catalog=NEW_EMPTY_DATABASE;Authentication=Active Directory Default;Encrypt=True;TrustServerCertificate=False;Connect Timeout=90" /MaxParallelism:2 /p:CommandTimeout=120 /p:LongRunningCommandTimeout=300
```

Wait for SqlPackage to report successful import. Retain its exit code and log privately. Do not treat an accepted Azure operation, an Online status or matching row count alone as restore acceptance. A failed import can leave a partial destination; inspect it and create a separate clean destination for a retry. Do not retry into production.

## 4. Verify before connecting applications

Read the destination using `inventory_sql.py`; it issues SELECTs under SNAPSHOT isolation and rolls back its transaction. Azure SQL defaults support SNAPSHOT; if the new destination does not, stop and review its configuration rather than changing the source.

```sh
python3 tools/team_handover/sql/inventory_sql.py --server NEW_SERVER.database.windows.net,1433 --database NEW_EMPTY_DATABASE --output PRIVATE_WORK/restored-inventory.json
python3 tools/team_handover/sql/compare_inventory.py --source PRIVATE_NEW_FOLDER/payload/azure-sql/production-inventory-final.json --target PRIVATE_WORK/restored-inventory.json --restore --principal-exceptions PRIVATE_NEW_FOLDER/payload/azure-sql/principal-exceptions.json --output PRIVATE_WORK/restore-comparison.json
```

Require all 59 table counts and typed data hashes to match. The comparer also checks columns, indexes, foreign keys, checks, identities, view definitions, database settings and security metadata; it permits the new database name, SQL-assigned table object IDs, names explicitly marked system-generated by the SQL catalog and only the exact reviewed principal exception to differ. Full timestamp precision, nulls, duplicate rows, binary values and decimals are preserved in fingerprints. The computed URL hash is checked separately in the retained restore receipt. Do not edit a receipt to make a failure green.

A different tenant/account can legitimately require new principal mappings. The BACPAC preserves historical database principal metadata; it does **not** grant the new operator another person's identity. If import or comparison reports a principal/permission mismatch, stop before use. Have the Microsoft administrator map only the necessary destination identities using supported controls, record each deliberate destination-only difference and repeat all checks. Do not drop permissions blindly, reuse old account credentials or ignore a data/schema mismatch. In this test, the original external user became a SQL user without a login; the retained principal-exceptions.json records its exact before/after metadata. The schema comparison proposed only rebinding that user and its existing reader membership, with no application-object changes. Do not run that plan as a blanket repair. The December 18 restoration test used a separate database on the existing logical server; live restoration under a different person's account/tenant remains an acceptance step.

Compare the restored schema to `production-schema.dacpac` with SqlPackage **DeployReport**, not Publish. Use `/p:DropObjectsNotInSource=True /p:ScriptDatabaseOptions=False` to expose extra objects without proposing operational database-option changes. Review any remaining differences; the retained verification receipt records the exact test outcome. Confirm all 24 views execute, the computed URL hash matches, constraints are trusted/enabled and no indexes remain disabled. Verify representative application queries with the new account. Do not start importers or switch consumers yet.

## 5. Reconnect deliberately and retain rollback

Recreate destination-specific identities, least-privilege grants, private network/firewall settings, auditing, retention, alerts and service connections under the new account. Azure server settings, subscription ownership, native backup history, credentials, GitHub secrets and Power BI refresh connections are not transferred by BACPAC. The source inventory records the starting settings; it is not a deployment script.

Update only the new host's private configuration with the verified new SQL server/database. Keep the old source intact. Inventory code paths and test their read-only queries before separately authorizing writes. The shipping Power BI report currently reads the accepted SharePoint file, so do not redirect it to SQL or substitute this database for that accepted source during restoration. Follow the separate PBIX/SharePoint walkthrough for dashboard cutover.

Record the new resource IDs, download seals, import log, table/schema comparisons, account mapping decisions and application checks in the asset register and SOP. Keep `transfer_complete: false` until all new-host live checks pass. Only delete isolated rehearsal databases after confirming their exact IDs and preserving the successful verification receipts. Never delete the original as cleanup. Paid collection and Amazon stay paused.

## How the December 18 backup was established

The source was read under one SNAPSHOT transaction before export and again after export. Azure copy requests failed; the SQL copy command explained that the source has the free limit enabled. No source setting was changed to bypass that restriction. SqlPackage exported the live database read-only. A direct export is not assumed transactionally consistent merely because it finishes: the restored database must match every table in the earlier consistent snapshot, with unchanged source checks before/after. The verification receipt records those comparisons, all view/computed checks, schema comparison and temporary-resource cleanup. If a future active source changes during export, this proof fails and the backup must remain unaccepted; arrange an authorized consistent copy or maintenance window instead of weakening the check.

Microsoft references: [SqlPackage export](https://learn.microsoft.com/en-us/sql/tools/sqlpackage/sqlpackage-export), [SqlPackage import](https://learn.microsoft.com/en-us/sql/tools/sqlpackage/sqlpackage-import), [consistent Azure database copies](https://learn.microsoft.com/en-us/azure/azure-sql/database/database-copy).
