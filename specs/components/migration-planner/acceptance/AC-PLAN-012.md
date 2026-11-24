# AC-PLAN-012

Covers: R-PLAN-003
Kind: generated-test

The dialect is `dialect-core`'s `BaseDialect`. The catalog has `core.orders` (column `id integer`, description `Old`, `id` described `""`). The manifest's `orders` matches it except description `New`, `id` described `Key`, and grant `select` to `["analyst"]` (no previous manifest); it also has a new entity `wh_items` with database `wh`, schema `core`, column `id integer`.

```gherkin
Given that catalog and manifest
When plan is called
Then the first step is a create_schema step whose SQL is "CREATE SCHEMA IF NOT EXISTS wh.core", followed by the create_table step of wh.core.wh_items
And the metadata phase holds exactly three orders steps, the two comments before the grant: "COMMENT ON TABLE core.orders IS 'New'", "COMMENT ON COLUMN core.orders.id IS 'Key'" and "GRANT SELECT ON TABLE core.orders TO analyst"
And no step drops or recreates core.orders
```
