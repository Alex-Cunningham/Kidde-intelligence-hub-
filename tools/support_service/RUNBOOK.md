# Kidde request desk

Request site: https://kidde-dashboard-support.truepoint-co-5031.chatgpt.site

Requests use an encrypted webhook and the persistent local listener in bridge/listener.mjs. The former 15-minute scheduled agent is paused and must stay paused. No model runs while the queue is empty.

Read WEBHOOK_RUNBOOK.md for the current per-request contract, protections and email outage. The protected local configuration is .secrets/support.json; never print or commit it. The listener logs and per-request outcomes are in .bridge-state, also ignored by Git. The Mac LaunchAgent is com.truepoint.kidde-support-webhook. A relay reconnect checks the pending backlog once without invoking a model for an empty queue.

A real request reached the relay and started the local gpt-6.1-sol worker. Independent Chrome access remains unavailable, so browser-dependent work must be held with its precise blocker. Outlook is down; completion notification delivery is pending. Do not claim end-to-end unattended dashboard repair or successful emails until both connections pass live tests.
