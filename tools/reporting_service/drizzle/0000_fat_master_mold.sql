CREATE TABLE `import_batches` (
	`release` text NOT NULL,
	`batch` integer NOT NULL,
	`sha` text NOT NULL,
	PRIMARY KEY(`release`, `batch`)
);
--> statement-breakpoint
CREATE TABLE `observations` (
	`release` text NOT NULL,
	`identity` text NOT NULL,
	`brand` text NOT NULL,
	`retailer` text NOT NULL,
	`listing` text NOT NULL,
	`label` text NOT NULL,
	`category` text,
	`model` text,
	`date` text NOT NULL,
	`date_basis` text NOT NULL,
	`rating` integer NOT NULL,
	`written` integer NOT NULL,
	`chirping` integer NOT NULL,
	`false_alarms` integer NOT NULL,
	`support` integer NOT NULL,
	`ease` integer NOT NULL,
	`setup` integer NOT NULL,
	`source_url` text,
	`evidence_sha` text,
	PRIMARY KEY(`release`, `identity`)
);
--> statement-breakpoint
CREATE INDEX `scope_idx` ON `observations` (`release`,`brand`,`retailer`,`date`);--> statement-breakpoint
CREATE TABLE `releases` (
	`id` text PRIMARY KEY NOT NULL,
	`owner` text NOT NULL,
	`source_sha` text NOT NULL,
	`projection_sha` text NOT NULL,
	`expected` integer NOT NULL,
	`status` text DEFAULT 'loading' NOT NULL,
	`created` text NOT NULL
);
--> statement-breakpoint
CREATE TABLE `reports` (
	`id` text PRIMARY KEY NOT NULL,
	`owner` text NOT NULL,
	`release` text NOT NULL,
	`created` text NOT NULL,
	`conditions` text NOT NULL,
	`result` text NOT NULL
);
