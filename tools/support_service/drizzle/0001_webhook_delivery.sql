CREATE TABLE webhook_deliveries (id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'waiting', created_at TEXT NOT NULL, delivered_at TEXT, provider_receipt TEXT, error TEXT);
--> statement-breakpoint
CREATE TABLE worker_nonces (nonce TEXT PRIMARY KEY, expires_at INTEGER NOT NULL);
