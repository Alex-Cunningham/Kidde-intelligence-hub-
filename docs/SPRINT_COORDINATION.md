# Kidde Intelligence Hub sprint coordination

The private GitHub repository is the coordination record. Use `data/manual/task_queue.json` for task ownership and status, `data/manual/current_state.json` for the current gates, and `exports/latest_handoff.json` for the most recent result. These files contain metadata only. Existing source reports and evidence remain authoritative; a queue entry does not approve a product mapping, date meaning, data source, or production action.

## Work and Codex loop

1. Fetch `origin/main` and read all three coordination files before starting. Work owns signed-in browser/account checks and downloads. Codex owns offline repository engineering and tests. Take the next `ready` task for your owner with satisfied dependencies.
2. Claim exactly one task by changing its status to `in_progress` and pushing a commit that contains only coordination files. If the push is rejected, pull and re-read before trying again. Do not overwrite another owner's claim or result.
3. Work until the task is done or blocked. Record exact evidence and repository-relative artifact paths in `exports/latest_handoff.json`; include source report IDs, file hashes, row counts, date basis, and unresolved exceptions where relevant. Use `done` only after verification; use `blocked` with a precise blocker and next action otherwise. Update `current_state.json` only when a gate changes. Commit and push only the coordination files and safe derived documents.
4. Re-read the queue and take the next independent `ready` task. Stop when no authorized task for your owner can progress. Do not turn a blocked task into a guessed completion.

Use a UTC ISO-8601 timestamp for every update. Keep task IDs stable. Allowed task states are `ready`, `in_progress`, `blocked`, and `done`. A new task must specify owner, instructions, evidence, and a verifiable `done_when`. A handoff records `handoff_id`, `created_at`, `from`, `to`, `task_id`, `outcome`, `summary`, `artifacts`, `blockers`, `next_actions`, and the two execution booleans. Preserve prior handoffs in Git history. Work and Codex should use small, scoped commits; do not commit the checkout's unrelated existing changes.

## Boundaries

This sprint is offline and read-only with respect to production. No Azure SQL writes, migrations, Power BI edits/refreshes/publication, source-to-model approvals, or outbound support/client messages follow from a queue status. Obtain the separate action-specific authorization already required by the existing project controls. Never bypass access restrictions or create new Bazaarvoice reports while the four current runs are generating. Keep raw CSVs, reviewer text, credentials, and browser session data out of GitHub; transfer authorized raw files through a separately approved secure path and record only safe metadata plus SHA-256 here. A local path on one machine does not prove the other owner can access the file.

This is a durable handoff convention, not an unattended execution service. Each side must be invoked or have its own authorized scheduler, and private GitHub access must be available. If Work cannot read or write this repository, record that as a blocker instead of reporting the loop as operational.
