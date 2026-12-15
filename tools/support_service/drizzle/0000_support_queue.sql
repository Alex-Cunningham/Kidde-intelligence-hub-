CREATE TABLE requests (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, email TEXT NOT NULL, name TEXT NOT NULL,
 kind TEXT NOT NULL, title TEXT NOT NULL, page TEXT NOT NULL, description TEXT NOT NULL,
 expected TEXT NOT NULL, conditions TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, idempotency_key TEXT NOT NULL,
 lease TEXT, lease_until TEXT, result_url TEXT, summary TEXT, verification TEXT,
 email_state TEXT NOT NULL DEFAULT 'not_ready', email_receipt TEXT, attachment_key TEXT,
 UNIQUE(user_id,idempotency_key)
);
--> statement-breakpoint
CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL, message TEXT NOT NULL);
--> statement-breakpoint
CREATE INDEX requests_queue ON requests(status,created_at);
--> statement-breakpoint
CREATE TABLE runner (id INTEGER PRIMARY KEY CHECK(id=1), last_seen TEXT, mode TEXT NOT NULL DEFAULT 'paused');
--> statement-breakpoint
INSERT INTO runner(id,mode) VALUES (1,'paused');
