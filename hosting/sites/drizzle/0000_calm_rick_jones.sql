CREATE TABLE `guide_families` (
	`owner` text PRIMARY KEY NOT NULL,
	`plan` text NOT NULL,
	`revision` integer DEFAULT 1 NOT NULL
);
