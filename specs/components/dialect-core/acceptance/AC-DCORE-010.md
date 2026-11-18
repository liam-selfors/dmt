# AC-DCORE-010

Covers: R-DCORE-005
Kind: generated-test

`d` is `BaseDialect()`. Node `o` is `orders` in schema `core` (no database); node `od` is the same with database `wh`. Column `amt` is `amount decimal(10,2)` nullable false default `"0"`; column `amt2` is the same nullable true with no default.

```gherkin
Given d
When each renderer below is called
Then it returns exactly:
  create_schema("core") → ["CREATE SCHEMA IF NOT EXISTS core"]; create_schema("core", "wh") → ["CREATE SCHEMA IF NOT EXISTS wh.core"]
  relation(od) → "wh.core.orders"; drop_table(o) → ["DROP TABLE core.orders"]
  rename_table(o, "orders_v2") → ["ALTER TABLE core.orders RENAME TO orders_v2"]
  add_column(o, amt) → ["ALTER TABLE core.orders ADD COLUMN amount DECIMAL(10,2) DEFAULT 0 NOT NULL"]
  drop_column(o, "amount") → ["ALTER TABLE core.orders DROP COLUMN amount"]
  rename_column(o, "amount", "total") → ["ALTER TABLE core.orders RENAME COLUMN amount TO total"]
  alter_column_type(o, amt) → ["ALTER TABLE core.orders ALTER COLUMN amount SET DATA TYPE DECIMAL(10,2)"]
  alter_column_nullable(o, amt) → [".. ALTER COLUMN amount SET NOT NULL"] and (o, amt2) → [".. ALTER COLUMN amount DROP NOT NULL"], ".." being "ALTER TABLE core.orders"
  alter_column_default(o, amt) → ["ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"] and (o, amt2) → ["ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"]
  constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) → "UNIQUE (a, b)"
  drop_constraint(o, "unique", "uq") → ["ALTER TABLE core.orders DROP CONSTRAINT uq"]
  count_query("SELECT 1") → "SELECT COUNT(*) AS dmt_count FROM (SELECT 1) dmt_c"; limit_query("SELECT 1", 5) → "SELECT * FROM (SELECT 1) dmt_s LIMIT 5"
  validate_physical({}) → []; validate_physical({"cluster_by": ["a"], "sort": 1}) → ["unknown physical option cluster_by", "unknown physical option sort"]
  render_default("current_timestamp") → "CURRENT_TIMESTAMP"; render_default("false") → "FALSE"; render_default("42") → "42"
  normalize_default("('x'::varchar)") → "'x'"; normalize_default("(0)") → "0"; normalize_default("CURRENT_DATE") → "current_date"; normalize_default(None) → None
  mode_suffix("unique", "native") → ""; mode_suffix("unique", "informational") → " NOT ENFORCED"
```
