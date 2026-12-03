import { integer, sqliteTable, text } from "drizzle-orm/sqlite-core";

export const families = sqliteTable("guide_families", {
  owner: text("owner").primaryKey(),
  plan: text("plan").notNull(),
  revision: integer("revision").notNull().default(1),
});
