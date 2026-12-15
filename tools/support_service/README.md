# Kidde Dashboard Support

A ChatGPT Site for team bug, feature and dashboard update requests. The site persists requests and screenshots; an existing-account local Sol 6.1 scheduled task processes them. Team members do not run the agent themselves.

Live site: https://kidde-dashboard-support.truepoint-co-5031.chatgpt.site

The processing procedure and boundaries are in RUNBOOK.md. Model credentials are never uploaded to the site. Browser sign-in supplies each requester identity; the email recipient is not an editable form field.

## Source

- worker/index.js: request form, personal ticket views, owner workbench and guarded API
- drizzle/0000_support_queue.sql: immutable initial queue schema
- scripts/test.mjs: authorization, idempotency, leases, verified outcomes and notification checks
- scripts/preview.mjs: localhost-only fixture with an in-memory database; never deploy it
- scripts/build.sh and validate-artifact.mjs: production Worker packaging checks
- .openai/hosting.json: existing Sites identity and D1/R2 bindings

Use the bundled Node runtime to run scripts/test.mjs. Production has real platform identity and durable D1/R2 storage. Local preview uses explicitly simulated identity and is not evidence of live authorization.

The requester can see Queued, In progress, Needs attention, Needs more information, or Fixed and verified. Email pending is separate from confirmed email sent. A claim is not automatically replayed after expiry. Run records and screenshots belong under outputs/dashboard-support/requests/<request-id> in the local project.

Keep the Mac awake and the ChatGPT desktop app running. Chrome must be unlocked and authenticated for browser tasks. The queue remains available when the local worker is offline. There is no promise of immediate completion, no arbitrary hosted inference endpoint, and no API-billing fallback.
