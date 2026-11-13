# Existing account weekly publisher

Amazon remains paused. The Monday 09:00 Central Power BI schedule reads the
existing SharePoint source, but a refresh alone does not collect or import data.

## Limited approved connection

The user approved the flow named **Kidde validated weekly release publisher**
and an encrypted endpoint secret in the existing private repository on Nov12.
The destination is fixed to the `automated-data/accepted-model-data.json` file
in the Competitor Dashboard folder and internal model
`0b7a2f44-54b1-4565-a66d-415188d9cad7`. No arbitrary site, path, model, SQL
server, recipient, or remote URL may come from a request body.

## Required flow behavior before activation

1. Require the protected endpoint credential. Serialize trigger concurrency to
   one. Enable secure inputs/outputs on steps holding review text or credentials.
2. Validate schema, action, release ID, parent ID, expected row count and source
   qualification receipt. Reject unknown actions and malformed envelopes.
3. Read the current fixed SharePoint file before any write. A replay of the same
   release must read back the identical content. A different current parent
   fails without overwriting. Preserve the prior version for rollback.
4. Write only the validated immutable envelope. Read the stored file back and
   return it for client-side exact hash and content reconciliation.
5. Refresh only the fixed internal model. A refresh submission is not success.
   Verify the completed refresh and model release/hash/counts before acceptance.
6. Preserve a durable release receipt. A timeout or ambiguous outcome stops
   further writes until the existing receipt/current destination is reconciled.
7. Activate the database release only after SharePoint, actual model data and
   the reporting service independently verify the same release.

## Current source constraints

Lowe's, Best Buy and Home Depot have bounded capture adapters. Their responses
are not yet qualified unattended imports. Walmart retains a listing-attribution
hold. Target's eight-card sample lacks a complete identity-qualified delta.
Kidde.com has no configured automated submission-date feed. Do not substitute
aggregate ratings, source text matches or another retailer's namespace.

The provider allocation expires November 30, 2026. No subscription renewal or
new spending authority is implied by enabling a weekly schedule.

## Operator check

Open the GitHub run and read the readiness artifact separately from engineering
checks. An unqualified source or missing destination must remain visible as an
incomplete pipeline. Do not call a green unit-test run a live weekly import.
