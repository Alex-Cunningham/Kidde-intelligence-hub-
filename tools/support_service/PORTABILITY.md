# Support service handover

This is source exported from the live Site on December 15, then adapted for a new permitted team deployment. It has NOT been deployed to the existing Site. The live Site's database, screenshot objects, secrets, owner and local listener were not transferred.

Set `SUPPORT_ADMIN_EMAIL` in the new Site's protected runtime configuration to a permitted TruePoint work account. It has no personal-account fallback; without it the service returns 503. Keep the workspace audience and per-user request isolation. The separate webhook worker authenticates with a fresh HMAC key and protected Site access token. Do not commit either.

Use the supported Sites tools to create or remix under the team destination and configure D1 `DB` and R2 `BUCKET`. Read the live database schema and export/import records under restricted team storage before cutover; a remix copies source, not proof of data migration. Existing per-Site user IDs may change, so test user-private ticket ownership before importing records. Do not guess identity mappings.

Apply `drizzle/0000_support_queue.sql` and `0001_webhook_delivery.sql` only to a new empty destination database. Never reset the live database. Keep ticket IDs, contact fields, status, leases, webhook receipts and email receipts. Never replay old events or uncertain work as new requests.

Copy `bridge/support.example.json` to an ignored private `.secrets/support.json` on the designated persistent team runner. Fill site origin, fresh relay topic/key, Site access token, installed Codex path, checkout path and a model actually available to that runner's own account. Keep permissions restricted. The runner needs Node 22.13+ for `node:sqlite`; it invokes the Codex CLI with the ChatGPT login and workspace-write restrictions. A teammate's Pro subscription is not automatically shared with the runner. Validate the installed CLI flags and supported browser access before starting.

Run `node scripts/test.mjs` and `node --check bridge/listener.mjs` offline first. `bridge/install-launch-agent.py --output FILE --node NODE_PATH` only generates a macOS service definition; it does not enable or start it. Never start two consumers during cutover. Preserve the event-driven listener and durable deduplication database; do not enable a 15-minute model polling schedule. A cloud code-only runner cannot be assumed to edit a local signed-in Power BI browser.

Email remains a separate acceptance gate. The historical listener instructions hold mail because Outlook delivery was unverified. Reconnect an approved mailbox, inspect prior uncertain sends, and demonstrate one confirmed test message receipt before changing that hold. Do not bulk-send the pending queue.

For source publication use the supported Sites plugin and returned short-lived repository access. The old account-token extraction helper has been removed. No browser cookies or local authentication files belong in this package.
